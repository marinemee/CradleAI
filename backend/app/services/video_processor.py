"""Video processing service - extract frames and detect movement"""
import cv2
import numpy as np
from typing import List, Tuple
from app.models.schemas import EventDetection
import os


class VideoProcessor:
    """Handles video frame extraction and basic movement detection"""
    
    def __init__(self, frame_sample_rate: int = 2):
        self.frame_sample_rate = frame_sample_rate
    
    def extract_frames(self, video_path: str) -> Tuple[List[np.ndarray], float]:
        """
        Extract frames from video at sample rate
        Returns: (frames, fps)
        """
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            raise ValueError(f"Cannot open video: {video_path}")
        
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = 0
        sampled_frames = []
        
        while True:
            ret, frame = cap.read()
            if not ret:
                break
            
            if frame_count % self.frame_sample_rate == 0:
                sampled_frames.append(frame)
            frame_count += 1
        
        cap.release()
        return sampled_frames, fps
    
    def detect_movement(
        self,
        frames: List[np.ndarray],
        fps: float,
        min_event_gap_seconds: float = 3.0,
    ) -> List[EventDetection]:
        """
        Detect significant movement between consecutive frames.

        Frames are blurred before differencing and the diff is thresholded
        into a binary mask so single-pixel sensor noise does not register as
        movement; only connected regions above a minimum area count. A
        cooldown between events (min_event_gap_seconds) keeps one sustained
        motion from producing a flood of near-duplicate events.

        Returns list of movement events.
        """
        if len(frames) < 2 or fps <= 0:
            return []

        events: List[EventDetection] = []
        min_contour_area = 800  # Ignore small, noisy blobs
        diff_threshold = 25  # Pixel intensity delta considered "changed"
        frame_area = frames[0].shape[0] * frames[0].shape[1]
        last_event_timestamp = None

        for i in range(1, len(frames)):
            prev_gray = cv2.cvtColor(frames[i - 1], cv2.COLOR_BGR2GRAY)
            curr_gray = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)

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

            timestamp = (i * self.frame_sample_rate) / fps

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
        """Get video duration in seconds"""
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0
        
        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()
        
        return frame_count / fps if fps > 0 else 0
