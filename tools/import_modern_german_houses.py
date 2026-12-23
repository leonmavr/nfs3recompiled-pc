#!/usr/bin/env python3
"""Import the 4 best traditional-yet-modern German/European pitched- & hipped-roof houses
from OpenGameArt's CC0 Family House Collection (by drummyfish):
  - german_mod_1 (house1_baked + house_a_bake.png): Brick/render hipped-roof bungalow + garage
  - german_mod_2 (house2_baked + house_b_bake.png): Eifel stone Landhaus + gable dormer + balcony
  - german_mod_3 (house3_baked + house_c_bake.png): Clapboard cottage + burgundy clay hipped roof
  - german_mod_4 (house4_baked + house_a_bake.png): Red-brick gable house + wide dormer + garage

For each house:
  - Orients longest horizontal axis (W) along Blender X, centers X/Y at 0, sits min_z at 0,
    and scales uniformly to realistic German residential height.
  - Renders a 256x256 RGBA orthographic front-elevation far-LOD card to
    assets/textures/raceway1_card_german_mod_{1..4}.png.
  - Unwraps a clean non-overlapping BakeUV (Smart UV Project, island_margin=0.008) and bakes
    1024x1024 RGBA Diffuse Color + Cycles AO (real eaves/recess/balcony contact shadows!) to
    assets/trees/german_mod_{1..4}.png (dilated to clean RGB PNGs in system Python afterward).
  - Exports row-normalized nfs3-model 1 meshes to assets/trees/german_mod_{1..4}.mesh.
  - Writes /tmp/modern_houses_dims.json with exact scaled (W, H, D) and triangle counts.

Run headless:
    blender -b -P tools/import_modern_german_houses.py
"""
import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
SRC_DIR = ROOT / "import" / "houses" / "family_house_collection"
BLEND_PATH = SRC_DIR / "houses.blend"
OUT_TREES = ROOT / "assets" / "trees"
OUT_TEX = ROOT / "assets" / "textures"

ATLAS_SIZE = 1024
CARD_SIZE = 256

JOBS = [
    {
        "obj_name": "house1_baked",
        "tex_file": SRC_DIR / "house_a_bake.png",
        "out_stem": "german_mod_1",
        "card_name": "raceway1_card_german_mod_1.png",
        "target_height": 8.4,
        "label": "CC0 Modern-Traditional German Bungalow (Family House 1)",
    },
    {
        "obj_name": "house2_baked",
        "tex_file": SRC_DIR / "house_b_bake.png",
        "out_stem": "german_mod_2",
        "card_name": "raceway1_card_german_mod_2.png",
        "target_height": 10.4,
        "label": "CC0 Eifel Stone Landhaus w/ Dormer & Balcony (Family House 2)",
    },
    {
        "obj_name": "house3_baked",
        "tex_file": SRC_DIR / "house_c_bake.png",
        "out_stem": "german_mod_3",
        "card_name": "raceway1_card_german_mod_3.png",
        "target_height": 8.6,
        "label": "CC0 Burgundy-Roof German Cottage (Family House 3)",
    },
    {
        "obj_name": "house4_baked",
        "tex_file": SRC_DIR / "house_a_bake.png",
        "out_stem": "german_mod_4",
        "card_name": "raceway1_card_german_mod_4.png",
        "target_height": 9.8,
        "label": "CC0 Red-Brick Gable House w/ Dormer & Garage (Family House 4)",
    },
]


def setup_material(obj, tex_path: Path, src_uv_name: str):
    mat = bpy.data.materials.new(f"Mat_{obj.name}")
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_node = nt.nodes.new("ShaderNodeOutputMaterial")
    out_node.location = (450, 0)
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.location = (160, 0)
    bsdf.inputs["Roughness"].default_value = 0.86
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.14
    nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

    uv_node = nt.nodes.new("ShaderNodeUVMap")
    uv_node.uv_map = src_uv_name
    uv_node.location = (-420, 0)
    tex_node = nt.nodes.new("ShaderNodeTexImage")
    tex_node.image = bpy.data.images.load(str(tex_path))
    tex_node.extension = 'REPEAT'
    tex_node.location = (-180, 0)
    nt.links.new(uv_node.outputs["UV"], tex_node.inputs["Vector"])
    nt.links.new(tex_node.outputs["Color"], bsdf.inputs["Base Color"])

    obj.data.materials.clear()
    obj.data.materials.append(mat)
    return mat


