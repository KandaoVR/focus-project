"""All five command paths at nominal angles, on the accurate model.   ./run.sh gestures.py     -> renders/work/gestures.html

Rendered poses are kept in renders/work/poses. Delete them after changing the model or the light.
"""
import base64
import json
from math import radians
from pathlib import Path
import sys

import bpy

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root), str(root / "reel")]
from focus.actions import ACTIONS, sequence
from kit import aim, metal_gpu, setup
from product import build

out = root / "reel" / "renders" / "work"
poses = out / "poses"
poses.mkdir(parents=True, exist_ok=True)
scene = setup(False, 1, 16)
scene.render.resolution_x, scene.render.resolution_y = 420, 380
scene.render.use_motion_blur = False
scene.render.image_settings.file_format = 'JPEG'
scene.render.image_settings.quality = 92
scene.world.color = (.02, .03, .035)
metal_gpu(scene)
_, yaw, tilt, *_ = build()
for loc, size, energy in [((.02, .10, .42), (.5, .16), 5), ((.5, -.05, .16), (.1, .4), 2.4), ((-.5, -.25, .16), (.16, .4), 2)]:
    bpy.ops.object.light_add(type="AREA", location=loc)
    lamp = bpy.context.object
    lamp.data.shape, lamp.data.size, lamp.data.size_y, lamp.data.energy = "RECTANGLE", *size, energy
    aim(lamp, (0, 0, .045))
bpy.ops.object.camera_add(location=(-.06, -.34, .075))
cam = scene.camera = bpy.context.object
cam.data.lens, cam.data.clip_start = 85, .001
aim(cam, (0, 0, .040))

def render(pan, pitch):
    path = poses/f"{pan}_{pitch}.jpg"
    if not path.exists():
        yaw.rotation_euler.z = radians(pan)
        tilt.rotation_euler.x = radians(pitch)
        scene.render.filepath = str(path)
        bpy.ops.render.render(write_still=True)
    return path.name

def animate(name):
    pan, pitch = 0, 0
    frames = [render(0, 0)]*10
    for beat in sequence(name, -1):
        # Illustrative timings, not a calibrated conversion from motor speed.
        frames += [frames[-1]] * 6
        count = 7 if beat.speed >= 35 else 11
        for i in range(1, count + 1):
            t = i/count
            delta = round(beat.degrees * t*t*(3-2*t))
            frames.append(render(pan if beat.tilt else pan+delta, pitch+delta if beat.tilt else pitch))
        if beat.tilt:
            pitch += beat.degrees
        else:
            pan += beat.degrees
        frames += [frames[-1]] * round(24*(.16+beat.hold))
    return frames

timeline = {name: animate(name) for name in ACTIONS}
images = {name: base64.b64encode((poses/name).read_bytes()).decode()
          for name in {f for frames in timeline.values() for f in frames}}
page = (root/"reel"/"gestures.html").read_text()
(out/"gestures.html").write_text(page.replace("/*FRAMES*/",json.dumps(timeline)).replace("/*IMAGES*/",json.dumps(images)))
