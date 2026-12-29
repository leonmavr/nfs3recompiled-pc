"""Optimize & convert the Meshy Musketeer Equestrian Statue to a lean NFS III NFM2 asset.

Target budget (zero extra Meshy credits!):
  - Mesh    : ~15,000 tris (buried pedestal underside removed, hero-protected collapse decimation
              on musketeer face/hat/plumes/sword/horse head, +8 textured footing skirt tris)
  - Texture : 1024x1024 RGBA (alpha=250), smartly repacked from Meshy's 2048x2048 colorized master
              (invisible bottom dropped, flat pedestal top down-weighted 0.55x, hero upper body
              & face/horse head up-weighted 1.28x, dedicated cracked limestone skirt patch, 6 px bleed)

Pipeline:
  1. python3 tools/export_musketeer_statue_nfm.py --textures-only
       -> writes tex_extract/master_2048.png (colorized verdigris bronze + beige rock + normal relief)
  2. /snap/blender/7928/blender --background .../musketeer_meshy.blend --python ... -- --decimate-extract
       -> deletes underside, hero-decimates to ~14,992 tris, bakes dual-scale BVH AO, writes decimated_15k.npz
  3. python3 tools/export_musketeer_statue_nfm.py --repack-export
       -> groups conformal UV islands, importance-weights & skyline-packs into 1024x1024 PNG, writes NFM2
  4. /snap/blender/7928/blender --background --factory-startup --python ... -- --verify-render
       -> reads actual exported NFM2 + 1024 PNG back and renders 4 sky-backdrop verification views
  5. python3 /home/leo/.agents/skills/nfs3-nfm2-asset/scripts/validate_nfm2.py assets/objects/musketeer_statue
"""

from __future__ import annotations

import math
import struct
import sys
from collections import deque
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "musketeer_statue"
MESHY_DIR = Path("/home/leo/.gemini/antigravity/scratch/musketeer_statue_meshy")
TEX_DIR = MESHY_DIR / "tex_extract"
SCRATCH_DIR = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)

Z_SPLIT = 0.976
MASTER_SIZE = 2048
ATLAS_SIZE = 1024
TARGET_TRIS = 14980  # +8 skirt tris + 12 interior pedestal core tris -> 15,000 tris total!


# ==============================================================================
# Shared Noise / Color / Dilation Helpers
# ==============================================================================
def _hash3(ix, iy, iz, seed=0):
    n = (ix * 374761393 + iy * 668265263 + iz * 2147483647 + seed * 1597334677) & 0xFFFFFFFF
    n = ((n ^ (n >> 13)) * 1274126177) & 0xFFFFFFFF
    return ((n ^ (n >> 16)) & 0xFFFFFF).astype(np.float32) / float(0xFFFFFF)


def _noise3d(x, y, z, scale: float, seed: int = 0) -> np.ndarray:
    sx, sy, sz = x * scale, y * scale, z * scale
    x0 = np.floor(sx).astype(np.int64)
    y0 = np.floor(sy).astype(np.int64)
    z0 = np.floor(sz).astype(np.int64)
    fx = sx - x0; fy = sy - y0; fz = sz - z0
    fx = fx * fx * (3.0 - 2.0 * fx)
    fy = fy * fy * (3.0 - 2.0 * fy)
    fz = fz * fz * (3.0 - 2.0 * fz)
    c000 = _hash3(x0, y0, z0, seed)
    c100 = _hash3(x0 + 1, y0, z0, seed)
    c010 = _hash3(x0, y0 + 1, z0, seed)
    c110 = _hash3(x0 + 1, y0 + 1, z0, seed)
    c001 = _hash3(x0, y0, z0 + 1, seed)
    c101 = _hash3(x0 + 1, y0, z0 + 1, seed)
    c011 = _hash3(x0, y0 + 1, z0 + 1, seed)
    c111 = _hash3(x0 + 1, y0 + 1, z0 + 1, seed)
    c00 = c000 * (1 - fx) + c100 * fx
    c10 = c010 * (1 - fx) + c110 * fx
    c01 = c001 * (1 - fx) + c101 * fx
    c11 = c011 * (1 - fx) + c111 * fx
    c0 = c00 * (1 - fy) + c10 * fy
    c1 = c01 * (1 - fy) + c11 * fy
    return c0 * (1 - fz) + c1 * fz


def _smoothstep(e0: float, e1: float, x: np.ndarray) -> np.ndarray:
    t = np.clip((x - e0) / max(1e-5, e1 - e0), 0.0, 1.0)
    return t * t * (3.0 - 2.0 * t)


def _dilate_colors(rgb: np.ndarray, mask: np.ndarray, iters: int = 6):
    out = rgb.copy()
    valid = mask.copy()
    for _ in range(iters):
        acc = np.zeros_like(out, dtype=np.float32)
        cnt = np.zeros(valid.shape, dtype=np.float32)
        for dy, dx in [(-1, 0), (1, 0), (0, -1), (0, 1), (-1, -1), (-1, 1), (1, -1), (1, 1)]:
            sv = np.roll(np.roll(valid, dy, axis=0), dx, axis=1)
            sc = np.roll(np.roll(out, dy, axis=0), dx, axis=1)
            if dy == -1: sv[-1, :] = False
            elif dy == 1: sv[0, :] = False
            if dx == -1: sv[:, -1] = False
            elif dx == 1: sv[:, 0] = False
            m = sv & (~valid)
            acc[m] += sc[m]
            cnt[m] += 1.0
        fill = cnt > 0
        if not fill.any():
            break
        out[fill] = acc[fill] / cnt[fill, None]
        valid[fill] = True
    return out


