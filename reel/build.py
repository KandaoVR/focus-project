"""Build a vertical Blender animatic. Run in a fresh Python process with bpy."""
from math import radians, sin, cos, pi
from pathlib import Path
import sys

import bpy
from mathutils import Vector

out = Path(__file__).resolve().parent / "renders"
out.mkdir(exist_ok=True)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = 'CYCLES'
scene.cycles.samples = 4
scene.cycles.max_bounces = 3
scene.cycles.use_denoising = True
scene.render.resolution_x, scene.render.resolution_y = 1080, 1920
scene.render.resolution_percentage = 40
scene.render.fps = 24
scene.frame_start, scene.frame_end = 1, 240
scene.render.image_settings.file_format = 'PNG'
scene.render.filepath = str(out / "frame_")
scene.world = bpy.data.worlds.new("Midnight fill")
scene.world.color = (.13, .16, .22)
scene.view_settings.view_transform = 'AgX'
scene.view_settings.look = 'AgX - Medium High Contrast'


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


slate = mat("Anodised graphite", (.065,.082,.106), .65, .26)
black = mat("Rubber", (.009,.012,.023))
glass = mat("Violet coating", (.018,.038,.091), .56,.12)
teal = mat("Petrol", (.022,.14,.16))
oak = mat("Honey oak", (.50,.22,.092))
cream = mat("Linen", (.91,.79,.57))
orange = mat("Clementine", (.94,.16,.037))
lime = mat("Signal", (.49,1,.09), glow=3)
white = mat("Pearl", (1,.95,.82), glow=2)
ink = mat("Iris", (.002,.004,.009), .18,.11)
brass = mat("Champagne", (.66,.42,.16), .74,.24)
skin = mat("Apricot", (.82,.39,.2))
hair = mat("Coffee", (.042,.017,.012))
green = mat("Sage", (.11,.36,.17))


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


# A studio desk with warm edges and a cool back wall.
solid("Desk", (0,.09,-.061), (5,1.28,.122), oak,.045)
solid("Desk lip", (0,.09,-.138), (5,1.2,.035), brass,.012)
solid("Desk back", (0,.57,-.8),(5,.09,1.5),slate)
solid("Wall", (0,2.75,1), (12,.2,8), teal)
solid("Blotter", (-.03,0,.008), (1.14,.78,.016), teal,.008)
for i in range(11):
    solid("Flute",(-1.22+i*.10,2.61,1),(.052,.06,6),oak,.016)
for i, m in enumerate([orange, cream, teal]):
    x = .68+i*.02
    solid("Book", (x,.21,.046+i*.087), (.52,.42,.082), m,.012)
    solid("Paper", (x,-.002,.046+i*.087), (.49,.012,.058), cream,.003)
disc("Planter",(-.76,.26,.146),.15,.292,cream,bevel=.024)
for i in range(9):
    a = i*2.4
    leaf = oval("Leaf",(-.76+.112*cos(a),.26+.112*sin(a),.36+.022*i),(.052,.084,.22),green)
    leaf.rotation_euler = (0,.67,a)
solid("Print frame",(.75,2.58,1.02),(1.25,.08,1.65),brass)
solid("Art paper",(.75,2.529,1.02),(1.18,.026,1.58),cream)
disc("Sun",(.75,2.507,1.19),.385,.015,orange,front=True)
for i in range(4):
    solid("Tide",(.75,2.49,.55+i*.085),(.88,.022,.044),teal,.009)
for i in range(2):
    pencil = disc("Pencil",(-.46+.08*i,-.24,.033),.016,.37,[orange,cream][i])
    pencil.rotation_euler = (pi/2,0,-.45+i*.18)

# Rounded base, cylindrical head, single optical axis. A proxy, dimensions in scene units.
base = pivot("FOCUS",(-.125,0,.017))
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
for f, angle, tilt in [(1,0,-6),(37,0,-6),(49,-12,-12),(68,27,-16),(80,36,-17),
                       (86,36,-17),(93,-4,-4),(96,0,-6),(120,0,-6),(127,12,-6),
                       (139,34,-18),(152,34,-18),(183,23,-10),(240,10,-4)]:
    key(yaw,'rotation_euler',f,(0,0,radians(angle)))
    key(head,'rotation_euler',f,(radians(tilt),0,0))

