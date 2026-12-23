#!/usr/bin/env python3
"""Export 3 FULL-DETAIL (un-decimated) real CC0 medieval German timber-frame houses
(OpenGameArt) in Blender 5.3 for NFS3's thrashmodels.cpp GPU-VBO `row` renderer:
- Drops only microscopic *Handle* latch meshes (~7,000 tiny 9cm polys).
- Reconnects the legacy Blender-2.7x packed photographic textures (from bpy.data.textures)
  to Principled BSDF nodes with authentic German roof variety (terracotta, Eifel slate,
  warm aged clay-brown) and calmed slate-blue windows.
- Orients longest horizontal axis (W) along Blender X, centers X/Y at 0, sits min_z at 0,
  and scales uniformly to target_height.
- Bakes 1024x1024 RGBA Diffuse Color + Cycles AO (eaves/overhang contact shadows) onto
  assets/trees/fachwerk_*.png (subsequently dilated to clean RGB PNGs in system Python).
- Exports nfs3-model 1 meshes to assets/trees/fachwerk_*.mesh normalized strictly for
  drawModelRow: x = bx / (0.5 * W), y = bz / H, z = -by / (0.5 * W).
- Renders 256x256 transparent RGBA orthographic front-elevation sprites to
  assets/textures/raceway1_card_fachwerk_{a,b,inn}.png for far-LOD past 200 m and unique
  QFS texture hashes.
- Writes /tmp/fachwerk_dims.json with exact scaled (W, H, D) for each house.

Run headless:
    blender -b -P tools/import_german_houses.py
"""
import json
import math
from pathlib import Path

import bpy
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_TREES = ROOT / "assets" / "trees"
OUT_TEX = ROOT / "assets" / "textures"

JOBS = [
    {
        "blend": ROOT / "import/houses/75861_House2_1Upload_blend/House2_1Upload.blend",
        "out_stem": "fachwerk_house_a",
        "card_name": "raceway1_card_fachwerk_a.png",
        "target_height": 10.5,
        "roof_tint": (1.32, 0.88, 0.72),  # warm weathered terracotta-clay
        "label": "CC0 Medieval Timber-Frame House A (OpenGameArt 75861, full detail)",
    },
    {
        "blend": ROOT / "import/houses/75864_House4Upload_blend/House4Upload.blend",
        "out_stem": "fachwerk_house_b",
        "card_name": "raceway1_card_fachwerk_b.png",
        "target_height": 11.2,
        "roof_tint": (0.88, 0.90, 0.96),  # dark Eifel slate
        "label": "CC0 Medieval Timber-Frame Cottage B (OpenGameArt 75864, full detail)",
    },
    {
        "blend": ROOT / "import/houses/75519_House1Upload_blend/House1Upload.blend",
        "out_stem": "fachwerk_inn",
        "card_name": "raceway1_card_fachwerk_inn.png",
        "target_height": 13.8,
        "roof_tint": (1.18, 0.92, 0.80),  # warm aged clay-brown
        "label": "CC0 Medieval German Gasthof / Inn (OpenGameArt 75519, full detail)",
    },
]

ATLAS_SIZE = 1024
CARD_SIZE = 256

MAT_TO_TEX_ALIASES = {
    "greystone2": ["greystone", "greystone2", "stone"],
    "greybrick2": ["greybrick2", "greybricks", "brick"],
    "brick": ["brick", "greybricks", "greybrick2"],
    "wood.001": ["wood"],
    "wood": ["wood"],
    "plaster": ["plaster", "darkplaster"],
    "rooftiles": ["rooftiles"],
    "rooftiles3": ["rooftiles3", "rooftiles"],
    "rustedmetal": ["rustedmetal", "wroughtiron", "iron"],
    "logedgeweathered": ["logedgeweathered", "logedge", "wood"],
    "doortype1_1": ["doortype1_1", "doortype1_2", "wood"],
    "doortype1_2": ["doortype1_2", "doortype1_1", "wood"],
    "windowblue1": ["windowblue1", "windowblue2"],
    "windowblue2": ["windowblue2", "windowblue1"],
    "stone": ["stone", "greystone"],
}


