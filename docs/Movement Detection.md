# CradleAI — Movement Detection Improvement Strategy

## Problem statement

The current pipeline treats raw OpenCV frame differences as movement events, then treats movement events as wake-ups. That is too naive: a baby can move while stretching, adjusting position, dreaming, or moving beneath a blanket.

> Movement is a signal, not a wake-up conclusion.

The target pipeline is:

```text
Raw motion signals
        ↓
Movement episodes
        ↓
Activity classification
        ↓
Wake-up likelihood
```

## Current limitations

Simple frame differences are sensitive to camera noise, lighting changes, and blanket movement. They also produce isolated per-frame events with no intensity, duration, posture, or temporal context.

## Two-day hackathon architecture

```text
Video frames
        ↓
Motion feature extraction
        ↓
Movement episode generator
        ↓
Temporal analysis
        ↓
Baby state estimator
        ↓
Wake-up likelihood
```

## 1. Improve motion scoring

Use OpenCV background subtraction, contour area, and optionally optical flow instead of only pixel differences.

```python
background_subtractor = cv2.createBackgroundSubtractorMOG2()
foreground_mask = background_subtractor.apply(frame)
motion_area = cv2.countNonZero(foreground_mask)
```

For richer movement intensity, optical flow can measure how far image regions move rather than merely whether pixels changed.

```json
{
  "event_type": "movement_episode",
  "intensity": 0.72,
  "duration_seconds": 4
}
```

## 2. Merge frame-level movement into episodes

Never expose one event per moving frame. Aggregate movement scores in a short sliding window, then create a single episode with start time, duration, average intensity, and peak intensity.

```text
movement at 0s, 1s, 2s, 3s
        ↓
one movement episode: 0–3s
```

## 3. Add temporal reasoning

Movement context matters:

- Brief, low-intensity movement without crying is likely normal sleep movement.
- Sustained, increasing movement followed by audio cry likelihood is a possible wake-up.

An explainable heuristic can combine signals:

```text
wake_likelihood =
  movement_intensity × 0.3 +
  duration_score × 0.3 +
  cry_likelihood × 0.3 +
  posture_change × 0.1
```

This must be labelled as a heuristic score until calibrated against labelled data.

## 4. Maintain a baby state machine

Use a lightweight state machine rather than independent movement labels:

```text
SLEEPING → LIGHT_SLEEP → RESTLESS → AWAKE
```

Suggested transitions:

- `SLEEPING → RESTLESS`: sustained movement above threshold.
- `RESTLESS → AWAKE`: high movement plus high audio cry likelihood or a posture change.
- `AWAKE → SLEEPING`: sustained low movement and lying/settled posture.

## Optional upgrade

MediaPipe Pose can help identify a lying-to-upright transition, which is stronger wake evidence than movement alone. It is a nice-to-have, not a two-day requirement.

## Hackathon priorities

### Must implement

- Replace raw frame-difference events with a better motion score.
- Merge consecutive motion into episodes.
- Record duration and intensity.
- Stop equating movement directly with wake-ups.

### Nice to have

- Optical flow.
- MediaPipe pose.
- Full sleep-state machine.

## Demo outcome

Before:

```text
10 motion frames = 10 wake-ups
```

After:

```text
10 motion frames
        ↓
3 movement episodes
        ↓
1 possible wake-up with supporting context
```

The goal is not medical-grade sleep analysis. It is an explainable, multimodal event architecture that understands movement as a signal rather than a conclusion.
