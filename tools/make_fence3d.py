"""Build all 14 low-poly 3D fence and railing archetypes in Blender (assets/trees/fence_*.mesh).

    blender -b -P tools/make_fence3d.py

Outputs `nfs3-model 1` files with:
    x in [-1, 1] along the fence bay (half bay width)
    y in [0, 1]  from ground to fence top (scaled by quad height)
    z            thickness in units of fence height (never fattens on long quads)
    u, v         in [0, 1] matching tools/make_fence_pictures.py atlases (v down)
    shade        baked directional + height shading (0.55..1.18)
    lod          0 for all primary silhouette geometry, 1 for small caps/brackets/finials
"""
import math
import os
import sys

import bpy
import bmesh
from mathutils import Matrix, Vector

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
OUT = os.path.join(os.path.dirname(HERE), "assets", "trees")


class MeshBuilder:
    """Collects Blender bmesh geometry tagged with UV region and LOD level."""

    def __init__(self, title):
        self.title = title
        self.verts = []
        self.tris = []
        self._index = {}

    def _add_vert(self, bx, by, bz, u, v, shade):
        # Convert Blender (x, y-depth, z-up) -> nfs3-model (x, y-up, z-depth)
        key = (round(bx, 4), round(bz, 4), round(by, 4),
               round(max(0.0, min(1.0, u)), 4),
               round(max(0.0, min(1.0, v)), 4),
               round(max(0.45, min(1.22, shade)), 3))
        idx = self._index.get(key)
        if idx is None:
            idx = len(self.verts)
            self._index[key] = idx
            self.verts.append(key)
        return idx

    def _shade(self, bz, normal):
        # Subtle directional lighting: brighter on top/upward faces, grounded darker near y=0
        top = 0.14 * max(0.0, normal.z) - 0.12 * max(0.0, -normal.z)
        side = 0.05 * abs(normal.y) + 0.02 * abs(normal.x)
        height_ao = 0.84 + 0.22 * max(0.0, min(1.0, bz))
        return max(0.55, min(1.18, height_ao + top + side))

    def add_bm(self, bm, uv_rect=(0.02, 0.02, 0.98, 0.98), uv_scale=(1.0, 1.0),
               uv_axis="xz", lod=0, shade_mul=1.0, double_sided=False):
        bmesh.ops.triangulate(bm, faces=bm.faces[:])
        bm.normal_update()
        u0, v0, u1, v1 = uv_rect
        uw, vh = u1 - u0, v1 - v0
        sx, sy = uv_scale
        for f in bm.faces:
            n = f.normal
            ids = []
            for loop in f.loops:
                co = loop.vert.co
                if uv_axis == "xz":
                    ru = (co.x * 0.5 + 0.5) * sx
                    rv = (1.0 - co.z) * sy
                elif uv_axis == "yz":
                    ru = (co.y * 2.0 + 0.5) * sx
                    rv = (1.0 - co.z) * sy
                elif uv_axis == "xy":
                    ru = (co.x * 0.5 + 0.5) * sx
                    rv = (co.y * 2.0 + 0.5) * sy
                else:
                    ru = (co.x * 0.5 + 0.5) * sx
                    rv = (1.0 - co.z) * sy
                # Tile/wrap nicely inside uv_rect
                ru = ru - math.floor(ru) if ru > 1.0 or ru < 0.0 else ru
                rv = rv - math.floor(rv) if rv > 1.0 or rv < 0.0 else rv
                u = u0 + uw * ru
                v = v0 + vh * rv
                s = self._shade(co.z, n) * shade_mul
                ids.append(self._add_vert(co.x, co.y, co.z, u, v, s))
            self.tris.append((ids[0], ids[1], ids[2], lod))
            if double_sided:
                self.tris.append((ids[0], ids[2], ids[1], lod))
        bm.free()

    def box(self, cx, cy, cz, hx, hy, hz, bevel=0.0, uv_rect=(0.02, 0.02, 0.98, 0.98),
            uv_scale=(1.0, 1.0), uv_axis="xz", lod=0, shade_mul=1.0):
        bm = bmesh.new()
        bmesh.ops.create_cube(bm, size=1.0)
        bmesh.ops.scale(bm, vec=(hx * 2.0, hy * 2.0, hz * 2.0), verts=bm.verts[:])
        if bevel > 0.0:
            bmesh.ops.bevel(bm, geom=bm.edges[:], offset=bevel, segments=1,
                            affect='EDGES', clamp_overlap=True)
        bmesh.ops.translate(bm, vec=(cx, cy, cz), verts=bm.verts[:])
        self.add_bm(bm, uv_rect=uv_rect, uv_scale=uv_scale, uv_axis=uv_axis, lod=lod, shade_mul=shade_mul)

    def cylinder(self, cx, cy, z0, z1, r0, r1=None, segs=6, uv_rect=(0.02, 0.02, 0.98, 0.98),
                 lod=0, shade_mul=1.0):
        if r1 is None:
            r1 = r0
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                              radius1=r0, radius2=r1, depth=z1 - z0)
        bmesh.ops.translate(bm, vec=(cx, cy, 0.5 * (z0 + z1)), verts=bm.verts[:])
        self.add_bm(bm, uv_rect=uv_rect, uv_axis="xz", lod=lod, shade_mul=shade_mul)

    def pipe_x(self, x0, x1, cy, cz, r, segs=6, uv_rect=(0.02, 0.02, 0.98, 0.98),
               lod=0, shade_mul=1.0):
        bm = bmesh.new()
        bmesh.ops.create_cone(bm, cap_ends=True, cap_tris=False, segments=segs,
                              radius1=r, radius2=r, depth=x1 - x0)
        bmesh.ops.rotate(bm, cent=(0, 0, 0), matrix=Matrix.Rotation(math.pi * 0.5, 3, 'Y'), verts=bm.verts[:])
        bmesh.ops.translate(bm, vec=(0.5 * (x0 + x1), cy, cz), verts=bm.verts[:])
        self.add_bm(bm, uv_rect=uv_rect, uv_axis="xz", lod=lod, shade_mul=shade_mul)

    def extrude_profile_x(self, x0, x1, profile_yz, uv_rect=(0.02, 0.02, 0.98, 0.98),
                          uv_scale=(1.0, 1.0), lod=0, shade_mul=1.0):
        """Extrude a closed 2D (y, z) profile along x from x0 to x1."""
        bm = bmesh.new()
        left_v = [bm.verts.new((x0, y, z)) for (y, z) in profile_yz]
        right_v = [bm.verts.new((x1, y, z)) for (y, z) in profile_yz]
        n = len(profile_yz)
        for i in range(n):
            j = (i + 1) % n
            bm.faces.new((left_v[i], right_v[i], right_v[j], left_v[j]))
        bm.faces.new(list(reversed(left_v)))
        bm.faces.new(right_v)
        self.add_bm(bm, uv_rect=uv_rect, uv_scale=uv_scale, uv_axis="xz", lod=lod, shade_mul=shade_mul)

    def tube_pts(self, pts, r, segs=5, uv_rect=(0.02, 0.02, 0.98, 0.98), lod=0, shade_mul=1.0):
        """Sweep a tubular cross-section along 3D polyline pts using Blender curve geometry."""
        curve_data = bpy.data.curves.new("_tmp_scroll", type='CURVE')
        curve_data.dimensions = '3D'
        curve_data.bevel_depth = r
        curve_data.bevel_resolution = 0
        curve_data.resolution_u = 4
        spline = curve_data.splines.new('POLY')
        spline.points.add(len(pts) - 1)
        for i, (x, y, z) in enumerate(pts):
            spline.points[i].co = (x, y, z, 1.0)
        obj = bpy.data.objects.new("_tmp_scroll", curve_data)
        bpy.context.collection.objects.link(obj)
        deps = bpy.context.evaluated_depsgraph_get()
        eo = obj.evaluated_get(deps)
        mesh = eo.to_mesh()
        bm = bmesh.new()
        bm.from_mesh(mesh)
        eo.to_mesh_clear()
        bpy.data.objects.remove(obj, do_unlink=True)
        bpy.data.curves.remove(curve_data)
        self.add_bm(bm, uv_rect=uv_rect, uv_axis="xz", lod=lod, shade_mul=shade_mul)

    def quad_card(self, p0, p1, p2, p3, uv_rect, lod=0, shade_mul=1.0, double_sided=True):
        """Single planar quad (e.g. chain-link wire mesh)."""
        u0, v0, u1, v1 = uv_rect
        a = self._add_vert(p0[0], p0[1], p0[2], u0, v1, 0.96 * shade_mul)
        b = self._add_vert(p1[0], p1[1], p1[2], u1, v1, 0.96 * shade_mul)
        c = self._add_vert(p2[0], p2[1], p2[2], u1, v0, 1.04 * shade_mul)
        d = self._add_vert(p3[0], p3[1], p3[2], u0, v0, 1.04 * shade_mul)
        self.tris.append((a, b, c, lod))
        self.tris.append((a, c, d, lod))
        if double_sided:
            self.tris.append((a, c, b, lod))
            self.tris.append((a, d, c, lod))

    def tri_card(self, p0, p1, p2, uv0, uv1, uv2, lod=0, shade_mul=1.0, double_sided=True):
        a = self._add_vert(p0[0], p0[1], p0[2], uv0[0], uv0[1], 1.0 * shade_mul)
        b = self._add_vert(p1[0], p1[1], p1[2], uv1[0], uv1[1], 1.0 * shade_mul)
        c = self._add_vert(p2[0], p2[1], p2[2], uv2[0], uv2[1], 0.92 * shade_mul)
        self.tris.append((a, b, c, lod))
        if double_sided:
            self.tris.append((a, c, b, lod))

    def write(self, filename):
        path = os.path.join(OUT, filename)
        near = sum(1 for t in self.tris if t[3])
        with open(path, "w") as f:
            f.write("nfs3-model 1\n")
            f.write("# %s, tools/make_fence3d.py (Blender): %d vertices, %d triangles (%d near only)\n"
                    % (self.title, len(self.verts), len(self.tris), near))
            for x, y, z, u, v, s in self.verts:
                f.write("v %.4f %.4f %.4f %.4f %.4f %.3f\n" % (x, y, z, u, v, s))
            for a, b, c, lod in self.tris:
                f.write("t %d %d %d %d\n" % (a, b, c, lod))
        print("%s: %d vertices, %d triangles (%d far, %d near)"
              % (filename, len(self.verts), len(self.tris), len(self.tris) - near, near))


