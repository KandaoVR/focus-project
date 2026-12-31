"""The Kandao Focus, measured off the maker's own turntable film. One unit is a metre.

Numbers are pixels of that film (830 px tall) times U. The real height is not published, 79 mm is an estimate.
X to the right seen from the front, -Y is where the lens looks, Z up.
"""
from math import cos, pi, radians, sin

import bpy
import numpy as np
from mathutils import Vector
from skimage.measure import marching_cubes

U = .079 / 830
AXIS = Vector((95, 0, 655)) * U          # where the head tilts, above the bottom
FONT = ("C:/Windows/Fonts/arial.ttf" if __import__("os").name == "nt"
        else "/System/Library/Fonts/Supplemental/Futura.ttc")


def link(name, mesh, material, parent=None, loc=(0, 0, 0)):
    o = bpy.data.objects.new(name, mesh)
    bpy.context.collection.objects.link(o)
    o.parent, o.location = parent, loc
    if material:
        mesh.materials.append(material)
    return o


def lathe(name, profile, material, parent=None, loc=(0, 0, 0), n=256, sharp=30, teeth=None):
    """Spin (radius, y) pairs, in film pixels, around Y. teeth(angle, i) may push a ring outward."""
    verts, faces = [], []
    for i, (r, y) in enumerate(profile):
        for k in range(n):
            a = 2 * pi * k / n
            q = r + (teeth(k, i) if teeth else 0)
            verts.append((q * cos(a) * U, y * U, q * sin(a) * U))
    for i in range(len(profile) - 1):
        for k in range(n):
            a, b = i * n + k, i * n + (k + 1) % n
            faces.append((a, b, b + n, a + n))
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.validate()
    return finish(link(name, mesh, material, parent, loc), sharp)


def finish(o, sharp=30):
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(o.data)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-7)
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    bm.to_mesh(o.data)
    bm.free()
    o.data.shade_smooth()
    o.data.set_sharp_from_angle(angle=radians(sharp))
    return o


def rounded(r0, y0, r1, y1, steps=8):
    """A quarter round from (r0, y0) to (r1, y1), leaving along the radius."""
    return [(r0 + (r1-r0) * sin(t*pi/2/steps), y0 + (y1-y0) * (1-cos(t*pi/2/steps))) for t in range(steps+1)]


def block(name, sections, material, parent=None, corner=40):
    """Loft of rounded rectangles: (z, half width, half depth, corner radius) in film pixels."""
    verts, faces = [], []
    n = 4 * (corner + 1)
    for z, w, d, r in sections:
        for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1))):
            for i in range(corner + 1):
                a = pi/2 * (q + i/corner)
                verts.append(((sx*(w-r) + r*cos(a)) * U, (sy*(d-r) + r*sin(a)) * U, z * U))
    for i in range(len(sections) - 1):
        for k in range(n):
            a, b = i*n + k, i*n + (k+1) % n
            faces.append((a, b, b+n, a+n))
    faces += [tuple(range(n))[::-1], tuple(range((len(sections)-1)*n, len(sections)*n))]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    return finish(link(name, mesh, material, parent))


def solid_field(name, field, low, high, step, material, parent=None):
    """Mesh a signed distance function. Fillets come for free, and normals come from the field, so highlights stay clean."""
    axes = [np.arange(a, b, step) for a, b in zip(low, high)]
    grid = np.stack(np.meshgrid(*axes, indexing="ij"), -1)
    v, f, _, _ = marching_cubes(field(grid), 0, spacing=(step,)*3)
    v += low
    e = step * .5
    normal = np.stack([field(v + e*np.eye(3)[i]) - field(v - e*np.eye(3)[i]) for i in range(3)], -1)
    normal /= np.linalg.norm(normal, axis=1, keepdims=True)
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata((v * U).tolist(), [], f[:, ::-1].tolist())
    mesh.shade_smooth()
    o = link(name, mesh, material, parent)
    a, b, c = (Vector(v[i]) for i in mesh.polygons[0].vertices)
    if (b-a).cross(c-a).dot(Vector(normal[mesh.polygons[0].vertices[0]])) < 0:
        mesh.flip_normals()
    mesh.normals_split_custom_set_from_vertices(normal.tolist())
    return o


def smin(a, b, k):
    h = np.clip(.5 + .5*(b-a)/k, 0, 1)
    return b*(1-h) + a*h - k*h*(1-h)


def smax(a, b, k):
    return -smin(-a, -b, k)


def slab(x, y, cx, cy, hx, hy, r):
    """Rounded rectangle, distance in the plane."""
    qx, qy = np.abs(x-cx) - (hx-r), np.abs(y-cy) - (hy-r)
    return np.hypot(np.maximum(qx, 0), np.maximum(qy, 0)) + np.minimum(np.maximum(qx, qy), 0) - r


