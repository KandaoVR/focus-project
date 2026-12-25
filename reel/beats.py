"""The second film's beat sheet, shared by picture, face, captions and sound. 24 fps, loops at 360."""
FRAMES = 360
WAKE, DUCK, POV, BACK, TRICK, MEETING, OVER, YAWN, DARK = 28, 84, 106, 140, 152, 202, 240, 254, 304
# frame, feeling, where the eyes go (x, y)
FACE = [(1, "asleep", 0, 0), (WAKE, "droop", 0, .3), (37, "shock", 0, 0), (48, "calm", -.9, 0), (62, "calm", .9, 0),
        (74, "calm", 0, 0), (DUCK, "ask", .35, .3), (POV, "zoom", .8, .5), (BACK, "happy", .5, .3), (TRICK, "laugh", 0, 0),
        (MEETING, "duty", 0, 0), (OVER, "sly", .8, 0), (YAWN, "yawn", 0, 0), (276, "droop", 0, .4), (286, "shock", 0, 0),
        (293, "droop", 0, .4), (306, "asleep", 0, 0)]
# frame, pan, tilt. Positive pan turns to screen right, positive tilt looks down.
HEAD = [(1, 6, 44), (WAKE, 6, 44), (33, 4, 30), (39, 0, -16), (43, 0, -8), (47, 0, -6), (52, -40, -8), (60, -40, -8),
        (66, 34, -8), (74, 34, -7), (80, 0, -5), (DUCK, 0, -5), (89, 52, 24), (92, 48, 21), (98, 48, 21), (102, 50, 26),
        (POV, 50, 27), (BACK, 48, 20), (146, 0, -6), (TRICK, 0, -6), (157, -34, -14), (163, 34, 8), (169, -34, 8),
        (175, 34, -14), (181, -26, -4), (187, 0, 14), (192, 0, -14), (197, 0, -4), (MEETING, 0, -4), (205, 0, 0),
        (OVER, 0, 0), (245, 28, 2), (251, 28, 2), (YAWN, 14, 0), (264, 0, -22), (272, 0, -20), (282, 8, 26), (285, 8, 28),
        (289, 6, 4), (293, 6, 6), (302, 7, 34), (312, 6, 44), (FRAMES, 6, 44)]
