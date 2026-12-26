"""Copycat, with the little box that is all face.   ./run.sh copycat.py [--draft] [FRAME ...]"""
from math import cos, pi, radians, sin
from pathlib import Path
import sys

import bpy
import bmesh                                              # only exists once bpy does
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from copycatbeats import ANSWER1, ANSWER2, BLINK, BOTH, CALL1, CALL2, EYES, FAST, FRAMES, HAPPY, HEAD, LAMP, ON, OPEN, TOGETHER, TRY, WIGGLE, shut
from kit import flat
from product import dust, shader
from stage import Focus, empty, film, held, key, panel, roll, room, scan, smooth, start, steady, sunlight, surface, track, window

scene, cam, args = start("copycat", FRAMES)
focus = Focus((-.034, 0, 0))
bpy.context.view_layer.update()
dust(["Base", "Arm", "Barrel"], 160)
surface("oak_veneer_01", (.2, .4, 0), (0, 0, pi/2), 1.5)
surface("beige_wall_001", (.3, .62, .4), (pi/2, 0, 0), 1., (.42, .115, .065))
books = held(scan("book_encyclopedia_set_01", lambda n: n.endswith("book02")))[0]
books.rotation_euler, books.location = (0, pi/2, radians(10)), (.13, .33, .014)
plant = held(scan("potted_plant_04"))[0]
plant.location = (-.19, .37, 0)


def mesh(name, points, faces, material, parent, bevel=0.):
    data = bpy.data.meshes.new(name)
    data.from_pydata(points, [], faces)
    o = bpy.data.objects.new(name, data)
    scene.collection.objects.link(o)
    o.parent = parent
    data.materials.append(material)
    bm = bmesh.new()
    bm.from_mesh(data)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(data)
    if bevel:
        edge = o.modifiers.new("Soft edges", "BEVEL")
        edge.width, edge.segments = bevel, 6
        o.modifiers.new("Normals", "WEIGHTED_NORMAL")
        for p in data.polygons:
            p.use_smooth = True
    return o


# The Aibox Mini, off the shop's pictures. Its size is a guess from the USB socket: change MM when it is here.
MM = .001
WIDE, LOW, TALL, DEEP = 41, 32, 44, 40                    # low in front, tall at the back
box = empty("Box", (.041, -.010, 0))
box.rotation_euler.z = radians(-24)
side = [(-DEEP/2, .6), (-DEEP/2 + 3, LOW), (DEEP/2 - 2, TALL), (DEEP/2, .6)]
points = [(x*WIDE/2*MM, y*MM, z*MM) for x in (-1, 1) for y, z in side]
shell = shader("Shell", (.80, .79, .77), .46)
mesh("Shell", points, [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)], shell, box, 3.2*MM)
lean = pi/2 - radians(5.6)
screen = empty("Screen", (0, (-DEEP/2 + 1.55)*MM, (LOW/2 + .8)*MM), box)
screen.rotation_euler.x = lean                            # its x is right, its y is up, its z is out
HALF = 14.6*MM


def pill(name, wide, high, out, material, corner):
    """A flat rounded sheet on the screen."""
    pts = []
    for cx, cy, a0 in ((1, 1, 0), (-1, 1, 90), (-1, -1, 180), (1, -1, 270)):
        for i in range(9):
            a = radians(a0 + i*90/8)
            pts.append((cx*(wide/2-corner) + corner*cos(a), cy*(high/2-corner) + corner*sin(a), 0))
    o = mesh(name, pts, [tuple(range(len(pts)))], material, screen)
    o.location.z = out
    return o


pill("Glass", 2*HALF + 1.6*MM, 2*HALF + 1.6*MM, .15*MM, shader("Glass", (.003, .003, .004), .07), 2.2*MM)
light = flat("Eye", (.02, .50, 1.))
glow = next(n for n in light.node_tree.nodes if n.type == "EMISSION").inputs[1]
glow.default_value = 1.5
eyes = [pill(f"Eye {i}", 5.0*MM, 8.4*MM, .3*MM, light, 2.4*MM) for i in (0, 1)]


def arc(name):
    n, r, thick, pts = 20, 3.1*MM, 1.5*MM, []
    for k in range(n+1):
        a = pi*k/n
        for q in (r+thick/2, r-thick/2):
            pts.append((q*cos(a), q*sin(a) - 1.5*MM, 0))
    return mesh(name, pts, [(2*k, 2*k+2, 2*k+3, 2*k+1) for k in range(n)], light, screen)


