"""Build and render the vertical reel. Run in a fresh Python process with bpy.

    python build.py [--draft] [--out DIR] [FRAME ...]     frames accept ranges such as 1-288
"""
from math import cos, pi, radians, sin
from pathlib import Path
import argparse
import sys

import bpy

sys.path.insert(0, str(Path(__file__).parent))
from kit import aim, disc, flat, focus, key, light, obj, oval, palette, pivot, render, setup, solid

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("frames", nargs="*")
parser.add_argument("--draft", action="store_true", help="quarter size, few samples")
parser.add_argument("--out", type=Path, default=Path(__file__).resolve().parent / "renders/work")
args = parser.parse_args()
out = args.out.resolve()
out.mkdir(parents=True, exist_ok=True)
scene = setup(args.draft, 288)
scene.world.color = (.13, .16, .22)
globals().update(palette())

# A studio desk with warm edges and a cool back wall.
solid("Desk", (-1.45,.09,-.061), (3,1.28,.122), oak,.045)
solid("Desk lip", (-1.45,.09,-.138), (2.94,1.2,.035), brass,.012)
for i in range(3):
    solid("Drawer", (-.62,-.44,-.36-i*.40), (1.16,.09,.37), cream,.025)
    solid("Pull", (-.62,-.50,-.36-i*.40), (.30,.03,.03), brass,.012)
solid("Carcass", (-1.45,.11,-.86), (2.84,1.06,1.42), slate,.02)
solid("Floor", (0,0,-1.62), (12,8,.1), oak,.01)
solid("Wall", (0,2.75,1), (12,.2,8), teal)
solid("Blotter", (-.55,-.02,.008), (1.0,.78,.016), teal,.008)
for i in range(14):
    solid("Flute",(-1.5+i*.10,2.61,1),(.052,.06,6),oak,.016)
for i, m in enumerate([orange, cream, teal]):
    x = -1.02+i*.02
    solid("Book", (x,.21,.046+i*.087), (.52,.42,.082), m,.012)
    solid("Paper", (x,-.002,.046+i*.087), (.49,.012,.058), cream,.003)
disc("Planter",(-.72,.5,.146),.15,.292,cream,bevel=.024)
for i in range(9):
    a = i*2.4
    leaf = oval("Leaf",(-.72+.112*cos(a),.5+.112*sin(a),.36+.022*i),(.052,.084,.22),green)
    leaf.rotation_euler = (0,.67,a)
solid("Print frame",(.75,2.58,1.02),(1.25,.08,1.65),brass)
solid("Art paper",(.75,2.529,1.02),(1.18,.026,1.58),cream)
disc("Sun",(.75,2.507,1.19),.385,.015,orange,front=True)
for i in range(4):
    solid("Tide",(.75,2.49,.55+i*.085),(.88,.022,.044),teal,.009)
for i in range(2):
    pencil = disc("Pencil",(-.86+.08*i,-.24,.033),.016,.37,[orange,cream][i])
    pencil.rotation_euler = (pi/2,0,-.45+i*.18)

base = pivot("FOCUS",(-.36,0,.017))
yaw, head = focus(base)
# Zero faces the viewer, positive turns to screen right. He ends up beside the desk, near 105.
for f, angle, tilt in [(1,0,-6),(51,0,-6),(54,-7,-3),(65,128,-24),(74,120,-27),(85,107,-32),
                       (88,109,-32),(93,-7,-3),(97,0,-6),(121,0,-6),(127,38,-9),(131,36,-9),
                       (141,106,-32),(154,106,-32),(194,14,-7),(250,29,-5),(262,33,1),(270,35,-7),(288,38,-6)]:
    key(yaw,'rotation_euler',f,(0,0,radians(angle)))
    key(head,'rotation_euler',f,(radians(tilt),0,0))

# A generic, articulated walk-on for blocking. Replace this collection with the live plate.
actor = pivot("Passerby",(-2,1.45,0))
oval("Sweater",(0,0,.44),(.36,.24,.525),orange,actor)
disc("Collar",(0,0,.9),.16,.118,orange,actor,bevel=.035)
disc("Neck",(0,0,.982),.115,.17,skin,actor)
face = pivot("Double take",(0,0,1.225),actor)
oval("Head",(0,0,0),(.26,.245,.292),skin,face)
oval("Hair",(0,.037,.166),(.272,.252,.175),hair,face)
oval("Fringe",(-.111,-.165,.195),(.16,.103,.102),hair,face)
oval("Nose",(0,-.244,-.018),(.045,.047,.046),skin,face)
for side in [-1,1]:
    oval("Ear",(side*.254,0,0),(.045,.046,.073),skin,face)
    oval("Eye",(side*.10,-.232,.018),(.019,.013,.033),ink,face)
    brow = oval("Brow",(side*.107,-.226,.094),(.056,.012,.012),hair,face)
    brow.rotation_euler.y = side*.17
    shoulder = pivot("Shoulder",(side*.323,0,.737),actor)
    oval("Sleeve",(0,0,-.302),(.112,.117,.392),orange,shoulder)
    oval("Hand",(0,0,-.68),(.083,.09,.135),skin,shoulder)
    hip = pivot("Hip",(side*.15,0,-.02),actor)
    solid("Trouser",(0,.01,-.72),(.135,1.5),denim,.06,hip,True)
    oval("Shoe",(0,-.07,-1.47),(.13,.22,.09),cream,hip)
    for f in range(12,97,6):
        swing = side*sin((f-12)*pi/12)*min(1,(96-f)/22)
        key(shoulder,'rotation_euler',f,(.46*swing,0,0))
        key(hip,'rotation_euler',f,(-.30*swing,0,0))
