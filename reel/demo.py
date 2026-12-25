"""A night on the desk: asleep, woken, curious, silly, professional, asleep again. Loops.

    python faces.py renders/face
    ./run.sh demo.py [--draft] [--out DIR] [FRAME ...]
"""
from math import cos, pi, radians, sin
from pathlib import Path
import argparse
import json
import sys

import bpy
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

sys.path.insert(0, str(Path(__file__).parent))
from beats import BACK, DARK, DUCK, FRAMES, HEAD, MEETING, OVER, POV, TRICK, WAKE
from kit import aim, disc, focus, key, light, mat, obj, oval, palette, pivot, render, setup, solid

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", nargs="*")
parser.add_argument("--draft", action="store_true", help="quarter size, few samples")
parser.add_argument("--out", type=Path, default=here / "renders/demo")
args = parser.parse_args()
out = args.out.resolve()
out.mkdir(parents=True, exist_ok=True)
scene = setup(args.draft, FRAMES, samples=24)
m = palette()
night, vinyl, beak = mat("Night wall", (.03, .085, .12), rough=.8), mat("Duck", (1, .62, .03), rough=.3), mat("Beak", (1, .22, .02), rough=.35)
shell, dark = mat("Shell", (.86, .84, .80), rough=.32), mat("Screen glass", (.002, .003, .004), rough=.08)
walnut = mat("Walnut", (.20, .085, .035), rough=.38)
slate, black, oak, cream, orange, brass, teal, green, ink = (m[k] for k in "slate black oak cream orange brass teal green ink".split())


def emitter(name, color, strength):
    e = bpy.data.materials.new(name)
    nodes, links = e.node_tree.nodes, e.node_tree.links
    nodes.clear()
    glow, end = nodes.new("ShaderNodeEmission"), nodes.new("ShaderNodeOutputMaterial")
    glow.inputs[0].default_value, glow.inputs[1].default_value = (*color, 1), strength
    links.new(glow.outputs[0], end.inputs[0])
    return e, glow


# Set
solid("Desk", (0, .15, -.06), (4.2, 1.7, .12), walnut, .03)
solid("Wall", (0, 1.9, 1.2), (9, .2, 6), night)
solid("Shelf", (.90, 1.62, 1.12), (1.3, .36, .05), oak, .012)
for i, (w, h, c) in enumerate([(.09, .44, orange), (.07, .50, cream), (.10, .40, teal), (.06, .47, brass), (.09, .43, cream)]):
    solid("Book", (.36 + i*.105, 1.58, 1.145 + h/2), (w, .27, h), c, .008)
disc("Shelf pot", (1.12, 1.56, 1.23), .10, .17, cream, bevel=.015)
for i in range(11):
    a = i * 2.4
    leaf = oval("Shelf leaf", (1.12 + .10*cos(a), 1.56 + .08*sin(a), 1.38 + .018*i), (.03, .05, .13), green)
    leaf.rotation_euler = (0, .75, a)
solid("Mat", (.05, -.12, .006), (1.5, .86, .012), teal, .006)
solid("Notebook", (-.78, -.05, .035), (.36, .50, .045), orange, .012).rotation_euler.z = .22
pencil = disc("Pencil", (-.75, -.05, .072), .012, .36, brass)
pencil.rotation_euler = (pi/2, 0, -.5)
disc("Mug", (-.72, .52, .13), .115, .25, cream, bevel=.02)
disc("Coffee", (-.72, .52, .252), .098, .01, ink)

# Window with a moon, the only light while it sleeps
sky, _ = emitter("Sky", (.012, .035, .11), .8)
moon, _ = emitter("Moon", (.80, .90, 1), 5)
solid("Window frame", (-.72, 1.76, 1.42), (1.06, .08, 1.42), oak, .015)
solid("Sky", (-.72, 1.71, 1.42), (.94, .02, 1.30), sky, 0)
disc("Moon", (-.50, 1.69, 1.76), .115, .01, moon, front=True)
solid("Mullion", (-.72, 1.69, 1.42), (.035, .03, 1.30), oak, .005)
solid("Transom", (-.72, 1.69, 1.36), (.94, .03, .035), oak, .005)
for x, z in [(-.96, 1.88), (-.86, 1.60), (-1.08, 1.68), (-.60, 1.53), (-.38, 1.50), (-1.02, 1.97)]:
    disc("Star", (x, 1.695, z), .006, .004, moon, front=True, bevel=0)

# Desk lamp
bulb, bulb_glow = emitter("Bulb", (1, .62, .28), 0)
disc("Lamp foot", (.78, .52, .02), .17, .04, brass, bevel=.012)
for a, b in [((.78, .52, .04), (.92, .60, .86)), ((.92, .60, .86), (.56, .46, 1.46))]:
    a, b = Vector(a), Vector(b)
    arm = disc("Lamp arm", (a+b)/2, .016, (b-a).length, brass, bevel=.003)
    arm.rotation_euler = (b-a).to_track_quat('Z', 'Y').to_euler()
