"""Pads. A wall of Focus units plays a beat, and the one in the middle cannot count.

    ./run.sh pads.py [--draft] [FRAME ...]         120 beats a minute, so 12 frames a beat
"""
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from padsbeats import CLOSE, FRAMES, WIDE2, aim_of, glow_of
from product import grain, shader
from kit import solid
from stage import Focus, film, panel, roll, room, start, steady

scene, cam, args = start("pads", FRAMES)
W, H, D, T = .118, .128, .125, .007                       # one cubby, and the board between two
PAINT = [(.05, .16, .42), (.80, .10, .055), (.90, .68, .10), (.93, .42, .03), (.03, .30, .27), (.72, .13, .20), (.42, .60, .52), (.88, .80, .66), (.05, .16, .42), (.86, .27, .16), (.90, .68, .10), (.03, .30, .27), (.80, .10, .055), (.93, .42, .03), (.90, .68, .10), (.03, .30, .27), (.88, .80, .66), (.72, .13, .20), (.05, .16, .42), (.42, .60, .52), (.86, .27, .16)]
wood = grain(shader("Painted board", (.035, .028, .024), .42), size=.0008, height=.00003)
units, lamps = [], []
for i in range(15):
    col, row = i % 3 - 1, 2 - i // 3
    x, z = col*(W+T), row*(H+T)
    back = grain(shader(f"Paint {i}", PAINT[i], .55), size=.0007, height=.00003)
    solid("Back", (x, D/2, z + H/2), (W, .004, H), back, 0)
    solid("Floor", (x, 0, z - .002), (W, D, .004), back, 0)
    solid("Ceiling", (x, 0, z + H + .002), (W, D, .004), back, 0)
    for s in (-1, 1):
        solid("Side", (x + s*(W/2 + .002), 0, z + H/2), (.004, D, H), back, 0)
    u = Focus((x, .004, z + .0004))
    units.append(u)
    lamps.append(panel(f"Lamp {i}", (x, -.030, z + H - .003), (.085, .03), .10, (1, .93, .84), (x, .01, z)))
for k in range(6):                                       # the front edges of the boards
    if k < 4:
        solid("Upright", ((k-1.5)*(W+T), -D/2, H/2), (T-.0002, .003, 5*(H+T) + T), wood, .0008)
    solid("Shelf", (0, -D/2 - .0004, (k-2)*(H+T) - T/2), (3*(W+T) + T, .003, T-.0002), wood, .0008)
solid("Wall", (0, -D/2 + .004, H/2), (3, .002, 3), wood, 0).visible_camera = True
wall = bpy.data.objects["Wall"]
hole = solid("Hole", (0, -D/2, H/2), (3*(W+T), .1, 5*(H+T)), wood, 0)
hole.hide_render = True
cut = wall.modifiers.new("Hole", "BOOLEAN")
cut.object, cut.solver = hole, 'EXACT'
panel("Front left", (-.55, -.9, .55), (.5, .7), .75, (1, .86, .70), (0, 0, .06))
panel("Front right", (.7, -.8, .1), (.3, .8), .45, (.62, .90, 1), (0, 0, .06))
room("photo_studio_loft_hall", .018)

spot = lambda i: ((i % 3 - 1)*(W+T), (2 - i//3)*(H+T))     # where unit i stands
def near(a, b, i, az, distance, dx=.004):
    x, z = spot(i)
    return [(a, az, distance, z + .070, x + dx, 0, z + .062, 85, 5), (b, az*.55, distance*.92, z + .066, x + dx, 0, z + .062, 85, 5)]


# two hits close up, then the whole wall
VIEW = {1: near(1, 12, 8, 16, .34), 13: near(13, 24, 2, -14, .32),
        25: [(25, -9, 1.36, .02, 0, 0, .064, 85, 9), (96, 4, 1.56, .09, 0, 0, .064, 85, 9)],
        97: [(97, -8, .74, .10, 0, 0, .064, 85, 7), (CLOSE-1, 5, .70, .07, 0, 0, .064, 85, 7)],
        CLOSE: near(CLOSE, WIDE2-1, 7, -10, .40),
        WIDE2: [(WIDE2, 7, .60, .060, 0, 0, .064, 85, 6), (240, -3, .84, .070, 0, 0, .064, 85, 7)],
        241: [(241, 6, 1.36, .10, 0, 0, .064, 85, 9), (FRAMES, 0, 1.62, .064, 0, 0, .064, 85, 9)]}
SHARP = {1: 8, 13: 2, 97: 7, CLOSE: 7, WIDE2: 7}
for f in range(1, FRAMES + 1):
    for i, u in enumerate(units):
        glow = glow_of(i, f)
        u.pose(f, *aim_of(i, f), glow)
        lamps[i].data.energy = .018 + (.11 if i == 7 else .19)*glow**1.3
        lamps[i].data.keyframe_insert("energy", frame=f)
    shot = max(s for s in VIEW if s <= f)
    film(cam, f, steady(VIEW[shot], f), units[SHARP[shot]].front() if shot in SHARP else Vector((0, -.02, .06)), shot, .0012)
roll(scene, args, "pads", tuple(VIEW)[1:])
