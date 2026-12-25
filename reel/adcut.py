"""Finish the advert: sound, a little lens and film, three lines of text.

    uv run --project .. python adcut.py [FRAME ...]     renders/ad -> renders/focus-advert.mp4, or stills to check
"""
from functools import partial
from pathlib import Path
import subprocess
import sys

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

from adbeats import CLOSE, CRASH, FRAMES, GLOW, HEAD, TITLE, WIDE
from synth import FPS, RATE, band, bell, clock, fade, put, save, servo, step, tick

here = Path(__file__).resolve().parent / "renders"
only = [int(a) for a in sys.argv[1:]]
frames = {n: here / f"ad/frame_{n:04d}.png" for n in only or range(1, FRAMES + 1)}
if missing := [f.name for f in frames.values() if not f.exists()]:
    raise SystemExit(f"{len(missing)} frames missing, first {missing[0]}. Run: ./run.sh ad.py 1-{FRAMES}")


def font(size, weight):
    f = ImageFont.truetype("/System/Library/Fonts/SFNS.ttf", size)
    f.set_variation_by_name(weight)
    return f


title, line, link = font(112, "Semibold"), font(50, "Medium"), font(40, "Regular")
rng = np.random.default_rng(3)
y, x = np.mgrid[-1:1:1920j, -1:1:1080j]
VIGNETTE = (1 - .20 * np.clip((x*x*.5 + y*y*.8), 0, 1.3) ** 1.5)[..., None].astype(np.float32)
SHADE = np.clip((760 - np.arange(1920)) / 460, 0, 1)[:, None, None].astype(np.float32)


def ease(n, a, b, k=8):
    v = float(np.clip(min((n - a + 1) / k, (b - n) / k), 0, 1))
    return v * v * (3 - 2*v)


def film(picture, shade):
    """What a lens and a sensor add: bright things bleed, corners fall off, and nothing is ever perfectly clean."""
    a = np.asarray(picture, np.float32) / 255
    bright = Image.fromarray(np.uint8(255 * np.clip((a.max(2, keepdims=True) - .55) * 2, 0, 1) * a)).resize((270, 480), Image.BILINEAR)
    glow = sum(np.asarray(bright.filter(ImageFilter.GaussianBlur(r)).resize((1080, 1920), Image.BICUBIC), np.float32) * w / 255 for r, w in ((4, .10), (20, .10)))
    a = (1 - (1 - a) * (1 - glow)) * VIGNETTE * (1 - shade * .6 * SHADE)
    noise = Image.fromarray(np.uint8(np.clip(128 + 40*rng.normal(size=(1920, 1080)), 0, 255))).filter(ImageFilter.GaussianBlur(.6))
    noise = (np.asarray(noise, np.float32)[..., None] - 128) / 40 * .022
    a += noise * (.35 + np.sqrt(np.clip(a, 0, 1)) * (1 - a) * 1.6)
    return Image.fromarray(np.uint8(np.clip(a, 0, 1) * 255 + .5))


def draw(n):
    picture = film(Image.open(frames[n]).convert("RGB"), ease(n, TITLE - 6, FRAMES + 99, 20))
    layer = Image.new("RGBA", picture.size, (255, 255, 255, 0))
    d = ImageDraw.Draw(layer)
    for text, face, at, a, b, k in (("You walk by. It watches.", line, 1560, WIDE + 28, CLOSE - 8, 8), ("“Who, me? I wasn’t looking.”", line, 1560, CLOSE + 16, CRASH, 5),
                                    ("Project Focus", title, 330, TITLE, FRAMES + 99, 14), ("github.com/initialneil/focus-project", link, 440, TITLE + 12, FRAMES + 99, 14)):
        if (v := ease(n, a, b, k)) > 0:
            d.text((540, at), text, font=face, anchor="mm", fill=(255, 255, 255, int(240 * v)))
    return Image.alpha_composite(picture.convert("RGBA"), layer).convert("RGB")


if only:
    for n in only:
        draw(n).save(here / f"adcut_{n:04d}.png")
    raise SystemExit

mix = np.zeros((RATE * FRAMES // FPS, 2))
at = partial(put, mix)
t = clock(FRAMES / FPS)
mix += (.010 * band(len(t), 60, 500) + .003 * band(len(t), 1500, 5000))[:, None]            # a quiet room
for a, b in zip(HEAD, HEAD[1:]):                          # its motor, small and near
    turn = max(abs(b[1] - a[1]), abs(b[2] - a[2]))
    if turn > 6 and a[0] < CRASH + 7:
        pace = turn / (b[0] - a[0])
        at(a[0], servo(b[0] - a[0] + 2, 190, 260 + 40 * min(pace, 12)), .035 + .006 * min(pace, 10))
at(GLOW, tick(2900), .22)
at(GLOW + 1, bell(1108.7, 1.6), .07)
low = clock(2.7)                                          # a held low note under the dark opening, let go at the cut
at(1, fade((np.sin(2*np.pi*55*low) + .5*np.sin(2*np.pi*110.3*low) + .2*np.sin(2*np.pi*165*low)) * (low/low[-1]) ** .7, .3, .05), .17)
for i, f in enumerate(range(WIDE + 5, 139, 12)):          # footsteps cross the room, then stop
    at(f, step(), .34, -.7 + .22 * i)
at(CLOSE + 9, tick(900), .25)                             # caught
for f in (CLOSE + 24, CLOSE + 36):
    at(f, tick(1900), .05)
rush = clock(.42)
at(CRASH - 2, fade(band(len(rush), 200, 5000) * (rush/rush[-1]) ** 2.5, .01, .06), .34)
boom = clock(1.6)
at(CRASH + 7, fade(np.sin(2*np.pi*(46*boom + 9*(1-np.exp(-boom*14)))) * np.exp(-boom*3.2), .003, .3), .62)
pad = clock((FRAMES - CRASH - 7) / FPS)                   # warm chord for the slow turn
chord = sum(a * np.sin(2*np.pi*f*pad + 1.5*np.sin(2*np.pi*.13*pad + p)) for f, a, p in
            ((69.3, 1, 0), (138.6, .8, 1), (207.7, .6, 2), (277.2, .4, 3), (349.2, .3, 4), (415.3, .25, 5)))
at(CRASH + 7, fade(chord / 3.3 * (1 - np.exp(-pad*1.6)), .05, 1.4), .15)
for f, note in ((TITLE, 830.6), (TITLE + 6, 1108.7), (TITLE + 12, 1396.9)):
    at(f, bell(note, 2.4), .06)
save(mix, here / "advert.wav")

out = here / "focus-advert.mp4"
encode = subprocess.Popen(f"ffmpeg -loglevel error -y -f rawvideo -pix_fmt rgb24 -s 1080x1920 -r {FPS} -i - -i".split() + [
    str(here / "advert.wav"), "-shortest", *"-vf scale=out_color_matrix=bt709 -af loudnorm=I=-16:TP=-1.5:LRA=11 -c:v libx264 -preset slow -crf 16 -pix_fmt yuv420p "
    "-colorspace bt709 -color_primaries bt709 -color_trc bt709 -c:a aac -b:a 192k -ar 48000 -movflags +faststart".split(), str(out)], stdin=subprocess.PIPE)
for n in frames:
    done = draw(n)
    if n == 318:
        done.save(here / "focus-advert-cover.jpg", quality=95)
    encode.stdin.write(done.tobytes())
encode.stdin.close()
if encode.wait():
    raise SystemExit("ffmpeg failed")
print(out)
