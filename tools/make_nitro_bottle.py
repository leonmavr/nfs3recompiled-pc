#!/usr/bin/env python3
"""Render the retro 1998 metallic 3D nitro bottle HUD art (day & night):

    assets/nitro/nos-bottle-day.png    (256x256 RGBA, transparent 50%-wide window)
    assets/nitro/nos-bottle-night.png  (256x256 RGBA, dark gunmetal + neon-green glow)

    python3 tools/make_nitro_bottle.py
    python3 tools/generate_hud_icon_art.py

Uses Blender (EEVEE, transparent film, orthographic camera) for pixel-locked 3D
metallic day and night base renders with a true boolean cutaway window (50% of the
cylinder width), then applies Pillow + NumPy finishing:
  - crisp pressure dial ticks & needle
  - slanted NOS arrow badge on the upper cylinder
  - subtle translucent sight-glass sheen & inner edge shadow (alpha strictly <= 64
    so generate_hud_icon_art.py extracts the full window mask and dynamic liquid
    fills/empties cleanly through it)
  - neon-green outer bloom masked strictly outside the bottle silhouette for night.
"""
from collections import deque
from pathlib import Path
import subprocess
import tempfile

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

ROOT = Path(__file__).resolve().parent.parent
NITRO_DIR = ROOT / "assets" / "nitro"
RENDER_SIDE = 512
OUT_SIDE = 256

# Exact orthographic camera constants shared between Blender and Pillow post-pass
ORTHO_SCALE = 2.38
CAM_Z = 0.06
DIAL_X, DIAL_Z, DIAL_R = 0.255, 0.86, 0.125


def world_to_px(x, z, side=RENDER_SIDE):
    """Map world (X, Z) on the Y=0 plane to pixel (px, py) in the orthographic render."""
    px = (x / ORTHO_SCALE + 0.5) * side
    py = (0.5 - (z - CAM_Z) / ORTHO_SCALE) * side
    return px, py


