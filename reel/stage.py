"""What the short films share: a set at true size, a camera held by a person, and Focus units that can be posed."""
from math import cos, pi, radians, sin
from pathlib import Path
import argparse

import bpy
import numpy as np
from mathutils import Vector, noise

from kit import aim, pivot, render, setup, solid
from product import AXIS, build, shader

HERE = Path(__file__).resolve().parent
LENS = Vector(AXIS)


def start(name, frames, samples=40):
    parser = argparse.ArgumentParser()
    parser.add_argument("frames", nargs="*")
    parser.add_argument("--draft", action="store_true", help="quarter size, few samples")
    parser.add_argument("--out", type=Path, default=HERE / f"renders/work/{name}")
    args = parser.parse_args()
    args.out = args.out.resolve()
    args.out.mkdir(parents=True, exist_ok=True)
    scene = setup(args.draft, frames, samples)
    scene.cycles.samples = 20 if args.draft else samples
    scene.cycles.adaptive_threshold = .02
    scene.cycles.max_bounces, scene.cycles.transmission_bounces, scene.cycles.glossy_bounces = 8, 8, 4
    scene.cycles.sample_clamp_indirect = 4
    scene.cycles.caustics_reflective = scene.cycles.caustics_refractive = False
    scene.render.motion_blur_position = 'START'
    bpy.ops.object.camera_add()
    cam = scene.camera = bpy.context.object
    cam.data.sensor_fit, cam.data.sensor_height, cam.data.clip_start = 'VERTICAL', 36, .002
    cam.data.dof.use_dof, cam.data.dof.aperture_blades = True, 9
    return scene, cam, args


def scan(name, pick=None):
    """Objects of a scan, at true size."""
    with bpy.data.libraries.load(str(HERE / f"renders/work/assets/{name}/{name}.blend")) as (source, wanted):
        wanted.objects = [o for o in source.objects if pick is None or pick(o)]
    for o in wanted.objects:
        bpy.context.scene.collection.objects.link(o)
    return wanted.objects