FULL = (0.02, 0.02, 0.98, 0.98)
LEFT = (0.02, 0.02, 0.48, 0.98)
RIGHT = (0.52, 0.02, 0.98, 0.98)


def build_wood_3rail():
    m = MeshBuilder("White 3-rail wooden ranch fence (3.0 m bay)")
    # Center vertical square post + cap
    m.box(0.0, 0.0, 0.49, 0.048, 0.045, 0.49, bevel=0.0, uv_rect=FULL, uv_scale=(0.3, 1.0), lod=0)
    m.box(0.0, 0.0, 0.99, 0.056, 0.052, 0.015, bevel=0.0, uv_rect=FULL, lod=1)
    # Three horizontal planks proud on front side
    for cz in (0.22, 0.54, 0.86):
        m.box(0.0, 0.046, cz, 1.0, 0.016, 0.058, bevel=0.0, uv_rect=FULL, uv_scale=(1.0, 0.3), lod=0)
    m.write("fence_wood_3rail.mesh")


def build_wood_2rail():
    m = MeshBuilder("Rustic 2-rail timber fence (3.0 m bay)")
    m.box(0.0, 0.0, 0.49, 0.062, 0.060, 0.49, bevel=0.0, uv_rect=FULL, uv_scale=(0.3, 1.0), lod=0)
    m.box(0.0, 0.0, 0.985, 0.066, 0.064, 0.018, bevel=0.0, uv_rect=FULL, lod=1)
    for cz in (0.36, 0.79):
        m.box(0.0, 0.060, cz, 1.0, 0.024, 0.072, bevel=0.0, uv_rect=FULL, uv_scale=(1.0, 0.35), lod=0)
    m.write("fence_wood_2rail.mesh")