BLENDER_SCRIPT = r"""
import math
import os
import sys
import bpy
import bmesh
from mathutils import Vector, Matrix

args = sys.argv[sys.argv.index("--") + 1:]
out_day, out_night = args[0], args[1]
SIDE = 512
ORTHO_SCALE = 2.38
CAM_Z = 0.06

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.render.engine = "BLENDER_EEVEE"
scene.render.resolution_x = SIDE
scene.render.resolution_y = SIDE
scene.render.resolution_percentage = 100
scene.render.film_transparent = True
scene.render.image_settings.file_format = "PNG"
scene.render.image_settings.color_mode = "RGBA"
scene.view_settings.view_transform = "Standard"
scene.view_settings.look = "None"
scene.view_settings.exposure = 0.0

if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
    scene.eevee.taa_render_samples = 32

# ---- Helpers ----
def make_obj(name, bm, smooth=True):
    mesh = bpy.data.meshes.new(name)
    bm.to_mesh(mesh)
    bm.free()
    if smooth:
        for p in mesh.polygons:
            p.use_smooth = True
    obj = bpy.data.objects.new(name, mesh)
    scene.collection.objects.link(obj)
    return obj

def make_lathe(name, profile_rz, segments=64):
    bm = bmesh.new()
    rings = []
    for r, z in profile_rz:
        if r <= 1e-5:
            v = bm.verts.new((0.0, 0.0, z))
            rings.append([v])
        else:
            ring = []
            for i in range(segments):
                a = 2.0 * math.pi * i / segments
                ring.append(bm.verts.new((r * math.cos(a), r * math.sin(a), z)))
            rings.append(ring)
    for r0, r1 in zip(rings, rings[1:]):
        if len(r0) == 1 and len(r1) > 1:
            for i in range(len(r1)):
                j = (i + 1) % len(r1)
                bm.faces.new((r0[0], r1[j], r1[i]))
        elif len(r0) > 1 and len(r1) == 1:
            for i in range(len(r0)):
                j = (i + 1) % len(r0)
                bm.faces.new((r0[i], r0[j], r1[0]))
        elif len(r0) > 1 and len(r1) > 1:
            for i in range(len(r0)):
                j = (i + 1) % len(r0)
                bm.faces.new((r0[i], r0[j], r1[j], r1[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return make_obj(name, bm, smooth=True)

def rounded_rect_points(hw, z0, z1, cr, seg=8):
    pts = []
    corners = [
        (hw - cr, z1 - cr, 0.0, math.pi * 0.5),
        (-hw + cr, z1 - cr, math.pi * 0.5, math.pi),
        (-hw + cr, z0 + cr, math.pi, math.pi * 1.5),
        (hw - cr, z0 + cr, math.pi * 1.5, math.pi * 2.0),
    ]
    for cx, cz, a0, a1 in corners:
        for i in range(seg + 1):
            a = a0 + (a1 - a0) * i / seg
            pts.append((cx + cr * math.cos(a), cz + cr * math.sin(a)))
    return pts

def make_extruded_rrect(name, hw, z0, z1, cr, y0, y1):
    pts = rounded_rect_points(hw, z0, z1, cr, seg=10)
    bm = bmesh.new()
    front = [bm.verts.new((x, y0, z)) for x, z in pts]
    back = [bm.verts.new((x, y1, z)) for x, z in pts]
    bm.faces.new(front[::-1])
    bm.faces.new(back)
    n = len(pts)
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((front[i], front[j], back[j], back[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    return make_obj(name, bm, smooth=False)

def make_bezel_frame(name, hw_out, z0_out, z1_out, cr_out, hw_in, z0_in, z1_in, cr_in, y0, y1):
    outer = rounded_rect_points(hw_out, z0_out, z1_out, cr_out, seg=10)
    inner = rounded_rect_points(hw_in, z0_in, z1_in, cr_in, seg=10)
    n = len(outer)
    bm = bmesh.new()
    of = [bm.verts.new((x, y0, z)) for x, z in outer]
    ob = [bm.verts.new((x, y1, z)) for x, z in outer]
    inf = [bm.verts.new((x, y0, z)) for x, z in inner]
    inb = [bm.verts.new((x, y1, z)) for x, z in inner]
    for i in range(n):
        j = (i + 1) % n
        bm.faces.new((of[i], of[j], ob[j], ob[i]))
        bm.faces.new((inb[i], inb[j], inf[j], inf[i]))
        bm.faces.new((inf[i], inf[j], of[j], of[i]))
        bm.faces.new((ob[i], ob[j], inb[j], inb[i]))
    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    obj = make_obj(name, bm, smooth=True)
    bev = obj.modifiers.new("Bevel", "BEVEL")
    bev.width = 0.012
    bev.segments = 3
    bev.limit_method = "ANGLE"
    bev.angle_limit = math.radians(30)
    return obj

def bool_diff(obj, cutter):
    mod = obj.modifiers.new("CutWindow", "BOOLEAN")
    mod.operation = "DIFFERENCE"
    mod.solver = "EXACT"
    mod.object = cutter
    bpy.context.view_layer.objects.active = obj
    bpy.ops.object.modifier_apply(modifier=mod.name)

# ---- Geometry ----
R = 0.44  # total body width = 0.88

# Main bottle profile: rounded base, straight wall, smooth domed shoulder, neck collar
profile = [(0.0, -0.96), (0.36, -0.96)]
for i in range(1, 9):
    a = -math.pi * 0.5 + (math.pi * 0.5) * i / 8
    profile.append((0.36 + 0.08 * math.cos(a), -0.88 + 0.08 * math.sin(a)))
profile.append((R, 0.22))
# Smooth elliptical shoulder dome up to neck
for i in range(1, 20):
    t = i / 19.0
    a = (math.pi * 0.44) * t
    r = R * math.cos(a)
    z = 0.22 + 0.39 * math.sin(a)
    if r < 0.118:
        break
    profile.append((r, z))
profile.extend([
    (0.118, 0.60),
    (0.118, 0.68),
    (0.132, 0.685),
    (0.132, 0.72),
    (0.0, 0.72),
])
body = make_lathe("BottleBody", profile, segments=80)

# Exact 50%-wide cutaway opening (0.44 / 0.88 = 0.50)
WIN_HW = 0.22
WIN_Z0 = -0.82
WIN_Z1 = 0.12
WIN_CR = 0.055
cutter = make_extruded_rrect("WindowCutter", WIN_HW, WIN_Z0, WIN_Z1, WIN_CR, -1.0, 1.0)
bool_diff(body, cutter)

# Subtle split-edge bevel / smooth shading normal cleanup via edge split
es = body.modifiers.new("EdgeSplit", "EDGE_SPLIT")
es.split_angle = math.radians(38)

# Raised 3D machined bezel frame around sight-glass window
bezel = make_bezel_frame(
    "WindowBezel",
    WIN_HW + 0.032, WIN_Z0 - 0.032, WIN_Z1 + 0.032, WIN_CR + 0.025,
    WIN_HW, WIN_Z0, WIN_Z1, WIN_CR,
    -0.465, -0.34,
)

# Twin 3D chrome mounting bands (boolean-cut by the same window cutter)
bands = []
for idx, bz in enumerate((-0.68, 0.01)):
    br_in = R - 0.005
    br_out = R + 0.028
    bh = 0.044
    bp = [
        (br_in, bz - bh), (br_out - 0.008, bz - bh), (br_out, bz - bh + 0.008),
        (br_out, bz + bh - 0.008), (br_out - 0.008, bz + bh), (br_in, bz + bh),
        (br_in, bz - bh),
    ]
    band = make_lathe(f"Band_{idx}", bp, segments=80)
    bool_diff(band, cutter)
    bes = band.modifiers.new("EdgeSplit", "EDGE_SPLIT")
    bes.split_angle = math.radians(40)
    bands.append(band)

# Remove cutter so it never renders
bpy.data.objects.remove(cutter, do_unlink=True)

# Top valve assembly
valve_parts = []

# Hex nut on neck
bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.115, depth=0.075, location=(0.0, 0.0, 0.755))
hex_nut = bpy.context.active_object
valve_parts.append(hex_nut)

# Central valve block
bpy.ops.mesh.primitive_cylinder_add(vertices=32, radius=0.088, depth=0.22, location=(0.0, 0.0, 0.875))
stem = bpy.context.active_object
for p in stem.data.polygons: p.use_smooth = True
valve_parts.append(stem)

# Valve stem shaft
bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.046, depth=0.08, location=(0.0, 0.0, 1.005))
shaft = bpy.context.active_object
for p in shaft.data.polygons: p.use_smooth = True
valve_parts.append(shaft)

# Knurled round handwheel at top (fluted lathe/gear profile)
bm_w = bmesh.new()
segs = 48
wheel_z0, wheel_z1 = 1.025, 1.095
top_ring, bot_ring = [], []
for i in range(segs):
    a = 2.0 * math.pi * i / segs
    r = 0.185 + (0.018 if i % 2 == 0 else 0.0)
    top_ring.append(bm_w.verts.new((r * math.cos(a), r * math.sin(a), wheel_z1)))
    bot_ring.append(bm_w.verts.new((r * math.cos(a), r * math.sin(a), wheel_z0)))
tc = bm_w.verts.new((0.0, 0.0, wheel_z1 + 0.015))
bc = bm_w.verts.new((0.0, 0.0, wheel_z0))
for i in range(segs):
    j = (i + 1) % segs
    bm_w.faces.new((bot_ring[i], bot_ring[j], top_ring[j], top_ring[i]))
    bm_w.faces.new((top_ring[i], top_ring[j], tc))
    bm_w.faces.new((bot_ring[j], bot_ring[i], bc))
bmesh.ops.recalc_face_normals(bm_w, faces=bm_w.faces)
wheel = make_obj("Handwheel", bm_w, smooth=False)
valve_parts.append(wheel)

# Left horizontal outlet fitting
bpy.ops.mesh.primitive_cylinder_add(vertices=6, radius=0.058, depth=0.09, location=(-0.135, 0.0, 0.86), rotation=(0.0, math.pi * 0.5, 0.0))
outlet = bpy.context.active_object
valve_parts.append(outlet)
bpy.ops.mesh.primitive_cylinder_add(vertices=24, radius=0.042, depth=0.06, location=(-0.195, 0.0, 0.86), rotation=(0.0, math.pi * 0.5, 0.0))
outlet_tip = bpy.context.active_object
valve_parts.append(outlet_tip)

# Right pressure gauge dial stem & chrome bezel housing
bpy.ops.mesh.primitive_cylinder_add(vertices=20, radius=0.036, depth=0.11, location=(0.11, 0.0, 0.86), rotation=(0.0, math.pi * 0.5, 0.0))
dstem = bpy.context.active_object
valve_parts.append(dstem)

DIAL_X, DIAL_Z, DIAL_R = 0.255, 0.86, 0.125
bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=DIAL_R, depth=0.075, location=(DIAL_X, -0.02, DIAL_Z), rotation=(math.pi * 0.5, 0.0, 0.0))
dhousing = bpy.context.active_object
for p in dhousing.data.polygons: p.use_smooth = True
valve_parts.append(dhousing)

# Dial face slightly recessed forward (so crisp face is visible in ortho render)
bpy.ops.mesh.primitive_cylinder_add(vertices=48, radius=DIAL_R * 0.78, depth=0.02, location=(DIAL_X, -0.055, DIAL_Z), rotation=(math.pi * 0.5, 0.0, 0.0))
dface = bpy.context.active_object
for p in dface.data.polygons: p.use_smooth = True

# Subtle bezel torus around dial front
bpy.ops.mesh.primitive_torus_add(
    major_radius=DIAL_R * 0.86, minor_radius=0.018,
    major_segments=48, minor_segments=14,
    location=(DIAL_X, -0.058, DIAL_Z), rotation=(math.pi * 0.5, 0.0, 0.0),
)
dtorus = bpy.context.active_object
for p in dtorus.data.polygons: p.use_smooth = True
valve_parts.append(dtorus)

# ---- Camera ----
cam_data = bpy.data.cameras.new("Cam")
cam_data.type = "ORTHO"
cam_data.ortho_scale = ORTHO_SCALE
cam = bpy.data.objects.new("Cam", cam_data)
cam.location = (0.0, -5.0, CAM_Z)
cam.rotation_euler = (math.pi * 0.5, 0.0, 0.0)
scene.collection.objects.link(cam)
scene.camera = cam

# ---- Helper to build shaders ----
def build_day_materials():
    # Brushed steel + cobalt-blue metallic shoulder/edges (Concept 3 Day look)
    m_body = bpy.data.materials.new("BodyDay")
    nt = m_body.node_tree
    nt.nodes.clear()
    out = nt.nodes.new("ShaderNodeOutputMaterial")
    bsdf = nt.nodes.new("ShaderNodeBsdfPrincipled")
    bsdf.inputs["Metallic"].default_value = 0.92
    bsdf.inputs["Roughness"].default_value = 0.24

    texcoord = nt.nodes.new("ShaderNodeTexCoord")
    sep = nt.nodes.new("ShaderNodeSeparateXYZ")
    nt.links.new(texcoord.outputs["Object"], sep.inputs["Vector"])

    # Grazing factor (blue edges/shoulder, bright brushed steel center)
    lw = nt.nodes.new("ShaderNodeLayerWeight")
    lw.inputs["Blend"].default_value = 0.42
    # Add upper shoulder blue tint using Z
    mr = nt.nodes.new("ShaderNodeMapRange")
    mr.inputs["From Min"].default_value = 0.16
    mr.inputs["From Max"].default_value = 0.48
    mr.clamp = True
    nt.links.new(sep.outputs["Z"], mr.inputs["Value"])

    math_max = nt.nodes.new("ShaderNodeMath")
    math_max.operation = "MAXIMUM"
    nt.links.new(lw.outputs["Facing"], math_max.inputs[0])
    nt.links.new(mr.outputs["Result"], math_max.inputs[1])

    ramp = nt.nodes.new("ShaderNodeValToRGB")
    ramp.color_ramp.elements[0].position = 0.18
    ramp.color_ramp.elements[0].color = (0.76, 0.82, 0.88, 1.0)  # brushed steel
    ramp.color_ramp.elements[1].position = 0.72
    ramp.color_ramp.elements[1].color = (0.09, 0.36, 0.82, 1.0)  # metallic cobalt blue
    nt.links.new(math_max.outputs["Value"], ramp.inputs["Fac"])
    nt.links.new(ramp.outputs["Color"], bsdf.inputs["Base Color"])
    nt.links.new(bsdf.outputs["BSDF"], out.inputs["Surface"])

    # Bright chrome for bezel, bands, valve
    m_chrome = bpy.data.materials.new("ChromeDay")
    bsdf_c = m_chrome.node_tree.nodes["Principled BSDF"]
    bsdf_c.inputs["Base Color"].default_value = (0.86, 0.90, 0.95, 1.0)
    bsdf_c.inputs["Metallic"].default_value = 0.96
    bsdf_c.inputs["Roughness"].default_value = 0.17

    # Crisp off-white dial face
    m_dial = bpy.data.materials.new("DialDay")
    bsdf_d = m_dial.node_tree.nodes["Principled BSDF"]
    bsdf_d.inputs["Base Color"].default_value = (0.93, 0.95, 0.97, 1.0)
    bsdf_d.inputs["Roughness"].default_value = 0.35
    bsdf_d.inputs["Emission Color"].default_value = (0.92, 0.94, 0.96, 1.0)
    bsdf_d.inputs["Emission Strength"].default_value = 0.45

    return m_body, m_chrome, m_dial

def build_night_materials():
    # Dark obsidian gunmetal body
    m_body = bpy.data.materials.new("BodyNight")
    bsdf = m_body.node_tree.nodes["Principled BSDF"]
    bsdf.inputs["Base Color"].default_value = (0.05, 0.08, 0.06, 1.0)
    bsdf.inputs["Metallic"].default_value = 0.92
    bsdf.inputs["Roughness"].default_value = 0.24

    # Dark satin titanium chrome
    m_chrome = bpy.data.materials.new("ChromeNight")
    bsdf_c = m_chrome.node_tree.nodes["Principled BSDF"]
    bsdf_c.inputs["Base Color"].default_value = (0.16, 0.24, 0.19, 1.0)
    bsdf_c.inputs["Metallic"].default_value = 0.94
    bsdf_c.inputs["Roughness"].default_value = 0.19

    # Glowing neon-green dial face
    m_dial = bpy.data.materials.new("DialNight")
    bsdf_d = m_dial.node_tree.nodes["Principled BSDF"]
    bsdf_d.inputs["Base Color"].default_value = (0.20, 1.0, 0.28, 1.0)
    bsdf_d.inputs["Emission Color"].default_value = (0.22, 1.0, 0.30, 1.0)
    bsdf_d.inputs["Emission Strength"].default_value = 1.15
    return m_body, m_chrome, m_dial

def assign(obj, mat):
    obj.data.materials.clear()
    obj.data.materials.append(mat)

def add_light(name, ltype, energy, color, loc, rot_deg, size=2.0):
    ld = bpy.data.lights.new(name, type=ltype)
    ld.energy = energy
    ld.color = color
    if ltype == "AREA":
        ld.size = size
    lo = bpy.data.objects.new(name, ld)
    lo.location = loc
    lo.rotation_euler = tuple(math.radians(a) for a in rot_deg)
    scene.collection.objects.link(lo)
    return lo

def setup_world(color, strength):
    w = bpy.data.worlds.new("W")
    scene.world = w
    bg = w.node_tree.nodes["Background"]
    bg.inputs["Color"].default_value = (*color, 1.0)
    bg.inputs["Strength"].default_value = strength

# ---- Render DAY ----
mb, mc, md = build_day_materials()
assign(body, mb)
assign(bezel, mc)
for b in bands: assign(b, mc)
for vp in valve_parts: assign(vp, mc)
assign(dface, md)

setup_world((0.28, 0.34, 0.44), 1.1)
lights = [
    add_light("Key", "AREA", 180, (1.0, 1.0, 1.0), (-2.2, -3.2, 1.6), (68, 0, -34), 2.2),
    add_light("RimR", "AREA", 220, (0.88, 0.94, 1.0), (2.4, -1.6, 0.8), (82, 0, 56), 1.8),
    add_light("RimL", "AREA", 110, (0.75, 0.88, 1.0), (-2.6, -1.2, -0.3), (95, 0, -68), 1.6),
    add_light("Top", "AREA", 95, (1.0, 1.0, 1.0), (0.0, -1.4, 3.0), (26, 0, 0), 2.5),
]
scene.render.filepath = out_day
bpy.ops.render.render(write_still=True)

# ---- Render NIGHT ----
for lo in lights:
    bpy.data.objects.remove(lo, do_unlink=True)
mb, mc, md = build_night_materials()
assign(body, mb)
assign(bezel, mc)
for b in bands: assign(b, mc)
for vp in valve_parts: assign(vp, mc)
assign(dface, md)

setup_world((0.02, 0.06, 0.03), 0.7)
add_light("KeyN", "AREA", 90, (0.78, 0.95, 0.82), (-1.4, -3.6, 1.4), (72, 0, -22), 2.4)
add_light("RimGN_R", "AREA", 360, (0.18, 1.0, 0.25), (2.2, -1.1, 0.4), (86, 0, 62), 2.0)
add_light("RimGN_L", "AREA", 310, (0.18, 1.0, 0.25), (-2.2, -1.1, 0.3), (86, 0, -62), 2.0)
add_light("TopGN", "AREA", 140, (0.25, 1.0, 0.32), (0.0, -1.2, 2.8), (28, 0, 0), 2.0)

scene.render.filepath = out_night
bpy.ops.render.render(write_still=True)
print("BLENDER_RENDERS_OK")
"""


