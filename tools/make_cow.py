"""The port's first animated 3D object: a cow looking round and swishing its tail
(assets/objects/cow.mesh, cow.png).

    blender -b -P tools/make_cow.py
    (or exec() it in an open Blender)

The cow: "Low Poly Cow" by xTerryx, OpenGameArt (CC0: opengameart.org/content/low-poly-cow),
cow.blend downloaded once into import/cow/ (not shipped). Its mesh (579 faces) and its
armature are appended into a collection of their own (nfs_cow), its walk let go, and its
neck bone (Bone.003, the head following) turned round about the neck's foot, a frame at a
time: look left, tilt head down for about 75% of the cycle (with a gentle grazing nod),
look right, and back to left -- while its tail chain (Bone.005..Bone.013) swishes left
and right in a supple wave -- FRAMES frames over SECONDS seconds.
A pose action "Look" is kept on the armature, to see the cycle in Blender.

Its picture (its own palette is missing from the file): a 512 x 512 2D UV-baked texture
("BakeUV" unwrapped with Lightmap Pack for zero overlaps) painted from a domain-warped
multi-octave 3D noise on the body (organic curved Holstein black-and-white patches with
anti-aliased edges and subtle coat variation, zero bright border halo), smooth pink muzzle,
dark hooves, cream horns, black ears, eyes and tail, with dilated island gutters.

Written for src/lib/thrashmodels.cpp (world objects, assets/objects/objects.txt):

    nfs3-model 1
    v x y z u v shade      frame 0: x along the cow (its nose +x) over HALF, y up over
                           HEIGHT, z across over HALF; shade from the face's facing
    t a b c 0
    anim FRAMES SECONDS
    frame k                then a line "p x y z" for each v, in the same units
"""
import math
import os

import bpy
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(ROOT, "import", "cow", "cow.blend")
OUT = os.path.join(ROOT, "assets", "objects")
FRAMES = 48
SECONDS = 6.0
TAIL_CYCLES = 4.0           # 4 swishes over 6.0 s (same 1.5 s/swish cadence as before)
YAW = math.radians(32)      # left and right
DOWN = math.radians(32)     # its head lowered
UP = math.radians(6)        # and raised
HALF = 1.5                  # m: x and z units (the renderer's reach at scale 1)
HEIGHT = 1.6                # m: y's unit
SIDE = 512

TAIL_BONES = [f"Bone.{i:03d}" for i in range(5, 14)]

COL_WHITE = np.array([228, 224, 215], np.float32)
COL_BLACK = np.array([26, 24, 24], np.float32)
COL_HOOF = np.array([52, 44, 38], np.float32)
COL_HORN = np.array([214, 200, 168], np.float32)
COL_PINK = np.array([214, 150, 150], np.float32)
COL_EYE = np.array([12, 10, 10], np.float32)


def load():
    coll = bpy.data.collections.get("nfs_cow") or bpy.data.collections.new("nfs_cow")
    if coll.name not in bpy.context.scene.collection.children:
        bpy.context.scene.collection.children.link(coll)
    for o in list(coll.objects):
        bpy.data.objects.remove(o)
    with bpy.data.libraries.load(SOURCE) as (src, dst):
        dst.objects = ["Cow", "Armature"]
    for o in dst.objects:
        coll.objects.link(o)
    cow = [o for o in dst.objects if o.type == "MESH"][0]
    arm = [o for o in dst.objects if o.type == "ARMATURE"][0]
    return cow, arm


