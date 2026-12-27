"""Assemble, atlas-pack, decimate, and export casino.zip into Blender + NFS III NFM2 format.

Outputs (NOT inserted into any track props.txt):
  /home/leo/dev/nfs3_clean/assets/objects/casino/casino.png   (4096x4096 RGBA, 4x4 grid of 1024x1024 UDIM tiles)
  /home/leo/dev/nfs3_clean/assets/objects/casino/casino.nfm   (NFM2 decimated game mesh, 16.00 m tall, Y-up)
  /home/leo/.gemini/antigravity/scratch/casino_3d/casino_normal.png      (Blender preview normal atlas)
  /home/leo/.gemini/antigravity/scratch/casino_3d/casino_roughness.png   (Blender preview roughness atlas)
  /home/leo/.gemini/antigravity/scratch/casino_3d/casino.blend           (Saved Blender scene)

Usage:
  1. Pack texture atlases standalone (uses system python3 + PIL + numpy):
       python3 tools/export_casino_nfm.py --textures-only
  2. Assemble, decimate & export NFM2 inside Blender:
       call run_in_blender() via MCP execute_blender_code or blender --background --python ...
"""

from __future__ import annotations

import math
import os
import struct
import sys
from pathlib import Path

import numpy as np

REPO_ROOT = Path("/home/leo/dev/nfs3_clean")
RAW_DIR = Path("/home/leo/.gemini/antigravity/scratch/casino_3d/raw")
BLEND_DIR = Path("/home/leo/.gemini/antigravity/scratch/casino_3d")
OUT_DIR = REPO_ROOT / "assets" / "objects" / "casino"
TOOLS_DIR = REPO_ROOT / "tools"
if str(TOOLS_DIR) not in sys.path:
    sys.path.insert(0, str(TOOLS_DIR))

from track_model import write_model  # noqa: E402

# Atlas layout: 4x4 grid of 1024x1024 tiles in 4096x4096 square power-of-2 PNG (max NFS3 kMostSide = 4096)
ATLAS_SIZE = 4096
GRID = 4
TILE = ATLAS_SIZE // GRID  # 1024 px
PAD = 4                    # edge-replicated bleed border per tile
INNER = TILE - 2 * PAD     # 1016 px

TARGET_HEIGHT = 16.00      # meters
DECIMATE_RATIO = 0.13      # ~67k triangles from 518k non-degenerate triangles
SCRATCH_RENDERS = Path("/home/leo/.gemini/antigravity/brain/e0bea204-c99c-4287-80f1-a445f1096db8/scratch")

# Raceway #5 sun direction for baked NFM2 vertex shading
SUN_WORLD = np.array([0.46, 0.62, -0.64], dtype=np.float64)
SUN_WORLD /= np.linalg.norm(SUN_WORLD)


def _pad_tile(arr: np.ndarray, pad: int = PAD) -> np.ndarray:
    """Edge-replicate borders by `pad` pixels so mipmaps & clamped sampling never bleed across UDIMs."""
    return np.pad(arr, ((pad, pad), (pad, pad), (0, 0)), mode="edge")


def _feather_patch(dst: np.ndarray, x0: int, y0: int, x1: int, y1: int, src_y0: int, feather: int = 18) -> np.ndarray:
    """Seamlessly clone-patch rectangle [x0:x1, y0:y1] from matching region below at src_y0."""
    out = dst.copy().astype(np.float32)
    h, w = y1 - y0, x1 - x0
    src = dst[src_y0:src_y0 + h, x0:x1].astype(np.float32)
    # Build smooth raised-cosine feather mask
    yy = np.linspace(0, 1, h)[:, None]
    xx = np.linspace(0, 1, w)[None, :]
    fx = np.clip(np.minimum(xx * w, (1.0 - xx) * w) / max(1, feather), 0.0, 1.0)
    fy = np.clip(np.minimum(yy * h, (1.0 - yy) * h) / max(1, feather), 0.0, 1.0)
    m = fx * fy
    m = m * m * (3.0 - 2.0 * m)
    if out.ndim == 3:
        m = m[:, :, None]
    out[y0:y1, x0:x1] = out[y0:y1, x0:x1] * (1.0 - m) + src * m
    return np.clip(out, 0, 255).astype(np.uint8)


def _clean_udim_map(arr: np.ndarray, udim: int, kind: str) -> np.ndarray:
    """Remove blue cat graffiti tag (UDIM 1006) and poster graphics (UDIM 1008) from raw 2048x2048 maps."""
    if udim == 1006:
        # Clone matching bare brick from lower portion of the exact same wall island
        # Cat tag raw bbox: x=[201,407], y=[1204,1499] -> patch [182:428, 1185:1520] from y=[1690:2025]
        return _feather_patch(arr, 182, 1185, 428, 1520, src_y0=1690, feather=18)
    if udim == 1008:
        # Belt-and-suspenders: paint over bottom-right poster area with clean dark weathered brick/concrete tone
        out = arr.copy()
        if kind == "albedo":
            out[1330:2048, 1045:1860] = np.array([62, 52, 42], dtype=np.uint8)
        elif kind == "ao":
            out[1330:2048, 1045:1860] = 220
        elif kind == "normal":
            out[1330:2048, 1045:1860] = np.array([128, 128, 255], dtype=np.uint8)
        elif kind == "roughness":
            out[1330:2048, 1045:1860] = 205
        return out
    return arr


