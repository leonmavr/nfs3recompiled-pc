#!/usr/bin/env python3
"""Glacier Village's houses (Raceway #2): real timber-frame houses put under snow, their lights on.

    pip install bpy numpy pillow        # Blender as a module; or: blender -b -P tools/make_snow_lodges.py
    python3 tools/make_snow_lodges.py [name ...] [--look /tmp/look]

The houses are "Medieval Houses" 75519, 75861, 75862 and 75864 of OpenGameArt (CC0),
in import/houses/ as import_german_houses.py has them: their beams, tiles, stairs and
balconies are modelled, their plaster, wood and stone photographed.  Here each one

  1. loses what nobody outside can see (rooms' backs, beams' hidden faces);
  2. is snowed on: a sheet of rays from above finds every roof, step and rail, and a
     blanket of snow is laid on what they hit, thick in the middle, rounded at its
     edges, slid off in patches, icicles where an edge hangs free;
  3. has most of its windows lit (their vertices' shade is 2: the renderer keeps
     those texels bright in the dark, thrashrenderer.cpp's g_modelFragmentShader);
  4. is baked into one picture: the photographs, frost on what faces up, and the
     soft light of a snowy day's sky.

Written to assets/trees/ (mesh and picture, drawn as a "row ... set" of models.txt)
and assets/textures/ (the card the game draws instead past 480 m).
"""
import argparse
import math
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import import_german_houses as houses  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "import" / "houses"
OUT_MODELS, OUT_CARDS = ROOT / "assets" / "trees", ROOT / "assets" / "textures"

# name: the file, its height in metres (without the snow), the roof's tint
HOUSES = {
    "lodge_long": ("75861_House2_1Upload_blend/House2_1Upload.blend", 9.6, (.80, .74, .70)),
    "lodge_hall": ("75864_House4Upload_blend/House4Upload.blend", 11.2, (.78, .76, .76)),
    "lodge_inn": ("75519_House1Upload_blend/House1Upload.blend", 13.4, (.80, .74, .70)),
    "lodge_tower": ("75862_House3Upload_blend/House3Upload.blend", 13.2, (.78, .76, .78)),
}


class Tuning:
    atlas = 2048
    light_map = 1024
    light_samples = 48
    card = 256
    step = .20                   # the snow's grid, metres
    apart = .62                  # a step between two of its rays that breaks the blanket
    level = .26                  # what faces up less than this holds none
    deep = .34                   # the blanket's depth away from its edges
    edge = .13                   # ... at them
    grow = .45                   # metres in from an edge to nearly all of it
    slid = .65                   # over this the noise has let it slide off
    icicles = .34                # share of the free edges' points with one
    lit = .78                    # share of the windows with a light on
    snow_uv, window_uv = .38, 1.7   # their share of the picture against the walls'
    seen_from = (1.4, 5.0, 11.0)    # the heights it is looked at from
    look = .11                   # ... and how closely, metres


SNOW = (.80, .84, .90)


def noise(x, y, scale, seed):
    """Smooth noise of a place, 0 to 1."""
    q = np.stack([np.asarray(x) / scale, np.asarray(y) / scale], -1)
    i = np.floor(q).astype(np.int64)
    f = q - i
    f = f * f * (3 - 2 * f)
    out = 0
    for a in (0, 1):
        for b in (0, 1):
            h = ((i[..., 0] + a) * 374761393 + (i[..., 1] + b) * 668265263 + seed * 1274126177) & 0xFFFFFFFF
            h = ((h ^ (h >> 13)) * 1274126177) & 0xFFFFFFFF
            out = out + ((h ^ (h >> 16)) & 0xFFFF) / 65535 * np.where(a, f[..., 0], 1 - f[..., 0]) * np.where(b, f[..., 1], 1 - f[..., 1])
    return out


def node(nt, kind, inputs=(), **sets):
    n = nt.nodes.new(kind)
    for k, v in sets.items():
        setattr(n, k, v)
    for k, v in inputs:
        if isinstance(v, bpy.types.NodeSocket):
            nt.links.new(v, n.inputs[k])
        else:
            n.inputs[k].default_value = v
    return n


