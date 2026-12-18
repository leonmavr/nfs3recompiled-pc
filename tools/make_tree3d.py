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
    settings.update(trees3d.CONIFER if foliage == "needles" else trees3d.BROADLEAF)
    settings.update(dict(scale=height, scaleV=0.0, leafScaleV=0.0,
                         leafScale=height * (trees3d.NEEDLE_CARD if foliage == "needles" else trees3d.LEAF_CARD)))
    settings.update(changes)
    known = bpy.ops.curve.tree_add.get_rna_type().properties.keys()
    bpy.ops.curve.tree_add(**{k: v for k, v in settings.items() if k in known})
    decimate = bpy.data.objects["tree"].modifiers.new("fewer", "DECIMATE")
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


def main(only):
    for track, picture, preset, changes, foliage, height, reach, title in trees3d.TREES:
        if only and "%d:%d" % (track, picture) not in only:
            continue
        grow(preset, changes, foliage, height)
        name = trees3d.name_of(track, picture)
        count, near = export(os.path.join(OUT, name + ".mesh"), title)
        print("%s: %s, %s, %d triangles (%d near only)" % (name, title, preset, count, near))


if __name__ == "__main__":
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else []
    main(argv or globals().get("TREES_ONLY", []))