def arm(p):
    """One moulding: a rounded door on the left whose foot sweeps into the round plate it turns on."""
    x, y, z = p[..., 0], p[..., 1], p[..., 2]
    door = smax(slab(x, z, -201, 555, 73, 256, 50), slab(y, z, 0, 560, 150, 251, 146), 18)
    door = smax(door, slab(x, z, 125, 900, 400, 588, 150), 14)       # the big outer curve at the bottom
    radius = np.hypot(x, y)
    plate = smax(smax(radius - 203, np.abs(z - 316) - 18, 3), (radius + z - 526) * .707, 5)
    return smax(smin(door, plate, 44), 299 - z, 3)


# Materials

def shader(name, color, rough, metal=0., **more):
    m = bpy.data.materials.new(name)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Base Color"].default_value = (*color, 1)
    p.inputs["Roughness"].default_value = rough
    p.inputs["Metallic"].default_value = metal
    for key, value in more.items():
        p.inputs[key.replace("_", " ")].default_value = value
    return m


def grain(m, size=.00016, height=.000006, uneven=.05, smudge=None):
    """Moulded plastic is never flat: a fine grain, an uneven sheen and, up close, somebody's fingers."""
    nodes, links = m.node_tree.nodes, m.node_tree.links
    p = nodes["Principled BSDF"]
    where = nodes.new("ShaderNodeTexCoord")
    fine, wide = nodes.new("ShaderNodeTexNoise"), nodes.new("ShaderNodeTexNoise")
    fine.inputs["Scale"].default_value, fine.inputs["Detail"].default_value = 1/size, 2
    wide.inputs["Scale"].default_value, wide.inputs["Detail"].default_value = 60, 5
    bump = nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value, bump.inputs["Distance"].default_value = .35, height
    remap = nodes.new("ShaderNodeMapRange")
    base = p.inputs["Roughness"].default_value
    for key, value in zip(("From Min", "From Max", "To Min", "To Max"), (.3, .7, base-uneven, base+uneven)):
        remap.inputs[key].default_value = value
    for tex in (fine, wide):
        links.new(where.outputs["Object"], tex.inputs["Vector"])
    links.new(fine.outputs[0], bump.inputs["Height"])
    links.new(bump.outputs[0], p.inputs["Normal"])
    links.new(wide.outputs[0], remap.inputs["Value"])
    links.new(remap.outputs[0], p.inputs["Roughness"])
    return m


def light_ring(name, color, strength):
    m = shader(name, (.02, .2, .06), .35)
    p = m.node_tree.nodes["Principled BSDF"]
    p.inputs["Emission Color"].default_value = (*color, 1)
    p.inputs["Emission Strength"].default_value = strength
    return m


def words(text, radius, middle, size, material, parent, y, gap=1.):
    """Lettering printed around the lens. middle is the angle of its centre, degrees counted clockwise from the top."""
    font = bpy.data.fonts.load(FONT, check_existing=True)
    letters, widths = [], []
    for ch in text:
        c = bpy.data.curves.new("Letter", "FONT")
        c.body, c.font, c.size, c.align_x, c.extrude = ch, font, size*U, "CENTER", .15*U
        o = link(f"Letter {ch}", c, material, parent)
        letters.append(o)
    bpy.context.view_layer.update()
    for o, ch in zip(letters, text):
        widths.append((o.dimensions.x/U if ch != " " else size*.3) + size*.16*gap)
    at = -sum(widths)/2
    flip = -1 if 90 < middle % 360 < 270 else 1          # the lower half reads the right way up too
    for o, w in zip(letters, widths):
        a = radians(middle) + flip * (at + w/2) / radius
        r = radius - (size*.36 if flip > 0 else -size*.36)
        o.location = (r*sin(a)*U, y*U, r*cos(a)*U)
        o.rotation_euler = (pi/2, a if flip > 0 else a + pi, 0)
        at += w


def pill(name, w, h, r, material, parent, loc, depth, hole=None):
    c = bpy.data.curves.new(name, "CURVE")
    c.dimensions, c.fill_mode, c.extrude, c.bevel_depth, c.bevel_resolution = "2D", "BOTH", depth*U, 1.6*U, 3
    for hw, hh, rr in [(w/2, h/2, r)] + ([hole] if hole else []):
        s = c.splines.new("POLY")
        pts = [((sx*(hw-rr) + rr*cos(a))*U, (sy*(hh-rr) + rr*sin(a))*U) for q, (sx, sy) in enumerate(((1, 1), (-1, 1), (-1, -1), (1, -1)))
               for a in (pi/2*(q + i/24) for i in range(25))]
        s.points.add(len(pts)-1)
        for p, (x, z) in zip(s.points, pts):
            p.co = (x, z, 0, 1)
        s.use_cyclic_u = True
    o = link(name, c, material, parent, Vector(loc)*U)
    o.rotation_euler.x = pi/2
    return o


