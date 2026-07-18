# Cradle AI — Standard Event Schema

> Resolves issue #14. Canonical, machine-checked in
> [`backend/app/models/events.py`](../backend/app/models/events.py).

Every component of Cradle AI communicates using **one** event format. A shared
schema prevents integration bugs and lets team members build their piece
independently.

Used by:

- Motion Detection (OpenCV)
- Adult Detection (YOLO / OpenAI Vision)
- Crying Detection (Audio Analysis)
- Event Processing Engine
- GPT-5.6 Summary Generator
- Frontend Dashboard

---

## Standard event format

```json
{
  "timestamp": "00:01:15",
  "event_type": "movement_detected",
  "confidence": 0.91,
  "source": "opencv"
}
```

## Field definitions

| Field        | Type   | Rule                                             |
| ------------ | ------ | ------------------------------------------------ |
| `timestamp`  | string | `HH:MM:SS`; minutes and seconds are `00`–`59`.   |
| `event_type` | string | One of the allowed event types below.            |
| `confidence` | number | `0.0`–`1.0` (model confidence).                  |
| `source`     | string | One of the allowed sources below.                |

### `event_type` (allowed values)

```
movement_detected
adult_detected
crying_detected
```

Additional types may be added later as detectors grow.

### `source` (allowed values)

```
opencv   # frame-diff motion detection
yolo     # person / adult detection
audio    # crying / audio analysis
openai   # GPT-5.6 vision + summary
```

> **Note — OpenAI pivot:** the LLM/vision source is `openai` (GPT-5.6). This
> replaces the `gemini` value from the original issue draft, matching the
> hackathon requirement to build on OpenAI models.

---

## Using it in Python

```python
from app.models.events import Event, EventType, EventSource

# From a raw dict (validates on construction):
event = Event(
    timestamp="00:01:15",
    event_type="movement_detected",
    confidence=0.91,
    source="opencv",
)

# From an offset in seconds (what most detectors have):
event = Event.from_seconds(75, EventType.MOVEMENT_DETECTED, 0.91, EventSource.OPENCV)

event.seconds                    # -> 75.0
event.model_dump(mode="json")    # -> the spec JSON above
```

Helpers for converting between formats:

```python
from app.models.events import seconds_to_timestamp, timestamp_to_seconds

seconds_to_timestamp(202)        # -> "00:03:22"
timestamp_to_seconds("00:03:22") # -> 202.0
```

Invalid data raises a `pydantic.ValidationError` (bad timestamp format,
confidence out of range, unknown `event_type`/`source`) so problems surface at
the boundary instead of deep in the pipeline.

---

## Example events

```json
{ "timestamp": "00:01:15", "event_type": "movement_detected", "confidence": 0.91, "source": "opencv" }
{ "timestamp": "00:02:10", "event_type": "adult_detected",    "confidence": 0.96, "source": "yolo"   }
{ "timestamp": "00:03:22", "event_type": "crying_detected",   "confidence": 0.87, "source": "audio"  }
```

---

## Implementation status: internal vs canonical format

The live pipeline currently passes lightweight internal `EventDetection`
objects (float seconds, short event names) between detectors, and this
canonical schema is the agreed **interchange/API format**. The mapping:

| Internal (`EventDetection`)   | Canonical (`Event`)                     |
| ----------------------------- | --------------------------------------- |
| `timestamp: 202.0` (seconds)  | `timestamp: "00:03:22"` (HH:MM:SS)      |
| `"movement"`                  | `"movement_detected"`                   |
| `"adult"` / `"adult_detected"`| `"adult_detected"`                      |
| `"cry"`                       | `"crying_detected"`                     |

`Event.from_seconds(...)` and `seconds_to_timestamp(...)` convert internal
values to canonical form, and `audio_analyzer.to_crying_event_payload(...)`
shows the pattern for a detector. The `DetectionEngine` and frontend accept
both spellings of the adult event so nothing is dropped either way.

---

## Tests

```bash
cd backend
pip install -r requirements-dev.txt
pytest tests/
```

See [`backend/tests/test_events.py`](../backend/tests/test_events.py) — 25 cases
covering validation, rejection, and seconds ↔ timestamp round-trips.