# A generic, articulated walk-on for blocking. Replace this collection with the live plate.
actor = pivot("Passerby",(0,1.32,0))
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
    oval("Trouser",(side*.15,0,-.32),(.161,.19,.46),slate,actor)
    for f in range(18,91,6):
        key(shoulder,'rotation_euler',f,(side*.46*sin((f-18)*pi/12)*min(1,(90-f)/24),0,0))
for f,x,z,body,turn,pitch in [(1,-2,0,68,4,0),(20,-1.7,0,68,4,0),(32,-1.14,.04,68,4,0),
    (44,-.58,0,68,4,0),(56,-.02,.04,68,4,0),(68,.45,0,60,2,0),(75,.574,.025,48,-12,4),
    (86,.64,0,23,-49,25),(101,.65,0,17,-47,22),(117,.65,.02,33,-23,4),(138,.71,0,47,-16,0),
    (151,.71,0,34,-63,26),(169,1.55,0,50,0,0),(240,2,0,60,0,0)]:
    key(actor,'location',f,(x,1.32,z))
    key(actor,'rotation_euler',f,(0,0,radians(body)))
    key(face,'rotation_euler',f,(radians(pitch),0,radians(turn)))

light("Softbox",(-2,-2.5,3.3),310,2.5,(1,.80,.62))
light("Edge",(1.3,.8,2.1),230,1.25,(.46,.76,1))
light("Bounce",(1.8,-2,.7),80,1.4,(.84,.92,1))
light("Sunset",(-2,.7,2.1),125,1.8,(1,.48,.21),(0,2.5,.84))
bpy.ops.object.camera_add()
cam = obj("Director",(0,-4,1))
scene.camera = cam
cam.data.lens = 55
cam.data.sensor_fit = "VERTICAL"
cam.data.sensor_height = 32
for f, az, distance, height, x, target in [(1,0,4.15,1.1,0,.57),(152,0,4.15,1.1,0,.57),
        (161,-9,1.56,.63,-.125,.46),(172,-4,1.67,.68,-.125,.46),(240,39,1.71,.54,-.125,.46)]:
    a = radians(az)
    key(cam,'location',f,(x+sin(a)*distance,-cos(a)*distance,height))
    aim(cam,(x,0,target))
    cam.keyframe_insert(data_path="rotation_euler",frame=f)


def title(text, width, top, start, material):
    bpy.ops.object.text_add()
    o = obj(text,(0,top,-.5),material,cam)
    o.data.body = text
    o.data.align_x, o.data.align_y = 'CENTER','CENTER'
    bpy.context.view_layer.update()
    size = width/o.dimensions.x
    key(o,'scale',start,(0,0,0))
    key(o,'scale',start+6,(size,size,size))
    o.visible_shadow = False


def flat(name, color):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    nodes = m.node_tree.nodes
    emit = nodes.new("ShaderNodeEmission")
    emit.inputs[0].default_value = (*color,1)
    m.node_tree.links.new(emit.outputs[0], nodes.get("Material Output").inputs[0])
    return m


band = solid("End slate",(0,.115,-.504),(.24,.08,.001),flat("Midnight",(.004,.014,.022)),0,cam)
band.visible_shadow = False
key(band,'scale',163,(0,0,0))
key(band,'scale',169,(1,1,1))
title("Project Focus",.114,.111,168,flat("Title",(3,3,3)))
title("github.com/initialneil/focus-project",.125,.089,176,flat("URL",(.69,1.8,.12)))
for f,name in [(1,'Innocent'),(37,'Follow'),(75,'Caught'),(96,'Freeze'),(120,'Peek'),
               (152,'Punch in'),(161,'Orbit'),(182,'End card')]:
    scene.timeline_markers.new(name,frame=f)
scene.frame_set(1)
bpy.ops.wm.save_as_mainfile(filepath=str(out/"Project Focus.blend"))
for frame in sys.argv[1:]:
    scene.frame_set(int(frame))
    scene.render.filepath = str(out / f"frame_{int(frame):04d}.png")
    bpy.ops.render.render(write_still=True)
