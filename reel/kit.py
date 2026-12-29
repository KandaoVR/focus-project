"""Shared by the films: solids, a flat material and the render loop. Needs bpy."""
from math import pi
import sys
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


def aim(o, target):
    o.rotation_euler = (Vector(target)-o.location).to_track_quat('-Z','Y').to_euler()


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
    candidates = ['METAL'] if sys.platform == 'darwin' else ['OPTIX', 'CUDA']
    for backend in candidates:
        try:
            prefs.compute_device_type = backend
            prefs.get_devices()
            devices = [device for device in prefs.devices if device.type != 'CPU']
            if not devices:
                continue
            for device in prefs.devices:
                device.use = device.type != 'CPU'
            scene.cycles.device = 'GPU'
            scene.cycles.denoising_use_gpu = True
            print(f"Rendering on {backend}: {', '.join(device.name for device in devices)}")
            return
        except (TypeError, ValueError, RuntimeError) as error:
            print(f"{backend} unavailable: {error}")
    scene.cycles.device = 'CPU'
    print("No supported GPU device; rendering on the CPU")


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