# ==============================================================================
# Step 1: --textures-only -> master_2048.png (colorized bronze + beige rock)
# ==============================================================================
def generate_master_texture():
    from PIL import Image, ImageDraw, ImageFilter

    TEX_DIR.mkdir(parents=True, exist_ok=True)
    albedo = np.array(Image.open(TEX_DIR / "albedo.png").convert("RGB"), dtype=np.float32)
    normal = np.array(Image.open(TEX_DIR / "normal.png").convert("RGB"), dtype=np.float32)
    data = np.load(TEX_DIR / "tri_uv_world.npz")
    tri_uvs = data["tri_uvs"]
    tri_centers = data["tri_centers"]

    im_valid = Image.new("L", (MASTER_SIZE, MASTER_SIZE), 0)
    im_bronze = Image.new("L", (MASTER_SIZE, MASTER_SIZE), 0)
    im_world = Image.new("RGB", (MASTER_SIZE, MASTER_SIZE), (128, 128, 0))
    d_valid = ImageDraw.Draw(im_valid)
    d_bronze = ImageDraw.Draw(im_bronze)
    d_world = ImageDraw.Draw(im_world)

    for i in range(len(tri_uvs)):
        pts = [(float(tri_uvs[i, k, 0]), float(tri_uvs[i, k, 1])) for k in range(3)]
        cx, cy, cz = float(tri_centers[i, 0]), float(tri_centers[i, 1]), float(tri_centers[i, 2])
        d_valid.polygon(pts, fill=255)
        d_bronze.polygon(pts, fill=255 if cz > Z_SPLIT else 0)
        qx = int(np.clip((cx + 0.75) / 1.50 * 255.0, 0, 255))
        qy = int(np.clip((cy + 1.45) / 2.90 * 255.0, 0, 255))
        qz = int(np.clip(cz / 3.70 * 255.0, 0, 255))
        d_world.polygon(pts, fill=(qx, qy, qz))

    valid_mask = np.array(im_valid) > 127
    bronze_mask = np.array(im_bronze) > 127

    def _masked_blur(scalar_map: np.ndarray, mask: np.ndarray, radius: int = 10) -> np.ndarray:
        num = np.array(
            Image.fromarray(np.clip(scalar_map * mask * 255.0, 0, 255).astype(np.uint8), "L").filter(
                ImageFilter.GaussianBlur(radius)
            ),
            dtype=np.float32,
        )
        den = np.array(
            Image.fromarray((mask.astype(np.uint8) * 255), "L").filter(ImageFilter.GaussianBlur(radius)),
            dtype=np.float32,
        )
        return np.where(den > 1.0, num / np.maximum(1.0, den), scalar_map)

    w_arr = np.array(im_world, dtype=np.float32) / 255.0
    wx = _masked_blur(w_arr[:, :, 0], valid_mask, 10) * 1.50 - 0.75
    wy = _masked_blur(w_arr[:, :, 1], valid_mask, 10) * 2.90 - 1.45
    wz = _masked_blur(w_arr[:, :, 2], valid_mask, 10) * 3.70

    n_vec = normal / 127.5 - 1.0
    relief = np.clip(0.92 + 0.16 * n_vec[:, :, 1] + 0.10 * n_vec[:, :, 0] + 0.08 * (n_vec[:, :, 2] - 1.0), 0.72, 1.18)

    gray = 0.299 * albedo[:, :, 0] + 0.587 * albedo[:, :, 1] + 0.114 * albedo[:, :, 2]
    med_b = float(np.median(gray[valid_mask & bronze_mask]))
    med_p = float(np.median(gray[valid_mask & (~bronze_mask)]))
    lum_b = np.clip(gray / max(10.0, med_b), 0.30, 1.42)
    lum_p = np.clip(gray / max(10.0, med_p), 0.28, 1.38)

    out_rgb = np.zeros_like(albedo, dtype=np.float32)
    if bronze_mask.any():
        bx, by, bz = wx[bronze_mask], wy[bronze_mask], wz[bronze_mask]
        n1 = _noise3d(bx, by, bz, 3.2, seed=11)
        n2 = _noise3d(bx, by, bz, 8.5, seed=23)
        n3 = _noise3d(bx, by, bz, 19.0, seed=37)
        streak = _noise3d(bx * 1.4, by * 1.4, bz * 0.28, 7.5, seed=53)
        comb = 0.42 * n1 + 0.32 * n2 + 0.12 * n3 + 0.14 * streak
        patina = _smoothstep(0.51, 0.67, comb)
        is_face = ((bz > 3.12) & (bz < 3.44) & (np.abs(bx) < 0.20) & (by < 0.10)).astype(np.float32)
        patina *= 1.0 - 0.58 * is_face
        weather_zone = _smoothstep(0.55, 0.85, streak) * 0.35
        patina = np.clip(patina + weather_zone * (1.0 - is_face * 0.8) * 0.42, 0.0, 0.92)
        pat_full = np.zeros(valid_mask.shape, dtype=np.float32)
        pat_full[bronze_mask] = patina
        patina = _masked_blur(pat_full, bronze_mask, radius=4)[bronze_mask]

        warm_hi = _smoothstep(0.62, 0.88, n1) * 0.5
        br_r = 104.0 + (n2 - 0.5) * 26.0 + warm_hi * 24.0
        br_g = 99.0 + (n2 - 0.5) * 24.0 + warm_hi * 19.0
        br_b = 88.0 + (n2 - 0.5) * 20.0 + warm_hi * 10.0

        vg_r = 94.0 + (n3 - 0.5) * 24.0
        vg_g = 146.0 + (n3 - 0.5) * 28.0
        vg_b = 130.0 + (n3 - 0.5) * 24.0

        cr = br_r * (1.0 - patina) + vg_r * patina
        cg = br_g * (1.0 - patina) + vg_g * patina
        cb = br_b * (1.0 - patina) + vg_b * patina

        mod = (lum_b[bronze_mask] ** 1.12) * relief[bronze_mask]
        out_rgb[bronze_mask, 0] = np.clip(cr * mod, 18, 224)
        out_rgb[bronze_mask, 1] = np.clip(cg * mod, 20, 232)
        out_rgb[bronze_mask, 2] = np.clip(cb * mod, 18, 220)

    ped_mask = valid_mask & (~bronze_mask)
    if ped_mask.any():
        px, py, pz = wx[ped_mask], wy[ped_mask], wz[ped_mask]
        pn = _noise3d(px, py, pz, 5.2, seed=71)
        runoff = _noise3d(px * 1.6, py * 1.6, pz * 0.30, 8.0, seed=83)
        pr = 200.0 + (pn - 0.5) * 18.0
        pg = 194.0 + (pn - 0.5) * 17.0
        pb = 180.0 + (pn - 0.5) * 15.0
        top_fade = _smoothstep(0.55, 0.96, pz)
        r_amt = top_fade * _smoothstep(0.45, 0.78, runoff) * 0.24
        pr = pr * (1.0 - r_amt) + 138.0 * r_amt
        pg = pg * (1.0 - r_amt) + 158.0 * r_amt
        pb = pb * (1.0 - r_amt) + 144.0 * r_amt
        pmod = (lum_p[ped_mask] ** 1.08) * relief[ped_mask]
        out_rgb[ped_mask, 0] = np.clip(pr * pmod, 32, 238)
        out_rgb[ped_mask, 1] = np.clip(pg * pmod, 30, 234)
        out_rgb[ped_mask, 2] = np.clip(pb * pmod, 26, 224)

    out_rgb = _dilate_colors(out_rgb, valid_mask, iters=6)
    master_p = TEX_DIR / "master_2048.png"
    Image.fromarray(np.clip(out_rgb, 0, 255).astype(np.uint8), "RGB").save(master_p)
    print(f"Saved master texture: {master_p} ({MASTER_SIZE}x{MASTER_SIZE})")


