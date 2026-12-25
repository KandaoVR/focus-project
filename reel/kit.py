"""Shared by the films: materials, solids, the Focus rig and the render loop. Needs bpy."""
from math import pi
import time

import bpy
from mathutils import Vector


def setup(draft, frames, samples=32):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.render.engine = 'CYCLES'
    scene.cycles.samples = 6 if draft else samples
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
    scene.render.resolution_percentage = 25 if draft else 100
    scene.render.use_persistent_data = True
    scene.render.use_motion_blur = True
    scene.render.motion_blur_shutter = .45
    scene.render.fps = 24
    scene.frame_start, scene.frame_end = 1, frames
    scene.render.image_settings.file_format = 'PNG'
    scene.render.filepath = "//frame_"
    scene.view_settings.view_transform = 'AgX'
    scene.view_settings.look = 'AgX - Medium High Contrast'
    scene.world = bpy.data.worlds.new("Fill")
    return scene


def mat(name, color, metal=0, rough=.42, glow=0):
    m = bpy.data.materials.new(name)
    p = m.node_tree.nodes.get("Principled BSDF").inputs
    p['Base Color'].default_value = (*color, 1)
    p['Roughness'].default_value = rough
    p['Metallic'].default_value = metal
    if glow:
        p['Emission Color'].default_value = (*color, 1)
        p['Emission Strength'].default_value = glow
    return m


def palette():
    """Materials live in the open file, so make them after setup()."""
    names = dict(
        slate=mat("Anodised graphite", (.065,.082,.106), .65, .26),
        black=mat("Rubber", (.009,.012,.023)),
        glass=mat("Violet coating", (.018,.038,.091), .56,.12),
        teal=mat("Petrol", (.022,.14,.16)),
        oak=mat("Honey oak", (.50,.22,.092)),
        cream=mat("Linen", (.91,.79,.57)),
        orange=mat("Clementine", (.94,.16,.037)),
        lime=mat("Signal", (.49,1,.09), glow=3),
        white=mat("Pearl", (1,.95,.82), glow=2),
        ink=mat("Iris", (.002,.004,.009), .18,.11),
        brass=mat("Champagne", (.66,.42,.16), .74,.24),
        skin=mat("Apricot", (.82,.39,.2)),
        hair=mat("Coffee", (.042,.017,.012)),
        denim=mat("Denim", (.035,.075,.15), rough=.7),
        green=mat("Sage", (.11,.36,.17)),
    )
    globals().update(names)
    return names


def obj(name, loc, material=None, parent=None):
    o = bpy.context.object
    o.name, o.parent, o.location = name, parent, loc
    if material:
        o.data.materials.append(material)
    return o


def pivot(name, loc, parent=None):
    bpy.ops.object.empty_add()
    return obj(name, loc, parent=parent)


def solid(name, loc, dims, material, bevel=.02, parent=None, cylinder=False):
    if cylinder:
        bpy.ops.mesh.primitive_cylinder_add(vertices=64, radius=dims[0], depth=dims[1])
    else:
        bpy.ops.mesh.primitive_cube_add(size=1)
        bpy.context.object.dimensions = dims
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    o = obj(name, loc, material, parent)
    if bevel:
        edge = o.modifiers.new("Soft edges","BEVEL")
        edge.width, edge.segments = bevel, 5
        o.modifiers.new("Normals","WEIGHTED_NORMAL")
    return o


def disc(name, loc, radius, depth, material, parent=None, front=False, bevel=.005):
    o = solid(name, loc, (radius,depth), material, bevel, parent, True)
    if front:
        o.rotation_euler.x = pi/2
    return o


def oval(name, loc, scale, material, parent=None):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20)
    o = obj(name, loc, material, parent)
    o.scale = scale
    for p in o.data.polygons:
        p.use_smooth = True
    return o


def key(o, path, frame, value):
    setattr(o, path, value)
    o.keyframe_insert(data_path=path, frame=frame)


def aim(o, target):
    o.rotation_euler = (Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()


def light(name, pos, energy, size, color, target=(0,0,.3)):
    bpy.ops.object.light_add(type="AREA")
    o = obj(name, pos)
    o.data.energy, o.data.shape, o.data.size, o.data.color = energy, "DISK", size, color
    aim(o, target)
    return o


def focus(base):
    """The camera on a pivot. Returns pan and tilt. A proxy, dimensions in scene units."""
    solid("Foot",(0,0,.023),(.423,.35,.046),black,.022,base)
    solid("Chassis",(0,0,.133),(.46,.385,.22),slate,.062,base)
    disc("Bearing",(0,0,.246),.164,.041,black,base,bevel=.013)
    for i in [-1,1]:
        solid("Indicator",(i*.13,-.193,.126),(.044,.006,.009),lime,.003,base)
    for i in range(-5,6):
        disc("Mic",(i*.013,-.193,.128),.003,.004,black,base,True,.001)
    yaw = pivot("Pan",(0,0,.26),base)
    disc("Collar",(0,0,.014),.15,.04,slate,yaw,bevel=.018)
    solid("Neck",(0,.024,.132),(.203,.216,.229),slate,.044,yaw)
    head = pivot("Tilt",(0,0,.261),yaw)
    disc("Barrel",(0,0,0),.16,.329,slate,head,True,.018)
    for y, radius, m in [(-.161,.157,black),(-.17,.149,slate),(-.179,.126,black),
                         (-.184,.106,brass),(-.189,.101,glass),(-.195,.077,ink)]:
        disc("Optics",(0,y,0),radius,.012,m,head,True,.003)
    oval("Lens",(0,-.2,0),(.064,.014,.064),glass,head)
    oval("Pupil",(0,-.207,0),(.042,.01,.042),ink,head)
    oval("Window reflection",(-.023,-.217,.028),(.012,.003,.009),white,head)
    oval("Catchlight",(.027,-.215,-.013),(.005,.002,.005),white,head)
    for side in [-1,1]:
        solid("Accent",(side*.16,-.118,0),(.005,.032,.018),lime,.002,head)
    return yaw, head


def flat(name, color):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value = (*color,1)
    m.node_tree.links.new(emit.outputs[0], nodes.get("Material Output").inputs[0])
    return m


def metal_gpu(scene):
    prefs = bpy.context.preferences.addons['cycles'].preferences
    try:
        prefs.compute_device_type = 'METAL'
        prefs.get_devices()
        for device in prefs.devices:
            device.use = True
        scene.cycles.device = 'GPU'
        scene.cycles.denoising_use_gpu = True
    except TypeError:
        print("No Metal device, rendering on the CPU")


def render(scene, out, frames, draft):
    """Frames accept ranges such as 1-288. Finished masters are skipped."""
    metal_gpu(scene)
    for item in frames:
        first, _, last = item.partition("-")
        for frame in range(int(first), int(last or first)+1):
            path = out / f"frame_{frame:04d}.png"
            if path.exists() and not draft:
                continue  # resume an interrupted master
            began = time.time()
            scene.frame_set(frame)
            scene.render.filepath = str(path)
            bpy.ops.render.render(write_still=True)
            print(f"frame {frame} {time.time()-began:.1f}s", flush=True)
