# CradleAI Movement Detection Improvement Strategy

## Problem Statement

Current implementation:

```text
OpenCV detects pixel change
|
v
Movement Event
|
v
Wake-up Event
```

This approach is too naive.

A baby can move while:

- adjusting sleeping position
- stretching
- moving arms or legs during sleep
- reacting to dreams
- causing minor blanket movement

Therefore:

```text
Movement != Wake-up
```

The system currently has no understanding of:

- movement intensity
- movement duration
- body state
- whether the baby is actually awake

The goal is not just detecting movement.

The goal is:

```text
Raw motion signals
|
v
Movement episodes
|
v
Activity classification
|
v
Wake-up likelihood
```

## Current Limitations

### 1. Frame Difference Based Detection

Current approach likely:

```python
difference = current_frame - previous_frame

if difference > threshold:
    movement_detected = True
```

Problems:

- camera noise can trigger movement
- lighting changes can trigger movement
- blanket movement can trigger movement
- the system has no temporal understanding

## Proposed Architecture

Replace:

```text
Frame
 |
 v
Motion
 |
 v
Wake-up
```

With:

```text
Video Frames
      |
      v
Motion Feature Extraction
      |
      v
Movement Episode Generator
      |
      v
Temporal Analysis
      |
      v
Baby State Estimator
      |
      v
Wake-up Likelihood
```

## Implementation Strategy

This is written for a 2-day hackathon improvement, not a research-grade sleep model.

## Step 1 - Improve Motion Detection

Use OpenCV, but move beyond raw frame difference.

Useful approaches:

- background subtraction
- optical flow
- contour analysis

### Option A: Background Subtraction

Instead of comparing only two frames, use:

```python
cv2.createBackgroundSubtractorMOG2()
```

Pipeline:

```text
Frame
 |
 v
Background Model
 |
 v
Foreground Mask
 |
 v
Motion Area
```

Example:

```python
fgmask = back_sub.apply(frame)
motion_pixels = cv2.countNonZero(fgmask)

if motion_pixels > threshold:
    movement = True
```

Benefits:

- reduces static background noise
- handles continuous video better
- gives a rough motion-area signal

### Option B: Optical Flow

Optical flow tracks movement direction and magnitude.

Instead of asking:

```text
Did something change?
```

Ask:

```text
How much did visible objects move?
```

Example output:

```json
{
  "event_type": "movement",
  "intensity": 0.72,
  "duration": 4
}
```

Optical flow is useful when frame difference alone confuses lighting changes with actual movement.

## Step 2 - Create Movement Episodes

Do not create events per frame.

Bad:

```text
Frame 1 movement
Frame 2 movement
Frame 3 movement
Frame 4 movement
```

This can incorrectly become:

```text
4 movement events = 4 wake-ups
```

Instead, use sliding windows and merge consecutive movement signals.

Example:

```text
Window size: 5 seconds

Movement detected:
0s
1s
2s
3s

Output:
Movement episode
start: 00:10
duration: 3 seconds
intensity: 0.65
```

Implementation sketch:

```python
movement_buffer = []

for frame in video:
    score = calculate_motion(frame)
    movement_buffer.append(score)

    if average_recent_scores(movement_buffer) > threshold:
        update_current_episode(score)
    else:
        close_current_episode_if_needed()
```

## Step 3 - Add Temporal Reasoning

Movement needs context.

Case 1:

```text
Movement
Duration: 2 seconds
No crying
No posture change

Result:
normal sleep movement
```

Case 2:

```text
Movement
Duration: 20 seconds
Increasing intensity
Cry likelihood increased

Result:
possible wake-up
```

Create a wake-up likelihood score:

```python
wake_score = (
    movement_intensity * 0.3
    + duration_score * 0.3
    + cry_likelihood * 0.3
    + posture_change * 0.1
)
```

Recommended output:

```json
{
  "event_type": "wake_up_likelihood",
  "wake_likelihood": 0.86,
  "confidence_type": "heuristic_score",
  "source": "movement_temporal_analyzer"
}
```

This avoids overclaiming. The system is estimating likelihood, not proving the baby woke up.

## Step 4 - Add Baby State Machine

Instead of independent events, maintain a simple state machine.

States:

```text
SLEEPING
LIGHT_SLEEP
RESTLESS
AWAKE
```

Example transitions:

```text
SLEEPING -> RESTLESS
condition: movement_score > threshold and duration > 5 seconds

RESTLESS -> AWAKE
condition: movement high and cry_likelihood high

AWAKE -> SLEEPING
condition: low movement for sustained duration
```

Implementation sketch:

```python
if state == "SLEEPING":
    if movement_score > 0.5 and movement_duration > 5:
        state = "RESTLESS"

elif state == "RESTLESS":
    if cry_likelihood > 0.7 or movement_duration > 20:
        state = "AWAKE"
```

## Optional Upgrade

Add pose detection if time allows.

Technology:

- MediaPipe Pose

Detect:

- body orientation
- sitting up
- lying position

Why this helps:

```text
lying down
|
v
upright posture
```

This is a much stronger wake signal than pixel movement alone.

## Final Movement Pipeline

Target architecture:

```text
Video
 |
 v
OpenCV Motion Analysis
 |
 v
Movement Score
 |
 v
Episode Generator
 |
 v
Baby State Machine
 |
 v
Wake-up Likelihood
 |
 v
Event Engine
```

## Hackathon Priority

Must implement:

- replace raw frame difference with better motion scoring
- merge consecutive movement frames into episodes
- add duration and intensity scoring
- stop calling every movement a wake-up

Nice to have:

- optical flow
- MediaPipe pose
- sleep state machine

Avoid for now:

- training a full pose or sleep-state model from scratch
- overclaiming medical accuracy
- treating every visual movement as wakefulness

## Expected Improvement

Current:

```text
10 movements = 10 wake-ups
```

After:

```text
10 motion signals
|
v
3 movement episodes
|
v
1 possible wake-up
```

The goal is not perfect medical-grade sleep analysis.

The goal is demonstrating:

```text
CradleAI understands that movement is a signal, not a conclusion.
```

## Related Strategy Files

Recommended companion docs:

- `crying_detection_strategy.md`
- `person_detection_strategy.md`

These should stay separate because crying detection is primarily audio analysis, while person detection is computer vision and context reasoning.