def surface(name, loc, turn=(0, 0, 0), finer=1., tint=None, size=1., value=1.):
    """A scanned material on a flat sheet. tint paints over its colour and keeps its texture."""
    o = scan(name, lambda n: n == "Plane")[0]
    o.location, o.rotation_euler, o.scale = loc, turn, (size,)*3
    for corner in o.data.uv_layers.active.uv:
        corner.vector *= finer
    for m in o.data.materials:
        m.displacement_method = 'BUMP'
        if tint:
            p = next(n for n in m.node_tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
            for link in list(p.links):
                m.node_tree.links.remove(link)
            p.default_value = (*tint, 1)
        if value != 1:
            regrade(m, value=value)
    return o


def regrade(m, hue=.5, value=1.):
    """Shift the colour of a scan."""
    tree = m.node_tree
    p = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Base Color"]
    if p.links and p.links[0].from_node.type != "HUE_SAT":
        node, source = tree.nodes.new("ShaderNodeHueSaturation"), p.links[0].from_socket
        node.inputs["Hue"].default_value, node.inputs["Value"].default_value = hue, value
        tree.links.new(source, node.inputs["Color"])
        tree.links.new(node.outputs[0], p)


def window(sun, at, wide, high, bars=True):
    """An opening the sun has to come through. at is the point its middle lands on."""
    paint = shader("Window", (.5, .5, .5), .7)
    frame, big = pivot("Window", Vector(at) - sun*2.1), 3.
    frame.rotation_euler = sun.to_track_quat('-Z', 'Y').to_euler()
    parts = [((s*(wide+big/2), 0, 0), (big, 2*big, .03)) for s in (-1, 1)] + [((0, s*(high+big/2), 0), (2*wide, big, .03)) for s in (-1, 1)]
    if bars:
        parts += [((0, 0, 0), (.034, 2*high, .03)), ((0, .3*high, 0), (2*wide, .034, .03)), ((0, -.4*high, 0), (2*wide, .034, .03))]
    for loc, dims in parts:
        solid("Sash", loc, dims, paint, 0, frame).visible_camera = False
    return frame


def held(objects, scale=1.):
    """Parent to one empty, standing on the ground at the origin. Returns it and its size."""
    grip = empty("Grip")
    for o in objects:
        if o.parent is None:
            o.parent = grip
    bpy.context.view_layer.update()
    corners = np.array([o.matrix_world @ Vector(c) for o in objects if o.type == "MESH" for c in o.bound_box])
    low, high = corners.min(0), corners.max(0)
    for o in objects:
        if o.parent is grip:
            o.location -= Vector(((low[0]+high[0])/2, (low[1]+high[1])/2, low[2]))
    grip.scale = (scale,)*3
    return grip, (high - low) * scale


def empty(name, loc=(0, 0, 0), parent=None):
    o = bpy.data.objects.new(name, None)
    bpy.context.scene.collection.objects.link(o)
    o.location, o.parent = loc, parent
    return o


def copies(top):
    """The whole tree again, sharing its meshes."""
    twin = {}
    for o in [top, *top.children_recursive]:
        twin[o] = o.copy()
        bpy.context.scene.collection.objects.link(twin[o])
    for o, c in twin.items():
        if o.parent in twin:
            c.parent = twin[o.parent]
    return twin


def panel(name, loc, size, energy, color=(1, 1, 1), at=(0, 0, .05)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.name, o.data.shape, o.data.size, o.data.size_y, o.data.color, o.data.energy = name, "RECTANGLE", *size, color, energy
    aim(o, at)
    o.visible_camera = False
    return o


def sunlight(direction, energy, color, soft=.53):
    bpy.ops.object.light_add(type="SUN")
    o = bpy.context.object
    o.data.angle, o.data.color, o.data.energy = radians(soft), color, energy
    o.rotation_euler = Vector(direction).to_track_quat('-Z', 'Y').to_euler()
    return o


def room(name, strength, turn=150):
    nodes, links = bpy.context.scene.world.node_tree.nodes, bpy.context.scene.world.node_tree.links
    sky, where, spin = nodes.new("ShaderNodeTexEnvironment"), nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeMapping")
    sky.image = bpy.data.images.load(str(HERE / f"renders/work/assets/{name}.exr"))
    spin.inputs["Rotation"].default_value = (0, 0, radians(turn))
    back = next(n for n in nodes if n.type == "BACKGROUND")
    links.new(where.outputs["Generated"], spin.inputs[0])
    links.new(spin.outputs[0], sky.inputs[0])
    links.new(sky.outputs[0], back.inputs[0])
    back.inputs[1].default_value = strength
    return back.inputs[1]


class Focus:
    """One unit. pose() keys it, front() is where its lens is, for the focus puller."""

    first = None

    def __init__(self, loc=(0, 0, 0), turn=0.):
        if Focus.first is None:
            Focus.first = build()
            self.root, self.pan, self.tilt, self.led, self.halo = Focus.first
        else:
            root, pan, tilt, led, halo = Focus.first
            twin = copies(root)
            self.root, self.pan, self.tilt = twin[root], twin[pan], twin[tilt]
            self.led, self.halo = led.copy(), halo.copy()
            for c in twin.values():
                for slot in getattr(c, "material_slots", ()):
                    if slot.material in (led, halo):
                        new = self.led if slot.material == led else self.halo
                        slot.link = 'OBJECT'
                        slot.material = new
        self.root.location, self.root.rotation_euler.z, self.turn = loc, radians(turn), turn
        self.sockets = []
        for m in (self.led, self.halo):
            p = m.node_tree.nodes["Principled BSDF"].inputs
            self.sockets += [(p["Base Color"], tuple(p["Base Color"].default_value)), (p["Emission Strength"], p["Emission Strength"].default_value)]

    def color(self, rgb):
        """Both lamps in another colour."""
        for i, m in enumerate((self.led, self.halo)):
            m.node_tree.nodes["Principled BSDF"].inputs["Emission Color"].default_value = (*rgb, 1)
            self.sockets[2*i] = self.sockets[2*i][0], (*(.5*c for c in rgb), 1)

    def pose(self, f, pan, tilt, glow=None):
        """Degrees. Positive pan looks to screen right, positive tilt looks down. glow 1 is normal."""
        self.pan.rotation_euler.z, self.tilt.rotation_euler.x = radians(pan), radians(tilt)
        self.at = pan, tilt
        key(f, (self.pan, "rotation_euler"), (self.tilt, "rotation_euler"))
        if glow is not None:
            for socket, value in self.sockets:
                socket.default_value = [v*min(glow, 1) for v in value[:3]] + [1] if hasattr(value, "__len__") else value*glow
                socket.keyframe_insert("default_value", frame=f)

    def front(self):
        p, t = radians(self.at[0] + self.turn), radians(self.at[1])
        reach = .0195*cos(t)
        return self.root.location + Vector((LENS.x*cos(p) + reach*sin(p), LENS.x*sin(p) - reach*cos(p), LENS.z - .0195*sin(t)))


def key(f, *paths):
    for o, path in paths:
        o.keyframe_insert(path, frame=f)


def smooth(t):
    t = min(max(t, 0), 1)
    return t*t*t*(t*(6*t-15)+10)


def track(table, f, ease=smooth):
    """Between the rows of a beat sheet, eased. steady() goes at constant speed."""
    if f <= table[0][0]:
        return list(table[0][1:])
    for a, b in zip(table, table[1:]):
        if a[0] <= f <= b[0]:
            t = ease((f-a[0]) / max(b[0]-a[0], 1e-6))
            return [p + (q-p)*t for p, q in zip(a[1:], b[1:])]
    return list(table[-1][1:])


def steady(table, f):
    return track(table, f, lambda t: t)


def film(cam, f, row, sharp, shot=0, hand=.003):
    """row: azimuth, distance, height, target x y z, lens, stop. sharp is the point in focus."""
    az, distance, height, x, y, z, mm, stop = row
    at = Vector((x, y, z))
    a = radians(az)
    shake = lambda k: noise.noise(Vector((f*.035, k*7.3, shot))) + .35*noise.noise(Vector((f*.13, k*3.1, shot+5)))
    cam.location = Vector((x + sin(a)*distance, y - cos(a)*distance, height)) + Vector((shake(1), shake(2), shake(3))) * hand*distance
    aim(cam, at + Vector((shake(4), 0, shake(5))) * hand*distance*.8)
    cam.data.lens, cam.data.dof.aperture_fstop = mm, stop
    ahead = (cam.matrix_basis.to_3x3() @ Vector((0, 0, -1))).normalized()
    cam.data.dof.focus_distance = max(.02, (Vector(sharp) - cam.location).dot(ahead))
    key(f, (cam, "location"), (cam, "rotation_euler"), (cam.data, "lens"), (cam.data.dof, "aperture_fstop"), (cam.data.dof, "focus_distance"))


def roll(scene, args, name, cuts=()):
    """Everything is keyed on every frame, so nothing may ease, and a cut may not smear."""
    for action in bpy.data.actions:
        for layer in action.layers:
            for strip in layer.strips:
                for bag in strip.channelbags:
                    for curve in bag.fcurves:
                        for k in curve.keyframe_points:
                            k.interpolation = 'CONSTANT' if int(k.co.x)+1 in cuts else 'LINEAR'
    missing = [i.filepath for i in bpy.data.images if i.source == 'FILE' and not i.packed_file and not Path(bpy.path.abspath(i.filepath, library=i.library)).exists()]
    if missing:
        raise SystemExit(f"Missing textures: {missing}")
    scene.frame_set(1)
    bpy.ops.wm.save_as_mainfile(filepath=str(args.out / f"{name}.blend"))
    render(scene, args.out, args.frames, args.draft)
