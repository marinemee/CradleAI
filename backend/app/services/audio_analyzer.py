"""Audio analysis service - extract audio and detect infant crying.

Classifier stack (in order of gating):
  1. Silence / constant-noise gate  (RMS + amplitude variation)
  2. Speech-vs-cry discriminator    (voiced-frame ratio, pitch stability)
  3. Harmonic-to-noise ratio gate   (rejects fans, hum, clicks)
  4. Cry-likelihood score           (pitch band, brightness, MFCC delta)
  5. Segment gate                   (>=1.0s sustained, >=60% voiced windows)
"""
import os
from typing import List

from app.models.schemas import EventDetection


CRY_PITCH_MIN_HZ = 250.0
CRY_PITCH_MAX_HZ = 650.0
CRY_CENTROID_MIN_HZ = 1000.0
MIN_CRY_DURATION_SECONDS = 1.0
CRY_WINDOW_SECONDS = 1.5
CRY_HOP_SECONDS = 0.5
SILENCE_RMS_THRESHOLD = 0.003
CONSTANT_NOISE_VARIATION_THRESHOLD = 0.15
SMOOTHING_ALPHA = 0.7

# New: speech vs cry discriminator thresholds
MIN_VOICED_FRAME_RATIO = 0.55       # cries are voiced almost continuously
MAX_PITCH_CV_FOR_CRY = 0.35         # cry pitch is more stable than speech
MIN_HNR_DB = 6.0                    # reject fan/hum/click; cry is harmonic
MIN_VOICED_WINDOWS_IN_SEGMENT = 0.60


