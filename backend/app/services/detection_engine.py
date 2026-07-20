"""Detection engine - orchestrates event detection and processing"""
from typing import List, Optional
from app.models.schemas import EventDetection, TimelineItem
from datetime import datetime, timedelta
import json


class DetectionEngine:
    """Orchestrates video/audio processing and event detection"""
    
    @staticmethod
    def merge_events(event_sources: List[List[EventDetection]]) -> List[EventDetection]:
        """
        Merge events from multiple sources (video frames, audio, etc.)
        Return one chronological event stream.
        """
        all_events = []
        for source in event_sources:
            all_events.extend(source)
        
        # Sort by timestamp
        all_events.sort(key=lambda e: e.timestamp)
        return all_events
    
    @staticmethod
    def calculate_statistics(events: List[EventDetection]) -> dict:
        """Calculate statistics from detected events"""
        cry_events = [e for e in events if e.event_type == "cry"]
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
    def build_timeline(
        events: List[EventDetection],
        recording_start: Optional[datetime] = None,
    ) -> List[TimelineItem]:
        """Convert events into formatted timeline for UI.

        ``recording_start`` is the video's real-world start time, when we
        have it (from the file's container metadata). We often don't --
        re-encoded or edited clips commonly strip that metadata -- so
        without it we show elapsed time from the start of the recording
        instead of fabricating a clock time. A fixed fake "8:05 PM start"
        used to be assumed here regardless of when the video was actually
        recorded or uploaded.
        """
        timeline = []

        for event in events:
            if recording_start is not None:
                time_str = (recording_start + timedelta(seconds=event.timestamp)).strftime("%H:%M")
            else:
                time_str = DetectionEngine._format_elapsed(event.timestamp)

            # Map event type to labels and badges
            label_map = {
                "cry": ("Crying started", "Crying", "bg-cry"),
                "movement": ("Movement detected", "Movement", "bg-move"),
                "adult": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "adult_detected": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "caregiver_visit": ("Adult entered room", "Caregiver visit", "bg-adult"),
                "wake_up": ("Baby woke up", "Wake-up", "bg-move"),
                "restless": ("Restless movement", "Restless", "bg-move"),
                "sleep": ("Baby asleep", "Sleep", "bg-sleep"),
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
                movement_intensity=event.movement_intensity,
                cry_likelihood=event.cry_likelihood,
                baby_state=event.baby_state,
            ))

        return timeline

    @staticmethod
    def _format_elapsed(seconds: float) -> str:
        """Format seconds-from-start-of-recording as H:MM:SS (or M:SS under an hour)."""
        total = max(0, int(seconds))
        hours, remainder = divmod(total, 3600)
        minutes, secs = divmod(remainder, 60)
        if hours:
            return f"{hours}:{minutes:02d}:{secs:02d}"
        return f"{minutes}:{secs:02d}"
