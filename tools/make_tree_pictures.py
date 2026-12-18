#!/usr/bin/env python3
"""The port's 3D trees' pictures (assets/trees/<name>.png) and their list (models.txt).

    python3 tools/make_tree_pictures.py [TRACK:PICTURE ...]

For each tree of tools/trees3d.py, from the game's flat tree's picture alone:
three cards of a cluster of leaves (a twig, its leaves along it, a side twig
or two) -- or, for a conifer, of a spray of needles (a twig, needles both
sides of it, shorter to its tip) -- in colours taken at random from the
picture's crown, lighter towards the cluster's tip; and a strip of bark in the
colour of its trunk (the picture's bottom texels by the trunk's edge).  Every
see-through texel takes its nearest leaf's colour, so neither filtering nor a
smaller level brings in black round the leaves: no halo.  models.txt names
each mesh for the game's picture by its pack name (<side>_<hash>.png, as
tools/texture_pack.py names them) -- what src/lib/thrashmodels.cpp reads.
tools/make_tree3d.py (in Blender) grows the meshes.
"""
import math
import random
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import trees3d   # noqa: E402
from texture_pack import decode1555, fnv, fsh   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "trees"
TRACKS = ROOT / "gamedata" / "tracks"
SUPER = 2


def game_picture(track, number):
    data, recs = fsh((TRACKS / ("trk%03d" % track) / ("tr%02x0.qfs" % track)).read_bytes())
    name, code, w, h, off = recs[number]
    return decode1555(data, off, w, h), "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))


