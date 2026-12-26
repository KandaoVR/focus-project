"""Somebody, seen only as a shadow: an outline parallel to the wall, so the wall shows exactly this drawing.

One unit is the height of a head, the chin is at 0. Both outlines have the same points, so one turns into the other.
"""
import bpy
import numpy as np

PROFILE = [(-1.15, -4), (-1.1, -1.6), (-.88, -.80), (-.50, -.45), (-.36, -.05), (-.45, .14), (-.50, .35), (-.44, .76), (-.27, .95), (-.05, 1.03), (.27, .88), (.375, .62), (.36, .50),
           (.52, .31), (.41, .25), (.44, .15), (.38, .08), (.37, -.03), (.10, -.10), (.08, -.35), (.33, -.75), (.70, -1.4), (.75, -4)]
FACING = [*PROFILE[:4],                                   # only the head turns, the body stays side on
          *((x - .11, z) for x, z in [(-.25, -.18), (-.35, .07), (-.43, .32), (-.40, .74), (-.25, .95), (0, 1.03), (.25, .95), (.40, .74),
                                      (.41, .60), (.455, .48), (.44, .33), (.39, .21), (.35, .07), (.29, -.03), (.25, -.18)]), *PROFILE[19:]]
HEAD_SIZE = .095                                         # metres


def outline(points):
    """Catmull-Rom through the points."""
    p = np.array([points[0], *points, points[-1]], float)
    t = np.linspace(0, 1, 10, endpoint=False)[:, None]
    curve = [.5*(2*b + (c-a)*t + (2*a-5*b+4*c-d)*t**2 + (3*b-a-3*c+d)*t**3) for a, b, c, d in zip(p, p[1:], p[2:], p[3:])]
    return [(x*HEAD_SIZE, 0, z*HEAD_SIZE) for x, z in np.concatenate(curve)]


def walker():
    """The object, and the shape key that turns its head to us."""
    mesh = bpy.data.meshes.new("Walker")
    mesh.from_pydata(outline(PROFILE), [], [range(10*(len(PROFILE)-1))])
    someone = bpy.data.objects.new("Walker", mesh)
    bpy.context.scene.collection.objects.link(someone)
    for ray in ("camera", "diffuse", "glossy", "transmission"):
        setattr(someone, f"visible_{ray}", False)
    someone.shape_key_add(name="Profile")
    facing = someone.shape_key_add(name="Facing")
    for point, co in zip(facing.data, outline(FACING)):
        point.co = co
    return someone, facing
