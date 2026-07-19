<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
"""OpenAI GPT-5.6 integration for video and event analysis."""
=======
"""Gemini vision integration for video and event analysis."""
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py

import base64
import io
import json
import time
from typing import Any, List, Optional

from PIL import Image

from app.models.schemas import EventDetection

<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
GPT_MODEL = "gpt-5.6"
MAX_VISION_FRAMES = 10
=======
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py

GEMINI_MODEL = "gemini-3.5-flash"
MAX_VISION_FRAMES = 6
MAX_RETRIES = 3


<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
class OpenAIAnalyzer:
    """Handle GPT-5.6 vision and language calls for the analysis pipeline."""
=======
class GeminiAnalyzer:
    """Analyze sampled nursery-camera frames with the Gemini API."""
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py

    def __init__(self, api_key: str, client: Optional[Any] = None):
        self.api_key = api_key
        self.model = GPT_MODEL
        self._client_instance = client

    def _client(self):
        if self._client_instance is not None:
            return self._client_instance
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for AI analysis")

        from openai import OpenAI

        self._client_instance = OpenAI(api_key=self.api_key)
        return self._client_instance

    @staticmethod
<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
    def _data_url(image: str) -> str:
        if image.startswith("data:"):
            return image
        return f"data:image/jpeg;base64,{image}"

    @staticmethod
=======
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py
    def _sample_indices(frame_count: int, limit: int) -> List[int]:
        if frame_count <= limit:
            return list(range(frame_count))
        if limit == 1:
            return [0]
        return [round(index * (frame_count - 1) / (limit - 1)) for index in range(limit)]

    @staticmethod
<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
    def _response_text(response: Any) -> str:
        output_text = getattr(response, "output_text", None)
        if output_text:
            return output_text

        output = getattr(response, "output", None) or []
        for output_item in output:
            for content_item in getattr(output_item, "content", None) or []:
                text = getattr(content_item, "text", None)
                if text:
                    return text
        return ""
=======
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
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py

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
        """Return cry, sleep, and visible movement events inferred from sampled frames."""
        if not frames_base64:
            return []

        safe_fps = fps if fps > 0 else 1.0
        selected_indices = self._sample_indices(len(frames_base64), MAX_VISION_FRAMES)
<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py

        content = [
            {
                "type": "input_text",
                "text": (
                    "Analyze these ordered nursery-camera frames. The frame number and "
                    "approximate timestamp are provided before each image. Detect only "
                    "visible, evidence-based events: crying cues, an adult entering, "
                    "the baby settling/falling asleep, or meaningful movement. Do not "
                    "infer medical conditions. Return an event only when confidence is "
                    "at least 0.55. Use the timestamp of the relevant frame in seconds."
                ),
            }
        ]

        for frame_index in selected_indices:
            timestamp = frame_index * safe_interval / safe_fps
            content.append(
                {
                    "type": "input_text",
                    "text": f"Frame {frame_index + 1}; approximate timestamp {timestamp:.2f}s.",
                }
            )
            content.append(
                {
                    "type": "input_image",
                    "image_url": self._data_url(frames_base64[frame_index]),
                }
            )

        response = self._client().responses.create(
            model=self.model,
            input=[{"role": "user", "content": content}],
            text={
                "format": {
                    "type": "json_schema",
                    "name": "cradle_ai_events",
                    "strict": True,
                    "schema": EVENTS_RESPONSE_SCHEMA,
                }
            },
            max_output_tokens=2000,
        )

        response_text = self._response_text(response)
=======
        parts: List[Any] = [
        "Analyze these ordered nursery-camera frames. Detect only visible, "
        "evidence-based events: a baby settling/falling asleep, "
            "or meaningful movement. Do not infer medical conditions or identify "
            "people. Return JSON only, shaped exactly as {\"events\": [...]}. Each "
        "event must have timestamp (seconds), event_type (sleep or movement), "
            "confidence (0 to 1), duration (number or null), and details (string or null). "
            "Return an event only when confidence is at least 0.55."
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
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py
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
<<<<<<< Updated upstream:backend/app/services/openai_analyzer.py
        """Generate a parent-friendly night summary from detected events."""
        return "Overall a settled night. [GPT-5.6 summary will be generated here]"
=======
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
>>>>>>> Stashed changes:backend/app/services/gemini_analyzer.py

    def calculate_sleep_quality(self, events: List[EventDetection], duration_minutes: float) -> int:
        """Calculate a deterministic 0-100 score from the detected events."""
        score = 85
        if len([event for event in events if event.event_type == "cry"]) > 3:
            score -= 10
        if len([event for event in events if event.event_type == "movement"]) > 5:
            score -= 5
        return max(0, min(100, score))