def flood_outside(solid):
    h, w = solid.shape
    outside = np.zeros_like(solid)
    q = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not solid[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not solid[y, x] and not outside[y, x]:
                outside[y, x] = True
                q.append((y, x))
    while q:
        y, x = q.popleft()
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < h and 0 <= nx < w and not solid[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                q.append((ny, nx))
    return outside


def find_window_mask(alpha_512):
    """Return boolean mask of the largest enclosed transparent region (sight-glass window)."""
    solid = alpha_512 >= 128
    outside = flood_outside(solid)
    inside = ~solid & ~outside
    h, w = inside.shape
    label = np.zeros(inside.shape, dtype=np.int32)
    best_id, best_count = 0, 0
    cur = 0
    for y in range(h):
        for x in range(w):
            if inside[y, x] and label[y, x] == 0:
                cur += 1
                q = deque([(y, x)])
                label[y, x] = cur
                cnt = 0
                while q:
                    cy, cx = q.popleft()
                    cnt += 1
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < h and 0 <= nx < w and inside[ny, nx] and label[ny, nx] == 0:
                            label[ny, nx] = cur
                            q.append((ny, nx))
                if cnt > best_count:
                    best_count = cnt
                    best_id = cur
    return (label == best_id), outside


def draw_dial_markings(img, is_night):
    cx, cy = world_to_px(DIAL_X, DIAL_Z)
    r_px = (DIAL_R * 0.72 / ORTHO_SCALE) * RENDER_SIDE
    overlay = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(overlay)
    import math
    tick_col = (14, 42, 18, 235) if is_night else (24, 32, 46, 230)
    for i in range(9):
        ang = math.radians(140 + i * (260 / 8))
        r0 = r_px * (0.64 if i % 2 == 0 else 0.73)
        r1 = r_px * 0.90
        d.line(
            (cx + r0 * math.cos(ang), cy + r0 * math.sin(ang),
             cx + r1 * math.cos(ang), cy + r1 * math.sin(ang)),
            fill=tick_col, width=2 if i % 2 == 0 else 1,
        )
    # Needle pointing toward ~70% high pressure
    nang = math.radians(140 + 0.72 * 260)
    nx, ny = cx + r_px * 0.70 * math.cos(nang), cy + r_px * 0.70 * math.sin(nang)
    bx, by = cx - r_px * 0.16 * math.cos(nang), cy - r_px * 0.16 * math.sin(nang)
    needle_col = (10, 32, 14, 255) if is_night else (215, 38, 32, 255)
    d.line((bx, by, nx, ny), fill=needle_col, width=3)
    d.ellipse((cx - 3.2, cy - 3.2, cx + 3.2, cy + 3.2), fill=tick_col)
    img.alpha_composite(overlay)


def draw_nos_badge(img, is_night):
    """Crisp slanted racing 'NOS' arrow logo on the upper cylinder above the window."""
    # Place centered at X=0, Z=0.335 (above window bezel top Z=0.152)
    cx, cy = world_to_px(0.0, 0.34)
    scale = 1.0  # tuned at 512x512

    def pt(x, y):
        # Slight racing forward slant
        sx = x - y * 0.24
        return (cx + sx * scale, cy + y * scale)

    layer = Image.new("RGBA", img.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(layer)

    # Stroke polygons for bold italic N, O, S + forward arrow across top
    stroke_col = (14, 48, 128, 255) if not is_night else (8, 52, 14, 255)
    fill_col = (246, 250, 255, 255) if not is_night else (56, 255, 76, 255)

    # Top bar + arrowhead emerging from top of N
    arrow_shaft = [pt(-56, -24), pt(40, -24), pt(40, -30), pt(62, -19.5), pt(40, -9), pt(40, -15), pt(-47, -15)]
    n_left = [pt(-56, 22), pt(-46, 22), pt(-46, -24), pt(-56, -24)]
    n_diag = [pt(-48, -22), pt(-38, -22), pt(-14, 22), pt(-24, 22)]
    n_right = [pt(-24, 22), pt(-14, 22), pt(-14, -12), pt(-24, -12)]

    # Blocky racing O
    o_outer = [pt(-4, -9), pt(24, -9), pt(24, 22), pt(-4, 22)]
    o_inner = [pt(5, 0), pt(15, 0), pt(15, 13), pt(5, 13)]

    # Blocky racing S
    s_top = [pt(32, -9), pt(58, -9), pt(58, 0), pt(32, 0)]
    s_left = [pt(32, -9), pt(41, -9), pt(41, 10), pt(32, 10)]
    s_mid = [pt(32, 2), pt(58, 2), pt(58, 10), pt(32, 10)]
    s_right = [pt(49, 2), pt(58, 2), pt(58, 22), pt(49, 22)]
    s_bot = [pt(32, 14), pt(58, 14), pt(58, 22), pt(32, 22)]

    # Dark outline halo via slightly dilated alpha
    fill_mask = Image.new("L", img.size, 0)
    dm = ImageDraw.Draw(fill_mask)
    for poly in (arrow_shaft, n_left, n_diag, n_right, o_outer, s_top, s_left, s_mid, s_right, s_bot):
        dm.polygon(poly, fill=255)
    dm.polygon(o_inner, fill=0)

    if is_night:
        glow_mask = fill_mask.filter(ImageFilter.GaussianBlur(radius=6.0))
        glow_arr = np.zeros((img.size[1], img.size[0], 4), dtype=np.uint8)
        glow_arr[..., 0] = 48
        glow_arr[..., 1] = 255
        glow_arr[..., 2] = 64
        glow_arr[..., 3] = np.clip(np.asarray(glow_mask, np.float32) * 1.15, 0, 220).astype(np.uint8)
        img.alpha_composite(Image.fromarray(glow_arr, "RGBA"))
    else:
        # Subtle dark bevel shadow for daylight contrast
        sh = fill_mask.filter(ImageFilter.GaussianBlur(radius=2.5))
        sh_arr = np.zeros((img.size[1], img.size[0], 4), dtype=np.uint8)
        sh_arr[..., 0] = 6
        sh_arr[..., 1] = 20
        sh_arr[..., 2] = 52
        sh_arr[..., 3] = np.clip(np.asarray(sh, np.float32) * 0.65, 0, 170).astype(np.uint8)
        sh_img = Image.fromarray(sh_arr, "RGBA")
        img.alpha_composite(sh_img, dest=(1, 2))

    # Crisp 2-px border
    border_mask = fill_mask.filter(ImageFilter.MaxFilter(5))
    b_arr = np.zeros((img.size[1], img.size[0], 4), dtype=np.uint8)
    b_arr[..., 0], b_arr[..., 1], b_arr[..., 2] = stroke_col[:3]
    b_arr[..., 3] = np.asarray(border_mask, dtype=np.uint8)
    img.alpha_composite(Image.fromarray(b_arr, "RGBA"))

    # Crisp inner fill
    f_arr = np.zeros((img.size[1], img.size[0], 4), dtype=np.uint8)
    f_arr[..., 0], f_arr[..., 1], f_arr[..., 2] = fill_col[:3]
    f_arr[..., 3] = np.asarray(fill_mask, dtype=np.uint8)
    img.alpha_composite(Image.fromarray(f_arr, "RGBA"))


def apply_glass_sheen(img, win_mask, is_night):
    """Paint subtle translucent glass reflection & inner shadow strictly inside win_mask.
    Hard invariant: every pixel inside win_mask keeps alpha <= 64 (well below SOLID=128).
    """
    arr = np.array(img, dtype=np.float32)
    ys, xs = np.where(win_mask)
    if len(ys) == 0:
        return img
    x0, x1 = xs.min(), xs.max()
    y0, y1 = ys.min(), ys.max()
    w = max(1, x1 - x0)

    # Subtle glass tint & vertical specular streak on left side of sight glass
    glass_rgb = np.zeros((RENDER_SIDE, RENDER_SIDE, 3), dtype=np.float32)
    glass_a = np.zeros((RENDER_SIDE, RENDER_SIDE), dtype=np.float32)

    u = (np.arange(RENDER_SIDE, dtype=np.float32)[None, :] - x0) / w
    streak1 = np.exp(-((u - 0.19) / 0.065) ** 2) * 34.0
    streak2 = np.exp(-((u - 0.34) / 0.025) ** 2) * 18.0
    streak = streak1 + streak2

    # Inner recessed perimeter shadow (distance from non-window edge)
    pil_m = Image.fromarray((win_mask * 255).astype(np.uint8))
    blur_m = np.asarray(pil_m.filter(ImageFilter.GaussianBlur(radius=4.5)), dtype=np.float32) / 255.0
    edge_dark = np.clip((0.92 - blur_m) / 0.42, 0.0, 1.0) * 44.0

    # Faint dark glass backing so empty bar still looks recessed
    base_a = 18.0
    tint_rgb = np.array([14, 30, 18], np.float32) if is_night else np.array([16, 26, 40], np.float32)
    hl_rgb = np.array([170, 255, 185], np.float32) if is_night else np.array([235, 245, 255], np.float32)

    total_a = np.clip(base_a + edge_dark + streak, 0.0, 62.0)
    hl_w = np.clip(streak / np.maximum(total_a, 1.0), 0.0, 1.0)[..., None]
    glass_rgb = tint_rgb[None, None, :] * (1.0 - hl_w) + hl_rgb[None, None, :] * hl_w
    glass_a = np.where(win_mask, total_a, 0.0)

    # Composite inside win_mask and enforce hard alpha cap <= 64
    src_a = glass_a / 255.0
    dst_a = arr[..., 3] / 255.0
    out_a = src_a + dst_a * (1.0 - src_a)
    for c in range(3):
        num = glass_rgb[..., c] * src_a + arr[..., c] * dst_a * (1.0 - src_a)
        arr[..., c] = np.where(win_mask, np.where(out_a > 1e-5, num / np.maximum(out_a, 1e-5), 0.0), arr[..., c])
    arr[..., 3] = np.where(win_mask, np.minimum(out_a * 255.0, 62.0), arr[..., 3])
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), "RGBA")


def add_night_outer_glow(img, outside_mask):
    """Composite soft neon-green outer bloom strictly outside the bottle silhouette."""
    alpha = np.asarray(img.getchannel("A"), dtype=np.float32)
    # Build solid silhouette (bottle + window filled) so glow radiates only outward
    sil = (~outside_mask).astype(np.uint8) * 255
    sil_img = Image.fromarray(sil, "L")
    glow_tight = np.asarray(sil_img.filter(ImageFilter.GaussianBlur(radius=6.0)), dtype=np.float32)
    glow_wide = np.asarray(sil_img.filter(ImageFilter.GaussianBlur(radius=15.0)), dtype=np.float32)
    glow_a = np.clip(glow_tight * 0.60 + glow_wide * 0.42, 0.0, 200.0)
    glow_a = np.where(outside_mask, glow_a, 0.0)

    glow = np.zeros((RENDER_SIDE, RENDER_SIDE, 4), dtype=np.uint8)
    glow[..., 0] = 48
    glow[..., 1] = 255
    glow[..., 2] = 64
    glow[..., 3] = glow_a.astype(np.uint8)
    bg = Image.fromarray(glow, "RGBA")
    bg.alpha_composite(img)
    return bg


def main():
    NITRO_DIR.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory() as tmp:
        raw_day = Path(tmp) / "raw_day.png"
        raw_night = Path(tmp) / "raw_night.png"
        script_path = Path(tmp) / "render_nitro.py"
        script_path.write_text(BLENDER_SCRIPT)
        res = subprocess.run(
            ["blender", "-b", "-P", str(script_path), "--", str(raw_day), str(raw_night)],
            capture_output=True, text=True,
        )
        if res.returncode != 0 or "BLENDER_RENDERS_OK" not in res.stdout:
            print(res.stdout[-2000:])
            print(res.stderr[-2000:])
            raise SystemExit(f"Blender failed with code {res.returncode}")

        day = Image.open(raw_day).convert("RGBA")
        night = Image.open(raw_night).convert("RGBA")

    # Find exact 50%-wide cutaway window mask & exterior from raw day alpha
    day_alpha = np.asarray(day.getchannel("A"))
    win_mask, outside_mask = find_window_mask(day_alpha)
    wy, wx = np.where(win_mask)
    by, bx = np.where(~outside_mask)
    win_w = wx.max() - wx.min() + 1
    body_w = bx.max() - bx.min() + 1
    print(f"512px window width: {win_w}px, total silhouette width: {body_w}px, ratio={win_w/body_w:.3f}")
    print(f"Window rows: {wy.min()}..{wy.max()} (raw transparent pixels in window: {(day_alpha[win_mask] == 0).sum()}/{win_mask.sum()})")

    # Post-pass: dial markings + NOS badge + subtle translucent glass sheen + night glow
    draw_dial_markings(day, is_night=False)
    draw_nos_badge(day, is_night=False)
    day = apply_glass_sheen(day, win_mask, is_night=False)

    draw_dial_markings(night, is_night=True)
    draw_nos_badge(night, is_night=True)
    night = apply_glass_sheen(night, win_mask, is_night=True)
    night = add_night_outer_glow(night, outside_mask)

    day_out = day.resize((OUT_SIDE, OUT_SIDE), Image.LANCZOS)
    night_out = night.resize((OUT_SIDE, OUT_SIDE), Image.LANCZOS)
    day_out.save(NITRO_DIR / "nos-bottle-day.png", optimize=True)
    night_out.save(NITRO_DIR / "nos-bottle-night.png", optimize=True)
    print(f"Saved {NITRO_DIR / 'nos-bottle-day.png'} and nos-bottle-night.png ({OUT_SIDE}x{OUT_SIDE})")


if __name__ == "__main__":
    main()
