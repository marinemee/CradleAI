"""Gemini vision integration for video and event analysis."""

import base64
import io
import json
import time
from typing import Any, List, Optional

from PIL import Image

from app.models.schemas import EventDetection


GEMINI_MODEL = "gemini-3.5-flash"
MAX_VISION_FRAMES = 6
MAX_RETRIES = 3


class GeminiAnalyzer:
    """Analyze sampled nursery-camera frames with the Gemini API."""

    def __init__(self, api_key: str, client: Optional[Any] = None):
        self.api_key = api_key
        self.model = GEMINI_MODEL
        self._client_instance = client

    def _client(self):
        if self._client_instance is not None:
            return self._client_instance
        if not self.api_key:
            raise ValueError("GEMINI_API_KEY is required for AI analysis")

        import google.generativeai as genai

        genai.configure(api_key=self.api_key)
        self._client_instance = genai.GenerativeModel(self.model)
        return self._client_instance

    @staticmethod
    def _sample_indices(frame_count: int, limit: int) -> List[int]:
        if frame_count <= limit:
            return list(range(frame_count))
        if limit == 1:
            return [0]
        return [round(index * (frame_count - 1) / (limit - 1)) for index in range(limit)]

    @staticmethod
    def _parse_json(response_text: str) -> dict:
        """Accept JSON even if Gemini wraps it in a Markdown code fence."""
        text = response_text.strip()
        if text.startswith("```"):
            text = text.split("\n", 1)[1] if "\n" in text else ""
            if text.rstrip().endswith("```"):
                text = text.rstrip()[:-3]
        payload = json.loads(text.strip())
        return payload if isinstance(payload, dict) else {}

    @staticmethod
    def _is_transient_error(error: Exception) -> bool:
        message = str(error).lower()
        return any(
            indicator in message
            for indicator in ("504", "deadline exceeded", "stream removed", "503", "unavailable")
        )

    def _generate_content(self, content: Any, generation_config: dict):
        """Retry only temporary Gemini service failures with short backoff."""
        for attempt in range(MAX_RETRIES):
            try:
                return self._client().generate_content(content, generation_config=generation_config)
            except Exception as error:
                if not self._is_transient_error(error) or attempt == MAX_RETRIES - 1:
                    raise
                time.sleep(2**attempt)

    def analyze_video_frames(self, frames_base64: List[str], fps: float) -> List[EventDetection]:
        """Return sleep and visible movement events inferred from sampled frames."""
        if not frames_base64:
            return []

        safe_fps = fps if fps > 0 else 1.0
        selected_indices = self._sample_indices(len(frames_base64), MAX_VISION_FRAMES)
        parts: List[Any] = [
            "Analyze these ordered nursery-camera frames. Detect only visible, "
            "evidence-based events: a baby settling/falling asleep, "
            "or meaningful movement. Do not infer crying from frames, do not infer "
            "medical conditions, and do not identify people. Return JSON only, shaped "
            "exactly as {\"events\": [...]}. Each event must have timestamp (seconds), "
            "event_type (sleep or movement), confidence (0 to 1), duration (number or null), "
            "and details (string or null). Return an event only when confidence is at least 0.55."
        ]

        for frame_index in selected_indices:
            timestamp = frame_index / safe_fps
            parts.append(f"Frame {frame_index + 1}; approximate timestamp {timestamp:.2f}s.")
            raw_image = base64.b64decode(frames_base64[frame_index])
            image = Image.open(io.BytesIO(raw_image))
            image.load()
            parts.append(image)

        response = self._generate_content(parts, generation_config={"temperature": 0.2})
        response_text = getattr(response, "text", "") or ""
        if not response_text:
            return []

        payload = self._parse_json(response_text)
        events = []
        for raw_event in payload.get("events", []):
            try:
                event_type = str(raw_event["event_type"])
                if event_type not in {"sleep", "movement"}:
                    continue
                duration = raw_event.get("duration")
                events.append(EventDetection(
                    timestamp=max(0.0, float(raw_event["timestamp"])),
                    event_type=event_type,
                    confidence=min(1.0, max(0.0, float(raw_event["confidence"]))),
                    duration=max(0.0, float(duration)) if duration is not None else None,
                    details=raw_event.get("details"),
                    source="gemini_vision",
                ))
            except (KeyError, TypeError, ValueError):
                continue
        return events

    def generate_summary(
        self,
        events: List[EventDetection],
        stats: dict,
        temporal_context: Optional[List[str]] = None,
        audio_path: Optional[str] = None,
    ) -> str:
        """Generate a concise parent-friendly summary from detected event data."""
        prompt = (
            "Write a warm, concise nursery-monitoring summary based only on this "
            f"event data: {json.dumps([event.model_dump() for event in events])}. "
            f"Temporal context: {json.dumps(temporal_context or [])}. "
            f"Statistics: {json.dumps(stats)}. Do not make medical claims. "
            "Describe cry events as audio-based cry likelihood, never as a diagnosis."
        )
        response = self._generate_content(prompt, generation_config={"temperature": 0.3})
        return (getattr(response, "text", "") or "Overall a settled night.").strip()

    def calculate_sleep_quality(self, events: List[EventDetection], duration_minutes: float) -> int:
        """Calculate a deterministic 0-100 score from the detected events."""
        score = 85
        cry_events = [
            event for event in events
            if event.event_type in {"cry", "crying_likelihood"}
        ]
        if len(cry_events) > 3:
            score -= 10
        if len([event for event in events if event.event_type == "movement"]) > 5:
            score -= 5
        return max(0, min(100, score))
