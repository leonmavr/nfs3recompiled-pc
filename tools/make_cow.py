"""The port's first animated 3D object: a cow looking round (assets/objects/cow.mesh, cow.png).

    blender -b -P tools/make_cow.py
    (or exec() it in an open Blender)

The cow: "Low Poly Cow" by xTerryx, OpenGameArt (CC0: opengameart.org/content/low-poly-cow),
cow.blend downloaded once into import/cow/ (not shipped). Its mesh (579 faces) and its
armature are appended into a collection of their own (nfs_cow), its walk let go, and its
neck bone (Bone.003, the head following) turned round about the neck's foot, a frame at a
time: left, down, right, up and left again -- FRAMES frames over SECONDS seconds, a circle.
A pose action "Look" is kept on the armature, to see the cycle in Blender.

Its picture (its own palette is missing from the file): black and white patches (a 3D
noise on the body's corners picks each corner black or white; a face between the two cuts
sharp where its texture coordinate crosses from one to the other), dark hooves, cream
horns, black ears, eyes and tail, a pink muzzle -- regions of a 64 x 64 picture.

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
import sys

import bpy
import numpy as np
from mathutils import Matrix

HERE = os.path.dirname(os.path.abspath(__file__)) if "__file__" in globals() and __file__ else \
    "/home/leo/dev/nfs3recompiled-android/tools"
ROOT = os.path.dirname(HERE)
SOURCE = os.path.join(ROOT, "import", "cow", "cow.blend")
OUT = os.path.join(ROOT, "assets", "objects")
FRAMES = 12
SECONDS = 3.0
YAW = math.radians(32)      # left and right
DOWN = math.radians(28)     # its head lowered
UP = math.radians(10)       # and raised
HALF = 1.5                  # m: x and z units (the renderer's reach at scale 1)
HEIGHT = 1.6                # m: y's unit
SIDE = 64
# The picture's regions: u from, u to (v the whole height).
BLACK, WHITE, HOOF, HORN, PINK, EYE = (0.0, 0.25), (0.25, 0.5), (0.5, 0.62), (0.62, 0.75), (0.75, 0.87), (0.87, 1.0)
COLOURS = {BLACK: (24, 22, 22), WHITE: (232, 228, 220), HOOF: (52, 44, 38), HORN: (214, 200, 168),
           PINK: (214, 150, 150), EYE: (12, 10, 10)}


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


def noise(p):
    """A smooth value noise of a point (m): the patches."""
    def h(i, j, k):
        n = (i * 73856093) ^ (j * 19349663) ^ (k * 83492791)
        n = (n ^ (n >> 13)) * 1274126177
        return ((n ^ (n >> 16)) & 0xffff) / 65535.0
    s = 2.2
    x, y, z = p[0] * s + 11.3, p[1] * s * 1.6 + 7.7, p[2] * s + 3.1
    i, j, k = math.floor(x), math.floor(y), math.floor(z)
    fx, fy, fz = x - i, y - j, z - k
    fx, fy, fz = fx * fx * (3 - 2 * fx), fy * fy * (3 - 2 * fy), fz * fz * (3 - 2 * fz)
    out = 0.0
    for a in (0, 1):
        for b in (0, 1):
            for c in (0, 1):
                w = (fx if a else 1 - fx) * (fy if b else 1 - fy) * (fz if c else 1 - fz)
                out += w * h(i + a, j + b, k + c)
    return out


def region_of(face_uv, centre, corner):
    """The picture's region for one corner of a face: by its own palette's texture
    coordinate (which part of the cow it is) and, on the body, the noise."""
    u, v = face_uv
    if u < 0.05:
        return HOOF
    if u < 0.2:
        if v > 0.985:
            return HORN
        if abs(u - 0.13) < 0.006:
            return EYE
        return BLACK                         # the ears
    if u < 0.383 and centre.x < -0.9:
        return BLACK                         # the tail
    if corner.x > 1.33 and corner.z < 1.02:
        return PINK                          # the muzzle
    return BLACK if noise(corner) > 0.55 else WHITE


def picture(path):
    img = np.zeros((SIDE, SIDE, 4), np.float32)
    img[..., 3] = 1.0
    for (u0, u1), c in COLOURS.items():
        img[:, int(u0 * SIDE):int(u1 * SIDE), :3] = np.array(c, np.float32) / 255.0
    im = bpy.data.images.get("nfs_cow_picture") or bpy.data.images.new("nfs_cow_picture", SIDE, SIDE, alpha=True)
    im.scale(SIDE, SIDE)
    im.pixels.foreach_set(img[::-1].ravel())
    im.filepath_raw = path
    im.file_format = "PNG"
    im.save()


def pose(arm, yaw, pitch):
    """The neck turned about its foot: yaw about the world's up, pitch down."""
    pb = arm.pose.bones["Bone.003"]
    foot = pb.bone.head_local
    turn = Matrix.Rotation(yaw, 4, "Z") @ Matrix.Rotation(pitch, 4, "Y")
    pb.matrix = Matrix.Translation(foot) @ turn @ Matrix.Translation(-foot) @ pb.bone.matrix_local
    bpy.context.view_layer.update()


