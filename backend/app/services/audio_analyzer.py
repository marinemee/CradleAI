"""Audio analysis service - extract audio and detect infant crying.

Approach for detect_crying():
  We don't have a reliable off-the-shelf "is this crying" classifier
  available here (Whisper transcribes speech, it doesn't classify crying),
  so we detect crying acoustically instead, using the same features
  get_audio_features() already extracts:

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


class AudioAnalyzer:
    """Handles audio extraction and crying detection."""

    def __init__(self, openai_api_key: str = ""):
        self.openai_api_key = openai_api_key

    def extract_audio(self, video_path: str) -> str:
        """Extract audio track from video. Returns the output .wav path, or
        '' if extraction failed."""
        import subprocess

        audio_path = video_path.replace(".mp4", ".wav").replace(".mov", ".wav")

        cmd = [
            "ffmpeg", "-i", video_path,
            "-q:a", "9", "-n",
            audio_path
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
        window_seconds: float = 1.0,
        hop_seconds: float = 0.5,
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

            rms = float(np.sqrt(np.mean(segment.astype(np.float64) ** 2)))

            try:
                f0 = librosa.yin(segment, fmin=80, fmax=1000, sr=sr)
                valid_f0 = f0[f0 > 0]
                pitch = float(np.median(valid_f0)) if len(valid_f0) > 0 else 0.0
            except Exception:
                pitch = 0.0

            try:
                centroid = float(np.mean(librosa.feature.spectral_centroid(y=segment, sr=sr)))
            except Exception:
                centroid = 0.0

            windows.append({
                "start": start / sr,
                "end": end / sr,
                "rms": rms,
                "pitch": pitch,
                "centroid": centroid,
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

        for w in windows:
            w["is_cry"] = (
                w["rms"] >= energy_threshold
                and CRY_PITCH_MIN_HZ <= w["pitch"] <= CRY_PITCH_MAX_HZ
                and w["centroid"] >= CRY_CENTROID_MIN_HZ
            )

        return self._merge_windows_into_events(windows, energy_threshold)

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
                avg_rms = sum(w["rms"] for w in segment_windows) / len(segment_windows)
                confidence = min(1.0, 0.5 + (avg_rms / (energy_threshold * 2)))
                events.append(
                    EventDetection(
                        timestamp=round(segment_start, 2),
                        event_type="cry",
                        confidence=round(float(confidence), 2),
                        duration=round(duration, 2),
                        details="Crying detected via pitch/energy/timbre analysis",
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
    Convert an internal EventDetection (float seconds, event_type="cry")
    into the API/ticket-required output shape:

        {"timestamp": "00:03:20", "event_type": "crying_detected", "confidence": 0.88}
    """
    total_seconds = max(0, int(round(event.timestamp)))
    hours, remainder = divmod(total_seconds, 3600)
    minutes, seconds = divmod(remainder, 60)

    return {
        "timestamp": f"{hours:02d}:{minutes:02d}:{seconds:02d}",
        "event_type": "crying_detected",
        "confidence": event.confidence,
    }