def build_iron_ornate():
    m = MeshBuilder("Hometown ornate black wrought-iron fence (6.0 m panel)")
    # End and center square iron pillars with spear/ball finials
    for px in (-0.97, 0.0, 0.97):
        m.box(px, 0.0, 0.45, 0.022, 0.036, 0.45, uv_rect=FULL, lod=0, shade_mul=0.95)
        m.box(px, 0.0, 0.90, 0.030, 0.044, 0.016, uv_rect=FULL, lod=1, shade_mul=1.08)
        m.cylinder(px, 0.0, 0.916, 1.0, 0.020, 0.002, segs=6, uv_rect=FULL, lod=1, shade_mul=1.12)
    # 4 horizontal forged bars spanning the full 6 m panel
    for hz in (0.14, 0.24, 0.72, 0.82):
        m.box(0.0, 0.0, hz, 1.0, 0.018, 0.015, uv_rect=FULL, lod=0, shade_mul=1.04)
    # 16 slender vertical pickets with spear tips
    for bay in (-1, 1):
        bx0 = -0.94 if bay < 0 else 0.03
        bx1 = -0.03 if bay < 0 else 0.94
        for i in range(8):
            f = (i + 0.5) / 8.0
            px = bx0 + (bx1 - bx0) * f
            m.box(px, 0.0, 0.51, 0.008, 0.014, 0.37, uv_rect=FULL, lod=0, shade_mul=0.98)
            m.cylinder(px, 0.0, 0.88, 0.96, 0.013, 0.002, segs=4, uv_rect=FULL, lod=1, shade_mul=1.12)
        # Ornate beveled-curve S-scroll arch inside each bay (between z=0.24 and z=0.72)
        cx = 0.5 * (bx0 + bx1)
        bw = 0.5 * (bx1 - bx0)
        # Central heart/lyre double scroll
        for side in (-1.0, 1.0):
            pts = []
            for k in range(13):
                t = k / 12.0
                ang = t * math.pi * 1.45
                sx = cx + side * bw * (0.04 + 0.36 * math.sin(ang * 0.72) * (1.0 - 0.15 * t))
                sz = 0.25 + 0.46 * (0.5 - 0.5 * math.cos(t * math.pi * 1.15))
                pts.append((sx, 0.0, sz))
            m.tube_pts(pts, 0.010, segs=4, uv_rect=FULL, lod=0, shade_mul=1.10)
        # Upper arch crown spanning the bay
        arch = []
        for k in range(11):
            t = k / 10.0
            ax = bx0 + (bx1 - bx0) * t
            az = 0.52 + 0.18 * math.sin(t * math.pi)
            arch.append((ax, 0.0, az))
        m.tube_pts(arch, 0.010, segs=4, uv_rect=FULL, lod=0, shade_mul=1.12)
    m.write("fence_iron_ornate.mesh")


