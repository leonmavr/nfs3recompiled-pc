"""The port's 3D tree: Hometown's autumn tree (trk000 #165) as a mesh.

    blender -b -P tools/make_tree3d.py            # writes assets/trees/autumn_tree.mesh
    (or run in an open Blender: the tree is left in the scene to look at)

Made here, not downloaded: a trunk, its branches, and cards of leaf clusters
(assets/trees/autumn_tree.png, tools/generate_tree_atlas.py) round the crown --
the way a game's tree is made, a few hundred triangles.  The game's tree is
three cards ("fins") standing out from a trunk at about 120 degrees, each half
of the picture (its trunk on the picture's right edge): 12 m tall, 5.5 m from
the trunk to the crown's edge.  This one is the same shape turned round: the
crown round the trunk out to that reach, as tall.

The file (read by thrashrenderer.cpp, models): the trunk's foot at 0, height
along y from 0 to 1 (times the game's tree's height), x and z from -1 to 1
(times its reach, the fin's width):

    nfs3-model 1
    v x y z u v shade      u, v in the picture (0..1, v down); shade 0..1.5, times the game's colour
    t a b c lod            a triangle, its corners' numbers; lod 1 drawn only near (NEAR_PIXELS)
"""
import math
import os
import random

try:
    import bpy
except ImportError:      # outside Blender: the file alone
    bpy = None

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() else "/home/leo/dev/nfs3recompiled-android/tools"
ROOT = os.path.dirname(HERE)
OUT = os.path.join(ROOT, "assets", "trees", "autumn_tree.mesh")
ATLAS = os.path.join(ROOT, "assets", "trees", "autumn_tree.png")

HEIGHT = 12.0          # m, the game's tree (#165's fins)
REACH = 5.5            # m, trunk to the crown's edge
SEED = 7
ATLAS_SIDE = 1024.0
RECTS = {              # tools/generate_tree_atlas.py's
    "leaves0": (0, 0, 512, 512),
    "leaves1": (512, 0, 1024, 512),
    "leaves2": (0, 512, 512, 1024),
    "leaves3": (512, 512, 768, 768),
    "leaves4": (512, 768, 768, 1024),
    "bark": (768, 512, 1024, 1024),
}
CROWN_CENTRE = 6.8     # m up
CROWN_HALF_HEIGHT = 4.5
CROWN_REACH = 5.0      # m out: the cards reach the rest of the way to REACH
CLUSTERS = 92
CORE = 12             # big cards inside, so no daylight shows through the middle
CORE_CARD = (4.5, 5.5)
BIG_CARD = (3.0, 4.0)  # m, a cluster card's side
SMALL_CARD = (1.8, 2.5)

verts = []   # (x, y, z, u, v, shade)
tris = []    # (a, b, c, lod)


def uv_in(rect, u, v):
    x0, y0, x1, y1 = rect
    return ((x0 + (x1 - x0) * u) / ATLAS_SIDE, (y0 + (y1 - y0) * v) / ATLAS_SIDE)


def add_vertex(p, uv, shade):
    verts.append((p[0], p[1], p[2], uv[0], uv[1], shade))
    return len(verts) - 1


def sub(a, b): return (a[0] - b[0], a[1] - b[1], a[2] - b[2])
def add(a, b): return (a[0] + b[0], a[1] + b[1], a[2] + b[2])
def mul(a, s): return (a[0] * s, a[1] * s, a[2] * s)
def dot(a, b): return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]
def cross(a, b): return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])
def norm(a):
    length = math.sqrt(dot(a, a))
    return mul(a, 1.0 / length) if length > 0 else a


def crown_depth(p):
    """0 on the crown's surface, 1 at its middle (for the inner leaves' shade)."""
    dx, dy, dz = p[0] / CROWN_REACH, (p[1] - CROWN_CENTRE) / CROWN_HALF_HEIGHT, p[2] / CROWN_REACH
    return max(0.0, 1.0 - math.sqrt(dx * dx + dy * dy + dz * dz))


