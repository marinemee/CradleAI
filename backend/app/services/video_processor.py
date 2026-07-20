"""Video processing service.

Reads an uploaded video file, extracts sampled frames, and attaches an
accurate timestamp (seconds into the video) to every frame at extraction
time.
"""
import base64
import json
import subprocess
from dataclasses import dataclass
from datetime import datetime
from typing import List, Optional

import cv2
import numpy as np

from app.models.schemas import EventDetection


def get_recording_start_time(video_path: str) -> Optional[datetime]:
    """Best-effort real-world start time from the video file's own metadata.

    Returns None if ffprobe is unavailable or the file has no
    ``creation_time`` tag -- common for clips that have been re-encoded or
    edited (e.g. run through an online video cutter), since that strips
    container metadata. Callers should treat None as "we don't actually
    know when this was recorded" and show elapsed time instead of
    fabricating a clock time.
    """
    try:
        result = subprocess.run(
            ["ffprobe", "-v", "quiet", "-print_format", "json", "-show_format", video_path],
            capture_output=True,
            text=True,
            timeout=10,
            check=True,
        )
        creation_time = json.loads(result.stdout).get("format", {}).get("tags", {}).get("creation_time")
        if not creation_time:
            return None
        return datetime.fromisoformat(creation_time.replace("Z", "+00:00")).replace(tzinfo=None)
    except Exception:
        return None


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


MOTION_ANALYSIS_MAX_DIMENSION = 240