def build_wood_picket_white():
    m = MeshBuilder("White wooden picket fence (3.0 m bay)")
    m.box(0.0, -0.025, 0.47, 0.045, 0.036, 0.47, uv_rect=FULL, lod=0, shade_mul=0.90)
    for cz in (0.24, 0.76):
        m.box(0.0, -0.018, cz, 1.0, 0.016, 0.040, uv_rect=FULL, lod=0, shade_mul=0.92)
    count = 12
    for i in range(count):
        px = -1.0 + (i + 0.5) * (2.0 / count)
        hw = 0.064
        # Pointed dog-ear picket profile
        prof = [
            (px - hw, 0.02),
            (px + hw, 0.02),
            (px + hw, 0.90),
            (px, 1.0),
            (px - hw, 0.90),
        ]
        bm = bmesh.new()
        fv = [bm.verts.new((x, 0.022, z)) for (x, z) in prof]
        bv = [bm.verts.new((x, -0.004, z)) for (x, z) in prof]
        n = len(prof)
        bm.faces.new(fv)
        bm.faces.new(list(reversed(bv)))
        for k in range(n):
            j = (k + 1) % n
            bm.faces.new((fv[k], bv[k], bv[j], fv[j]))
        m.add_bm(bm, uv_rect=FULL, uv_scale=(1.0, 1.0), uv_axis="xz", lod=0)
    m.write("fence_wood_picket_white.mesh")


