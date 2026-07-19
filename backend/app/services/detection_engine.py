"""Detection engine - orchestrates event detection and processing"""
from typing import List
from app.models.schemas import EventDetection, TimelineItem
from datetime import datetime, timedelta
import json


class DetectionEngine:
    """Orchestrates video/audio processing and event detection"""
    
    @staticmethod
    def merge_events(event_sources: List[List[EventDetection]]) -> List[EventDetection]:
        """
        Merge events from multiple sources (video frames, audio, etc.)
        Deduplicate overlapping events
        """
        all_events = []
        for source in event_sources:
            all_events.extend(source)
        
        # Sort by timestamp
        all_events.sort(key=lambda e: e.timestamp)
        
        # Merge nearby duplicate events
        merged = []
        for event in all_events:
            if merged and merged[-1].timestamp + 5 > event.timestamp and merged[-1].event_type == event.event_type:
                # Skip duplicate (too close in time)
                continue
            merged.append(event)
        
        wake_events = DetectionEngine.build_wake_likelihood_events(merged)
        merged.extend(wake_events)
        merged.sort(key=lambda e: e.timestamp)
        return merged

    @staticmethod
    def build_wake_likelihood_events(events: List[EventDetection]) -> List[EventDetection]:
        """Infer possible wake-ups from movement episodes plus nearby audio context."""
        wake_events = []
        movement_events = [event for event in events if event.event_type == "movement"]

        for movement in movement_events:
            intensity = movement.movement_intensity or movement.confidence
            duration = movement.duration or 0.0
            duration_score = min(duration / 20.0, 1.0)

            nearby_cry = max(
                [
                    event.cry_likelihood or event.confidence
                    for event in events
                    if event.event_type == "crying_likelihood"
                    and -10 <= event.timestamp - movement.timestamp <= 45
                ],
                default=0.0,
            )

            wake_likelihood = (
                intensity * 0.40
                + duration_score * 0.30
                + nearby_cry * 0.30
            )

            if duration >= 20 or nearby_cry >= 0.70:
                baby_state = "AWAKE"
            elif duration >= 5 or intensity >= 0.55:
                baby_state = "RESTLESS"
            else:
                baby_state = "LIGHT_SLEEP"

            if wake_likelihood < 0.55:
                continue

            details = (
                f"Wake-up likelihood from movement intensity {intensity:.2f}, "
                f"duration {duration:.1f}s"
            )
            if nearby_cry:
                details += f", and nearby cry likelihood {nearby_cry:.2f}"

            wake_events.append(
                EventDetection(
                    timestamp=movement.timestamp,
                    event_type="wake_up_likelihood",
                    confidence=round(float(wake_likelihood), 2),
                    duration=movement.duration,
                    details=details,
                    source="movement_temporal_analyzer",
                    movement_intensity=round(float(intensity), 2),
                    wake_likelihood=round(float(wake_likelihood), 2),
                    baby_state=baby_state,
                    confidence_type="heuristic_score",
                )
            )

        return wake_events
    
    @staticmethod
    def calculate_statistics(events: List[EventDetection]) -> dict:
        """Calculate statistics from detected events"""
        cry_events = [e for e in events if e.event_type in {"cry", "crying_likelihood"}]
        movement_events = [e for e in events if e.event_type == "movement"]
        wake_events = [e for e in events if e.event_type == "wake_up_likelihood"]
        adult_events = [e for e in events if e.event_type in {"adult", "adult_detected"}]
        sleep_events = [e for e in events if e.event_type == "sleep"]
        
        # Calculate totals
        total_crying = sum(e.duration or 0 for e in cry_events)
        total_sleep = sum(e.duration or 0 for e in sleep_events)
        
        return {
            "total_sleep_minutes": total_sleep / 60,
            "crying_episodes": len(cry_events),
            "total_crying_minutes": total_crying / 60,
            "movement_episodes": len(movement_events),
            "wake_ups": len(wake_events),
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
                "crying_likelihood": ("High cry likelihood", "Audio cry", "bg-cry"),
                "movement": ("Movement detected", "Movement", "bg-move"),
                "wake_up_likelihood": ("Possible wake-up", "Wake likelihood", "bg-move"),
                "adult": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "adult_detected": ("Adult entered room", "Caregiver visit", "bg-adult"),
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
                badge_type=badge_class,
                source=event.source,
                cry_likelihood=event.cry_likelihood,
                peak_likelihood=event.peak_likelihood,
                movement_intensity=event.movement_intensity,
                peak_movement=event.peak_movement,
                wake_likelihood=event.wake_likelihood,
                baby_state=event.baby_state,
                confidence_type=event.confidence_type,
                signal_quality=event.signal_quality,
            ))
        
        return timeline

    @staticmethod
    def build_temporal_context(events: List[EventDetection]) -> List[str]:
        """Create explainable event relationships for the parent summary."""
        context = []
        for cry_event in (event for event in events if event.event_type == "crying_likelihood"):
            preceding_movement = any(
                event.event_type == "movement" and 0 <= cry_event.timestamp - event.timestamp <= 30
                for event in events
            )
            following_adult = any(
                event.event_type in {"adult", "adult_detected"}
                and 0 <= event.timestamp - cry_event.timestamp <= 90
                for event in events
            )
            parts = ["Audio cry likelihood increased"]
            if preceding_movement:
                parts.append("after increased movement")
            if following_adult:
                parts.append("followed by a caregiver visit")
            context.append(" ".join(parts) + f" at {cry_event.timestamp:.0f}s.")
        for wake_event in (event for event in events if event.event_type == "wake_up_likelihood"):
            if wake_event.baby_state == "AWAKE":
                context.append(
                    "Possible wake-up episode "
                    f"at {wake_event.timestamp:.0f}s based on sustained movement"
                    f" and state {wake_event.baby_state}."
                )
        return context
