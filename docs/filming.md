# Reel 01 · Caught looking

Two versions share one beat sheet. **All-Blender** is finished and ready to post. **You + Blender** uses your real walk-by with the real Focus, then cuts into the Blender punch-in and end card.

| Time | Frames at 24 fps | What we see |
| --- | --- | --- |
| 0:00 | 1–50 | Focus on the desk, looking straight at us. Nothing moves. You enter behind. |
| 0:02 | 51–84 | You pass. The head swings round and trails you. |
| 0:03.5 | 85–96 | You slow down and turn your head. It snaps back to us. |
| 0:04 | 97–120 | One second of innocence. |
| 0:05 | 121–147 | It peeks, pauses, then commits to looking at you. |
| 0:06 | 148–157 | Crash zoom. |
| 0:06.5 | 158–288 | Slow orbit. It turns to the lens. “Project Focus”, then the GitHub address. |

## All-Blender

```sh
cd reel
./run.sh build.py --draft --out renders/draft 1 66 93 110 141 200   # quick look, about a minute
caffeinate -i ./run.sh build.py --out renders/master 1-288          # about 50 minutes on an M4, resumes if stopped
./finish.sh                                                # adds sound, writes renders/project-focus.mp4
```

Timing and poses are plain tables in [build.py](../reel/build.py). Delete the affected frames from `renders/master` after editing, or the old ones are kept. Beats in [sound.py](../reel/sound.py) use the same frame numbers.

## You + Blender

### Set up, ten minutes

1. **Focus** at the desk edge nearest your path, lens towards the phone. Plain desk, screen off, nothing private in frame.
2. **Phone** on a tripod about 2 m in front of Focus, at its height, upright, 1x lens, 4K at 24 or 30 fps. Focus sits in the left third and low. Lock exposure and focus with a long press.
3. **Your path** starts beside the phone, out of shot, and goes *past* Focus on the right. Tape an X about 0.8 m from Focus and 45 degrees to its side. Focus must see your face, so angle your shoulders slightly towards it as you pass.
4. **Light** your face from the phone's side. A window behind you hides it from the detector.
5. Run it. No voice, no random behaviour, silent between takes:

```sh
uv run python -m focus alive --reel
```

It scans the room, comes home and holds still. The panel at http://localhost:8765 shows the stage: `innocent`, `follow`, `caught`, `cut`. Use a laptop outside the frame.

### Each take

| You | Focus |
| --- | --- |
| Start recording. Stay out of its view for three seconds. | Still, looking at the phone. |
| Walk at half your normal speed, eyes ahead. | Waits until you are clearly passing, then follows. |
| Slow down, stop on the X, count one. | Catches up. It needs about a second. |
| Turn your **head** to the lens, shoulders later. | Snaps back to the phone, holds one second. |
| Freeze. Raise an eyebrow. Do not look away. | Peeks, pauses, then looks at you. |
| Hold that look for two seconds, then leave the frame. | Holds six seconds, goes home, re-arms. |

Get three good takes, then a ten-second close-up of the head moving.

### If a take misses

- **It never follows.** Your face was hidden or too far away. Check the box on the panel. Come closer or add light.
- **It hides too early.** You looked at it while walking. Fix your eyes on something ahead.
- **It arrives late.** Walk slower. The head has about 0.4 s of delay and then turns at about 45 degrees a second.
- **It loses the room.** Too little texture or light. Put a few objects in its view.

### Cut it together

Find the start of the walk and a point about a second after the second look. AirDrop the clip to the Mac, then:

```sh
./reel/finish.sh ~/Movies/take.mov 2.0 11.5     # start and end in seconds
```

This pushes in over your last half second and cuts to the Blender lens inside the blur. `FOCUS_X=0.35 FOCUS_Y=0.5` before the command aims the push at Focus, as fractions of the frame. The result is `reel/renders/project-focus-live.mp4`.

## Post

1. **Make the repository public first**, or change the address on the end card. It is private today, so viewers would get a 404.
2. Send the file by AirDrop. Messaging apps recompress it.
3. Post as a Reel with “Upload at highest quality” on. The title sits inside the safe area. Cover: the moment you two look at each other, around 0:05.5.
4. All sound is synthesised here, so there is nothing to license. If you add music, keep it under 20% so the servo stays audible.