def normalize_house(obj, target_height: float):
    me = obj.data
    coords = [obj.matrix_world @ v.co for v in me.vertices]
    min_x, max_x = min(c.x for c in coords), max(c.x for c in coords)
    min_y, max_y = min(c.y for c in coords), max(c.y for c in coords)
    sx, sy = max_x - min_x, max_y - min_y
    rot = Matrix.Rotation(math.pi * 0.5, 4, 'Z') if sy > sx else Matrix.Identity(4)

    transformed = [rot @ (obj.matrix_world @ v.co) for v in me.vertices]
    min_x = min(c.x for c in transformed)
    max_x = max(c.x for c in transformed)
    min_y = min(c.y for c in transformed)
    max_y = max(c.y for c in transformed)
    min_z = min(c.z for c in transformed)
    max_z = max(c.z for c in transformed)

    cur_h = max(0.01, max_z - min_z)
    scale = target_height / cur_h
    cx, cy = 0.5 * (min_x + max_x), 0.5 * (min_y + max_y)
    for v, t in zip(me.vertices, transformed):
        v.co = Vector(((t.x - cx) * scale, (t.y - cy) * scale, (t.z - min_z) * scale))
    obj.matrix_world.identity()
    me.update()

    W = (max_x - min_x) * scale
    D = (max_y - min_y) * scale
    H = (max_z - min_z) * scale
    print(f"[MODHOUSE]   scaled WxDxH = {W:.2f} x {D:.2f} x {H:.2f} m (rotated90={sy > sx})")
    return W, H, D


def attach_bake_target(mat, bake_img, bake_uv_name: str):
    nt = mat.node_tree
    for name in ("__BAKE_TARGET__", "__BAKE_UV__"):
        old = nt.nodes.get(name)
        if old is not None:
            nt.nodes.remove(old)
    uv_node = nt.nodes.new("ShaderNodeUVMap")
    uv_node.name = "__BAKE_UV__"
    uv_node.uv_map = bake_uv_name
    uv_node.location = (160, -320)
    img_node = nt.nodes.new("ShaderNodeTexImage")
    img_node.name = "__BAKE_TARGET__"
    img_node.image = bake_img
    img_node.location = (360, -320)
    nt.links.new(uv_node.outputs["UV"], img_node.inputs["Vector"])
    for n in nt.nodes:
        n.select = False
    img_node.select = True
    nt.nodes.active = img_node


def clear_bake_nodes(mat):
    nt = mat.node_tree
    for name in ("__BAKE_TARGET__", "__BAKE_UV__"):
        n = nt.nodes.get(name)
        if n is not None:
            nt.nodes.remove(n)


def bake_pass(scene, obj, bake_type: str, pass_filter=None, samples: int = 8):
    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = samples
    scene.cycles.use_denoising = False
    scene.cycles.max_bounces = 2
    scene.cycles.diffuse_bounces = 1
    scene.render.bake.margin = 6
    scene.render.bake.use_clear = True
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kwargs = {"type": bake_type}
    if pass_filter is not None:
        kwargs["pass_filter"] = pass_filter
    bpy.ops.object.bake(**kwargs)