def build_wood_picket_open():
    m = MeshBuilder("Open desert wooden corral fence (3.0 m bay)")
    m.box(0.0, -0.020, 0.50, 0.052, 0.048, 0.50, bevel=0.0, uv_rect=FULL, lod=0)
    for cz in (0.16, 0.90):
        m.box(0.0, 0.012, cz, 1.0, 0.022, 0.052, bevel=0.0, uv_rect=FULL, lod=0)
    for i in range(6):
        px = -1.0 + (i + 0.5) * (2.0 / 6.0)
        m.box(px, 0.030, 0.53, 0.048, 0.016, 0.42, uv_rect=FULL, lod=0, shade_mul=1.03)
    m.write("fence_wood_picket_open.mesh")


def build_wood_stockade():
    m = MeshBuilder("Tall rustic wooden stockade fence (3.0 m bay)")
    m.box(0.0, -0.036, 0.48, 0.046, 0.032, 0.48, uv_rect=FULL, lod=0, shade_mul=0.86)
    for cz in (0.24, 0.74):
        m.box(0.0, -0.020, cz, 1.0, 0.016, 0.042, uv_rect=FULL, lod=0, shade_mul=0.88)
    heights = [0.97, 0.94, 1.00, 0.95, 0.99, 0.93, 0.98, 0.96, 1.00, 0.94]
    stagger = [0.006, -0.004, 0.004, -0.006, 0.005, -0.002, 0.006, -0.005, 0.003, -0.004]
    n = len(heights)
    for i in range(n):
        px = -1.0 + (i + 0.5) * (2.0 / n)
        hh = heights[i] * 0.5
        m.box(px, 0.016 + stagger[i], hh, 0.090, 0.014, hh, uv_rect=FULL,
              uv_scale=(0.5, 1.0), lod=0, shade_mul=0.94 + 0.09 * (i % 3) * 0.5)
    m.write("fence_wood_stockade.mesh")


def build_metal_atlantica():
    m = MeshBuilder("Atlantica/Aquatica architectural metal railing (3.0 m bay)")
    # Stanchion post + base plate + cap
    m.box(0.0, -0.012, 0.48, 0.038, 0.046, 0.48, bevel=0.0, uv_rect=FULL, lod=0, shade_mul=0.96)
    m.box(0.0, -0.012, 0.03, 0.068, 0.072, 0.03, uv_rect=FULL, lod=1, shade_mul=0.88)
    m.box(0.0, -0.012, 0.975, 0.046, 0.056, 0.022, bevel=0.0, uv_rect=FULL, lod=1, shade_mul=1.10)
    # Contoured wide top handrail, thick mid rail, lower rail
    top_prof = [(-0.048, 0.87), (0.048, 0.87), (0.056, 0.91), (0.048, 0.96),
                (-0.048, 0.96), (-0.056, 0.91)]
    m.extrude_profile_x(-1.0, 1.0, top_prof, uv_rect=FULL, lod=0, shade_mul=1.08)
    m.box(0.0, 0.018, 0.55, 1.0, 0.032, 0.050, bevel=0.0, uv_rect=FULL, lod=0, shade_mul=1.02)
    m.box(0.0, 0.018, 0.22, 1.0, 0.032, 0.050, bevel=0.0, uv_rect=FULL, lod=0, shade_mul=0.94)
    # Slim secondary tension rods
    for rz in (0.38, 0.72):
        m.pipe_x(-1.0, 1.0, 0.018, rz, 0.014, segs=4, uv_rect=FULL, lod=1, shade_mul=1.05)
    m.write("fence_metal_atlantica.mesh")


