#!/usr/bin/env python3
"""Blender generator for Raceway #1 custom assets:
  1. assets/textures/raceway1_seats_blue_white.png  (6-seat row of contoured
     molded plastic bucket seats alternating light blue and white, matching the
     user's green reference photo, rendered with glossy highlights & soft AO)
  2. assets/objects/fachwerk_house_a.mesh  (2-story gabled Eifel timber-frame house)
  3. assets/objects/fachwerk_house_b.mesh  (ochre cottage w/ half-hipped slate roof)
  4. assets/objects/fachwerk_inn.mesh      (long German Gasthof/Inn w/ twin dormers)

Run headless:
    blender -b -P tools/make_raceway1_assets.py
"""
import math
from pathlib import Path

import bmesh
import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parent.parent
OUT_TEX = ROOT / "assets" / "textures"
OUT_OBJ = ROOT / "assets" / "objects"


def clear_scene():
    bpy.ops.wm.read_factory_settings(use_empty=True)


def make_mat(name, rgba, roughness=0.45, specular=0.5, metallic=0.0):
    m = bpy.data.materials.new(name)
    m.use_nodes = True
    bsdf = m.node_tree.nodes.get("Principled BSDF")
    bsdf.inputs["Base Color"].default_value = rgba
    bsdf.inputs["Roughness"].default_value = roughness
    if "Specular IOR Level" in bsdf.inputs:
        bsdf.inputs["Specular IOR Level"].default_value = specular
    bsdf.inputs["Metallic"].default_value = metallic
    return m


def build_bucket_seat_mesh(name="BucketSeat"):
    """Build a smooth contoured molded plastic stadium seat matching reference image."""
    # Profile spine in (y_depth, z_height) from front rolled lip -> seat pan -> curved backrest -> top rim
    spine = [
        (-0.22, 0.00, 0.00),  # tucked bottom front
        (-0.25, 0.05, 0.04),  # front rolled lip
        (-0.21, 0.08, 0.08),  # front crown
        (-0.08, 0.05, 0.14),  # seat pan scoop
        ( 0.08, 0.06, 0.16),  # rear seat pan
        ( 0.15, 0.12, 0.15),  # lumbar bend
        ( 0.19, 0.24, 0.12),  # lower back
        ( 0.22, 0.36, 0.08),  # mid back
        ( 0.24, 0.44, 0.04),  # upper shoulder
        ( 0.24, 0.48, 0.00),  # top rounded rim
    ]
    n_u = 13  # across seat width
    w_half = 0.23
    thick = 0.022
    bm = bmesh.new()

    front_grid = []
    back_grid = []
    for ri, (py, pz, cup) in enumerate(spine):
        f_row, b_row = [], []
        # Taper slightly narrower toward top of backrest for rounded stadium silhouette
        t_top = ri / (len(spine) - 1)
        row_w = w_half * (1.0 - 0.16 * max(0.0, t_top - 0.55) / 0.45)
        # Round top corners smoothly
        top_drop = 0.045 * (1.0 if ri == len(spine) - 1 else (0.45 if ri == len(spine) - 2 else 0.0))
        for ui in range(n_u):
            s = (ui / (n_u - 1)) * 2.0 - 1.0  # -1..1
            x = s * row_w
            # Side wing wrap-forward on backrest & subtle front thigh bolsters
            wing_y = -cup * (s * s) * 0.42
            # Recessed vertical center rib panel in backrest (matches reference!)
            rib_y = 0.0
            if 5 <= ri <= 8 and abs(s) < 0.28:
                rib_y = 0.012 * (1.0 - (s / 0.28) ** 2)
            # Subtle front lip wave
            lip_z = 0.0
            if ri in (1, 2):
                lip_z = -0.008 * math.cos(s * math.pi)
            z = pz - top_drop * (s * s) + lip_z
            y = py + wing_y + rib_y
            f_row.append(bm.verts.new((x, y, z)))
            b_row.append(bm.verts.new((x, y + thick, z - 0.008 if ri < 4 else z)))
        front_grid.append(f_row)
        back_grid.append(b_row)

    for r in range(len(spine) - 1):
        for u in range(n_u - 1):
            bm.faces.new((front_grid[r][u], front_grid[r][u + 1], front_grid[r + 1][u + 1], front_grid[r + 1][u]))
            bm.faces.new((back_grid[r][u + 1], back_grid[r][u], back_grid[r + 1][u], back_grid[r + 1][u + 1]))
    # Stitch outer rim (top, bottom, left, right)
    for u in range(n_u - 1):
        bm.faces.new((front_grid[-1][u], front_grid[-1][u + 1], back_grid[-1][u + 1], back_grid[-1][u]))
        bm.faces.new((back_grid[0][u], back_grid[0][u + 1], front_grid[0][u + 1], front_grid[0][u]))
    for r in range(len(spine) - 1):
        bm.faces.new((back_grid[r][0], front_grid[r][0], front_grid[r + 1][0], back_grid[r + 1][0]))
        bm.faces.new((front_grid[r][-1], back_grid[r][-1], back_grid[r + 1][-1], front_grid[r + 1][-1]))

    bmesh.ops.recalc_face_normals(bm, faces=bm.faces)
    me = bpy.data.meshes.new(name)
    bm.to_mesh(me)
    bm.free()
    for p in me.polygons:
        p.use_smooth = True
    return me