def plain(name, colour):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"].default_value = (*colour, 1)
    mat.node_tree.nodes["Principled BSDF"].inputs["Roughness"].default_value = 1
    return mat


def frosted(mat):
    """Frost on what faces up, and snow thrown up against the foot of the walls."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if not bsdf.inputs["Base Color"].links:
        return
    source = bsdf.inputs["Base Color"].links[0].from_socket
    geo = node(nt, "ShaderNodeNewGeometry")
    up = node(nt, "ShaderNodeSeparateXYZ", [(0, geo.outputs["Normal"])])
    at = node(nt, "ShaderNodeSeparateXYZ", [(0, geo.outputs["Position"])])
    grain = node(nt, "ShaderNodeTexNoise", [("Vector", geo.outputs["Position"]), ("Scale", 2.2), ("Detail", 8.0), ("Roughness", .7)])
    lift = node(nt, "ShaderNodeMath", [(0, grain.outputs[0]), (1, .9)], operation="MULTIPLY_ADD")
    nt.links.new(up.outputs["Z"], lift.inputs[2])
    top = node(nt, "ShaderNodeMapRange", [(0, lift.outputs[0]), (1, 1.08), (2, 1.32)])
    drift = node(nt, "ShaderNodeMath", [(0, grain.outputs[0]), (1, 1.5)], operation="MULTIPLY_ADD")
    neg = node(nt, "ShaderNodeMath", [(0, at.outputs["Z"]), (1, -1.0)], operation="MULTIPLY")
    nt.links.new(neg.outputs[0], drift.inputs[2])
    foot = node(nt, "ShaderNodeMapRange", [(0, drift.outputs[0]), (1, .42), (2, .60)])
    most = node(nt, "ShaderNodeMath", [(0, top.outputs[0]), (1, foot.outputs[0])], operation="MAXIMUM")
    mix = node(nt, "ShaderNodeMix", [(0, most.outputs[0]), (6, source), (7, (*SNOW, 1))], data_type="RGBA")
    nt.links.new(mix.outputs[2], bsdf.inputs["Base Color"])


def lamplight(mat):
    """The leaded panes with a room's light behind them: the photograph's own pattern, warm."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    picture = next((n for n in nt.nodes if n.type == "TEX_IMAGE"), None)
    if picture is None:
        bsdf.inputs["Base Color"].default_value = (1, .58, .2, 1)
        return
    geo = node(nt, "ShaderNodeNewGeometry")
    room = node(nt, "ShaderNodeTexNoise", [("Vector", geo.outputs["Position"]), ("Scale", 1.1), ("Detail", 2.0)])
    dim = node(nt, "ShaderNodeMapRange", [(0, room.outputs[0]), (1, .3), (2, .7), (3, .72), (4, 1.15)])
    grey = node(nt, "ShaderNodeRGBToBW", [(0, picture.outputs[0])])
    ramp = node(nt, "ShaderNodeValToRGB", [(0, grey.outputs[0])])
    stops = ((0, (.02, .011, .005)), (.12, (.16, .065, .018)), (.26, (.95, .50, .15)), (.60, (1, .74, .36)))
    while len(ramp.color_ramp.elements) < len(stops):
        ramp.color_ramp.elements.new(.5)
    for e, (p, c) in zip(ramp.color_ramp.elements, stops):
        e.position, e.color = p, (*c, 1)
    mix = node(nt, "ShaderNodeVectorMath", [(0, ramp.outputs[0])], operation="SCALE")
    nt.links.new(dim.outputs[0], mix.inputs["Scale"])
    nt.links.new(mix.outputs[0], bsdf.inputs["Base Color"])


def unlit(mat):
    """Panes with nobody in: dark, a little of the sky in them."""
    nt = mat.node_tree
    bsdf = next(n for n in nt.nodes if n.type == "BSDF_PRINCIPLED")
    if bsdf.inputs["Base Color"].links:
        dark = node(nt, "ShaderNodeMix", [(0, 1.0), (6, bsdf.inputs["Base Color"].links[0].from_socket), (7, (.16, .20, .26, 1))], data_type="RGBA", blend_type="MULTIPLY")
        nt.links.new(dark.outputs[2], bsdf.inputs["Base Color"])