oval("Elbow", (.92, .60, .86), (.035,)*3, brass)
shade = pivot("Shade", (.54, .45, 1.45))
bpy.ops.mesh.primitive_cone_add(vertices=64, radius1=.20, radius2=.075, depth=.24, end_fill_type='NOTHING')
cone = obj("Shade cone", (0, 0, 0), orange, shade)
cone.modifiers.new("Wall", "SOLIDIFY").thickness = .012
for p in cone.data.polygons:
    p.use_smooth = True
disc("Shade cap", (0, 0, .125), .078, .03, orange, shade, bevel=.01)
oval("Bulb", (0, 0, -.03), (.055, .055, .07), bulb, shade)
shade.rotation_euler = (radians(-10), radians(24), 0)

# Robot: the app's own face on the body, the Focus on top
body = pivot("Robot", (-.06, 0, .012))
solid("Body", (0, 0, .285), (.66, .46, .50), shell, .10, body)
solid("Bezel", (0, -.214, .292), (.565, .045, .405), dark, .03, body)
for side in (-1, 1):
    solid("Foot pad", (side*.19, -.02, .02), (.15, .30, .05), black, .02, body)
    disc("Ear", (side*.335, 0, .30), .055, .03, orange, body, bevel=.01).rotation_euler.y = pi/2
bpy.ops.mesh.primitive_plane_add(size=1)
screen = obj("Face", (0, -.2375, .292), parent=body)
screen.rotation_euler.x, screen.scale = pi/2, (.505, .363, 1)
face, glow = emitter("Face", (1, 1, 1), 2.6)
nodes = face.node_tree.nodes
picture = nodes.new("ShaderNodeTexImage")
picture.image = bpy.data.images.load(str(here / "renders/face/face_0001.png"))
picture.image.source = 'SEQUENCE'
user = picture.image_user
user.frame_duration, user.frame_start, user.frame_offset, user.use_auto_refresh = FRAMES, 1, 0, True
face.node_tree.links.new(picture.outputs[0], glow.inputs[0])
screen.data.materials.append(face)
base = pivot("FOCUS", (0, 0, .535), body)
yaw, head = focus(base)
for f, pan, tilt in HEAD:
    key(yaw, 'rotation_euler', f, (0, 0, radians(pan)))
    key(head, 'rotation_euler', f, (radians(tilt), 0, 0))
# The body follows the head a little, and squashes with it.
for f, turn, squash in [(1, 0, .985), (WAKE, 0, .985), (39, 0, 1.03), (45, 0, .995), (49, 0, 1), (84, 0, 1), (91, 9, 1), (BACK, 9, 1),
                        (TRICK, 0, 1), (157, -9, 1.02), (160, 0, .97), (163, 9, 1.02), (166, 0, .97), (169, -9, 1.02), (172, 0, .97),
                        (175, 9, 1.02), (181, 0, .97), (187, 0, 1.03), (192, 0, .98), (MEETING, 0, 1), (250, 3, 1),
                        (264, 0, 1.025), (284, 0, .985), (288, 0, 1.01), (306, 0, .985), (FRAMES, 0, .985)]:
    key(body, 'rotation_euler', f, (0, 0, radians(turn)))
    key(body, 'scale', f, (2-squash, 2-squash, squash))

# The duck
duck = pivot("Duck", (.41, -.37, .012))
oval("Duck body", (0, 0, .085), (.125, .105, .088), vinyl, duck)
tail = oval("Duck tail", (.105, .02, .135), (.045, .05, .034), vinyl, duck)
tail.rotation_euler.y = -.7
top = pivot("Duck neck", (-.045, -.02, .20), duck)
oval("Duck head", (0, 0, 0), (.078, .076, .075), vinyl, top)
oval("Duck beak", (-.055, -.052, -.012), (.042, .040, .015), beak, top).rotation_euler.z = .7
for x, y in [(-.066, -.018), (-.008, -.069)]:
    oval("Duck eye", (x, y, .022), (.011,)*3, ink, top)
duck.rotation_euler.z = radians(25)
for i, f in enumerate(range(TRICK+2, 194, 6)):       # it joins in
    up = i % 2
    key(duck, 'location', f, (.41, -.37, .012 + .075*up))
    key(duck, 'rotation_euler', f, (0, radians(9)*(1 if i % 4 == 1 else -1)*up, radians(25)))
key(duck, 'location', 198, (.41, -.37, .012))
key(duck, 'rotation_euler', 198, (0, 0, radians(25)))

