"""Finish the second film: sound, captions and the end card on the rendered frames.

    uv run --project .. python cut.py            renders/demo -> renders/focus-night.mp4 and cover.jpg
"""
from functools import partial
import json
from pathlib import Path
import subprocess
import sys
import wave

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from beats import BACK, DARK, FRAMES, HEAD, MEETING, OVER, POV, TRICK, WAKE
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus.synth import FPS, RATE, band, bell, clock, fade, put, save, servo, tick

here = Path(__file__).resolve().parent / "renders"
frames = [here / f"demo/frame_{n:04d}.png" for n in range(1, FRAMES + 1)]
if missing := [f.name for f in frames if not f.exists()]:
    raise SystemExit(f"{len(missing)} frames missing, first {missing[0]}. Run: ./run.sh demo.py 1-{FRAMES}")

# Sound
mix = np.zeros((RATE * FRAMES // FPS, 2))
at = partial(put, mix)


def line(name, *spans, speed=1.):
    """A recorded line without its pauses. Spans are seconds."""
    with wave.open(str(here / f"voices/{name}.wav")) as w:
        x = np.frombuffer(w.readframes(-1), np.int16) / 32768
    x = np.concatenate([fade(x[int(a*24000):int(b*24000)].copy(), .002, .008) for a, b in spans])
    x = np.interp(np.arange(0, len(x), .5 * speed), np.arange(len(x)), x)
    return x / np.sqrt(np.mean(x[np.abs(x) > .01] ** 2)) * .16


LINES = [("hey", 5, [(0, .32), (.78, 1.38)], 1), ("duck", POV + 5, [(0, .5), (1.48, 2.6)], 1.06), ("trick", BACK + 2, [(0, .95)], 1.1),
         ("wee", TRICK + 4, [(0, .64)], .95), ("meeting", MEETING - 31, [(0, 1.34)], 1), ("yawn", OVER + 16, [(0, .75), (1.4, 1.98)], 1.04)]
for name, frame, spans, speed in LINES:
    at(frame, line(name, *spans, speed=speed), 1.15 if name in ("hey", "trick", "meeting") else 1., -.25 if name in ("hey", "trick", "meeting") else .1)
mix += (.007 * band(len(mix), 60, 600))[:, None]
for a, b in zip(HEAD, HEAD[1:]):                          # every turn of the head has a motor
    turn = max(abs(b[1] - a[1]), abs(b[2] - a[2]))
    if turn > 6:
        pace = turn / (b[0] - a[0])
        at(a[0], servo(b[0] - a[0] + 2, 180, 260 + 50 * min(pace, 14)), .05 + .008 * min(pace, 10))
for f in (WAKE - 1, DARK):                                # the lamp switch
    at(f, tick(2600), .3)
    at(f + 1, tick(1500), .2)
t = clock(.3)
at(POV - 1, fade(band(len(t), 400, 6000) * np.sin(np.pi * t / t[-1]) ** 2), .16)
at(POV + 9, servo(8, 500, 1300), .05)                     # its lens zooms
at(POV + 18, tick(3100), .16)
at(POV + 20, tick(3900), .16)
SONG = [554.4, 659.3, 740, 880, 740, 987.8, 880]          # a small tune for the trick
for i, note in enumerate(SONG):
    at(TRICK + 6 * i, bell(note, .7), .10, -.3 + .1 * i)
    at(TRICK + 6 * i, tick(130), .5)
at(MEETING, tick(700), .4)                                # and it stops dead
for f in range(MEETING + 12, OVER, 12):
    at(f, tick(1900), .045)
t = clock(6.2)
chord = sum(np.sin(2*np.pi*f*t + p) for f, p in ((138.6, 0), (207.7, 1), (277.2, 2), (415.3, .5)))
at(DARK - 40, fade(chord / 4 * (.8 + .2*np.sin(2*np.pi*.4*t)), 1.2, 1.5), .07)
for f, note in ((DARK + 8, 554.4), (DARK + 14, 830.6)):
    at(f, bell(note, 2), .09)
save(mix, here / "night.wav")

# Captions. Inside the Reels safe area, readable without sound.
FONT = "/System/Library/Fonts/SFNSRounded.ttf"


def font(size, weight="Bold"):
    f = ImageFont.truetype(FONT, size)
    f.set_variation_by_name(weight)
    return f


big, mid, small = font(78, "Heavy"), font(60), font(44, "Semibold")
YOU, IT, CYAN = (255, 255, 255, 245), (12, 16, 22, 235), (118, 232, 255, 255)
duck = json.loads((here / "demo/duck.json").read_text())


def ease(n, a, b, k=5):
    """0 to 1 over k frames after a, back to 0 before b."""
    return float(np.clip(min((n - a + 1) / k, (b - n) / k), 0, 1))


def bubble(layer, text, y, who, amount):
    """White is you, dark is Focus."""
    if amount <= 0:
        return
    d = ImageDraw.Draw(layer)
    w = d.textlength(text, mid)
    y += 24 * (1 - amount) ** 2
    d.rounded_rectangle((540 - w/2 - 40, y - 52, 540 + w/2 + 40, y + 52), 52, fill=(*who[:3], int(who[3] * amount)))
    d.text((540, y), text, font=mid, anchor="mm", fill=(*((20, 24, 30) if who is YOU else CYAN[:3]), int(255 * amount)))


def heading(layer, text, y, face, amount, color=(255, 255, 255)):
    if amount > 0:
        ImageDraw.Draw(layer).text((540, y), text, font=face, anchor="mm", fill=(*color, int(255 * amount)),
                                   stroke_width=5, stroke_fill=(8, 14, 20, int(150 * amount)))


SHADE = Image.fromarray(np.uint8(150 * np.clip((620 - np.arange(1920)) / 260, 0, 1))[:, None].repeat(1080, 1))


def draw(n, picture):
    dim = max(1 if n < 40 else ease(n, 0, 46), ease(n, DARK + 6, FRAMES + 9, 6))      # behind the headline
    layer = Image.new("RGBA", picture.size)
    if dim > 0:
        layer.putalpha(SHADE.point(lambda v: int(v * dim)))
    d = ImageDraw.Draw(layer)
    heading(layer, "My webcam has", 262, big, 1 if n < 40 else ease(n, 0, 46))       # on from the very first frame
    heading(layer, "a personality", 350, big, 1 if n < 40 else ease(n, 0, 46))
    bubble(layer, "“Hey, Focus.”", 1570, YOU, ease(n, 5, 42))
    bubble(layer, "“Do a trick!”", 300, YOU, ease(n, BACK + 2, MEETING - 32))
    bubble(layer, "“Uh, meeting mode!”", 300, YOU, ease(n, MEETING - 30, MEETING + 6))
    bubble(layer, "very professional", 300, IT, ease(n, MEETING + 10, OVER))
    bubble(layer, "“…good night.”", 300, IT, ease(n, OVER + 18, DARK))
    if POV <= n < BACK:                                   # what it sees
        x0, y0, x1, y1 = (v * s for v, s in zip(duck[str(n)], (1080, 1920) * 2))
        grow = 1 + .5 * (1 - ease(n, POV + 6, BACK + 9, 8))
        cx, cy, w, h = (x0+x1)/2, (y0+y1)/2, (x1-x0)/2*grow*.86, (y1-y0)/2*grow*.86
        cx, w = float(np.clip(cx, 330, 750)), min(w, 400)
        if n >= POV + 5:
            for sx in (-1, 1):
                for sy in (-1, 1):
                    x, y = cx + sx*w, cy + sy*h
                    d.line([(x - sx*70, y), (x, y), (x, y - sy*70)], fill=CYAN, width=9, joint="curve")
        if n >= POV + 16:
            bubble(layer, "yellow duck", min(1540, cy + h + 90), IT, ease(n, POV + 16, BACK + 9))
        d.text((90, 262), "FOCUS VIEW", font=small, fill=(255, 255, 255, 230))
        if n // 8 % 2:
            d.ellipse((990 - 26, 262 + 8, 990, 262 + 34), fill=(255, 70, 60, 240))
    heading(layer, "Project Focus", 290, font(112, "Heavy"), ease(n, DARK + 6, FRAMES + 9, 6))
    heading(layer, "github.com/initialneil/focus-project", 390, small, ease(n, DARK + 12, FRAMES + 9, 6), CYAN[:3])
    return Image.alpha_composite(picture.convert("RGBA"), layer).convert("RGB")


only = [int(a) for a in sys.argv[1:]]                     # stills to check, instead of the film
if only:
    for n in only:
        draw(n, Image.open(frames[n-1])).save(here / f"cut_{n:04d}.jpg", quality=92)
    raise SystemExit
film = here / "focus-night.mp4"
encode = subprocess.Popen(f"ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s 1080x1920 -r {FPS} -i - -i".split() + [
    str(here / "night.wav"), "-shortest", *"-vf eq=saturation=1.04 -c:v libx264 -preset slow -crf 17 -pix_fmt yuv420p -colorspace bt709 -color_primaries bt709 "
    "-color_trc bt709 -c:a aac -b:a 192k -ar 48000 -movflags +faststart".split(), str(film)], stdin=subprocess.PIPE)
for n, path in enumerate(frames, 1):
    done = draw(n, Image.open(path))
    if n == 46:
        done.save(here / "focus-night-cover.jpg", quality=94)
    encode.stdin.write(done.tobytes())
encode.stdin.close()
if encode.wait():
    raise SystemExit("ffmpeg failed")
print(film)
