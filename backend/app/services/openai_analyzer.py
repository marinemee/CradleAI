"""OpenAI GPT-5.6 integration for video and event analysis."""

import json
from typing import Any, List, Optional

from app.models.schemas import EventDetection

GPT_MODEL = "gpt-5.6"
MAX_VISION_FRAMES = 10

EVENTS_RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "events": {
            "type": "array",
            "items": {
                "type": "object",
                "properties": {
                    "timestamp": {"type": "number"},
                    "event_type": {
                        "type": "string",
                        "enum": ["cry", "adult", "sleep", "movement"],
                    },
                    "confidence": {"type": "number"},
                    "duration": {"type": ["number", "null"]},
                    "details": {"type": ["string", "null"]},
                },
                "required": [
                    "timestamp",
                    "event_type",
                    "confidence",
                    "duration",
                    "details",
                ],
                "additionalProperties": False,
            },
        }
    },
    "required": ["events"],
    "additionalProperties": False,
}


class OpenAIAnalyzer:
    """Handle GPT-5.6 vision and language calls for the analysis pipeline."""

    def __init__(self, api_key: str, client: Optional[Any] = None):
        self.api_key = api_key
        self.model = GPT_MODEL
        self._client_instance = client

    def _client(self):
        """Build the SDK client lazily so imports and offline tests stay lightweight."""
        if self._client_instance is not None:
            return self._client_instance
        if not self.api_key:
            raise ValueError("OPENAI_API_KEY is required for AI analysis")

        from openai import OpenAI

        self._client_instance = OpenAI(api_key=self.api_key)
        return self._client_instance

    @staticmethod
    def _data_url(image: str) -> str:
        if image.startswith("data:"):
            return image
        return f"data:image/jpeg;base64,{image}"

    @staticmethod
    def _sample_indices(frame_count: int, limit: int) -> List[int]:
        if frame_count <= limit:
            return list(range(frame_count))
        if limit == 1:
            return [0]
        return [round(index * (frame_count - 1) / (limit - 1)) for index in range(limit)]

    @staticmethod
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

    def analyze_video_frames(
        self,
        frames_base64: List[str],
        fps: float,
        frame_interval: int = 1,
    ) -> List[EventDetection]:
        """Analyze sampled JPEG frames and return normalized timeline events."""
        if not frames_base64:
            return []

        safe_fps = fps if fps > 0 else 1.0
        safe_interval = max(frame_interval, 1)
        selected_indices = self._sample_indices(len(frames_base64), MAX_VISION_FRAMES)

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
        if not response_text:
            return []

        payload = json.loads(response_text)
        events = payload.get("events", []) if isinstance(payload, dict) else []
        normalized_events = []

        for raw_event in events:
            try:
                timestamp = max(0.0, float(raw_event["timestamp"]))
                confidence = min(1.0, max(0.0, float(raw_event["confidence"])))
                duration = raw_event.get("duration")
                if duration is not None:
                    duration = max(0.0, float(duration))

                normalized_events.append(
                    EventDetection(
                        timestamp=timestamp,
                        event_type=str(raw_event["event_type"]),
                        confidence=confidence,
                        duration=duration,
                        details=raw_event.get("details"),
                    )
                )
            except (KeyError, TypeError, ValueError):
                continue

        return normalized_events

    def generate_summary(
        self, events: List[EventDetection], stats: dict, audio_path: Optional[str] = None
    ) -> str:
        """Generate a parent-friendly night summary from detected events."""
        return "Overall a settled night. [GPT-5.6 summary will be generated here]"

    def calculate_sleep_quality(self, events: List[EventDetection], duration_minutes: float) -> int:
        """Calculate a 0-100 sleep quality score from detected events."""
        score = 85

        # Match both spellings each detector emits ("adult" from GPT vision,
        # "adult_detected" from YOLO), mirroring DetectionEngine's handling.
        cry_events = [e for e in events if e.event_type in {"cry", "crying_detected"}]
        movement_events = [e for e in events if e.event_type in {"movement", "movement_detected"}]
        adult_events = [e for e in events if e.event_type in {"adult", "adult_detected"}]

        if len(cry_events) > 3:
            score -= 10
        if len(movement_events) > 5:
            score -= 5
        if len(adult_events) > 2:
            score -= 5

        return max(0, min(100, score))