def build_metal_red_slat():
    m = MeshBuilder("Aquatica red vertical-slat metal fence (3.0 m bay)")
    m.box(0.0, -0.020, 0.48, 0.036, 0.042, 0.48, uv_rect=RIGHT, lod=0, shade_mul=0.94)
    for cz in (0.14, 0.88):
        m.box(0.0, 0.0, cz, 1.0, 0.036, 0.042, bevel=0.005, uv_rect=RIGHT, lod=0, shade_mul=1.0)
    n = 10
    for i in range(n):
        px = -1.0 + (i + 0.5) * (2.0 / n)
        m.box(px, 0.024, 0.51, 0.052, 0.018, 0.45, uv_rect=LEFT, lod=0, shade_mul=1.04)
    m.write("fence_metal_red_slat.mesh")


def build_guardrail_wbeam():
    m = MeshBuilder("Corrugated W-beam steel highway guardrail (3.0 m bay)")
    # Vertical steel I-beam post + spacer block (right atlas: galvanized steel)
    m.box(0.0, -0.068, 0.46, 0.038, 0.046, 0.46, uv_rect=RIGHT, lod=0, shade_mul=0.88)
    m.box(0.0, -0.016, 0.74, 0.042, 0.032, 0.14, uv_rect=RIGHT, lod=1, shade_mul=0.92)
    # True corrugated W-beam cross-section profile (left atlas: galv or yellow/black hazard!)
    prof = [
        (0.012, 0.52),
        (0.068, 0.60),
        (0.068, 0.68),
        (0.020, 0.74),
        (0.068, 0.80),
        (0.068, 0.88),
        (0.012, 0.96),
        (-0.008, 0.96),
        (0.044, 0.87),
        (0.044, 0.81),
        (-0.002, 0.74),
        (0.044, 0.67),
        (0.044, 0.61),
        (-0.008, 0.52),
    ]
    m.extrude_profile_x(-1.0, 1.0, prof, uv_rect=LEFT, uv_scale=(1.0, 1.0), lod=0, shade_mul=1.08)
    m.write("fence_guardrail_wbeam.mesh")


def build_metal_2rail():
    m = MeshBuilder("Heavy 2-rail steel bridge fence (3.0 m bay)")
    m.box(0.0, -0.020, 0.48, 0.044, 0.052, 0.48, uv_rect=FULL, lod=0, shade_mul=0.92)
    m.box(0.0, -0.020, 0.03, 0.072, 0.078, 0.03, uv_rect=FULL, lod=1, shade_mul=0.86)
    for cz, hz in ((0.47, 0.065), (0.86, 0.075)):
        m.box(0.0, 0.028, cz, 1.0, 0.036, hz, bevel=0.0, uv_rect=FULL, lod=0, shade_mul=1.05)
    m.write("fence_metal_2rail.mesh")


def build_iron_bars():
    m = MeshBuilder("Steel vertical-bar bridge railing (3.0 m bay)")
    m.box(0.0, 0.0, 0.49, 0.038, 0.044, 0.49, uv_rect=FULL, lod=0, shade_mul=0.92)
    for cz in (0.09, 0.91):
        m.box(0.0, 0.0, cz, 1.0, 0.042, 0.045, bevel=0.006, uv_rect=FULL, lod=0, shade_mul=1.04)
    n = 14
    for i in range(n):
        px = -1.0 + (i + 0.5) * (2.0 / n)
        m.box(px, 0.0, 0.50, 0.015, 0.022, 0.39, uv_rect=FULL, lod=0, shade_mul=1.0)
    m.write("fence_iron_bars.mesh")