# ==============================================================================
# Step 2: --decimate-extract (headless Blender -> ~14,992 hero-protected tris)
# ==============================================================================
def _stratified_hemisphere_dirs(n_dirs: int = 12):
    dirs = []
    golden = math.pi * (3.0 - math.sqrt(5.0))
    for i in range(n_dirs):
        z = (i + 0.5) / n_dirs
        r = math.sqrt(max(0.0, 1.0 - z * z))
        theta = golden * i
        dirs.append((r * math.cos(theta), r * math.sin(theta), z))
    return dirs


def _compute_ao(pos_b, normal_b, bvh, dirs, max_dist: float) -> float:
    from mathutils import Vector

    n = normal_b.normalized()
    up = Vector((0.0, 0.0, 1.0)) if abs(n.z) < 0.92 else Vector((1.0, 0.0, 0.0))
    tx = up.cross(n).normalized()
    ty = n.cross(tx).normalized()
    origin = pos_b + n * 0.010
    occ = 0.0
    for dx, dy, dz in dirs:
        ray_dir = tx * dx + ty * dy + n * dz
        hit_loc, _hn, _hi, hit_dist = bvh.ray_cast(origin, ray_dir, max_dist)
        if hit_loc is not None:
            occ += 1.0 - (hit_dist / max_dist) * 0.65
    return max(0.0, min(1.0, 1.0 - occ / len(dirs)))


def decimate_and_extract():
    import bmesh
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    TEX_DIR.mkdir(parents=True, exist_ok=True)
    obj = bpy.data.objects["Mesh_0"]
    bpy.context.view_layer.objects.active = obj
    obj.select_set(True)

    # Apply world transform first
    bpy.ops.object.transform_apply(location=True, rotation=True, scale=True)

    # 1. Remove invisible buried bottom pedestal underside faces (frees tris & ~6% UV atlas!)
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    # Weld split vertices along UV seams BEFORE decimation so collapse never tears open hairline cracks!
    # (Blender preserves distinct loop UVs on the merged vertices automatically.)
    bmesh.ops.remove_doubles(bm, verts=bm.verts, dist=1e-4)
    bm.normal_update()
    drop_faces = [
        f for f in bm.faces
        if f.normal.z < -0.85 and (sum(v.co.z for v in f.verts) / len(f.verts)) < 0.025
    ]
    bmesh.ops.delete(bm, geom=drop_faces, context="FACES")
    bm.normal_update()
    bm.to_mesh(obj.data)
    bm.free()
    obj.data.update()
    cur_tris = sum(max(1, len(p.vertices) - 2) for p in obj.data.polygons)
    print(f"Welded UV seams & deleted {len(drop_faces)} buried bottom faces -> {cur_tris} tris remain")

    # 2. Protect hero regions (musketeer face/hat/plumes/sword/upper doublet + horse head)
    vg = obj.vertex_groups.new(name="HeroProtect")
    protect_ids = []
    for v in obj.data.vertices:
        p = v.co
        if (p.z > 2.52) or (p.y < -0.58 and p.z > 2.15):
            protect_ids.append(v.index)
    vg.add(protect_ids, 1.0, "REPLACE")
    print(f"Protected {len(protect_ids)}/{len(obj.data.vertices)} hero vertices")

    # 3. Collapse decimate cleanly to TARGET_TRIS (14,992 -> 15,000 total with +8 skirt tris!)
    ratio = max(0.20, min(1.0, TARGET_TRIS / float(cur_tris)))
    dec = obj.modifiers.new("Decimate15k", "DECIMATE")
    dec.decimate_type = "COLLAPSE"
    dec.ratio = ratio
    dec.use_collapse_triangulate = True
    dec.vertex_group = "HeroProtect"
    dec.invert_vertex_group = True
    dec.vertex_group_factor = 0.65
    bpy.ops.object.modifier_apply(modifier=dec.name)

    # Check actual triangle count and trim if slightly over
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.normal_update()
    actual_tris = len(bm.faces)
    print(f"After HeroProtect decimate (ratio={ratio:.4f}): {actual_tris} tris, {len(bm.verts)} verts")
    if actual_tris > TARGET_TRIS + 300:
        bm.to_mesh(obj.data)
        bm.free()
        obj.data.update()
        dec2 = obj.modifiers.new("DecimateTrim", "DECIMATE")
        dec2.decimate_type = "COLLAPSE"
        dec2.ratio = max(0.5, TARGET_TRIS / float(actual_tris))
        dec2.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=dec2.name)
        bm = bmesh.new()
        bm.from_mesh(obj.data)
        bmesh.ops.triangulate(bm, faces=bm.faces)
        bm.normal_update()
        print(f"After trim pass: {len(bm.faces)} tris, {len(bm.verts)} verts")

    # Drop zero-area degenerate triangles
    deg = [f for f in bm.faces if 0.5 * (f.verts[1].co - f.verts[0].co).cross(f.verts[2].co - f.verts[0].co).length <= 1e-6]
    if deg:
        bmesh.ops.delete(bm, geom=deg, context="FACES")
        bm.verts.ensure_lookup_table()
        bm.normal_update()
        print(f"Dropped {len(deg)} degenerate tris")

    # Save decimated blend for reference
    bm.to_mesh(obj.data)
    obj.data.update()
    bpy.ops.wm.save_as_mainfile(filepath=str(MESHY_DIR / "musketeer_15k.blend"))

    # Bake dual-scale BVH AO on decimated vertices
    bvh = BVHTree.FromBMesh(bm)
    hemi_dirs = _stratified_hemisphere_dirs(12)
    bm.verts.ensure_lookup_table()
    verts_arr = np.array([[v.co.x, v.co.y, v.co.z] for v in bm.verts], dtype=np.float32)
    norms_arr = np.array([[v.normal.x, v.normal.y, v.normal.z] for v in bm.verts], dtype=np.float32)
    ao_arr = np.zeros(len(bm.verts), dtype=np.float32)
    for i, v in enumerate(bm.verts):
        vn = v.normal if v.normal.length > 1e-4 else Vector((0.0, 0.0, 1.0))
        if v.co.z > Z_SPLIT:
            ao_m = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.09)
            ao_b = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.45)
            ao_arr[i] = 0.48 * ao_m + 0.52 * ao_b
        else:
            ao_arr[i] = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.36)

    uv_layer = bm.loops.layers.uv.active
    tris_arr = []
    tri_uvs_arr = []  # Blender bottom-up UV (0..1)
    tri_norms_arr = []
    for f in bm.faces:
        if len(f.verts) != 3:
            continue
        tris_arr.append([l.vert.index for l in f.loops])
        tri_uvs_arr.append([[l[uv_layer].uv.x, l[uv_layer].uv.y] for l in f.loops])
        tri_norms_arr.append([f.normal.x, f.normal.y, f.normal.z])

    bot_pts = verts_arr[verts_arr[:, 2] < 0.04]
    bot_bounds = np.array([
        bot_pts[:, 0].min() + 0.004,
        bot_pts[:, 0].max() - 0.004,
        bot_pts[:, 1].min() + 0.004,
        bot_pts[:, 1].max() - 0.004,
    ], dtype=np.float32)

    bm.free()
    out_npz = TEX_DIR / "decimated_15k.npz"
    np.savez_compressed(
        out_npz,
        verts=verts_arr,
        normals=norms_arr,
        v_ao=ao_arr,
        tris=np.array(tris_arr, dtype=np.int32),
        tri_uvs=np.array(tri_uvs_arr, dtype=np.float32),
        tri_normals=np.array(tri_norms_arr, dtype=np.float32),
        bot_bounds=bot_bounds,
    )
    print(f"Saved decimated data: {out_npz} (V={len(verts_arr)}, T={len(tris_arr)})")


