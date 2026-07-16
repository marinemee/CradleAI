"""
Cradle AI — Canonical Event Schema (Issue #14).

Single source of truth for the event format shared across every component:

* Motion Detection (OpenCV)        -> source "opencv"
* Adult Detection (YOLO / Vision)  -> source "yolo" / "openai"
* Crying Detection (Audio)         -> source "audio"
* Event Processing Engine          -> consumes / merges Events
* GPT-5.6 Summary Generator        -> consumes Events, source "openai"
* Frontend Dashboard               -> renders Events

Every detection module MUST emit ``Event`` objects (or their JSON via
``event.model_dump(mode="json")``) so that downstream consumers can rely on
exactly one shape. See ``docs/EVENT_SCHEMA.md`` for the human-readable spec.
"""
from __future__ import annotations

import re
from enum import Enum

from pydantic import BaseModel, Field, field_validator

# HH:MM:SS with minutes/seconds constrained to 00-59, e.g. "00:03:22".
_TIMESTAMP_RE = re.compile(r"^(\d{2}):([0-5]\d):([0-5]\d)$")


class EventType(str, Enum):
    """What was detected. Additional types may be added as detectors grow."""

    MOVEMENT_DETECTED = "movement_detected"
    ADULT_DETECTED = "adult_detected"
    CRYING_DETECTED = "crying_detected"


class EventSource(str, Enum):
    """Which subsystem produced the event (used for debugging / tracing).

    Note: the project uses OpenAI GPT-5.6 for vision + summary, so the
    LLM/vision source is ``openai`` (this replaces the earlier ``gemini``).
    """

    OPENCV = "opencv"  # frame-diff motion detection
    YOLO = "yolo"      # person / adult detection
    AUDIO = "audio"    # crying / audio analysis
    OPENAI = "openai"  # GPT-5.6 vision + summary


class Event(BaseModel):
    """A single detected event — THE shared contract between all components.

    Example::

        {
            "timestamp": "00:01:15",
            "event_type": "movement_detected",
            "confidence": 0.91,
            "source": "opencv"
        }
    """

    timestamp: str = Field(
        ...,
        description="Where the event occurs in the video, formatted HH:MM:SS.",
        examples=["00:03:22"],
    )
    event_type: EventType = Field(..., description="What was detected.")
    confidence: float = Field(
        ...,
        ge=0.0,
        le=1.0,
        description="Model confidence in the detection, from 0.0 to 1.0.",
    )
    source: EventSource = Field(
        ..., description="Subsystem that generated the event."
    )

    @field_validator("timestamp")
    @classmethod
    def _validate_timestamp(cls, value: str) -> str:
        if not _TIMESTAMP_RE.match(value):
            raise ValueError(
                f"timestamp must be formatted HH:MM:SS (got {value!r})"
            )
        return value

    @classmethod
    def from_seconds(
        cls,
        seconds: float,
        event_type: "EventType | str",
        confidence: float,
        source: "EventSource | str",
    ) -> "Event":
        """Build an ``Event`` from an offset in seconds.

        Detectors typically work with float offsets; this converts to the
        canonical HH:MM:SS timestamp for you.
        """
        return cls(
            timestamp=seconds_to_timestamp(seconds),
            event_type=event_type,
            confidence=confidence,
            source=source,
        )

    @property
    def seconds(self) -> float:
        """The timestamp expressed as seconds from the start of the video."""
        return timestamp_to_seconds(self.timestamp)


def seconds_to_timestamp(seconds: float) -> str:
    """Convert an offset in seconds to an ``HH:MM:SS`` string.

    >>> seconds_to_timestamp(202)
    '00:03:22'
    """
    if seconds < 0:
        raise ValueError(f"seconds must be non-negative (got {seconds})")
    total = int(seconds)
    hours, remainder = divmod(total, 3600)
    minutes, secs = divmod(remainder, 60)
    return f"{hours:02d}:{minutes:02d}:{secs:02d}"


def timestamp_to_seconds(timestamp: str) -> float:
    """Convert an ``HH:MM:SS`` string to seconds from the start of the video.

    >>> timestamp_to_seconds("00:03:22")
    202.0
    """
    match = _TIMESTAMP_RE.match(timestamp)
    if not match:
        raise ValueError(
            f"timestamp must be formatted HH:MM:SS (got {timestamp!r})"
        )
    hours, minutes, secs = (int(group) for group in match.groups())
    return float(hours * 3600 + minutes * 60 + secs)


__all__ = [
    "Event",
    "EventType",
    "EventSource",
    "seconds_to_timestamp",
    "timestamp_to_seconds",
]