def read(name):
    path, high, tint = HOUSES[name]
    bpy.ops.wm.open_mainfile(filepath=str(SOURCE / path))
    obj = houses.join_house_meshes()
    # The shutters' wood is a link to a file that is not there: the house's own instead.
    good = next(s.material for s in obj.material_slots if s.material and s.material.name.startswith("Wood") and not s.material.library)
    for s in obj.material_slots:
        if s.material is None or s.material.library:
            s.material = good
    houses.rebuild_materials_from_packed_textures(obj, "UVMap", tint)
    return obj, houses.normalize_house(obj, high)


def drop_hidden(obj, W, H, D):
    """Leave out every face that cannot be seen from anywhere round the house, by looking at it from all round."""
    me = obj.data
    tree = BVHTree.FromObject(obj, bpy.context.evaluated_depsgraph_get())
    front, back = np.zeros(len(me.polygons), int), np.zeros(len(me.polygons), int)
    size = Tuning.look
    for z in Tuning.seen_from:
        for a in np.radians(np.arange(0, 360, 12) + z):
            eye = Vector((math.sin(a) * 30, -math.cos(a) * 30, z))
            out = Vector((-math.sin(a), math.cos(a), 0))
            side = Vector((math.cos(a), math.sin(a), 0))
            for u in np.arange(-.55 * math.hypot(W, D), .55 * math.hypot(W, D), size):
                for v in np.arange(.02, H, size):
                    way = (out * 30 + side * u + Vector((0, 0, v - z))).normalized()
                    _, normal, face, _ = tree.ray_cast(eye, way)
                    if face is not None:
                        (front if normal.dot(way) < 0 else back)[face] += 1
    hidden = np.nonzero(front + back == 0)[0].tolist()
    inside_out = np.nonzero(back > front)[0].tolist()            # some panes and walls were made facing in
    for p in me.polygons:
        p.select = False
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(me)
    bm.faces.ensure_lookup_table()
    bmesh.ops.reverse_faces(bm, faces=[bm.faces[i] for i in inside_out])
    bmesh.ops.delete(bm, geom=[bm.faces[i] for i in hidden], context="FACES")
    bm.to_mesh(me)
    bm.free()
    print(f"[LODGE]   {len(hidden)} hidden faces left out, {len(me.polygons)} kept")


def light_windows(obj, seed):
    """Two kinds of pane, a whole window at a time: lit, and dark."""
    me = obj.data
    glass = [i for i, s in enumerate(obj.material_slots) if "window" in s.material.name.lower()]
    lit = {}
    for i in glass:
        mat = obj.material_slots[i].material
        warm = mat.copy()
        warm.name = "lit_" + mat.name
        lamplight(warm)
        me.materials.append(warm)
        lit[i] = len(me.materials) - 1
        unlit(mat)
    count = 0
    for p in me.polygons:
        if p.material_index in lit:
            c = p.center
            r = float(noise(np.array(round(c.x / 1.7) * 13.7), np.array(round(c.z / 2.4) * 7.9 + round(c.y / 2.5) * 31.3), 1.0, seed))
            if r < Tuning.lit:
                p.material_index = lit[p.material_index]
                count += 1
    return set(lit.values()), count