# ==============================================================================
# Step 3: --repack-export (smart UV island repack -> 1024x1024 PNG + NFM2)
# ==============================================================================
def _b_to_nfm(v):
    return (float(v[0]), float(v[2]), float(-v[1]))


def _shelf_pack(rects, bin_size: int, pad: int = 3):
    """rects: list of (idx, w, h) sorted tallest-first. Returns placements dict or None."""
    placements = {}
    x = pad
    y = pad
    row_h = 0
    for idx, w, h in rects:
        if w + 2 * pad > bin_size or h + 2 * pad > bin_size:
            return None
        if x + w + pad > bin_size:
            x = pad
            y += row_h + pad
            row_h = 0
        if y + h + pad > bin_size:
            return None
        placements[idx] = (x, y, w, h)
        x += w + pad
        if h > row_h:
            row_h = h
    return placements


def repack_and_export():
    from PIL import Image, ImageDraw

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = Image.open(TEX_DIR / "master_2048.png").convert("RGB")
    d = np.load(TEX_DIR / "decimated_15k.npz")
    verts = d["verts"]
    norms = d["normals"]
    v_ao = d["v_ao"]
    tris = d["tris"]
    tri_uvs = d["tri_uvs"]          # (T, 3, 2) Blender UV bottom-up
    tri_norms = d["tri_normals"]
    sx0, sx1, sy0, sy1 = [float(x) for x in d["bot_bounds"]]

    n_t = len(tris)
    # 1. Group triangles into connected conformal UV islands via shared (vert_idx, q_u, q_v)
    key_to_tris = {}
    for ti in range(n_t):
        for k in range(3):
            vi = int(tris[ti, k])
            u, v = float(tri_uvs[ti, k, 0]), float(tri_uvs[ti, k, 1])
            key = (vi, int(round(u * 4096)), int(round(v * 4096)))
            key_to_tris.setdefault(key, []).append(ti)

    visited = np.zeros(n_t, dtype=bool)
    islands = []  # list of list[tri_idx]
    for ti in range(n_t):
        if visited[ti]:
            continue
        comp = []
        q = deque([ti])
        visited[ti] = True
        while q:
            cur = q.popleft()
            comp.append(cur)
            for k in range(3):
                vi = int(tris[cur, k])
                u, v = float(tri_uvs[cur, k, 0]), float(tri_uvs[cur, k, 1])
                key = (vi, int(round(u * 4096)), int(round(v * 4096)))
                for nb in key_to_tris[key]:
                    if not visited[nb]:
                        visited[nb] = True
                        q.append(nb)
        islands.append(comp)
    print(f"Found {len(islands)} connected UV islands across {n_t} tris")

    # 2. Compute source pixel bboxes & importance weights
    isl_meta = []
    for comp in islands:
        arr_uv = tri_uvs[comp].reshape(-1, 2)
        px_u = arr_uv[:, 0] * (MASTER_SIZE - 1)
        px_v = (1.0 - arr_uv[:, 1]) * (MASTER_SIZE - 1)
        x0 = max(0, int(math.floor(px_u.min())) - 2)
        y0 = max(0, int(math.floor(px_v.min())) - 2)
        x1 = min(MASTER_SIZE, int(math.ceil(px_u.max())) + 3)
        y1 = min(MASTER_SIZE, int(math.ceil(px_v.max())) + 3)
        sw, sh = max(2, x1 - x0), max(2, y1 - y0)

        t_verts = verts[tris[comp]].reshape(-1, 3)
        mz = float(t_verts[:, 2].mean())
        my = float(t_verts[:, 1].mean())
        mnz = float(tri_norms[comp, 2].mean())

        if (mz > 2.45) or (my < -0.58 and mz > 2.15):
            wt = 1.28  # Hero musketeer face/hat/plumes/sword/horse head
        elif 0.88 <= mz <= 0.99 and mnz > 0.65:
            wt = 0.55  # Flat pedestal top slab
        else:
            wt = 1.00  # Visible pedestal panels & horse body/legs

        isl_meta.append({
            "comp": comp,
            "x0": x0, "y0": y0, "x1": x1, "y1": y1,
            "sw": sw, "sh": sh,
            "wt": wt,
        })

    # Add dedicated crisp cracked weathered limestone skirt strip (240x64 px, stitched from real
    # visible lower-plinth & block stonework on master_2048.png — zero smooth underside!).
    skirt_idx = len(isl_meta)
    skirt_w_px, skirt_h_px = 240, 64

    # 3. Binary search max uniform packing scale into ATLAS_SIZE (1024x1024)
    PAD = 3
    def try_pack(scale: float):
        rects = []
        for idx, m in enumerate(isl_meta):
            dw = max(4, int(round(m["sw"] * m["wt"] * scale)))
            dh = max(4, int(round(m["sh"] * m["wt"] * scale)))
            rects.append((idx, dw, dh))
        # Reserve full crisp 240x64 texel density for the footing skirt so it matches the plinth 1:1!
        rects.append((skirt_idx, skirt_w_px, skirt_h_px))
        rects.sort(key=lambda r: (r[2], r[1]), reverse=True)
        return _shelf_pack(rects, ATLAS_SIZE, pad=PAD)

    lo, hi = 0.10, 0.85
    best_pack = None
    best_s = lo
    for _ in range(18):
        mid = 0.5 * (lo + hi)
        p = try_pack(mid)
        if p is not None:
            best_pack = p
            best_s = mid
            lo = mid
        else:
            hi = mid
    assert best_pack is not None, "Failed to pack islands into 1024x1024"
    used_area = sum(w * h for (_, _, w, h) in best_pack.values())
    print(f"Packed {len(isl_meta)} islands + skirt patch into {ATLAS_SIZE}x{ATLAS_SIZE} (scale={best_s:.4f}, fill={used_area/(ATLAS_SIZE*ATLAS_SIZE)*100:.1f}%)")

    # 4. Composite repacked islands onto 1024x1024 canvas & remap UVs
    atlas_rgb = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 3), dtype=np.uint8)
    atlas_valid = np.zeros((ATLAS_SIZE, ATLAS_SIZE), dtype=bool)
    master_arr = np.array(master, dtype=np.uint8)

    new_tri_uvs = np.zeros_like(tri_uvs, dtype=np.float32)  # stored as NFM2 top-down [0..1]
    for idx, m in enumerate(isl_meta):
        dx, dy, dw, dh = best_pack[idx]
        x0, y0, x1, y1 = m["x0"], m["y0"], m["x1"], m["y1"]
        sw, sh = x1 - x0, y1 - y0

        # Exact raster mask for this island's triangles inside its source bbox
        im_m = Image.new("L", (sw, sh), 0)
        dm = ImageDraw.Draw(im_m)
        for ti in m["comp"]:
            pts = [
                (float(tri_uvs[ti, k, 0] * (MASTER_SIZE - 1) - x0),
                 float((1.0 - tri_uvs[ti, k, 1]) * (MASTER_SIZE - 1) - y0))
                for k in range(3)
            ]
            dm.polygon(pts, fill=255)
        # Small 1px dilate in source mask for clean anti-aliased LANCZOS edges
        from PIL import ImageFilter
        im_m = im_m.filter(ImageFilter.MaxFilter(3))

        crop_rgb = Image.fromarray(master_arr[y0:y1, x0:x1], "RGB").resize((dw, dh), Image.Resampling.LANCZOS)
        crop_msk = np.array(im_m.resize((dw, dh), Image.Resampling.NEAREST)) > 127
        crop_arr = np.array(crop_rgb, dtype=np.uint8)

        dest_slice = atlas_rgb[dy : dy + dh, dx : dx + dw]
        dest_val = atlas_valid[dy : dy + dh, dx : dx + dw]
        dest_slice[crop_msk] = crop_arr[crop_msk]
        dest_val[crop_msk] = True

        # Linearly remap UVs from [x0..x1] x [y0..y1] -> [dx..dx+dw] x [dy..dy+dh]
        for ti in m["comp"]:
            for k in range(3):
                src_px = float(tri_uvs[ti, k, 0] * (MASTER_SIZE - 1))
                src_py = float((1.0 - tri_uvs[ti, k, 1]) * (MASTER_SIZE - 1))
                nu = (dx + (src_px - x0) / max(1.0, sw) * dw) / ATLAS_SIZE
                nv = (dy + (src_py - y0) / max(1.0, sh) * dh) / ATLAS_SIZE
                new_tri_uvs[ti, k, 0] = max(0.002, min(0.998, nu))
                new_tri_uvs[ti, k, 1] = max(0.002, min(0.998, nv))

    # Build crisp 240x64 cracked limestone ashlar strip from REAL visible lower-plinth stonework
    sdx, sdy, sdw, sdh = best_pack[skirt_idx]
    blk_a = Image.fromarray(master_arr[198:284, 1412:1598], "RGB").resize((120, sdh), Image.Resampling.LANCZOS)
    blk_b = Image.fromarray(master_arr[148:200, 764:1018], "RGB").resize((120, sdh), Image.Resampling.LANCZOS)
    skirt_img = Image.new("RGB", (sdw, sdh))
    skirt_img.paste(blk_a, (0, 0))
    skirt_img.paste(blk_b, (sdw - 120, 0))
    # Slight tone match to lower plinth shaded stone (~0.84x brightness to match base shadow band)
    sk_arr = np.clip(np.array(skirt_img, dtype=np.float32) * 0.86, 0, 255).astype(np.uint8)
    atlas_rgb[sdy : sdy + sdh, sdx : sdx + sdw] = sk_arr
    atlas_valid[sdy : sdy + sdh, sdx : sdx + sdw] = True

    # Dilate edges 5 passes for clean mipmaps / bilinear filtering
    dilated = _dilate_colors(atlas_rgb.astype(np.float32), atlas_valid, iters=5)
    rgba = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    rgba[:, :, :3] = np.clip(dilated, 0, 255).astype(np.uint8)
    rgba[:, :, 3] = 250  # Avoid NFS III alpha > 0.99 rusty grain blotch!

    out_png = OUT_DIR / "musketeer_statue.png"
    Image.fromarray(rgba, "RGBA").save(out_png, optimize=True, compress_level=9)
    print(f"Saved repacked atlas: {out_png} ({ATLAS_SIZE}x{ATLAS_SIZE}, {out_png.stat().st_size} bytes, alpha=250)")

    # 5. Build NFM2 binary mesh with dual-scale BVH AO + sun + subtle metallic specular
    view_vec = np.array([-0.55, 0.25, 0.80], dtype=np.float64)
    view_vec /= np.linalg.norm(view_vec)
    half_vec = SUN_WORLD + view_vec
    half_vec /= np.linalg.norm(half_vec)

    verts_out = []
    tris_out = []
    near_out = []
    v_map = {}

    def get_vid(vx, vy, vz, vu, vv, vs):
        key = (round(vx, 4), round(vy, 4), round(vz, 4), round(vu, 4), round(vv, 4), round(vs, 3))
        idx = v_map.get(key)
        if idx is None:
            idx = len(verts_out)
            v_map[key] = idx
            verts_out.append((vx, vy, vz, vu, vv, vs))
        return idx

    for ti in range(n_t):
        tri_ids = []
        for k in range(3):
            vi = int(tris[ti, k])
            p = verts[vi]
            vn = norms[vi]
            n_nfm = np.array(_b_to_nfm(vn), dtype=np.float64)
            nl = np.linalg.norm(n_nfm)
            n_nfm = n_nfm / nl if nl > 1e-6 else np.array([0.0, 1.0, 0.0])

            ndotl = max(0.0, float(np.dot(n_nfm, SUN_WORLD)))
            hemi = 0.5 + 0.5 * float(n_nfm[1])
            ao = float(v_ao[vi])
            if p[2] > Z_SPLIT:
                spec = max(0.0, float(np.dot(n_nfm, half_vec))) ** 16.0 * 0.16
                shade = (0.48 + 0.44 * ndotl + 0.12 * hemi + spec) * (0.46 + 0.58 * ao)
                shade = float(np.clip(shade, 0.30, 1.15))
            else:
                shade = (0.56 + 0.34 * ndotl + 0.12 * hemi) * (0.54 + 0.50 * ao)
                if p[2] < 0.10:
                    shade *= 0.88 + 0.12 * max(0.0, float(p[2]) / 0.10)
                shade = float(np.clip(shade, 0.38, 1.06))

            px, py, pz = _b_to_nfm(p)
            u, v_nfm = float(new_tri_uvs[ti, k, 0]), float(new_tri_uvs[ti, k, 1])
            tri_ids.append(get_vid(px, py, pz, u, v_nfm, shade))
        tris_out.append((tri_ids[0], tri_ids[1], tri_ids[2]))
        near_out.append(0)

    # Append 4 textured -0.350 m subterranean footing skirt walls (+8 tris) mapped proportionally
    # across the crisp 240x64 cracked limestone strip so texel scale matches all 4 sides identically!
    corners_b = [(sx0, sy0), (sx1, sy0), (sx1, sy1), (sx0, sy1)]
    wall_normals_b = [(0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0)]
    su0 = (sdx + 2.0) / ATLAS_SIZE
    su1 = (sdx + sdw - 2.0) / ATLAS_SIZE
    sv0 = (sdy + 2.0) / ATLAS_SIZE
    sv1 = (sdy + sdh - 2.0) / ATLAS_SIZE
    max_len = max(
        math.hypot(corners_b[(i + 1) % 4][0] - corners_b[i][0], corners_b[(i + 1) % 4][1] - corners_b[i][1])
        for i in range(4)
    )
    for i in range(4):
        ax, ay = corners_b[i]
        bx, by = corners_b[(i + 1) % 4]
        w_len = math.hypot(bx - ax, by - ay)
        u_frac = min(1.0, w_len / max_len)
        u_start = su0 + (su1 - su0) * (0.5 * (1.0 - u_frac))
        u_end = u_start + (su1 - su0) * u_frac
        if i % 2 == 1:
            u_start, u_end = u_end, u_start
        n_nfm = np.array(_b_to_nfm(wall_normals_b[i]), dtype=np.float64)
        ndotl = max(0.0, float(np.dot(n_nfm, SUN_WORLD)))
        sh_top = float(np.clip((0.56 + 0.34 * ndotl + 0.12 * 0.5) * 0.90, 0.40, 1.02))
        sh_bot = float(np.clip(sh_top * 0.86, 0.34, 0.92))
        v0 = get_vid(*_b_to_nfm((ax, ay, -0.350)), u_start, sv1, sh_bot)
        v1 = get_vid(*_b_to_nfm((bx, by, -0.350)), u_end, sv1, sh_bot)
        v2 = get_vid(*_b_to_nfm((bx, by, +0.025)), u_end, sv0, sh_top)
        v3 = get_vid(*_b_to_nfm((ax, ay, +0.025)), u_start, sv0, sh_top)
        tris_out.append((v0, v1, v2))
        tris_out.append((v0, v2, v3))
        near_out.extend([0, 0])

    # Append 12-tri solid recessed stone core box WELL inside the recessed pedestal panels (ZERO poke-through!)
    cx0, cx1 = sx0 + 0.24, sx1 - 0.24
    cy0, cy1 = sy0 + 0.28, sy1 - 0.28
    cz0, cz1 = -0.02, 0.72
    c_pts = [
        (cx0, cy0, cz0), (cx1, cy0, cz0), (cx1, cy1, cz0), (cx0, cy1, cz0),
        (cx0, cy0, cz1), (cx1, cy0, cz1), (cx1, cy1, cz1), (cx0, cy1, cz1),
    ]
    c_ids = [get_vid(*_b_to_nfm(p), 0.5 * (su0 + su1), 0.5 * (sv0 + sv1), 0.42) for p in c_pts]
    for a, b, c, d in [
        (0, 1, 5, 4), (1, 2, 6, 5), (2, 3, 7, 6),
        (3, 0, 4, 7), (4, 5, 6, 7), (3, 2, 1, 0),
    ]:
        tris_out.append((c_ids[a], c_ids[b], c_ids[c]))
        tris_out.append((c_ids[a], c_ids[c], c_ids[d]))
        near_out.extend([0, 0])

    corners_arr = np.array(verts_out, dtype=np.float32)
    tris_arr = np.array(tris_out, dtype=np.uint32)
    near_arr = np.array(near_out, dtype=np.uint8)

    out_nfm = OUT_DIR / "musketeer_statue.nfm"
    write_model(
        out_nfm,
        corners_arr,
        tris_arr,
        ["musketeer_statue.png", ""],
        land=0,
        near=near_arr,
    )
    print(
        f"Exported {out_nfm}: {len(corners_arr)} verts, {len(tris_arr)} tris, "
        f"tall={corners_arr[:, 1].max():.4f} m, min_y={corners_arr[:, 1].min():.4f} m, "
        f"size={out_nfm.stat().st_size} bytes"
    )


