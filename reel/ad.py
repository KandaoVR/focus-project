"""The advert. A real desk, late sun, and somebody walking past.

    python3 assets.py                                   once, scans from Poly Haven
    ./run.sh ad.py [--draft] [--out DIR] [FRAME ...]
"""
from math import cos, pi, radians, sin
from pathlib import Path
import argparse
import sys

import bpy
import numpy as np
from mathutils import Vector, noise

sys.path.insert(0, str(Path(__file__).parent))
from adbeats import CLOSE, CRASH, FRAMES, GLOW, HEAD, SHADOW, WIDE
from kit import aim, pivot, render, setup, solid
from product import AXIS, build, dust, shader

here = Path(__file__).resolve().parent
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", nargs="*")
parser.add_argument("--draft", action="store_true", help="quarter size, few samples")
parser.add_argument("--out", type=Path, default=here / "renders/ad")
args = parser.parse_args()
out = args.out.resolve()
out.mkdir(parents=True, exist_ok=True)
scene = setup(args.draft, FRAMES, samples=40)
scene.cycles.samples = 24 if args.draft else 40
scene.cycles.adaptive_threshold = .02
scene.cycles.max_bounces, scene.cycles.transmission_bounces, scene.cycles.glossy_bounces = 8, 8, 4
scene.cycles.sample_clamp_indirect = 4
scene.cycles.caustics_reflective = scene.cycles.caustics_refractive = False
scene.view_settings.look = "AgX - Medium High Contrast"
root, pan, tilt, led, halo = build()
bpy.context.view_layer.update()
dust(["Base", "Arm", "Barrel"], 220)


def scan(name, pick=None):
    """Objects of a scan, at true size."""
    with bpy.data.libraries.load(str(here / f"renders/assets/{name}/{name}.blend")) as (source, wanted):
        wanted.objects = [o for o in source.objects if pick is None or pick(o)]
    for o in wanted.objects:
        scene.collection.objects.link(o)
    return wanted.objects


def rest(objects, x, y, z=0., turn=0., lie=None):
    """Put it down: lowest point on the surface, middle at (x, y). Returns the height of its top."""
    holder = bpy.data.objects.new("Holder", None)
    scene.collection.objects.link(holder)
    for o in objects:
        o.parent = holder
    holder.rotation_euler = (*(lie or (0, 0)), radians(turn))
    bpy.context.view_layer.update()
    corners = np.array([o.matrix_world @ Vector(c) for o in objects for c in o.bound_box])
    low, high = corners.min(0), corners.max(0)
    holder.location = (x - (low[0]+high[0])/2, y - (low[1]+high[1])/2, z - low[2])
    return z + high[2] - low[2]


# Desk and wall. The desk is a real slab with an edge, not an endless plane.
desk = scan("oak_veneer_01", lambda n: n == "Plane")[0]
desk.location, desk.rotation_euler = (.35, .10, 0), (0, 0, pi/2)
wall = scan("beige_wall_001", lambda n: n == "Plane")[0]
wall.location, wall.rotation_euler = (.3, .62, .4), (pi/2, 0, 0)
uv = desk.data.uv_layers.active.uv
for corner in uv:                                         # a finer cut of oak
    corner.vector *= 1.7
for o in (desk, wall):
    for m in o.data.materials:
        m.displacement_method = 'BUMP'
top = rest(scan("book_encyclopedia_set_01", lambda n: n.endswith("book02")), .182, .30, 0, 8, (0, pi/2))
top = rest(scan("book_encyclopedia_set_01", lambda n: n.endswith("book13")), .189, .295, top, 3, (0, pi/2))
rest(scan("potted_plant_04"), .184, .30, top, 40)
rest(scan("stationery_supplies", lambda n: n.endswith("pencil_used")), -.105, .10, 0, 62)