def find_image_for_material(mat_name: str):
    key = mat_name.lower()
    base = key.split(".")[0]
    tex_by_name = {
        t.name.lower(): t.image
        for t in bpy.data.textures
        if getattr(t, "type", None) == "IMAGE" and getattr(t, "image", None) is not None
    }
    img_by_name = {
        img.name.lower(): img
        for img in bpy.data.images
        if img.size[0] > 0 and img.name != "Render Result"
    }
    candidates = [key, base] + MAT_TO_TEX_ALIASES.get(key, []) + MAT_TO_TEX_ALIASES.get(base, [])
    for c in candidates:
        if c in tex_by_name:
            return tex_by_name[c]
    for c in candidates:
        for tname, img in tex_by_name.items():
            if tname.startswith(c) or c in tname:
                return img
    for c in candidates:
        for iname, img in img_by_name.items():
            if c in iname:
                return img
    return None


def rebuild_materials_from_packed_textures(obj, src_uv_name: str, roof_tint: tuple):
    rebuilt = {}
    for slot in obj.material_slots:
        mat = slot.material
        if not mat or mat.name in rebuilt:
            continue
        img = find_image_for_material(mat.name)
        mat.use_nodes = True
        nt = mat.node_tree
        nt.nodes.clear()

        out_node = nt.nodes.new("ShaderNodeOutputMaterial")
        out_node.location = (520, 0)
        bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
        bsdf.location = (220, 0)
        bsdf.inputs["Roughness"].default_value = 0.88
        if "Specular IOR Level" in bsdf.inputs:
            bsdf.inputs["Specular IOR Level"].default_value = 0.14
        nt.links.new(bsdf.outputs["BSDF"], out_node.inputs["Surface"])

        if img is not None:
            uv_node = nt.nodes.new("ShaderNodeUVMap")
            uv_node.uv_map = src_uv_name
            uv_node.location = (-600, 0)
            tex_node = nt.nodes.new("ShaderNodeTexImage")
            tex_node.image = img
            tex_node.extension = 'REPEAT'
            tex_node.location = (-360, 0)
            nt.links.new(uv_node.outputs["UV"], tex_node.inputs["Vector"])

            hsv = nt.nodes.new("ShaderNodeHueSaturation")
            hsv.location = (-120, 0)
            mlow = mat.name.lower()
            out_sock = hsv.outputs["Color"]

            if "window" in mlow:
                hsv.inputs["Saturation"].default_value = 0.35
                hsv.inputs["Value"].default_value = 0.62
            elif "wood" in mlow or "log" in mlow:
                hsv.inputs["Saturation"].default_value = 0.90
                hsv.inputs["Value"].default_value = 1.28
            elif "plaster" in mlow:
                hsv.inputs["Saturation"].default_value = 0.72
                hsv.inputs["Value"].default_value = 0.98
            elif "roof" in mlow:
                hsv.inputs["Saturation"].default_value = 1.15
                hsv.inputs["Value"].default_value = 1.05
                mix = nt.nodes.new("ShaderNodeMix")
                mix.data_type = 'RGBA'
                mix.blend_type = 'MULTIPLY'
                mix.location = (40, 0)
                mix.inputs["Factor"].default_value = 1.0
                mix.inputs[7].default_value = (roof_tint[0], roof_tint[1], roof_tint[2], 1.0)
                nt.links.new(hsv.outputs["Color"], mix.inputs[6])
                out_sock = mix.outputs[2]
            elif "brick" in mlow or "stone" in mlow:
                hsv.inputs["Saturation"].default_value = 0.85
                hsv.inputs["Value"].default_value = 1.05

            nt.links.new(tex_node.outputs["Color"], hsv.inputs["Color"])
            nt.links.new(out_sock, bsdf.inputs["Base Color"])
            rebuilt[mat.name] = img.name
        else:
            bsdf.inputs["Base Color"].default_value = mat.diffuse_color
            rebuilt[mat.name] = f"FALLBACK {tuple(round(x, 2) for x in mat.diffuse_color)}"

    for mn, src in sorted(rebuilt.items()):
        print(f"[HOUSE]   mat {mn:18s} -> {src}")


