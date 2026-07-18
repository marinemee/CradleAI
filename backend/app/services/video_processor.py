"""Video processing service.

Reads an uploaded video file, extracts sampled frames, and attaches an
accurate timestamp (seconds into the video) to every frame at extraction
time.
"""
import base64
from dataclasses import dataclass
from typing import List

import cv2
import numpy as np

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
        """Extract every Nth frame from the video.

        Skipped frames are only ``grab()``-ed (cheap: advances the decoder
        without decompressing the image) instead of fully ``read()``, so
        sampling every Nth frame costs roughly 1/N of a full decode pass
        instead of decoding every single frame in the video.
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
                if frame_index % self.frame_sample_rate == 0:
                    read_ok, image = cap.read()
                    if not read_ok:
                        break
                    timestamp = frame_index / safe_fps
                    frames.append(Frame(index=frame_index, timestamp=timestamp, image=image))
                else:
                    read_ok = cap.grab()
                    if not read_ok:
                        break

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

    def get_base64_frames_for_ai(self, result: ExtractionResult, quality: int = 85) -> List[str]:
        """Convert extracted frames to base64 JPEGs for GPT vision."""
        base64_frames: List[str] = []
        encode_params = [cv2.IMWRITE_JPEG_QUALITY, quality]

        for frame in result.frames:
            rgb_image = cv2.cvtColor(frame.image, cv2.COLOR_BGR2RGB)
            success, buffer = cv2.imencode(".jpg", rgb_image, encode_params)
            if success:
                b64 = base64.b64encode(buffer.tobytes()).decode("ascii")
                base64_frames.append(b64)

        return base64_frames

    @staticmethod
    def get_frames_for_analysis(result: ExtractionResult):
        return [(frame.timestamp, frame.image) for frame in result.frames]

    def detect_movement(
        self,
        result: ExtractionResult,
        min_event_gap_seconds: float = 3.0,
    ) -> List[EventDetection]:
        """Detect significant movement between consecutive sampled frames.

        Frames are blurred before differencing and the diff is thresholded
        into a binary mask so single-pixel sensor noise does not register as
        movement; only connected regions above a minimum area count. A
        cooldown between events (min_event_gap_seconds) keeps one sustained
        motion from producing a flood of near-duplicate events.
        """
        frames = result.frames
        if len(frames) < 2:
            return []

        events: List[EventDetection] = []
        min_contour_area = 800  # Ignore small, noisy blobs
        diff_threshold = 25  # Pixel intensity delta considered "changed"
        frame_area = frames[0].image.shape[0] * frames[0].image.shape[1]
        last_event_timestamp = None

        for previous, current in zip(frames, frames[1:]):
            prev_gray = cv2.cvtColor(previous.image, cv2.COLOR_BGR2GRAY)
            curr_gray = cv2.cvtColor(current.image, cv2.COLOR_BGR2GRAY)

            # Blur to smooth out sensor noise before differencing
            prev_blur = cv2.GaussianBlur(prev_gray, (5, 5), 0)
            curr_blur = cv2.GaussianBlur(curr_gray, (5, 5), 0)

            diff = cv2.absdiff(prev_blur, curr_blur)
            _, thresholded = cv2.threshold(diff, diff_threshold, 255, cv2.THRESH_BINARY)
            thresholded = cv2.dilate(thresholded, None, iterations=2)

            contours, _ = cv2.findContours(
                thresholded, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE
            )
            moved_area = sum(
                cv2.contourArea(contour)
                for contour in contours
                if cv2.contourArea(contour) >= min_contour_area
            )

            if moved_area <= 0:
                continue

            timestamp = current.timestamp

            if (
                last_event_timestamp is not None
                and timestamp - last_event_timestamp < min_event_gap_seconds
            ):
                continue

            confidence = min(moved_area / (frame_area * 0.15), 1.0)

            events.append(
                EventDetection(
                    timestamp=timestamp,
                    event_type="movement",
                    confidence=round(confidence, 2),
                    details="Motion detected in frame",
                )
            )
            last_event_timestamp = timestamp

        return events

    def get_video_duration(self, video_path: str) -> float:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()

        return frame_count / fps if fps > 0 else 0.0