def build():
    """Returns root, pan, tilt and the two glowing materials."""
    body = grain(shader("Focus shell", (.040, .0415, .0435), .42, Coat_Weight=.06, Coat_Roughness=.3))
    ring = grain(shader("Focus knurl", (.040, .041, .043), .36), uneven=.03)
    label = grain(shader("Focus label", (.006, .006, .007), .30), size=.0004, uneven=.02)
    ribs = shader("Focus baffle", (.085, .087, .09), .42)
    well = shader("Focus well", (.004, .004, .005), .6)
    glass = shader("Focus glass", (1, 1, 1), 0, Transmission_Weight=1, IOR=1.52, Coat_Weight=1, Coat_Roughness=0)
    film = glass.node_tree.nodes["Principled BSDF"].inputs       # the purple and green of a coated lens
    film["Thin Film Thickness"].default_value, film["Thin Film IOR"].default_value = 430, 1.38
    iris = shader("Focus sensor", (.02, .012, .035), .12, .6)
    ink, dim = shader("Focus ink", (.55, .56, .57), .5), shader("Focus print", (.30, .31, .32), .5)
    led, halo = light_ring("Focus LED", (.01, 1, .03), .8), light_ring("Focus halo", (.05, .8, .03), .09)
    halo.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (.045, .50, .05, 1)
    tag = shader("Focus tag", (.05, .42, .08), .5)

    def empty(name, loc, parent=None):
        o = bpy.data.objects.new(name, None)
        bpy.context.collection.objects.link(o)
        o.location, o.parent = loc, parent
        return o

    root = empty("FOCUS", (0, 0, 0))
    side, r = [], 26
    for i in range(9):                                      # soft lower edge
        a = pi/2 * i/8
        side.append((r*(1-cos(a)) if i else 0, 305 - r*(1-sin(a)), 250 - r*(1-sin(a)), 118 - r*(1-sin(a))*.6))
    side += [(200, 305, 250, 118)]
    for i in range(1, 9):                                   # rolls over into the shoulder
        a = radians(62) * i/8
        side.append((200 + 44*sin(a), 305 - 44*(1-cos(a)), 250 - 44*(1-cos(a)), 118 - 10*i/8))
    z0, w0, d0, c0 = side[-1]
    for i in range(1, 11):
        t = i/10
        side.append((z0 + (296-z0)*t, w0 + (212-w0)*t, d0 + (206-d0)*t, c0 + (205-c0)*t))
    block("Base", side, body, root)
    block("Sole", [(-4, 288, 233, 104), (1, 288, 233, 104)], well, root)
    pan = empty("Pan", (0, 0, 0), root)
    lathe("Turntable", [(0, 0), (196, 0)], well, pan, (0, 0, 297*U)).rotation_euler.x = pi/2
    solid_field("Arm", arm, np.array([-300., -222., 290.]), np.array([222., 222., 830.]), 2.6, body, pan)

    tilt = empty("Tilt", AXIS, pan)
    F = -205                                                # the front of the lens
    # A collar as big as the arm's round top, on the same centre, running into the barrel. Only a thin seam between.
    lathe("Hub", [(0, -31), (143, -31), (147, -27), (147, 130), (0, 130)], body, tilt, (-190*U, 0, 0)).rotation_euler.z = -pi/2
    lathe("Hub gap", [(0, -48), (139, -48), (139, -25)], well, tilt, (-170*U, 0, 0)).rotation_euler.z = -pi/2
    lathe("Barrel", [(150, F+34), (166, F+34), (169, F+37), (169, 168), *rounded(169, 168, 143, 194)[1:], (143, 194)][:3] +
          [(169, 166)] + [(169 - 28*(1-cos(t*pi/20)), 166 + 28*sin(t*pi/20)) for t in range(1, 11)] + [(139, 194), (137, 191), (0, 191)], body, tilt)
    lathe("Seam", [(163, F+28), (163, F+40)], well, tilt)
    count, per = 104, 10
    tooth = lambda k, i: 6 * min(1, max(0, 1.7*cos(2*pi*(k % per)/per) + .55)) if 1 < i < 6 else 0
    lathe("Knurl", [(160, F+3), (166, F+1.5), (169, F+4), (169, F+7), (169, F+18), (169, F+28), (167, F+31), (158, F+31)], ring, tilt,
          n=count*per, sharp=28, teeth=tooth)
    lathe("Lip", [(166, F+2), (164, F), (160.5, F), (159.5, F+2), (159, F+6)], ring, tilt)
    lathe("Halo", [(159.5, F+3), (158, F+1.6), (149.5, F+1.6), (148, F+3), (148, F+8)], halo, tilt)
    lathe("Label", [(148, F+4), (147, F+3), (107, F+3), (105.5, F+4), (105, F+7)], label, tilt)
    steps = [(105, F+6)]                                    # the ridged funnel that kills stray light
    for i in range(13):
        r0, y0 = 105 - 57*(i/13), F + 6 + 34*(i/13)**1.15
        r1, y1 = 105 - 57*((i+1)/13), F + 6 + 34*((i+1)/13)**1.15
        steps += [(r0 - .55*(r0-r1), y0 + .8), (r1 + .4, y1 - 1.6), (r1, y1)]
    lathe("Baffle", steps + [(48, F+42)], ribs, tilt, sharp=12)
    lathe("Bezel", [(50, F+44), (50, F+34), (48.5, F+32), (43, F+32), (41, F+34), (39, F+40), (36, F+41), (35, F+52)], ring, tilt)
    lathe("Tunnel", [(35, F+41), (30, F+60), (22, F+62), (20, F+80), (12, F+84), (0, F+84)], well, tilt)
    dome = [(33*sin(t*pi/2/14), F+36 + 20*(1-cos(t*pi/2/14))) for t in range(15)]
    lathe("Front element", dome + [(33, F+60), *[(33*cos(t*pi/2/10), F+60 + 5*sin(t*pi/2/10)) for t in range(1, 11)]], glass, tilt, sharp=50)
    lathe("Rear element", [(18*sin(t*pi/2/10), F+66 + 6*(1-cos(t*pi/2/10))) for t in range(11)] + [(18, F+76), (0, F+76)], glass, tilt, sharp=50)
    lathe("Sensor", [(0, F+82), (11, F+82)], iris, tilt)
    words("KANDAO", 134, -36, 31, ink, tilt, F+2.9, 1.5)
    words("4K HDR", 136, 167, 26, dim, tilt, F+2.9)
    words("1/1.5\"", 136, 128, 26, dim, tilt, F+2.9)
    words("F1.6", 136, 104, 26, dim, tilt, F+2.9)
    a = radians(3)
    p = pill("Mark", 17, 11, 3, halo, tilt, (128*sin(a), F+2.6, 128*cos(a)), .3, (6, 3, 1.5))
    p.rotation_euler = (pi/2, a, 0)
    p = pill("Tag", 21, 38, 3, tag, tilt, (169.3, F+62, 0), .2)
    p.rotation_euler = (pi/2, 0, pi/2)

    pill("LED", 220, 92, 46, led, root, (0, -250.5, 125), 1.2, (94, 31, 31))
    pill("Button", 180, 54, 27, body, root, (0, -250.6, 125), 1.6)
    pill("LED seat", 226, 98, 49, well, root, (0, -249.7, 125), .8)
    lathe("Mic", [(0, 0), (8, 0)], well, root, (-187*U, -250.4*U, 125*U))
    return root, pan, tilt, led, halo