def smoothstep(edge0, edge1, x):
    t = np.clip((x - edge0) / (edge1 - edge0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def noise3(x, y, z):
    """Vectorized 3D smooth value noise returning floats in [0, 1]."""
    ix = np.floor(x).astype(np.int64)
    iy = np.floor(y).astype(np.int64)
    iz = np.floor(z).astype(np.int64)
    fx = x - ix
    fy = y - iy
    fz = z - iz
    fx = fx * fx * fx * (fx * (fx * 6.0 - 15.0) + 10.0)
    fy = fy * fy * fy * (fy * (fy * 6.0 - 15.0) + 10.0)
    fz = fz * fz * fz * (fz * (fz * 6.0 - 15.0) + 10.0)

    def h(i, j, k):
        with np.errstate(over="ignore"):
            n = (i.astype(np.uint32) * np.uint32(73856093)) ^ \
                (j.astype(np.uint32) * np.uint32(19349663)) ^ \
                (k.astype(np.uint32) * np.uint32(83492791))
            n = (n ^ (n >> np.uint32(13))) * np.uint32(1274126177)
            return ((n ^ (n >> np.uint32(16))) & np.uint32(0xffff)).astype(np.float32) / 65535.0

    c000 = h(ix, iy, iz)
    c100 = h(ix + 1, iy, iz)
    c010 = h(ix, iy + 1, iz)
    c110 = h(ix + 1, iy + 1, iz)
    c001 = h(ix, iy, iz + 1)
    c101 = h(ix + 1, iy, iz + 1)
    c011 = h(ix, iy + 1, iz + 1)
    c111 = h(ix + 1, iy + 1, iz + 1)

    c00 = c000 + (c100 - c000) * fx
    c10 = c010 + (c110 - c010) * fx
    c01 = c001 + (c101 - c001) * fx
    c11 = c011 + (c111 - c011) * fx
    c0 = c00 + (c10 - c00) * fy
    c1 = c01 + (c11 - c01) * fy
    return c0 + (c1 - c0) * fz


def body_color(px, py, pz):
    """Organic domain-warped multi-octave Holstein hide with smooth pink muzzle."""
    # Domain warp: three offset low-frequency 3D noise fields
    ws, wa, seed = 1.9, 0.22, 5.1
    wx = px + (noise3(px * ws + 4.1 + seed, py * ws + 1.7, pz * ws + 8.3) - 0.5) * 2.0 * wa
    wy = py + (noise3(px * ws + 12.7 + seed, py * ws + 5.9, pz * ws + 2.4) - 0.5) * 2.0 * wa
    wz = pz + (noise3(px * ws + 7.3 + seed, py * ws + 14.2, pz * ws + 9.6) - 0.5) * 2.0 * wa

    # Slightly elongated along body length (x)
    ex, ey, ez = wx * 0.95, wy * 1.20, wz * 1.05
    fbm = (
        0.62 * noise3(ex * 1.85 + 11.3 + seed, ey * 1.85 + 7.7, ez * 1.85 + 3.1)
        + 0.27 * noise3(ex * 3.8 + 23.1 + seed, ey * 3.8 + 19.4, ez * 3.8 + 13.7)
        + 0.11 * noise3(ex * 7.6 + 37.9 + seed, ey * 7.6 + 29.2, ez * 7.6 + 41.3)
    )

    # Tight anti-aliased transition between white and black (zero jagged edges, zero halo)
    mask_black = smoothstep(0.525 - 0.006, 0.525 + 0.006, fbm)[..., None]

    # Subtle natural coat tonal variation (±4/255)
    var = (noise3(px * 7.5 + 2.3, py * 7.5 + 6.1, pz * 7.5 + 4.9) - 0.5) * 8.0
    col_w = COL_WHITE + var[..., None]
    col_b = COL_BLACK + var[..., None] * 0.5
    col = col_w * (1.0 - mask_black) + col_b * mask_black

    # Smooth organic pink muzzle in 3D space (around x > 1.32, z < 1.02)
    muz_n = (noise3(px * 8.0 + 3.7, py * 8.0 + 9.1, pz * 8.0 + 5.2) - 0.5) * 0.025
    muz_x = smoothstep(1.3075, 1.3325, px + muz_n)
    muz_z = 1.0 - smoothstep(1.0075, 1.0325, pz + muz_n)
    muz_mask = (muz_x * muz_z)[..., None]
    col = col * (1.0 - muz_mask) + (COL_PINK + var[..., None] * 0.6) * muz_mask

    return np.clip(col, 0.0, 255.0) / 255.0


def part_of(face_uv, centre):
    """Classify a polygon by its original palette UV and rest center."""
    u, v = face_uv
    if u < 0.05:
        return "HOOF"
    if u < 0.20:
        if v > 0.985:
            return "HORN"
        if abs(u - 0.13) < 0.006:
            return "EYE"
        return "EAR"
    if u < 0.383 and centre.x < -0.9:
        return "TAIL"
    return "BODY"


def unwrap_bake_uv(cow):
    """Create and pack a clean 2D UV layout ('BakeUV') preserving original 'UVMap'."""
    if "BakeUV" in cow.data.uv_layers:
        cow.data.uv_layers.remove(cow.data.uv_layers["BakeUV"])
    uv_bake = cow.data.uv_layers.new(name="BakeUV")
    cow.data.uv_layers.active = uv_bake

    bpy.ops.object.select_all(action="DESELECT")
    cow.select_set(True)
    bpy.context.view_layer.objects.active = cow
    bpy.ops.object.mode_set(mode="EDIT")
    bpy.ops.mesh.select_all(action="SELECT")
    bpy.ops.uv.lightmap_pack(
        PREF_CONTEXT="ALL_FACES",
        PREF_PACK_IN_ONE=True,
        PREF_NEW_UVLAYER=False,
        PREF_BOX_DIV=48,
        PREF_MARGIN_DIV=0.40,
    )
    bpy.ops.object.mode_set(mode="OBJECT")


def dilate_margins(img, covered, iterations=16):
    """Dilate island edge colors outward into UV gutters using 8-neighbor averaging."""
    rgb = img[..., :3].copy()
    mask = covered.copy()
    shifts = [(-1, -1), (-1, 0), (-1, 1), (0, -1), (0, 1), (1, -1), (1, 0), (1, 1)]
    for _ in range(iterations):
        if mask.all():
            break
        acc = np.zeros_like(rgb)
        cnt = np.zeros(mask.shape, np.float32)
        for dy, dx in shifts:
            sy_src = slice(max(0, -dy), SIDE - max(0, dy))
            sy_dst = slice(max(0, dy), SIDE - max(0, -dy))
            sx_src = slice(max(0, -dx), SIDE - max(0, dx))
            sx_dst = slice(max(0, dx), SIDE - max(0, -dx))
            m = mask[sy_src, sx_src]
            acc[sy_dst, sx_dst] += rgb[sy_src, sx_src] * m[..., None]
            cnt[sy_dst, sx_dst] += m
        fill = (~mask) & (cnt > 0)
        if not fill.any():
            break
        rgb[fill] = acc[fill] / cnt[fill, None]
        mask[fill] = True
    rgb[~mask] = COL_WHITE / 255.0
    img[..., :3] = rgb
    img[..., 3] = 1.0


def bake_picture(cow, path):
    """Rasterize rest-pose triangles onto a 512x512 RGBA texture using BakeUV."""
    rest = cow.data
    rest.calc_loop_triangles()
    # Re-fetch UV layers after OBJECT mode switch
    uv_orig = rest.uv_layers["UVMap"].data
    uv_bake = rest.uv_layers["BakeUV"].data

    solid_colors = {
        "HOOF": COL_HOOF / 255.0,
        "HORN": COL_HORN / 255.0,
        "EYE": COL_EYE / 255.0,
        "EAR": COL_BLACK / 255.0,
        "TAIL": COL_BLACK / 255.0,
    }

    img = np.zeros((SIDE, SIDE, 4), np.float32)
    covered = np.zeros((SIDE, SIDE), dtype=bool)
    verts = rest.vertices

    for tri in rest.loop_triangles:
        poly = rest.polygons[tri.polygon_index]
        part = part_of(tuple(uv_orig[poly.loop_indices[0]].uv), poly.center)

        l0, l1, l2 = tri.loops
        # Rasterize with v_gl = 1 - bake_uv.y so img[0, :] is the top row of PNG (v=0 in GL)
        uv0 = uv_bake[l0].uv
        uv1 = uv_bake[l1].uv
        uv2 = uv_bake[l2].uv
        ax, ay = uv0.x, 1.0 - uv0.y
        bx, by = uv1.x, 1.0 - uv1.y
        cx, cy = uv2.x, 1.0 - uv2.y

        denom = (by - cy) * (ax - cx) + (cx - bx) * (ay - cy)
        if abs(denom) < 1e-12:
            continue

        x0 = max(0, int(math.floor(min(ax, bx, cx) * SIDE)) - 1)
        x1 = min(SIDE - 1, int(math.ceil(max(ax, bx, cx) * SIDE)) + 1)
        y0 = max(0, int(math.floor(min(ay, by, cy) * SIDE)) - 1)
        y1 = min(SIDE - 1, int(math.ceil(max(ay, by, cy) * SIDE)) + 1)
        if x1 < x0 or y1 < y0:
            continue

        xs = (np.arange(x0, x1 + 1, dtype=np.float32) + 0.5) / SIDE
        ys = (np.arange(y0, y1 + 1, dtype=np.float32) + 0.5) / SIDE
        gx, gy = np.meshgrid(xs, ys)

        w0 = ((by - cy) * (gx - cx) + (cx - bx) * (gy - cy)) / denom
        w1 = ((cy - ay) * (gx - cx) + (ax - cx) * (gy - cy)) / denom
        w2 = 1.0 - w0 - w1
        inside = (w0 >= -1e-4) & (w1 >= -1e-4) & (w2 >= -1e-4)
        if not inside.any():
            continue

        sub_cov = covered[y0:y1 + 1, x0:x1 + 1]
        sub_img = img[y0:y1 + 1, x0:x1 + 1, :3]
        if part == "BODY":
            cw0 = np.clip(w0[inside], 0.0, 1.0)
            cw1 = np.clip(w1[inside], 0.0, 1.0)
            cw2 = np.clip(w2[inside], 0.0, 1.0)
            ws = cw0 + cw1 + cw2
            cw0 /= ws
            cw1 /= ws
            cw2 /= ws
            p0 = verts[tri.vertices[0]].co
            p1 = verts[tri.vertices[1]].co
            p2 = verts[tri.vertices[2]].co
            px = cw0 * p0.x + cw1 * p1.x + cw2 * p2.x
            py = cw0 * p0.y + cw1 * p1.y + cw2 * p2.y
            pz = cw0 * p0.z + cw1 * p1.z + cw2 * p2.z
            sub_img[inside] = body_color(px, py, pz)
        else:
            sub_img[inside] = solid_colors[part]
        sub_cov[inside] = True

    dilate_margins(img, covered, iterations=16)

    im = bpy.data.images.get("nfs_cow_picture") or bpy.data.images.new("nfs_cow_picture", SIDE, SIDE, alpha=True)
    im.scale(SIDE, SIDE)
    im.pixels.foreach_set(img[::-1].ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()
    return im


def attach_material(cow, image):
    """Hook the baked texture up to the cow material on BakeUV for Blender previews."""
    mat = bpy.data.materials.get("nfs_cow_mat") or bpy.data.materials.new("nfs_cow_mat")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.85
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = image
    uv_node = nt.nodes.new("ShaderNodeUVMap")
    uv_node.uv_map = "BakeUV"
    nt.links.new(uv_node.outputs["UV"], tex.inputs["Vector"])
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])
    cow.data.materials.clear()
    cow.data.materials.append(mat)
    cow.data.uv_layers.active = cow.data.uv_layers["BakeUV"]


def pose(arm, yaw, pitch, tail_phase=None):
    """The neck turned about its foot and the tail chain swishing left and right."""
    pb = arm.pose.bones["Bone.003"]
    foot = pb.bone.head_local
    turn = Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(pitch, 4, "Y")
    pb.matrix = Matrix.Translation(foot) @ turn @ Matrix.Translation(-foot) @ pb.bone.matrix_local
    n_tail = len(TAIL_BONES)
    for i, name in enumerate(TAIL_BONES):
        tpb = arm.pose.bones[name]
        if tail_phase is None:
            tpb.matrix_basis = Matrix.Identity(4)
        else:
            t = i / (n_tail - 1)
            ang = math.radians(6.5 + 2.5 * t) * math.sin(TAIL_CYCLES * tail_phase - 0.22 * i)
            tpb.matrix_basis = Matrix.Rotation(ang, 4, "Z")
    bpy.context.view_layer.update()


def _ease(u, u0, u1, v0, v1):
    t = (u - u0) / (u1 - u0)
    s = 0.5 - 0.5 * math.cos(math.pi * t)
    return v0 + (v1 - v0) * s


def angles(k):
    """Look left -> tilt head down (~75% of cycle with gentle nod) -> look right -> repeat."""
    u = (k % FRAMES) / FRAMES
    if u < 0.07:
        yaw = _ease(u, 0.0, 0.07, YAW, YAW * 0.35)
        pitch = _ease(u, 0.0, 0.07, -UP, DOWN)
    elif u < 0.82:
        tau = (u - 0.07) / 0.75
        yaw = YAW * 0.35 * math.cos(math.pi * tau)
        pitch = DOWN + math.radians(4) * (0.5 - 0.5 * math.cos(2.0 * math.pi * tau))
    elif u < 0.89:
        yaw = _ease(u, 0.82, 0.89, -YAW * 0.35, -YAW)
        pitch = _ease(u, 0.82, 0.89, DOWN, -UP)
    else:
        yaw = _ease(u, 0.89, 1.0, -YAW, YAW)
        pitch = -UP
    return yaw, pitch, 2.0 * math.pi * k / FRAMES


def main():
    cow, arm = load()
    if arm.animation_data:
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()

    unwrap_bake_uv(cow)
    os.makedirs(OUT, exist_ok=True)
    png_path = os.path.join(OUT, "cow.png")
    im = bake_picture(cow, png_path)
    attach_material(cow, im)

    # The cycle as an action too, to see it in Blender.
    fps = bpy.context.scene.render.fps
    action = bpy.data.actions.get("Look") or bpy.data.actions.new("Look")
    arm.animation_data_create().action = action
    for k in range(FRAMES + 1):
        pose(arm, *angles(k))
        kf = 1 + round(k * SECONDS * fps / FRAMES)
        for name in ("Bone.003", *TAIL_BONES):
            pb = arm.pose.bones[name]
            pb.rotation_mode = "QUATERNION"
            pb.keyframe_insert("rotation_quaternion", frame=kf)
    arm.animation_data.action = None

    # The faces at rest (frame 0): corners, their BakeUV coords, their shade.
    pose(arm, *angles(0))
    deps = bpy.context.evaluated_depsgraph_get()
    ev = cow.evaluated_get(deps).to_mesh()
    ev.calc_loop_triangles()
    ev_uv = ev.uv_layers["BakeUV"].data
    corners = []          # (vertex index, u, v, shade)
    tris = []
    light = np.array([0.3, 0.5, 0.8])
    light /= np.linalg.norm(light)
    for t in ev.loop_triangles:
        n = np.array(t.normal)
        shade = 0.72 + 0.42 * max(0.0, float(n @ light)) - 0.1 * max(0.0, -n[2])
        ids = []
        for loop in t.loops:
            vi = ev.loops[loop].vertex_index
            uv = ev_uv[loop].uv
            u, v = float(uv.x), 1.0 - float(uv.y)
            ids.append(len(corners))
            corners.append((vi, u, v, shade))
        tris.append(ids)
    cow.evaluated_get(deps).to_mesh_clear()

    def unit(p):
        return (p.x / HALF, p.z / HEIGHT, -p.y / HALF)

    frames = []
    for k in range(FRAMES):
        pose(arm, *angles(k))
        deps = bpy.context.evaluated_depsgraph_get()
        m = cow.evaluated_get(deps).to_mesh()
        frames.append([unit(cow.matrix_world @ m.vertices[c[0]].co) for c in corners])
        cow.evaluated_get(deps).to_mesh_clear()
    pose(arm, 0.0, 0.0, None)

    lines = ["nfs3-model 1",
             "# Low Poly Cow by xTerryx (OpenGameArt, CC0), looking round and swishing tail: tools/make_cow.py"]
    for (vi, u, v, shade), p in zip(corners, frames[0]):
        lines.append("v %.4f %.4f %.4f %.4f %.4f %.3f" % (p[0], p[1], p[2], u, v, shade))
    for a, b, c in tris:
        lines.append("t %d %d %d 0" % (a, b, c))
    lines.append("anim %d %.3f" % (FRAMES, SECONDS))
    for k, f in enumerate(frames):
        lines.append("frame %d" % k)
        lines += ["p %.4f %.4f %.4f" % p for p in f]
    open(os.path.join(OUT, "cow.mesh"), "w").write("\n".join(lines) + "\n")
    print("cow.mesh: %d corners, %d triangles, %d frames over %.1f s" % (len(corners), len(tris), FRAMES, SECONDS))


if __name__ == "__main__" or __name__ == "make_cow_run":
    main()