def render_blue_white_seats():
    clear_scene()
    scene = bpy.context.scene
    for eng in ("BLENDER_EEVEE", "BLENDER_EEVEE_NEXT", "CYCLES"):
        try:
            scene.render.engine = eng
            break
        except Exception:
            continue
    scene.render.resolution_x = 512
    scene.render.resolution_y = 256
    scene.render.resolution_percentage = 100
    scene.render.film_transparent = False
    scene.render.image_settings.file_format = 'PNG'
    scene.view_settings.view_transform = 'Standard'
    if hasattr(scene, "eevee") and hasattr(scene.eevee, "taa_render_samples"):
        scene.eevee.taa_render_samples = 32
    if hasattr(scene, "cycles"):
        scene.cycles.samples = 32

    mat_blue = make_mat("SeatBlue", (0.14, 0.56, 0.90, 1.0), roughness=0.22, specular=0.72)
    mat_white = make_mat("SeatWhite", (0.88, 0.91, 0.95, 1.0), roughness=0.24, specular=0.68)
    mat_conc = make_mat("Concrete", (0.40, 0.42, 0.45, 1.0), roughness=0.88, specular=0.15)
    mat_dark = make_mat("RiserShadow", (0.20, 0.22, 0.25, 1.0), roughness=0.92, specular=0.10)

    # Concrete terrace deck + rear riser behind the 6 seats
    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.08, -0.14))
    deck = bpy.context.active_object
    deck.scale = (4.2, 0.90, 0.28)
    deck.data.materials.append(mat_conc)

    bpy.ops.mesh.primitive_cube_add(size=1.0, location=(0.0, 0.34, 0.36))
    wall = bpy.context.active_object
    wall.scale = (4.2, 0.14, 0.85)
    wall.data.materials.append(mat_dark)

    seat_me = build_bucket_seat_mesh("BucketSeatProto")
    # 6 molded plastic bucket seats alternating light blue & white (tight clean row)
    spacing = 0.52
    n_seats = 6
    x_start = -0.5 * (n_seats - 1) * spacing
    for i in range(n_seats):
        obj = bpy.data.objects.new(f"Seat_{i}", seat_me.copy())
        obj.location = (x_start + i * spacing, 0.0, 0.0)
        obj.data.materials.append(mat_blue if (i % 2 == 0) else mat_white)
        bpy.context.collection.objects.link(obj)

    # Lighting: bright clean daylight + crisp top specular rim for glossy molded plastic feel
    scene.world = bpy.data.worlds.new("World")
    scene.world.use_nodes = True
    bg = scene.world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.76, 0.82, 0.90, 1.0)
        bg.inputs["Strength"].default_value = 0.9

    for name, energy, col, rot in [
        ("Sun", 3.0, (1.0, 0.97, 0.92), (48, 0, -28)),
        ("Fill", 1.1, (0.78, 0.88, 1.0), (110, 0, 155)),
        ("TopSpec", 1.6, (1.0, 1.0, 1.0), (15, 0, 0)),
    ]:
        ld = bpy.data.lights.new(name, type='SUN')
        ld.energy = energy
        ld.color = col
        lo = bpy.data.objects.new(name, ld)
        lo.rotation_euler = tuple(math.radians(a) for a in rot)
        bpy.context.collection.objects.link(lo)

    cam_d = bpy.data.cameras.new("SeatCam")
    cam_d.type = 'ORTHO'
    cam_d.ortho_scale = 3.12  # exactly spans 6 * 0.52m so it tiles seamlessly!
    cam = bpy.data.objects.new("SeatCam", cam_d)
    cam.location = (0.0, -4.0, 1.05)
    cam.rotation_euler = (math.radians(78.0), 0.0, 0.0)
    bpy.context.collection.objects.link(cam)
    scene.camera = cam

    out_p = OUT_TEX / "raceway1_seats_blue_white.png"
    scene.render.filepath = str(out_p)
    bpy.ops.render.render(write_still=True)
    print(f"[RW1-ASSETS] rendered {out_p.name}")


