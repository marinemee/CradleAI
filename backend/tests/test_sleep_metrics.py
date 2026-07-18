"""Tests for sleep insight metrics and timeline building (Issue #10)."""
from app.models.schemas import EventDetection
from app.services.detection_engine import DetectionEngine


def _event(event_type, timestamp, confidence=0.9, duration=None, details=None):
    return EventDetection(
        timestamp=timestamp,
        event_type=event_type,
        confidence=confidence,
        duration=duration,
        details=details,
    )


def test_calculate_statistics_counts_each_event_type():
    events = [
        _event("cry", 10, duration=120),
        _event("cry", 200, duration=60),
        _event("movement", 30),
        _event("movement", 60),
        _event("movement", 90),
        _event("adult", 210, duration=240),
        _event("sleep", 0, duration=3600),
    ]

    stats = DetectionEngine.calculate_statistics(events)

    assert stats["crying_episodes"] == 2
    assert stats["total_crying_minutes"] == (120 + 60) / 60
    assert stats["wake_ups"] == 3
    assert stats["caregiver_visits"] == 1
    assert stats["total_sleep_minutes"] == 3600 / 60


def test_calculate_statistics_handles_no_events():
    stats = DetectionEngine.calculate_statistics([])
    assert stats == {
        "total_sleep_minutes": 0,
        "crying_episodes": 0,
        "total_crying_minutes": 0,
        "wake_ups": 0,
        "caregiver_visits": 0,
    }


def test_calculate_statistics_ignores_events_without_duration():
    events = [_event("cry", 10), _event("sleep", 20)]
    stats = DetectionEngine.calculate_statistics(events)
    assert stats["total_crying_minutes"] == 0
    assert stats["total_sleep_minutes"] == 0


def test_build_timeline_orders_and_labels_events():
    events = [_event("movement", 60), _event("cry", 0, duration=30)]
    timeline = DetectionEngine.build_timeline(events, start_time="20:00")

    assert [item.event_type for item in timeline] == ["movement", "cry"]
    assert timeline[0].time == "20:01"
    assert timeline[1].badge_type == "bg-cry"
    assert "Duration: 30.0s" in timeline[1].detail


def test_merge_events_sorts_events_from_all_sources_chronologically():
    events = DetectionEngine.merge_events(
        [
            [_event("movement", 10), _event("movement", 60)],
            [_event("cry", 5)],
            [_event("adult", 30)],
        ]
    )
    assert [(e.event_type, e.timestamp) for e in events] == [
        ("cry", 5),
        ("movement", 10),
        ("adult", 30),
        ("movement", 60),
    ]
