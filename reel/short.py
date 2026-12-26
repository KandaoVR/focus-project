"""Sound and finish for the short films.

    uv run --project .. python short.py pads|statues|stack|secret|copycat [--from DIR] [FRAME ...]     -> renders/focus-NAME.mp4, or stills
"""
from functools import partial
from pathlib import Path
import argparse
import importlib
import wave

import numpy as np

from finish import encode, finish, here, work
from focus.sounds import chord, quack
from focus.synth import FPS, RATE, band, bell, clock, fade, put, save, servo, step, tick

SCALE = [277.2, 311.1, 349.2, 415.3, 466.2, 554.4, 622.3, 698.5, 830.6, 932.3, 1108.7, 1396.9]     # five notes of D flat, the key of the advert


def kick():
    t = clock(.32)
    return fade(np.sin(2*np.pi*(48*t + 5.5*(1-np.exp(-t*32)))) * np.exp(-t*11), .001)


def clap():
    t = clock(.2)
    return fade(band(len(t), 900, 4200) * (np.exp(-t*30) + .8*np.exp(-np.abs(t-.012)*400) + .8*np.exp(-np.abs(t-.024)*400)), .001)


def hat():
    t = clock(.07)
    return fade(band(len(t), 7000, 15000) * np.exp(-t*70), .001)


def bass(pitch):
    t = clock(.42)
    return fade(np.tanh(2.2*np.sin(2*np.pi*pitch*t) + .8*np.sin(4*np.pi*pitch*t)*np.exp(-t*12)) * np.exp(-t*5), .004)


def tok(pitch, seconds=.16):
    """Wood on wood."""
    t = clock(seconds)
    return fade((np.sin(2*np.pi*pitch*t) + .5*np.sin(2*np.pi*pitch*2.76*t)*np.exp(-t*40)) * np.exp(-t*30) + .3*band(len(t), 800, 5000)*np.exp(-t*150), .001)


def slide(a, b, seconds, power=1.):
    """A gliding whistle: up is a question, down is a sigh, quick is a hop."""
    t = clock(seconds)
    phase = 2*np.pi*np.cumsum(a * (b/a) ** ((t/t[-1])**power)) / RATE
    return fade((np.sin(phase) + .2*np.sin(2*phase)) * np.sin(np.pi*np.clip(t/t[-1], 0, 1))**.5, .005, .03)


def whoosh(seconds, low=200, high=3500):
    t = clock(seconds)
    return fade(band(len(t), low, high) * np.sin(np.pi*t/t[-1])**2, .01)


def voice(name):
    with wave.open(str(work / f"voices/{name}.wav")) as w:
        x = np.frombuffer(w.readframes(w.getnframes()), np.int16) / 32768
        x = np.interp(np.arange(0, len(x), w.getframerate()/RATE), np.arange(len(x)), x)
    return x / np.abs(x).max()


def motor(at, head, gain=1., now=lambda f: f):
    for a, b in zip(head, head[1:]):
        turn = max(abs(b[1]-a[1]), abs(b[2]-a[2]))
        if turn > 6:
            long = now(b[0]) - now(a[0])
            pace = turn / long
            at(now(a[0]), servo(long + 2, 190, 260 + 40*min(pace, 12)), gain * (.035 + .006*min(pace, 10)))


def ending(at, title, frames, gain=1.):
    at(title - 2, chord((frames - title + 2) / FPS), .20*gain)
    for f, note in ((title, 830.6), (title + 6, 1108.7), (title + 12, 1396.9)):
        at(f, bell(note, 2.4), .07*gain)


def pads(at, b):
    beat = lambda k: 1 + k*b.BEAT
    for f, part in b.HITS:
        k = (f-1) / b.BEAT
        if k == b.LAST:
            continue
        if part == 4:
            solo = k >= 17
            note = SCALE[[5, 7, 8, 7, 8, 10, 9, 8, 7, 8][b.SOLO.index(k)]] if k in b.SOLO else SCALE[7 + int(k) % 3] if solo else [392., 587.3, 440.][int(k) % 3]
            at(f, bell(note, 1.1), .15 if solo else .13)
        elif part == 0:
            at(f, hat(), .10, -.4)
        elif part == 1:
            at(f, bell(SCALE[5 + int(k/4) % 3], .9), .07, .3)
        elif part == 2:
            at(f, clap(), .20, .3)
        elif part in (3, 5):
            at(f, bass([69.3, 69.3, 51.9, 58.3][int(k/2) % 4]), .17)
        else:
            at(f, kick(), .52)
        at(f, tick(2100 + 90*part), .015)
    at(b.STOP - 1, servo(9, 150, 520), .13)                # they all turn at once
    at(b.STOP + 1, servo(8, 170, 610), .10, -.5)
    at(b.STOP + 2, servo(8, 140, 450), .10, .5)
    for k, lo, hi in ((12.6, 200, 420), (13.8, 200, 500), (15.1, 330, 180)):
        at(beat(k), servo(6, lo, hi), .05)
    at(beat(15.3), slide(740, 520, .32), .05)              # oh no
    at(beat(19.6), servo(7, 160, 520), .10)
    at(beat(b.LAST), kick(), .6)
    at(beat(b.LAST), clap(), .2)
    ending(at, beat(b.LAST), b.FRAMES)


