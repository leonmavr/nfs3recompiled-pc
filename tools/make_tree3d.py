"""The port's 3D trees' meshes, grown in Blender by Sapling Tree Gen (assets/trees/).

    blender -b -P tools/make_tree3d.py [-- TRACK:PICTURE ...]
    (or exec() it in an open Blender, TREES_ONLY = [...] set first)

Each tree of tools/trees3d.py is grown from its Sapling species preset with the
changes that keep it light (three levels of branches, a few cards of leaf
clusters on each twig), at the game's tree's height, and written for
src/lib/thrashmodels.cpp: the trunk's foot at 0, height along y from 0 to 1,
x and z from -1 to 1 (the game's card gives the size it is drawn at):

    nfs3-model 1
    v x y z u v shade      u, v in the tree's picture (0..1, v down); shade 0..1.5, times the game's colour
    t a b c lod            lod 1: drawn only for a tree near enough (kNearPixels)

The branches' bark and the leaf cards' clusters are laid on the tree's own
picture (tools/make_tree_pictures.py's: three cluster cards, a strip of
bark), the cards taking the three in turn.  Shade: the leaves lighter outside
the crown and to its top, darker inside and under it; the bark a little dark.
The branches are decimated to BRANCH_KEEP of their faces.  Near only (lod
1): the twigs (thin faces) and every other leaf card -- a far tree keeps its
limbs and half its leaves.  Needs Sapling Tree Gen
(extensions.blender.org, sapling_tree_gen, 1.3 or later).
"""
import ast
import math
import os
import random
import sys

import bpy

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
sys.path.insert(0, HERE)
import trees3d  # noqa: E402

OUT = os.path.join(os.path.dirname(HERE), "assets", "trees")
TWIG = 0.004            # of the tree's height squared: a branch face smaller than this is a twig's (near only)
FAR_LEAVES = 2          # every this-many-th leaf card is near only
BRANCH_KEEP = 0.35      # of the branches' faces kept (Blender's Decimate, collapse): their shape, fewer rings
BARK_SHADE = 0.85
BRANCH_MOST = 0.06      # a branch face this big or more (in the mesh's units: x, z over the reach, y over the
                        # height) is left out: Decimate's collapse can join a branch's tip to the trunk's foot and
                        # top in one sheet of bark (Rocky Pass's pine, 2026-12-18)


def sapling_preset(name):
    import importlib
    folder = os.path.join(os.path.dirname(importlib.import_module("bl_ext.blender_org.sapling_tree_gen").__file__), "presets")
    text = open(os.path.join(folder, name + ".py")).read()
    return ast.literal_eval(text[text.index("{"):])


def clear():
    for o in list(bpy.data.objects):
        if o.name.startswith(("tree", "leaves", "envelope")) or o.type in ("CURVES",):
            bpy.data.objects.remove(o)
    for m in list(bpy.data.meshes):
        if m.users == 0:
            bpy.data.meshes.remove(m)


def grow(preset, changes, foliage, height):
    clear()
    settings = sapling_preset(preset)
    if foliage == "needles":
        settings.update(trees3d.CONIFER)
        card_scale = trees3d.NEEDLE_CARD
    elif foliage == "palm":
        settings.update(trees3d.PALM)
        card_scale = trees3d.PALM_CARD
    elif foliage == "fan_palm":
        settings.update(trees3d.FAN_PALM)
        card_scale = trees3d.PALM_CARD
    else:
        settings.update(trees3d.BROADLEAF)
        card_scale = trees3d.LEAF_CARD
    settings.update(dict(scale=height, scaleV=0.0, leafScaleV=0.0, leafScale=height * card_scale))
    settings.update(changes)
    known = bpy.ops.curve.tree_add.get_rna_type().properties.keys()
    bpy.ops.curve.tree_add(**{k: v for k, v in settings.items() if k in known})
    tree_obj = bpy.data.objects["tree"]
    if foliage in ("palm", "fan_palm"):
        e = tree_obj.evaluated_get(bpy.context.evaluated_depsgraph_get())
        m = e.to_mesh()
        poly_count = len(m.polygons)
        e.to_mesh_clear()
        if poly_count >= 1200:
            decimate = tree_obj.modifiers.new("fewer", "DECIMATE")
            decimate.decimate_type = "COLLAPSE"
            decimate.ratio = 0.65
    else:
        decimate = tree_obj.modifiers.new("fewer", "DECIMATE")
        decimate.decimate_type = "COLLAPSE"
        decimate.ratio = BRANCH_KEEP


