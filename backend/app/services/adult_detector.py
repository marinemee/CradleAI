"""Adult/caregiver presence detection using YOLO."""
from typing import Any, List, Optional

from app.models.schemas import EventDetection


PERSON_CLASS_ID = 0

# Loading a YOLO model (deserializing weights, then the first inference's
# lazy backend warmup) costs tens of seconds. AdultDetector is constructed
# fresh per video in the processing pipeline, so without this cache every
# single upload paid that cost again instead of once per server process.
_MODEL_CACHE: dict = {}


class AdultDetector:
    """Detect person presence in sampled video frames and emit adult events."""

    def __init__(
        self,
        model_path: str = "yolov8n.pt",
        confidence_threshold: float = 0.55,
        cooldown_seconds: float = 30.0,
        model: Optional[Any] = None,
    ):
        self.model_path = model_path
        self.confidence_threshold = confidence_threshold
        self.cooldown_seconds = cooldown_seconds
        self._model = model

    def _load_model(self):
        if self._model is not None:
            return self._model

        cached_model = _MODEL_CACHE.get(self.model_path)
        if cached_model is not None:
            self._model = cached_model
            return self._model

        try:
            from ultralytics import YOLO
        except ImportError as error:
            raise RuntimeError(
                "ultralytics is required for adult detection. "
                "Install it with `pip install ultralytics` inside the backend venv."
            ) from error

        self._model = YOLO(self.model_path)
        _MODEL_CACHE[self.model_path] = self._model
        return self._model

    def detect_adults(
        self,
        frames: List[Any],
        fps: float,
        frame_sample_rate: int = 1,
    ) -> List[EventDetection]:
        """Return adult_detected events when a person first appears in frame."""
        if not frames or fps <= 0:
            return []

        model = self._load_model()
        events = []
        person_was_present = False
        last_event_timestamp = None
        safe_sample_rate = max(frame_sample_rate, 1)

        for frame_index, frame in enumerate(frames):
            timestamp = frame_index * safe_sample_rate / fps
            confidence = self._detect_person_confidence(model, frame)
            person_present = confidence is not None

            cooldown_elapsed = (
                last_event_timestamp is None
                or timestamp - last_event_timestamp >= self.cooldown_seconds
            )
            if person_present and not person_was_present and cooldown_elapsed:
                events.append(
                    EventDetection(
                        timestamp=timestamp,
                        event_type="adult_detected",
                        confidence=confidence,
                        details="Adult/caregiver detected in frame",
                    )
                )
                last_event_timestamp = timestamp

            person_was_present = person_present

        return events

    def _detect_person_confidence(self, model: Any, frame: Any) -> Optional[float]:
        results = model(frame, verbose=False)
        best_confidence = None

        for result in results:
            boxes = getattr(result, "boxes", None)
            if boxes is None:
                continue

            classes = getattr(boxes, "cls", None)
            confidences = getattr(boxes, "conf", None)
            if classes is None or confidences is None:
                continue

            for class_value, confidence_value in zip(classes, confidences):
                class_id = int(self._to_float(class_value))
                confidence = self._to_float(confidence_value)
                if class_id != PERSON_CLASS_ID or confidence < self.confidence_threshold:
                    continue

                best_confidence = (
                    confidence
                    if best_confidence is None
                    else max(best_confidence, confidence)
                )

        return best_confidence

    @staticmethod
    def _to_float(value: Any) -> float:
        if hasattr(value, "item"):
            return float(value.item())
        return float(value)