def angles(k):
    a = 2 * math.pi * k / FRAMES
    s = math.sin(a)
    return YAW * math.cos(a), (DOWN * s if s > 0 else UP * s)


def main():
    cow, arm = load()
    if arm.animation_data:
        arm.animation_data.action = None
    for pb in arm.pose.bones:
        pb.matrix_basis = Matrix.Identity(4)
    bpy.context.view_layer.update()
    # The cycle as an action too, to see it in Blender.
    fps = bpy.context.scene.render.fps
    action = bpy.data.actions.get("Look") or bpy.data.actions.new("Look")
    arm.animation_data_create().action = action
    for k in range(FRAMES + 1):
        pose(arm, *angles(k))
        pb = arm.pose.bones["Bone.003"]
        pb.rotation_mode = "QUATERNION"
        pb.keyframe_insert("rotation_quaternion", frame=1 + round(k * SECONDS * fps / FRAMES))
    arm.animation_data.action = None
    # The faces at rest (frame 0): corners, their regions, their shade.
    pose(arm, *angles(0))
    deps = bpy.context.evaluated_depsgraph_get()
    rest = cow.data
    uvl = rest.uv_layers.active.data
    corners = []          # (loop index, vertex index, u, v, shade)
    tris = []
    ev = cow.evaluated_get(deps).to_mesh()
    ev.calc_loop_triangles()
    light = np.array([0.3, 0.5, 0.8])
    light /= np.linalg.norm(light)
    pos0 = [cow.matrix_world @ v.co for v in ev.vertices]
    for t in ev.loop_triangles:
        poly = rest.polygons[t.polygon_index]
        fuv = tuple(uvl[poly.loop_indices[0]].uv)
        n = np.array(t.normal)
        shade = 0.72 + 0.42 * max(0.0, float(n @ light)) - 0.1 * max(0.0, -n[2])
        ids = []
        for loop in t.loops:
            vi = ev.loops[loop].vertex_index
            r = region_of(fuv, poly.center, rest.vertices[vi].co)
            u = (r[0] + r[1]) / 2
            ids.append(len(corners))
            corners.append((vi, u, 0.5, shade))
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
    pose(arm, 0.0, 0.0)
    os.makedirs(OUT, exist_ok=True)
    lines = ["nfs3-model 1",
             "# Low Poly Cow by xTerryx (OpenGameArt, CC0), looking round: tools/make_cow.py"]
    for (vi, u, v, shade), p in zip(corners, frames[0]):
        lines.append("v %.4f %.4f %.4f %.4f %.4f %.3f" % (p[0], p[1], p[2], u, v, shade))
    for a, b, c in tris:
        lines.append("t %d %d %d 0" % (a, b, c))
    lines.append("anim %d %.3f" % (FRAMES, SECONDS))
    for k, f in enumerate(frames):
        lines.append("frame %d" % k)
        lines += ["p %.4f %.4f %.4f" % p for p in f]
    open(os.path.join(OUT, "cow.mesh"), "w").write("\n".join(lines) + "\n")
    picture(os.path.join(OUT, "cow.png"))
    print("cow.mesh: %d corners, %d triangles, %d frames over %.1f s" % (len(corners), len(tris), FRAMES, SECONDS))


if __name__ == "__main__" or __name__ == "make_cow_run":
    main()
