"""Statues: Focus counts, the ducks creep up, Focus turns round, nobody moved. 24 fps."""
FRAMES, TITLE = 336, 286
FRONT, DUCKS, GONE, END = 1, 109, 157, 229
COUNTS = (7, 19, 31, 73, 81, 89, 160, 167, 174)           # one, two, three
# frame, pan, tilt
HEAD = [(1, 0, 0), (38, 0, 0), (46, 172, -2), (64, 172, -2), (72, 0, 0), (94, 0, 0), (101, 172, 0),
        (DUCKS, 172, 0), (118, 172, 13), (136, 172, 13), (142, 172, 4), (150, 172, 4), (156, 4, 0),
        (GONE, 0, 0), (179, 0, 0), (187, 172, 0), (197, 172, 0), (203, 128, 4), (211, 128, 4), (218, 214, 4), (228, 214, 4),
        (END, 60, 0), (238, 0, 0), (252, 0, 2), (258, 0, -17), (276, 0, -17), (283, 0, 0), (FRAMES, 0, 0)]
LAND = 246                                                # something soft lands on its head
# duck -> (frame a hop starts, how far along its path it ends up). 0 is far away, 1 is right behind.
HOPS = {0: [(3, .10), (12, .20), (21, .30), (30, .40), (66, .52), (75, .66), (84, .80), (91, .92)],
        1: [(6, .10), (16, .22), (26, .34), (70, .48), (79, .62), (88, .76)],
        2: [(9, .12), (20, .26), (31, .40), (72, .56), (82, .70), (90, .84)]}
AIR = 8                                                   # frames in the air
END_POPS = {1: 266, 2: 272}                               # the others look round the sides


def hop(duck, f):
    """(progress, height 0 to 1, how far through the hop)"""
    done, t = 0., 1.
    for at, to in HOPS[duck]:
        if f >= at + AIR:
            done = to
        elif f >= at:
            t = (f-at) / AIR
            return done + (to-done)*t, 4*t*(1-t), t
    return done, 0., 1.


def rings():
    return [(c, True) for c in COUNTS]
