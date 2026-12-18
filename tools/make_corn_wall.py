"""Hometown's corn field's depth (gamedata/texturepack/64_390c8004.png): the picture of
the field's wall cards (trk000 #73) drawn again as the field seen deep -- rows of the
port's own corn (assets/trees/corn_row.mesh, corn.png) going back up the picture --
behind the 3D rows thrashmodels.cpp draws along the same cards ("keep" in models.txt):
the field has depth, and no gap of sky opens over it where the game's wall stood
taller than the plants.

    blender -b -P tools/make_corn_wall.py
    (or exec() it in an open Blender)

The patch (2 m made for plants 1.9 m tall) grown to the plants drawn in the game
(GROWN: 3 m), set side by side and row behind row back DEPTH metres, seen from the
front by an orthographic camera looking TILT down, so the rows behind rise up the
picture over the ones in front; the picture's width two patches (it repeats along
the card without a seam: the patches repeat), its height the card's (CARD).  The
render (Eevee, a sun and the sky's light) laid over the field's dark green (no
see-through), and turned to lie as the card's picture does: the ground at its right
edge (the picture's s 256), the run down it.
"""
import math
import os

import bpy
import numpy as np

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
ROOT = os.path.dirname(HERE)
MESH = os.path.join(ROOT, "assets", "trees", "corn_row.mesh")
PICTURE = os.path.join(ROOT, "assets", "trees", "corn.png")
OUT = os.path.join(ROOT, "gamedata", "texturepack", "64_390c8004.png")
DESIGN, GROWN = 1.9, 3.0     # m: the plants the patch is made for, and drawn at (models.txt)
LENGTH = 2.0                 # m: the patch, as made
CARD = 5.5                   # m: the wall card's height
DEPTH = 40.0                 # m: rows back
TILT = math.radians(14)
SIDE = 256
GROUND = (0.11, 0.13, 0.06)  # the field's dark under it all


def read_mesh():
    v, t = [], []
    for line in open(MESH):
        w = line.split()
        if w and w[0] == "v":
            v.append([float(x) for x in w[1:]])
        elif w and w[0] == "t":
            t.append([int(x) for x in w[1:4]])
    return v, t


def build():
    g = GROWN / DESIGN
    length = LENGTH * g
    v, t = read_mesh()
    verts, faces, uvs, shades = [], [], [], []
    rows = int(DEPTH / length) + 1
    for row in range(rows):
        for col in range(-3, 5):
            ox, oy = col * length + (0.5 * length if row % 2 else 0.0), row * length
            flip = (col + row) % 2 == 1
            base = len(verts)
            for x, y, z, u, vv, s in v:
                sx = -x if flip else x
                sz = -z if flip else z
                verts.append((ox + sx * length / 2, oy + sz * length / 2, y * GROWN))
                uvs.append((u, 1.0 - vv))
                shades.append(s * (1.0 - 0.35 * row / rows))
            for a, b, c in t:
                faces.append((base + a, base + b, base + c))
    me = bpy.data.meshes.get("nfs_corn_wall") or bpy.data.meshes.new("nfs_corn_wall")
    me.clear_geometry()
    me.from_pydata(verts, [], faces)
    uv = me.uv_layers.new(name="UVMap")
    col = me.color_attributes.new("shade", "FLOAT_COLOR", "CORNER")
    for poly in me.polygons:
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            uv.data[li].uv = uvs[vi]
            s = shades[vi]
            col.data[li].color = (s, s, s, 1.0)
    obj = bpy.data.objects.get("nfs_corn_wall") or bpy.data.objects.new("nfs_corn_wall", me)
    obj.data = me
    return obj, length