def render_front_card(scene, obj, W: float, H: float, D: float, src_uv_name: str, out_png: Path):
    obj.data.uv_layers[src_uv_name].active_render = True
    obj.data.uv_layers[src_uv_name].active = True

    scene.render.engine = 'CYCLES'
    scene.cycles.device = 'CPU'
    scene.cycles.samples = 16
    scene.cycles.use_denoising = False
    scene.render.resolution_x = CARD_SIZE
    scene.render.resolution_y = CARD_SIZE
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    scene.render.filepath = str(out_png)

    for o in list(bpy.data.objects):
        if o.type in ('LIGHT', 'CAMERA'):
            bpy.data.objects.remove(o, do_unlink=True)

    world = scene.world or bpy.data.worlds.new("W")
    scene.world = world
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.78, 0.85, 0.94, 1.0)
        bg.inputs["Strength"].default_value = 0.95

    sun_data = bpy.data.lights.new("CardSun", type='SUN')
    sun_data.energy = 2.9
    sun_obj = bpy.data.objects.new("CardSun", sun_data)
    sun_obj.rotation_euler = (math.radians(52), math.radians(15), math.radians(28))
    scene.collection.objects.link(sun_obj)

    cam_data = bpy.data.cameras.new("CardCam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = max(W, H) * 1.03
    cam_obj = bpy.data.objects.new("CardCam", cam_data)
    cam_obj.location = (0.0, -(D * 1.5 + 15.0), H * 0.5)
    cam_obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
    print(f"[MODHOUSE] rendered card {out_png.name} ({CARD_SIZE}x{CARD_SIZE} RGBA)")


def export_nfs3_mesh_row_norm(obj, out_mesh: Path, uv_name: str, W: float, H: float, label: str):
    me = obj.data
    me.calc_loop_triangles()
    uv_layer = me.uv_layers[uv_name].data
    reach = 0.5 * W
    inv_r = 1.0 / max(1e-4, reach)
    inv_h = 1.0 / max(1e-4, H)
    verts, tris, vmap = [], [], {}
    for tri in me.loop_triangles:
        ids = []
        n = tri.normal
        sun_dot = max(0.0, (-0.35 * n.x + 0.72 * n.z + 0.58 * (-n.y)))
        shade = max(0.78, min(1.16, 0.80 + 0.34 * sun_dot))
        for li in tri.loops:
            v = me.vertices[me.loops[li].vertex_index].co
            uv = uv_layer[li].uv
            nx = v.x * inv_r
            ny = v.z * inv_h
            nz = -v.y * inv_r
            key = (round(nx, 4), round(ny, 4), round(nz, 4), round(uv.x, 4), round(1.0 - uv.y, 4), round(shade, 2))
            if key not in vmap:
                vmap[key] = len(verts)
                verts.append(key)
            ids.append(vmap[key])
        tris.append((ids[0], ids[1], ids[2], 0))

    lines = ["nfs3-model 1", f"# {label} (W={W:.2f}m, H={H:.2f}m)"]
    for x, y, z, u, v, sh in verts:
        lines.append(f"v {x} {y} {z} {u} {v} {sh}")
    for a, b, c, lod in tris:
        lines.append(f"t {a} {b} {c} {lod}")
    out_mesh.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"[MODHOUSE] exported {out_mesh.name}: {len(verts)} verts, {len(tris)} tris")


def dedup_overlapping_faces(obj):
    """Remove duplicate coplanar faces (e.g. house1_baked has 106 duplicate wall/roof tris
    that cause black Z-fighting during Cycles AO baking)."""
    import bmesh
    bm = bmesh.new()
    bm.from_mesh(obj.data)
    bm.faces.ensure_lookup_table()
    seen = set()
    to_del = []
    for f in bm.faces:
        key = frozenset((round(v.co.x, 3), round(v.co.y, 3), round(v.co.z, 3)) for v in f.verts)
        if key in seen:
            to_del.append(f)
        else:
            seen.add(key)
    if to_del:
        bmesh.ops.delete(bm, geom=to_del, context='FACES')
        bm.to_mesh(obj.data)
        obj.data.update()
        print(f"[MODHOUSE]   removed {len(to_del)} duplicate faces!")
    bm.free()