# ---------------------------------------------------------------------------
# Lean nfs3-model 1 German Timber-Frame Houses (Fachwerkhäuser)
# Texture atlas layout (512x512, 2x2 quadrants + sub-strips):
#   TL (u: 0.00..0.50, v: 0.00..0.50): Cream/ochre half-timbered upper wall w/ windows & shutters
#   TR (u: 0.50..1.00, v: 0.00..0.50): Red clay / dark slate roof tiles w/ eaves shadow
#   BL (u: 0.00..0.50, v: 0.50..1.00): Stone ground-floor plinth w/ wooden door & arched window
#   BR (u: 0.50..1.00, v: 0.50..1.00): Timber gable triangle wall w/ attic window & dark oak beams
# Note: in nfs3-model 1, v=0 is TOP of PNG, v=1 is BOTTOM of PNG.
# ---------------------------------------------------------------------------

class ModelWriter:
    def __init__(self):
        self.verts = []
        self.tris = []

    def v(self, x, y, z, u, v, shade=1.0):
        idx = len(self.verts)
        self.verts.append((round(x, 4), round(y, 4), round(z, 4), round(u, 4), round(v, 4), round(shade, 3)))
        return idx

    def quad(self, p0, p1, p2, p3, uv_rect, shade=1.0, flip_u=False, u_rep=1.0, v_rep=1.0):
        u0, v0, u1, v1 = uv_rect
        # Pack UV safely inside quadrant margin
        du = (u1 - u0) * 0.015
        dv = (v1 - v0) * 0.015
        u0, v0, u1, v1 = u0 + du, v0 + dv, u1 - du, v1 - dv
        if flip_u:
            ua, ub = u1, u0
        else:
            ua, ub = u0, u1
        # Keep UVs clamped inside atlas cell so texblocks share cleanly!
        a = self.v(*p0, ua, v1, shade)
        b = self.v(*p1, ub, v1, shade)
        c = self.v(*p2, ub, v0, shade)
        d = self.v(*p3, ua, v0, shade)
        self.tris.append((a, b, c, 0))
        self.tris.append((a, c, d, 0))

    def tri(self, p0, p1, p2, uv0, uv1, uv2, shade=1.0):
        a = self.v(*p0, *uv0, shade)
        b = self.v(*p1, *uv1, shade)
        c = self.v(*p2, *uv2, shade)
        self.tris.append((a, b, c, 0))

    def box(self, cx, y0, cz, w, h, d, uv_side, uv_top, uv_bot=None, shade=1.0, shade_side=0.88):
        hx, hz = w * 0.5, d * 0.5
        y1 = y0 + h
        # Front (+Z), Back (-Z), Right (+X), Left (-X)
        self.quad((cx - hx, y0, cz + hz), (cx + hx, y0, cz + hz), (cx + hx, y1, cz + hz), (cx - hx, y1, cz + hz), uv_side, shade)
        self.quad((cx + hx, y0, cz - hz), (cx - hx, y0, cz - hz), (cx - hx, y1, cz - hz), (cx + hx, y1, cz - hz), uv_side, shade * 0.82)
        self.quad((cx + hx, y0, cz + hz), (cx + hx, y0, cz - hz), (cx + hx, y1, cz - hz), (cx + hx, y1, cz + hz), uv_side, shade_side)
        self.quad((cx - hx, y0, cz - hz), (cx - hx, y0, cz + hz), (cx - hx, y1, cz + hz), (cx - hx, y1, cz - hz), uv_side, shade_side * 0.92)
        if uv_top:
            self.quad((cx - hx, y1, cz + hz), (cx + hx, y1, cz + hz), (cx + hx, y1, cz - hz), (cx - hx, y1, cz - hz), uv_top, shade * 1.04)

    def write(self, path: Path, comment: str):
        lines = ["nfs3-model 1", f"# {comment}"]
        for x, y, z, u, v, sh in self.verts:
            lines.append(f"v {x} {y} {z} {u} {v} {sh}")
        for a, b, c, lod in self.tris:
            lines.append(f"t {a} {b} {c} {lod}")
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        print(f"[RW1-ASSETS] wrote {path.name}: {len(self.verts)} verts, {len(self.tris)} tris")


UV_UPPER = (0.0, 0.0, 0.5, 0.5)
UV_ROOF  = (0.5, 0.0, 1.0, 0.5)
UV_BASE  = (0.0, 0.5, 0.5, 1.0)
UV_GABLE = (0.5, 0.5, 1.0, 1.0)