@dataclass
class MotionSample:
    timestamp: float
    score: float
    diff_score: float
    foreground_score: float
    flow_score: float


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
        instead of decoding every single frame in the video. Motion scoring
        below only ever compares consecutive *sampled* frames, so this is
        safe: no frame the motion scorer needs is ever skipped.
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

    def get_base64_frames_for_ai(
        self, result: ExtractionResult, quality: int = 75, max_dimension: int = 768
    ) -> List[str]:
        """Convert sampled frames to compact base64 JPEGs for GPT-5.6 vision."""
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
        """Detect movement episodes using frame differencing, background
        subtraction, and optical flow, combined into a single smoothed
        motion score per transition and grouped into episodes.

        Emits one EventDetection per episode (not per frame), each carrying
        its duration and intensity so downstream reasoning (see
        sleep_interpreter.py) can distinguish a brief stir from sustained
        activity instead of treating every movement as equally significant.
        """
        frames = result.frames
        if len(frames) < 2:
            return []

        samples = self._score_motion_samples(frames)
        return self._build_movement_episodes(samples)

    def _score_motion_samples(self, frames: List[Frame]) -> List[MotionSample]:
        """Score transitions with frame difference, background subtraction, and optical flow."""
        back_sub = cv2.createBackgroundSubtractorMOG2(
            history=12,
            varThreshold=32,
            detectShadows=False,
        )
        samples: List[MotionSample] = []
        previous_gray = self._preprocess_motion_frame(frames[0].image)
        back_sub.apply(previous_gray, learningRate=0.5)

        for frame in frames[1:]:
            current_gray = self._preprocess_motion_frame(frame.image)
            diff_score = self._frame_difference_score(previous_gray, current_gray)
            foreground_score = self._foreground_score(back_sub, current_gray)
            flow_score = self._optical_flow_score(previous_gray, current_gray)
            score = min(
                1.0,
                (diff_score * 0.35) + (foreground_score * 0.30) + (flow_score * 0.35),
            )

            samples.append(
                MotionSample(
                    timestamp=frame.timestamp,
                    score=round(float(score), 3),
                    diff_score=round(float(diff_score), 3),
                    foreground_score=round(float(foreground_score), 3),
                    flow_score=round(float(flow_score), 3),
                )
            )
            previous_gray = current_gray

        return samples

    @staticmethod
    def _preprocess_motion_frame(image: np.ndarray) -> np.ndarray:
        """Grayscale, downscale to a canonical working resolution, and blur.

        Motion scoring only needs a coarse signal, but
        ``cv2.calcOpticalFlowFarneback`` is dense optical flow: its cost
        scales with pixel count, so running it at full camera resolution
        (measured at ~900ms per 640x480 frame pair here) makes a single
        real recording take minutes-to-hours to process. Capping the
        longest side at MOTION_ANALYSIS_MAX_DIMENSION cuts that to ~20ms
        per pair with no loss of signal, and as a side effect makes the
        composite-score thresholds behave the same regardless of the
        source camera's native resolution.
        """
        gray = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        height, width = gray.shape[:2]
        longest_side = max(height, width)
        if longest_side > MOTION_ANALYSIS_MAX_DIMENSION:
            scale = MOTION_ANALYSIS_MAX_DIMENSION / longest_side
            gray = cv2.resize(
                gray,
                (round(width * scale), round(height * scale)),
                interpolation=cv2.INTER_AREA,
            )
        return cv2.GaussianBlur(gray, (5, 5), 0)

    @staticmethod
    def _frame_difference_score(previous_gray: np.ndarray, current_gray: np.ndarray) -> float:
        diff = cv2.absdiff(previous_gray, current_gray)
        changed_ratio = float(np.mean(diff > 25))
        return min(changed_ratio / 0.08, 1.0)

    @staticmethod
    def _foreground_score(back_sub, current_gray: np.ndarray) -> float:
        fgmask = back_sub.apply(current_gray, learningRate=0.2)
        fgmask = cv2.medianBlur(fgmask, 5)
        foreground_ratio = float(np.mean(fgmask > 0))
        return min(foreground_ratio / 0.10, 1.0)

    @staticmethod
    def _optical_flow_score(previous_gray: np.ndarray, current_gray: np.ndarray) -> float:
        flow = cv2.calcOpticalFlowFarneback(
            previous_gray,
            current_gray,
            None,
            0.5,
            3,
            15,
            3,
            5,
            1.2,
            0,
        )
        magnitude, _ = cv2.cartToPolar(flow[..., 0], flow[..., 1])
        active_ratio = float(np.mean(magnitude > 0.75))
        mean_magnitude = float(np.mean(magnitude))
        return min((active_ratio / 0.08) * 0.7 + (mean_magnitude / 3.0) * 0.3, 1.0)

    @staticmethod
    def _build_movement_episodes(samples: List[MotionSample]) -> List[EventDetection]:
        if not samples:
            return []

        movement_threshold = 0.24
        gap_tolerance_seconds = 4.0
        min_episode_duration = 1.0
        events: List[EventDetection] = []
        current_episode: List[MotionSample] = []
        previous_smoothed_score = 0.0

        for sample in samples:
            smoothed_score = (0.65 * sample.score) + (0.35 * previous_smoothed_score)
            previous_smoothed_score = smoothed_score
            is_moving = smoothed_score >= movement_threshold

            if is_moving:
                current_episode.append(
                    MotionSample(
                        timestamp=sample.timestamp,
                        score=round(float(smoothed_score), 3),
                        diff_score=sample.diff_score,
                        foreground_score=sample.foreground_score,
                        flow_score=sample.flow_score,
                    )
                )
                continue

            if current_episode:
                next_gap = sample.timestamp - current_episode[-1].timestamp
                if next_gap <= gap_tolerance_seconds:
                    continue
                VideoProcessor._append_movement_episode(
                    events,
                    current_episode,
                    min_episode_duration,
                )
                current_episode = []

        if current_episode:
            VideoProcessor._append_movement_episode(events, current_episode, min_episode_duration)

        return events

    @staticmethod
    def _append_movement_episode(
        events: List[EventDetection],
        episode: List[MotionSample],
        min_episode_duration: float,
    ) -> None:
        start_time = episode[0].timestamp
        end_time = episode[-1].timestamp
        duration = max(min_episode_duration, end_time - start_time)
        intensity = sum(sample.score for sample in episode) / len(episode)
        peak_movement = max(sample.score for sample in episode)

        if duration < min_episode_duration and peak_movement < 0.45:
            return

        events.append(
            EventDetection(
                timestamp=start_time,
                event_type="movement",
                confidence=round(float(intensity), 2),
                duration=round(float(duration), 1),
                details=(
                    "Movement episode from background subtraction and optical flow "
                    f"analysis · Peak movement: {peak_movement:.2f}"
                ),
                source="opencv_motion_analyzer",
                movement_intensity=round(float(intensity), 2),
                peak_movement=round(float(peak_movement), 2),
                confidence_type="heuristic_score",
            )
        )

    def get_video_duration(self, video_path: str) -> float:
        cap = cv2.VideoCapture(video_path)
        if not cap.isOpened():
            return 0.0

        fps = cap.get(cv2.CAP_PROP_FPS)
        frame_count = cap.get(cv2.CAP_PROP_FRAME_COUNT)
        cap.release()

        return frame_count / fps if fps > 0 else 0.0