# ==============================================================================
# Step 4: --verify-render (headless Blender reads actual exported NFM2 + 1024 PNG)
# ==============================================================================
def _read_nfm2(path: Path):
    data = path.read_bytes()
    assert data[:4] == b"NFM2", "Bad magic"
    land, n_v, n_t, n_f = struct.unpack_from("<4I", data, 4)
    off = 128
    verts = np.frombuffer(data, dtype="<f4", count=n_v * 6, offset=off).reshape(n_v, 6).copy()
    off += n_v * 24
    tris = np.frombuffer(data, dtype="<u4", count=n_t * 3, offset=off).reshape(n_t, 3).copy()
    return verts, tris


def verify_render():
    import bpy
    from mathutils import Vector

    nfm_path = OUT_DIR / "musketeer_statue.nfm"
    png_path = OUT_DIR / "musketeer_statue.png"
    SCRATCH_DIR.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)

    verts, tris = _read_nfm2(nfm_path)
    b_verts = [(float(v[0]), float(-v[2]), float(v[1])) for v in verts]
    b_faces = [(int(t[0]), int(t[1]), int(t[2])) for t in tris]

    me = bpy.data.meshes.new("NFM_BinaryVerify")
    me.from_pydata(b_verts, [], b_faces)
    uv_layer = me.uv_layers.new(name="UVMap")
    col_layer = me.color_attributes.new(name="Shade", type="BYTE_COLOR", domain="CORNER")
    for poly in me.polygons:
        poly.use_smooth = True
        for li in poly.loop_indices:
            vi = me.loops[li].vertex_index
            u, v_nfm, sh = float(verts[vi, 3]), float(verts[vi, 4]), float(verts[vi, 5])
            uv_layer.data[li].uv = (u, 1.0 - v_nfm)
            c = max(0.0, min(1.0, sh / 1.15))
            col_layer.data[li].color = (c, c, c, 1.0)
    me.update()

    obj = bpy.data.objects.new("NFM_BinaryVerify", me)
    bpy.context.scene.collection.objects.link(obj)

    mat = bpy.data.materials.new("NFM_Unlit")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    emit = nt.nodes.new("ShaderNodeEmission")
    emit.inputs["Strength"].default_value = 1.18
    tex = nt.nodes.new("ShaderNodeTexImage")
    tex.image = bpy.data.images.load(str(png_path))
    tex.extension = "EXTEND"
    attr = nt.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = "Shade"
    mix = nt.nodes.new("ShaderNodeMix")
    mix.data_type = "RGBA"
    mix.blend_type = "MULTIPLY"
    mix.inputs["Factor"].default_value = 1.0
    nt.links.new(tex.outputs["Color"], mix.inputs["A"])
    nt.links.new(attr.outputs["Color"], mix.inputs["B"])
    nt.links.new(mix.outputs["Result"], emit.inputs["Color"])
    nt.links.new(emit.outputs["Emission"], out.inputs["Surface"])
    obj.data.materials.append(mat)

    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.resolution_x = 900
    scene.render.resolution_y = 900
    scene.render.image_settings.file_format = "PNG"
    scene.view_settings.view_transform = "Standard"

    def s2l(c):
        return ((c / 255.0 + 0.055) / 1.055) ** 2.4

    world = bpy.data.worlds.new("SkyWorld")
    scene.world = world
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (s2l(75), s2l(165), s2l(235), 1.0)
        bg.inputs["Strength"].default_value = 1.0

    cd = bpy.data.cameras.new("Cam")
    co = bpy.data.objects.new("Cam", cd)
    scene.collection.objects.link(co)
    scene.camera = co

    def aim(loc, tgt, lens=42.0):
        co.location = Vector(loc)
        cd.lens = lens
        co.rotation_euler = (Vector(tgt) - co.location).to_track_quat("-Z", "Y").to_euler()

    for tag, loc, tgt, lens in [
        ("front_r", (-3.9, -4.7, 2.00), (0.0, 0.0, 1.80), 42.0),
        ("front_l", (+3.9, -4.7, 2.00), (0.0, 0.0, 1.80), 42.0),
        ("rear_r",  (-3.9, +4.7, 2.15), (0.0, 0.0, 1.80), 42.0),
        ("closeup", (-1.9, -2.3, 2.82), (0.0, -0.05, 2.75), 50.0),
    ]:
        aim(loc, tgt, lens)
        scene.render.filepath = str(SCRATCH_DIR / f"_musketeer_nfm_{tag}.png")
        bpy.ops.render.render(write_still=True)
    print("Rendered NFM2 15k/1024 binary sky-backdrop verification panels.")


