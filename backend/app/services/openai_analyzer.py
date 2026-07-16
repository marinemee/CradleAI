"""OpenAI GPT-5.6 integration for video and event analysis.

Uses OpenAI GPT-5.6 (vision + language) for multi-modal frame analysis and
natural-language night summaries so the project runs entirely on OpenAI models.
"""
from typing import List, Optional

from app.models.schemas import EventDetection

# Vision + language model used across the pipeline.
GPT_MODEL = "gpt-5.6"


class OpenAIAnalyzer:
    """Handles OpenAI GPT-5.6 calls for video analysis and summary generation."""

    def __init__(self, api_key: str):
        self.api_key = api_key
        self.model = GPT_MODEL

    def _client(self):
        """Lazily build an OpenAI client so the package is only needed at call time."""
        from openai import OpenAI

        return OpenAI(api_key=self.api_key)

    def analyze_video_frames(self, frames_base64: List[str], fps: float) -> List[EventDetection]:
        """Send video frames to GPT-5.6 vision for multi-modal analysis.

        Detects crying, movement, adult presence, and sleep state, returning a
        list of ``EventDetection`` objects.
        """
        # TODO: Implement the GPT-5.6 vision call.
        # - Send 5-10 key frames (as image inputs) to GPT-5.6
        # - Ask for structured JSON: detected events, confidence, timestamps
        # - Parse into EventDetection objects
        print(f"[Placeholder] Sending {len(frames_base64)} frames to GPT-5.6 for analysis")
        return []

    def generate_summary(
        self, events: List[EventDetection], stats: dict, audio_path: Optional[str] = None
    ) -> str:
        """Generate a warm, parent-friendly night summary with GPT-5.6."""
        # TODO: Call GPT-5.6 with the event timeline + stats and return a short,
        # natural summary like the example shown in the dashboard UI.
        summary = "Overall a settled night. [GPT-5.6 summary will be generated here]"
        return summary

    def calculate_sleep_quality(self, events: List[EventDetection], duration_minutes: float) -> int:
        """Calculate a 0-100 sleep quality score from detected events.

        Based on crying duration/frequency, movement, and adult interventions.
        """
        score = 85  # Baseline

        cry_events = [e for e in events if e.event_type == "cry"]
        movement_events = [e for e in events if e.event_type == "movement"]
        adult_events = [e for e in events if e.event_type == "adult"]

        if len(cry_events) > 3:
            score -= 10
        if len(movement_events) > 5:
            score -= 5
        if len(adult_events) > 2:
            score -= 5

        return max(0, min(100, score))
