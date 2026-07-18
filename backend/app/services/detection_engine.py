"""Detection engine - orchestrates event detection and processing"""
from typing import List
from app.models.schemas import EventDetection, TimelineItem
from datetime import datetime, timedelta


EVENT_DEDUP_WINDOW_SECONDS = 3

EVENT_TYPE_ALIASES = {
    "adult_detected": "adult",
    "adult_presence": "adult",
    "caregiver_visit": "adult",
    "caregiver": "adult",
    "crying_detected": "cry",
    "crying": "cry",
    "movement_detected": "movement",
}


class DetectionEngine:
    """Orchestrates video/audio processing and event detection"""
    
    @staticmethod
    def merge_events(event_sources: List[List[EventDetection]]) -> List[EventDetection]:
        """
        Merge events from multiple sources into one deduplicated timeline.

        Detectors can observe the same real-world moment independently. The
        engine owns normalization and deduplication so routes and detectors do
        not need to know about each other or apply one-off filters.
        """
        raw_events = []
        for source in event_sources:
            raw_events.extend(source)

        normalized_events = DetectionEngine.normalize_events(raw_events)
        deduplicated_events = DetectionEngine.deduplicate_events(normalized_events)
        return DetectionEngine.merge_related_events(deduplicated_events)

    @staticmethod
    def normalize_events(events: List[EventDetection]) -> List[EventDetection]:
        """Normalize event names and metadata before timeline processing."""
        normalized = []
        for event in events:
            event_type = EVENT_TYPE_ALIASES.get(event.event_type, event.event_type)
            sources = DetectionEngine._event_sources(event)
            normalized.append(
                event.model_copy(
                    update={
                        "event_type": event_type,
                        "source": sources[0] if sources else event.source,
                        "sources": sources,
                    }
                )
            )

        normalized.sort(key=lambda e: (e.timestamp, DetectionEngine._event_end(e), e.event_type))
        return normalized

    @staticmethod
    def deduplicate_events(
        events: List[EventDetection],
        tolerance_seconds: float = EVENT_DEDUP_WINDOW_SECONDS,
    ) -> List[EventDetection]:
        """
        Merge duplicate detector observations without deleting information.

        Events are duplicates when they describe the same normalized event type
        and their time ranges overlap or are close enough to fall inside the
        configured tolerance window.
        """
        merged_events: List[EventDetection] = []

        for event in events:
            duplicate_index = DetectionEngine._find_duplicate_index(
                merged_events,
                event,
                tolerance_seconds,
            )
            if duplicate_index is None:
                merged_events.append(event)
                continue

            merged_events[duplicate_index] = DetectionEngine._merge_duplicate(
                merged_events[duplicate_index],
                event,
            )

        merged_events.sort(key=lambda e: e.timestamp)
        return merged_events

    @staticmethod
    def merge_related_events(events: List[EventDetection]) -> List[EventDetection]:
        """
        Hook for higher-level event composition.

        Today, deduplication is the only relationship merge we apply. Keeping
        this stage separate lets future rules combine related event families
        without pushing that coordination into routes.py.
        """
        return sorted(events, key=lambda e: e.timestamp)
    
    @staticmethod
    def calculate_statistics(events: List[EventDetection]) -> dict:
        """Calculate statistics from detected events"""
        cry_events = [e for e in events if e.event_type == "cry"]
        movement_events = [e for e in events if e.event_type == "movement"]
        adult_events = [e for e in events if e.event_type in {"adult", "adult_detected", "adult_presence"}]
        sleep_events = [e for e in events if e.event_type == "sleep"]
        
        # Calculate totals
        total_crying = sum(e.duration or 0 for e in cry_events)
        total_sleep = sum(e.duration or 0 for e in sleep_events)
        
        return {
            "total_sleep_minutes": total_sleep / 60,
            "crying_episodes": len(cry_events),
            "total_crying_minutes": total_crying / 60,
            "wake_ups": len(movement_events),
            "caregiver_visits": len(adult_events),
        }
    
    @staticmethod
    def build_timeline(events: List[EventDetection], start_time: str = "20:05") -> List[TimelineItem]:
        """Convert events into formatted timeline for UI"""
        timeline = []
        
        # Parse start time
        start_hour, start_min = map(int, start_time.split(":"))
        start_datetime = datetime.strptime(f"{start_hour:02d}:{start_min:02d}", "%H:%M")
        
        for event in events:
            event_datetime = start_datetime + timedelta(seconds=event.timestamp)
            time_str = event_datetime.strftime("%H:%M")
            
            # Map event type to labels and badges
            label_map = {
                "cry": ("Crying started", "Crying", "bg-cry"),
                "crying_detected": ("Crying started", "Crying", "bg-cry"),
                "movement": ("Movement detected", "Movement", "bg-move"),
                "movement_detected": ("Movement detected", "Movement", "bg-move"),
                "adult": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "adult_detected": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "adult_presence": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "sleep": ("Baby fell asleep", "Sleep", "bg-sleep"),
            }
            
            label, badge_label, badge_class = label_map.get(event.event_type, ("Event", "Event", ""))
            
            detail = event.details or "Event detected"
            if event.duration:
                detail += f" · Duration: {event.duration:.1f}s"
            
            timeline.append(TimelineItem(
                time=time_str,
                event_type=event.event_type,
                label=label,
                detail=detail,
                confidence=event.confidence,
                badge_type=badge_class
            ))
        
        return timeline

    @staticmethod
    def _find_duplicate_index(
        events: List[EventDetection],
        candidate: EventDetection,
        tolerance_seconds: float,
    ) -> int | None:
        for index, event in enumerate(events):
            if event.event_type != candidate.event_type:
                continue
            if DetectionEngine._events_overlap_or_touch(event, candidate, tolerance_seconds):
                return index
        return None

    @staticmethod
    def _events_overlap_or_touch(
        first: EventDetection,
        second: EventDetection,
        tolerance_seconds: float,
    ) -> bool:
        first_start = first.timestamp
        first_end = DetectionEngine._event_end(first)
        second_start = second.timestamp
        second_end = DetectionEngine._event_end(second)
        return (
            first_start <= second_end + tolerance_seconds
            and second_start <= first_end + tolerance_seconds
        )

    @staticmethod
    def _merge_duplicate(first: EventDetection, second: EventDetection) -> EventDetection:
        start_time = min(first.timestamp, second.timestamp)
        end_time = max(DetectionEngine._event_end(first), DetectionEngine._event_end(second))
        sources = DetectionEngine._merge_sources(
            DetectionEngine._event_sources(first),
            DetectionEngine._event_sources(second),
        )
        details = DetectionEngine._merge_details(first.details, second.details)

        return first.model_copy(
            update={
                "timestamp": start_time,
                "duration": end_time - start_time if end_time > start_time else None,
                "confidence": max(first.confidence, second.confidence),
                "source": sources[0] if sources else first.source,
                "sources": sources,
                "details": details,
            }
        )

    @staticmethod
    def _event_end(event: EventDetection) -> float:
        return event.timestamp + (event.duration or 0)

    @staticmethod
    def _event_sources(event: EventDetection) -> List[str]:
        sources = []
        for source in event.sources or []:
            if source and source not in sources:
                sources.append(source)
        if event.source and event.source not in sources:
            sources.append(event.source)
        return sources

    @staticmethod
    def _merge_sources(first_sources: List[str], second_sources: List[str]) -> List[str]:
        merged = []
        for source in [*first_sources, *second_sources]:
            if source and source not in merged:
                merged.append(source)
        return merged

    @staticmethod
    def _merge_details(first_details: str | None, second_details: str | None) -> str | None:
        details = []
        for detail in (first_details, second_details):
            if detail and detail not in details:
                details.append(detail)
        return " | ".join(details) if details else None