> I bought a webcam. It has developed a personality.
> When I look at it, it pretends it wasn't looking at me.
> Project Focus · link on screen

## The second film: a night on the desk

Fifteen seconds that loop, with the real face from the app and the robot body it could live in. Asleep, "Hey, Focus", looks around, finds the duck, does a trick, snaps into meeting mode, falls asleep again.

```bash
cd reel
python3 faces.py renders/face                                  # the app's own face, one picture per frame. Needs Chrome
uv run --project .. --extra voice python voices.py renders/voices   # six spoken lines, a few cents, once
./run.sh demo.py --draft --out renders/draft 1 44 107 134 170 215 262 330   # quick look
caffeinate -i ./run.sh demo.py 1-360                           # about 35 minutes on an M4, resumes if stopped
uv run --project .. python cut.py                              # sound, captions, renders/focus-night.mp4 and a cover
```

[beats.py](../reel/beats.py) is the one beat sheet for picture, face, captions and sound. Both voices are AI voices, so say so in the post. The method follows the demo-video guide in [AHA-3D](https://github.com/KevinXu02/aha-3d): check the framing in cheap drafts, then the light, then a whole moving draft, and only then the master.

## The third film: the advert

The first storyboard again, now photoreal, on an accurate Focus. 14.5 seconds. The ring lights up, somebody's shadow crosses a sunlit wall, Focus follows, gets caught, looks away, peeks, and the camera rushes in.

```bash
cd reel
python3 assets.py                                              # scanned oak, plaster, books, plant, studio light. Once, about 190 MB
./run.sh look.py renders/look.png                              # the model alone, to hold against photos of the real one
./run.sh ad.py --draft --out renders/draft 5 40 104 150 200 230 318    # quick look
caffeinate -i ./run.sh ad.py 1-348                             # about an hour on an M4, resumes if stopped
uv run --project .. python adcut.py                            # sound, lens bloom, grain, text, renders/focus-advert.mp4 and a cover
```

[product.py](../reel/product.py) is the Focus, measured off Kandao's own turntable film. Its height (79 mm) is an estimate. [adbeats.py](../reel/adbeats.py) is the beat sheet. The walker is an outline that only the sun can see, so there is no computer-made person to look fake.

What made it look real, in order of effect: the true shape of the product, real-world scale, scanned surfaces, one low sun through a window, an 85–100 mm lens focused on the glass, and a little grain and bloom at the end. Method from [codex-blender-skill](https://github.com/zwl0520/codex-blender-skill), [claude-blender-skills](https://github.com/mromidev/claude-blender-skills) and [blender-skills](https://github.com/arjun988/blender-skills). Scans by [Poly Haven](https://polyhaven.com), CC0.

## Four short ones

Same accurate Focus, four different jokes. No text except the title, and subtitles where somebody speaks.

| Film | What happens |
| --- | --- |
| `pads` | A wall of fifteen plays a beat. The one in the middle cannot count. Everybody turns to look. |
| `statues` | Red light, green light, against three rubber ducks. Where did they go? |
| `stack` | A tower grows on its head, one block a beat. Then a ball rolls by. |
| `secret` | It only beeps while you are in the room. Then the door shuts. |

```bash
cd reel
python3 assets.py
./run.sh stacksim.py                                           # the fall of the tower, real physics, four seconds
uv run --project .. --extra voice python voices.py renders/voices   # the lines of secret, a few cents, once
./run.sh pads.py --draft --out renders/draft 20 90 170 215 305 # quick look
caffeinate -i ./run.sh pads.py 1-336                           # statues 1-336, stack 1-346, secret 1-408
uv run --project .. python short.py pads                       # sound, finish, renders/focus-pads.mp4 and a cover
```

Each film is a beat sheet (`padsbeats.py` and so on) and a scene. [stage.py](../reel/stage.py) is what they share, [short.py](../reel/short.py) has the sound. The voices in `secret` are AI voices, so say so in the post.