def process_one(job: dict) -> dict:
    print(f"\n[MODHOUSE] === {job['out_stem']} ({job['obj_name']} + {job['tex_file'].name}) ===")
    bpy.ops.wm.open_mainfile(filepath=str(BLEND_PATH))
    keep = job["obj_name"]
    for o in list(bpy.data.objects):
        if o.name != keep:
            bpy.data.objects.remove(o, do_unlink=True)
    obj = bpy.data.objects[keep]
    W, H, D = normalize_house(obj, job["target_height"])
    dedup_overlapping_faces(obj)

    src_uv_name = obj.data.uv_layers[0].name
    mat = setup_material(obj, job["tex_file"], src_uv_name)

    obj.data.calc_loop_triangles()
    tri_count = len(obj.data.loop_triangles)
    print(f"[MODHOUSE]   tris = {tri_count}, src_uv = {src_uv_name}")

    # Render front-elevation far-LOD card from original sharp photographic atlas
    render_front_card(bpy.context.scene, obj, W, H, D, src_uv_name, OUT_TEX / job["card_name"])

    # Create non-overlapping BakeUV for unique pre-baked Cycles AO contact shadows
    bake_uv = obj.data.uv_layers.new(name="BakeUV")
    bake_uv_name = bake_uv.name
    obj.data.uv_layers.active = bake_uv
    obj.data.uv_layers.active_index = list(obj.data.uv_layers.keys()).index(bake_uv_name)
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.mode_set(mode='EDIT')
    bpy.ops.mesh.select_all(action='SELECT')
    bpy.ops.uv.smart_project(angle_limit=math.radians(66.0), island_margin=0.008, scale_to_bounds=True)
    bpy.ops.object.mode_set(mode='OBJECT')

    obj.data.uv_layers[src_uv_name].active_render = True
    obj.data.uv_layers.active = obj.data.uv_layers[bake_uv_name]
    obj.data.uv_layers[bake_uv_name].active = True

    scene = bpy.context.scene
    scene.world = scene.world or bpy.data.worlds.new("W")
    scene.world.use_nodes = True

    # 1. Bake real photographic Diffuse Color onto RGBA atlas (alpha=0 marks empty gutters)
    col_img = bpy.data.images.new(f"{job['out_stem']}_col", width=ATLAS_SIZE, height=ATLAS_SIZE, alpha=True)
    col_img.generated_color = (0.0, 0.0, 0.0, 0.0)
    attach_bake_target(mat, col_img, bake_uv_name)
    bake_pass(scene, obj, 'DIFFUSE', pass_filter={'COLOR'}, samples=4)
    col_pixels = list(col_img.pixels[:])

    # 2. Bake Cycles AO (distance=3.0 for soft eaves, garage, bay window & balcony shadows)
    ao_img = bpy.data.images.new(f"{job['out_stem']}_ao", width=ATLAS_SIZE, height=ATLAS_SIZE, alpha=True)
    ao_img.generated_color = (1.0, 1.0, 1.0, 0.0)
    attach_bake_target(mat, ao_img, bake_uv_name)
    if hasattr(scene.world, "light_settings"):
        scene.world.light_settings.distance = 3.0
    bake_pass(scene, obj, 'AO', samples=12)
    ao_pixels = list(ao_img.pixels[:])

    out_img = bpy.data.images.new(f"{job['out_stem']}_final", width=ATLAS_SIZE, height=ATLAS_SIZE, alpha=True)
    combined = [0.0] * len(col_pixels)
    for i in range(0, len(col_pixels), 4):
        a = col_pixels[i + 3]
        if a < 0.05:
            combined[i:i + 4] = [0.0, 0.0, 0.0, 0.0]
            continue
        r, g, b = col_pixels[i], col_pixels[i + 1], col_pixels[i + 2]
        ao = ao_pixels[i]
        shade = 0.48 + 0.56 * max(0.0, min(1.0, ao))
        combined[i] = max(0.0, min(1.0, r * shade))
        combined[i + 1] = max(0.0, min(1.0, g * shade))
        combined[i + 2] = max(0.0, min(1.0, b * shade))
        combined[i + 3] = 1.0
    out_img.pixels[:] = combined

    out_png = OUT_TREES / f"{job['out_stem']}.png"
    out_img.filepath_raw = str(out_png)
    out_img.file_format = 'PNG'
    out_img.save()
    print(f"[MODHOUSE] saved {out_png} ({ATLAS_SIZE}x{ATLAS_SIZE} RGBA baked)")

    clear_bake_nodes(mat)
    export_nfs3_mesh_row_norm(obj, OUT_TREES / f"{job['out_stem']}.mesh", bake_uv_name, W, H, job["label"])
    return {"W": round(W, 2), "H": round(H, 2), "D": round(D, 2), "tris": tri_count, "card": job["card_name"]}


def main():
    OUT_TREES.mkdir(parents=True, exist_ok=True)
    OUT_TEX.mkdir(parents=True, exist_ok=True)
    dims = {}
    for job in JOBS:
        dims[job["out_stem"]] = process_one(job)
    Path("/tmp/modern_houses_dims.json").write_text(json.dumps(dims, indent=2) + "\n", encoding="utf-8")
    print("\n[MODHOUSE] DIMS:", json.dumps(dims))
    print("[MODHOUSE] COMPLETE")


if __name__ == "__main__":
    main()
