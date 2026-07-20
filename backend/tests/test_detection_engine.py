"""Tests for unified event timeline generation."""

from app.models.schemas import EventDetection
from app.services.detection_engine import DetectionEngine


def test_merge_events_combines_detection_outputs_chronologically():
    movement_events = [
        EventDetection(timestamp=14.0, event_type="movement", confidence=0.82),
        EventDetection(timestamp=31.0, event_type="movement", confidence=0.74),
    ]
    adult_events = [
        EventDetection(timestamp=8.0, event_type="adult_detected", confidence=0.91),
    ]
    crying_events = [
        EventDetection(timestamp=22.0, event_type="cry", confidence=0.88, duration=12.0),
    ]

    timeline = DetectionEngine.merge_events([
        movement_events,
        adult_events,
        crying_events,
    ])

    assert [event.event_type for event in timeline] == [
        "adult_detected",
        "movement",
        "cry",
        "movement",
    ]
    assert [event.timestamp for event in timeline] == [8.0, 14.0, 22.0, 31.0]


def test_merge_events_keeps_all_detector_event_types():
    timeline = DetectionEngine.merge_events([
        [EventDetection(timestamp=3.0, event_type="movement", confidence=0.7)],
        [EventDetection(timestamp=1.0, event_type="adult_detected", confidence=0.9)],
        [EventDetection(timestamp=2.0, event_type="cry", confidence=0.8)],
    ])

    assert {event.event_type for event in timeline} == {"movement", "adult_detected", "cry"}


def test_build_timeline_preserves_sorted_event_order():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=120.0, event_type="movement", confidence=0.7)],
        [EventDetection(timestamp=30.0, event_type="adult_detected", confidence=0.9)],
        [EventDetection(timestamp=75.0, event_type="cry", confidence=0.8)],
    ])

    # No real-world recording start time known: shows elapsed time from the
    # start of the recording rather than a fabricated clock time.
    timeline = DetectionEngine.build_timeline(events)

    assert [item.event_type for item in timeline] == ["adult_detected", "cry", "movement"]
    assert [item.time for item in timeline] == ["0:30", "1:15", "2:00"]


def test_build_timeline_uses_real_recording_start_when_known():
    from datetime import datetime

    events = [EventDetection(timestamp=90.0, event_type="movement", confidence=0.7)]

    timeline = DetectionEngine.build_timeline(events, recording_start=datetime(2026, 7, 20, 20, 5))

    assert timeline[0].time == "20:06"


def test_calculate_statistics_counts_adult_detected_as_caregiver_visit():
    stats = DetectionEngine.calculate_statistics([
        EventDetection(timestamp=30.0, event_type="adult_detected", confidence=0.9),
    ])

    assert stats["caregiver_visits"] == 1
