"""Statues, the playground game, against three rubber ducks.   ./run.sh statues.py [--draft] [FRAME ...]"""
from math import exp, pi, radians, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from product import dust
from stage import Focus, empty, film, held, key, panel, regrade, roll, room, scan, smooth, start, steady, sunlight, surface, track, window
from statuesbeats import AIR, COUNTS, DUCKS, END, END_POPS, FRAMES, FRONT, GONE, HEAD, LAND, hop

scene, cam, args = start("statues", FRAMES)
focus = Focus()
bpy.context.view_layer.update()
dust(["Base", "Arm", "Barrel"], 160)
surface("oak_veneer_01", (.2, .5, 0), (0, 0, pi/2), 1.5)
surface("beige_wall_001", (.3, 1.05, .4), (pi/2, 0, 0), 1., (.13, .30, .32))
SIZE = (.050, .058, .043)                                 # metres tall
PATH = [((.115, .60), (-.004, .056)), ((.21, .68), (.080, .150)), ((-.02, .72), (-.060, .098))]     # far, near
ducks = []
for size in SIZE:                                         # the scan is about 29 cm tall
    grip, dims = held(scan("rubber_duck_toy"))
    DIM = float(dims[2])
    ducks.append(grip)
    for m in {s.material for o in grip.children for s in o.material_slots}:
        regrade(m, .535, 1.0)                             # the classic yellow
rest = held(scan("potted_plant_04"))[0]
rest.location = (.26, .86, 0)
for loc, turn in (((0, -1.7, .4), (-pi/2, 0, 0)), ((-1.1, 0, .4), (pi/2, 0, pi/2))):       # seen in the reverse shot
    surface("beige_wall_001", loc, turn, 1., (.30, .17, .11)).visible_shadow = False
SUN = Vector((.66, .66, -.34)).normalized()
sunlight(SUN, 5.2, (1, .74, .48))
window(SUN, (0, .35, .08), .60, .75)
panel("Rim", (.32, .30, .20), (.05, .36), .45, (.72, .85, 1))
panel("Catch", (-.10, -.60, .34), (.20, .30), .30, (1, .93, .85))
room("photo_studio_loft_hall", .15)

NEAR, FREEZE = 28, 67
VIEW = {FRONT: [(FRONT, -24, .175, .074, .012, -.010, .0635, 100, 10), (NEAR-1, -17, .185, .070, .013, -.010, .0635, 100, 10)],
        NEAR: [(NEAR, -9, .50, .088, .020, 0, .074, 50, 5), (FREEZE-1, -6, .43, .082, .020, 0, .072, 50, 5)],
        FREEZE: [(FREEZE, 9, .37, .052, .029, 0, .066, 50, 5), (DUCKS-1, 5, .32, .048, .026, 0, .064, 50, 5)],
        DUCKS: [(DUCKS, 162, .235, .082, .004, .022, .049, 50, 5), (GONE-1, 157, .200, .078, .004, .022, .051, 50, 5)],
        GONE: [(GONE, -9, .46, .100, .020, 0, .080, 50, 5.6), (END-1, -4, .40, .096, .018, 0, .076, 50, 5.6)],
        END: [(END, 7, .44, .070, .004, 0, .067, 70, 5), (FRAMES, -6, .36, .064, .004, 0, .077, 70, 5)]}


def duck_at(i, f):
    """Location, lean and squash while it creeps up. Caught in the open it holds the pose, and wobbles."""
    (x0, y0), (x1, y1) = PATH[i]
    p, high, t = hop(i, f)
    where = Vector((x0 + (x1-x0)*(p**4 if i == 0 else p), y0 + (y1-y0)*p, .016*high))
    lean = -16*high * (1 if t < .5 else .6)
    squash = 1 + .10*high - .14*exp(-((t-1)*AIR)**2/2) * (0 < t < 1)
    for caught in (45, 100):                              # tipping on one edge
        if i != 1 and caught <= f < caught + 22:
            lean = 13 * exp(-(f-caught)/14) * sin((f-caught)*.95)
    return where, lean, squash


hat = empty("On its head", (0, .002, .0158), focus.tilt)
rider = held(scan("rubber_duck_toy"))[0]
rider.parent = hat
for o, twin in zip(rider.children, ducks[0].children):
    for a, b in zip(o.material_slots, twin.material_slots):
        a.material = b.material
for f in range(1, FRAMES + 1):
    beat = max([0] + [1 - (f-c)/9 for c in COUNTS if 0 <= f-c < 9])
    pan, tilt = track(HEAD, f)
    if f >= LAND:
        tilt += 4*exp(-(f-LAND)/4)*sin((f-LAND)*1.1 + .8)
    focus.pose(f, pan, tilt + 4*beat, .55 + 1.1*beat)
    for i, duck in enumerate(ducks):
        size, turn, roll_ = 1., 0., 0.
        where, lean, squash = duck_at(i, f)
        aimed = Vector((0, 0)) - Vector((where.x, where.y))
        turn = Vector((0, -1)).angle_signed(aimed)
        turn = -turn
        if f >= GONE:                                     # nobody here
            where, lean, squash = Vector((3, 3, 0)), 0, 1
        if i == 0:
            rider.scale = (1e-5,)*3
            key(f, (rider, "scale"))
        if i == 0 and f >= LAND - 8:
            t = (f - (LAND-8)) / 8
            drop = .11 * max(0, 1-t*t) if t < 1 else .006*abs(sin((f-LAND)*.55))*exp(-(f-LAND)/4)
            squash = 1 if t < 1 else 1 - .22*exp(-(f-LAND)/2.5)*abs(sin((f-LAND)*.55 + 1.2))
            where, turn, size, duck = Vector((0, 0, drop)), 0, .74, rider
        if i in END_POPS and f >= END:                    # peeking round the corner
            side = 1 if i == 1 else -1
            t = smooth((f-END_POPS[i]) / 9) if f >= END_POPS[i] else 0
            where, turn = Vector((side*(.018 + .034*t), .062, 0)), 0
            roll_ = side * .22 * t
        duck.location, duck.rotation_euler = where, (radians(lean), roll_, turn)
        s = SIZE[i] / DIM * size
        duck.scale = (s/squash**.5, s/squash**.5, s*squash)
        key(f, (duck, "location"), (duck, "rotation_euler"), (duck, "scale"))
    shot = max(s for s in VIEW if s <= f)
    looks_back = 1 - smooth(abs(abs((pan+360) % 360) - 180) / 90) if pan > 60 else 0
    far = Vector((ducks[0].location.x, ducks[0].location.y, .03)) if f < GONE else Vector((.05, .3, .03))
    sharp = focus.front() if shot in (FRONT, END, DUCKS) else focus.front().lerp(far, .55*looks_back)
    film(cam, f, steady(VIEW[shot], f), sharp, shot)
roll(scene, args, "statues", tuple(VIEW)[1:])
