"""Stand the model next to the maker's frame.   ./run.sh look.py OUT.png [samples]"""
from math import cos, radians, sin
from pathlib import Path
import sys
import bpy
sys.path.insert(0, str(Path(__file__).parent))
from product import AXIS, build
from kit import aim, setup, metal_gpu

scene = setup(False, 1, int(sys.argv[2]) if len(sys.argv) > 2 else 24)
scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = 1000, 1000, 70
scene.render.use_motion_blur = False
metal_gpu(scene)
root, pan, tilt, led, halo = build()
print(sum(len(o.data.polygons) for o in bpy.data.objects if o.type == "MESH"), "faces")


def panel(loc, size, energy, color=(1, 1, 1), at=(0, 0, .045)):
    bpy.ops.object.light_add(type="AREA", location=loc)
    o = bpy.context.object
    o.data.shape, o.data.size, o.data.size_y, o.data.energy, o.data.color = "RECTANGLE", *size, energy, color
    aim(o, at)
    return o


panel((.02, .10, .42), (.5, .16), 5, (.85, .93, 1))
panel((.5, -.05, .16), (.1, .4), 2.4, (.85, .93, 1))
panel((-.5, -.25, .16), (.16, .4), 2)
scene.world.color = (.0015, .0015, .0015)
bpy.ops.object.camera_add()
cam = scene.camera = bpy.context.object
cam.data.lens, cam.data.sensor_width, cam.data.clip_start = 85, 36, .001
for turn, name in [(-31, "a"), (-86, "b"), (0, "c"), (150, "d")]:
    a = radians(turn)
    cam.location = (-sin(a)*.30, -cos(a)*.30, .058)
    aim(cam, (0, 0, .040))
    scene.render.filepath = sys.argv[1].replace(".png", f"_{name}.png")
    bpy.ops.render.render(write_still=True)
cam.data.lens, cam.location = 100, (-.075, -.19, .085)
aim(cam, (AXIS.x, -.018, AXIS.z))
scene.render.filepath = sys.argv[1].replace(".png", "_e.png")
bpy.ops.render.render(write_still=True)
bpy.ops.wm.save_as_mainfile(filepath=sys.argv[1].replace(".png", ".blend"))
