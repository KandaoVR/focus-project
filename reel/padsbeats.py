"""The score of Pads. Picture and sound both read it. A beat is 12 frames.

Parts: 0 hat, 1 bell, 2 clap, 3 and 5 bass, 6 and 8 kick, 4 the one in the middle who cannot count.
"""
PART = [0, 1, 2, 3, 8, 5, 6, 4, 6, 5, 0, 3, 2, 8, 1]       # five rows of three, from the top
BEAT, WIDE = 12, 1
CLOSE, WIDE2, FRAMES = 1 + 12*12, 1 + 17*12, 28*12
# beat -> pads that play on it. Halves are off-beats.
GROOVE = {0: (6, 8), .5: (0,), 1: (2,), 1.5: (0,), 2: (6, 3), 2.5: (8, 0), 3: (2, 5), 3.5: (0, 1)}
WRONG = (4.66, 6.75, 8.33, 9.3, 10.66, 11.4)              # number four, never on the beat
SOLO = (17, 17.5, 18, 18.25, 18.5, 19, 19.5, 19.75, 20, 20.5)
LAST = 24


def hits():
    """(frame, part) for the whole film."""
    out = [(1 + BEAT*k*.5, p) for k, p in enumerate((6, 0, 2, 0, 3, 8, 5, 1))]            # they come in one by one
    for bar in (4, 8):
        out += [(1 + BEAT*(bar + b), p) for b, pads in GROOVE.items() for p in pads]
    out += [(1 + BEAT*b, 4) for b in (*WRONG, *SOLO)]
    out += [(1 + BEAT*(20 + b), p) for b, pads in GROOVE.items() for p in pads]
    out += [(1 + BEAT*(20 + b), 4) for b in (1, 2, 3, 3.5)] + [(1 + BEAT*LAST, p) for p in range(9)]
    return sorted(out)


HITS = hits()
STOP = 1 + 11.9*BEAT                                      # the music breaks off, everybody looks


def ease(t):
    t = min(max(t, 0), 1)
    return t*t*(3-2*t)


def aim_of(i, f):
    """Pan and tilt of a pad. A hit is a quick nod, and the body sways with the bar."""
    part, col, row = PART[i], i % 3 - 1, i // 3 - 2
    b = (f-1) / BEAT
    pan = tilt = 0.
    for at, pad in HITS:
        if pad == part and -1 < f-at < 14:
            t = f - at
            tilt += (17 if part in (6, 8, 4) else 11) * (ease((t+1)/2) if t < 1 else ease(1 - (t-1)/9))
    if 4 <= b < 11.9 or b >= 20 and b < LAST:             # sway, left and right, one change every two beats
        side = 1 if int(b/2) % 2 else -1
        turn = ease((b % 2) / .45)
        sway = 20 * side * (2*turn - 1)
        sway *= ease((b-4)/.5) if b < 11.9 else ease((b-20)/.5)
        pan = -sway if part == 4 and b < 12 else sway        # guess who
    if part != 4:                                            # the look
        k = ease((b-11.9)/.35) * (1 - ease((b-19.6)/.5))
        pan, tilt = pan*(1-k) - k*col*(68 if abs(row) < 2 else 50), tilt*(1-k) + k*(-row*16 if col == 0 else -row*11)
    elif 12 <= b < 17:                                    # caught: freezes, glances left, glances right, shrinks
        for a, z, p, t in ((12.6, 13.6, -38, -4), (13.8, 14.8, 38, -4), (15.1, 16.6, 0, 20)):
            k = ease((b-a)/.25) * (1 - ease((b-z)/.25))
            pan, tilt = pan + k*p, tilt + k*t
    elif 17 <= b < 20:                                    # and then it goes for it
        k = int((b-17)*2)
        pan += (1 if k % 2 else -1) * 30 * (2*ease(((b-17)*2 % 1)/.6)-1) * ease((b-17)/.2)
    if b >= LAST:                                         # everybody to the camera, hold
        pan = 0
        tilt = tilt*.6 - 4*ease((b-LAST-.6)/.5)
    return pan, tilt


def glow_of(i, f):
    b, level, part = (f-1) / BEAT, .30, PART[i]
    if part != 4 and 11.9 <= b < 19.6:
        level = .12
    for at, pad in HITS:
        if pad == part and 0 <= f-at < 12:
            level = max(level, 1.9 * (1 - (f-at)/12)**1.4)
    return max(level, .9*ease((b-LAST-.5)/.5))