# Light. Moon and screen at night, then somebody finds the lamp.
scene.world.color = (.012, .022, .045)
moonlight = light("Moonlight", (-1.9, .9, 2.5), 60, .9, (.45, .65, 1), (0, 0, .4))
rim = light("Rim", (1.5, 1.2, 1.9), 26, .6, (.35, .60, 1), (-.05, 0, .7))
spill = light("Screen spill", (-.06, -.36, .30), 1.6, .3, (.35, .85, 1), (-.06, -2, .05))
lamp = light("Lamp light", (.49, .40, 1.31), 0, .22, (1, .66, .36), (.10, -.12, 0))
key_light = light("Warm key", (-1.5, -2.3, 2.3), 0, 1.6, (1, .82, .62), (0, 0, .5))
wash = light("Wall wash", (.6, 1.0, 2.6), 0, 1.0, (1, .60, .32), (.3, 1.9, 1.2))
for o in (spill, key_light, moonlight):
    o.visible_glossy = False
for o in (spill, lamp, wash):
    o.visible_camera = False


def level(f, k):
    key(lamp.data, 'energy', f, 42*k)
    key(key_light.data, 'energy', f, 95*k)
    key(wash.data, 'energy', f, 26*k)
    bulb_glow.inputs[1].default_value = 22*k
    bulb_glow.inputs[1].keyframe_insert('default_value', frame=f)


for f, k in [(1, 0), (WAKE-2, 0), (WAKE-1, .8), (WAKE, .15), (WAKE+2, 1), (DARK, 1), (DARK+1, .25), (DARK+3, 0), (FRAMES, 0)]:
    level(f, k)

# Camera. One gentle push, a look through its own lens, a silly angle, a very straight one, and home.
bpy.ops.object.camera_add()
cam = obj("Director", (0, -4, 1))
bpy.ops.object.camera_add()
pov = obj("Through its lens", (0, 0, 0))
for c in (cam, pov):
    c.data.sensor_fit, c.data.sensor_height = 'VERTICAL', 32
    c.data.dof.use_dof = True
HOME = (4, 3.75, 1.02, .07, .70)


def shot(f, az, distance, height, x, target):
    a = radians(az)
    key(cam, 'location', f, (x + sin(a)*distance, -cos(a)*distance, height))
    aim(cam, (x, 0, target))
    cam.keyframe_insert('rotation_euler', frame=f)
    key(cam.data.dof, 'focus_distance', f, distance - .25)


cam.data.lens, cam.data.dof.aperture_fstop = 55, 1.6
for f, *view in [(1, *HOME), (WAKE, 3, 3.60, 1.0, .07, .71), (46, 1, 3.35, .96, .07, .72), (DUCK, -3, 3.25, .93, .09, .69), (POV-1, -5, 3.10, .90, .11, .66),
                 (BACK, 15, 2.85, .52, .10, .70), (TRICK, 12, 3.0, .50, .09, .71), (178, -5, 3.05, .52, .08, .71), (MEETING-1, -9, 3.1, .54, .07, .71),
                 (MEETING, 0, 3.15, .76, .06, .72), (OVER, 0, 3.0, .76, .06, .72), (254, 1, 3.1, .80, .06, .72), (DARK, 3, 3.5, .95, .05, .71), (346, *HOME), (FRAMES, *HOME)]:
    shot(f, *view)
for f, lens in [(POV, 26), (POV+10, 27), (POV+16, 62), (POV+18, 58), (BACK-1, 62)]:
    key(pov.data, 'lens', f, lens)
target = Vector((.39, -.38, .13))
for f, drift in [(POV, (.10, 0, .10)), (POV+8, (-.02, 0, .01)), (POV+14, (0, 0, 0)), (BACK-1, (0, 0, .004))]:
    key(pov, 'location', f, (-.05, -.86, .84))
    aim(pov, target + Vector(drift))
    pov.keyframe_insert('rotation_euler', frame=f)
pov.data.dof.focus_distance, pov.data.dof.aperture_fstop = 1.0, 4
cuts = {1: cam, POV: pov, BACK: cam}
for name, f in [("Asleep", 1), ("POV", POV), ("Back", BACK)]:
    scene.timeline_markers.new(name, frame=f).camera = cuts[f]
# A cut needs straight steps on both sides of it.
for action in bpy.data.actions:
    if cam.animation_data.action == action:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for k in curve.keyframe_points:
                            if int(k.co.x) in (POV-1, MEETING-1):
                                k.interpolation = 'CONSTANT'

# Where the duck is on screen, for the caption box.
boxes = {}
parts = [o for o in bpy.data.objects if o.name.startswith("Duck") and o.type == 'MESH']
for f in range(POV, BACK):
    scene.frame_set(f)
    seen = [world_to_camera_view(scene, pov, o.matrix_world @ Vector(c)) for o in parts for c in o.bound_box]
    xs, ys = [p.x for p in seen], [1-p.y for p in seen]
    boxes[f] = [round(v, 4) for v in (min(xs), min(ys), max(xs), max(ys))]
(out / "duck.json").write_text(json.dumps(boxes))
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out / "Night desk.blend"))
render(scene, out, args.frames, args.draft)
