"""Off duty: it only beeps while you are in the room. 24 fps."""
FRAMES = 408
ROOM, ALONE, DUCK, BACK = 1, 128, 280, 322
# line, first frame, who. Lengths come from the recordings.
NIGHT, YES, TIRED, SAME, AGAIN, SQUEAK = 6, 53, 164, 286, 344, 352
SHUT, OPEN = (104, 122), (330, 337)                       # the door
TITLE = 358
HEAD = [(1, 3, -13), (50, 3, -13), (53, 3, 4), (57, 3, -11), (61, 3, 4), (66, 3, -12), (74, 3, -11), (100, 46, -8), (124, 46, -8),
        (ALONE, 46, -6), (134, 46, -6), (140, -44, -2), (149, -44, -2), (156, 0, 0), (162, 0, 0), (174, 0, 27), (186, 0, 27),
        (194, -4, 4), (200, 12, 2), (206, -12, 2), (212, 5, 0), (222, 0, 0), (232, 0, 4), (240, 0, -20), (258, 6, -21), (268, 0, 24), (DUCK, 0, 24),
        (306, 0, 24), (316, 62, 12), (331, 62, 12), (336, 3, -13), (AGAIN, 3, -13), (347, 3, 4), (350, 3, -11), (353, 3, 4), (358, 3, -12), (FRAMES, 10, -11)]
# frame, where the shadow is on the wall, 0 looks where it goes and 1 looks at us
SHADOW = [(1, .02, 1), (62, .02, 1), (70, .03, 0), (102, .42, 0), (OPEN[0]-1, .42, 0), (OPEN[0], .30, 1), (340, .20, 1), (FRAMES, .17, 1)]
