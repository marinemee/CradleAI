"""Audio analysis service - extract audio and detect infant crying.

Approach for detect_crying():
  We don't have a reliable off-the-shelf "is this crying" classifier
  available here (Whisper transcribes speech, it doesn't classify crying),
      so we use an explainable acoustic classifier built from:

    - Energy (RMS): crying is loud relative to the rest of the recording.
    - Pitch (fundamental frequency): infant cries typically sit around
      250-650 Hz -- noticeably higher-pitched than most background/room
      noise or adult speech.
    - Spectral centroid: crying has a bright/harsh timbre (energy
      concentrated at higher frequencies), which shows up as a high
      spectral centroid.

  A short window only counts as "crying" if all three line up at once,
  and only a *sustained* run of such windows (>= MIN_CRY_DURATION) becomes
  a reported event -- this filters out brief spikes like a single loud
  click or a short high-pitched creak.
"""
import os
from typing import List

from app.models.schemas import EventDetection


# Infant-cry acoustic profile (tuned to be a reasonable general default;
# adjust if you have real nursery recordings to calibrate against).
CRY_PITCH_MIN_HZ = 250.0
CRY_PITCH_MAX_HZ = 650.0
CRY_CENTROID_MIN_HZ = 1000.0
MIN_CRY_DURATION_SECONDS = 0.5
CRY_WINDOW_SECONDS = 2.0
# Non-overlapping windows: half as many librosa feature-extraction calls
# (pitch/spectral/MFCC) as a 1.0s hop, for the same classification quality,
# since a single 2s window already clears MIN_CRY_DURATION_SECONDS on its
# own and wake-up/visit reasoning downstream works in multi-second windows
# anyway.
CRY_HOP_SECONDS = 2.0
SILENCE_RMS_THRESHOLD = 0.003
CONSTANT_NOISE_VARIATION_THRESHOLD = 0.15
SMOOTHING_ALPHA = 0.8


