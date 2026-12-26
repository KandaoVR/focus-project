"""Do not move: a tower grows on its head, one block a beat, until a ball rolls by. A beat is 12 frames.

Everything is told in the time of the physics. clock() turns a film frame into that time, slow while it falls.
"""
FRAMES, TITLE = 346, 296
DROPS = [8, 20, 32, 44, 56, 68, 80, 104]                  # when each block touches down, the last one after a pause
FALL = 11                                                 # frames from letting go to touching down
SNAP = 206                                                # it cannot help itself
HEAD = [(1, 0, 0), (122, 0, 0), (134, -11, 2), (160, 11, 2), (174, 0, 0), (SNAP-3, 0, 0), (SNAP+4, 26, 26), (SNAP+18, -24, 28),
        (SNAP+34, -14, 26), (SNAP+44, 0, 0), (SNAP+54, 0, 0), (SNAP+60, 0, 12), (400, 0, 12)]
BALL = [(1, -.22), (114, -.22), (172, .22), (SNAP-14, .22), (SNAP+14, -.13), (SNAP+40, -.07), (SNAP+62, -.040), (400, -.040)]
SLOW = (SNAP+2, 44, .36)                                  # from this film frame, this many frames, at this speed


def clock(f):
    at, long, speed = SLOW
    return f if f <= at else at + (f-at)*speed if f <= at+long else at + long*speed + (f-at-long)
