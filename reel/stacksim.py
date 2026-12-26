"""The physics of the tower, worked out once.   ./run.sh stacksim.py     -> renders/work/stack-fall.npy

Done a hundred times larger, because the solver dislikes millimetres.
"""
from math import pi, radians
from pathlib import Path
import random
import sys

import bpy
import numpy as np

sys.path.insert(0, str(Path(__file__).parent))
from stackbeats import DROPS, FALL, HEAD, SNAP
from stage import track
from product import AXIS

BIG, STEPS, TOP = 100, 330, .0787                         # TOP: where the board lies, on the arm and the barrel
SIDE = .018
SHAPES = [("disc", .021, .003)] + [("cube", SIDE, SIDE)]*7      # the board counts as the first
REST = .0002


def main():
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.gravity = (0, 0, -9.81*BIG)
    scene.render.fps, scene.frame_end = 24, STEPS
    bpy.ops.rigidbody.world_add()
    world = scene.rigidbody_world
    world.substeps_per_frame, world.solver_iterations, world.point_cache.frame_end = 200, 60, STEPS

    def body(o, kind, shape, mass=1., friction=.7, bounce=0.):
        bpy.context.view_layer.objects.active = o
        o.select_set(True)
        bpy.ops.rigidbody.object_add(type=kind)
        b = o.rigid_body
        b.collision_shape, b.mass, b.friction, b.restitution = shape, mass, friction, bounce
        b.use_margin, b.collision_margin = True, .01
        b.linear_damping, b.angular_damping = .02, .06
        o.select_set(False)
        return b

    def box(loc, dims):
        bpy.ops.mesh.primitive_cube_add(size=1, location=[v*BIG for v in loc])
        o = bpy.context.object
        o.scale = [v*BIG for v in dims]
        bpy.ops.object.transform_apply(location=False, rotation=False)
        return o

    body(box((0, 0, -.05), (4, 4, .1)), 'PASSIVE', 'BOX', friction=.6, bounce=.25)
    body(box((0, 0, .0135), (.058, .048, .027)), 'PASSIVE', 'BOX')
    head = box((0, 0, 0), (.028, .037, .0322))
    for v in head.data.vertices:            # the barrel, off the axis it pans about
        v.co.x += AXIS.x*BIG
    head.location = (0, 0, AXIS.z*BIG)
    body(head, 'PASSIVE', 'BOX', friction=.9).kinematic = True
    for f in range(1, STEPS+1):
        pan, tilt = track(HEAD, f)
        head.rotation_euler = (radians(tilt), 0, radians(pan))
        head.keyframe_insert("rotation_euler", frame=f)
    rng, blocks, z = random.Random(5), [], TOP
    for (shape, size, tall), land in zip(SHAPES, [1, *DROPS]):
        x, y, turn = (AXIS.x, 0, 0) if shape == "disc" else (AXIS.x + rng.uniform(-1, 1)*.0016, rng.uniform(-1, 1)*.0014, radians(rng.uniform(-9, 9)))
        if shape == "disc":
            bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=size*BIG, depth=tall*BIG)
            o = bpy.context.object
        else:
            o = box((0, 0, 0), (size, size, tall))
        high = .5*9.81*((FALL-1)/24)**2 * .12              # let go a little above, not from the ceiling
        o.location = [v*BIG for v in (x, y, z + tall/2 + (REST if shape == "disc" else high))]
        o.rotation_euler.z = turn
        b = body(o, 'ACTIVE', 'CYLINDER' if shape == "disc" else 'BOX', .05 if shape == "disc" else .03)
        go = max(2, round(land - 24*(2*high/9.81)**.5))
        b.kinematic = True
        o.keyframe_insert("rigid_body.kinematic", frame=1)
        o.keyframe_insert("rigid_body.kinematic", frame=go-1)
        b.kinematic = False
        o.keyframe_insert("rigid_body.kinematic", frame=go)
        blocks.append(o)
        z += tall
    path = np.zeros((STEPS+1, len(blocks), 7))
    for f in range(1, STEPS+1):
        scene.frame_set(f)
        graph = bpy.context.evaluated_depsgraph_get()
        for i, o in enumerate(blocks):
            m = o.evaluated_get(graph).matrix_world
            path[f, i] = [*(m.translation/BIG), *m.to_quaternion()]
    path[0] = path[1]
    out = Path(__file__).resolve().parent / "renders/work/stack-fall.npy"
    np.save(out, path)
    for f in (100, 122, 145, 175, 200, 212, 225, 240, 280, 325):
        print(f, "heights mm", (path[f, :, 2]*1000).round().astype(int).tolist(), "x", (path[f, :, 0]*1000).round().astype(int).tolist(), "y", (path[f, :, 1]*1000).round().astype(int).tolist())


if __name__ == "__main__":
    main()
