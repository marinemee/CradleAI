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

    timeline = DetectionEngine.build_timeline(events, start_time="20:05")

    assert [item.event_type for item in timeline] == ["adult_detected", "cry", "movement"]
    assert [item.time for item in timeline] == ["20:05", "20:06", "20:07"]


def test_calculate_statistics_counts_adult_detected_as_caregiver_visit():
    stats = DetectionEngine.calculate_statistics([
        EventDetection(timestamp=30.0, event_type="adult_detected", confidence=0.9),
    ])

    assert stats["caregiver_visits"] == 1


def test_movement_episode_is_not_counted_as_wake_up_by_itself():
    stats = DetectionEngine.calculate_statistics([
        EventDetection(
            timestamp=30.0,
            event_type="movement",
            confidence=0.4,
            duration=3.0,
            movement_intensity=0.4,
        ),
    ])

    assert stats["movement_episodes"] == 1
    assert stats["wake_ups"] == 0


def test_wake_likelihood_created_from_sustained_movement_and_cry_context():
    events = DetectionEngine.merge_events([
        [
            EventDetection(
                timestamp=40.0,
                event_type="movement",
                confidence=0.7,
                duration=18.0,
                movement_intensity=0.7,
            )
        ],
        [
            EventDetection(
                timestamp=48.0,
                event_type="crying_likelihood",
                confidence=0.82,
                duration=8.0,
                cry_likelihood=0.82,
            )
        ],
    ])

    wake_events = [event for event in events if event.event_type == "wake_up_likelihood"]

    assert len(wake_events) == 1
    assert wake_events[0].wake_likelihood is not None
    assert wake_events[0].wake_likelihood >= 0.55
    assert wake_events[0].baby_state in {"RESTLESS", "AWAKE"}


def test_temporal_context_links_movement_cry_likelihood_and_caregiver_visit():
    context = DetectionEngine.build_temporal_context([
        EventDetection(timestamp=42.0, event_type="movement", confidence=0.7),
        EventDetection(
            timestamp=48.0,
            event_type="crying_likelihood",
            confidence=0.82,
            cry_likelihood=0.82,
            confidence_type="heuristic_score",
        ),
        EventDetection(timestamp=55.0, event_type="adult_detected", confidence=0.9),
    ])

    assert context == [
        "Audio cry likelihood increased after increased movement followed by a caregiver visit at 48s."
    ]
