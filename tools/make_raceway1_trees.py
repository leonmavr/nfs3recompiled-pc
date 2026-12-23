#!/usr/bin/env python3
"""Grow 5 varied German Eifel woodland tree species in Blender (Sapling Tree Gen),
export nfs3-model 1 meshes, and render photorealistic transparent front-view
orthographic far-LOD sprites. Atlases (assets/trees/raceway1_*.png) must exist first.

Run headless:
    blender -b -P tools/make_raceway1_trees.py
"""
import math
import sys
from pathlib import Path

import bpy
from mathutils import Vector

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
OUT_TREES = ROOT / "assets" / "trees"
OUT_TEX = ROOT / "assets" / "textures"
sys.path.insert(0, str(HERE))

import make_tree3d as mt3  # noqa: E402
import trees3d  # noqa: E402

SPECIES = [
    ("oak_tall",   "cambridge_oak",  {"seed": 101}, "leaves",  16.0, [76, 56, 40]),
    ("oak_spread", "black_oak",      {"seed": 202, "branches": (0, 14, 7, 0), "leaves": 10}, "leaves", 14.0, [82, 62, 44]),
    ("birch",      "silver_birch",   {"seed": 303, "branches": (0, 16, 7, 0), "leaves": 10}, "leaves", 15.0, [206, 202, 194]),
    ("beech",      "coast_live_oak", {"seed": 404, "branches": (0, 15, 7, 0), "leaves": 10}, "leaves", 13.0, [96, 86, 74]),
    ("spruce",     "douglas_fir",    {"seed": 505, "branches": (0, 38, 5, 0), "leaves": 11}, "needles", 20.0, [72, 50, 34]),
]


