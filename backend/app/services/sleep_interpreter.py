"""Interpret raw detector events into a coherent night narrative.

Raw detectors answer "did pixels change / was a person visible / did audio
look cry-like". This module answers the questions parents actually have:
did the baby wake up, who came in and when, and how did the night go.

Design follows docs/MOVEMENT_DETECTION.md:

    raw signals -> episodes -> temporal correlation -> state estimation

Each stage documents its assumptions so they can be validated against real
nursery footage:

* Reliability filter: a low-confidence event with no corroborating signal
  from another modality within CORROBORATION_WINDOW_SECONDS is treated as
  probable noise and dropped (addresses false cry/movement positives).
* Caregiver visits: consecutive adult detections closer together than
  VISIT_GAP_SECONDS are one visit, not many. A visit that begins shortly
  after crying starts is annotated as a response to the baby.
* Wake-ups: movement alone is a signal, not a conclusion. A cluster of
  movement only counts as a wake-up when it is sustained (several bursts
  over a meaningful span) or corroborated by crying; otherwise it is
  recorded as restlessness.
* Sleep state: time not covered by a wake-up or crying episode (plus a
  resettle buffer) is counted as sleep. Caregiver presence alone does not
  imply the baby is awake.
"""
from dataclasses import dataclass, field
from typing import List, Optional, Sequence, Tuple

from app.models.events import seconds_to_timestamp
from app.models.schemas import EventDetection

ADULT_TYPES = {"adult", "adult_detected", "caregiver_visit"}
CRY_TYPES = {"cry", "crying_detected", "crying_likelihood"}
MOVEMENT_TYPES = {"movement", "movement_detected"}

# Episode grouping
VISIT_GAP_SECONDS = 60.0          # adult sightings closer than this are one visit
CRY_MERGE_GAP_SECONDS = 30.0      # cry bursts closer than this are one episode
MOVEMENT_CLUSTER_GAP_SECONDS = 45.0

# Wake-up classification (movement is a signal, not a conclusion)
WAKE_MIN_MOVEMENTS = 3            # sustained bursts needed without crying
WAKE_MIN_SPAN_SECONDS = 20.0
CORROBORATION_WINDOW_SECONDS = 60.0

# Reliability
LOW_CONFIDENCE = 0.45             # below this, an event needs corroboration

# Sleep state
RESETTLE_SECONDS = 120.0          # buffer after activity before "asleep" again
CAREGIVER_RESPONSE_WINDOW_SECONDS = 180.0


@dataclass
class NightInterpretation:
    """Coherent story of the night, derived from raw detector events."""

    timeline_events: List[EventDetection] = field(default_factory=list)
    stats: dict = field(default_factory=dict)
    insights: List[str] = field(default_factory=list)


@dataclass
class _Episode:
    start: float
    end: float
    count: int
    max_confidence: float
    total_duration: float = 0.0

    @property
    def span(self) -> float:
        return max(0.0, self.end - self.start)


def _cluster(events: Sequence[EventDetection], gap: float) -> List[_Episode]:
    """Group chronological events into episodes split on gaps larger than gap."""
    episodes: List[_Episode] = []
    for event in sorted(events, key=lambda e: e.timestamp):
        event_end = event.timestamp + (event.duration or 0.0)
        if episodes and event.timestamp - episodes[-1].end <= gap:
            episode = episodes[-1]
            episode.end = max(episode.end, event_end)
            episode.count += 1
            episode.max_confidence = max(episode.max_confidence, event.confidence)
            episode.total_duration += event.duration or 0.0
        else:
            episodes.append(
                _Episode(
                    start=event.timestamp,
                    end=event_end,
                    count=1,
                    max_confidence=event.confidence,
                    total_duration=event.duration or 0.0,
                )
            )
    return episodes


def _merge_intervals(intervals: List[Tuple[float, float]]) -> List[Tuple[float, float]]:
    merged: List[Tuple[float, float]] = []
    for start, end in sorted(intervals):
        if merged and start <= merged[-1][1]:
            merged[-1] = (merged[-1][0], max(merged[-1][1], end))
        else:
            merged.append((start, end))
    return merged


def _clock(seconds: float) -> str:
    return seconds_to_timestamp(max(0.0, seconds))


