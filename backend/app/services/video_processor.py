"""Video processing service.

Reads an uploaded video file, extracts sampled frames, and attaches an
accurate timestamp (seconds into the video) to every frame at extraction
time.
"""
from dataclasses import dataclass
from typing import List

import cv2
import numpy as np
import base64

from app.models.schemas import EventDetection


@dataclass
class Frame:
    index: int
    timestamp: float
    image: np.ndarray


@dataclass
class ExtractionResult:
    frames: List[Frame]
    fps: float
    duration_seconds: float
    sample_rate: int


class VideoProcessor:
    def __init__(self, frame_sample_rate: int = 2):
        if frame_sample_rate < 1:
            raise ValueError("frame_sample_rate must be >= 1")
        self.frame_sample_rate = frame_sample_rate

    def extract_frames(self, video_path: str) -> ExtractionResult:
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

    def get_base64_frames_for_ai(
        self, result: ExtractionResult, quality: int = 75, max_dimension: int = 768
    ) -> List[str]:
        """Convert sampled frames to compact base64 JPEGs for Gemini vision."""
        base64_frames: List[str] = []
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, quality]

        for frame in result.frames:
            image = frame.image
            height, width = image.shape[:2]
            longest_side = max(height, width)
            if longest_side > max_dimension:
                scale = max_dimension / longest_side
                image = cv2.resize(
                    image,
                    (round(width * scale), round(height * scale)),
                    interpolation=cv2.INTER_AREA,
                )
            success, buffer = cv2.imencode(".jpg", image, encode_params)
            if success:
                b64 = base64.b64encode(buffer.tobytes()).decode("ascii")
                base64_frames.append(b64)

        return base64_frames

    @staticmethod
    def get_frames_for_analysis(result: ExtractionResult):
        return [(frame.timestamp, frame.image) for frame in result.frames]

    def detect_movement(self, result: ExtractionResult) -> List[EventDetection]:
        frames = result.frames
        if len(frames) < 2:
            return []

        events: List[EventDetection] = []
        movement_threshold = 500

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
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()

        return frame_count / fps if fps > 0 else 0.0
