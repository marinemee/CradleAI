"""Tests for movement episode generation."""

import cv2
import numpy as np

from app.services.video_processor import ExtractionResult, Frame, VideoProcessor


def _blank_frame() -> np.ndarray:
    return np.zeros((120, 120, 3), dtype=np.uint8)


def _frame_with_square(x_offset: int) -> np.ndarray:
    image = _blank_frame()
    cv2.rectangle(image, (20 + x_offset, 42), (58 + x_offset, 80), (255, 255, 255), -1)
    return image


def _frame_with_noise(seed: int, amplitude: int = 4) -> np.ndarray:
    rng = np.random.default_rng(seed)
    base = _blank_frame().astype(np.int16)
    noise = rng.integers(-amplitude, amplitude + 1, size=base.shape, dtype=np.int16)
    return np.clip(base + noise, 0, 255).astype(np.uint8)


def test_sensor_noise_does_not_create_movement_events():
    # Small per-pixel camera noise across otherwise-static frames should not
    # register as movement; the composite motion score must stay below the
    # episode threshold.
    frames = [
        Frame(index=i, timestamp=float(i), image=_frame_with_noise(seed=i))
        for i in range(8)
    ]
    result = ExtractionResult(frames=frames, fps=1.0, duration_seconds=8.0, sample_rate=1)

    events = VideoProcessor().detect_movement(result)

    assert events == [], "small per-pixel sensor noise should not register as movement"


def test_still_frames_do_not_create_movement_events():
    frames = [
        Frame(index=index, timestamp=float(index), image=_blank_frame())
        for index in range(6)
    ]
    result = ExtractionResult(frames=frames, fps=1.0, duration_seconds=6.0, sample_rate=1)

    events = VideoProcessor().detect_movement(result)

    assert events == []


def test_motion_frames_are_merged_into_one_episode():
    frames = [
        Frame(index=0, timestamp=0.0, image=_frame_with_square(0)),
        Frame(index=1, timestamp=1.0, image=_frame_with_square(8)),
        Frame(index=2, timestamp=2.0, image=_frame_with_square(16)),
        Frame(index=3, timestamp=3.0, image=_frame_with_square(24)),
        Frame(index=4, timestamp=4.0, image=_frame_with_square(32)),
    ]
    result = ExtractionResult(frames=frames, fps=1.0, duration_seconds=5.0, sample_rate=1)

    events = VideoProcessor().detect_movement(result)

    assert len(events) == 1
    assert events[0].event_type == "movement"
    assert events[0].duration >= 1.0
    assert events[0].movement_intensity is not None
    assert events[0].peak_movement is not None
    assert events[0].source == "opencv_motion_analyzer"
    assert events[0].confidence_type == "heuristic_score"