smiles = [arc(f"Smile {i}") for i in (0, 1)]
spill = panel("Screen light", (0, 0, 0), (.028, .028), 0, (.25, .80, 1))
spill.parent = screen
spill.location, spill.rotation_euler = (0, 0, .002), (pi, 0, 0)

SUN = Vector((.60, .62, -.40)).normalized()
sunlight(SUN, 4.6, (1, .80, .58))
window(SUN, (.08, 0, .05), .30, .42)
panel("Rim", (.30, .26, .20), (.05, .36), .8, (1, .72, .52))
panel("Rim left", (-.30, .20, .18), (.05, .36), .6, (.62, .80, 1))
panel("Catch", (.10, -.55, .34), (.20, .30), .35, (.92, .95, 1))
room("photo_studio_loft_hall", .13)

TWO = .001
F, B = (-.019, -.012, .0625), (.033, -.028, .021)          # each one's face
VIEW = {OPEN: [(OPEN, 6, .60, .078, TWO, 0, .056, 75, 5), (CALL1-1, 1, .54, .072, TWO, 0, .054, 75, 5)],
        CALL1: [(CALL1, 34, .215, .060, *F, 100, 9), (ANSWER1-1, 31, .205, .060, *F, 100, 9)],
        ANSWER1: [(ANSWER1, -34, .205, .040, *B, 100, 9), (CALL2-1, -31, .195, .040, *B, 100, 9)],
        CALL2: [(CALL2, 30, .215, .054, *F, 100, 9), (ANSWER2-1, 28, .205, .054, *F, 100, 9)],
        ANSWER2: [(ANSWER2, -30, .20, .038, *B, 100, 9), (FAST-1, -28, .19, .038, *B, 100, 9)],
        FAST: [(FAST, -5, .54, .062, TWO, 0, .053, 75, 5), (WIGGLE-1, 5, .51, .062, TWO, 0, .052, 75, 5)],
        WIGGLE: [(WIGGLE, 13, .53, .080, TWO, 0, .053, 75, 5), (BLINK-1, 7, .50, .070, TWO, 0, .052, 75, 5)],
        BLINK: [(BLINK, -27, .19, .036, *B, 100, 9), (TRY-1, -25, .175, .034, *B, 100, 9)],
        TRY: [(TRY, 30, .25, .062, -.022, -.008, .055, 100, 9), (BOTH-1, 27, .235, .060, -.022, -.008, .055, 100, 9)],
        BOTH: [(BOTH, 0, .53, .066, TWO, 0, .058, 75, 5), (FRAMES, 5, .57, .072, TWO, 0, .066, 75, 5)]}
for f in range(1, FRAMES + 1):
    pan, tilt = track(HEAD, f)
    lamp = 1.
    if LAMP[0] - 2 <= f <= LAMP[1] + 2:
        lamp = .02 if LAMP[0] <= f <= LAMP[1] else .5
    for at in TOGETHER:
        lamp = min(lamp, max(.02, shut(f, at)))
    focus.pose(f, pan, tilt, lamp)
    u, v, wide_open, big = track(EYES, f)
    for at in TOGETHER:
        wide_open = min(wide_open, shut(f, at))
    happy = smooth((f-HAPPY[0])/4) * (1 - smooth((f-HAPPY[1])/4))
    for i, (eye, smile) in enumerate(zip(eyes, smiles)):
        where = Vector(((2*i-1)*5.0*MM + u*HALF, v*HALF + .6*MM, .3*MM))
        eye.location = smile.location = where
        awake = f >= ON
        eye.scale = (big if awake and happy < .5 else 1e-5, big*max(wide_open*(1-happy), .12), 1)
        smile.scale = (1.15,)*3 if happy >= .5 else (1e-5,)*3
        key(f, (eye, "location"), (eye, "scale"), (smile, "location"), (smile, "scale"))
    spill.data.energy = .0035 * max(wide_open, .1) * (f >= ON)
    key(f, (spill.data, "energy"))
    shot = max(s for s in VIEW if s <= f)
    his, its = focus.front(), Vector(B)
    sharp = its if shot in (ANSWER1, ANSWER2, BLINK) else his if shot in (CALL1, CALL2, TRY) else his.lerp(its, .5)
    film(cam, f, steady(VIEW[shot], f), sharp, shot)
roll(scene, args, "copycat", tuple(VIEW)[1:])