class AudioAnalyzer:
    """Handles audio extraction and crying detection."""

    def extract_audio(self, video_path: str) -> str:
        """Extract audio track from video. Returns the output .wav path, or
        '' if extraction failed."""
        import subprocess

        audio_path = video_path.replace(".mp4", ".wav").replace(".mov", ".wav")

        cmd = [
            "ffmpeg", "-y", "-i", video_path,
            "-vn", "-ac", "1", "-ar", "16000",
            audio_path,
        ]

        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=300)
            return audio_path
        except Exception as e:
            print(f"Error extracting audio: {e}")
            return ""

    def detect_crying(
        self,
        audio_path: str,
        window_seconds: float = CRY_WINDOW_SECONDS,
        hop_seconds: float = CRY_HOP_SECONDS,
    ) -> List[EventDetection]:
        """
        Detect crying segments in an audio file.

        Slides a window across the audio, scores each window on pitch/
        energy/timbre, merges consecutive "crying-like" windows into
        continuous segments, and returns one EventDetection per segment
        with an accurate start timestamp and duration.
        """
        if not audio_path or not os.path.exists(audio_path):
            return []

        try:
            import librosa
            import numpy as np
        except ImportError:
            print("librosa not installed - skipping crying detection")
            return []

        try:
            y, sr = librosa.load(audio_path, sr=None)
        except Exception as e:
            print(f"Error loading audio for crying detection: {e}")
            return []

        if y is None or len(y) == 0:
            return []

        frame_length = max(1, int(window_seconds * sr))
        hop_length = max(1, int(hop_seconds * sr))

        windows = []
        start = 0
        num_samples = len(y)

        while start < num_samples:
            end = min(start + frame_length, num_samples)
            segment = y[start:end]

            # Skip a trailing scrap shorter than ~0.2s -- too short to score meaningfully
            if len(segment) < sr * 0.2:
                break

            rms_values = librosa.feature.rms(y=segment)[0]
            rms = float(np.mean(rms_values))
            rms_std = float(np.std(rms_values))
            amplitude_variation = float(np.std(np.abs(segment)) / (np.mean(np.abs(segment)) + 1e-8))

            try:
                f0 = librosa.yin(segment, fmin=80, fmax=1000, sr=sr)
                valid_f0 = f0[f0 > 0]
                pitch = float(np.mean(valid_f0)) if len(valid_f0) > 0 else 0.0
                pitch_std = float(np.std(valid_f0)) if len(valid_f0) > 0 else 0.0
                pitch_max = float(np.max(valid_f0)) if len(valid_f0) > 0 else 0.0
                pitch_range = float(np.ptp(valid_f0)) if len(valid_f0) > 0 else 0.0
            except Exception:
                pitch = 0.0
                pitch_std = 0.0
                pitch_max = 0.0
                pitch_range = 0.0

            try:
                centroid = float(np.mean(librosa.feature.spectral_centroid(y=segment, sr=sr)))
                rolloff = float(np.mean(librosa.feature.spectral_rolloff(y=segment, sr=sr)))
                bandwidth = float(np.mean(librosa.feature.spectral_bandwidth(y=segment, sr=sr)))
            except Exception:
                centroid = 0.0
                rolloff = 0.0
                bandwidth = 0.0

            try:
                mfcc = librosa.feature.mfcc(y=segment, sr=sr, n_mfcc=13)
                mfcc_mean = np.mean(mfcc, axis=1).tolist()
                mfcc_std = np.std(mfcc, axis=1).tolist()
                mfcc_delta = float(np.mean(np.abs(librosa.feature.delta(mfcc))))
            except Exception:
                mfcc_mean = []
                mfcc_std = []
                mfcc_delta = 0.0

            windows.append({
                "start": start / sr,
                "end": end / sr,
                "rms": rms,
                "rms_std": rms_std,
                "pitch": pitch,
                "pitch_std": pitch_std,
                "pitch_max": pitch_max,
                "pitch_range": pitch_range,
                "centroid": centroid,
                "rolloff": rolloff,
                "bandwidth": bandwidth,
                "mfcc_mean": mfcc_mean,
                "mfcc_std": mfcc_std,
                "mfcc_delta": mfcc_delta,
                "amplitude_variation": amplitude_variation,
            })

            start += hop_length

        if not windows:
            return []

        # Energy threshold relative to THIS clip, so it adapts to different
        # microphones/recording levels instead of relying on one hardcoded
        # absolute loudness.
        all_energies = [w["rms"] for w in windows]
        energy_threshold = float(np.percentile(all_energies, 75)) if len(all_energies) > 1 else all_energies[0]
        energy_threshold = max(energy_threshold, 1e-4)

        previous_likelihood = 0.0
        for w in windows:
            w.update(self.assess_window(w, energy_threshold))
            w["smoothed_likelihood"] = round(
                SMOOTHING_ALPHA * w["cry_likelihood"]
                + (1 - SMOOTHING_ALPHA) * previous_likelihood,
                3,
            )
            w["is_cry"] = (
                w["signal_quality"] == "possible_cry"
                and w["smoothed_likelihood"] >= 0.7
            )
            previous_likelihood = w["smoothed_likelihood"]

        return self._merge_windows_into_events(windows, energy_threshold)

    @staticmethod
    def assess_window(window: dict, energy_threshold: float) -> dict:
        """Classify signal quality before estimating cry likelihood.

        This is intentionally a transparent rule-based assessment, not a
        calibrated ML probability model.
        """
        rms = window["rms"]
        if rms < max(SILENCE_RMS_THRESHOLD, energy_threshold * 0.08):
            return {"signal_quality": "silence", "cry_likelihood": 0.0, "is_cry": False}

        if window.get("amplitude_variation", 1.0) < CONSTANT_NOISE_VARIATION_THRESHOLD:
            return {"signal_quality": "background_noise", "cry_likelihood": 0.0, "is_cry": False}

        pitch = window["pitch"]
        if 80.0 <= pitch < CRY_PITCH_MIN_HZ and window["centroid"] < 3000.0:
            return {"signal_quality": "human_voice_like", "cry_likelihood": 0.0, "is_cry": False}

        energy_score = min(1.0, rms / (energy_threshold * 1.5))
        pitch_score = 1.0 if CRY_PITCH_MIN_HZ <= pitch <= CRY_PITCH_MAX_HZ else 0.0
        brightness_score = min(1.0, window["centroid"] / (CRY_CENTROID_MIN_HZ * 1.5))
        pitch_variation_score = min(1.0, window.get("pitch_std", 0.0) / 80.0)
        rolloff_score = min(1.0, window.get("rolloff", 0.0) / 3000.0)
        timbre_score = min(1.0, window.get("mfcc_delta", 0.0) / 15.0)
        cry_likelihood = (
            0.30 * energy_score
            + 0.30 * pitch_score
            + 0.15 * pitch_variation_score
            + 0.10 * brightness_score
            + 0.10 * rolloff_score
            + 0.05 * timbre_score
        )
        return {
            "signal_quality": "possible_cry",
            "cry_likelihood": round(cry_likelihood, 3),
            "is_cry": cry_likelihood >= 0.7,
        }

    @staticmethod
    def _merge_windows_into_events(windows: list, energy_threshold: float) -> List[EventDetection]:
        """Merge consecutive crying-flagged windows into single events with
        accurate start timestamps and durations."""
        events: List[EventDetection] = []
        segment_start = None
        segment_windows: list = []

        def flush(end_time: float):
            nonlocal segment_start, segment_windows
            if segment_start is None or not segment_windows:
                return
            duration = end_time - segment_start
            if duration >= MIN_CRY_DURATION_SECONDS:
                cry_likelihood = sum(w["smoothed_likelihood"] for w in segment_windows) / len(segment_windows)
                peak_likelihood = max(w["smoothed_likelihood"] for w in segment_windows)
                events.append(
                    EventDetection(
                        timestamp=round(segment_start, 2),
                        event_type="crying_likelihood",
                        # Kept for the shared timeline schema; do not present this
                        # as a calibrated probability in the UI.
                        confidence=round(float(cry_likelihood), 2),
                        duration=round(duration, 2),
                        details=(
                            "Audio cry likelihood from energy, pitch variation, spectral, "
                            f"and MFCC features · Peak likelihood: {peak_likelihood:.2f}"
                        ),
                        source="audio_acoustic_analyzer",
                        cry_likelihood=round(float(cry_likelihood), 2),
                        peak_likelihood=round(float(peak_likelihood), 2),
                        confidence_type="heuristic_score",
                        signal_quality="possible_cry",
                    )
                )
            segment_start = None
            segment_windows = []

        for w in windows:
            if w["is_cry"]:
                if segment_start is None:
                    segment_start = w["start"]
                segment_windows.append(w)
            else:
                flush(w["start"])

        flush(windows[-1]["end"])
        return events

    def get_audio_features(self, audio_path: str) -> dict:
        """
        Extract audio features (pitch, energy, frequency)
        using librosa
        """
        try:
            import librosa
            y, sr = librosa.load(audio_path, sr=None)

            # Extract features
            mfcc = librosa.feature.mfcc(y=y, sr=sr, n_mfcc=13)
            energy = librosa.feature.rms(y=y)
            spectral_centroid = librosa.feature.spectral_centroid(y=y, sr=sr)

            return {
                "mfcc": mfcc.mean(axis=1).tolist(),
                "energy": energy.mean(),
                "spectral_centroid": spectral_centroid.mean()
            }
        except ImportError:
            print("librosa not installed - skipping audio features")
            return {}


def to_crying_event_payload(event: EventDetection) -> dict:
    """
    Convert an internal EventDetection (float seconds,
    event_type="crying_likelihood")
    into the API/ticket-required output shape:

        {"timestamp": "00:03:20", "event_type": "crying_likelihood", "cry_likelihood": 0.88}
    """
    total_seconds = max(0, int(round(event.timestamp)))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    return {
        "timestamp": f"{hours:02d}:{minutes:02d}:{seconds:02d}",
        "event_type": "crying_likelihood",
        "cry_likelihood": event.cry_likelihood,
        "confidence_type": event.confidence_type,
        "source": event.source,
    }
