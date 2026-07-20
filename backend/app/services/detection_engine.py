"""Detection engine - fusion, sleep state machine, wake inference, statistics."""
from typing import List, Dict, Any
from datetime import datetime, timedelta

from app.models.schemas import EventDetection, TimelineItem


# State machine tuning
WAKE_MIN_SUSTAIN_SECONDS = 15.0
CRY_BOOST_IF_MOVEMENT_WITHIN = 30.0
CRY_SUPPRESS_IF_CAREGIVER_OVERLAP = True


class DetectionEngine:

    # ---------- fusion / merge ----------
    @staticmethod
    def merge_events(event_sources: List[List[EventDetection]]) -> List[EventDetection]:
        all_events: List[EventDetection] = []
        for src in event_sources:
            all_events.extend(src)
        all_events.sort(key=lambda e: e.timestamp)

        # dedupe same-type events within 5s
        merged: List[EventDetection] = []
        for ev in all_events:
            if merged and merged[-1].event_type == ev.event_type and merged[-1].timestamp + 5 > ev.timestamp:
                continue
            merged.append(ev)

        DetectionEngine._apply_cross_signal_fusion(merged)
        wake_events = DetectionEngine._build_wake_events_from_state(merged)
        merged.extend(wake_events)
        merged.sort(key=lambda e: e.timestamp)
        return merged

    @staticmethod
    def _apply_cross_signal_fusion(events: List[EventDetection]) -> None:
        """Adjust cry likelihood based on nearby movement & caregiver overlap."""
        caregiver_intervals = [
            (e.timestamp, e.timestamp + (e.duration or 0.0))
            for e in events if e.event_type == "caregiver_visit"
        ]
        movements = [e for e in events if e.event_type == "movement"]

        for cry in (e for e in events if e.event_type == "crying_likelihood"):
            base = cry.cry_likelihood or cry.confidence or 0.0

            # Boost if movement preceded the cry within window
            preceded_by_move = any(
                0 <= cry.timestamp - m.timestamp <= CRY_BOOST_IF_MOVEMENT_WITHIN
                for m in movements
            )
            if preceded_by_move:
                base = min(1.0, base + 0.05)

            # Suppress cry confidence while a caregiver is in the room
            # (voice/soothing sounds get misclassified as cry)
            if CRY_SUPPRESS_IF_CAREGIVER_OVERLAP:
                overlaps = any(s <= cry.timestamp <= e for s, e in caregiver_intervals)
                if overlaps:
                    base = base * 0.6
                    cry.details = (cry.details or "") + " · suppressed: caregiver present"

            cry.cry_likelihood = round(float(base), 2)
            cry.confidence = round(float(base), 2)

    # ---------- sleep state machine ----------
    @staticmethod
    def build_state_timeline(events: List[EventDetection], duration_seconds: float) -> List[Dict[str, Any]]:
        """Produce contiguous [{start, end, state}] segments over the video."""
        if duration_seconds <= 0:
            return []

        caregiver_intervals = [
            (e.timestamp, e.timestamp + (e.duration or 0.0))
            for e in events if e.event_type == "caregiver_visit"
        ]

        def caregiver_present(t):
            return any(s <= t <= e for s, e in caregiver_intervals)

        # Score every second of the clip
        segments = []
        current_state = "SLEEPING"
        seg_start = 0.0
        step = 1.0
        t = 0.0
        while t < duration_seconds:
            # Signals active at this second
            movement_here = any(
                e.event_type == "movement" and e.timestamp <= t <= e.timestamp + (e.duration or 0.0)
                for e in events
            )
            move_intensity = max(
                [(e.movement_intensity or e.confidence or 0.0)
                 for e in events if e.event_type == "movement" and e.timestamp <= t <= e.timestamp + (e.duration or 0.0)],
                default=0.0,
            )
            cry_here = any(
                e.event_type == "crying_likelihood" and e.timestamp <= t <= e.timestamp + (e.duration or 0.0)
                for e in events
            )
            cg_here = caregiver_present(t)

            # State selection
            if cg_here and (cry_here or movement_here):
                state = "SOOTHING"
            elif cry_here:
                state = "AWAKE"
            elif movement_here and move_intensity >= 0.55:
                state = "WAKING"
            elif movement_here:
                state = "RESTLESS"
            else:
                state = "SLEEPING"

            if state != current_state:
                segments.append({"start": seg_start, "end": t, "state": current_state})
                seg_start = t
                current_state = state
            t += step

        segments.append({"start": seg_start, "end": duration_seconds, "state": current_state})
        return DetectionEngine._smooth_state_segments(segments)

    @staticmethod
    def _smooth_state_segments(segments):
        # Collapse very short (<3s) segments into the previous state
        smoothed = []
        for seg in segments:
            if smoothed and (seg["end"] - seg["start"] < 3.0):
                smoothed[-1]["end"] = seg["end"]
            else:
                smoothed.append(seg)
        return smoothed

    # ---------- wake inference ----------
    @staticmethod
    def _build_wake_events_from_state(events: List[EventDetection]) -> List[EventDetection]:
        """Wake-up = transition from SLEEPING/RESTLESS to WAKING/AWAKE that
        sustains for >= WAKE_MIN_SUSTAIN_SECONDS."""
        # Derive rough duration from max event end time
        end_t = max((e.timestamp + (e.duration or 0.0) for e in events), default=0.0)
        if end_t <= 0:
            return []
        state_tl = DetectionEngine.build_state_timeline(events, end_t)

        sleeping_states = {"SLEEPING", "RESTLESS"}
        awake_states = {"WAKING", "AWAKE"}
        wake_events: List[EventDetection] = []
        prev = None
        for seg in state_tl:
            duration = seg["end"] - seg["start"]
            if prev and prev["state"] in sleeping_states and seg["state"] in awake_states \
               and duration >= WAKE_MIN_SUSTAIN_SECONDS:
                wake_events.append(EventDetection(
                    timestamp=round(seg["start"], 2),
                    event_type="wake_up_likelihood",
                    confidence=0.85,
                    duration=round(duration, 2),
                    details=f"Transition {prev['state']} → {seg['state']} sustained {duration:.1f}s",
                    source="sleep_state_machine",
                    wake_likelihood=0.85,
                    baby_state=seg["state"],
                    confidence_type="state_transition",
                ))
            prev = seg
        return wake_events

    # ---------- stats ----------
    @staticmethod
    def calculate_statistics(events: List[EventDetection]) -> dict:
        cry_events = [e for e in events if e.event_type in {"cry", "crying_likelihood"}]
        movement_events = [e for e in events if e.event_type == "movement"]
        wake_events = [e for e in events if e.event_type == "wake_up_likelihood"]
        caregiver_visits = [
            e for e in events if e.event_type in {"caregiver_visit", "adult_detected", "adult"}
        ]

        total_crying = sum(e.duration or 0 for e in cry_events)
        end_t = max((e.timestamp + (e.duration or 0.0) for e in events), default=0.0)
        state_tl = DetectionEngine.build_state_timeline(events, end_t) if end_t > 0 else []
        total_sleep = sum(
            (s["end"] - s["start"]) for s in state_tl if s["state"] in {"SLEEPING", "RESTLESS"}
        )

        return {
            "total_sleep_minutes": total_sleep / 60,
            "crying_episodes": len(cry_events),
            "total_crying_minutes": total_crying / 60,
            "movement_episodes": len(movement_events),
            "wake_ups": len(wake_events),
            "caregiver_visits": len(caregiver_visits),
        }

    # ---------- timeline ----------
    @staticmethod
    def build_timeline(events: List[EventDetection], start_time: str = "20:05") -> List[TimelineItem]:
        h, m = map(int, start_time.split(":"))
        start_dt = datetime.strptime(f"{h:02d}:{m:02d}", "%H:%M")
        label_map = {
            "cry": ("Crying started", "Crying", "bg-cry"),
            "crying_likelihood": ("High cry likelihood", "Audio cry", "bg-cry"),
            "movement": ("Movement detected", "Movement", "bg-move"),
            "wake_up_likelihood": ("Wake-up detected", "Wake-up", "bg-move"),
            "caregiver_entered": ("Caregiver entered", "Caregiver in", "bg-adult"),
            "caregiver_left": ("Caregiver left", "Caregiver out", "bg-adult"),
            "caregiver_visit": ("Caregiver visit", "Caregiver visit", "bg-adult"),
            "adult": ("Adult entered room", "Caregiver visit", "bg-adult"),
            "adult_detected": ("Adult entered room", "Caregiver visit", "bg-adult"),
            "sleep": ("Baby fell asleep", "Sleep", "bg-sleep"),
        }
        timeline = []
        for ev in events:
            t_str = (start_dt + timedelta(seconds=ev.timestamp)).strftime("%H:%M")
            label, badge_label, badge_class = label_map.get(ev.event_type, ("Event", "Event", ""))
            detail = ev.details or "Event detected"
            if ev.duration:
                detail += f" · Duration: {ev.duration:.1f}s"
            timeline.append(TimelineItem(
                time=t_str, event_type=ev.event_type, label=label, detail=detail,
                confidence=ev.confidence, badge_type=badge_class, source=ev.source,
                cry_likelihood=ev.cry_likelihood, peak_likelihood=ev.peak_likelihood,
                movement_intensity=ev.movement_intensity, peak_movement=ev.peak_movement,
                wake_likelihood=ev.wake_likelihood, baby_state=ev.baby_state,
                confidence_type=ev.confidence_type, signal_quality=ev.signal_quality,
            ))
        return timeline

    # ---------- temporal context for summary grounding ----------
    @staticmethod
    def build_temporal_context(events: List[EventDetection]) -> List[str]:
        ctx = []
        end_t = max((e.timestamp + (e.duration or 0.0) for e in events), default=0.0)
        state_tl = DetectionEngine.build_state_timeline(events, end_t) if end_t > 0 else []
        for s in state_tl:
            ctx.append(f"State {s['state']} from {s['start']:.0f}s to {s['end']:.0f}s.")

        for cry in (e for e in events if e.event_type == "crying_likelihood"):
            preceding_move = any(
                e.event_type == "movement" and 0 <= cry.timestamp - e.timestamp <= 30
                for e in events
            )
            following_cg = any(
                e.event_type in {"caregiver_visit", "caregiver_entered", "adult_detected", "adult"}
                and 0 <= e.timestamp - cry.timestamp <= 90 for e in events
            )
            parts = [f"Cry episode at {cry.timestamp:.0f}s (likelihood {cry.cry_likelihood or 0:.2f})"]
            if preceding_move:
                parts.append("preceded by movement")
            if following_cg:
                parts.append("followed by caregiver visit (likely soothing)")
            ctx.append(", ".join(parts) + ".")
        return ctx