def build_bridge_pennant():
    m = MeshBuilder("Bridge railing with hanging orange/white pennants (3.0 m bay)")
    m.box(0.0, 0.0, 0.48, 0.044, 0.046, 0.48, uv_rect=LEFT, lod=0, shade_mul=0.92)
    for cz in (0.22, 0.84):
        m.box(0.0, 0.024, cz, 1.0, 0.032, 0.056, bevel=0.006, uv_rect=LEFT, lod=0, shade_mul=1.02)
    # Two hanging triangular pennants suspended from the top rail
    u0, v0, u1, v1 = RIGHT
    for px in (-0.50, 0.50):
        m.tri_card(
            (px - 0.30, 0.068, 0.80),
            (px + 0.30, 0.068, 0.80),
            (px, 0.090, 0.28),
            (u0, v0), (u1, v0), (0.5 * (u0 + u1), v1),
            lod=0, shade_mul=1.06, double_sided=True,
        )
    m.write("fence_bridge_pennant.mesh")


def build_barricade_hazard():
    m = MeshBuilder("Hazard yellow/black wooden barricade fence (3.0 m bay)")
    m.box(0.0, -0.024, 0.49, 0.048, 0.048, 0.49, bevel=0.0, uv_rect=RIGHT, lod=0, shade_mul=0.92)
    m.box(0.0, 0.032, 0.14, 1.0, 0.020, 0.068, uv_rect=RIGHT, lod=0, shade_mul=0.96)
    for cz in (0.50, 0.80):
        m.box(0.0, 0.032, cz, 1.0, 0.022, 0.095, bevel=0.0, uv_rect=LEFT,
              uv_scale=(1.0, 0.45), lod=0, shade_mul=1.08)
    m.write("fence_barricade_hazard.mesh")


def build_chainlink():
    m = MeshBuilder("Framed chain-link security fence (6.0 m panel)")
    # Cylindrical steel pipe frame (left atlas: galvanized steel)
    for px in (-0.98, 0.0, 0.98):
        m.cylinder(px, 0.0, 0.0, 1.0, 0.022, segs=6, uv_rect=LEFT, lod=0, shade_mul=0.96)
    m.pipe_x(-1.0, 1.0, 0.0, 0.97, 0.018, segs=6, uv_rect=LEFT, lod=0, shade_mul=1.06)
    m.pipe_x(-1.0, 1.0, 0.0, 0.04, 0.016, segs=6, uv_rect=LEFT, lod=0, shade_mul=0.90)
    # Alpha-cutout diamond wire mesh inside both bays (right atlas)
    m.quad_card((-0.97, 0.0, 0.04), (0.0, 0.0, 0.04), (0.0, 0.0, 0.96), (-0.97, 0.0, 0.96),
                uv_rect=RIGHT, lod=0, shade_mul=1.0, double_sided=True)
    m.quad_card((0.0, 0.0, 0.04), (0.97, 0.0, 0.04), (0.97, 0.0, 0.96), (0.0, 0.0, 0.96),
                uv_rect=RIGHT, lod=0, shade_mul=1.0, double_sided=True)
    m.write("fence_chainlink.mesh")


def main():
    os.makedirs(OUT, exist_ok=True)
    build_wood_3rail()
    build_wood_2rail()
    build_iron_ornate()
    build_wood_picket_white()
    build_wood_picket_open()
    build_wood_stockade()
    build_metal_atlantica()
    build_metal_red_slat()
    build_guardrail_wbeam()
    build_metal_2rail()
    build_iron_bars()
    build_bridge_pennant()
    build_barricade_hazard()
    build_chainlink()


if __name__ == "__main__":
    main()