def build_fachwerk_house(path: Path, width: float, depth: float, h_base: float, h_upper: float, h_roof: float,
                         overhang_u: float = 0.28, eave: float = 0.65, dormers: int = 0, label: str = "Fachwerk"):
    m = ModelWriter()
    # Ground floor stone plinth
    m.box(0.0, 0.0, 0.0, width, h_base, depth, UV_BASE, None, shade=0.95, shade_side=0.86)
    # Slightly cantilevered traditional timber-frame upper story!
    uw, ud = width + overhang_u * 2.0, depth + overhang_u * 2.0
    m.box(0.0, h_base, 0.0, uw, h_upper, ud, UV_UPPER, None, shade=1.0, shade_side=0.90)

    # Steep pitched gabled roof + gable triangles on left (-X) and right (+X) ends
    y_eave = h_base + h_upper
    y_ridge = y_eave + h_roof
    hx, hz = uw * 0.5, ud * 0.5
    rx, rz = hx + eave, hz + eave
    # Front roof slope (+Z)
    m.quad((-rx, y_eave - 0.18, rz), (rx, y_eave - 0.18, rz), (rx, y_ridge, 0.0), (-rx, y_ridge, 0.0), UV_ROOF, shade=1.02)
    # Back roof slope (-Z)
    m.quad((rx, y_eave - 0.18, -rz), (-rx, y_eave - 0.18, -rz), (-rx, y_ridge, 0.0), (rx, y_ridge, 0.0), UV_ROOF, shade=0.82)
    # Gable triangles (+X and -X)
    m.tri((hx, y_eave, hz), (hx, y_eave, -hz), (hx, y_ridge, 0.0), (0.52, 0.98), (0.98, 0.98), (0.75, 0.52), shade=0.94)
    m.tri((-hx, y_eave, -hz), (-hx, y_eave, hz), (-hx, y_ridge, 0.0), (0.52, 0.98), (0.98, 0.98), (0.75, 0.52), shade=0.86)
    # Brick chimney near ridge
    m.box(width * 0.24, y_ridge - 0.8, -depth * 0.14, 0.85, 2.0, 0.85, UV_BASE, UV_ROOF, shade=0.88)

    # Optional gabled dormer windows facing front (+Z) for the Gasthof/Inn & Cottage
    if dormers > 0:
        for di in range(dormers):
            dx = 0.0 if dormers == 1 else (-width * 0.24 + di * width * 0.48)
            dy = y_eave + h_roof * 0.22
            dz = hz * 0.62
            dw, dh, dd = 2.1, 1.85, 1.8
            m.box(dx, dy, dz, dw, dh, dd, UV_GABLE, UV_ROOF, shade=0.98)
            # Small pitched dormer cap
            m.quad((dx - dw * 0.6, dy + dh - 0.05, dz + dd * 0.6), (dx, dy + dh + 0.9, dz + dd * 0.6),
                   (dx, dy + dh + 0.9, dz - dd * 0.6), (dx - dw * 0.6, dy + dh - 0.05, dz - dd * 0.6), UV_ROOF, shade=0.96)
            m.quad((dx, dy + dh + 0.9, dz + dd * 0.6), (dx + dw * 0.6, dy + dh - 0.05, dz + dd * 0.6),
                   (dx + dw * 0.6, dy + dh - 0.05, dz - dd * 0.6), (dx, dy + dh + 0.9, dz - dd * 0.6), UV_ROOF, shade=0.88)

    m.write(path, label)


def main():
    OUT_TEX.mkdir(parents=True, exist_ok=True)
    OUT_OBJ.mkdir(parents=True, exist_ok=True)
    render_blue_white_seats()
    build_fachwerk_house(OUT_OBJ / "fachwerk_house_a.mesh", 10.5, 8.2, 3.2, 3.3, 4.4, 0.28, 0.65, dormers=0, label="Eifel timber-frame house A")
    build_fachwerk_house(OUT_OBJ / "fachwerk_house_b.mesh",  9.2, 7.6, 2.9, 3.1, 4.2, 0.24, 0.60, dormers=1, label="Eifel ochre Fachwerk cottage B")
    build_fachwerk_house(OUT_OBJ / "fachwerk_inn.mesh",     20.0, 9.4, 3.5, 3.6, 5.2, 0.35, 0.78, dormers=2, label="German Gasthof / Inn")
    print("[RW1-ASSETS] COMPLETE")


if __name__ == "__main__":
    main()