def faces(name):
    """World-space triangles of an object, with each one's polygon and its UVs."""
    o = bpy.data.objects[name]
    e = o.evaluated_get(bpy.context.evaluated_depsgraph_get())
    m = e.to_mesh()
    m.calc_loop_triangles()
    w = o.matrix_world
    pts = [w @ v.co for v in m.vertices]
    uv = m.uv_layers.active.data if m.uv_layers.active else None
    out = []
    for t in m.loop_triangles:
        out.append(([pts[m.loops[l].vertex_index] for l in t.loops],
                    [tuple(uv[l].uv) if uv else (0.0, 0.0) for l in t.loops], t.polygon_index, t.area))
    e.to_mesh_clear()
    return out


def in_rect(rect, u, v):
    x0, y0, x1, y1 = trees3d.RECTS[rect]
    m = trees3d.MARGIN
    return ((x0 + m + (x1 - x0 - 2 * m) * min(1.0, max(0.0, u))) / trees3d.SIDE,
            (y0 + m + (y1 - y0 - 2 * m) * min(1.0, max(0.0, v))) / trees3d.SIDE)


def export(path, title):
    branches, leaves = faces("tree"), faces("leaves")
    every = [p for tri in branches + leaves for p in tri[0]]
    top = max(p.z for p in every)
    reach = max(math.hypot(p.x, p.y) for p in every)
    low_crown = min((p.z for tri in leaves for p in tri[0]), default=0.0)
    verts, tris, index = [], [], {}

    def vertex(p, uv, shade):
        """A corner, shared with every other corner the same as it is in the file."""
        v = (round(p.x / reach, 4), round(p.z / top, 4), round(-p.y / reach, 4), round(uv[0], 4), round(uv[1], 4),
             round(shade, 3))
        if v not in index:
            index[v] = len(verts)
            verts.append(v)
        return index[v]

    def leaf_shade(p):
        out = min(1.0, math.hypot(p.x, p.y) / reach)
        up = (p.z - low_crown) / max(1e-6, top - low_crown)
        return max(0.4, min(1.35, (0.62 + 0.4 * out) * (0.82 + 0.3 * up)))

    for corners, _, polygon, area in branches:
        lod = 1 if area < TWIG * top * top * 0.01 else 0
        n = [(p.x / reach, p.z / top, -p.y / reach) for p in corners]
        e1 = [n[1][k] - n[0][k] for k in range(3)]
        e2 = [n[2][k] - n[0][k] for k in range(3)]
        cross = (e1[1] * e2[2] - e1[2] * e2[1], e1[2] * e2[0] - e1[0] * e2[2], e1[0] * e2[1] - e1[1] * e2[0])
        if 0.5 * math.sqrt(sum(c * c for c in cross)) >= BRANCH_MOST:
            continue
        ids = []
        for p in corners:
            u = 0.5 + 0.45 * math.sin(math.atan2(p.y, p.x) * 2.0 + p.z)
            ids.append(vertex(p, in_rect("bark", u, 1.0 - min(1.0, p.z / top)), BARK_SHADE))
        tris.append((ids[0], ids[1], ids[2], lod))
    for corners, uvs, polygon, area in leaves:
        card = "card%d" % (polygon % 3)
        lod = 1 if polygon % trees3d_far() == 0 else 0
        ids = [vertex(p, in_rect(card, uv[0], 1.0 - uv[1]), leaf_shade(p)) for p, uv in zip(corners, uvs)]
        tris.append((ids[0], ids[1], ids[2], lod))
    with open(path, "w") as f:
        f.write("nfs3-model 1\n")
        f.write("# %s, tools/make_tree3d.py (Sapling Tree Gen): %d vertices, %d triangles (%d near only)\n"
                % (title, len(verts), len(tris), sum(1 for t in tris if t[3])))
        for x, y, z, u, v, s in verts:
            f.write("v %.4f %.4f %.4f %.4f %.4f %.3f\n" % (x, y, z, u, v, s))
        for a, b, c, lod in tris:
            f.write("t %d %d %d %d\n" % (a, b, c, lod))
    return len(tris), sum(1 for t in tris if t[3])


def trees3d_far():
    return FAR_LEAVES