# Behind the desk, round its corner, then slow to a stop level with Focus.
for f,x,y,z,body,turn,pitch in [(1,-2.1,1.45,0,85,0,0),(12,-1.9,1.45,0,85,0,0),(24,-1.32,1.45,.035,85,0,0),
        (36,-.74,1.42,0,82,0,0),(48,-.14,1.32,.035,72,0,0),(60,.32,1.02,0,48,0,0),(72,.49,.66,.028,28,2,0),
        (82,.53,.42,0,16,0,2),(91,.53,.33,.01,4,-58,14),(97,.53,.31,0,0,-66,17),(121,.53,.31,0,-2,-66,17),
        (134,.525,.30,0,-5,-60,13),(148,.51,.29,0,-8,-56,20),(288,.51,.29,0,-8,-56,20)]:
    key(actor,'location',f,(x,y,z))
    key(actor,'rotation_euler',f,(0,0,radians(body)))
    key(face,'rotation_euler',f,(radians(pitch),0,radians(turn)))
for o in [o for o in bpy.data.objects if o.name.startswith("Eye")]:  # blinks
    for f in (30, 104, 128):
        key(o,'scale',f-2,(.019,.013,.033))
        key(o,'scale',f,(.019,.013,.004))
        key(o,'scale',f+2,(.019,.013,.033))

light("Softbox",(-2,-2.5,3.3),310,2.5,(1,.80,.62))
light("Edge",(1.3,.8,2.1),230,1.25,(.46,.76,1))
bounce = light("Bounce",(1.8,-2,.7),80,1.4,(.84,.92,1))
sunset = light("Sunset",(-2,.7,2.1),125,1.8,(1,.48,.21),(0,2.5,.84))
bounce.visible_glossy = False  # keeps the pupil dark at the end of the orbit
for f, energy in [(148,125),(156,30)]:
    key(sunset.data,"energy",f,energy)  # quieter wall behind the title
bpy.ops.object.camera_add()
cam = obj("Director",(0,-4,1))
scene.camera = cam
cam.data.lens = 55
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 32
shots = [(1,0,5.4,1.15,.11,.58),(148,0,5.2,1.13,.10,.58),(154,3,1.52,.66,-.36,.60),(158,5,1.68,.68,-.36,.60),
         (288,38,1.62,.60,-.36,.59)]
for f, az, distance, height, x, target in shots:
    a = radians(az)
    key(cam,'location',f,(x+sin(a)*distance,-cos(a)*distance,height))
    aim(cam,(x,0,target))
    cam.keyframe_insert(data_path="rotation_euler",frame=f)
# The orbit is one steady drift, so sample the arc instead of easing a chord.
for f in range(158,289,10):
    t = (f-158)/130
    a, distance = radians(5+33*t), 1.68-.06*t
    key(cam,'location',f,(-.36+sin(a)*distance,-cos(a)*distance,.68-.08*t))
    aim(cam,(-.36,0,.60-.01*t))
    cam.keyframe_insert(data_path="rotation_euler",frame=f)
cam.data.dof.use_dof = True
for f, stop, distance in [(1,8,5.3),(148,8,5.1),(154,1.0,1.5),(288,.9,1.5)]:
    key(cam.data.dof,'aperture_fstop',f,stop)
    key(cam.data.dof,'focus_distance',f,distance)


def title(text, width, top, start, material):
    """Camera-locked, at the focal plane, inside the Reels safe area."""
    bpy.ops.object.text_add()
    o = obj(text,(0,top,-1.5),material,cam)
    o.data.body = text
    o.data.align_x, o.data.align_y = 'CENTER','CENTER'
    bpy.context.view_layer.update()
    size = width/o.dimensions.x
    for f, k in [(start-1,0),(start,.01),(start+5,1.06),(start+9,1)]:
        key(o,'scale',f,(size*k,)*3)
    o.visible_shadow = False


title("Project Focus",.40,.275,176,flat("Title",(3,3,3)))
title("github.com/initialneil/focus-project",.36,.222,188,flat("URL",(1.6,3.4,.7)))
for f,name in [(1,'Innocent'),(51,'Follow'),(85,'Noticed'),(97,'Freeze'),(121,'Peek'),
               (148,'Punch in'),(158,'Orbit'),(176,'End card')]:
    scene.timeline_markers.new(name,frame=f)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out/"Project Focus.blend"))

render(scene, out, args.frames, args.draft)