class SleepInterpreter:
    """Fuse per-detector events into visits, wake-ups, states, and insights."""

    def interpret(
        self, events: List[EventDetection], duration_seconds: float
    ) -> NightInterpretation:
        reliable = self._filter_unreliable(events)

        adult_raw = [e for e in reliable if e.event_type in ADULT_TYPES]
        cry_raw = [e for e in reliable if e.event_type in CRY_TYPES]
        movement_raw = [e for e in reliable if e.event_type in MOVEMENT_TYPES]
        passthrough = [
            e
            for e in reliable
            if e.event_type not in ADULT_TYPES | CRY_TYPES | MOVEMENT_TYPES
        ]

        cry_episodes = _cluster(cry_raw, CRY_MERGE_GAP_SECONDS)
        visits = _cluster(adult_raw, VISIT_GAP_SECONDS)
        movement_clusters = _cluster(movement_raw, MOVEMENT_CLUSTER_GAP_SECONDS)

        wake_clusters, restless_clusters = self._classify_movement(
            movement_clusters, cry_episodes
        )

        timeline: List[EventDetection] = list(passthrough)
        insights: List[str] = []

        timeline += self._visit_events(visits, cry_episodes, insights)
        timeline += self._cry_events(cry_episodes, visits, insights)
        timeline += self._wake_events(wake_clusters, cry_episodes)
        timeline += self._restless_events(restless_clusters)

        awake_intervals = self._awake_intervals(
            wake_clusters, cry_episodes, duration_seconds
        )
        timeline += self._sleep_resume_events(awake_intervals, duration_seconds)
        timeline.sort(key=lambda e: e.timestamp)

        stats = self._stats(
            duration_seconds,
            awake_intervals,
            cry_episodes,
            wake_clusters,
            restless_clusters,
            visits,
        )
        insights += self._summary_insights(wake_clusters, restless_clusters, visits)

        return NightInterpretation(
            timeline_events=timeline, stats=stats, insights=insights
        )

    # ----- reliability -----

    def _filter_unreliable(
        self, events: List[EventDetection]
    ) -> List[EventDetection]:
        """Drop low-confidence events that no other modality corroborates."""

        def modality(event: EventDetection) -> str:
            if event.event_type in ADULT_TYPES:
                return "adult"
            if event.event_type in CRY_TYPES:
                return "cry"
            if event.event_type in MOVEMENT_TYPES:
                return "movement"
            return "other"

        kept = []
        for event in events:
            if event.confidence >= LOW_CONFIDENCE:
                kept.append(event)
                continue
            if event.confidence_type == "heuristic_score":
                # This event's own detector (video_processor's episode
                # builder, audio_analyzer's smoothed likelihood) already
                # applied its own internal threshold before ever emitting
                # it. Its "confidence" here reports intensity/likelihood,
                # not detection certainty, so re-gating it on an unrelated
                # confidence floor would drop real detections (confirmed:
                # a genuine 15s movement episode scored 0.27-0.4 average
                # intensity here, well under LOW_CONFIDENCE, and was being
                # silently dropped before this check was added).
                kept.append(event)
                continue
            corroborated = any(
                other is not event
                and modality(other) != modality(event)
                and abs(other.timestamp - event.timestamp)
                <= CORROBORATION_WINDOW_SECONDS
                for other in events
            )
            if corroborated:
                kept.append(event)
        return kept

    # ----- movement classification -----

    def _classify_movement(
        self, clusters: List[_Episode], cry_episodes: List[_Episode]
    ) -> Tuple[List[_Episode], List[_Episode]]:
        wake, restless = [], []
        for cluster in clusters:
            # Sustained means EITHER a single episode already spans long
            # enough on its own (video_processor's episode builder produces
            # accurate durations, so this is meaningful evidence by itself),
            # OR several distinct bursts were grouped together, which is its
            # own form of sustained activity even if none individually ran
            # the full span.
            sustained = (
                cluster.span >= WAKE_MIN_SPAN_SECONDS
                or cluster.count >= WAKE_MIN_MOVEMENTS
            )
            cry_nearby = self._overlapping_episode(
                cluster, cry_episodes, CORROBORATION_WINDOW_SECONDS
            )
            if sustained or cry_nearby is not None:
                wake.append(cluster)
            else:
                restless.append(cluster)
        return wake, restless

    @staticmethod
    def _overlapping_episode(
        episode: _Episode, candidates: List[_Episode], window: float
    ) -> Optional[_Episode]:
        for candidate in candidates:
            if (
                candidate.start <= episode.end + window
                and episode.start <= candidate.end + window
            ):
                return candidate
        return None

    # ----- event builders -----

    def _visit_events(
        self,
        visits: List[_Episode],
        cry_episodes: List[_Episode],
        insights: List[str],
    ) -> List[EventDetection]:
        events = []
        for visit in visits:
            detail = "Caregiver in the room"
            if visit.span >= 5:
                detail += f" for about {int(round(visit.span))}s"

            responding_to = next(
                (
                    cry
                    for cry in cry_episodes
                    if 0
                    <= visit.start - cry.start
                    <= CAREGIVER_RESPONSE_WINDOW_SECONDS
                ),
                None,
            )
            if responding_to is not None:
                delta = int(round(visit.start - responding_to.start))
                detail += f"; responded {delta}s after crying began"
                insights.append(
                    f"Caregiver responded {delta}s after crying began "
                    f"(at {_clock(responding_to.start)})"
                )

            events.append(
                EventDetection(
                    timestamp=visit.start,
                    event_type="caregiver_visit",
                    confidence=round(visit.max_confidence, 2),
                    duration=visit.span if visit.span >= 5 else None,
                    details=detail,
                )
            )
        return events

    def _cry_events(
        self,
        cry_episodes: List[_Episode],
        visits: List[_Episode],
        insights: List[str],
    ) -> List[EventDetection]:
        events = []
        for cry in cry_episodes:
            duration = max(cry.total_duration, cry.span) or None
            detail = "Crying episode"
            if duration:
                detail += f" lasting about {int(round(duration))}s"

            attended = any(
                0 <= visit.start - cry.start <= CAREGIVER_RESPONSE_WINDOW_SECONDS
                for visit in visits
            )
            if not attended:
                detail += "; baby self-settled"
                insights.append(
                    f"Baby self-settled after crying at {_clock(cry.start)}"
                )

            events.append(
                EventDetection(
                    timestamp=cry.start,
                    event_type="cry",
                    confidence=round(cry.max_confidence, 2),
                    duration=duration,
                    details=detail,
                )
            )
        return events

    def _wake_events(
        self, wake_clusters: List[_Episode], cry_episodes: List[_Episode]
    ) -> List[EventDetection]:
        events = []
        for cluster in wake_clusters:
            cry_nearby = self._overlapping_episode(
                cluster, cry_episodes, CORROBORATION_WINDOW_SECONDS
            )
            detail = (
                f"Sustained movement: {cluster.count} bursts over "
                f"{int(round(cluster.span))}s"
            )
            if cry_nearby is not None:
                detail += ", with crying"
            events.append(
                EventDetection(
                    timestamp=cluster.start,
                    event_type="wake_up",
                    confidence=round(
                        min(
                            0.95,
                            0.5
                            + 0.1 * cluster.count
                            + (0.2 if cry_nearby is not None else 0.0),
                        ),
                        2,
                    ),
                    duration=cluster.span or None,
                    details=detail,
                )
            )
        return events

    @staticmethod
    def _restless_events(restless_clusters: List[_Episode]) -> List[EventDetection]:
        return [
            EventDetection(
                timestamp=cluster.start,
                event_type="restless",
                confidence=round(cluster.max_confidence, 2),
                duration=cluster.span or None,
                details="Brief stir, settled without waking",
            )
            for cluster in restless_clusters
        ]

    # ----- sleep state -----

    @staticmethod
    def _awake_intervals(
        wake_clusters: List[_Episode],
        cry_episodes: List[_Episode],
        duration_seconds: float,
    ) -> List[Tuple[float, float]]:
        intervals = [
            (episode.start, min(episode.end + RESETTLE_SECONDS, duration_seconds))
            for episode in [*wake_clusters, *cry_episodes]
            if duration_seconds <= 0 or episode.start < duration_seconds
        ]
        return _merge_intervals(intervals)

    @staticmethod
    def _sleep_resume_events(
        awake_intervals: List[Tuple[float, float]], duration_seconds: float
    ) -> List[EventDetection]:
        events = []
        for start, end in awake_intervals:
            if end < duration_seconds - 30:
                awake_minutes = max(1, int(round((end - start) / 60)))
                events.append(
                    EventDetection(
                        timestamp=end,
                        event_type="sleep",
                        confidence=0.7,
                        details=f"Back to sleep after about {awake_minutes}m awake",
                    )
                )
        return events

    # ----- stats and insights -----

    @staticmethod
    def _stats(
        duration_seconds: float,
        awake_intervals: List[Tuple[float, float]],
        cry_episodes: List[_Episode],
        wake_clusters: List[_Episode],
        restless_clusters: List[_Episode],
        visits: List[_Episode],
    ) -> dict:
        awake_seconds = sum(end - start for start, end in awake_intervals)
        sleep_seconds = max(0.0, duration_seconds - awake_seconds)
        total_crying = sum(
            max(cry.total_duration, cry.span) for cry in cry_episodes
        )
        return {
            "total_sleep_minutes": round(sleep_seconds / 60, 1),
            "crying_episodes": len(cry_episodes),
            "total_crying_minutes": round(total_crying / 60, 1),
            "wake_ups": len(wake_clusters),
            "restless_events": len(restless_clusters),
            "caregiver_visits": len(visits),
        }

    @staticmethod
    def _summary_insights(
        wake_clusters: List[_Episode],
        restless_clusters: List[_Episode],
        visits: List[_Episode],
    ) -> List[str]:
        insights = []
        if not wake_clusters:
            insights.append("No full wake-ups detected")
        if restless_clusters:
            insights.append(
                f"{len(restless_clusters)} brief stir"
                f"{'s' if len(restless_clusters) != 1 else ''} without waking"
            )
        if not visits:
            insights.append("No caregiver visits detected")
        return insights
