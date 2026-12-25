# Project Focus · first take

## What worked on the desk

The camera initially pointed at the ceiling and the edge of a monitor. Three supervised relative down commands (12°, 20°, 18°) brought the face into view, with Studio AI tracking re-enabled between steps. These are observations, never use them as a startup preset.

| Measurement | Result | Design choice |
| --- | --- | --- |
| 5° right, speed 20, 1280×720 preview | 42 ms to acknowledgement, visible shift by 419 ms, about −47 px horizontally at 620 ms | Look at successive frames before cueing the next beat |
| 5° left return | About +5 px horizontally vs. home | Use a visual reference and allow for drift |
| Startup scan, followed by two 8° glances | −68 and −69 px horizontally vs. home, final offset (+12, −5) | Keep a home view and two side views in memory |
| Face rehearsal, 640×360 analysis | 8° glance, face at x = −80 px, corrected with 7° left, 3° left and 2° down | Measure again after every correction |
| Double shake and reacquisition | Final face offset (−2, +3.7) px. 66 frames in 10.6 s including pauses | Use an asymmetric windup and smaller rebound |

All positions are relative image measurements. Lens crop, platform tracking, subject motion and preview delay affect them. A pending operation can become succeeded while settled stays false. A failed take can leave the head off-center even if all camera settings are restored.

## Caught

Replay the single-peek variant of the desk test with `uv run python -m focus caught --cue --left --action classic`. Omit `--action classic` for the new double take. The optional cue plays through macOS speech while the detector watches. It uses no microphone, network or API key. Look at the screen until the cue asks you to turn, then face the physical lens for five seconds. For silent filming omit `--cue`.

Use `uv run python -m focus status` first. With preview active and a clear gimbal, run `uv run python -m focus caught`. This take uses live previews and can move both axes. Start with one face visible. Look slightly to the side while keeping both eyes visible. Move across the frame, slow down, then turn toward the lens when the console prints “Watching”. The cue window lasts up to 18 seconds. Use Ctrl-C to end it early.

The detector looks for the nose to shift off the midpoint between the eyes for two observations and back toward center for two more. Looking straight at Focus from the outset should leave it waiting. The score estimates head orientation only. Lighting, framing and the angle of the camera can change it.

The follow phase allows up to 12° cumulative horizontal movement. In the revised classic take Focus turns 12° away from the last follow direction, waits for a stable image, holds for at least one second, then returns at lower speed and refines centering. Use `--left` to mirror the default side when no follow pan is needed. If the face disappears at the end of the hold, the peek is suppressed. Check framing in Studio after an aborted take. An optional `--owner` check requires a locally enrolled match before follow pans, before hiding and before peeking. These checks can add latency.

### Live hardware take with original 8° choreography

Focus Studio MCP v1.0.1 returned a 1280×720 preview. The first two visual prompts did not trigger the reaction. A local spoken cue elicited a clear turn, but the original full-frame feature matcher lost the reference during the 8° pan. A separate 5° test confirmed motion. The new matcher excludes an area around the detected head and torso in the reference frame, uses SIFT features and rejects inconsistent matches with a RANSAC homography. It estimates pixel shifts in the room, with no physical angle readout.

| Phase | Result from one successful take |
| --- | --- |
| Turn | Head score fell from about 0.34 to 0.07. Two frontal readings triggered the reaction. |
| Hide | Commanded 8° right at speed 48. Stable image shift (−143, +25) px after 0.85 s. |
| Hold | 1.04 s from visual stability to the next command. |
| Peek | Commanded 8° left at speed 18. Return offset (+7, 0) px after 0.82 s. |
| Reacquisition | The subject moved during the take. Two rightward 7° commands brought the face to (+10, +13) px from center in the 640×360 analysis image. |

The camera reported its original settings after the take, including AI tracking. These are measurements of a single take. The head cue does not measure gaze or prove a specific identity. Offline tests also cover a foreground moving in the opposite direction to the room.

## Original mischief rehearsals

Run `uv run python -m focus trick --action double-take --left` to perform immediately. Swap the action name to compare takes. All four were tested individually with the same visible subject, without waiting for a turn. The final image shift was measured against the initial room view before face recentering.

| Action | First hold | Final image shift in pixels |
| --- | --- | --- |
| double-take | 1.02 s | −2, +1 |
| busy | 1.08 s | −9, +3 |
| who-me | 1.01 s | +13, −2 |
| dare | 1.01 s | +5, 0 |

For the Reel, let the first half-peek land. Start turning back just as Focus flinches. Let the final look linger before the punch-in. For a shorter edit pick classic. The four new reactions share the head-turn detector with classic and can also run on demand. Each validates its movement sequence and returns to nominal zero before face correction. A lost subject, meeting lock, or failed room match can interrupt a take off-center.

## Mirror calibration

The first replay was hard to read from outside. Image displacement proved that the view moved, but could not establish the visible gesture. In the original hardware tests an individual move took roughly 0.7–1.1 seconds to reach visual stability. The short holds were extra time on top of this. The new drafts use larger changes in pose, fewer reversals for the denial, and distinct first moves. Classic now pans 12°, Busy tilts down 9°, and Dare tilts up 7°. All individual steps remain within the previous 12° command limit. The nominal envelope is ±12° pan and ±9° tilt.