# Somebody. Only the sun sees them: an outline parallel to the wall, so the wall shows exactly this drawing.
# One unit is the height of a head, the chin is at 0. Both outlines have the same points, so one turns into the other.
PROFILE = [(-1.15, -4), (-1.1, -1.6), (-.88, -.80), (-.50, -.45), (-.36, -.05), (-.45, .14), (-.50, .35), (-.44, .76), (-.27, .95), (-.05, 1.03), (.27, .88), (.375, .62), (.36, .50),
           (.52, .31), (.41, .25), (.44, .15), (.38, .08), (.37, -.03), (.10, -.10), (.08, -.35), (.33, -.75), (.70, -1.4), (.75, -4)]
FACING = [*PROFILE[:4],                                   # only the head turns, the body stays side on
          *((x - .11, z) for x, z in [(-.25, -.18), (-.35, .07), (-.43, .32), (-.40, .74), (-.25, .95), (0, 1.03), (.25, .95), (.40, .74),
                                      (.41, .60), (.455, .48), (.44, .33), (.39, .21), (.35, .07), (.29, -.03), (.25, -.18)]), *PROFILE[19:]]
HEAD_SIZE, AWAY = .095, .5                               # metres; how far in front of the wall they walk
SUN = Vector((.62, .70, -.33)).normalized()