def snow(obj, W, H, D, seed):
    """The blanket and its icicles, as a mesh of their own."""
    T = Tuning
    tree = BVHTree.FromObject(obj, bpy.context.evaluated_depsgraph_get())
    x0, y0 = -W / 2 - .4, -D / 2 - .4
    nx, ny = int((W + .8) / T.step) + 2, int((D + .8) / T.step) + 2
    high, ok = np.full((nx, ny), -9.0), np.zeros((nx, ny), bool)
    X, Y = np.meshgrid(x0 + np.arange(nx) * T.step, y0 + np.arange(ny) * T.step, indexing="ij")
    jig = .18 * T.step
    X = X + (noise(X, Y, .31, seed + 1) - .5) * 2 * jig
    Y = Y + (noise(X, Y, .29, seed + 2) - .5) * 2 * jig
    for i in range(nx):
        for j in range(ny):
            at, normal, _, _ = tree.ray_cast(Vector((X[i, j], Y[i, j], H + 5)), Vector((0, 0, -1)))
            if at is not None:
                high[i, j] = at.z
                ok[i, j] = abs(normal.z) > T.level and at.z > .5
    bare = noise(X, Y, 2.3, seed + 3) * .7 + noise(X, Y, .7, seed + 4) * .3 > T.slid
    ok &= ~(bare & (high > 2.5))
    joined = lambda a, b: ok[a] & ok[b] & (np.abs(high[a] - high[b]) < T.apart)
    cell = np.zeros((nx - 1, ny - 1), bool)
    s0, s1 = slice(None, -1), slice(1, None)
    cell = joined((s0, s0), (s1, s0)) & joined((s1, s0), (s1, s1)) & joined((s1, s1), (s0, s1)) & joined((s0, s1), (s0, s0))
    # How far in from the blanket's edge each point is.
    inside = np.zeros((nx, ny))
    full = np.zeros((nx, ny), bool)
    full[1:-1, 1:-1] = cell[:-1, :-1] & cell[1:, :-1] & cell[:-1, 1:] & cell[1:, 1:]
    layer = full.copy()
    for _ in range(6):
        inside += layer
        near = layer.copy()
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            near &= np.roll(layer, d, (0, 1))
        layer = near
    away = inside * T.step
    depth = T.edge + (T.deep - T.edge) * (1 - np.exp(-away / T.grow)) + (noise(X, Y, .9, seed + 5) - .5) * .11 * (away > 0)
    lean = high.copy()                                   # the tiles' own steps smoothed away under it
    for _ in range(2):
        soft, n = lean.copy(), np.ones_like(lean)
        for d in ((1, 0), (-1, 0), (0, 1), (0, -1)):
            q, k = np.roll(lean, d, (0, 1)), np.roll(ok, d, (0, 1))
            use = ok & k & (np.abs(q - lean) < T.apart)
            soft, n = soft + np.where(use, q, 0), n + use
        lean = np.where(full, soft / n, lean)
    v, f, kind, near_only = [], [], [], []
    top, low = {}, {}
    def point(store, i, j, drop):
        if (i, j) not in store:
            store[i, j] = len(v)
            z = high[i, j] - .05 if drop else lean[i, j] + depth[i, j]
            v.append((X[i, j], Y[i, j], z))
        return store[i, j]
    edges = {}
    for i, j in zip(*np.nonzero(cell)):
        ring = [(i, j), (i + 1, j), (i + 1, j + 1), (i, j + 1)]
        f.append([point(top, *c, False) for c in ring])
        kind.append(0)
        for a, b in zip(ring, ring[1:] + ring[:1]):
            if (b, a) in edges:
                del edges[b, a]
            else:
                edges[a, b] = True
    # The grid's steps smoothed out of its edge; what it lies on is looked for again there.
    beside = {}
    for a, b in edges:
        beside.setdefault(a, []).append(b)
        beside.setdefault(b, []).append(a)
    place = {k: np.array([X[k], Y[k]]) for k in beside}
    for _ in range(5):
        place = {k: .45 * p + .55 * sum(place[q] for q in beside[k]) / len(beside[k]) for k, p in place.items()}
    for k, (x, y) in place.items():
        at = tree.ray_cast(Vector((x, y, high[k] + .5)), Vector((0, 0, -1)))[0]
        if at is not None and abs(at.z - high[k]) < .5:
            X[k], Y[k], lean[k], high[k] = x, y, at.z, at.z
            v[top[k]] = (x, y, at.z + depth[k])
    rng = np.random.default_rng(seed)
    for a, b in edges:                                   # its edge, down to what it lies on
        f.append([point(top, *b, False), point(top, *a, False), point(low, *a, True), point(low, *b, True)])
        kind.append(0)
    blanket = len(f)
    for a, b in edges:                                   # icicles where it hangs free
        out = np.array([Y[b] - Y[a], -(X[b] - X[a])])
        size = np.hypot(*out)
        if size < 1e-4 or rng.random() > T.icicles:
            continue
        out /= size
        x, y = (X[a] + X[b]) / 2 + out[0] * .05, (Y[a] + Y[b]) / 2 + out[1] * .05
        z = min(high[a], high[b])
        under = tree.ray_cast(Vector((x + out[0] * .28, y + out[1] * .28, z + .1)), Vector((0, 0, -1)))[0]
        if z < 2.2 or under is not None and z - under.z < 1.2:
            continue
        for _ in range(int(rng.integers(1, 3))):
            cx, cy = x + rng.uniform(-.09, .09), y + rng.uniform(-.09, .09)
            r, long = rng.uniform(.018, .036), rng.uniform(.12, .62) * rng.uniform(.5, 1)
            k = len(v)
            v += [(cx + r * math.cos(t), cy + r * math.sin(t), z + .06) for t in (0, 2.09, 4.19)] + [(cx, cy, z - long)]
            f += [[k, k + 1, k + 3], [k + 1, k + 2, k + 3], [k + 2, k, k + 3]]
            kind += [1, 1, 1]
    me = bpy.data.meshes.new("Snow")
    me.from_pydata(v, [], f)
    me.materials.append(plain("snow", SNOW))
    me.materials.append(plain("ice", (.55, .70, .80)))
    me.polygons.foreach_set("material_index", kind)
    me.polygons.foreach_set("use_smooth", [k == 0 for k in kind])
    me.uv_layers.new(name="UVMap")
    me.update()
    o = bpy.data.objects.new("Snow", me)
    bpy.context.scene.collection.objects.link(o)
    print(f"[LODGE]   snow: {blanket} quads, {(len(f) - blanket) // 3} icicles")
    return o


