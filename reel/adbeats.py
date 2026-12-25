"""The advert's beat sheet, 24 fps. Frames where each shot starts, and what the head does."""
FRAMES = 348
WIDE, CLOSE, CRASH, TITLE = 67, 169, 223, 256
GLOW = 30                                                # the ring lights up
# frame, pan, tilt. Positive pan looks to screen right, positive tilt looks down. A servo: quick, then dead still.
HEAD = [(1, -14, 24), (16, -14, 24), (44, -20, -3), (66, -20, -3),
        (67, 0, 0), (90, 0, 0), (96, -34, -5), (102, -34, -5), (134, 36, -7), (150, 40, -7), (168, 40, -7),
        (169, 40, -7), (178, 40, -7), (183, 0, -1), (188, 0, 0), (196, 0, -11), (206, 0, -11), (216, 31, -7), (222, 31, -7),
        (223, 31, -7), (229, -9, -2), (246, -9, -2), (258, -12, -4), (348, -44, -3)]
# frame, where the shadow of the passer-by is on the wall in metres, how far the head is turned to us
SHADOW = [(67, -.34, 0), (76, -.28, 0), (128, .012, 0), (138, .034, 0), (150, .036, .15), (160, .036, 1), (348, .036, 1)]
