"""Tests for YOLO-backed adult presence event generation."""

from app.services.adult_detector import AdultDetector


class FakeValue:
    def __init__(self, value):
        self.value = value

    def item(self):
        return self.value


class FakeBoxes:
    def __init__(self, classes, confidences):
        self.cls = [FakeValue(value) for value in classes]
        self.conf = [FakeValue(value) for value in confidences]


class FakeResult:
    def __init__(self, classes, confidences):
        self.boxes = FakeBoxes(classes, confidences)


class FakeYoloModel:
    def __init__(self, detections_by_call):
        self.detections_by_call = detections_by_call
        self.calls = 0

    def __call__(self, frame, verbose=False):
        detections = self.detections_by_call[self.calls]
        self.calls += 1
        return [FakeResult(detections["classes"], detections["confidences"])]


def test_detect_adults_generates_caregiver_entered_event_with_timestamp_seconds():
    model = FakeYoloModel([
        {"classes": [0], "confidences": [0.91]},
    ])
    detector = AdultDetector(model=model, confidence_threshold=0.55, enter_debounce_samples=1)

    events = detector.detect_adults(["frame"], fps=10.0, frame_sample_rate=2)

    assert [event.event_type for event in events] == ["caregiver_entered", "caregiver_visit"]
    assert events[0].timestamp == 0.0
    assert events[0].event_type == "caregiver_entered"
    assert events[0].confidence == 0.91


def test_detect_adults_uses_sampled_frame_index_for_timestamp():
    model = FakeYoloModel([
        {"classes": [], "confidences": []},
        {"classes": [0], "confidences": [0.88]},
    ])
    detector = AdultDetector(model=model, confidence_threshold=0.55, enter_debounce_samples=1)

    events = detector.detect_adults(["frame-0", "frame-1"], fps=10.0, frame_sample_rate=5)

    assert [event.event_type for event in events] == ["caregiver_entered", "caregiver_visit"]
    assert events[0].timestamp == 0.5


def test_detect_adults_ignores_low_confidence_and_non_person_classes():
    model = FakeYoloModel([
        {"classes": [0, 5], "confidences": [0.3, 0.99]},
    ])
    detector = AdultDetector(model=model, confidence_threshold=0.55, enter_debounce_samples=1)

    assert detector.detect_adults(["frame"], fps=10.0) == []


def test_detect_adults_emits_one_event_for_continuous_presence():
    model = FakeYoloModel([
        {"classes": [0], "confidences": [0.91]},
        {"classes": [0], "confidences": [0.89]},
        {"classes": [0], "confidences": [0.92]},
    ])
    detector = AdultDetector(model=model, confidence_threshold=0.55)

    events = detector.detect_adults(["a", "b", "c"], fps=10.0, frame_sample_rate=1)

    assert [event.event_type for event in events] == ["caregiver_entered", "caregiver_visit"]
    assert events[0].timestamp == 0.1


def test_detect_adults_tracks_reappearances_with_debounce():
    model = FakeYoloModel([
        {"classes": [0], "confidences": [0.91]},
        {"classes": [], "confidences": []},
        {"classes": [0], "confidences": [0.92]},
        {"classes": [], "confidences": []},
        {"classes": [0], "confidences": [0.93]},
    ])
    detector = AdultDetector(
        model=model,
        confidence_threshold=0.55,
        enter_debounce_samples=1,
        leave_debounce_samples=1,
    )

    events = detector.detect_adults(["a", "b", "c", "d", "e"], fps=2.0)

    assert [event.event_type for event in events] == [
        "caregiver_entered",
        "caregiver_visit",
        "caregiver_left",
        "caregiver_entered",
        "caregiver_visit",
        "caregiver_left",
        "caregiver_entered",
        "caregiver_visit",
    ]