def unwrap(obj):
    me = obj.data
    uv = me.uv_layers.new(name="BakeUV")
    me.uv_layers.active = uv
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.smart_project(angle_limit=math.radians(66), island_margin=0)
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.average_islands_scale()
    bpy.ops.object.mode_set(mode="OBJECT")
    data = me.uv_layers["BakeUV"].data
    names = [s.material.name for s in obj.material_slots]
    for p in me.polygons:
        n = names[p.material_index]
        k = Tuning.snow_uv if n in ("snow", "ice") else Tuning.window_uv if "window" in n.lower() else 1.0
        if k != 1.0:
            for i in p.loop_indices:
                data[i].uv *= k
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.select_all(action="SELECT")
    bpy.ops.uv.pack_islands(rotate=True, scale=True, margin_method="FRACTION", margin=1.6 / Tuning.atlas)
    bpy.ops.object.mode_set(mode="OBJECT")
    # An icicle is thinner than a texel: all of them the colour of one place in the snow.
    data = me.uv_layers["BakeUV"].data
    broad = max((p for p in me.polygons if names[p.material_index] == "snow" and p.normal.z > .8), key=lambda p: p.area)
    spot = sum((data[i].uv for i in broad.loop_indices), Vector((0, 0))) / broad.loop_total
    for p in me.polygons:
        if names[p.material_index] == "ice":
            for i in p.loop_indices:
                data[i].uv = spot
    me.uv_layers["UVMap"].active_render = True
    me.uv_layers.active = me.uv_layers["BakeUV"]


def pixels(image):
    a = np.empty(image.size[0] * image.size[1] * 4, np.float32)
    image.pixels.foreach_get(a)
    return a.reshape(image.size[1], image.size[0], 4)[::-1]


def sky(scene):
    """An overcast day over snow: bright above, a little less thrown back up."""
    world = bpy.data.worlds.new("Overcast")
    scene.world = world
    world.use_nodes = True
    nt = world.node_tree
    nt.nodes.clear()
    where = node(nt, "ShaderNodeTexCoord")
    z = node(nt, "ShaderNodeSeparateXYZ", [(0, where.outputs["Generated"])])
    much = node(nt, "ShaderNodeMapRange", [(0, z.outputs["Z"]), (1, -.25), (2, .7), (3, .50), (4, 1.25)])
    back = node(nt, "ShaderNodeBackground", [("Strength", much.outputs[0])])
    out = node(nt, "ShaderNodeOutputWorld", [(0, back.outputs[0])])
    del out