def outline(points):
    """Catmull-Rom through the points."""
    p = np.array([points[0], *points, points[-1]], float)
    t = np.linspace(0, 1, 10, endpoint=False)[:, None]
    curve = [.5*(2*b + (c-a)*t + (2*a-5*b+4*c-d)*t**2 + (3*b-a-3*c+d)*t**3) for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    return [(x*HEAD_SIZE, 0, z*HEAD_SIZE) for x, z in np.concatenate(curve)]


mesh = bpy.data.meshes.new("Walker")
mesh.from_pydata(outline(PROFILE), [], [range(10*(len(PROFILE)-1))])
walker = bpy.data.objects.new("Walker", mesh)
scene.collection.objects.link(walker)
for ray in ("camera", "diffuse", "glossy", "transmission"):
    setattr(walker, f"visible_{ray}", False)
walker.shape_key_add(name="Profile")
facing = walker.shape_key_add(name="Facing")
for point, co in zip(facing.data, outline(FACING)):
    point.co = co

# Light: a low sun through a window, and the room behind the camera
bpy.ops.object.light_add(type="SUN")
sun = bpy.context.object
sun.data.angle, sun.data.color = radians(.53), (1, .76, .52)
sun.rotation_euler = SUN.to_track_quat('-Z', 'Y').to_euler()
frame_mat = shader("Window", (.6, .6, .6), .6)
window = pivot("Window", Vector((-.10, .62, .17)) - SUN*2.1)
window.rotation_euler = SUN.to_track_quat('-Z', 'Y').to_euler()
W, H, big = .40, .56, 3.
for loc, dims in [((-W-big/2, 0, 0), (big, 2*big, .03)), ((W+.35+big/2, 0, 0), (big, 2*big, .03)), ((W, 0, 0), (.034, 2*H, .03)), ((0, H+big/2, 0), (2*W+.7, big, .03)), ((0, -H-big/2, 0), (2*W+.7, big, .03)),
                  ((0, 0, 0), (.034, 2*H, .03)), ((0, .125, 0), (2*W+.7, .034, .03)), ((0, -.22, 0), (2*W+.7, .034, .03))]:
    solid("Sash", loc, dims, frame_mat, 0, window).visible_camera = False
world = scene.world
nodes, links = world.node_tree.nodes, world.node_tree.links
sky = nodes.new("ShaderNodeTexEnvironment")
sky.image = bpy.data.images.load(str(here / "renders/assets/photo_studio_loft_hall.exr"))
where, turn = nodes.new("ShaderNodeTexCoord"), nodes.new("ShaderNodeMapping")
turn.inputs["Rotation"].default_value = (0, 0, radians(150))
room = next(n for n in nodes if n.type == "BACKGROUND")
links.new(where.outputs["Generated"], turn.inputs[0])
links.new(turn.outputs[0], sky.inputs[0])
links.new(sky.outputs[0], room.inputs[0])


def panel(name, loc, size, color, at):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.name, o.data.shape, o.data.size, o.data.size_y, o.data.color = name, "RECTANGLE", *size, color
    aim(o, at)
    o.visible_camera = False
    return o


lens = Vector(AXIS)
sweep = panel("Sweep", (0, 0, 0), (.05, .30), (.92, .96, 1), lens)
key_box = panel("Key softbox", (-.30, -.16, .34), (.22, .34), (1, .93, .85), (0, 0, .045))
rim_left = panel("Rim left", (-.26, .24, .16), (.05, .36), (.72, .85, 1), (0, 0, .05))
rim_right = panel("Rim right", (.30, .17, .15), (.05, .36), (1, .80, .60), (0, 0, .05))
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.sensor_fit, cam.data.sensor_height, cam.data.clip_start = 'VERTICAL', 36, .002
cam.data.dof.use_dof, cam.data.dof.aperture_blades = True, 9


# Every frame is worked out here, so there is one place to read what happens when.
def smooth(t):
    t = min(max(t, 0), 1)
    return t*t*t*(t*(6*t-15)+10)


def track(table, f):
    """Ease between the rows of a beat sheet."""
    for a, b in zip(table, table[1:]):
        if a[0] <= f <= b[0]:
            t = smooth((f-a[0]) / max(b[0]-a[0], 1e-6))
            return [p + (q-p)*t for p, q in zip(a[1:], b[1:])]
    return list(table[-1][1:])


def steady(table, f):
    """The same at constant speed, for walking."""
    for a, b in zip(table, table[1:]):
        if a[0] <= f <= b[0]:
            return [p + (q-p)*(f-a[0])/(b[0]-a[0]) for p, q in zip(a[1:], b[1:])]
    return list(table[-1][1:])


def orbit(az, distance, height, at):
    a = radians(az)
    return Vector((at[0] + sin(a)*distance, at[1] - cos(a)*distance, height))


# frame, azimuth, distance, height, target x y z, lens, stop
SHOTS = {1: [(1, -27, .150, .100, .004, -.017, .0615, 100, 13), (66, -19, .172, .073, .007, -.017, .0610, 100, 13)],
         WIDE: [(WIDE, 5, .80, .125, .026, 0, .092, 85, 5), (CLOSE-1, 2, .73, .118, .026, 0, .089, 85, 5)],
         CLOSE: [(CLOSE, -1, .60, .088, .020, 0, .066, 85, 4.5), (CRASH, -4, .57, .083, .018, 0, .066, 85, 4.5),
                 (CRASH+7, -8, .330, .066, .003, 0, .0610, 85, 4), (FRAMES, -62, .322, .060, .002, 0, .0615, 85, 4)]}


def camera(f):
    start = max(s for s in SHOTS if s <= f)
    rows = SHOTS[start]
    if start == CLOSE and f > CRASH+7:                    # slow motion: steady, settling at the end
        a, b = rows[2], rows[3]
        t = (f-a[0]) / (b[0]-a[0])
        t = 1.12*t - .12*t**3 if t < 1 else 1
        v = [p + (q-p)*t for p, q in zip(a[1:], b[1:])]
    elif start == CLOSE and f >= CRASH:
        v = track(rows, f)
    else:
        v = steady(rows, f)
    az, distance, height, x, y, z, mm, stop = v
    at = Vector((x, y, z))
    where = orbit(az, distance, height, at)
    hand = distance * (.0030 if f < CRASH else .0007) * (.35 if f < WIDE else 1)     # held by a person, on a good day
    shake = lambda k: noise.noise(Vector((f*.035, k*7.3, start))) + .35*noise.noise(Vector((f*.13, k*3.1, start+5)))
    cam.location = where + Vector((shake(1), shake(2), shake(3))) * hand
    aim(cam, at + Vector((shake(4), 0, shake(5))) * hand * .8)
    cam.data.lens, cam.data.dof.aperture_fstop = mm, stop
    # Focus on the front of the lens, wherever the head has turned.
    p, t = (radians(v) for v in track(HEAD, f))
    front = lens - Vector((lens.x, lens.y, 0)) + Vector((lens.x*cos(p) + .0195*sin(p), lens.x*sin(p) - .0195*cos(p), -.0195*sin(t)))
    ahead = (cam.matrix_basis.to_3x3() @ Vector((0, 0, -1))).normalized()
    cam.data.dof.focus_distance = (front - cam.location).dot(ahead)


def lights(f):
    day = 0 if f < WIDE else 1 if f < CRASH+1 else 1 - smooth((f-CRASH-1)/12)
    night = 1 - day if f >= CRASH else 0
    sun.data.energy = 5.2*day + .0
    room.inputs[1].default_value = .30*day + .006
    t = (f-1)/65
    sweep.location = (-.30 + .50*smooth(t*1.05), -.20, .20 - .03*t)
    aim(sweep, lens)
    sweep.data.energy = .55 if f < WIDE else 0
    rim_left.data.energy = 1.5*night + (.30*smooth(f/20) if f < WIDE else 0)
    rim_right.data.energy = (1.3 - .75*smooth((f-250)/90))*night + (.22 if f < WIDE else 0)
    key_box.data.energy = 1.0*night


skin = halo.node_tree.nodes["Principled BSDF"].inputs
ring = [(skin["Base Color"], tuple(skin["Base Color"].default_value)), (skin["Emission Strength"], skin["Emission Strength"].default_value)]
for f in range(1, FRAMES+1):
    camera(f)
    lights(f)
    on = min(max((f-GLOW)/5, 0), 1) * (.55 if f == GLOW+3 else 1)      # it flickers once, like any LED driver
    for socket, value in ring:
        socket.default_value = [v*(.08 + .92*on) for v in value[:3]] + [1] if hasattr(value, "__len__") else value*on
        socket.keyframe_insert("default_value", frame=f)
    p, t = track(HEAD, f)
    pan.rotation_euler.z, tilt.rotation_euler.x = radians(p), radians(t)
    x, turned = steady(SHADOW, f)
    stride = 0 if f > 138 else abs(sin((f-67)*pi/12))     # up and down once a step
    walker.location = Vector((x, .62, .205 + .005*stride)) - SUN * (AWAY / SUN.y)
    facing.value = smooth(turned)
    facing.keyframe_insert("value", frame=f)
    for o, path in [(cam, "location"), (cam, "rotation_euler"), (cam.data, "lens"), (cam.data.dof, "aperture_fstop"), (cam.data.dof, "focus_distance"),
                    (sun.data, "energy"), (sweep, "location"), (sweep, "rotation_euler"), (sweep.data, "energy"), (key_box.data, "energy"), (rim_left.data, "energy"),
                    (rim_right.data, "energy"), (pan, "rotation_euler"), (tilt, "rotation_euler"), (walker, "location")]:
        o.keyframe_insert(path, frame=f)
    room.inputs[1].keyframe_insert("default_value", frame=f)
scene.render.motion_blur_position = 'START'               # a cut must not smear into the next shot
for action in bpy.data.actions:
    for layer in action.layers:
        for strip in layer.strips:
            for bag in strip.channelbags:
                for curve in bag.fcurves:
                    for k in curve.keyframe_points:
                        k.interpolation = 'CONSTANT' if int(k.co.x) in (WIDE-1, CLOSE-1) else 'LINEAR'
missing = [i.filepath for i in bpy.data.images if i.source == 'FILE' and not i.packed_file and not Path(bpy.path.abspath(i.filepath, library=i.library)).exists()]
if missing:
    raise SystemExit(f"Missing textures: {missing}")
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out / "Focus advert.blend"))
render(scene, out, args.frames, args.draft)