def make_atlas_material(name: str, atlas_path: Path):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Roughness"].default_value = 0.85
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = 0.12
    tex = nt.nodes.new("ShaderNodeTexImage")
    img = bpy.data.images.load(str(atlas_path), check_existing=True)
    img.alpha_mode = 'STRAIGHT'
    tex.image = img
    nt.links.new(tex.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(tex.outputs["Alpha"], bsdf.inputs["Alpha"])
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    if hasattr(mat, "blend_method"):
        try:
            mat.blend_method = 'CLIP'
        except Exception:
            pass
    if hasattr(mat, "alpha_threshold"):
        try:
            mat.alpha_threshold = 0.45
        except Exception:
            pass
    return mat


def make_bark_material(name: str, trunk_rgb):
    mat = bpy.data.materials.new(name=name)
    mat.use_nodes = True
    nt = mat.node_tree
    nt.nodes.clear()
    out_n = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    r, g, b = [c / 255.0 for c in trunk_rgb]
    bsdf.inputs["Base Color"].default_value = (r ** 2.2, g ** 2.2, b ** 2.2, 1.0)
    bsdf.inputs["Roughness"].default_value = 0.92
    nt.links.new(bsdf.outputs["BSDF"], out_n.inputs["Surface"])
    return mat


def remap_leaf_uvs(leaves_obj):
    me = leaves_obj.data
    if not me.uv_layers:
        return
    uv_layer = me.uv_layers.active.data
    for poly in me.polygons:
        rect = trees3d.RECTS["card%d" % (poly.index % 3)]
        x0, y0, x1, y1 = rect
        m = trees3d.MARGIN
        for li in poly.loop_indices:
            u, v = uv_layer[li].uv
            u = max(0.0, min(1.0, u))
            v = max(0.0, min(1.0, v))
            su = (x0 + m + (x1 - x0 - 2 * m) * u) / trees3d.SIDE
            sv = 1.0 - (y0 + m + (y1 - y0 - 2 * m) * (1.0 - v)) / trees3d.SIDE
            uv_layer[li].uv = (su, sv)


def setup_render_scene():
    scene = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    scene.render.resolution_x = 512
    scene.render.resolution_y = 512
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = True
    scene.render.image_settings.file_format = 'PNG'
    scene.render.image_settings.color_mode = 'RGBA'
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 16
    if hasattr(scene, "cycles"):
        scene.cycles.samples = 16
    scene.view_settings.view_transform = 'Standard'

    for obj in list(bpy.data.objects):
        if obj.type in ("CAMERA", "LIGHT", "MESH"):
            bpy.data.objects.remove(obj, do_unlink=True)

    if not scene.world:
        scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.72, 0.80, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.80

    sun_d = bpy.data.lights.new("SunKey", type='SUN')
    sun_d.energy = 2.6
    sun_d.color = (1.0, 0.96, 0.88)
    sun = bpy.data.objects.new("SunKey", sun_d)
    sun.rotation_euler = (math.radians(52), math.radians(12), math.radians(-38))
    bpy.context.collection.objects.link(sun)

    fill_d = bpy.data.lights.new("SkyFill", type='SUN')
    fill_d.energy = 1.0
    fill_d.color = (0.78, 0.88, 1.0)
    fill = bpy.data.objects.new("SkyFill", fill_d)
    fill.rotation_euler = (math.radians(115), math.radians(0), math.radians(140))
    bpy.context.collection.objects.link(fill)

    cam_d = bpy.data.cameras.new("OrthoCam")
    cam_d.type = 'ORTHO'
    cam = bpy.data.objects.new("OrthoCam", cam_d)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def render_tree_sprite(scene, cam, out_png: Path):
    tree_obj = bpy.data.objects["tree"]
    leaves_obj = bpy.data.objects["leaves"]
    deps = bpy.context.evaluated_depsgraph_get()
    pts = []
    for o in (tree_obj, leaves_obj):
        ev = o.evaluated_get(deps)
        me = ev.to_mesh()
        for v in me.vertices:
            pts.append(o.matrix_world @ v.co)
        ev.to_mesh_clear()
    zs = [p.z for p in pts]
    xs = [p.x for p in pts]
    max_z = max(zs)
    min_z = min(0.0, min(zs))
    span_z = max(1.0, max_z - min_z)
    span_x = max(1.0, max(xs) - min(xs))
    ortho_scale = max(span_z * 1.04, span_x * 1.08)
    mid_x = 0.5 * (max(xs) + min(xs))
    cam.data.ortho_scale = ortho_scale
    cam.location = Vector((mid_x, -max(40.0, ortho_scale * 2.0), min_z + 0.5 * ortho_scale))
    cam.rotation_euler = (math.radians(90.0), 0.0, 0.0)
    scene.render.filepath = str(out_png)
    bpy.ops.render.render(write_still=True)


def main():
    OUT_TREES.mkdir(parents=True, exist_ok=True)
    OUT_TEX.mkdir(parents=True, exist_ok=True)
    scene, cam = setup_render_scene()

    for name, preset, changes, foliage, height, trunk_rgb in SPECIES:
        atlas_path = OUT_TREES / f"raceway1_{name}.png"
        mesh_path = OUT_TREES / f"raceway1_{name}.mesh"
        card_path = OUT_TEX / f"raceway1_card_{name}.png"
        print(f"[RW1-TREE] Growing {name} ({preset}, H={height}m)...")
        mt3.grow(preset, changes, foliage, height)
        mt3.export(str(mesh_path), f"Raceway #1 {name}")

        leaves_obj = bpy.data.objects["leaves"]
        tree_obj = bpy.data.objects["tree"]
        remap_leaf_uvs(leaves_obj)
        leaves_obj.data.materials.clear()
        leaves_obj.data.materials.append(make_atlas_material(f"mat_leaf_{name}", atlas_path))
        tree_obj.data.materials.clear()
        tree_obj.data.materials.append(make_bark_material(f"mat_bark_{name}", trunk_rgb))

        render_tree_sprite(scene, cam, card_path)
        print(f"[RW1-TREE]   exported {mesh_path.name} + {card_path.name}")
    print("[RW1-TREE] COMPLETE")


if __name__ == "__main__":
    main()