def pack_atlases(raw_dir: Path = RAW_DIR, out_dir: Path = OUT_DIR, blend_dir: Path = BLEND_DIR,
                 gamma_lift: float = 1.0, brightness: float = 1.0) -> dict:
    """Pack UDIM 1001..1010 textures into single 4096x4096 RGBA atlases with tag & posters removed."""
    from PIL import Image

    out_dir.mkdir(parents=True, exist_ok=True)
    blend_dir.mkdir(parents=True, exist_ok=True)

    albedo_atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 4), dtype=np.uint8)
    albedo_atlas[:, :, :3] = 48
    albedo_atlas[:, :, 3] = 250
    # Paint unused tile (3, 3) solid dark charcoal for interior window-backing boxes
    albedo_atlas[3 * TILE:4 * TILE, 3 * TILE:4 * TILE, :3] = np.array([18, 20, 24], dtype=np.uint8)
    albedo_atlas[3 * TILE:4 * TILE, 3 * TILE:4 * TILE, 3] = 250

    normal_atlas = np.zeros((ATLAS_SIZE, ATLAS_SIZE, 3), dtype=np.uint8)
    normal_atlas[:, :, 0] = 128
    normal_atlas[:, :, 1] = 128
    normal_atlas[:, :, 2] = 255

    rough_atlas = np.full((ATLAS_SIZE, ATLAS_SIZE, 3), 180, dtype=np.uint8)

    stats = []
    for tile_idx in range(10):
        udim = 1001 + tile_idx
        col = tile_idx % GRID
        row = tile_idx // GRID
        y0, y1 = row * TILE, (row + 1) * TILE
        x0, x1 = col * TILE, (col + 1) * TILE

        alb_p = raw_dir / f"19___Default_{udim}_albedo.png"
        ao_p = raw_dir / f"19___Default_{udim}_AO.png"
        nrm_p = raw_dir / f"19___Default_{udim}_normal.png"
        rgh_p = raw_dir / f"19___Default_{udim}_roughness.png"

        alb_raw = _clean_udim_map(np.asarray(Image.open(alb_p).convert("RGB"), dtype=np.uint8), udim, "albedo")
        alb = np.asarray(Image.fromarray(alb_raw).resize((INNER, INNER), Image.Resampling.LANCZOS), dtype=np.float32)
        if ao_p.exists():
            ao_raw = _clean_udim_map(np.asarray(Image.open(ao_p).convert("L"), dtype=np.uint8), udim, "ao")
            ao = np.asarray(Image.fromarray(ao_raw).resize((INNER, INNER), Image.Resampling.LANCZOS), dtype=np.float32) / 255.0
            alb = alb * (0.48 + 0.52 * ao[:, :, None])
        if brightness != 1.0:
            alb = alb * brightness
        if gamma_lift != 1.0:
            alb = np.power(np.clip(alb / 255.0, 0.0, 1.0), 1.0 / gamma_lift) * 255.0
        alb_u8 = np.clip(alb, 0, 255).astype(np.uint8)
        alb_pad = _pad_tile(alb_u8, PAD)
        albedo_atlas[y0:y1, x0:x1, :3] = alb_pad
        albedo_atlas[y0:y1, x0:x1, 3] = 250  # slightly < 255 avoids NFS3 solid-surface rust/grain overlay
        stats.append({"udim": udim, "tile": tile_idx, "mean_rgb": [round(float(v), 1) for v in alb_u8.mean(axis=(0, 1))]})

        if nrm_p.exists():
            nrm_raw = _clean_udim_map(np.asarray(Image.open(nrm_p).convert("RGB"), dtype=np.uint8), udim, "normal")
            nrm = np.asarray(Image.fromarray(nrm_raw).resize((INNER, INNER), Image.Resampling.LANCZOS), dtype=np.uint8)
            normal_atlas[y0:y1, x0:x1, :] = _pad_tile(nrm, PAD)

        if rgh_p.exists():
            rgh_raw = _clean_udim_map(np.asarray(Image.open(rgh_p).convert("RGB"), dtype=np.uint8), udim, "roughness")
            rgh = np.asarray(Image.fromarray(rgh_raw).resize((INNER, INNER), Image.Resampling.LANCZOS), dtype=np.uint8)
            rough_atlas[y0:y1, x0:x1, :] = _pad_tile(rgh, PAD)

    alb_out = out_dir / "casino.png"
    nrm_out = blend_dir / "casino_normal.png"
    rgh_out = blend_dir / "casino_roughness.png"
    Image.fromarray(albedo_atlas, "RGBA").save(alb_out, compress_level=5)
    Image.fromarray(normal_atlas, "RGB").save(nrm_out, compress_level=5)
    Image.fromarray(rough_atlas, "RGB").save(rgh_out, compress_level=5)
    return {
        "casino_png": str(alb_out),
        "normal_png": str(nrm_out),
        "roughness_png": str(rgh_out),
        "tiles": stats,
    }