def material():
    m = bpy.data.materials.get("nfs_corn") or bpy.data.materials.new("nfs_corn")
    m.use_nodes = True
    nt = m.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfDiffuse")
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(PICTURE, check_existing=True)
    tex.interpolation = "Linear"
    attr = nt.nodes.new("ShaderNodeVertexColor")
    attr.layer_name = "shade"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix.inputs[6])
    nt.links.new(attr.outputs["Color"], mix.inputs[7])
    nt.links.new(mix.outputs[2], bsdf.inputs["Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    return m


def main():
    scene = bpy.data.scenes.get("nfs_corn_wall") or bpy.data.scenes.new("nfs_corn_wall")
    for o in list(scene.collection.objects):
        scene.collection.objects.unlink(o)
    obj, length = build()
    obj.data.materials.clear()
    obj.data.materials.append(material())
    scene.collection.objects.link(obj)
    cam_data = bpy.data.cameras.get("nfs_corn_cam") or bpy.data.cameras.new("nfs_corn_cam")
    cam_data.type = "ORTHO"
    width = 2 * length
    cam_data.ortho_scale = width
    cam = bpy.data.objects.get("nfs_corn_cam") or bpy.data.objects.new("nfs_corn_cam", cam_data)
    scene.collection.objects.link(cam)
    # Looking along +y, TILT down; the front rows' ground (y 0) at the picture's foot,
    # its middle across at x = length (the picture spans two patches, 0 to 2 lengths).
    cam.rotation_euler = (math.pi / 2 - TILT, 0.0, 0.0)
    up = (0.0, math.sin(TILT), math.cos(TILT))
    look = (0.0, math.cos(TILT), -math.sin(TILT))
    cam.location = (length + up[0] * CARD / 2 - look[0] * 40.0, up[1] * CARD / 2 - look[1] * 40.0,
                    up[2] * CARD / 2 - look[2] * 40.0)
    cam_data.clip_end = 200.0
    scene.camera = cam
    sun_data = bpy.data.lights.get("nfs_corn_sun") or bpy.data.lights.new("nfs_corn_sun", "SUN")
    sun_data.energy = 3.0
    sun = bpy.data.objects.get("nfs_corn_sun") or bpy.data.objects.new("nfs_corn_sun", sun_data)
    sun.rotation_euler = (math.radians(50), math.radians(-25), math.radians(20))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.get("nfs_corn_world") or bpy.data.worlds.new("nfs_corn_world")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs["Color"].default_value = (0.55, 0.6, 0.65, 1.0)
    world.node_tree.nodes["Background"].inputs["Strength"].default_value = 0.6
    scene.world = world
    r = scene.render
    r.engine = "BLENDER_EEVEE_NEXT" if "BLENDER_EEVEE_NEXT" in [e.identifier for e in r.bl_rna.properties["engine"].enum_items] else "BLENDER_EEVEE"
    r.film_transparent = True
    r.resolution_x = 512
    r.resolution_y = int(512 * CARD / width)
    r.resolution_percentage = 100
    r.image_settings.file_format = "PNG"
    r.image_settings.color_mode = "RGBA"
    tmp = os.path.join(ROOT, "import", "corn_wall_render.png")
    r.filepath = tmp
    bpy.ops.render.render(write_still=True, scene=scene.name)
    img = bpy.data.images.load(tmp, check_existing=False)
    w, h = img.size
    px = np.array(img.pixels[:], np.float32).reshape(h, w, 4)[::-1]   # top row first
    bpy.data.images.remove(img)
    a = px[..., 3:4]
    rgb = px[..., :3] * a + np.array(GROUND, np.float32) * (1 - a)
    # To SIDE x SIDE (nearest to a box: a mean of each cell), then the card's way round.
    ys = (np.arange(SIDE + 1) * h / SIDE).astype(int)
    xs = (np.arange(SIDE + 1) * w / SIDE).astype(int)
    small = np.zeros((SIDE, SIDE, 3), np.float32)
    for i in range(SIDE):
        for j in range(SIDE):
            small[i, j] = rgb[ys[i]:max(ys[i + 1], ys[i] + 1), xs[j]:max(xs[j + 1], xs[j] + 1)].reshape(-1, 3).mean(axis=0)
    card = np.transpose(small, (1, 0, 2))   # rows: the run; columns: up, the ground at the right
    srgb = np.where(card <= 0.0031308, card * 12.92, 1.055 * np.power(np.clip(card, 0, 1), 1 / 2.4) - 0.055)
    out = bpy.data.images.get("nfs_corn_wall_out") or bpy.data.images.new("nfs_corn_wall_out", SIDE, SIDE)
    out.scale(SIDE, SIDE)
    rgba = np.concatenate([srgb, np.ones((SIDE, SIDE, 1), np.float32)], axis=2)
    out.pixels.foreach_set(rgba[::-1].ravel())
    out.filepath_raw = OUT
    out.file_format = "PNG"
    out.save()
    print("written %s (%d x %d render)" % (OUT, w, h))


if __name__ == "__main__" or __name__ == "make_corn_wall_run":
    main()
