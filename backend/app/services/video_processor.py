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
    
    def detect_movement(self, frames: List[np.ndarray], fps: float) -> List[EventDetection]:
        """
        Detect movement between consecutive frames
        Returns list of movement events
        """
        if len(frames) < 2:
            return []
        
        events = []
        movement_threshold = 500  # Pixel change threshold
        
        for i in range(1, len(frames)):
            prev_gray = cv2.cvtColor(frames[i-1], cv2.COLOR_BGR2GRAY)
            curr_gray = cv2.cvtColor(frames[i], cv2.COLOR_BGR2GRAY)
            
            # Compute difference
            diff = cv2.absdiff(prev_gray, curr_gray)
            movement_pixels = np.sum(diff > 30)  # Threshold for significant change
            
            if movement_pixels > movement_threshold:
                timestamp = (i * self.frame_sample_rate) / fps
                confidence = min(movement_pixels / 5000, 1.0)  # Normalize confidence
                
                events.append(EventDetection(
                    timestamp=timestamp,
                    event_type="movement",
                    confidence=confidence,
                    details="Motion detected in frame",
                    source="opencv",
                ))
        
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
