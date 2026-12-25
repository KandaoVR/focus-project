"""Synthesise the reel's sound from its beat sheet. No samples, so nothing to license.

    uv run python reel/sound.py OUT.wav        beats match the frame numbers in build.py
"""
import sys
import wave

import numpy as np

RATE, FPS, FRAMES = 48000, 24, 288
rng = np.random.default_rng(7)
mix = np.zeros((int(RATE * FRAMES / FPS), 2))


def at(frame, sound, gain=1., pan=0.):
    start = int((frame - 1) / FPS * RATE)
    sound = sound[:len(mix) - start]
    mix[start:start+len(sound)] += gain * sound[:, None] * [np.sqrt((1-pan)/2), np.sqrt((1+pan)/2)]


def clock(seconds):
    return np.arange(int(seconds * RATE)) / RATE


def fade(x, a=.01, b=.03):
    a, b = int(a*RATE), int(b*RATE)
    x[:a] *= np.linspace(0, 1, a)
    x[-b:] *= np.linspace(1, 0, b)
    return x


def band(n, low, high):
    f = np.fft.rfftfreq(n, 1/RATE)
    s = np.fft.rfft(rng.normal(size=n)) * (1/(1+(low/np.maximum(f, 1))**4)) * (1/(1+(f/high)**4))
    x = np.fft.irfft(s, n)
    return x / np.abs(x).max()


def servo(frames, low, high):
    """Pitch follows speed: up, along, down. Gear teeth on top."""
    t = clock(frames / FPS)
    speed = np.clip(np.sin(np.pi * t / t[-1]), 0, 1) ** .6
    phase = 2*np.pi * np.cumsum(low + (high-low)*speed) / RATE
    x = .6*np.sin(phase) + .25*np.sin(2.01*phase) + .15*np.sign(np.sin(3*phase)) + .12*band(len(t), 1500, 6000)
    return fade(x * speed, .012, .04)


def step():
    t = clock(.16)
    return fade(np.sin(2*np.pi*(95-160*t)*t) * np.exp(-t*38) + .25*band(len(t), 300, 2500)*np.exp(-t*60), .002)


def tick(pitch):
    t = clock(.09)
    return fade(np.sin(2*np.pi*pitch*t) * np.exp(-t*55), .001)


def bell(pitch, seconds=2.8):
    t = clock(seconds)
    return fade(sum(a*np.sin(2*np.pi*pitch*m*t)*np.exp(-t*d) for m, a, d in
                    ((1, 1, 1.6), (2, .4, 2.6), (3.01, .18, 4), (5.4, .06, 7))), .004, .4)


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

assert np.isfinite(mix).all()
mix = np.tanh(1.5 * mix)
mix *= .82 / np.abs(mix).max()
with wave.open(sys.argv[1], "wb") as out:
    out.setparams((2, 2, RATE, 0, "NONE", ""))
    out.writeframes((mix * 32767).astype("<i2").tobytes())
