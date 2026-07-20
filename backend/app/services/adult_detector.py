"""Adult/caregiver presence detection using YOLO with dwell tracking."""
from typing import Any, List, Optional

from app.models.schemas import EventDetection

PERSON_CLASS_ID = 0


class AdultDetector:
    def __init__(self, model_path: str = "yolov8n.pt",
                 confidence_threshold: float = 0.55,
                 enter_debounce_samples: int = 2,
                 leave_debounce_samples: int = 3,
                 model: Optional[Any] = None):
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.enter_debounce = enter_debounce_samples
        self.leave_debounce = leave_debounce_samples
        self._model = model

    def _load_model(self):
        if self._model is not None:
            return self._model
        from ultralytics import YOLO
        self._model = YOLO(self.model_path)
        return self._model

    def detect_adults(self, frames: List[Any], fps: float,
                      frame_sample_rate: int = 1) -> List[EventDetection]:
        if not frames or fps <= 0:
            return []
        model = self._load_model()
        sr = max(frame_sample_rate, 1)

        # Per-sample presence + confidence
        samples = []
        for i, frame in enumerate(frames):
            t = i * sr / fps
            conf = self._detect_person_confidence(model, frame)
            samples.append((t, conf))

        events: List[EventDetection] = []
        state = "absent"
        pending = 0
        visit_start = None
        visit_confs: List[float] = []

        for t, conf in samples:
            present = conf is not None
            if state == "absent":
                if present:
                    pending += 1
                    if pending >= self.enter_debounce:
                        state = "present"
                        visit_start = t
                        visit_confs = [conf]
                        pending = 0
                        events.append(EventDetection(
                            timestamp=round(t, 2),
                            event_type="caregiver_entered",
                            confidence=round(float(conf), 2),
                            details="Caregiver entered the room",
                            source="yolo_person_tracker",
                            confidence_type="detector_confidence",
                        ))
                else:
                    pending = 0
            else:  # state == "present"
                if present:
                    visit_confs.append(conf)
                    pending = 0
                else:
                    pending += 1
                    if pending >= self.leave_debounce:
                        duration = t - visit_start
                        mean_c = sum(visit_confs) / len(visit_confs)
                        peak_c = max(visit_confs)
                        events.append(EventDetection(
                            timestamp=round(visit_start, 2),
                            event_type="caregiver_visit",
                            confidence=round(float(mean_c), 2),
                            duration=round(float(duration), 2),
                            details=f"Caregiver in room for {duration:.1f}s (peak conf {peak_c:.2f})",
                            source="yolo_person_tracker",
                            confidence_type="detector_confidence",
                        ))
                        events.append(EventDetection(
                            timestamp=round(t, 2),
                            event_type="caregiver_left",
                            confidence=round(float(peak_c), 2),
                            details="Caregiver left the room",
                            source="yolo_person_tracker",
                            confidence_type="detector_confidence",
                        ))
                        state = "absent"
                        visit_start = None
                        visit_confs = []
                        pending = 0

        # Close an open visit at end of clip
        if state == "present" and visit_start is not None and visit_confs:
            last_t = samples[-1][0]
            duration = last_t - visit_start
            mean_c = sum(visit_confs) / len(visit_confs)
            peak_c = max(visit_confs)
            events.append(EventDetection(
                timestamp=round(visit_start, 2),
                event_type="caregiver_visit",
                confidence=round(float(mean_c), 2),
                duration=round(float(duration), 2),
                details=f"Caregiver still in room at clip end ({duration:.1f}s, peak conf {peak_c:.2f})",
                source="yolo_person_tracker",
                confidence_type="detector_confidence",
            ))
        return events

    def _detect_person_confidence(self, model: Any, frame: Any) -> Optional[float]:
        results = model(frame, verbose=False)
        best = None
        for r in results:
            boxes = getattr(r, "boxes", None)
            if boxes is None:
                continue
            classes = getattr(boxes, "cls", None)
            confs = getattr(boxes, "conf", None)
            if classes is None or confs is None:
                continue
            for cv, fv in zip(classes, confs):
                cid = int(self._to_float(cv))
                c = self._to_float(fv)
                if cid != PERSON_CLASS_ID or c < self.confidence_threshold:
                    continue
                best = c if best is None else max(best, c)
        return best

    @staticmethod
    def _to_float(v: Any) -> float:
        return float(v.item()) if hasattr(v, "item") else float(v)
