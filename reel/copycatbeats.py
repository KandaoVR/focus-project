"""Copycat: the new flatmate is all face. It copies every move, until it does the one thing Focus cannot. 24 fps, 12 frames a beat."""
FRAMES, TITLE = 360, 301
OPEN, CALL1, ANSWER1, CALL2, ANSWER2, FAST, WIGGLE, BLINK, TRY, BOTH = 1, 49, 61, 73, 85, 97, 157, 205, 229, 277
ON = 16                                                   # its screen lights up
P, T = 52, 17                                             # where the box is, seen from the lens
# frame, pan, tilt
HEAD = [(1, 0, 0), (4, 0, 0), (10, P, T), (ON, P, T), (19, P-6, T-24), (30, P-6, T-24), (40, P, T), (47, P, T+3),
        (CALL1, P, T), (54, P, T-26), (68, P, T-26), (CALL2, P, T-26), (78, P, T+12), (92, P, T+12), (FAST, P, T),
        (101, P-30, T), (109, P-30, T), (113, P+26, T), (121, P+26, T), (125, P, T-24), (131, P, T-24), (135, P, T+12), (141, P, T+12), (146, P, T), (WIGGLE, P, T),
        (160, P-20, T), (164, P+20, T), (168, P-20, T), (172, P+20, T), (176, P, T), (BLINK, P, T), (212, P, T), (216, P, T-7), (TRY, P, T-4),
        (237, P, T-4), (240, P-3, T+4), (242, P+3, T+4), (244, P-3, T+5), (246, P+3, T+5), (248, P-2, T+6), (251, P, T+6), (259, P, T-8), (270, P, T-8),
        (BOTH, P, T), (294, P, T), (302, 6, -6), (FRAMES, 10, -6)]
# frame, eyes sideways and up in half screens, how open, how big. It answers one beat later.
EYES = [(1, 0, 0, 0, 1), (ON, 0, 0, 0, 1), (ON+3, 0, 0, 1, 1.12), (24, 0, 0, 1, 1), (28, 0, 0, 0, 1), (31, 0, 0, 1, 1), (42, 0, 0, 1, 1),
        (ANSWER1, 0, 0, 1, 1), (64, 0, .30, 1, 1), (82, 0, .30, 1, 1), (ANSWER2, 0, .30, 1, 1), (88, 0, -.26, 1, 1), (98, 0, -.26, 1, 1), (102, 0, 0, 1, 1),
        (107, 0, 0, 1, 1), (110, -.34, 0, 1, 1), (119, -.34, 0, 1, 1), (122, .34, 0, 1, 1), (129, .34, 0, 1, 1), (132, 0, .30, 1, 1), (139, 0, .30, 1, 1), (142, 0, -.26, 1, 1), (148, 0, -.26, 1, 1), (152, 0, 0, 1, 1),
        (181, 0, 0, 1, 1), (184, -.3, 0, 1, 1), (188, .3, 0, 1, 1), (192, -.3, 0, 1, 1), (196, .3, 0, 1, 1), (200, 0, 0, 1, 1),
        (210, 0, 0, 1, 1), (213, 0, 0, 0, 1), (216, 0, 0, 0, 1), (219, 0, 0, 1, 1), (252, 0, 0, 1, 1), (256, 0, .06, 1, 1.25), (BOTH, 0, .06, 1, 1.25), (284, 0, 0, 1, 1),
        (292, 0, 0, 1, 1), (FRAMES, -.05, .05, 1, 1)]
HAPPY = (285, 312)                                        # smiling eyes
LAMP = (253, 259)                                         # its own way to blink
TOGETHER = (318, 338)                                     # and now both, at the same time
CALLS = [(50, 5), (74, 3), (98, 5), (110, 7), (122, 8), (132, 3)]          # frame, note
ANSWERS = [(61, 5), (85, 3), (107, 5), (119, 7), (129, 8), (139, 3)]


def shut(f, at, half=3):
    """1 open, 0 shut, around the middle of a blink."""
    return min(1, abs(f-at)/half)