def join_house_meshes():
    meshes = []
    skipped = []
    for o in list(bpy.data.objects):
        if o.type != 'MESH':
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        if o.hide_render or len(o.data.polygons) == 0:
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        nl = o.name.lower()
        if "handle" in nl:
            skipped.append(o.name)
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        bb = [o.matrix_world @ Vector(c) for c in o.bound_box]
        sx = max(v.x for v in bb) - min(v.x for v in bb)
        sy = max(v.y for v in bb) - min(v.y for v in bb)
        sz = max(v.z for v in bb) - min(v.z for v in bb)
        if sz < 0.15 and max(sx, sy) > 25.0:
            skipped.append(o.name)
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        if max(sx, sy, sz) < 0.35 and len(o.data.polygons) > 30:
            skipped.append(o.name)
            bpy.data.objects.remove(o, do_unlink=True)
            continue
        if not o.data.uv_layers:
            o.data.uv_layers.new(name="UVMap")
        else:
            o.data.uv_layers[0].name = "UVMap"
        meshes.append(o)

    if skipped:
        print(f"[HOUSE]   skipped hardware meshes: {skipped}")
    if not meshes:
        raise RuntimeError("No mesh objects found in blend file")

    bpy.ops.object.select_all(action='DESELECT')
    for o in meshes:
        o.select_set(True)
    bpy.context.view_layer.objects.active = meshes[0]
    bpy.ops.object.convert(target='MESH')
    bpy.ops.object.transform_apply(location=False, rotation=True, scale=True)
    if len(meshes) > 1:
        bpy.ops.object.join()
    obj = bpy.context.view_layer.objects.active
    obj.name = "House"
    return obj


def normalize_house(obj, target_height: float):
    me = obj.data
    coords = [obj.matrix_world @ v.co for v in me.vertices]
    min_x, max_x = min(c.x for c in coords), max(c.x for c in coords)
    min_y, max_y = min(c.y for c in coords), max(c.y for c in coords)
    min_z, max_z = min(c.z for c in coords), max(c.z for c in coords)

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
    print(f"[HOUSE]   scaled WxDxH = {W:.2f} x {D:.2f} x {H:.2f} m (rotated90={sy > sx})")
    return W, H, D


def attach_bake_target(obj, bake_img, bake_uv_name: str):
    for mat in set(slot.material for slot in obj.material_slots if slot.material):
        nt = mat.node_tree
        for name in ("__BAKE_TARGET__", "__BAKE_UV__"):
            old = nt.nodes.get(name)
            if old is not None:
                nt.nodes.remove(old)
        uv_node = nt.nodes.new("ShaderNodeUVMap")
        uv_node.name = "__BAKE_UV__"
        uv_node.uv_map = bake_uv_name
        uv_node.location = (180, -340)
        img_node = nt.nodes.new("ShaderNodeTexImage")
        img_node.name = "__BAKE_TARGET__"
        img_node.image = bake_img
        img_node.location = (380, -340)
        nt.links.new(uv_node.outputs["UV"], img_node.inputs["Vector"])
        for n in nt.nodes:
            n.select = False
        img_node.select = True
        nt.nodes.active = img_node


def clear_bake_nodes(obj):
    for mat in set(slot.material for slot in obj.material_slots if slot.material):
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
    scene.render.bake.margin = 4
    scene.render.bake.use_clear = True
    bpy.ops.object.select_all(action='DESELECT')
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    kwargs = {"type": bake_type}
    if pass_filter is not None:
        kwargs["pass_filter"] = pass_filter
    bpy.ops.object.bake(**kwargs)


def render_front_card(scene, obj, W: float, H: float, D: float, out_png: Path):
    """Render a 256x256 transparent RGBA orthographic front-elevation sprite for far-LOD >200m."""
    # Ensure materials render from original packed textures without bake nodes
    clear_bake_nodes(obj)
    obj.data.uv_layers["UVMap"].active_render = True
    obj.data.uv_layers["UVMap"].active = True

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

    # Clear existing lights/cameras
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
    sun_data.energy = 2.8
    sun_obj = bpy.data.objects.new("CardSun", sun_data)
    sun_obj.rotation_euler = (math.radians(52), math.radians(15), math.radians(28))
    scene.collection.objects.link(sun_obj)

    cam_data = bpy.data.cameras.new("CardCam")
    cam_data.type = 'ORTHO'
    cam_data.ortho_scale = max(W, H) * 1.02
    cam_obj = bpy.data.objects.new("CardCam", cam_data)
    cam_obj.location = (0.0, -(D * 1.5 + 15.0), H * 0.5)
    cam_obj.rotation_euler = (math.radians(90.0), 0.0, 0.0)  # looking along +Y onto -Y facade
    scene.collection.objects.link(cam_obj)
    scene.camera = cam_obj

    bpy.ops.render.render(write_still=True)
    print(f"[HOUSE] rendered card {out_png.name} ({CARD_SIZE}x{CARD_SIZE} RGBA)")