def colours_of(rgba):
    """The crown's colours and the trunk's, with the trunk on whichever side it is."""
    solid = rgba[..., 3] > 0
    h, w = solid.shape
    if solid[:, : w // 16].mean() > solid[:, -(w // 16):].mean():
        rgba, solid = rgba[:, ::-1], solid[:, ::-1]
    band = max(2, w // 24)
    bottom = rgba[h - max(2, h // 16):, w - band:]
    trunk = bottom[bottom[..., 3] > 0][:, :3].mean(0) if (bottom[..., 3] > 0).any() else np.array([70.0, 55.0, 40.0])
    crown = rgba[:, : w - band]
    return crown[crown[..., 3] > 0][:, :3].astype(float), trunk


def leaf_shape(x, y, length, width, angle):
    pts = [(t / 8.0 * length, width * math.sin(math.pi * t / 8.0) ** 0.8) for t in range(9)]
    pts += [(t / 8.0 * length, -width * math.sin(math.pi * t / 8.0) ** 0.8) for t in range(8, -1, -1)]
    c, s = math.cos(angle), math.sin(angle)
    return [(x + px * c - py * s, y + px * s + py * c) for px, py in pts]


def colour(rng, palette, lift):
    c = palette[rng.randrange(len(palette))] * (0.9 + 0.25 * lift + rng.uniform(-0.06, 0.06))
    return tuple(int(max(0, min(255, v))) for v in c) + (255,)


def twig(draw, rng, x, y, angle, length, palette, wood, leaves, depth=0):
    """A twig from (x, y) along `angle`, leaves (or needles) both sides of it."""
    ex, ey = x + math.cos(angle) * length, y + math.sin(angle) * length
    draw.line([(x, y), (ex, ey)], fill=tuple(int(v) for v in wood) + (255,), width=max(SUPER, int(3 * SUPER - depth * SUPER)))
    steps = 9 if leaves else 26
    for k in range(1, steps + 1):
        t = k / steps
        px, py = x + (ex - x) * t, y + (ey - y) * t
        for side in (-1, 1):
            if leaves:
                if (k + (side > 0)) % 2:
                    continue
                size = length * (0.34 - 0.12 * t) * rng.uniform(0.85, 1.15)
                a = angle + side * rng.uniform(0.5, 0.9)
                draw.polygon(leaf_shape(px, py, size, size * 0.4, a), fill=colour(rng, palette, t))
            else:
                n = length * 0.38 * (1.0 - 0.6 * t) * rng.uniform(0.85, 1.1)
                a = angle + side * rng.uniform(0.6, 0.9)
                draw.line([(px, py), (px + math.cos(a) * n, py + math.sin(a) * n)], fill=colour(rng, palette, t),
                          width=2 * SUPER)
    if leaves:
        draw.polygon(leaf_shape(ex, ey, length * 0.26, length * 0.11, angle), fill=colour(rng, palette, 1.0))
    if depth == 0:
        for k in range(rng.randint(1, 2)):
            t = rng.uniform(0.3, 0.6)
            side = rng.choice((-1, 1))
            twig(draw, rng, x + (ex - x) * t, y + (ey - y) * t, angle + side * rng.uniform(0.5, 0.8),
                 length * rng.uniform(0.45, 0.6), palette, wood, leaves, depth + 1)


def card(draw, rect, rng, palette, wood, leaves):
    x0, y0, x1, y1 = (v * SUPER for v in rect)
    m = trees3d.MARGIN * SUPER
    w, h = x1 - x0 - 2 * m, y1 - y0 - 2 * m
    # The cluster grows from the card's bottom middle up and out.
    twig(draw, rng, x0 + m + w * 0.5, y0 + m + h * 0.97, -math.pi / 2 + rng.uniform(-0.2, 0.2), h * 0.82,
         palette, wood, leaves)
    if leaves:
        for side in (-1, 1):
            twig(draw, rng, x0 + m + w * 0.5, y0 + m + h * 0.8, -math.pi / 2 + side * rng.uniform(0.5, 0.8), h * 0.55,
                 palette, wood, leaves, 1)
        return
    # Needles: a fir's branch tip -- side shoots all the way up the main one,
    # each a spray, so the card is a dense, flat, pointed fan.
    bx, by = x0 + m + w * 0.5, y0 + m + h * 0.97
    for k in range(9):
        t = 0.08 + 0.1 * k
        for side in (-1, 1):
            twig(draw, rng, bx, by - h * 0.88 * t, -math.pi / 2 + side * rng.uniform(0.75, 1.05),
                 h * 0.5 * (1.0 - 0.75 * t), palette, wood, leaves, 1)


def bark(rgba, rect, trunk, rng):
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    noise = np.zeros((h, w))
    for scale, weight in ((2, 0.5), (6, 0.3), (18, 0.2)):
        cols = rng.normal(size=(max(2, h // (scale * 8)), max(2, w // scale)))
        small = Image.fromarray(((cols - cols.min()) / np.ptp(cols) * 255).astype(np.uint8))
        noise += weight * np.asarray(small.resize((w, h), Image.BICUBIC), float) / 255.0
    noise = (noise - noise.mean()) / noise.std()
    rgba[y0:y1, x0:x1, :3] = np.clip(trunk[None, None, :] * (1.0 + 0.16 * noise[..., None]), 0, 255).astype(np.uint8)
    rgba[y0:y1, x0:x1, 3] = 255


def dilate(rgba, rounds=40):
    acc = rgba[..., :3].astype(float)
    have = rgba[..., 3] > 0
    for _ in range(rounds):
        if have.all():
            break
        s, n = np.zeros_like(acc), np.zeros(have.shape)
        for dy, dx in ((0, 1), (0, -1), (1, 0), (-1, 0), (1, 1), (-1, -1), (1, -1), (-1, 1)):
            s += np.roll(np.roll(acc * have[..., None], dy, 0), dx, 1)
            n += np.roll(np.roll(have, dy, 0), dx, 1)
        fill = ~have & (n > 0)
        acc[fill] = s[fill] / n[fill][:, None]
        have |= fill
    out = rgba.copy()
    out[..., :3] = np.clip(acc, 0, 255).astype(np.uint8)
    return out


def make(track, number, foliage, seed):
    rgba, pack = game_picture(track, number)
    crown, trunk = colours_of(rgba)
    if foliage == "needles" or trunk[1] > trunk[0]:
        trunk = np.array([88.0, 64.0, 46.0])    # a conifer's foot is needles, not bark: a pine's brown
    rng = random.Random(seed)
    palette = crown[np.random.default_rng(seed).integers(0, len(crown), 300)] if len(crown) else np.array([[90.0, 90.0, 40.0]])
    side = trees3d.SIDE
    big = Image.new("RGBA", (side * SUPER, side * SUPER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    for k in range(3):
        card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk * 0.8, foliage == "leaves")
    out = np.asarray(big.resize((side, side), Image.LANCZOS)).copy()
    a = out[..., 3].astype(float) / 255.0
    out[..., 3] = (np.clip((a - 0.5) * 3.0 + 0.5, 0, 1) * 255).astype(np.uint8)
    out = dilate(out)
    bark(out, trees3d.RECTS["bark"], trunk, np.random.default_rng(seed))
    return out, pack


def main():
    only = sys.argv[1:]
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    for track, number, preset, changes, foliage, height, reach, title in trees3d.TREES:
        name = trees3d.name_of(track, number)
        if only and "%d:%d" % (track, number) not in only:
            lines.append((track, number, name, title, game_picture(track, number)[1]))
            continue
        picture, pack = make(track, number, foliage, 1977 + 97 * track + number)
        Image.fromarray(picture).save(OUT / (name + ".png"))
        lines.append((track, number, name, title, pack))
        print("%s: %s, %s" % (name, title, foliage))
    # Lines of others' (tools/make_corn.py's rows, "hide"): kept as they are.
    kept = []
    if (OUT / "models.txt").exists():
        for line in (OUT / "models.txt").read_text().splitlines():
            w = line.split()
            if len(w) >= 2 and not line.startswith("#") and not (w[1].startswith("trk") and w[1].endswith(".mesh")):
                kept.append(line)
    with open(OUT / "models.txt", "w") as f:
        f.write("# The game's pictures drawn as 3D models (src/lib/thrashmodels.cpp, NFS_TREES_3D),\n"
                "# written by tools/make_tree_pictures.py (tools/trees3d.py):\n"
                "# <the game's picture, as texture packs name it: side_hash.png>  <mesh>  <its picture>\n"
                "#   then \"row <s|t><0|1> <height share> <metres> <made for, m> <tallest, m>\": a field's rows along the card\n"
                "#   (its ground at the picture's s or t of 0 or 256), then \"keep\" to draw the card too; \"<picture> - - hide\": drawn as nothing\n")
        for track, number, name, title, pack in lines:
            f.write("%s %s.mesh %s.png   # %s (trk%03d #%d)\n" % (pack, name, name, title, track, number))
        for line in kept:
            f.write(line + "\n")


if __name__ == "__main__":
    main()