def bake(obj, lit_slots, name):
    T, scene = Tuning, bpy.context.scene
    sky(scene)
    scene.render.bake.margin_type = "EXTEND"
    colour = bpy.data.images.new(name + "_colour", T.atlas, T.atlas, alpha=True, float_buffer=False)
    houses.attach_bake_target(obj, colour, "BakeUV")
    houses.bake_pass(scene, obj, "DIFFUSE", {"COLOR"}, samples=2)
    light = bpy.data.images.new(name + "_light", T.light_map, T.light_map, alpha=True, float_buffer=True)
    houses.attach_bake_target(obj, light, "BakeUV")
    houses.bake_pass(scene, obj, "DIFFUSE", {"DIRECT", "INDIRECT"}, samples=T.light_samples)
    c, l = pixels(colour), pixels(light)[..., :3].mean(2)
    l = np.clip(l, 0, 1.4)
    l = np.asarray(Image.fromarray(l).resize((T.atlas, T.atlas), Image.Resampling.BICUBIC))
    l = np.clip(l, 0, None) ** .55 * .97                 # the light is linear, the picture is not
    mask = Image.new("L", (T.atlas, T.atlas), 0)
    d, uv = ImageDraw.Draw(mask), obj.data.uv_layers["BakeUV"].data
    for p in obj.data.polygons:
        if p.material_index in lit_slots:
            d.polygon([(uv[i].uv.x * T.atlas, (1 - uv[i].uv.y) * T.atlas) for i in p.loop_indices], fill=255, outline=255, width=3)
    lamp = np.asarray(mask, np.float32) / 255
    k = l * (1 - lamp) + lamp
    rgb = np.clip(c[..., :3] * k[..., None], 0, 1)
    empty = c[..., 3] < .05
    rgb[empty] = rgb[~empty].mean(0)
    return Image.fromarray((np.dstack([rgb, np.ones(k.shape)]) * 255 + .5).astype(np.uint8), "RGBA")


def export(obj, path, lit_slots, W, H, label):
    """The mesh as thrashmodels.cpp reads it: across and out over half the width, up over the height."""
    me = obj.data
    me.calc_loop_triangles()
    uv = me.uv_layers["BakeUV"].data
    ice = {i for i, s in enumerate(obj.material_slots) if s.material.name == "ice"}
    at, verts, tris = {}, [], []
    for t in me.loop_triangles:
        shade = 2.0 if t.material_index in lit_slots else 1.0
        ids = []
        for li in t.loops:
            c = me.vertices[me.loops[li].vertex_index].co
            key = (round(c.x * 2 / W, 4), round(c.z / H, 4), round(-c.y * 2 / W, 4), round(uv[li].uv.x, 4), round(1 - uv[li].uv.y, 4), shade)
            if key not in at:
                at[key] = len(verts)
                verts.append(key)
            ids.append(at[key])
        small = t.area < .012 or t.material_index in ice         # not drawn far off
        tris.append((*ids, int(small)))
    path.write_text("\n".join(["nfs3-model 1", f"# {label} (W={W:.2f} m, H={H:.2f} m)"] + ["v " + " ".join(f"{x:g}" for x in v) for v in verts]
                              + [f"t {a} {b} {c} {n}" for a, b, c, n in tris]) + "\n", encoding="utf-8")
    print(f"[LODGE]   {path.name}: {len(verts)} corners, {len(tris)} triangles")