def save_2048_png():
    from PIL import Image

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    master = Image.open(TEX_DIR / "master_2048.png").convert("RGB")
    arr = np.array(master, dtype=np.uint8)
    rgba = np.zeros((arr.shape[0], arr.shape[1], 4), dtype=np.uint8)
    rgba[:, :, :3] = arr
    rgba[:, :, 3] = 250  # Avoid NFS III alpha > 0.99 rusty grain blotch!
    out_png = OUT_DIR / "musketeer_statue.png"
    Image.fromarray(rgba, "RGBA").save(out_png, optimize=True, compress_level=9)
    print(f"Saved 2048x2048 atlas: {out_png} ({out_png.stat().st_size} bytes, alpha=250)")


def export_2048():
    import bmesh
    import bpy
    from mathutils import Vector
    from mathutils.bvhtree import BVHTree

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    obj = bpy.data.objects["Mesh_0"]
    depsgraph = bpy.context.evaluated_depsgraph_get()
    eval_obj = obj.evaluated_get(depsgraph)
    me = eval_obj.to_mesh()

    bm = bmesh.new()
    bm.from_mesh(me)
    bmesh.ops.transform(bm, matrix=obj.matrix_world, verts=bm.verts)
    bmesh.ops.triangulate(bm, faces=bm.faces)
    bm.normal_update()
    uv_layer = bm.loops.layers.uv.active
    bvh = BVHTree.FromBMesh(bm)

    hemi_dirs = _stratified_hemisphere_dirs(12)
    bm.verts.ensure_lookup_table()
    v_ao = {}
    for v in bm.verts:
        vn = v.normal if v.normal.length > 1e-4 else Vector((0.0, 0.0, 1.0))
        if v.co.z > Z_SPLIT:
            ao_m = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.09)
            ao_b = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.45)
            v_ao[v.index] = 0.48 * ao_m + 0.52 * ao_b
        else:
            v_ao[v.index] = _compute_ao(v.co, vn, bvh, hemi_dirs, 0.36)

    view_vec = np.array([-0.55, 0.25, 0.80], dtype=np.float64)
    view_vec /= np.linalg.norm(view_vec)
    half_vec = SUN_WORLD + view_vec
    half_vec /= np.linalg.norm(half_vec)

    verts_out = []
    tris_out = []
    near_out = []
    v_map = {}

    def get_vid(vx, vy, vz, vu, vv, vs):
        key = (round(vx, 4), round(vy, 4), round(vz, 4), round(vu, 5), round(vv, 5), round(vs, 3))
        idx = v_map.get(key)
        if idx is None:
            idx = len(verts_out)
            v_map[key] = idx
            verts_out.append((vx, vy, vz, vu, vv, vs))
        return idx

    dropped_deg = 0
    for f in bm.faces:
        if len(f.verts) != 3:
            continue
        p0, p1, p2 = f.verts[0].co, f.verts[1].co, f.verts[2].co
        if 0.5 * (p1 - p0).cross(p2 - p0).length <= 1e-6:
            dropped_deg += 1
            continue
        idx_tri = []
        for l in f.loops:
            v = l.vert
            p = v.co
            vn = v.normal if v.normal.length > 1e-4 else f.normal
            uv = l[uv_layer].uv
            u = float(max(0.0002, min(0.9998, uv.x)))
            v_nfm = float(max(0.0002, min(0.9998, 1.0 - uv.y)))

            n_nfm = np.array(_b_to_nfm(vn), dtype=np.float64)
            nl = np.linalg.norm(n_nfm)
            n_nfm = n_nfm / nl if nl > 1e-6 else np.array([0.0, 1.0, 0.0])

            ndotl = max(0.0, float(np.dot(n_nfm, SUN_WORLD)))
            hemi = 0.5 + 0.5 * float(n_nfm[1])
            ao = v_ao[v.index]
            if p.z > Z_SPLIT:
                spec = max(0.0, float(np.dot(n_nfm, half_vec))) ** 16.0 * 0.16
                shade = (0.48 + 0.44 * ndotl + 0.12 * hemi + spec) * (0.46 + 0.58 * ao)
                shade = float(np.clip(shade, 0.30, 1.15))
            else:
                shade = (0.56 + 0.34 * ndotl + 0.12 * hemi) * (0.54 + 0.50 * ao)
                if p.z < 0.10:
                    shade *= 0.88 + 0.12 * max(0.0, float(p.z) / 0.10)
                shade = float(np.clip(shade, 0.38, 1.06))

            px, py, pz = _b_to_nfm(p)
            idx_tri.append(get_vid(px, py, pz, u, v_nfm, shade))
        tris_out.append((idx_tri[0], idx_tri[1], idx_tri[2]))
        near_out.append(0)

    # Add 4 textured -0.350..+0.015 m subterranean footing skirt walls (+8 tris) mapped directly onto
    # the crisp cracked weathered limestone block (up_right_blk) inside master_2048.png!
    bot_pts = [v.co for v in bm.verts if v.co.z < 0.03]
    sx0, sx1 = min(p.x for p in bot_pts) + 0.004, max(p.x for p in bot_pts) - 0.004
    sy0, sy1 = min(p.y for p in bot_pts) + 0.004, max(p.y for p in bot_pts) - 0.004
    corners_b = [(sx0, sy0), (sx1, sy0), (sx1, sy1), (sx0, sy1)]
    wall_normals_b = [(0.0, -1.0, 0.0), (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (-1.0, 0.0, 0.0)]
    su0, su1 = 1416.0 / MASTER_SIZE, 1594.0 / MASTER_SIZE
    sv0, sv1 = 202.0 / MASTER_SIZE, 280.0 / MASTER_SIZE
    max_len = max(
        math.hypot(corners_b[(i + 1) % 4][0] - corners_b[i][0], corners_b[(i + 1) % 4][1] - corners_b[i][1])
        for i in range(4)
    )
    for i in range(4):
        ax, ay = corners_b[i]
        bx, by = corners_b[(i + 1) % 4]
        w_len = math.hypot(bx - ax, by - ay)
        u_frac = min(1.0, w_len / max_len)
        u_start = su0 + (su1 - su0) * (0.5 * (1.0 - u_frac))
        u_end = u_start + (su1 - su0) * u_frac
        if i % 2 == 1:
            u_start, u_end = u_end, u_start
        n_nfm = np.array(_b_to_nfm(wall_normals_b[i]), dtype=np.float64)
        ndotl = max(0.0, float(np.dot(n_nfm, SUN_WORLD)))
        sh_top = float(np.clip((0.56 + 0.34 * ndotl + 0.12 * 0.5) * 0.88, 0.38, 1.02))
        sh_bot = float(np.clip(sh_top * 0.85, 0.32, 0.90))
        v0 = get_vid(*_b_to_nfm((ax, ay, -0.350)), u_start, sv1, sh_bot)
        v1 = get_vid(*_b_to_nfm((bx, by, -0.350)), u_end, sv1, sh_bot)
        v2 = get_vid(*_b_to_nfm((bx, by, +0.015)), u_end, sv0, sh_top)
        v3 = get_vid(*_b_to_nfm((ax, ay, +0.015)), u_start, sv0, sh_top)
        tris_out.append((v0, v1, v2))
        tris_out.append((v0, v2, v3))
        near_out.extend([0, 0])

    bm.free()
    eval_obj.to_mesh_clear()

    corners_arr = np.array(verts_out, dtype=np.float32)
    tris_arr = np.array(tris_out, dtype=np.uint32)
    near_arr = np.array(near_out, dtype=np.uint8)
    out_nfm = OUT_DIR / "musketeer_statue.nfm"
    write_model(out_nfm, corners_arr, tris_arr, ["musketeer_statue.png", ""], land=0, near=near_arr)
    print(
        f"Exported 2048/30k {out_nfm}: {len(corners_arr)} verts, {len(tris_arr)} tris "
        f"({dropped_deg} deg dropped, +8 skirt tris), tall={corners_arr[:, 1].max():.4f} m, "
        f"min_y={corners_arr[:, 1].min():.4f} m, size={out_nfm.stat().st_size} bytes"
    )


def main():
    args = sys.argv[sys.argv.index("--") + 1 :] if "--" in sys.argv else sys.argv[1:]
    if "--textures-only" in args:
        generate_master_texture()
    elif "--decimate-extract" in args:
        decimate_and_extract()
    elif "--repack-export" in args:
        repack_and_export()
    elif "--save-2048-png" in args:
        save_2048_png()
    elif "--export-2048" in args:
        export_2048()
    elif "--verify-render" in args:
        verify_render()
    else:
        print("Specify --textures-only, --decimate-extract, --repack-export, --save-2048-png, --export-2048, or --verify-render")
        sys.exit(2)


if __name__ == "__main__":
    main()