class AudioAnalyzer:
    def extract_audio(self, video_path: str) -> str:
        import subprocess
        audio_path = video_path.replace(".mp4", ".wav").replace(".mov", ".wav")
        cmd = ["ffmpeg", "-y", "-i", video_path, "-vn", "-ac", "1", "-ar", "16000", audio_path]
        try:
            subprocess.run(cmd, capture_output=True, check=True, timeout=300)
            return audio_path
        except Exception as e:
            print(f"Error extracting audio: {e}")
            return ""

    def detect_crying(self, audio_path: str,
                      window_seconds: float = CRY_WINDOW_SECONDS,
                      hop_seconds: float = CRY_HOP_SECONDS) -> List[EventDetection]:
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
            print(f"Error loading audio: {e}")
            return []
        if y is None or len(y) == 0:
            return []

        frame_length = max(1, int(window_seconds * sr))
        hop_length = max(1, int(hop_seconds * sr))
        windows = []
        start = 0

        while start < len(y):
            end = min(start + frame_length, len(y))
            segment = y[start:end]
            if len(segment) < sr * 0.3:
                break

            rms_values = librosa.feature.rms(y=segment)[0]
            rms = float(np.mean(rms_values))
            amp_var = float(np.std(np.abs(segment)) / (np.mean(np.abs(segment)) + 1e-8))

            # Pitch track (per-frame f0). Voiced = pitch found in cry band.
            try:
                f0 = librosa.yin(segment, fmin=80, fmax=1000, sr=sr)
                voiced_mask = (f0 >= CRY_PITCH_MIN_HZ) & (f0 <= CRY_PITCH_MAX_HZ)
                voiced_ratio = float(np.mean(voiced_mask))
                voiced_f0 = f0[voiced_mask]
                pitch_mean = float(np.mean(voiced_f0)) if voiced_f0.size else 0.0
                pitch_cv = (float(np.std(voiced_f0)) / pitch_mean) if pitch_mean > 0 else 1.0
                pitch_std = float(np.std(voiced_f0)) if voiced_f0.size else 0.0
            except Exception:
                voiced_ratio = pitch_mean = pitch_std = 0.0
                pitch_cv = 1.0

            # Harmonic-to-noise ratio via HPSS
            try:
                harmonic, percussive = librosa.effects.hpss(segment)
                h_energy = float(np.mean(harmonic ** 2)) + 1e-10
                p_energy = float(np.mean(percussive ** 2)) + 1e-10
                hnr_db = 10.0 * np.log10(h_energy / p_energy)
            except Exception:
                hnr_db = 0.0

            try:
                centroid = float(np.mean(librosa.feature.spectral_centroid(y=segment, sr=sr)))
                rolloff = float(np.mean(librosa.feature.spectral_rolloff(y=segment, sr=sr)))
            except Exception:
                centroid = rolloff = 0.0

            try:
                mfcc = librosa.feature.mfcc(y=segment, sr=sr, n_mfcc=13)
                mfcc_delta = float(np.mean(np.abs(librosa.feature.delta(mfcc))))
            except Exception:
                mfcc_delta = 0.0

            windows.append({
                "start": start / sr, "end": end / sr,
                "rms": rms, "amp_var": amp_var,
                "voiced_ratio": voiced_ratio,
                "pitch": pitch_mean, "pitch_cv": pitch_cv, "pitch_std": pitch_std,
                "hnr_db": hnr_db,
                "centroid": centroid, "rolloff": rolloff, "mfcc_delta": mfcc_delta,
            })
            start += hop_length

        if not windows:
            return []

        import numpy as np
        energies = [w["rms"] for w in windows]
        energy_threshold = max(float(np.percentile(energies, 75)) if len(energies) > 1 else energies[0], 1e-4)

        prev = 0.0
        for w in windows:
            w.update(self.assess_window(w, energy_threshold))
            w["smoothed_likelihood"] = round(SMOOTHING_ALPHA * w["cry_likelihood"] + (1 - SMOOTHING_ALPHA) * prev, 3)
            w["is_cry"] = w["signal_quality"] == "possible_cry" and w["smoothed_likelihood"] >= 0.70
            prev = w["smoothed_likelihood"]

        return self._merge_windows_into_events(windows)

    @staticmethod
    def assess_window(w: dict, energy_threshold: float) -> dict:
        rms = w["rms"]
        if rms < max(SILENCE_RMS_THRESHOLD, energy_threshold * 0.08):
            return {"signal_quality": "silence", "cry_likelihood": 0.0, "is_cry": False}
        if w["amp_var"] < CONSTANT_NOISE_VARIATION_THRESHOLD:
            return {"signal_quality": "background_noise", "cry_likelihood": 0.0, "is_cry": False}
        if w["hnr_db"] < MIN_HNR_DB:
            return {"signal_quality": "non_harmonic_noise", "cry_likelihood": 0.0, "is_cry": False}
        # Speech vs cry: speech has lower voiced-ratio + unstable pitch, and pitch<250Hz for adults.
        if w["voiced_ratio"] < MIN_VOICED_FRAME_RATIO or w["pitch_cv"] > MAX_PITCH_CV_FOR_CRY:
            return {"signal_quality": "speech_like", "cry_likelihood": 0.0, "is_cry": False}
        if w["pitch"] < CRY_PITCH_MIN_HZ or w["pitch"] > CRY_PITCH_MAX_HZ:
            return {"signal_quality": "out_of_cry_band", "cry_likelihood": 0.0, "is_cry": False}

        energy_score = min(1.0, rms / (energy_threshold * 1.5))
        pitch_score = 1.0
        brightness_score = min(1.0, w["centroid"] / (CRY_CENTROID_MIN_HZ * 1.5))
        rolloff_score = min(1.0, w["rolloff"] / 3000.0)
        timbre_score = min(1.0, w["mfcc_delta"] / 15.0)
        voiced_score = min(1.0, w["voiced_ratio"])
        likelihood = (0.25 * energy_score + 0.25 * pitch_score + 0.20 * voiced_score
                      + 0.15 * brightness_score + 0.10 * rolloff_score + 0.05 * timbre_score)
        return {"signal_quality": "possible_cry", "cry_likelihood": round(likelihood, 3),
                "is_cry": likelihood >= 0.70}

    @staticmethod
    def _merge_windows_into_events(windows: list) -> List[EventDetection]:
        events, seg_start, seg = [], None, []

        def flush(end_time):
            nonlocal seg_start, seg
            if seg_start is None or not seg:
                return
            duration = end_time - seg_start
            voiced_frac = sum(1 for w in seg if w["voiced_ratio"] >= MIN_VOICED_FRAME_RATIO) / len(seg)
            if duration >= MIN_CRY_DURATION_SECONDS and voiced_frac >= MIN_VOICED_WINDOWS_IN_SEGMENT:
                mean_like = sum(w["smoothed_likelihood"] for w in seg) / len(seg)
                peak_like = max(w["smoothed_likelihood"] for w in seg)
                events.append(EventDetection(
                    timestamp=round(seg_start, 2),
                    event_type="crying_likelihood",
                    confidence=round(float(mean_like), 2),
                    duration=round(duration, 2),
                    details=(f"Sustained cry: {voiced_frac*100:.0f}% voiced windows, "
                             f"peak likelihood {peak_like:.2f}"),
                    source="audio_acoustic_analyzer",
                    cry_likelihood=round(float(mean_like), 2),
                    peak_likelihood=round(float(peak_like), 2),
                    confidence_type="heuristic_score",
                    signal_quality="possible_cry",
                ))
            seg_start, seg = None, []

        for w in windows:
            if w["is_cry"]:
                if seg_start is None:
                    seg_start = w["start"]
                seg.append(w)
            else:
                flush(w["start"])
        flush(windows[-1]["end"])
        return events


def to_crying_event_payload(event: EventDetection) -> dict:
    total = max(0, int(round(event.timestamp)))
    h, rem = divmod(total, 3600)
    m, s = divmod(rem, 60)
    return {
        "timestamp": f"{h:02d}:{m:02d}:{s:02d}",
        "event_type": "crying_likelihood",
        "cry_likelihood": event.cry_likelihood,
        "confidence_type": event.confidence_type,
        "source": event.source,
    }
