"""Do not move. A tower grows on its head.   ./run.sh stacksim.py once, then ./run.sh stack.py [--draft] [FRAME ...]"""
from math import cos, pi, radians, sin
from pathlib import Path
from random import random, seed
import sys

import bpy
import numpy as np
from mathutils import Quaternion, Vector

sys.path.insert(0, str(Path(__file__).parent))
from kit import disc, oval, solid
from product import dust, grain, shader
from stackbeats import BALL, DROPS, FRAMES, HEAD, SNAP, clock
from stacksim import SHAPES
from stage import Focus, film, key, panel, roll, room, start, steady, sunlight, track

FALLS = np.load(Path(__file__).parent / "renders/work/stack-fall.npy")
END = SNAP + 60                                           # the last shot, in film frames
scene, cam, args = start("stack", FRAMES)
focus = Focus()
bpy.context.view_layer.update()
dust(["Base", "Arm", "Barrel"], 120)

# A sheet of coloured paper, hung from above and rolled out over the table
paper = grain(shader("Paper", (.50, .050, .024), .85), size=.0005, height=.00004)
profile = [(-1.2, 0), (.15, 0)] + [(.15 + .10*sin(a*pi/48), .10*(1-cos(a*pi/48))) for a in range(1, 25)] + [(.25, 1.6)]
mesh = bpy.data.meshes.new("Paper")
mesh.from_pydata([(x, y, z) for y, z in profile for x in (-1.4, 1.4)], [], [(2*i, 2*i+1, 2*i+3, 2*i+2) for i in range(len(profile)-1)])
mesh.shade_smooth()
mesh.materials.append(paper)
scene.collection.objects.link(bpy.data.objects.new("Paper", mesh))

PAINT = [(.02, .16, .42), (.93, .62, .06), (.86, .84, .78), (.02, .33, .27), (.72, .045, .035), (.93, .62, .06), (.02, .16, .42)]
birch = grain(shader("Birch", (.72, .52, .32), .5), size=.0008, height=.00003)
scan_of = bpy.data.images.load(str(next((Path(__file__).parent / "renders/work/assets/oak_veneer_01").rglob("*diff*"))))


def stained(m, size=9.):
    """Paint thin enough to see the wood through it."""
    tree = m.node_tree
    p = tree.nodes["Principled BSDF"].inputs["Base Color"]
    where, wood, grey, mix = (tree.nodes.new(f"ShaderNode{n}") for n in ("TexCoord", "TexImage", "ValToRGB", "Mix"))
    wood.image, wood.projection, wood.projection_blend = scan_of, 'BOX', .1
    scale = tree.nodes.new("ShaderNodeMapping")
    scale.inputs["Scale"].default_value = (size,)*3
    scale.inputs["Location"].default_value = (random(), random(), random())
    grey.color_ramp.elements[0].position, grey.color_ramp.elements[1].position = .12, .55
    grey.color_ramp.elements[0].color = (.45, .42, .40, 1)
    mix.data_type, mix.blend_type = 'RGBA', 'MULTIPLY'
    mix.inputs[0].default_value = 1
    mix.inputs[6].default_value = tuple(p.default_value)
    tree.links.new(where.outputs["Object"], scale.inputs[0])
    tree.links.new(scale.outputs[0], wood.inputs[0])
    tree.links.new(wood.outputs[0], grey.inputs[0])
    tree.links.new(grey.outputs[0], mix.inputs[7])
    tree.links.new(mix.outputs[2], p)
    return m


seed(3)
blocks = []
for i, (shape, size, tall) in enumerate(SHAPES):
    if shape == "disc":
        blocks.append(disc("Board", (0, 0, 0), size, tall, stained(birch), bevel=.0007))
    else:
        paint = grain(shader(f"Block {i}", PAINT[i-1], .38, Coat_Weight=.25, Coat_Roughness=.25), size=.0011, height=.00002)
        blocks.append(solid("Block", (0, 0, 0), (size, size, tall), stained(paint), .0011))
    blocks[-1].rotation_mode = 'QUATERNION'