def statues(at, b):
    motor(at, b.HEAD, 1.5)
    for i, f in enumerate(b.COUNTS):
        at(f, bell(SCALE[[5, 7, 8][i % 3]], 1.2), .15)
        at(f, tok(420), .10)
    for duck, hops in b.HOPS.items():
        for f, to in hops:
            near, pan = .4 + .6*to, (-.1, .5, -.5)[duck]
            at(f, slide(300 + 90*duck, 620 + 160*duck, .16), .045*near, pan)
            at(f + b.AIR, tok(170 + 30*duck, .10), .22*near, pan)
    for f in (46, 101):                                    # nobody breathes
        at(f, tick(900), .16)
        for k in range(3):
            at(f + 5 + 5*k, slide(900, 1150, .07), .018*(.7**k), .3)           # one of them wobbles
    at(118, slide(330, 440, .5), .03)
    for f in (187, 203, 218):
        at(f + 8, slide(415, 620, .22), .05)               # hm? hm?
    at(b.LAND - 9, slide(1500, 520, .36), .05)
    at(b.LAND, quack(820, .13), .22)
    at(b.LAND, tok(150), .3)
    at(272, quack(700, .22), .26)
    at(278, quack(1000, .13), .13, -.6)
    at(282, quack(900, .13), .13, .6)
    ending(at, b.TITLE, b.FRAMES)


def stack(at, b):
    film = lambda t: next(f for f in range(1, 999) if b.clock(f) >= t)
    motor(at, b.HEAD[:5], .8)
    motor(at, b.HEAD[5:], 1.4, film)
    for i, f in enumerate(b.DROPS):
        at(f, tok(SCALE[i + (i > 6)] * 1.5), .34)
        at(f, bell(SCALE[i + 3], .9), .06)
        at(f, tok(140), .25)
        if i < 6:
            at(f + 6, hat(), .035)
    rolling = lambda long: fade(band(int(long*RATE), 90, 700) * (1 + .5*np.sin(2*np.pi*7*clock(long))), .5, .5)
    at(122, rolling(1.8), .09)
    for k in range(9):                                     # it is so hard not to look
        at(124 + 5*k, tick(1500 + 60*k), .035)
    at(126, slide(300, 720, 2., 1.5), .035)
    at(188, rolling(1.4), .10, .4)
    at(b.SNAP - 1, tick(2900), .2)
    at(b.SNAP + 2, whoosh(1.7, 60, 900), .30)              # slow motion
    at(b.SNAP + 2, slide(620, 105, 1.75), .05)
    path = np.load(work / "stack-fall.npy")
    jolt = np.abs(np.diff(path[:, :, 2], 2, axis=0))       # a block that stops falling makes a noise
    for i in range(1, path.shape[1]):
        for t in range(b.SNAP + 4, 236):
            if jolt[t-1, i] > .008 and jolt[t-1, i] >= jolt[t-2:t+1, i].max():
                at(film(t), tok(260 + 60*i, .2), min(.24, 9*jolt[t-1, i]), .1*i)
    at(film(250), slide(520, 390, .3), .06)                # oops
    ending(at, b.TITLE, b.FRAMES)


def secret(at, b):
    # The motor is its other way of speaking, so it never hums under words.
    words = ((b.TIRED - 2, b.DUCK), (b.SAME, b.SAME + 32))
    for a, c in zip(b.HEAD, b.HEAD[1:]):
        if not any(a[0] < end and c[0] > start for start, end in words):
            motor(at, (a, c), 1.2)
    at(b.NIGHT, voice("night"), .42, .25)
    beep = lambda f, *notes: [at(f + 4*i, bell(n, .8), .13) for i, n in enumerate(notes)]
    beep(b.YES, 830.6, 1108.7, 1396.9)                     # as if it knew no words
    for i, f in enumerate(range(70, 104, 8)):
        at(f, step(), .30 - .03*i, .1 + .15*i)
    at(b.SHUT[0], slide(210, 150, .6), .03, .6)
    at(b.SHUT[1], tok(95, .3), .55, .5)
    at(b.SHUT[1] + 2, tick(1300), .12, .5)
    for i in range(3):
        at(b.SHUT[1] + 9 + 9*i, step(), .07*.6**i, .8)
    at(b.TIRED, voice("tired"), .60)
    at(b.SAME, voice("same"), .62, .3)
    at(b.OPEN[0] - 14, step(), .13, .7)
    at(b.OPEN[0] - 7, step(), .2, .6)
    at(b.OPEN[0], tick(1300), .2, .5)
    at(b.OPEN[0], slide(150, 230, .3), .04, .5)
    for again, squeak in zip(b.AGAIN, b.SQUEAK):
        beep(again, 830.6, 1108.7, 1396.9)
        at(squeak, quack(1150, .16), .2, .3)
    ending(at, b.TITLE, b.FRAMES, .8)


