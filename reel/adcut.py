"""Finish the advert: sound, a little lens and film, the title.

    uv run --project .. python adcut.py [FRAME ...]     renders/ad -> renders/focus-advert.mp4, or stills to check
"""
from functools import partial
from pathlib import Path
import sys

import numpy as np

from adbeats import CLOSE, CRASH, FRAMES, GLOW, HEAD, TITLE, WIDE
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from finish import encode, finish
from focus.synth import FPS, RATE, band, bell, clock, fade, put, save, servo, step, tick

here = Path(__file__).resolve().parent / "renders"
only = [int(a) for a in sys.argv[1:]]
frames = {n: here / f"ad/frame_{n:04d}.png" for n in only or range(1, FRAMES + 1)}
if missing := [f.name for f in frames.values() if not f.exists()]:
    raise SystemExit(f"{len(missing)} frames missing, first {missing[0]}. Run: ./run.sh ad.py 1-{FRAMES}")


if only:
    for n in only:
        finish(frames[n], n, TITLE).save(here / f"adcut_{n:04d}.png")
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

finish(frames[318], 318, TITLE).save(here / "focus-advert-cover.jpg", quality=95)
encode((finish(f, n, TITLE) for n, f in frames.items()), here / "advert.wav", here / "focus-advert.mp4")
