"""Scenario tests for the sleep interpreter.

Each test simulates a realistic night pattern with synthetic detector
output and checks that the interpreter reaches the conclusions a parent
would expect: visits grouped, wake-ups separated from restlessness,
noise suppressed, sleep time computed, and correlations surfaced.
"""
from app.models.schemas import EventDetection
from app.services.sleep_interpreter import SleepInterpreter

NIGHT = 8 * 3600  # 8-hour recording


def _movement(t, confidence=0.7):
    return EventDetection(timestamp=t, event_type="movement", confidence=confidence)


def _adult(t, confidence=0.9):
    return EventDetection(timestamp=t, event_type="adult_detected", confidence=confidence)


def _cry(t, duration=60.0, confidence=0.85):
    return EventDetection(timestamp=t, event_type="cry", confidence=confidence, duration=duration)


def interpret(events, duration=NIGHT):
    return SleepInterpreter().interpret(events, duration)


def test_calm_night_has_no_wake_ups_and_full_sleep():
    # Two isolated stirs hours apart: normal sleep movement, not wake-ups.
    result = interpret([_movement(3600), _movement(18000)])

    assert result.stats["wake_ups"] == 0
    assert result.stats["restless_events"] == 2
    assert result.stats["caregiver_visits"] == 0
    # Restlessness alone does not deduct sleep time.
    assert result.stats["total_sleep_minutes"] == NIGHT / 60
    assert "No full wake-ups detected" in result.insights


def test_sustained_movement_cluster_is_a_wake_up():
    # Five bursts across 2 minutes: sustained activity, a real wake-up.
    times = [7200, 7230, 7260, 7290, 7320]
    result = interpret([_movement(t) for t in times])

    assert result.stats["wake_ups"] == 1
    assert result.stats["restless_events"] == 0
    wake = next(e for e in result.timeline_events if e.event_type == "wake_up")
    assert "5 bursts" in wake.details
    # Sleep time drops by the awake interval plus the resettle buffer.
    assert result.stats["total_sleep_minutes"] < NIGHT / 60


def test_single_long_episode_is_a_wake_up_on_its_own():
    # video_processor now emits one well-formed episode per sustained burst
    # (not many raw frame events), so a single 25s episode is itself
    # sufficient evidence of a wake-up, without needing 3+ separate bursts.
    long_episode = EventDetection(
        timestamp=7200, event_type="movement", confidence=0.6, duration=25.0
    )
    result = interpret([long_episode])

    assert result.stats["wake_ups"] == 1
    assert result.stats["restless_events"] == 0


def test_single_movement_with_crying_is_a_wake_up():
    # Movement is weak evidence alone but crying corroborates the wake-up.
    result = interpret([_movement(7200), _cry(7220, duration=90)])

    assert result.stats["wake_ups"] == 1
    wake = next(e for e in result.timeline_events if e.event_type == "wake_up")
    assert "with crying" in wake.details


def test_adult_sightings_group_into_single_visit_with_response_insight():
    # Crying starts, then a caregiver appears in 4 consecutive YOLO pings.
    events = [
        _cry(10000, duration=120),
        _adult(10040), _adult(10055), _adult(10070), _adult(10090),
    ]
    result = interpret(events)

    assert result.stats["caregiver_visits"] == 1
    visit = next(e for e in result.timeline_events if e.event_type == "caregiver_visit")
    assert "responded 40s after crying began" in visit.details
    assert any("Caregiver responded 40s" in line for line in result.insights)


def test_separate_visits_when_sightings_far_apart():
    result = interpret([_adult(1000), _adult(9000)])
    assert result.stats["caregiver_visits"] == 2


def test_unattended_cry_marked_self_settled():
    result = interpret([_cry(5000, duration=180)])

    cry = next(e for e in result.timeline_events if e.event_type == "cry")
    assert "self-settled" in cry.details
    assert any("self-settled" in line for line in result.insights)
    assert result.stats["crying_episodes"] == 1
    assert result.stats["total_crying_minutes"] == 3.0


def test_cry_bursts_merge_into_one_episode():
    # Audio detector reports crying in three bursts 20s apart: one episode.
    result = interpret([_cry(5000, 30), _cry(5050, 30), _cry(5100, 30)])
    assert result.stats["crying_episodes"] == 1


def test_low_confidence_cry_without_corroboration_is_dropped():
    result = interpret([_cry(5000, duration=10, confidence=0.3)])
    assert result.stats["crying_episodes"] == 0


def test_low_confidence_cry_with_movement_nearby_is_kept():
    result = interpret([
        _cry(5000, duration=10, confidence=0.3),
        _movement(5010),
    ])
    assert result.stats["crying_episodes"] == 1


def test_moderate_intensity_movement_episode_is_not_dropped_as_unreliable():
    # video_processor's episode confidence is average intensity, not
    # detection certainty: a real, already-gated episode can legitimately
    # score well under the interpreter's LOW_CONFIDENCE floor. Regression
    # test for a bug caught by live end-to-end testing, not unit tests
    # (every other test here happens to use confidence >= 0.7): a real 15s
    # motion episode scoring 0.31 average intensity was silently dropped
    # before this fix, producing an empty timeline for a video with
    # obvious, sustained motion.
    episode = EventDetection(
        timestamp=7200,
        event_type="movement",
        confidence=0.31,
        duration=15.0,
        confidence_type="heuristic_score",
    )
    result = interpret([episode])
    assert result.stats["wake_ups"] + result.stats["restless_events"] == 1
    assert len(result.timeline_events) == 1


def test_single_episode_spanning_wake_threshold_is_a_wake_up_even_alone():
    episode = EventDetection(
        timestamp=7200,
        event_type="movement",
        confidence=0.31,
        duration=25.0,
        confidence_type="heuristic_score",
    )
    result = interpret([episode])
    assert result.stats["wake_ups"] == 1


def test_sleep_resume_event_emitted_after_wake():
    times = [7200, 7230, 7260, 7290, 7320]
    result = interpret([_movement(t) for t in times])

    resume = [e for e in result.timeline_events if e.event_type == "sleep"]
    assert len(resume) == 1
    assert "Back to sleep" in resume[0].details


def test_stats_keep_expected_keys_for_db_columns():
    result = interpret([])
    for key in (
        "total_sleep_minutes", "crying_episodes", "total_crying_minutes",
        "wake_ups", "caregiver_visits",
    ):
        assert key in result.stats