def copycat(at, b):
    """Focus asks in bells, the box answers through its buzzer."""
    buzz = lambda pitch, long=.09: fade(np.tanh(2.5*np.sin(2*np.pi*pitch*clock(long))), .004, .02)
    motor(at, b.HEAD, 1.4)
    at(b.ON, tick(1500), .15, .4)
    for i, n in enumerate((5, 8, 10)):
        at(b.ON + 2 + 3*i, buzz(2*SCALE[n], .07), .06, .4)
    at(b.ON + 3, bell(1661.2, .8), .10, -.3)               # oh!
    at(29, tick(2400), .09, .4)
    for f, n in b.CALLS:
        at(f, bell(SCALE[n], 1.), .15, -.3)
        at(f, tok(150), .22)
    for f, n in b.ANSWERS:
        at(f, buzz(2*SCALE[n]), .07, .4)
        at(f, tok(230), .12, .4)
    for i, n in enumerate((5, 7, 8, 10)):                  # the difficult one
        at(b.WIGGLE + 1 + 4*i, bell(SCALE[n], .8), .13, -.3)
        at(b.WIGGLE + 25 + 4*i, buzz(2*SCALE[n], .07), .07, .4)
    for f in (145, b.WIGGLE, 169, 181, 193):
        at(f, kick(), .4)
    at(211, tick(2400), .20, .3)                           # blink
    at(217, tick(1900), .16, .3)
    at(b.TRY + 1, slide(415, 560, .25), .05, -.3)
    for f in (240, 244, 248):                              # nnngh
        at(f, servo(4, 210, 330), .07, -.3)
    at(b.LAMP[0], tok(300, .1), .30, -.2)                  # off
    at(b.LAMP[1], tick(1200), .2, -.2)                     # and on
    at(b.LAMP[1], bell(1108.7, 1.2), .10, -.2)
    at(b.HAPPY[0], buzz(1661.2, .06), .06, .4)
    at(b.HAPPY[0] + 4, buzz(2217.5, .10), .06, .4)
    for f in b.TOGETHER:
        at(f, tick(2100), .18)
        at(f, bell(1396.9, .9), .06)
    ending(at, b.TITLE, b.FRAMES)


SAYS = [(6, 50, "Good night, little guy."), (200, 236, "Ugh…"), (225, 265, "Pretending I can’t speak…"), (278, 315, "…is so exhausting."), (322, 352, "Tell me about it.")]

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("name", choices=["pads", "statues", "stack", "secret", "copycat"])
    p.add_argument("--from", dest="folder", type=Path)
    p.add_argument("stills", nargs="*", type=int)
    a = p.parse_args()
    b = importlib.import_module(a.name + "beats")
    title = 1 + b.BEAT*b.LAST if a.name == "pads" else b.TITLE
    folder = a.folder or work / a.name
    says = lambda n: next((s for x, y, s in reversed(SAYS) if x <= n < y), None) if a.name == "secret" else None
    one = lambda n: finish(folder / f"frame_{n:04d}.png", n, title, says(n), {"pads": 1.4, "stack": .6}.get(a.name, 1.))
    if a.stills:
        for n in a.stills:
            one(n).save(work / f"{a.name}cut_{n:04d}.png")
        raise SystemExit
    if missing := [n for n in range(1, b.FRAMES + 1) if not (folder / f"frame_{n:04d}.png").exists()]:
        raise SystemExit(f"{len(missing)} frames missing, first {missing[0]}. Run: ./run.sh {a.name}.py 1-{b.FRAMES}")
    mix = np.zeros((RATE * b.FRAMES // FPS, 2))
    air = clock(b.FRAMES / FPS)[:len(mix)]
    mix += (.006*band(len(air), 60, 500) + .002*band(len(air), 1500, 5000))[:, None]
    globals()[a.name](partial(put, mix), b)
    save(mix, work / f"{a.name}.wav")
    out = here / f"focus-{a.name}{'-draft' if a.folder else ''}.mp4"
    if not a.folder:
        one(b.FRAMES).save(here / f"focus-{a.name}-cover.jpg", quality=95)
    encode(map(one, range(1, b.FRAMES + 1)), work / f"{a.name}.wav", out)