def _parse_obj(path: Path):
    """Fast pure-Python OBJ parser returning (verts[N,3], uvs[M,2], faces_v, faces_vt)."""
    verts = []
    uvs = []
    faces_v = []
    faces_vt = []
    with open(path, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            if not line or line[0] == "#":
                continue
            if line.startswith("v "):
                p = line.split()
                verts.append((float(p[1]), float(p[2]), float(p[3])))
            elif line.startswith("vt "):
                p = line.split()
                uvs.append((float(p[1]), float(p[2])))
            elif line.startswith("f "):
                toks = line.split()[1:]
                fv = []
                fvt = []
                for tok in toks:
                    parts = tok.split("/")
                    vi = int(parts[0]) - 1
                    ti = int(parts[1]) - 1 if len(parts) > 1 and parts[1] else -1
                    fv.append(vi)
                    fvt.append(ti)
                # Fan triangulate quads/ngons cleanly
                for k in range(1, len(fv) - 1):
                    faces_v.append((fv[0], fv[k], fv[k + 1]))
                    faces_vt.append((fvt[0], fvt[k], fvt[k + 1]))
    return (
        np.asarray(verts, dtype=np.float64),
        np.asarray(uvs, dtype=np.float64) if uvs else np.zeros((0, 2), dtype=np.float64),
        np.asarray(faces_v, dtype=np.int32),
        np.asarray(faces_vt, dtype=np.int32),
    )


def _udim_to_atlas_uv_blender(u: float, v: float, tile_idx: int) -> tuple[float, float]:
    """Map single UDIM UV (v_up OBJ convention) to Blender atlas UV (v_up=1 at top of PNG)."""
    col = tile_idx % GRID
    row = tile_idx // GRID
    lu = max(0.0, min(1.0, u - tile_idx))
    lv = max(0.0, min(1.0, v))
    u_atlas = (col * TILE + PAD + lu * INNER) / ATLAS_SIZE
    v_nfm = (row * TILE + PAD + (1.0 - lv) * INNER) / ATLAS_SIZE
    return u_atlas, 1.0 - v_nfm


def clear_scene():
    import bpy
    for cname in ("Casino", "BrickBuilding", "Church"):
        col = bpy.data.collections.get(cname)
        if col is not None:
            for obj in list(col.objects):
                bpy.data.objects.remove(obj, do_unlink=True)
            bpy.data.collections.remove(col)
    for name in ("Cube", "Light", "Camera"):
        obj = bpy.data.objects.get(name)
        if obj is not None:
            bpy.data.objects.remove(obj, do_unlink=True)
    for mesh in list(bpy.data.meshes):
        if mesh.users == 0:
            bpy.data.meshes.remove(mesh)
    for img in list(bpy.data.images):
        if img.users == 0 and img.name.startswith("casino"):
            bpy.data.images.remove(img)
    for mat in list(bpy.data.materials):
        if mat.users == 0 and mat.name.startswith("Mat_"):
            bpy.data.materials.remove(mat)


def _make_casino_material():
    import bpy
    mat = bpy.data.materials.get("Mat_Casino")
    if mat is None:
        mat = bpy.data.materials.new("Mat_Casino")
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    out.location = (600, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (250, 0)
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Albedo
    img_alb = bpy.data.images.load(str(OUT_DIR / "casino.png"), check_existing=True)
    img_alb.reload()
    tex_alb = nt.nodes.new("ShaderNodeTexImage")
    tex_alb.image = img_alb
    tex_alb.extension = "EXTEND"
    tex_alb.location = (-200, 220)
    nt.links.new(tex_alb.outputs["Color"], bsdf.inputs["Base Color"])

    # Roughness
    rgh_p = BLEND_DIR / "casino_roughness.png"
    if rgh_p.exists():
        img_rgh = bpy.data.images.load(str(rgh_p), check_existing=True)
        img_rgh.colorspace_settings.name = "Non-Color"
        img_rgh.reload()
        tex_rgh = nt.nodes.new("ShaderNodeTexImage")
        tex_rgh.image = img_rgh
        tex_rgh.extension = "EXTEND"
        tex_rgh.location = (-200, -40)
        nt.links.new(tex_rgh.outputs["Color"], bsdf.inputs["Roughness"])

    # Normal map
    nrm_p = BLEND_DIR / "casino_normal.png"
    if nrm_p.exists():
        img_nrm = bpy.data.images.load(str(nrm_p), check_existing=True)
        img_nrm.colorspace_settings.name = "Non-Color"
        img_nrm.reload()
        tex_nrm = nt.nodes.new("ShaderNodeTexImage")
        tex_nrm.image = img_nrm
        tex_nrm.extension = "EXTEND"
        tex_nrm.location = (-360, -320)
        nmap = nt.nodes.new("ShaderNodeNormalMap")
        nmap.location = (-40, -320)
        nmap.inputs["Strength"].default_value = 0.75
        nt.links.new(tex_nrm.outputs["Color"], nmap.inputs["Color"])
        nt.links.new(nmap.outputs["Normal"], bsdf.inputs["Normal"])

    return mat


def _look_at(obj, target):
    from mathutils import Vector
    direction = Vector(target) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def _setup_lighting_and_cameras(col, size_xyz):
    import bpy
    scene = bpy.context.scene
    scene.render.engine = "BLENDER_EEVEE"
    scene.render.image_settings.file_format = "PNG"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.film_transparent = True

    world = scene.world
    if world is None:
        world = bpy.data.worlds.new("World")
        scene.world = world
    nt = world.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputWorld")
    bg = nt.nodes.new("ShaderNodeBackground")
    bg.inputs["Color"].default_value = (0.90, 0.92, 0.96, 1.0)
    bg.inputs["Strength"].default_value = 1.05
    nt.links.new(bg.outputs["Background"], out.inputs["Surface"])

    # Soft key + cool opposite fill so all 4 sides read clearly
    s1d = bpy.data.lights.new("Sun_Main", type="SUN")
    s1d.energy = 3.2
    s1d.angle = math.radians(18.0)
    s1 = bpy.data.objects.new("Sun_Main", s1d)
    s1.rotation_euler = (math.radians(52), 0.0, math.radians(-38))
    col.objects.link(s1)

    s2d = bpy.data.lights.new("Sun_Fill", type="SUN")
    s2d.energy = 1.8
    s2d.angle = math.radians(38.0)
    s2d.color = (0.92, 0.95, 1.0)
    s2 = bpy.data.objects.new("Sun_Fill", s2d)
    s2.rotation_euler = (math.radians(56), 0.0, math.radians(142))
    col.objects.link(s2)

    sx, sy, sz = size_xyz
    cz = sz * 0.48
    max_h = max(sx, sy) * 1.28

    def add_ortho(name, loc, target, ortho_scale):
        cd = bpy.data.cameras.new(name)
        cd.type = "ORTHO"
        cd.ortho_scale = ortho_scale
        cd.clip_start = 0.5
        cd.clip_end = 200.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        col.objects.link(co)
        return co

    def add_persp(name, loc, target, lens):
        cd = bpy.data.cameras.new(name)
        cd.lens = lens
        cd.clip_start = 0.5
        cd.clip_end = 250.0
        co = bpy.data.objects.new(name, cd)
        co.location = loc
        _look_at(co, target)
        col.objects.link(co)
        return co

    add_ortho("Camera_Front", (0.0, -45.0, cz), (0.0, 0.0, cz), max_h)
    add_ortho("Camera_Rear",  (0.0, 45.0, cz),  (0.0, 0.0, cz), max_h)
    add_ortho("Camera_Left",  (-45.0, 0.0, cz), (0.0, 0.0, cz), max_h)
    add_ortho("Camera_Right", (45.0, 0.0, cz),  (0.0, 0.0, cz), max_h)
    c3q = add_persp("Camera_3Quarter", (sx * 1.25, -sx * 1.30, sz * 0.72), (0.0, 0.0, sz * 0.44), 38.0)
    add_persp("Camera_Rear3Quarter", (-sx * 1.25, sx * 1.30, sz * 0.72), (0.0, 0.0, sz * 0.44), 38.0)
    add_persp("Camera_TunnelWindows", (-1.0, -14.5, 2.2), (0.4, -2.5, 2.4), 52.0)
    add_persp("Camera_Oculus", (-24.0, 0.0, 12.6), (-9.0, 0.0, 11.8), 55.0)
    scene.camera = c3q


def _add_dark_interior_boxes(all_verts, all_faces, all_loop_uvs, v_offset, cx, cz, y_min, scale) -> int:
    """Add 5 recessed dark charcoal interior backing boxes to seal all windows without blocking the tunnel.

    Boxes are specified in raw casino.zip Y-up coordinates and inset >= 14 raw units (>= 0.41 m) inside
    every outer facade, tunnel wall, chamfered corner, and low-wing roof terrace.
    Mapped to unused tile (3, 3) solid dark charcoal (18, 20, 24, 250) in casino.png.
    """
    raw_boxes = [
        # (x0, x1, y0, y1, z0, z1)
        (-24.0, 144.0, -24.0, 274.0, -185.0, 41.0),   # 1. Left main bay (front-of-tunnel wing)
        (-60.0, -20.0, -24.0, 274.0, -150.0, 10.0),   # 2. Left chamfered bay nose
        (258.0, 412.0, -24.0, 274.0, -185.0, 41.0),   # 3. Right main bay (clear of tunnel wall at X~245)
        (406.0, 594.0, -24.0, 124.0, -185.0, 41.0),   # 4. Right low wing (below roof terrace Y~135)
        (140.0, 262.0, 138.0, 274.0, -185.0, 41.0),   # 5. Upper bridge over tunnel arch (above crown Y~126)
        (-20.0, 170.0, 270.0, 398.0, -170.0, 28.0),   # 6. Copper mansard + Dutch gable 3rd floor
        (170.0, 345.0, 270.0, 388.0, -162.0, 20.0),   # 7. Grey slate mansard dormer interior
    ]
    # Center of unused tile (3, 3) in Blender UV space (v_bl = 1 - v_nfm)
    dark_uv = np.array([0.875, 0.125], dtype=np.float32)

    tri_quads = (
        (0, 2, 1), (0, 3, 2),  # bottom (y0)
        (4, 5, 6), (4, 6, 7),  # top (y1)
        (0, 1, 5), (0, 5, 4),  # z0 side
        (2, 3, 7), (2, 7, 6),  # z1 side
        (0, 4, 7), (0, 7, 3),  # x0 side
        (1, 2, 6), (1, 6, 5),  # x1 side
    )

    added_tris = 0
    for x0, x1, y0, y1, z0, z1 in raw_boxes:
        corners_raw = np.array([
            (x0, y0, z0), (x1, y0, z0), (x1, y0, z1), (x0, y0, z1),
            (x0, y1, z0), (x1, y1, z0), (x1, y1, z1), (x0, y1, z1),
        ], dtype=np.float64)
        bx = (corners_raw[:, 0] - cx) * scale
        by = -(corners_raw[:, 2] - cz) * scale
        bz = (corners_raw[:, 1] - y_min) * scale
        v_bl = np.column_stack([bx, by, bz]).astype(np.float32)
        f_idx = np.array(tri_quads, dtype=np.int32) + v_offset
        uv_l = np.tile(dark_uv, (len(tri_quads) * 3, 1)).astype(np.float32)

        all_verts.append(v_bl)
        all_faces.append(f_idx)
        all_loop_uvs.append(uv_l)
        v_offset += 8
        added_tris += len(tri_quads)
    return added_tris


def assemble_and_export_in_blender(decimate_ratio: float = DECIMATE_RATIO, export_nfm: bool = True,
                                   save_blend: bool = True, render_views: bool = False) -> dict:
    """Load all 12 fragmented OBJ files, decimate per-fragment (preserves UDIM seams fast!), unify, and export NFM2."""
    import bpy
    import time

    t_start = time.time()
    clear_scene()
    col = bpy.data.collections.new("Casino")
    bpy.context.scene.collection.children.link(col)
    root = bpy.data.objects.new("Casino_Root", None)
    col.objects.link(root)

    # First pass: compute global raw Y-up bounding box across all 12 fragments
    fragments = []
    gmin = np.array([1e18, 1e18, 1e18], dtype=np.float64)
    gmax = np.array([-1e18, -1e18, -1e18], dtype=np.float64)
    for i in range(12):
        p = RAW_DIR / f"model_{i}.obj"
        v, vt, fv, fvt = _parse_obj(p)
        if len(v) == 0 or len(fv) == 0:
            continue
        # Strip zero-area degenerate triangles (42.6% of raw casino.zip OBJs!) so DECIMATE runs in < 1 s
        tp = v[fv]
        area = 0.5 * np.linalg.norm(np.cross(tp[:, 1] - tp[:, 0], tp[:, 2] - tp[:, 0]), axis=1)
        ok = area > 1e-6

        # Strip protruding big red advertisement poster + 3D molding frame (solid bare brick wall stays intact behind it)
        cent = tp.mean(axis=1)
        is_poster_box = (cent[:, 0] > 158.0) & (cent[:, 0] < 244.0) & (cent[:, 1] > 128.0) & (cent[:, 1] < 256.0) & (cent[:, 2] > 56.8)
        ok &= ~is_poster_box

        # Strip the entire metal trash can (including lower rim down to Y=-27.9) inside the tunnel (4,692 tris across model_4/7/8)
        is_trash_can = (
            (cent[:, 0] > 211.0) & (cent[:, 0] < 241.0)
            & (cent[:, 1] > -29.0) & (cent[:, 1] < 22.0)
            & (cent[:, 2] > 17.0) & (cent[:, 2] < 49.0)
        )
        ok &= ~is_trash_can

        # Strip the two smaller posters inside the tunnel wall (model_5.obj, UDIM 1008)
        if p.name == "model_5.obj" and len(vt):
            tu_loc = (vt[fvt, 0] - 7.0).mean(axis=1)
            tv_td = (1.0 - vt[fvt, 1]).mean(axis=1)
            is_small_poster = (tu_loc > 0.51) & (tu_loc < 0.70) & (tv_td > 0.64)
            ok &= ~is_small_poster

        removed = int((~ok).sum())
        if removed:
            print(f"[CASINO] {p.name}: filtered {removed} degenerate/poster tris", flush=True)
        fv, fvt = fv[ok], fvt[ok]
        if len(fv) == 0:
            continue
        gmin = np.minimum(gmin, v.min(axis=0))
        gmax = np.maximum(gmax, v.max(axis=0))
        if p.name == "model_10.obj":
            cent_clean = cent[ok]
            is_oculus = (
                (cent_clean[:, 0] < -26.0)
                & (cent_clean[:, 1] > 385.0) & (cent_clean[:, 1] < 490.0)
                & (cent_clean[:, 2] > -115.0) & (cent_clean[:, 2] < -25.0)
            )
            if is_oculus.any():
                print(f"[CASINO] model_10.obj: protected {int(is_oculus.sum())} Dutch gable oculus tris", flush=True)
                fragments.append(("model_10_oculus.obj", v, vt, fv[is_oculus], fvt[is_oculus]))
            fragments.append((p.name, v, vt, fv[~is_oculus], fvt[~is_oculus]))
        else:
            fragments.append((p.name, v, vt, fv, fvt))

    span = gmax - gmin
    cx = 0.5 * (gmin[0] + gmax[0])
    cz = 0.5 * (gmin[2] + gmax[2])
    y_min = gmin[1]
    scale = TARGET_HEIGHT / span[1]

    # Decimate each UDIM fragment individually before joining (fast & zero cross-UDIM UV smearing!)
    all_verts = []
    all_faces = []
    all_loop_uvs = []
    v_offset = 0
    hi_verts = 0
    hi_tris = 0
    frag_stats = []

    for name, v, vt, fv, fvt in fragments:
        tf0 = time.time()
        nx = (v[:, 0] - cx) * scale
        ny = -(v[:, 2] - cz) * scale
        nz = (v[:, 1] - y_min) * scale
        v_bl = np.column_stack([nx, ny, nz]).astype(np.float32)

        # Remap UDIM UVs per triangle using face mean U so seam triangles stay strictly in one tile
        tri_u = vt[fvt, 0]
        tri_v = vt[fvt, 1]
        tile_idx = np.clip(np.floor(tri_u.mean(axis=1)).astype(np.int32), 0, 9)
        t_col = (tile_idx % GRID)[:, None].astype(np.float32)
        t_row = (tile_idx // GRID)[:, None].astype(np.float32)
        lu = np.clip(tri_u - tile_idx[:, None], 0.0, 1.0).astype(np.float32)
        lv = np.clip(tri_v, 0.0, 1.0).astype(np.float32)
        u_atlas = (t_col * TILE + PAD + lu * INNER) / ATLAS_SIZE
        v_nfm = (t_row * TILE + PAD + (1.0 - lv) * INNER) / ATLAS_SIZE
        v_bl_uv = 1.0 - v_nfm
        uv_loops = np.stack([u_atlas, v_bl_uv], axis=-1).reshape(-1, 2).astype(np.float32)

        hi_verts += len(v_bl)
        hi_tris += len(fv)

        tmp_mesh = bpy.data.meshes.new(f"tmp_{name}")
        tmp_mesh.vertices.add(len(v_bl))
        tmp_mesh.vertices.foreach_set("co", v_bl.ravel())
        tmp_mesh.loops.add(len(fv) * 3)
        tmp_mesh.loops.foreach_set("vertex_index", fv.ravel())
        tmp_mesh.polygons.add(len(fv))
        tmp_mesh.polygons.foreach_set("loop_start", np.arange(len(fv), dtype=np.int32) * 3)
        tmp_mesh.polygons.foreach_set("loop_total", np.full(len(fv), 3, dtype=np.int32))
        tmp_uv = tmp_mesh.uv_layers.new(name="UVMap")
        tmp_uv.data.foreach_set("uv", uv_loops.ravel())
        tmp_mesh.update(calc_edges=True)

        tmp_obj = bpy.data.objects.new(f"tmp_{name}", tmp_mesh)
        col.objects.link(tmp_obj)

        # Smart tiered per-fragment decimation -> target ~30k-31k triangles total,
        # giving extra budget to model_3 (main ground-floor recessed window frames) and Dutch gable oculus
        n_clean = len(fv)
        if name == "model_10_oculus.obj":
            frag_ratio = 0.45    # ~445 tris for crisp circular oculus & cross mullion
        elif name == "model_3.obj":
            frag_ratio = 0.056   # ~6,725 tris
        elif n_clean > 50000:
            frag_ratio = 0.042   # model_4, model_7, model_9 -> ~11,110 tris
        elif n_clean > 15000:
            frag_ratio = 0.075   # model_8, model_10, model_11 -> ~6,305 tris
        elif n_clean > 5000:
            frag_ratio = 0.120   # model_0, model_1, model_2 -> ~4,579 tris
        else:
            frag_ratio = 0.300   # model_5, model_6 -> ~1,800 tris

        out_tris = n_clean
        bpy.ops.object.select_all(action="DESELECT")
        tmp_obj.select_set(True)
        bpy.context.view_layer.objects.active = tmp_obj
        mod = tmp_obj.modifiers.new("Decimate", type="DECIMATE")
        mod.decimate_type = "COLLAPSE"
        mod.ratio = frag_ratio
        mod.use_collapse_triangulate = True
        bpy.ops.object.modifier_apply(modifier=mod.name)

        dm = tmp_obj.data
        dm.calc_loop_triangles()
        n_dt = len(dm.loop_triangles)
        dv = np.empty(len(dm.vertices) * 3, dtype=np.float32)
        dm.vertices.foreach_get("co", dv)
        dv = dv.reshape(-1, 3)

        dt_vi = np.empty(n_dt * 3, dtype=np.int32)
        dm.loop_triangles.foreach_get("vertices", dt_vi)
        dt_vi = dt_vi.reshape(-1, 3)

        dt_li = np.empty(n_dt * 3, dtype=np.int32)
        dm.loop_triangles.foreach_get("loops", dt_li)
        dt_li = dt_li.reshape(-1, 3)

        d_luv = np.empty(len(dm.loops) * 2, dtype=np.float32)
        dm.uv_layers.active.data.foreach_get("uv", d_luv)
        d_luv = d_luv.reshape(-1, 2)

        all_verts.append(dv)
        all_faces.append(dt_vi + v_offset)
        all_loop_uvs.append(d_luv[dt_li].reshape(-1, 2))
        v_offset += len(dv)
        frag_stats.append((name, out_tris, n_dt, round(time.time() - tf0, 2)))
        print(f"[CASINO] {name}: {out_tris} -> {n_dt} tris in {time.time() - tf0:.2f}s", flush=True)

        bpy.data.objects.remove(tmp_obj, do_unlink=True)
        bpy.data.meshes.remove(dm)

    box_tris = _add_dark_interior_boxes(all_verts, all_faces, all_loop_uvs, v_offset, cx, cz, y_min, scale)
    print(f"[CASINO] added {box_tris} interior dark backing tris across 7 sealed window bays", flush=True)

    V = np.vstack(all_verts)
    F = np.vstack(all_faces)
    UV = np.vstack(all_loop_uvs)

    mesh_game = bpy.data.meshes.new("Casino_Game")
    mesh_game.vertices.add(len(V))
    mesh_game.vertices.foreach_set("co", V.ravel())
    mesh_game.loops.add(len(F) * 3)
    mesh_game.loops.foreach_set("vertex_index", F.ravel())
    mesh_game.polygons.add(len(F))
    mesh_game.polygons.foreach_set("loop_start", np.arange(len(F), dtype=np.int32) * 3)
    mesh_game.polygons.foreach_set("loop_total", np.full(len(F), 3, dtype=np.int32))
    uv_layer = mesh_game.uv_layers.new(name="UVMap")
    uv_layer.data.foreach_set("uv", UV.ravel())
    mesh_game.update(calc_edges=True)

    mat = _make_casino_material()
    mesh_game.materials.append(mat)
    obj_game = bpy.data.objects.new("Casino_Game", mesh_game)
    col.objects.link(obj_game)
    obj_game.parent = root

    size_xyz = (V.max(axis=0) - V.min(axis=0)).tolist()
    _setup_lighting_and_cameras(col, size_xyz)

    res = {
        "raw_span": [round(float(x), 2) for x in span],
        "scale": round(float(scale), 6),
        "size_m": [round(float(x), 3) for x in size_xyz],
        "high_poly_verts": hi_verts,
        "high_poly_tris": hi_tris,
        "game_verts": len(mesh_game.vertices),
        "game_tris": len(mesh_game.polygons),
        "elapsed_s": round(time.time() - t_start, 2),
        "fragments": frag_stats,
    }

    if export_nfm:
        res["nfm"] = export_obj_to_nfm(obj_game, OUT_DIR / "casino.nfm")
        print(f"[CASINO] exported NFM2: {res['nfm']}", flush=True)

    if save_blend:
        blend_path = BLEND_DIR / "casino.blend"
        bpy.ops.wm.save_as_mainfile(filepath=str(blend_path))
        res["blend"] = str(blend_path)
        print(f"[CASINO] saved {blend_path}", flush=True)

    if render_views:
        scene = bpy.context.scene
        SCRATCH_RENDERS.mkdir(parents=True, exist_ok=True)
        views = [
            ("Camera_Front",         "casino_front.png",          700, 560),
            ("Camera_Rear",          "casino_rear.png",           700, 560),
            ("Camera_Left",          "casino_left.png",           560, 560),
            ("Camera_Right",         "casino_right.png",          560, 560),
            ("Camera_3Quarter",      "casino_3q.png",             800, 600),
            ("Camera_Rear3Quarter",  "casino_rear3q.png",         800, 600),
            ("Camera_TunnelWindows", "casino_tunnel_windows.png", 900, 560),
            ("Camera_Oculus",        "casino_oculus.png",         640, 560),
        ]
        for cam_name, fn, rx, ry in views:
            scene.camera = bpy.data.objects[cam_name]
            scene.render.resolution_x = rx
            scene.render.resolution_y = ry
            scene.render.filepath = str(SCRATCH_RENDERS / fn)
            bpy.ops.render.render(write_still=True)
        scene.camera = bpy.data.objects["Camera_3Quarter"]
        print("[CASINO] rendered all 8 verification views", flush=True)

    return res


def export_obj_to_nfm(obj, nfm_path: Path) -> dict:
    """Export a single UV-mapped Blender mesh object to NFS III NFM2 format."""
    mesh = obj.data
    uv_layer = mesh.uv_layers.active
    if uv_layer is None:
        raise RuntimeError(f"{obj.name} has no active UV map")

    mesh.calc_loop_triangles()
    n_tris = len(mesh.loop_triangles)

    # Read vertex coords, triangle vertex indices, and loop UVs via numpy
    v_co = np.empty(len(mesh.vertices) * 3, dtype=np.float32)
    mesh.vertices.foreach_get("co", v_co)
    v_co = v_co.reshape(-1, 3)

    tri_vi = np.empty(n_tris * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("vertices", tri_vi)
    tri_vi = tri_vi.reshape(-1, 3)

    tri_li = np.empty(n_tris * 3, dtype=np.int32)
    mesh.loop_triangles.foreach_get("loops", tri_li)
    tri_li = tri_li.reshape(-1, 3)

    loop_uv = np.empty(len(mesh.loops) * 2, dtype=np.float32)
    uv_layer.data.foreach_get("uv", loop_uv)
    loop_uv = loop_uv.reshape(-1, 2)

    # Build unshared triangle soup in NFM2 space so every UV seam is exact:
    # Blender Z-up (bx, by, bz) -> NFM2 Y-up (bx, bz, -by)  (det = +1)
    p_bl = v_co[tri_vi]  # (T, 3, 3)
    p_nfm = np.empty_like(p_bl)
    p_nfm[:, :, 0] = p_bl[:, :, 0]
    p_nfm[:, :, 1] = p_bl[:, :, 2]
    p_nfm[:, :, 2] = -p_bl[:, :, 1]

    # Triangle normals in NFM2 space
    e1 = p_nfm[:, 1, :] - p_nfm[:, 0, :]
    e2 = p_nfm[:, 2, :] - p_nfm[:, 0, :]
    n = np.cross(e1, e2)
    ln = np.linalg.norm(n, axis=1, keepdims=True)
    valid = ln[:, 0] > 1e-8
    p_nfm = p_nfm[valid]
    n = n[valid] / ln[valid]
    uv_tri = loop_uv[tri_li[valid]]

    # Flip V for PNG top-down NFM2 convention and clamp strictly inside [0, 1]
    u_nfm = np.clip(uv_tri[:, :, 0], 0.0005, 0.9995)
    v_nfm = np.clip(1.0 - uv_tri[:, :, 1], 0.0005, 0.9995)

    # Baked vertex shade using Raceway #5 SUN vector
    dot_sun = np.maximum(0.0, n @ SUN_WORLD.astype(np.float32))
    shade = np.clip(0.68 + 0.36 * dot_sun + 0.06 * n[:, 1], 0.42, 1.08)
    shade_tri = np.repeat(shade[:, None], 3, axis=1)

    t_valid = len(p_nfm)
    corners = np.empty((t_valid * 3, 6), dtype=np.float32)
    corners[:, 0:3] = p_nfm.reshape(-1, 3)
    corners[:, 3] = u_nfm.reshape(-1)
    corners[:, 4] = v_nfm.reshape(-1)
    corners[:, 5] = shade_tri.reshape(-1)
    tris = np.arange(t_valid * 3, dtype=np.uint32).reshape(-1, 3)

    nfm_path.parent.mkdir(parents=True, exist_ok=True)
    write_model(nfm_path, corners, tris, ("casino.png",), land=False)
    return {
        "path": str(nfm_path),
        "bytes": nfm_path.stat().st_size,
        "corners": int(len(corners)),
        "triangles": int(len(tris)),
        "uv_min": [round(float(u_nfm.min()), 4), round(float(v_nfm.min()), 4)],
        "uv_max": [round(float(u_nfm.max()), 4), round(float(v_nfm.max()), 4)],
        "bounds_min": [round(float(x), 3) for x in corners[:, :3].min(axis=0)],
        "bounds_max": [round(float(x), 3) for x in corners[:, :3].max(axis=0)],
    }


def validate_nfm(nfm_path: Path, png_path: Path) -> dict:
    """Verify binary NFM2 header, byte size, triangle indices, and square power-of-2 PNG."""
    from PIL import Image
    raw = nfm_path.read_bytes()
    assert raw[:4] == b"NFM2", "Bad magic"
    land, n_v, n_t, n_f = struct.unpack_from("<4I", raw, 4)
    sec, far, tall = struct.unpack_from("<3f", raw, 20)
    pic0 = raw[32:80].split(b"\0", 1)[0].decode("ascii")
    k_head = 128
    expected = k_head + n_v * 24 + n_t * 13 + n_f * n_v * 12
    assert len(raw) == expected, f"Size mismatch: {len(raw)} != {expected}"
    verts = np.frombuffer(raw, dtype="<f4", count=n_v * 6, offset=k_head).reshape(-1, 6)
    tris = np.frombuffer(raw, dtype="<u4", count=n_t * 3, offset=k_head + n_v * 24).reshape(-1, 3)
    assert int(tris.max()) < n_v, "Triangle index out of bounds"
    im = Image.open(png_path)
    w, h = im.size
    assert w == h and w <= 4096 and (w & (w - 1)) == 0, f"Bad PNG size: {im.size}"
    return {
        "magic": "NFM2",
        "land": land,
        "vertices": n_v,
        "triangles": n_t,
        "tall_m": round(tall, 3),
        "radius_m": round(far, 3),
        "picture": pic0,
        "png_size": [w, h],
        "uv_range": [round(float(verts[:, 3].min()), 4), round(float(verts[:, 3].max()), 4),
                     round(float(verts[:, 4].min()), 4), round(float(verts[:, 4].max()), 4)],
        "valid": True,
    }


def main():
    argv = sys.argv
    if "--" in argv:
        argv = argv[argv.index("--") + 1:]
    if "--textures-only" in argv:
        print(pack_atlases(gamma_lift=1.25, brightness=1.18))
    elif "--validate" in argv:
        print(validate_nfm(OUT_DIR / "casino.nfm", OUT_DIR / "casino.png"))
    elif "--blender-build" in argv:
        print(assemble_and_export_in_blender(decimate_ratio=DECIMATE_RATIO, export_nfm=True,
                                             save_blend=True, render_views=True))
    else:
        print(pack_atlases(gamma_lift=1.25, brightness=1.18))
        print(assemble_and_export_in_blender(decimate_ratio=DECIMATE_RATIO, export_nfm=True,
                                             save_blend=True, render_views=True))


if __name__ == "__main__":
    main()
