"""Synthesise the first film's sound from its beat sheet.

    uv run python reel/sound.py OUT.wav        beats match the frame numbers in build.py
"""
from functools import partial
from pathlib import Path
import sys

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from focus.synth import FPS, RATE, band, bell, clock, fade, put, save, servo, step, tick

FRAMES = 288
mix = np.zeros((int(RATE * FRAMES / FPS), 2))
at = partial(put, mix)
room = band(len(mix), 60, 700)
mix += (.012 * room)[:, None]
for i, f in enumerate(range(12, 91, 12)):                      # footfalls, crossing left to right
    at(f, step(), .34 + .05*i if f < 84 else .3, -.7 + .16*i)
at(51, servo(15, 240, 640), .10)                               # notices him passing
at(66, servo(18, 190, 260), .045)
at(86, servo(8, 420, 1150), .15)                               # whips back
at(94, tick(1900), .16)
at(97, tick(2500), .05)
at(121, servo(8, 200, 380), .07)                               # peek, pause, commit
at(131, servo(11, 220, 500), .09)
t = clock(.42)                                                 # crash zoom
at(145, fade(band(len(t), 250, 5000) * (t/t[-1])**2.4, .01, .02), .5)
t = clock(1.4)
at(154, fade(np.sin(2*np.pi*(38*t + 46*(1-np.exp(-t*9))/9)) * np.exp(-t*3.2), .003, .3), .75)
at(156, servo(38, 130, 210), .045)
t = clock(5.2)                                                 # slow-motion pad
pad = sum(np.sin(2*np.pi*f*t + p) for f, p in ((110, 0), (164.8, 1), (220.6, 2), (277.2, .5), (329.6, 1.7)))
at(160, fade(pad/5 * (.8+.2*np.sin(2*np.pi*.35*t)), 1.1, 1.3), .16)
for f, note, pan in ((176, 554.4, -.2), (182, 659.3, .1), (188, 880, .25)):
    at(f, bell(note), .13, pan)
at(262, servo(8, 260, 420), .05)                               # tiny nod
at(263, tick(1500), .05)
save(mix, sys.argv[1])