R = .0135
ball = oval("Ball", (0, 0, 0), (R, R, R), shader("Ball", (.93, .80, .10), .22, Coat_Weight=.6, Coat_Roughness=.05))
stripe = bpy.data.materials["Ball"].node_tree
wave, coords, mix = stripe.nodes.new("ShaderNodeTexGradient"), stripe.nodes.new("ShaderNodeTexCoord"), stripe.nodes.new("ShaderNodeValToRGB")
stripe.links.new(coords.outputs["Object"], wave.inputs[0])
stripe.links.new(wave.outputs[0], mix.inputs[0])
mix.color_ramp.interpolation = 'CONSTANT'                 # two halves, or nobody sees it roll
mix.color_ramp.elements[0].color, mix.color_ramp.elements[1].color = (.9, .88, .82, 1), (.02, .30, .55, 1)
mix.color_ramp.elements[1].position = .001
stripe.links.new(mix.outputs[0], stripe.nodes["Principled BSDF"].inputs["Base Color"])
sunlight((.38, .86, -.30), 4.0, (1, .80, .58), .8)            # low and hard: the tower gets a shadow as tall as itself
panel("Rim left", (-.26, .24, .20), (.05, .40), .8, (.72, .85, 1), (0, 0, .09))
panel("Rim right", (.34, .20, .18), (.05, .40), .5, (1, .80, .60), (0, 0, .09))
panel("Catch", (-.08, -.55, .36), (.18, .26), .25, (1, .95, .88))
room("photo_studio_loft_hall", .10)

UP, NEAR, FAR = 32, 122, 156
VIEW = {1: [(1, -20, .26, .082, .008, 0, .078, 85, 7), (UP-1, -14, .29, .088, .008, 0, .084, 85, 7)],
        UP: [(UP, -9, .50, .060, .010, 0, .094, 60, 6.3), (NEAR-1, -4, .62, .052, .010, 0, .116, 60, 6.3)],
        NEAR: [(NEAR, -12, .270, .052, .002, -.01, .050, 85, 6.3), (FAR-1, -7, .245, .050, .004, -.01, .050, 85, 6.3)],
        FAR: [(FAR, -4, .62, .052, .010, 0, .116, 60, 6.3), (SNAP, -2, .56, .054, .010, 0, .112, 60, 6.3), (END-1, 10, .52, .070, .022, -.02, .070, 60, 6.3)],
        END: [(END, 8, .44, .062, .012, -.01, .060, 70, 5), (FRAMES, -4, .35, .056, .010, 0, .064, 70, 5)]}


def lying(i, t):
    """Where block i is at a moment of the physics. Before it lands it comes from above the frame."""
    land = ([1] + DROPS)[i]
    k = min(int(t), len(FALLS) - 2)
    a, b = FALLS[max(k, land+1), i], FALLS[max(k+1, land+1), i]
    where = Vector(a[:3]).lerp(Vector(b[:3]), t-k)
    if t < land and i:
        where.z += 1.7 * ((land-t)/24)**2
    return where, Quaternion(a[3:]).slerp(Quaternion(b[3:]), t-k)


for f in range(1, FRAMES + 1):
    t = clock(f)
    pan, tilt = track(HEAD, t)
    knock = sum(1.0 * .6**(t-d) for d in DROPS if 0 <= t-d < 8)      # each block is felt
    nervous = 1 + .55*sin(f*1.1) if 124 < t < 172 else 1
    focus.pose(f, pan, tilt + (knock if t < 120 else 0), nervous + .5*knock)
    for i, o in enumerate(blocks):
        o.location, o.rotation_quaternion = lying(i, t)
        key(f, (o, "location"), (o, "rotation_quaternion"))
    x = track(BALL, t, lambda u: u*u*(3-2*u) if t > SNAP+14 else u)[0]
    ball.location, ball.rotation_euler = (x, -.066, R), (.35, x/R, 0)
    key(f, (ball, "location"), (ball, "rotation_euler"))
    shot = max(s for s in VIEW if s <= f)
    row = track(VIEW[shot], f, lambda u: u*u*(3-2*u)) if shot == FAR else steady(VIEW[shot], f)
    film(cam, f, row, focus.front(), shot, .0022)
roll(scene, args, "stack", tuple(VIEW)[1:])