def export_cactus(path, title, height, reach, seed):
    """Procedural ribbed columnar saguaro cactus with J-curved upward arms."""
    rng = random.Random(seed)
    verts, tris = [], []

    def tube(spine, radii, flutes, lod=0):
        # spine: list of (x, y, z) in metres with z up; radii: same length
        rings = []
        n = len(spine)
        segs = flutes * 2  # crest, groove alternating
        for i in range(n):
            p = spine[i]
            if i == 0:
                t = tuple(spine[1][k] - spine[0][k] for k in range(3))
            elif i == n - 1:
                t = tuple(spine[-1][k] - spine[-2][k] for k in range(3))
            else:
                t = tuple(spine[i + 1][k] - spine[i - 1][k] for k in range(3))
            tl = math.sqrt(sum(c * c for c in t)) or 1.0
            t = tuple(c / tl for c in t)
            ref = (1.0, 0.0, 0.0) if abs(t[0]) < 0.8 else (0.0, 1.0, 0.0)
            u_ax = (t[1] * ref[2] - t[2] * ref[1], t[2] * ref[0] - t[0] * ref[2], t[0] * ref[1] - t[1] * ref[0])
            ul = math.sqrt(sum(c * c for c in u_ax)) or 1.0
            u_ax = tuple(c / ul for c in u_ax)
            v_ax = (t[1] * u_ax[2] - t[2] * u_ax[1], t[2] * u_ax[0] - t[0] * u_ax[2], t[0] * u_ax[1] - t[1] * u_ax[0])
            r_base = radii[i]
            ring = []
            for s in range(segs + 1):
                a = s / segs * math.tau
                is_crest = (s % 2 == 0)
                rib = 1.0 if (i == 0 or i == n - 1) else (1.08 if is_crest else 0.88)
                r = r_base * rib
                px = p[0] + (u_ax[0] * math.cos(a) + v_ax[0] * math.sin(a)) * r
                py = p[1] + (u_ax[1] * math.cos(a) + v_ax[1] * math.sin(a)) * r
                pz = p[2] + (u_ax[2] * math.cos(a) + v_ax[2] * math.sin(a)) * r
                uv_u = s / segs
                uv_v = i / max(1, n - 1)
                shade = (1.04 if is_crest else 0.78) * (0.82 + 0.25 * (pz / max(1e-3, height)))
                ring.append((px, py, pz, uv_u, uv_v, max(0.5, min(1.3, shade))))
            rings.append(ring)
        base_idx = len(verts)
        for ring in rings:
            verts.extend(ring)
        stride = segs + 1
        for i in range(n - 1):
            for s in range(segs):
                a = base_idx + i * stride + s
                b = a + 1
                c = a + stride + 1
                d = a + stride
                t_lod = 1 if (lod and i >= n - 2) else 0
                tris.append((a, b, c, t_lod))
                tris.append((a, c, d, t_lod))

    # Main trunk: slightly tapered base, thick column, rounded dome top
    trunk_r = height * 0.044
    trunk_spine, trunk_radii = [], []
    steps = 12
    for i in range(steps + 1):
        f = i / steps
        z = f * height
        if f < 0.08:
            r = trunk_r * (0.86 + 0.14 * (f / 0.08))
        elif f > 0.90:
            cap = (f - 0.90) / 0.10
            r = trunk_r * math.sqrt(max(0.02, 1.0 - cap * cap))
        else:
            r = trunk_r * (1.0 + 0.08 * math.sin(f * math.pi))
        lean_x = 0.03 * height * math.sin(f * math.pi * 0.7) * rng.uniform(-1, 1) * 0.2
        trunk_spine.append((lean_x, 0.0, z))
        trunk_radii.append(r)
    tube(trunk_spine, trunk_radii, flutes=10, lod=0)

    # 2 to 3 J-curved arms
    arm_count = rng.choice((2, 3))
    base_az = rng.uniform(0, math.tau)
    for k in range(arm_count):
        az = base_az + k * (math.tau / arm_count) + rng.uniform(-0.35, 0.35)
        dx, dy = math.cos(az), math.sin(az)
        start_z = height * rng.uniform(0.30, 0.56)
        arm_out = height * rng.uniform(0.11, 0.16)
        arm_up = height * rng.uniform(0.24, 0.36)
        arm_r = trunk_r * rng.uniform(0.68, 0.80)
        asp, arad = [], []
        # Outward curve (5 pts)
        for i in range(6):
            f = i / 5.0
            ang = f * (math.pi / 2.0)
            out = arm_out * math.sin(ang)
            z = start_z - arm_out * 0.18 * math.sin(ang * 1.4) + arm_out * 0.55 * (1.0 - math.cos(ang))
            asp.append((dx * out, dy * out, z))
            arad.append(arm_r * (0.65 + 0.35 * min(1.0, f * 2.0)))
        # Straight upward section + dome cap (6 pts)
        tip_x, tip_y, tip_z = asp[-1]
        for i in range(1, 7):
            f = i / 6.0
            asp.append((tip_x, tip_y, tip_z + arm_up * f))
            if f > 0.82:
                cap = (f - 0.82) / 0.18
                arad.append(arm_r * math.sqrt(max(0.02, 1.0 - cap * cap)))
            else:
                arad.append(arm_r * (1.0 + 0.04 * math.sin(f * math.pi)))
        tube(asp, arad, flutes=8, lod=1)

    top = max(v[2] for v in verts)
    max_r = max(math.hypot(v[0], v[1]) for v in verts)
    with open(path, "w") as f:
        f.write("nfs3-model 1\n")
        f.write("# %s, tools/make_tree3d.py (procedural saguaro): %d vertices, %d triangles (%d near only)\n"
                % (title, len(verts), len(tris), sum(1 for t in tris if t[3])))
        for x, y, z, u, v, s in verts:
            f.write("v %.4f %.4f %.4f %.4f %.4f %.3f\n"
                    % (x / max_r, z / top, -y / max_r, u, v, s))
        for a, b, c, lod in tris:
            f.write("t %d %d %d %d\n" % (a, b, c, lod))
    return len(tris), sum(1 for t in tris if t[3])


