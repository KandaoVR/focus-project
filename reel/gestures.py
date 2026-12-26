"""Render all five command paths at nominal angles. No camera or recorded footage."""
import base64
import json
from math import radians
from pathlib import Path
import sys

import bpy
from mathutils import Vector

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from focus.actions import ACTIONS, sequence

out = root / "reel" / "renders" / "work"
poses = out / "poses"
poses.mkdir(parents=True, exist_ok=True)
bpy.ops.wm.open_mainfile(filepath=str(out / "Project Focus.blend"))
scene = bpy.context.scene
scene.frame_set(1)
scene.render.resolution_x, scene.render.resolution_y = 420, 380
scene.render.resolution_percentage = 100
scene.cycles.samples = 4
scene.render.image_settings.file_format = 'JPEG'
scene.render.image_settings.quality = 92
cam = scene.camera
cam.animation_data_clear()
cam.location = (-.125,-1.68,.54)
cam.rotation_euler = (Vector((-.125,0,.39))-cam.location).to_track_quat('-Z','Y').to_euler()
for o in cam.children:
    o.hide_render = True
yaw, tilt = (bpy.data.objects[n] for n in ("Pan","Tilt"))
for obj in (yaw, tilt):
    obj.animation_data_clear()

def render(pan, pitch):
    path = poses/f"{pan}_{pitch}.jpg"
    if not path.exists():
        yaw.rotation_euler.z = radians(pan)
        tilt.rotation_euler.x = radians(pitch - 4)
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
