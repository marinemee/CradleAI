"""Tests for the canonical Event schema (Issue #14)."""
import pytest
from pydantic import ValidationError

from app.models.events import (
    Event,
    EventSource,
    EventType,
    seconds_to_timestamp,
    timestamp_to_seconds,
)


def test_valid_event_serializes_to_spec_json():
    event = Event(
        timestamp="00:01:15",
        event_type="movement_detected",
        confidence=0.91,
        source="opencv",
    )
    assert event.model_dump(mode="json") == {
        "timestamp": "00:01:15",
        "event_type": "movement_detected",
        "confidence": 0.91,
        "source": "opencv",
    }


@pytest.mark.parametrize(
    "bad_timestamp",
    ["1:15", "00:60:00", "00:00:60", "000:00:00", "abc", "00-01-15", "", "00:01"],
)
def test_invalid_timestamp_rejected(bad_timestamp):
    with pytest.raises(ValidationError):
        Event(
            timestamp=bad_timestamp,
            event_type="movement_detected",
            confidence=0.5,
            source="opencv",
        )


@pytest.mark.parametrize("bad_confidence", [-0.01, 1.01, 2, -5])
def test_confidence_out_of_range_rejected(bad_confidence):
    with pytest.raises(ValidationError):
        Event(
            timestamp="00:00:01",
            event_type="crying_detected",
            confidence=bad_confidence,
            source="audio",
        )


def test_unknown_event_type_rejected():
    with pytest.raises(ValidationError):
        Event(
            timestamp="00:00:01",
            event_type="dog_barking",
            confidence=0.5,
            source="audio",
        )


def test_gemini_source_rejected_after_openai_pivot():
    # The project standardises on OpenAI GPT-5.6; "gemini" is no longer valid.
    with pytest.raises(ValidationError):
        Event(
            timestamp="00:00:01",
            event_type="adult_detected",
            confidence=0.5,
            source="gemini",
        )


def test_enum_values_match_spec():
    assert EventType.MOVEMENT_DETECTED == "movement_detected"
    assert EventType.ADULT_DETECTED == "adult_detected"
    assert EventType.CRYING_DETECTED == "crying_detected"
    assert EventSource.OPENCV == "opencv"
    assert EventSource.YOLO == "yolo"
    assert EventSource.AUDIO == "audio"
    assert EventSource.OPENAI == "openai"


@pytest.mark.parametrize(
    "seconds,expected",
    [(0, "00:00:00"), (202, "00:03:22"), (3661, "01:01:01"), (75.9, "00:01:15")],
)
def test_seconds_to_timestamp(seconds, expected):
    assert seconds_to_timestamp(seconds) == expected


@pytest.mark.parametrize(
    "timestamp,expected",
    [("00:00:00", 0.0), ("00:03:22", 202.0), ("01:01:01", 3661.0)],
)
def test_timestamp_to_seconds(timestamp, expected):
    assert timestamp_to_seconds(timestamp) == expected


def test_from_seconds_and_seconds_property_roundtrip():
    event = Event.from_seconds(202, EventType.ADULT_DETECTED, 0.96, EventSource.YOLO)
    assert event.timestamp == "00:03:22"
    assert event.seconds == 202.0


def test_negative_seconds_rejected():
    with pytest.raises(ValueError):
        seconds_to_timestamp(-1)