def export_rosette(path, title, height, reach, seed):
    """Procedural ground-level fan-palm rosette (palmetto bush): arching radiating frond cards."""
    rng = random.Random(seed)
    verts, tris = [], []
    fronds = 28
    for i in range(fronds):
        ring = 0 if i < 12 else 1
        az = (i / (12 if ring == 0 else 16)) * math.tau + ring * 0.27 + rng.uniform(-0.18, 0.18)
        dx, dy = math.cos(az), math.sin(az)
        sx, sy = -dy, dx
        length = reach * (rng.uniform(0.75, 1.0) if ring == 0 else rng.uniform(0.55, 0.88))
        top_z = height * (rng.uniform(0.78, 1.0) if ring == 0 else rng.uniform(0.45, 0.72))
        half_w = length * rng.uniform(0.32, 0.42)
        card_key = "card%d" % (i % 3)
        lod = 1 if i % 2 == 1 else 0
        # 3-segment arched frond card from foot out and up, then slightly drooping
        p0 = (dx * 0.06 * reach, dy * 0.06 * reach, 0.02 * height)
        p1 = (dx * 0.36 * length, dy * 0.36 * length, top_z * 0.62)
        p2 = (dx * 0.70 * length, dy * 0.70 * length, top_z * (0.98 if ring == 0 else 0.82))
        p3 = (dx * length, dy * length, top_z * (0.86 if ring == 0 else 0.56))
        rows = []
        for idx, p in enumerate((p0, p1, p2, p3)):
            v = 1.0 - idx / 3.0
            w_here = half_w * (0.42 if idx == 0 else (0.90 if idx == 1 else (1.0 if idx == 2 else 0.78)))
            shade = 0.62 + 0.42 * (p[2] / max(1e-3, height))
            u0, v0 = in_rect(card_key, 0.0, 1.0 - v)
            u1, v1 = in_rect(card_key, 1.0, 1.0 - v)
            a = len(verts)
            verts.append((p[0] - sx * w_here, p[1] - sy * w_here, p[2], u0, v0, shade))
            verts.append((p[0] + sx * w_here, p[1] + sy * w_here, p[2], u1, v1, shade))
            rows.append((a, a + 1))
        for r0, r1 in zip(rows, rows[1:]):
            tris.append((r0[0], r0[1], r1[1], lod))
            tris.append((r0[0], r1[1], r1[0], lod))
    top = max(v[2] for v in verts)
    max_r = max(math.hypot(v[0], v[1]) for v in verts)
    with open(path, "w") as f:
        f.write("nfs3-model 1\n")
        f.write("# %s, tools/make_tree3d.py (procedural fan-palm rosette): %d vertices, %d triangles (%d near only)\n"
                % (title, len(verts), len(tris), sum(1 for t in tris if t[3])))
        for x, y, z, u, v, s in verts:
            f.write("v %.4f %.4f %.4f %.4f %.4f %.3f\n"
                    % (x / max_r, z / top, -y / max_r, u, v, max(0.4, min(1.3, s))))
        for a, b, c, lod in tris:
            f.write("t %d %d %d %d\n" % (a, b, c, lod))
    return len(tris), sum(1 for t in tris if t[3])


def main(only):
    for track, picture, preset, changes, foliage, height, reach, title in trees3d.TREES:
        if only and "%d:%d" % (track, picture) not in only:
            continue
        name = trees3d.name_of(track, picture)
        out_path = os.path.join(OUT, name + ".mesh")
        if foliage == "cactus":
            count, near = export_cactus(out_path, title, height, reach, changes.get("seed", 100 * track + picture))
            print("%s: %s, procedural cactus, %d triangles (%d near only)" % (name, title, count, near))
            continue
        if foliage == "fan_palm":
            count, near = export_rosette(out_path, title, height, reach, changes.get("seed", 100 * track + picture))
            print("%s: %s, procedural fan-palm rosette, %d triangles (%d near only)" % (name, title, count, near))
            continue
        grow(preset, changes, foliage, height)
        count, near = export(out_path, title)
        print("%s: %s, %s, %d triangles (%d near only)" % (name, title, preset, count, near))


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(argv or globals().get("TREES_ONLY", []))