def view(obj, picture, W, H, D, out, turn=None, size=(256, 256)):
    """The finished house with its baked picture: its card, or a look at it from an angle."""
    scene = bpy.context.scene
    tmp = out.with_suffix(".atlas.png")
    picture.save(tmp)
    mat = bpy.data.materials.new("baked")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    uv = node(nt, "ShaderNodeUVMap", uv_map="BakeUV")
    tex = node(nt, "ShaderNodeTexImage", [("Vector", uv.outputs[0])], image=bpy.data.images.load(str(tmp)))
    em = node(nt, "ShaderNodeEmission", [("Color", tex.outputs[0])])
    node(nt, "ShaderNodeOutputMaterial", [(0, em.outputs[0])])
    was, slots = [s.material for s in obj.material_slots], obj.material_slots
    for s in slots:
        s.material = mat
    cam = bpy.data.objects.new("Cam", bpy.data.cameras.new("Cam"))
    scene.collection.objects.link(cam)
    scene.camera = cam
    if turn is None:
        cam.data.type, cam.data.ortho_scale = "ORTHO", max(W, H)
        cam.location, cam.rotation_euler = (0, -40, H / 2), (math.pi / 2, 0, 0)
        scene.render.pixel_aspect_x, scene.render.pixel_aspect_y = 1, 1
    else:
        a, r = math.radians(turn), 1.5 * max(W, H * 1.3)
        cam.location = (math.sin(a) * r, -math.cos(a) * r, 3.0)
        cam.rotation_euler = (Vector((0, 0, H * .45)) - cam.location).to_track_quat("-Z", "Y").to_euler()
    scene.render.engine, scene.cycles.samples = "CYCLES", 16
    scene.cycles.use_denoising = False
    scene.view_settings.view_transform = "Standard"
    scene.render.film_transparent = True
    scene.render.resolution_x, scene.render.resolution_y, scene.render.resolution_percentage = *size, 100
    scene.render.image_settings.file_format, scene.render.image_settings.color_mode = "PNG", "RGBA"
    scene.render.filepath = str(out)
    bpy.ops.render.render(write_still=True)
    for s, m in zip(slots, was):
        s.material = m
    tmp.unlink()


def make(name, look=None):
    seed = 300 + list(HOUSES).index(name)
    print(f"[LODGE] {name}")
    obj, (W, H, D) = read(name)
    drop_hidden(obj, W, H, D)
    lit, count = light_windows(obj, seed)
    print(f"[LODGE]   {count} panes lit")
    blanket = snow(obj, W, H, D, seed)
    for s in obj.material_slots:
        if "window" not in s.material.name.lower():
            frosted(s.material) if not s.material.get("frosted") else None
            s.material["frosted"] = 1
    bpy.ops.object.select_all(action="DESELECT")
    obj.select_set(True)
    blanket.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.join()
    # Joining renumbers the materials (a house has some twice): found again by name.
    lit = {i for i, s in enumerate(obj.material_slots) if s.material.name.startswith("lit_")}
    unwrap(obj)
    picture = bake(obj, lit, name)
    # The snow has made it a little bigger: the size the card and the mesh are measured by.
    co = np.array([v.co for v in obj.data.vertices])
    W, H = 2 * max(-co[:, 0].min(), co[:, 0].max()), co[:, 2].max()
    export(obj, OUT_MODELS / f"{name}.mesh", lit, W, H, f"OpenGameArt {HOUSES[name][0][:5]} (CC0) under snow, make_snow_lodges.py")
    picture.save(OUT_MODELS / f"{name}.png", compress_level=9)
    card = OUT_CARDS / f"{name}_card.png"
    view(obj, picture, W, H, D, card, size=(1024, 1024))
    # The card is the house's own rectangle, whatever its shape: stretched to the square picture.
    im = Image.open(card)
    k, w, h = 1024 / max(W, H), W, H
    im.crop((round(512 - w * k / 2), round(512 - h * k / 2), round(512 + w * k / 2), round(512 + h * k / 2))).resize((Tuning.card,) * 2, Image.Resampling.LANCZOS).save(card)
    print(f"[LODGE]   size {W:.2f} x {H:.2f} x {D:.2f} m")
    if look:
        for a in (-35, 30, 150):
            view(obj, picture, W, H, D, look / f"{name}_{a}.png", a, (760, 570))
    return W, H, D


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("names", nargs="*", default=list(HOUSES))
    ap.add_argument("--look", type=Path, help="pictures of them here")
    args = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    a = ap.parse_args(args)
    if a.look:
        a.look.mkdir(parents=True, exist_ok=True)
    for name in a.names:
        make(name, a.look)


if __name__ == "__main__":
    main()
