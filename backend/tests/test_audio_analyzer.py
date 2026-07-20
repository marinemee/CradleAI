"""Negative-case checks for the acoustic cry-likelihood estimator."""

from app.services.audio_analyzer import AudioAnalyzer


def test_silence_has_no_cry_likelihood():
    result = AudioAnalyzer.assess_window(
        {"rms": 0.0001, "pitch": 0.0, "centroid": 0.0, "mfcc_variation": 0.0, "amplitude_variation": 0.0},
        energy_threshold=0.1,
    )
    assert result == {"signal_quality": "silence", "cry_likelihood": 0.0, "is_cry": False}


def test_constant_background_noise_is_rejected():
    result = AudioAnalyzer.assess_window(
        {"rms": 0.12, "pitch": 0.0, "centroid": 800.0, "mfcc_variation": 2.0, "amplitude_variation": 0.05},
        energy_threshold=0.1,
    )
    assert result == {"signal_quality": "background_noise", "cry_likelihood": 0.0, "is_cry": False}


def test_adult_voice_like_pitch_is_rejected():
    result = AudioAnalyzer.assess_window(
        {"rms": 0.2, "pitch": 180.0, "centroid": 1800.0, "mfcc_variation": 20.0, "amplitude_variation": 0.8},
        energy_threshold=0.1,
    )
    assert result == {"signal_quality": "human_voice_like", "cry_likelihood": 0.0, "is_cry": False}


def test_cry_like_acoustic_window_has_high_likelihood():
    result = AudioAnalyzer.assess_window(
        {
            "rms": 0.25,
            "pitch": 400.0,
            "pitch_std": 100.0,
            "centroid": 1800.0,
            "rolloff": 3500.0,
            "mfcc_delta": 20.0,
            "amplitude_variation": 0.8,
        },
        energy_threshold=0.1,
    )
    assert result["signal_quality"] == "possible_cry"
    assert result["cry_likelihood"] >= 0.7
    assert result["is_cry"] is True