def tube(points, radii, sides, lod, v_per_metre=0.12):
    """A tapered tube along points, bark round it."""
    rings = []
    along = 0.0
    for k, (p, r) in enumerate(zip(points, radii)):
        if k:
            along += math.sqrt(dot(sub(p, points[k - 1]), sub(p, points[k - 1])))
        d = norm(sub(points[min(k + 1, len(points) - 1)], points[max(k - 1, 0)]))
        side = norm(cross(d, (0.0, 0.0, 1.0) if abs(d[2]) < 0.9 else (1.0, 0.0, 0.0)))
        other = cross(d, side)
        ring = []
        for s in range(sides + 1):
            a = 2 * math.pi * s / sides
            q = add(p, add(mul(side, r * math.cos(a)), mul(other, r * math.sin(a))))
            # Darker low down and inside the crown; lit a little from above.
            shade = 0.85 - 0.25 * crown_depth(q) + 0.1 * math.sin(a)
            ring.append(add_vertex(q, uv_in(RECTS["bark"], s / sides, min(0.98, 0.02 + along * v_per_metre)), shade))
        rings.append(ring)
    for k in range(len(rings) - 1):
        for s in range(sides):
            a, b, c, d = rings[k][s], rings[k][s + 1], rings[k + 1][s + 1], rings[k + 1][s]
            tris.append((a, b, c, lod))
            tris.append((a, c, d, lod))


def card(centre, normal, up, size, rect, lod):
    """A square card of leaves facing `normal`, its picture's top towards `up`."""
    right = norm(cross(up, normal))
    up = norm(cross(normal, right))
    h = size / 2
    corners = [add(centre, add(mul(right, sx * h), mul(up, sy * h))) for sx, sy in ((-1, 1), (1, 1), (1, -1), (-1, -1))]
    uvs = [(0, 0), (1, 0), (1, 1), (0, 1)]
    ids = []
    for p, (u, v) in zip(corners, uvs):
        depth = crown_depth(p)
        height = (p[1] - (CROWN_CENTRE - CROWN_HALF_HEIGHT)) / (2 * CROWN_HALF_HEIGHT)
        # Inner leaves in the crown's shade, the top lit, the underside darker.
        shade = (0.62 + 0.38 * (1.0 - depth)) * (0.8 + 0.35 * max(0.0, min(1.0, height)))
        ids.append(add_vertex(p, uv_in(rect, u, v), shade))
    tris.append((ids[0], ids[1], ids[2], lod))
    tris.append((ids[0], ids[2], ids[3], lod))


def build():
    rng = random.Random(SEED)
    # The trunk, a little bent, into the crown.
    trunk = [(0.0, 0.0, 0.0), (0.05, 2.5, 0.02), (0.12, 5.0, -0.05), (0.08, 8.0, 0.0), (0.0, 10.0, 0.05)]
    tube(trunk, [0.36, 0.28, 0.22, 0.14, 0.06], 8, 0)
    # Branches: up and out from the trunk, the low ones the longest.
    ends = []
    count = 9
    for k in range(count):
        yaw = 2 * math.pi * (k / count) + rng.uniform(-0.3, 0.3)
        start_y = rng.uniform(3.6, 7.5)
        rise = rng.uniform(0.5, 1.0) if start_y < 6 else rng.uniform(0.9, 1.6)
        length = rng.uniform(3.0, 4.2) * (1.15 if start_y < 5 else 0.85)
        d = norm((math.cos(yaw), rise, math.sin(yaw)))
        start = (0.08 * math.cos(yaw), start_y, 0.08 * math.sin(yaw))
        mid = add(start, add(mul(d, length * 0.5), (0.0, 0.2, 0.0)))
        end = add(start, add(mul(d, length), (0.0, 0.5, 0.0)))
        tube([start, mid, end], [0.13, 0.08, 0.03], 5, 0 if k % 2 == 0 else 1)
        ends.append(end)
    # Leaf clusters: at the branches' ends, then over the crown's shell, a few inside.
    centres = []
    for e in ends:
        centres.append(e)
    while len(centres) < CLUSTERS:
        u, v = rng.uniform(-1, 1), rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.6, 1.0) ** 0.5
        s = math.sqrt(1 - u * u)
        p = (CROWN_REACH * r * s * math.cos(v), CROWN_CENTRE + CROWN_HALF_HEIGHT * r * u,
             CROWN_REACH * r * s * math.sin(v))
        if p[1] < 3.0:
            continue
        centres.append(p)
    for k, c in enumerate(centres):
        out = norm((c[0], (c[1] - CROWN_CENTRE) * 0.6, c[2]))
        if dot(out, out) < 0.5:
            out = (1.0, 0.0, 0.0)
        outer = crown_depth(c) < 0.35
        size = rng.uniform(*BIG_CARD) if k % 3 else rng.uniform(*SMALL_CARD)
        rect = RECTS["leaves%d" % (k % 3)] if size >= BIG_CARD[0] else RECTS["leaves%d" % (3 + k % 2)]
        lod = 0 if (size >= BIG_CARD[0] and outer) or k < len(ends) else 1
        yaw = rng.uniform(0, math.pi)
        # Two cards crossed upright, turned at random, and one lying across them,
        # tipped outwards so the crown has no flat face seen from any side.
        n1 = (math.cos(yaw), 0.0, math.sin(yaw))
        n2 = (-math.sin(yaw), 0.0, math.cos(yaw))
        card(c, n1, (0.0, 1.0, 0.0), size, rect, lod)
        card(c, n2, (0.0, 1.0, 0.0), size, rect, lod)
        flat = norm(add(add((0.0, 1.0, 0.0), mul(out, 0.6)),
                        (rng.uniform(-0.5, 0.5), 0.0, rng.uniform(-0.5, 0.5))))
        card(c, flat, norm(cross(flat, n1)), size * 0.9, rect, 1 if size < BIG_CARD[0] else lod)


    # The core: a few big cards about the crown's middle, every way.
    for k in range(CORE):
        a = rng.uniform(0, 2 * math.pi)
        r = rng.uniform(0.0, 0.45) * CROWN_REACH
        c = (r * math.cos(a), CROWN_CENTRE + rng.uniform(-0.45, 0.4) * CROWN_HALF_HEIGHT, r * math.sin(a))
        n = norm((math.cos(a + k), rng.uniform(-0.4, 0.4), math.sin(a + k)))
        card(c, n, (0.0, 1.0, 0.0), rng.uniform(*CORE_CARD), RECTS["leaves%d" % (k % 3)], 0)


