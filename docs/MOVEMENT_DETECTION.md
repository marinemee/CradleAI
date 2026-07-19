# CradleAI — Movement Detection Improvement Strategy

## Problem statement

The current implementation turns OpenCV pixel changes directly into movement events and then treats those events as wake-ups. That is too naive: a baby can reposition, stretch, move their limbs during sleep, or cause blanket movement without waking.

> Movement is a signal, not a conclusion.

The target flow is:

```text
Raw motion signals → movement episodes → activity classification → wake-up likelihood
```

## Current limitations

- Frame differences are sensitive to camera noise and lighting changes.
- Each frame can become an independent movement event.
- There is no measurement of motion intensity or duration.
- Movement is incorrectly used as a direct wake-up count.

## Two-day hackathon architecture

```text
Video frames
  → motion feature extraction
  → movement episode generator
  → temporal analysis
  → baby state estimator
  → wake-up likelihood
```

## Step 1: improve motion scoring

Use OpenCV motion signals rather than only frame-difference counts.

### Background subtraction

`cv2.createBackgroundSubtractorMOG2()` produces a foreground mask and motion area, reducing the influence of a static room background.

```python
foreground_mask = background_subtractor.apply(frame)
motion_area = cv2.countNonZero(foreground_mask)
```

### Optical flow

Lucas-Kanade optical flow can measure how strongly pixels move, rather than only whether they changed. It is a useful optional upgrade for intensity and direction.

Example movement output:

```json
{
  "type": "movement",
  "intensity": 0.72,
  "duration": 4
}
```

## Step 2: create movement episodes

Do not expose one event for every active frame. Aggregate consecutive motion scores into a five-second sliding window, then create one episode with:

- start and end time;
- duration;
- average and peak intensity.

```text
movement at 10s, 11s, 12s, 13s
  → one movement episode from 10s to 13s
```

## Step 3: add temporal reasoning

Movement is normal sleep movement unless its context supports a waking transition.

| Signal | Interpretation |
| --- | --- |
| Brief low-intensity motion, no cry | Normal sleep movement |
| Sustained/increasing motion and audio cry likelihood | Possible wake-up |
| Sustained motion followed by caregiver entry | Stronger wake-up context |

The wake-up value must be labelled as a heuristic likelihood until a trained, evaluated model exists.

```text
wake_likelihood =
  motion_intensity × 0.3 +
  duration_score × 0.3 +
  cry_likelihood × 0.3 +
  posture_change × 0.1
```

## Step 4: baby state machine

Track a simple state rather than interpreting isolated events:

```text
SLEEPING → LIGHT_SLEEP → RESTLESS → AWAKE
```

Suggested transitions:

- `SLEEPING → RESTLESS`: sustained movement over five seconds.
- `RESTLESS → AWAKE`: high movement plus audio cry likelihood or a posture change.
- `AWAKE → SLEEPING`: low motion and sustained quiet.

## Hackathon priorities

### Must implement

- Replace naive frame differences with stronger motion scoring.
- Merge consecutive movement frames into episodes.
- Save duration and intensity.
- Stop treating every movement as a wake-up.

### Nice to have

- Optical flow.
- MediaPipe pose/posture detection.
- A fuller sleep-state machine.

## Expected result

```text
10 raw movements
  → 3 movement episodes
  → 1 possible wake-up
```

This strategy complements `crying_detection_strategy.md` (audio-first acoustic analysis) and `person_detection_strategy.md` (caregiver/context reasoning).