With the reflection of the entire head and stationary base in view, keep the mirror still. Leave space around the reflection and include textured, fixed background detail. Use Studio manual framing and clear the gimbal. The probe does not need a person in frame. It commands two real moves. Do not run during a call.

```sh
uv run python -m focus status
uv run python -m focus.mirror --angle 8 --speeds 48 18 --head 270 130 100 100
```

Replace the four example numbers with the left, top, width and height of a box centered on the reflected lens in a 640×360 preview. Leave room for the lens to move within the box. Try `--tilt --angle 5` separately. Compare the same angle at different speeds before changing choreography. The probe keeps frames in memory and prints only timing and offsets. It does not take control in privacy mode.

* `motor_s` timestamps the observed running flag. Fast moves may fall between samples. A first false sample cannot confirm a completed move.
* `frame_s` timestamps arrival, including device buffering and MCP transfer. `room_xy_px` estimates apparent scene motion. `lens_xy_px` tracks the central lens patch after compensating for the room via a homography. A dash means the measurement was unavailable. Check the lens crop manually if patch matches are unreliable. This is not an encoder angle or a measure of physical onset alone.
* Gesture playback now checks for an already active motor before each scripted command. If it observes running followed by stopped, it requires two stable preview samples after stop. Otherwise it retains the three-sample check. Bench-test both behaviors. The mirror offset estimator passed an offline test with a known scene shift and independent lens motion. The new physical choreography still needs verification.

For a visual study, after creating the Blender scene run `uv run --no-project --python 3.13 --with bpy==5.2.6 python reel/gestures.py`. Open `reel/renders/gestures.html` and scrub all five tracks together. The rendered angles follow the commands. Playback timing is illustrative. The study uses the original Blender model and no camera footage.

## Next experiments, in order

1. **Make the movement legible from outside.** Use a second camera. Compare the same glance with and without the −4°, +9°, −9°, +7°, −3° shake. Test a moving subject, backlight, a second face entering, and a lost face. Check whether a viewer can tell when Focus notices it has been caught.
2. **Spatial context.** The fixed desk mount makes a small keyframe map useful. Replace the current horizontal pixel heuristic with a calibrated pan/tilt lookup. Match against all three views, extend the caught routine’s subject mask to calibration, and reject a stale map if the base moves. Keep the home pose distinct from the last requested pose. This is a first step toward rotation-only localization, with no metric depth.
3. **One live story.** Check repeatability and measure the turn to first gimbal movement from a second camera. Test walking speed as a second cue. Compare the reactive take with the fixed timing of `peek`.
4. **Personality and calls.** Try one unprompted glance on a familiar entrance, with a long cooldown. Compare a silent response with a short excuse. Keep explicit meeting mode. Studio recording and virtual camera flags miss direct camera use by other apps. Qualify automatic detection with Zoom, Meet and Teams before starting any background watcher.

## Reel 01 · Caught looking

Use the generated Blender scene as an editable timing rehearsal. The model is stylized using the [Kandao product page](https://www.kandaovr.com/focus) as reference. The animated passerby stands in for you. The exaggerated animation angles make the silhouette readable. Keep the physical rig on its smaller limits.

| Frames at 24 fps | Direction |
| --- | --- |
| 1–36 | Lock the filming camera in portrait. Desk at lower third. Focus looks straight at us. Let the room stay still. |
| 37–74 | Walk left to right. Keep your eyes forward. Focus trails the movement by a beat. |
| 75–95 | Slow your feet first, turn your head second. Focus whips back just before you make eye contact. |
| 96–119 | Hold for exactly 24 frames. Let the silence do the work. |
| 120–151 | Start walking again. Focus steals a second look. Catch it with just your eyes. |
| 152–161 | Punch in on the lens. The filming camera supplies the zoom. |
| 162–240 | Ease into the orbit. Hold “Project Focus” and “github.com/initialneil/focus-project” legibly. The repository is private. Resolve public access or change the card before posting. |

For an actual take, shoot a locked clean plate, a walk-by, and a close-up of the real gimbal from the same side. Lock exposure and focus. Clap once at the start of each take. Keep the laptop display and private details out of frame. For a solo shoot, run the timed peek after calibration and use the first movement as the cue to turn. Repeat with the cheeky shake as a separate insert. The face view from Focus is for control. The second camera records the performance.

Run `./reel/preview.sh` from the project root with uv and FFmpeg. This creates `reel/renders/Project Focus.blend` and a silent 432×768 timing preview, 10 seconds, 24 fps with alternate poses held for two frames outside the zoom. The build script regenerates the scene. Save manual edits under a different name. In Blender, switch the render scale from 40% to 100%, raise Cycles samples from 4 to 64 or higher, and render every frame into a fresh folder for a 1080×1920 master. For a live composite, replace the stand-in with your keyed walk-by behind the desk layer. Check the title on a phone before posting.
