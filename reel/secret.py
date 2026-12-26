"""Off duty. Pretending it cannot speak is hard work.   ./run.sh secret.py [--draft] [FRAME ...]"""
from math import exp, pi, radians, sin
from pathlib import Path
import sys

import bpy
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from kit import aim, solid
from product import dust, shader
from secretbeats import ALONE, BACK, DUCK, FRAMES, HEAD, OPEN, PAIR, ROOM, SAME, SHADOW, SHUT, SIGH, SQUEAK
from stage import Focus, film, held, key, panel, roll, regrade, room, scan, smooth, start, steady, sunlight, surface, track, window
from walker import walker

scene, cam, args = start("secret", FRAMES)
focus = Focus()
bpy.context.view_layer.update()
dust(["Base", "Arm", "Barrel"], 220)
surface("black_walnut_veneer_01", (.2, .05, 0), (0, 0, pi/2), .55, size=1.8, value=.42)
surface("beige_wall_001", (.3, .62, .4), (pi/2, 0, 0), 1., value=.75)
books = held(scan("book_encyclopedia_set_01", lambda n: n.endswith("book02")))[0]
books.rotation_euler = (0, pi/2, radians(-14))
books.location = (-.20, .30, .014)
plant = held(scan("potted_plant_04"))[0]
plant.location = (-.21, .33, .032)
SIZE = .046
duck, dims = held(scan("rubber_duck_toy"))
unit = SIZE / float(dims[2])
for m in {s.material for o in duck.children for s in o.material_slots}:
    regrade(m, .535, 1.0)

someone, facing = walker()
AWAY = .5
LIGHT = Vector((-.60, .72, -.32)).normalized()            # from the hall, through the door
hall = sunlight(LIGHT, 5.6, (1, .70, .42))
W, H = .46, .62
door = window(LIGHT, (-.10, .62, .17), W, H, False)
leaf = solid("Leaf", (0, 0, .02), (2*W, 2*H + .1, .02), shader("Door", (.5, .5, .5), .7), 0, door)
leaf.visible_camera = False
rim_left = panel("Rim left", (-.26, .24, .18), (.05, .36), 1, (.55, .74, 1))
rim_right = panel("Rim right", (.30, .19, .15), (.05, .36), 1, (1, .62, .32))
face = panel("Key", (-.30, -.20, .34), (.20, .30), 1, (.66, .80, 1), (.02, 0, .05))
sweep = panel("Sweep", (0, -.2, .17), (.05, .26), 0, (.86, .93, 1))
sky = room("photo_studio_loft_hall", .1)

MACRO, ORBIT = 223, 270
VIEW = {ROOM: [(ROOM, 6, .56, .080, .024, 0, .080, 75, 5), (ALONE-1, 1, .49, .074, .026, 0, .078, 75, 5)],
        ALONE: [(ALONE, -14, .47, .064, .022, 0, .064, 75, 4), (PAIR-1, -10, .43, .062, .021, 0, .062, 75, 4)],
        PAIR: [(PAIR, 3, .43, .062, .031, 0, .056, 75, 5), (SIGH-1, 0, .41, .060, .031, 0, .056, 75, 5)],           # is it gone? it is gone
        SIGH: [(SIGH, -10, .43, .062, .026, 0, .062, 75, 4), (MACRO-1, -5, .38, .060, .024, 0, .060, 75, 4)],
        MACRO: [(MACRO, -26, .165, .078, .006, -.014, .0615, 100, 10), (ORBIT-1, -14, .150, .066, .007, -.014, .0615, 100, 10)],
        ORBIT: [(ORBIT, 16, .36, .056, .018, 0, .060, 75, 4), (DUCK-1, 7, .33, .054, .018, 0, .059, 75, 4)],
        DUCK: [(DUCK, -18, .30, .036, .062, .002, .032, 75, 3.5), (BACK-1, -14, .26, .036, .062, .002, .032, 75, 3.5)],
        BACK: [(BACK, 5, .60, .076, .036, 0, .074, 75, 5), (FRAMES, -1.4, .549, .068, .036, 0, .0714, 75, 5)]}
TALK = [(178, 7), (SAME+1, 5), (SAME+6, 3), (SAME+11, 6), (SAME+18, 5)]        # "Tell me a-bout it"
for f in range(1, FRAMES + 1):
    if f < SHUT[1]:
        shut = smooth((f-SHUT[0]) / (SHUT[1]-SHUT[0]))
    else:
        shut = 1 - smooth((f-OPEN[0]) / (OPEN[1]-OPEN[0]))
    leaf.location.x = 2*W*(shut-1)*1.02
    lit = 1 - shut
    hall.data.energy = 5.6 if lit > .001 else 0
    rim_left.data.energy, rim_right.data.energy, face.data.energy = .15 + 2.2*shut, .10 + 1.6*shut, .02 + 1.0*shut
    sweep.location = (-.16 + .22*smooth((f-MACRO)/(ORBIT-MACRO)), -.21, .17)
    aim(sweep, (.009, -.02, .062))
    sweep.data.energy = .34 if MACRO <= f < ORBIT else 0
    sky.default_value = .010 + .15*lit
    pan, tilt = track(HEAD, f)
    focus.pose(f, pan, tilt, .55 if SIGH <= f < OPEN[0] else 1)      # half a lamp is enough off duty
    x, looks = steady(SHADOW, f)
    walking = 70 < f < 102
    someone.location = Vector((x, .62, .195 + .005*abs(sin((f-70)*pi/12))*walking)) - LIGHT * (AWAY / LIGHT.y)
    facing.value = smooth(looks)
    nod = sum(a*exp(-((f-at)/2.2)**2) for at, a in TALK)
    squeeze = 1 - .16*sum(exp(-((f-at)/2.)**2) for at in SQUEAK)
    turned = smooth((f-PAIR-8)/8) * (2 if f < SIGH else 1) * (1 - smooth((f-OPEN[0]-1)/4))      # face to face, then listening sideways all along
    duck.location = (.074, .004, 0)
    duck.rotation_euler = (radians(-nod), 0, radians(-14 - 34*turned))
    duck.scale = (unit/squeeze**.5, unit/squeeze**.5, unit*squeeze)
    key(f, (leaf, "location"), (hall.data, "energy"), (rim_left.data, "energy"), (rim_right.data, "energy"), (face.data, "energy"), (sweep.data, "energy"), (sweep, "location"), (sweep, "rotation_euler"), (someone, "location"),
        (facing, "value"), (duck, "location"), (duck, "rotation_euler"), (duck, "scale"))
    sky.keyframe_insert("default_value", frame=f)
    shot = max(s for s in VIEW if s <= f)
    film(cam, f, steady(VIEW[shot], f), Vector((.066, -.014, .032)) if shot == DUCK else focus.front(), shot, .0025)
roll(scene, args, "secret", tuple(VIEW)[1:])
