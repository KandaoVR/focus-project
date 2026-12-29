# Films

All of them use the same accurate Focus, [product.py](../reel/product.py). There are three ways to make one: **the advert**, all Blender. **Short ones**, all Blender. **You + Blender**, your real walk-by with the real Focus, cut into the end of the advert.

## The advert

Photoreal, 14.5 seconds. The ring lights up, somebody's shadow crosses a sunlit wall, Focus follows, gets caught, looks away, peeks, and the camera rushes in.

```bash
cd reel
python3 assets.py                                              # scanned oak, plaster, books, plant, studio light. Once, about 190 MB
./run.sh look.py renders/work/look.png                              # the model alone, to hold against photos of the real one
./run.sh ad.py --draft --out renders/work/draft 5 40 104 150 200 230 318    # quick look
caffeinate -i ./run.sh ad.py 1-348                             # about an hour on an M4, resumes if stopped
uv run --project .. python adcut.py                            # sound, lens bloom, grain, text, renders/focus-advert.mp4 and a cover
```

[product.py](../reel/product.py) is the Focus, measured off Kandao's own turntable film. Its height (79 mm) is an estimate. [adbeats.py](../reel/adbeats.py) is the beat sheet. The walker is an outline that only the sun can see, so there is no computer-made person to look fake.

What made it look real, in order of effect: the true shape of the product, real-world scale, scanned surfaces, one low sun through a window, an 85–100 mm lens focused on the glass, and a little grain and bloom at the end. Method from [codex-blender-skill](https://github.com/zwl0520/codex-blender-skill), [claude-blender-skills](https://github.com/mromidev/claude-blender-skills) and [blender-skills](https://github.com/arjun988/blender-skills). Scans by [Poly Haven](https://polyhaven.com), CC0.

## Short ones

Finished films and covers are in `reel/renders`. Frames, sound, voices and scans are in `reel/renders/work`.

Different jokes. No text except the title, and subtitles where somebody speaks.

| Film | What happens |
| --- | --- |
| `pads` | A wall of fifteen plays a beat. The one in the middle cannot count. Everybody turns to look. |
| `statues` | Red light, green light, against three rubber ducks. Where did they go? |
| `stack` | A tower grows on its head, one block a beat. Then a ball rolls by. |
| `secret` | It only beeps while you are in the room. Then the door shuts. |
| `copycat` | The new flatmate, an Aibox Mini, is all face and copies every move. Then it blinks. |

```bash
cd reel
python3 assets.py
./run.sh stacksim.py                                           # the fall of the tower, real physics, four seconds
uv run --project .. --extra voice python voices.py renders/work/voices   # the lines of secret, a few cents, once
./run.sh pads.py --draft --out renders/work/draft 20 90 170 215 305 # quick look
caffeinate -i ./run.sh pads.py 1-336                           # statues 1-336, stack 1-346, secret 1-468, copycat 1-360
uv run --project .. python short.py pads                       # sound, finish, renders/focus-pads.mp4 and a cover
```

Each film is a beat sheet (`padsbeats.py` and so on) and a scene. [stage.py](../reel/stage.py) is what they share, [short.py](../reel/short.py) has the sound. The box in `copycat` was modelled from shop pictures and its size is a guess, change `MM` in [copycat.py](../reel/copycat.py) once it is on the desk. The voices in `secret` are AI voices, so say so in the post.

## You + Blender

You walk past, it follows, you catch it looking, it pretends. The film ends on the advert’s crash zoom and title.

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

This pushes in over your last half second and cuts into the advert’s crash zoom. It needs a finished `reel/renders/focus-advert.mp4`. `FOCUS_X=0.35 FOCUS_Y=0.5` before the command aims the push at Focus, as fractions of the frame. The result is `reel/renders/focus-live.mp4`.

## Post

1. **Make the repository public first**, or change the address on the end card. It is private today, so viewers would get a 404.
2. Send the file by AirDrop. Messaging apps recompress it.
3. Post as a Reel with “Upload at highest quality” on. The title sits inside the safe area. Every Blender film has a cover next to it. For yours, use the moment you two look at each other.
4. All sound is synthesised here, so there is nothing to license. If you add music, keep it under 20% so the servo stays audible.

> I bought a webcam. It has developed a personality.
> When I look at it, it pretends it wasn't looking at me.
> Project Focus · link on screen