def dust(names, count, seed=4):
    """Specks and fibres that settled on whatever faces up. Hardly visible, and missed when absent."""
    rng = np.random.default_rng(seed)
    white = shader("Dust", (.55, .53, .50), .9)
    for name in names:
        o = bpy.data.objects[name]
        n = len(o.data.polygons)
        normal, centre, area = np.empty(n*3), np.empty(n*3), np.empty(n)
        o.data.polygons.foreach_get("normal", normal)
        o.data.polygons.foreach_get("center", centre)
        o.data.polygons.foreach_get("area", area)
        up = np.array(o.matrix_world.to_3x3())[2] @ normal.reshape(-1, 3).T
        weight = area * np.clip(up - .35, 0, None)
        verts, faces = [], []
        for i in rng.choice(n, count, p=weight/weight.sum()):
            size = rng.lognormal(-10.5, .45)                # about .03 mm
            along, across = rng.normal(size=(2, 3))
            along *= size * (rng.uniform(5, 14) if rng.random() < .08 else 1) / np.linalg.norm(along)
            across *= size * .6 / np.linalg.norm(across)
            c, base = centre[3*i:3*i+3] + normal[3*i:3*i+3]*size*.4, len(verts)
            verts += [c-along, c+across, c+along, c-across, c + normal[3*i:3*i+3]*size*.5]
            faces += [(base+a, base+b, base+4) for a, b in ((0, 1), (1, 2), (2, 3), (3, 0))]
        mesh = bpy.data.meshes.new("Dust")
        mesh.from_pydata([tuple(v) for v in verts], [], faces)
        link(f"Dust on {name}", mesh, white, o)
