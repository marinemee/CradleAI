"""Offline tests for the GPT-5.6 analyzer: summary wiring, fallbacks, vision parsing."""
import json

import pytest

from app.models.schemas import EventDetection
from app.services.openai_analyzer import OpenAIAnalyzer


class FakeResponse:
    def __init__(self, output_text):
        self.output_text = output_text


class FakeResponses:
    def __init__(self, output_text=None, error=None):
        self.output_text = output_text
        self.error = error
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error:
            raise self.error
        return FakeResponse(self.output_text)


class FakeClient:
    def __init__(self, output_text=None, error=None):
        self.responses = FakeResponses(output_text=output_text, error=error)


STATS = {
    "total_sleep_minutes": 462,
    "crying_episodes": 2,
    "total_crying_minutes": 8.2,
    "wake_ups": 5,
    "caregiver_visits": 1,
}


def test_summary_without_key_uses_fallback():
    analyzer = OpenAIAnalyzer(api_key="")
    summary = analyzer.generate_summary([], STATS)
    assert "7h 42m" in summary
    assert "2 crying episodes" in summary
    assert "GPT-5.6 narrative unavailable" in summary


def test_summary_uses_model_text_when_client_available():
    client = FakeClient(output_text="A calm night overall with two brief cries.")
    analyzer = OpenAIAnalyzer(api_key="test", client=client)
    summary = analyzer.generate_summary(
        [EventDetection(timestamp=10, event_type="cry", confidence=0.9, duration=30)], STATS
    )
    assert summary == "A calm night overall with two brief cries."
    assert client.responses.calls[0]["model"] == "gpt-5.6"
    prompt = client.responses.calls[0]["input"][0]["content"][0]["text"]
    assert "cry at 10s for 30s" in prompt


def test_summary_falls_back_when_api_call_fails():
    client = FakeClient(error=RuntimeError("rate limited"))
    analyzer = OpenAIAnalyzer(api_key="test", client=client)
    summary = analyzer.generate_summary([], STATS)
    assert "GPT-5.6 narrative unavailable" in summary


def test_vision_without_key_returns_empty_instead_of_raising():
    analyzer = OpenAIAnalyzer(api_key="")
    assert analyzer.analyze_video_frames(["abc"], fps=10.0) == []


def test_vision_api_failure_degrades_to_empty():
    client = FakeClient(error=RuntimeError("boom"))
    analyzer = OpenAIAnalyzer(api_key="test", client=client)
    assert analyzer.analyze_video_frames(["abc"], fps=10.0) == []


def test_vision_parses_valid_events_and_clamps_bad_values():
    payload = {
        "events": [
            {"timestamp": 12.0, "event_type": "adult", "confidence": 0.96,
             "duration": None, "details": "adult leaning over crib"},
            {"timestamp": -5.0, "event_type": "cry", "confidence": 1.7,
             "duration": 20.0, "details": None},
            {"timestamp": "bad", "event_type": "cry", "confidence": 0.9,
             "duration": None, "details": None},
        ]
    }
    client = FakeClient(output_text=json.dumps(payload))
    analyzer = OpenAIAnalyzer(api_key="test", client=client)
    events = analyzer.analyze_video_frames(["abc"], fps=10.0)

    assert len(events) == 2
    assert events[0].event_type == "adult"
    assert events[0].details == "adult leaning over crib"
    assert events[1].timestamp == 0.0  # negative clamped
    assert events[1].confidence == 1.0  # >1 clamped


def test_vision_non_json_output_degrades_to_empty():
    client = FakeClient(output_text="sorry, I cannot help with that")
    analyzer = OpenAIAnalyzer(api_key="test", client=client)
    assert analyzer.analyze_video_frames(["abc"], fps=10.0) == []


def test_sleep_quality_counts_both_adult_spellings():
    analyzer = OpenAIAnalyzer(api_key="")
    events = [
        EventDetection(timestamp=t, event_type="adult_detected", confidence=0.9)
        for t in (10, 200, 400)
    ]
    score_with_yolo_events = analyzer.calculate_sleep_quality(events, 480)
    assert score_with_yolo_events == 80  # 85 minus 5 for >2 adult events
