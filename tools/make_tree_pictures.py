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
    folder = TRACKS / ("trk%03d" % track)
    qfs = folder / ("tr%02x0.qfs" % track)
    if not qfs.exists():
        matches = sorted(folder.glob("tr*0.qfs"))
        if not matches:
            raise FileNotFoundError("no tr*0.qfs in %s" % folder)
        qfs = matches[0]
    data, recs = fsh(qfs.read_bytes())
    name, code, w, h, off = recs[number]
    return decode1555(data, off, w, h), "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))


def colours_of(rgba, foliage="leaves", centred=False):
    """The crown's colours and the trunk's, sampled according to foliage and card layout."""
    solid = rgba[..., 3] > 0
    h, w = solid.shape
    if foliage in ("palm", "fan_palm"):
        top = rgba[: max(1, int(h * 0.55)), :]
        top_px = top[top[..., 3] > 0][:, :3].astype(float)
        green = top_px[top_px[:, 1] >= top_px[:, 0] * 0.92]
        crown = green if len(green) else (top_px if len(top_px) else rgba[solid][:, :3].astype(float))
        bot = rgba[int(h * 0.5):, :]
        bot_px = bot[bot[..., 3] > 0][:, :3].astype(float)
        brown = bot_px[bot_px[:, 0] >= bot_px[:, 1] * 0.85]
        trunk = brown.mean(0) if len(brown) else np.array([105.0, 86.0, 65.0])
        trunk = np.maximum(trunk, np.array([92.0, 74.0, 56.0]))
        return crown, trunk
    if foliage == "cactus":
        crown = rgba[solid][:, :3].astype(float)
        return crown, crown.mean(0) if len(crown) else np.array([75.0, 115.0, 50.0])
    if centred:
        upper = rgba[: max(1, int(h * 0.8)), :]
        crown = upper[upper[..., 3] > 0][:, :3].astype(float)
        if not len(crown):
            crown = rgba[solid][:, :3].astype(float)
        bottom = rgba[int(h * 0.75):, w // 4: max(w // 4 + 1, 3 * w // 4)]
        bot_px = bottom[bottom[..., 3] > 0][:, :3].astype(float)
        if len(bot_px):
            trunk = bot_px.mean(0)
            if trunk[1] > trunk[0]:
                trunk = np.array([82.0, 62.0, 44.0])
        else:
            trunk = np.array([82.0, 62.0, 44.0])
        return crown, trunk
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


def palm_card(draw, rect, rng, palette, wood):
    """Pinnate palm frond leaflet spray: curved central rachis with slender tapering leaflets."""
    x0, y0, x1, y1 = (v * SUPER for v in rect)
    m = trees3d.MARGIN * SUPER
    w, h = x1 - x0 - 2 * m, y1 - y0 - 2 * m
    bx = x0 + m + w * 0.5
    by = y0 + m + h * 0.96
    bend = rng.uniform(-0.1, 0.1) * w
    pts = []
    segs = 20
    for i in range(segs + 1):
        t = i / segs
        px = bx + bend * t * t
        py = by - h * 0.9 * t
        pts.append((px, py))
    stem = tuple(int(max(0, min(255, v * 0.85))) for v in palette[rng.randrange(len(palette))]) + (255,)
    for i in range(segs):
        width = max(SUPER, int((4.5 - 3.0 * (i / segs)) * SUPER))
        draw.line([pts[i], pts[i + 1]], fill=stem, width=width)
    for k in range(1, 22):
        t = k / 22.0
        idx = min(segs - 1, int(t * segs))
        px, py = pts[idx]
        for side in (-1, 1):
            length = w * 0.44 * math.sin(math.pi * (0.12 + 0.84 * t)) * rng.uniform(0.88, 1.12)
            # Angle upward-outward toward the tip
            ang = -math.pi / 2 + side * (1.15 - 0.55 * t) + rng.uniform(-0.08, 0.08)
            width = length * 0.085
            poly = leaf_shape(px, py, length, width, ang)
            draw.polygon(poly, fill=colour(rng, palette, 0.4 + 0.6 * t))


def fan_palm_card(draw, rect, rng, palette, wood):
    """Palmate fan-palm frond: spiky narrow blades radiating out from the bottom-center petiole."""
    x0, y0, x1, y1 = (v * SUPER for v in rect)
    m = trees3d.MARGIN * SUPER
    w, h = x1 - x0 - 2 * m, y1 - y0 - 2 * m
    bx = x0 + m + w * 0.5
    by = y0 + m + h * 0.94
    stem = tuple(int(max(0, min(255, v * 0.8))) for v in palette[rng.randrange(len(palette))]) + (255,)
    draw.line([(bx, by), (bx, by - h * 0.25)], fill=stem, width=5 * SUPER)
    blades = 19
    for k in range(blades):
        f = k / (blades - 1) * 2.0 - 1.0  # -1..1
        ang = -math.pi / 2 + f * 1.12 + rng.uniform(-0.04, 0.04)
        length = h * (0.86 - 0.22 * abs(f)) * rng.uniform(0.9, 1.08)
        width = w * 0.042
        draw.polygon(leaf_shape(bx, by - h * 0.08, length, width, ang), fill=colour(rng, palette, 0.3 + 0.7 * (1.0 - abs(f) * 0.4)))


def flower_cluster(draw, rng, x, y, radius, flower_palette):
    col = colour(rng, flower_palette, 1.0)
    center = (min(255, int(col[0] * 0.8 + 50)), min(255, int(col[1] * 0.8 + 50)), min(255, int(col[2] * 0.3 + 20)), 255)
    for k in range(5):
        a = k * math.tau / 5.0 + rng.uniform(-0.2, 0.2)
        px = x + math.cos(a) * radius * 0.72
        py = y + math.sin(a) * radius * 0.72
        pr = radius * 0.55
        draw.ellipse([px - pr, py - pr, px + pr, py + pr], fill=col)
    cr = radius * 0.35
    draw.ellipse([x - cr, y - cr, x + cr, y + cr], fill=center)


def flowers_card(draw, rect, rng, leaf_palette, flower_palette, wood, flower_share):
    card(draw, rect, rng, leaf_palette, wood, True)
    x0, y0, x1, y1 = (v * SUPER for v in rect)
    m = trees3d.MARGIN * SUPER
    w, h = x1 - x0 - 2 * m, y1 - y0 - 2 * m
    count = max(4, min(14, int(round(flower_share * 65))))
    for _ in range(count):
        fx = x0 + m + w * rng.uniform(0.18, 0.82)
        fy = y0 + m + h * rng.uniform(0.15, 0.78)
        flower_cluster(draw, rng, fx, fy, w * rng.uniform(0.038, 0.058), flower_palette)


def palm_bark(rgba, rect, trunk, rng):
    """Horizontal ringed palm trunk bark."""
    x0, y0, x1, y1 = rect
    w, h = x1 - x0, y1 - y0
    yy = np.linspace(0, 1, h)[:, None]
    rings = 0.5 + 0.5 * np.sin(yy * 28.0 * math.pi)
    noise = rng.normal(size=(max(2, h // 4), max(2, w // 4)))
    small = Image.fromarray(((noise - noise.min()) / max(1e-6, np.ptp(noise)) * 255).astype(np.uint8))
    n = np.asarray(small.resize((w, h), Image.BICUBIC), float) / 255.0 - 0.5
    shade = 0.78 + 0.32 * rings + 0.18 * n
    rgba[y0:y1, x0:x1, :3] = np.clip(trunk[None, None, :] * shade[..., None], 0, 255).astype(np.uint8)
    rgba[y0:y1, x0:x1, 3] = 255


def cactus_picture(side, crown, seed):
    """All-opaque 512x512 vertically fluted saguaro cactus texture with pale areole dots."""
    rng = np.random.default_rng(seed)
    base = crown.mean(0) if len(crown) else np.array([75.0, 118.0, 48.0])
    xx = np.linspace(0, 1, side)[None, :]
    yy = np.linspace(0, 1, side)[:, None]
    # 10 vertical ribs across u
    ribs = 0.5 + 0.5 * np.cos(xx * 10.0 * math.tau)
    rib_shade = 0.66 + 0.46 * (ribs ** 0.75)
    # Fine vertical grain + subtle mottling
    noise = rng.normal(size=(side // 8, side // 8))
    n_img = Image.fromarray(((noise - noise.min()) / max(1e-6, np.ptp(noise)) * 255).astype(np.uint8))
    n = (np.asarray(n_img.resize((side, side), Image.BICUBIC), float) / 255.0 - 0.5) * 0.16
    rgb = np.clip(base[None, None, :] * (rib_shade + n)[..., None], 0, 255).astype(np.uint8)
    out = np.empty((side, side, 4), dtype=np.uint8)
    out[..., :3] = rgb
    out[..., 3] = 255
    img = Image.fromarray(out)
    draw = ImageDraw.Draw(img)
    # Subtle pale spine areole dots along each rib crest
    areole = tuple(int(min(255, v * 1.15 + 55)) for v in base) + (255,)
    for r in range(10):
        ax = (r / 10.0) * side
        for k in range(28):
            ay = ((k + (r % 2) * 0.5) / 28.0) * side
            if 0 <= ax < side and 0 <= ay < side:
                draw.ellipse([ax - 1.6, ay - 1.6, ax + 1.6, ay + 1.6], fill=areole)
    return np.asarray(img)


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
    centred = (track, number) in trees3d.CENTRED
    crown, trunk = colours_of(rgba, foliage, centred)
    if foliage == "cactus":
        return cactus_picture(trees3d.SIDE, crown, seed), pack
    if foliage == "needles" or (foliage not in ("palm", "fan_palm") and trunk[1] > trunk[0]):
        trunk = np.array([88.0, 64.0, 46.0])    # a conifer's foot is needles, not bark: a pine's brown
    rng = random.Random(seed)
    rng_np = np.random.default_rng(seed)
    palette = crown[rng_np.integers(0, len(crown), 300)] if len(crown) else np.array([[90.0, 90.0, 40.0]])
    side = trees3d.SIDE
    big = Image.new("RGBA", (side * SUPER, side * SUPER), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    if foliage == "palm":
        for k in range(3):
            palm_card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk * 0.8)
    elif foliage == "fan_palm":
        for k in range(3):
            fan_palm_card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk * 0.8)
    elif foliage == "flowers":
        greens = crown[crown[:, 1] >= crown[:, 0] - 10.0]
        flowers = crown[crown[:, 0] > crown[:, 1] + 25.0]
        leaf_pal = greens[rng_np.integers(0, len(greens), 300)] if len(greens) else palette
        flw_pal = flowers[rng_np.integers(0, len(flowers), 150)] if len(flowers) else np.array([[225.0, 95.0, 35.0]])
        flower_share = len(flowers) / max(1, len(crown))
        for k in range(3):
            flowers_card(draw, trees3d.RECTS["card%d" % k], rng, leaf_pal, flw_pal, trunk * 0.8, flower_share)
    else:
        for k in range(3):
            card(draw, trees3d.RECTS["card%d" % k], rng, palette, trunk * 0.8, foliage == "leaves")
    out = np.asarray(big.resize((side, side), Image.LANCZOS)).copy()
    a = out[..., 3].astype(float) / 255.0
    out[..., 3] = (np.clip((a - 0.5) * 3.0 + 0.5, 0, 1) * 255).astype(np.uint8)
    out = dilate(out)
    if foliage in ("palm", "fan_palm"):
        palm_bark(out, trees3d.RECTS["bark"], trunk, rng_np)
    else:
        bark(out, trees3d.RECTS["bark"], trunk, rng_np)
    return out, pack


def main():
    only = sys.argv[1:]
    OUT.mkdir(parents=True, exist_ok=True)
    lines = []
    by_key = {}
    for track, number, preset, changes, foliage, height, reach, title in trees3d.TREES:
        name = trees3d.name_of(track, number)
        if only and "%d:%d" % (track, number) not in only:
            pack = game_picture(track, number)[1]
            lines.append((track, number, name, title, pack))
            by_key[(track, number)] = (name, title)
            continue
        picture, pack = make(track, number, foliage, 1977 + 97 * track + number)
        Image.fromarray(picture).save(OUT / (name + ".png"))
        lines.append((track, number, name, title, pack))
        by_key[(track, number)] = (name, title)
        print("%s: %s, %s" % (name, title, foliage))
    # Lines of others' (tools/make_corn.py's rows, make_forest.py's rows, "hide"): kept as they are.
    alias_packs = set()
    alias_lines = []
    for (atrack, anum), (ptrack, pnum) in trees3d.ALIASES.items():
        if (ptrack, pnum) not in by_key:
            continue
        pname, ptitle = by_key[(ptrack, pnum)]
        apack = game_picture(atrack, anum)[1]
        alias_packs.add(apack.lower())
        flags = " centre" if (atrack, anum) in trees3d.CENTRED else ""
        alias_lines.append("%s %s.mesh %s.png%s   # %s alias (trk%03d #%d)\n" % (apack, pname, pname, flags, ptitle, atrack, anum))
    kept = []
    if (OUT / "models.txt").exists():
        for line in (OUT / "models.txt").read_text().splitlines():
            w = line.split()
            if len(w) >= 2 and not line.startswith("#") and w[0].lower() not in alias_packs \
                    and not (w[1].startswith("trk") and w[1].endswith(".mesh")):
                kept.append(line)
    with open(OUT / "models.txt", "w") as f:
        f.write("# The game's pictures drawn as 3D models (src/lib/thrashmodels.cpp, NFS_TREES_3D),\n"
                "# written by tools/make_tree_pictures.py (tools/trees3d.py):\n"
                "# <the game's picture, as texture packs name it: side_hash.png>  <mesh>  <its picture>\n"
                "#   \"centre\": whole-card or crossed-card tree (trunk at s=128); otherwise radial half-tree\n"
                "#   then \"row <s|t><0|1> <height share> <metres> <made for, m> <tallest, m>\": a field's rows along the card\n"
                "#   (its ground at the picture's s or t of 0 or 256), then \"keep\" to draw the card too; \"<picture> - - hide\": drawn as nothing\n")
        for track, number, name, title, pack in lines:
            flags = " centre" if (track, number) in trees3d.CENTRED else ""
            f.write("%s %s.mesh %s.png%s   # %s (trk%03d #%d)\n" % (pack, name, name, flags, title, track, number))
        for aline in alias_lines:
            f.write(aline)
        for line in kept:
            f.write(line + "\n")


if __name__ == "__main__":
    main()
