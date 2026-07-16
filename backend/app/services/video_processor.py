"""Video processing service.

Reads an uploaded video file, extracts sampled frames, and attaches an
accurate timestamp (seconds into the video) to every frame at extraction
time. Downstream analysis (movement detection, GPT vision analysis) then
gets frames that are already timestamped and ready to use directly --
no re-deriving timing from frame index + sample rate + fps elsewhere,
which is easy to get subtly wrong or out of sync.
"""
from dataclasses import dataclass
from typing import List

import cv2
import numpy as np

from app.models.schemas import EventDetection


@dataclass
class Frame:
    """A single extracted frame, ready to hand off for analysis."""
    index: int          # this frame's position in the ORIGINAL (unsampled) video
    timestamp: float    # seconds into the video -- computed once, here, from fps
    image: np.ndarray   # raw BGR image data (OpenCV format)


@dataclass
class ExtractionResult:
    """Everything downstream analysis needs from one processed video."""
    frames: List[Frame]
    fps: float
    duration_seconds: float
    sample_rate: int


class VideoProcessor:
    """Handles reading a video file and extracting timestamped frames."""

    def __init__(self, frame_sample_rate: int = 2):
        """
        frame_sample_rate: keep every Nth frame (e.g. 2 = every other frame).
        Higher = fewer frames = faster/cheaper analysis, lower time resolution.
        """
        if frame_sample_rate < 1:
            raise ValueError("frame_sample_rate must be >= 1")
        self.frame_sample_rate = frame_sample_rate

    def extract_frames(self, video_path: str) -> ExtractionResult:
        """
        Read the uploaded video and extract frames at the configured sample rate.

        Each returned Frame already carries its own timestamp, so it's ready
        to pass straight to an analysis step -- no further fps/index math
        needed, and no risk of that math disagreeing between two different
        downstream services.
        """
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {video_path}")

        fps = cap.get(cv2.CAP_PROP_FPS)
        safe_fps = fps if fps and fps > 0 else 1.0
        reported_frame_count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT))

        frames: List[Frame] = []
        frame_index = 0

        try:
            while True:
                read_ok, image = cap.read()
                if not read_ok:
                    break

                if frame_index % self.frame_sample_rate == 0:
                    timestamp = frame_index / safe_fps
                    frames.append(Frame(index=frame_index, timestamp=timestamp, image=image))

                frame_index += 1
        finally:
            cap.release()

        # Some containers report an unreliable CAP_PROP_FRAME_COUNT; fall back
        # to the number of frames we actually read.
        total_frames = reported_frame_count if reported_frame_count > 0 else frame_index
        duration_seconds = total_frames / safe_fps if safe_fps > 0 else 0.0

        if not frames:
            raise ValueError(f"No frames could be extracted from: {video_path}")

        return ExtractionResult(
            frames=frames,
            fps=fps,
            duration_seconds=duration_seconds,
            sample_rate=self.frame_sample_rate,
        )

    @staticmethod
    def get_frames_for_analysis(result: ExtractionResult):
        """
        Convenience accessor for analysis steps that just want ordered
        (timestamp, image) pairs, without needing to know about the Frame
        dataclass or do any fps/index math themselves.
        """
        return [(frame.timestamp, frame.image) for frame in result.frames]

    def detect_movement(self, result: ExtractionResult) -> List[EventDetection]:
        """
        Detect movement between consecutive sampled frames.

        Uses each frame's own stored timestamp directly -- never recomputes
        it -- so movement events always line up exactly with the frame that
        triggered them.
        """
        frames = result.frames
        if len(frames) < 2:
            return []

        events: List[EventDetection] = []
        movement_threshold = 500  # pixel-change threshold

        for previous, current in zip(frames, frames[1:]):
            prev_gray = cv2.cvtColor(previous.image, cv2.COLOR_BGR2GRAY)
            curr_gray = cv2.cvtColor(current.image, cv2.COLOR_BGR2GRAY)

            diff = cv2.absdiff(prev_gray, curr_gray)
            movement_pixels = int(np.sum(diff > 30))

            if movement_pixels > movement_threshold:
                confidence = min(movement_pixels / 5000, 1.0)
                events.append(
                    EventDetection(
                        timestamp=current.timestamp,
                        event_type="movement",
                        confidence=confidence,
                        details="Motion detected in frame",
                    )
                )

        return events

    def get_video_duration(self, video_path: str) -> float:
        """Get video duration in seconds without extracting any frames."""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()

        return frame_count / fps if fps > 0 else 0.0