def write():
    xs = [abs(v[0]) for v in verts] + [abs(v[2]) for v in verts]
    reach = max(REACH, max(xs))
    height = max(HEIGHT, max(v[1] for v in verts))
    with open(OUT, "w") as f:
        f.write("nfs3-model 1\n")
        f.write("# Hometown's autumn tree (trk000 #165), tools/make_tree3d.py: %d vertices, %d triangles\n"
                % (len(verts), len(tris)))
        for x, y, z, u, v, shade in verts:
            f.write("v %.4f %.4f %.4f %.4f %.4f %.3f\n" % (x / reach, y / height, z / reach, u, v, shade))
        for a, b, c, lod in tris:
            f.write("t %d %d %d %d\n" % (a, b, c, lod))
    return reach, height


def show():
    """The tree in the open scene, textured, to look at."""
    mesh = bpy.data.meshes.get("autumn_tree") or bpy.data.meshes.new("autumn_tree")
    mesh.clear_geometry()
    mesh.from_pydata([(v[0], -v[2], v[1]) for v in verts], [], [(a, b, c) for a, b, c, _ in tris])
    uv = mesh.uv_layers.new(name="uv")
    for poly in mesh.polygons:
        for li in poly.loop_indices:
            vi = mesh.loops[li].vertex_index
            uv.data[li].uv = (verts[vi][3], 1.0 - verts[vi][4])
    colours = mesh.color_attributes.new("shade", "FLOAT_COLOR", "POINT")
    for i, v in enumerate(verts):
        s = min(1.0, v[5])
        colours.data[i].color = (s, s, s, 1.0)
    obj = bpy.data.objects.get("autumn_tree") or bpy.data.objects.new("autumn_tree", mesh)
    if obj.name not in bpy.context.scene.collection.objects:
        bpy.context.scene.collection.objects.link(obj)
    mat = bpy.data.materials.get("autumn_tree") or bpy.data.materials.new("autumn_tree")
    mat.use_nodes = True
    nodes, links = mat.node_tree.nodes, mat.node_tree.links
    nodes.clear()
    out = nodes.new("ShaderNodeOutputMaterial")
    bsdf = nodes.new("ShaderNodeBsdfPrincipled")
    tex = nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(ATLAS, check_existing=True)
    attr = nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "shade"
    mixn = nodes.new("ShaderNodeMix")
    mixn.data_type = "RGBA"
    mixn.blend_type = "MULTIPLY"
    mixn.inputs[0].default_value = 1.0
    links.new(tex.outputs["Color"], mixn.inputs[6])
    links.new(attr.outputs["Color"], mixn.inputs[7])
    links.new(mixn.outputs[2], bsdf.inputs["Base Color"])
    links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    links.new(bsdf.outputs[0], out.inputs[0])
    try:
        mat.surface_render_method = "DITHERED"
    except AttributeError:
        pass
    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return obj


build()
reach, height = write()
print("tree: %d vertices, %d triangles, reach %.2f m, height %.2f m; %d triangles near only"
      % (len(verts), len(tris), reach, height, sum(1 for t in tris if t[3])))
if bpy is not None:
    show()
