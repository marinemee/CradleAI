"""Tests for unified event timeline generation."""

from app.models.schemas import EventDetection
from app.services.detection_engine import DetectionEngine


def test_merge_events_combines_detection_outputs_chronologically():
    movement_events = [
        EventDetection(timestamp=14.0, event_type="movement", confidence=0.82),
        EventDetection(timestamp=31.0, event_type="movement", confidence=0.74),
    ]
    adult_events = [
        EventDetection(timestamp=8.0, event_type="adult", confidence=0.91),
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
        "adult",
        "movement",
        "cry",
        "movement",
    ]
    assert [event.timestamp for event in timeline] == [8.0, 14.0, 22.0, 31.0]


def test_merge_events_keeps_all_detector_event_types():
    timeline = DetectionEngine.merge_events([
        [EventDetection(timestamp=3.0, event_type="movement", confidence=0.7)],
        [EventDetection(timestamp=1.0, event_type="adult", confidence=0.9)],
        [EventDetection(timestamp=2.0, event_type="cry", confidence=0.8)],
    ])

    assert {event.event_type for event in timeline} == {"movement", "adult", "cry"}


def test_build_timeline_preserves_sorted_event_order():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=120.0, event_type="movement", confidence=0.7)],
        [EventDetection(timestamp=30.0, event_type="adult", confidence=0.9)],
        [EventDetection(timestamp=75.0, event_type="cry", confidence=0.8)],
    ])

    timeline = DetectionEngine.build_timeline(events, start_time="20:05")

    assert [item.event_type for item in timeline] == ["adult", "cry", "movement"]
    assert [item.time for item in timeline] == ["20:05", "20:06", "20:07"]


def test_identical_events_merge():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=10.0, event_type="adult", confidence=0.8, source="yolo")],
        [EventDetection(timestamp=10.0, event_type="adult", confidence=0.7, source="openai")],
    ])

    assert len(events) == 1
    assert events[0].timestamp == 10.0
    assert events[0].duration is None
    assert events[0].confidence == 0.8
    assert events[0].sources == ["yolo", "openai"]


def test_overlapping_events_merge():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=10.0, event_type="adult_presence", confidence=0.8, duration=5.0, source="yolo")],
        [EventDetection(timestamp=13.0, event_type="adult", confidence=0.91, duration=7.0, source="openai")],
    ])

    assert len(events) == 1
    assert events[0].event_type == "adult"
    assert events[0].timestamp == 10.0
    assert events[0].duration == 10.0
    assert events[0].confidence == 0.91
    assert events[0].sources == ["yolo", "openai"]


def test_same_event_type_far_apart_stays_separate():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=10.0, event_type="movement", confidence=0.8)],
        [EventDetection(timestamp=20.0, event_type="movement", confidence=0.9)],
    ])

    assert len(events) == 2
    assert [event.timestamp for event in events] == [10.0, 20.0]


def test_different_event_types_do_not_merge():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=10.0, event_type="adult", confidence=0.8)],
        [EventDetection(timestamp=10.0, event_type="movement", confidence=0.9)],
    ])

    assert len(events) == 2
    assert {event.event_type for event in events} == {"adult", "movement"}


def test_merged_event_preserves_highest_confidence():
    events = DetectionEngine.merge_events([
        [EventDetection(timestamp=10.0, event_type="adult_presence", confidence=0.8, duration=2.0)],
        [EventDetection(timestamp=11.0, event_type="adult_presence", confidence=0.95, duration=4.0)],
    ])

    assert len(events) == 1
    assert events[0].event_type == "adult"
    assert events[0].timestamp == 10.0
    assert events[0].duration == 5.0
    assert events[0].confidence == 0.95