def export_nfs3_mesh_row_norm(obj, out_mesh: Path, uv_name: str, W: float, H: float, label: str):
    """Export mesh normalized strictly for thrashmodels.cpp drawModelRow:
    X = right * (0.5 * W), Y = up * H, Z = across * (0.5 * W).
    """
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
        # NFS3 coords: x=bx, y=bz (up), z=-by (fwd)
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
    print(f"[HOUSE] exported {out_mesh.name}: {len(verts)} verts, {len(tris)} tris (row-normalized)")


def process_one(job: dict) -> dict:
    print(f"\n[HOUSE] === Loading {job['blend'].name} ===")
    bpy.ops.wm.open_mainfile(filepath=str(job["blend"]))
    obj = join_house_meshes()
    W, H, D = normalize_house(obj, job["target_height"])

    src_uv_name = obj.data.uv_layers[0].name
    rebuild_materials_from_packed_textures(obj, src_uv_name, job["roof_tint"])

    obj.data.calc_loop_triangles()
    print(f"[HOUSE]   full-detail tris = {len(obj.data.loop_triangles)} (NO decimation)")

    # Render front-elevation far-LOD card straight from high-res packed textures
    render_front_card(bpy.context.scene, obj, W, H, D, OUT_TEX / job["card_name"])

    # Create BakeUV via Smart UV Project (leaves UVMap intact for reading packed textures!)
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

    # 1. Bake real photographic Diffuse Color with RGBA alpha mask
    col_img = bpy.data.images.new(f"{job['out_stem']}_col", width=ATLAS_SIZE, height=ATLAS_SIZE, alpha=True)
    col_img.generated_color = (0.0, 0.0, 0.0, 0.0)
    attach_bake_target(obj, col_img, bake_uv_name)
    bake_pass(scene, obj, 'DIFFUSE', pass_filter={'COLOR'}, samples=4)
    col_pixels = list(col_img.pixels[:])

    # 2. Bake Cycles AO (distance=3.0 for natural eaves/overhang/corner contact shadows)
    ao_img = bpy.data.images.new(f"{job['out_stem']}_ao", width=ATLAS_SIZE, height=ATLAS_SIZE, alpha=True)
    ao_img.generated_color = (1.0, 1.0, 1.0, 0.0)
    attach_bake_target(obj, ao_img, bake_uv_name)
    if hasattr(scene.world, "light_settings"):
        scene.world.light_settings.distance = 3.0
    bake_pass(scene, obj, 'AO', samples=10)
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
        shade = 0.50 + 0.54 * max(0.0, min(1.0, ao))
        if b > r + 0.14 and b > g + 0.10:
            r = r * 0.42 + 0.05
            g = g * 0.50 + 0.07
            b = b * 0.35 + 0.10
        combined[i] = max(0.0, min(1.0, r * shade))
        combined[i + 1] = max(0.0, min(1.0, g * shade))
        combined[i + 2] = max(0.0, min(1.0, b * shade))
        combined[i + 3] = 1.0
    out_img.pixels[:] = combined

    out_png = OUT_TREES / f"{job['out_stem']}.png"
    out_img.filepath_raw = str(out_png)
    out_img.file_format = 'PNG'
    out_img.save()
    print(f"[HOUSE] saved {out_png} ({ATLAS_SIZE}x{ATLAS_SIZE} RGBA baked)")

    clear_bake_nodes(obj)
    export_nfs3_mesh_row_norm(obj, OUT_TREES / f"{job['out_stem']}.mesh", bake_uv_name, W, H, job["label"])
    return {"W": round(W, 2), "H": round(H, 2), "D": round(D, 2), "tris": len(obj.data.loop_triangles), "card": job["card_name"]}


def main():
    OUT_TREES.mkdir(parents=True, exist_ok=True)
    OUT_TEX.mkdir(parents=True, exist_ok=True)
    dims = {}
    for job in JOBS:
        dims[job["out_stem"]] = process_one(job)
    Path("/tmp/fachwerk_dims.json").write_text(json.dumps(dims, indent=2) + "\n", encoding="utf-8")
    print("\n[HOUSE] DIMS:", json.dumps(dims))
    print("[HOUSE] COMPLETE")


if __name__ == "__main__":
    main()
