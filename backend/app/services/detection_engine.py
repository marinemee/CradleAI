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
        
        return merged
    
    @staticmethod
    def calculate_statistics(events: List[EventDetection]) -> dict:
        """Calculate statistics from detected events"""
        cry_events = [e for e in events if e.event_type in {"cry", "crying_likelihood"}]
        movement_events = [e for e in events if e.event_type == "movement"]
        adult_events = [e for e in events if e.event_type in {"adult", "adult_detected"}]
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
                "crying_likelihood": ("High cry likelihood", "Audio cry", "bg-cry"),
                "movement": ("Movement detected", "Movement", "bg-move"),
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
        return context
