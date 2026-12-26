"""Sounds made from numbers, for the films and for the app. No samples, so nothing to license."""
import wave

import numpy as np

RATE, FPS = 48000, 24
rng = np.random.default_rng(7)


def put(mix, frame, sound, gain=1., pan=0.):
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


def save(mix, path):
    assert np.isfinite(mix).all()
    mix = np.tanh(1.5 * mix)
    mix *= .82 / np.abs(mix).max()
    with wave.open(str(path), "wb") as out:
        out.setparams((2, 2, RATE, 0, "NONE", ""))
        out.writeframes((mix * 32767).astype("<i2").tobytes())
