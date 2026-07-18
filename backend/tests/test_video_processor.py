"""Tests for movement detection (Issue #4)."""
import numpy as np
import pytest

from app.services.video_processor import VideoProcessor


def _blank_frame(height=120, width=160, value=40):
    return np.full((height, width, 3), value, dtype=np.uint8)


def _frame_with_square(height=120, width=160, top=20, left=20, size=40, value=220):
    frame = _blank_frame(height, width)
    frame[top : top + size, left : left + size] = value
    return frame


def _frame_with_noise(height=120, width=160, seed=0, amplitude=6):
    rng = np.random.default_rng(seed)
    base = _blank_frame(height, width).astype(np.int16)
    noise = rng.integers(-amplitude, amplitude + 1, size=base.shape, dtype=np.int16)
    noisy = np.clip(base + noise, 0, 255).astype(np.uint8)
    return noisy


@pytest.fixture
def processor():
    return VideoProcessor(frame_sample_rate=1)


def test_no_events_for_identical_frames(processor):
    frames = [_blank_frame() for _ in range(5)]
    events = processor.detect_movement(frames, fps=10.0)
    assert events == []


def test_no_events_for_sensor_noise_only(processor):
    frames = [_frame_with_noise(seed=i) for i in range(5)]
    events = processor.detect_movement(frames, fps=10.0)
    assert events == [], "small per-pixel noise should not register as movement"


def test_detects_large_moving_region(processor):
    frames = [
        _frame_with_square(left=20),
        _frame_with_square(left=20),
        _frame_with_square(left=90),  # square jumps -> real movement
        _frame_with_square(left=90),
    ]
    events = processor.detect_movement(frames, fps=10.0)
    assert len(events) >= 1
    event = events[0]
    assert event.event_type == "movement"
    assert 0.0 < event.confidence <= 1.0
    assert event.timestamp >= 0


def test_cooldown_limits_events_during_sustained_motion(processor):
    # Square moves every frame -> without a cooldown this would fire once per pair.
    positions = [10, 30, 50, 70, 90, 110]
    frames = [_frame_with_square(left=pos) for pos in positions]
    events = processor.detect_movement(frames, fps=10.0, min_event_gap_seconds=3.0)
    # 6 frames at fps=10 spans 0.5s total, well under the 3s cooldown.
    assert len(events) == 1


def test_fewer_than_two_frames_returns_empty(processor):
    assert processor.detect_movement([], fps=10.0) == []
    assert processor.detect_movement([_blank_frame()], fps=10.0) == []


def test_zero_fps_returns_empty(processor):
    frames = [_frame_with_square(left=20), _frame_with_square(left=90)]
    assert processor.detect_movement(frames, fps=0.0) == []
