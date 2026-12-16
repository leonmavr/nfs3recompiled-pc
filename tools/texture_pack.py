#!/usr/bin/env python3
"""Make a texture pack for the game: its pictures, sharper, in place of its own.

    python3 tools/texture_pack.py all [--tracks 0,2,...] [--side 512] [--out DIR]
    python3 tools/texture_pack.py asphalt|grass [...]     # one material only
    python3 tools/texture_pack.py list [--tracks ...]     # what each material takes, and nothing written

The game puts a picture of the pack in place of one of its own when the pack
has one by the right name (NFS_TEXTURE_PACK, by default gamedata/texturepack;
src/lib/thrashrenderer.cpp, texturepack): <side>_<hash>.png, the side of the
game's own and an FNV-1a hash of its full-size texels as the game uploads them
-- for a track's pictures (gamedata/tracks/trkNNN/trNN0.qfs and trNN1.qfs, 16-bit
1555) the bytes the .fsh holds, so a pack is made from the game's files alone,
without running it.  NFS_TEXTURE_PACK_DUMP=DIR has the game write every picture
it uploads under that name, to check against.

**asphalt.** The road's asphalt, a photograph of the real thing: Poly Haven's
asphalt_pit_lane (CC0, in assets/textures/; another of theirs, set in
MATERIALS, is downloaded once into import/textures/), whose 2K scan tiles seamlessly.  Which of a track's
pictures are asphalt is read from the track itself: the pictures of its road --
the polygons of each block's high-detail set (the FRD's chunk 4) that lie flat
(their normal within 32 degrees of upright), lanes left out (the texture blocks'
flag) -- that cover 1000 square units or more, are mostly asphalt-coloured (35%
of their texels or more grey, saturation under 0.16, brightness 0.10 to 0.62)
and are even along the road (their rows' means within 0.01 of each other, and
little fine contrast: no planks, cobbles or grates) -- or, with leaves on them
(8% of their texels or more brown, orange, red or yellow), the same test on
their asphalt texels alone, 25% of them or more.  Each polygon of the road
spans its whole picture, so how much road a picture covers is the polygons'
own size (their median edges, in metres: 5 x 6 on Atlantica's road, 3 x 6 at
its edges).  Each picture is then made again at --side (1024):

  - the photograph laid on it as on a real road: a whole number of its tiles
    each way, each 2.5 m of road (MATERIALS), stretched a little to come out whole,
    so the picture still tiles without a seam;
  - its colour made the game's road's, place by place: the photograph times
    the game's colour (its own grain blurred away, wrapping round) over the
    photograph's mean -- so a road keeps its shade and its edges' gradients,
    and the photograph its own stones, patches and contrast;
  - only on the game's picture's own asphalt, texel by texel (asphalt_texels:
    near the colour of the asphalt it is surest of, in hue and, against the
    asphalt round it, in brightness; read through a texel-wide blur, lone
    texels following their neighbours; edges a third of a texel soft), and
    coloured from that asphalt alone: everything else -- lane lines and arrows
    painted on it, grass and dirt at its edges, leaves and their shadows -- the
    game's, made bigger (Lanczos, wrapping round as the game tiles it), lying
    on the photograph's asphalt, not the game's.

**grass.** The ground's grass, kept as the game drew it but sharp: the game's
pictures on the ground (chunk 4, 500 square units or more, 30% of it or more
lying flat) with 25% or more of their texels grass-coloured (green over red
and blue, saturation over 0.18) and little fine contrast (hedges and ivy have
more), and the grass-coloured parts of every other picture made (the road's
grass edges).  No photograph of a lawn as green as the game's is CC0, so its
grass keeps the game's colours and clumps -- its picture made bigger, only
its blocky texels blurred away -- and takes the fine light and shade (blades,
leaves) of Poly Haven's leafy_grass, laid at 1.5 m a tile the same way: its
brightness over its own brightness blurred, times 1.8 (DETAIL_GAIN).  A texel
is one material at most (asphalt first).

**dirt.** The desert tracks' sand, soil and dirt roads (Redrock Ridge, Lost
Canyons) and Hometown's fields and paths, the same way as grass: pictures of
300 square units or more with 35% or more of their texels dirt-coloured (red
over blue by 12 or more, red over green over blue) and half or more of their
area lying flat, either bright on the whole (the mean's brightest channel 150
or more) or a darker field or path (95 or more, green over blue by 20, no
planks' seams across, no leaves' fine contrast -- the other darker warm
pictures are planks, cobbles, leaves and flower beds).  The whole picture is
dirt but for grass-coloured bushes and painted marks (35 over its median
brightness).  The game's picture with its speckle blurred away (1.2 texels; a
darker field keeps its rows, 0.6 as grass), and the fine shade of Poly Haven's
dry_ground_rocks (3 m a tile, its shade up to side/128 wide, times 1.5).  On a dirt picture, only the truly grey
texels (red over blue by 20 or less) take the asphalt -- a road's asphalt strip,
not the pale dirt road.

(A first try took only the photograph's grain, squeezed into a quarter of the
size, over the game's flat colour: it came out as noise, 2026-12-15.)

The pack goes to gamedata/texturepack/ unless --out says another folder; what
is there by the same name is replaced, nothing else touched.
"""
import argparse
import io
import os
import struct
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track                       # noqa: E402  (the FRD reader)
from export_textures import fsh         # noqa: E402  (the .fsh/.qfs reader)

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "gamedata" / "tracks"
PACK = ROOT / "gamedata" / "texturepack"
PHOTOS = ROOT / "import" / "textures"   # photographs downloaded (--photo), not shipped
ASSETS = ROOT / "assets" / "textures"   # the photographs shipped with the port (assets/textures/README.md)
PHOTO_URL = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/2k/{0}/{0}_diff_2k.jpg"

GAME_TRACKS = 9
ROAD_CHUNK = 4               # a block's high-detail polygons
FLAT = 0.85                  # the normal's upward share: within 32 degrees of upright
FLAT_SHARE = 0.8             # of a picture's area on the road that lies flat
LEAST_AREA = 1000.0          # square units of road a picture covers, at least
ASPHALT_SHARE = 0.25         # of its texels asphalt-coloured
GREY = 0.16                  # saturation under this
DARKEST, LIGHTEST = 0.10, 0.62
EVEN_ROWS = 0.01             # its rows' means' spread: even along the road
LEAVES_LEAST = 0.08          # leaves on asphalt: of its texels leaves, at least
FINE_MOST = 0.04             # its fine contrast at most (planks, cobbles, grates have more)
ASPHALT_HUE_NEAR, ASPHALT_HUE_FAR = 8.0, 13.0    # asphalt: hue off the picture's asphalt's (% of brightness)
ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR = 30.0, 55.0   # asphalt: brightness off it (0-255)
GRASS_SHARE = 0.25           # of its texels grass-coloured
GRASS_SAT = 0.18             # grass: saturation over this
GRASS_FINE_MOST = 0.05       # grass: fine contrast at most (bushes, hedges and ivy have more)
GRASS_FLAT = 0.3             # grass: of its area lying flat (the ground; hedges and walls stand up)
GRASS_LEAST_AREA = 500.0     # grass: square units covered, at least
DETAIL_REACH = {"grass": 64, "dirt": 128}   # "detail": the fine shade's widest, side over this
DIRT_WARM = 12.0             # dirt: red over blue by this (0-255), at least
DIRT_SHARE = 0.35            # dirt: of its texels dirt-coloured (Lost Canyons' pale road is less warm)
DIRT_FLAT = 0.5              # dirt: of its area lying flat (the ground and the road; cliffs stand up)
DIRT_GREY_MOST = 20.0        # dirt's pictures: asphalt there only this warm (red over blue, 0-255), at most
DIRT_FIELD_BRIGHT, DIRT_FIELD_YELLOW = 95.0, 20.0   # dirt: a darker field's brightest channel, green over blue
DIRT_FIELD_LINES, DIRT_FIELD_FINE = 0.025, 0.045     # dirt: a darker field's seams across and fine contrast, at most
DIRT_PAINT_OVER = 35.0       # dirt: painted marks, brighter than the picture's median by this (0-255)
DIRT_LEAST_AREA = 300.0      # dirt: square units covered, at least (the desert's small corners too)
DIRT_BRIGHT = 150.0          # dirt: its mean's brightest channel (0-255), at least


def fnv(data):
    h = 0x811c9dc5
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xffffffff
    return h


def decode1555(data, off, w, h):
    px = np.frombuffer(data, dtype="<u2", count=w * h, offset=off + 16).reshape(h, w).astype(np.uint32)
    rgba = np.empty((h, w, 4), np.uint8)
    rgba[..., 0] = ((px >> 10) & 31) * 255 // 31
    rgba[..., 1] = ((px >> 5) & 31) * 255 // 31
    rgba[..., 2] = (px & 31) * 255 // 31
    rgba[..., 3] = np.where(px & 0x8000, 255, 0)
    return rgba


def texture_blocks(track):
    return [(e[44], struct.unpack_from("<H", e, 45)[0]) for e in track["lights"]]


def road_pictures(frd):
    """{qfs index: (area, flat share)} of a track's road polygons."""
    track = port_track.read_nfs3(frd)
    blocks = texture_blocks(track)
    area, flat, sizes = {}, {}, {}
    for b in track["blocks"]:
        chunk = b["chunks"][ROAD_CHUNK]
        if not chunk:
            continue
        v = np.frombuffer(b["vertex_data"], dtype="<f4").reshape(-1, 3)
        for at in range(0, len(chunk["data"]), 14):
            i0, i1, i2, _ = struct.unpack_from("<4H", chunk["data"], at)
            tex = struct.unpack_from("<H", chunk["data"], at + 8)[0] & 0x7ff
            if tex >= len(blocks) or blocks[tex][0]:
                continue   # a lane's
            q = blocks[tex][1]
            n = np.cross(v[i1] - v[i0], v[i2] - v[i0])
            length = float(np.linalg.norm(n))
            if length <= 0:
                continue
            area[q] = area.get(q, 0.0) + length / 2
            # The polygon spans the whole picture: its first edge is the picture's width, its second its height.
            sizes.setdefault(q, []).append((float(np.linalg.norm(v[i1] - v[i0])), float(np.linalg.norm(v[i2] - v[i1]))))
            if abs(n[1]) / length > FLAT:
                flat[q] = flat.get(q, 0.0) + length / 2
    return {q: (a, flat.get(q, 0.0) / a, tuple(np.median(np.array(sizes[q]), axis=0))) for q, a in area.items()}


def asphalt_share(rgb):
    """Per texel, 0 to 1: how asphalt-coloured (soft edges on the three tests)."""
    c = rgb.astype(np.float32) / 255
    mx, mn = c.max(axis=2), c.min(axis=2)
    lum = c @ np.array([0.299, 0.587, 0.114], np.float32)
    sat = (mx - mn) / (mx + 1e-6)

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return (1 - step(sat, GREY - 0.04, GREY + 0.04)) * step(lum, DARKEST - 0.04, DARKEST + 0.04) \
        * (1 - step(lum, LIGHTEST - 0.05, LIGHTEST + 0.05))


def is_asphalt_whole(rgba):
    """The first test, over the whole picture: mostly asphalt-coloured, even
    along the road, without fine contrast."""
    rgb = rgba[..., :3]
    share = float((asphalt_share(rgb) > 0.5).mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    rows = float(lum.mean(axis=1).std())
    blurred = np.asarray(Image.fromarray(rgb).convert("L").filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    fine = float((lum - blurred).std())
    return share >= 0.35 and rows <= 0.01 and fine <= FINE_MOST


def leaf_share(rgb):
    """Of the picture's texels, the share that are leaves: brown, orange, red
    or yellow, and colourful."""
    c = rgb.astype(np.float32) / 255
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx, mn = c.max(axis=2), c.min(axis=2)
    sat = (mx - mn) / (mx + 1e-6)
    return float(((r > g * 1.08) & (g >= b) & (sat > 0.3) & (mx > 0.15)).mean())


def is_asphalt(rgba):
    """Mostly road: a share of its texels asphalt (asphalt_texels) -- the rest
    may be leaves, paint, dirt or a kerb over it -- and that asphalt even along
    the road and without fine contrast (no planks, cobbles, grates)."""
    rgb = rgba[..., :3]
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    m, ref = asphalt_texels(rgb)
    share = float((m > 0.5).mean())
    if share < 0.05:
        return False, "asphalt %.2f" % share
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    w = (m > 0.5).astype(np.float32)
    rows_w = w.sum(axis=1)
    means = (lum * w).sum(axis=1)[rows_w >= 3] / rows_w[rows_w >= 3]
    rows = float(means.std()) if len(means) >= 4 else 1.0
    # Fine contrast against the asphalt's own neighbourhood, on asphalt only.
    local = wrap_blur(lum * w, 1.5) / np.maximum(wrap_blur(w, 1.5), 1e-3)
    fine = float(np.sqrt(((lum - local) ** 2 * w).sum() / max(w.sum(), 1)))
    leaves = leaf_share(rgb)
    # Asphalt as it was taken first, or a road the leaves lie on (the test on
    # its asphalt alone): not a dark deck, a kerb or a snow bank.
    ok = is_asphalt_whole(rgba) or (leaves >= LEAVES_LEAST and share >= ASPHALT_SHARE
                                    and rows <= EVEN_ROWS and fine <= FINE_MOST)
    return ok, "asphalt %.2f, rows %.3f, fine %.3f, leaves %.2f" % (share, rows, fine, leaves)


def grass_share(rgb):
    """Per texel, 0 to 1: how grass-coloured -- green over red and blue, and
    colourful enough not to be a grey with a tint (soft edges)."""
    c = rgb.astype(np.float32) / 255
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx, mn = c.max(axis=2), c.min(axis=2)
    sat = (mx - mn) / (mx + 1e-6)

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return step(g / (r + 1e-3), 1.0, 1.08) * step(g / (b + 1e-3), 1.05, 1.15) * step(sat, GRASS_SAT - 0.04, GRASS_SAT + 0.04) \
        * step(mx, 0.04, 0.08)


def is_grass(rgba, flat):
    rgb = rgba[..., :3]
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    share = float((grass_share(rgb) > 0.5).mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    blurred = np.asarray(Image.fromarray(rgb).convert("L").filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    fine = float((lum - blurred).std())
    ok = share >= GRASS_SHARE and fine <= GRASS_FINE_MOST and flat >= GRASS_FLAT
    return ok, "grass %.2f, fine %.3f, flat %.2f" % (share, fine, flat)


def dirt_share(rgb):
    """Per texel, 0 to 1: how dirt-coloured -- sand, soil, a dirt road: warm
    (red over green over blue, red over blue by 12 of 255 or more), not green,
    not dark (soft edges)."""
    c = rgb.astype(np.float32)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return step(r - b, DIRT_WARM - 6, DIRT_WARM + 6) * step(r / (g + 1), 0.95, 1.0) * step(g / (b + 1), 0.92, 0.98) \
        * step(c.max(axis=2), 25, 40)


def is_dirt(rgba, flat):
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3]
    share = float((dirt_share(rgb) > 0.5).mean())
    mean = rgb.reshape(-1, 3).mean(axis=0)
    bright = float(mean.max())
    yellow = float(mean[1] - mean[2])
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    rows = lum.mean(axis=1)
    lines = float((rows - wrap_blur(rows[:, None], 3)[:, 0]).std())   # planks' seams across
    fine = float((lum - wrap_blur(lum, 1.0)).std())                    # leaves, cobbles
    ok = share >= DIRT_SHARE and flat >= DIRT_FLAT and (
        bright >= DIRT_BRIGHT
        or bright >= DIRT_FIELD_BRIGHT and yellow >= DIRT_FIELD_YELLOW and lines <= DIRT_FIELD_LINES
        and fine <= DIRT_FIELD_FINE)
    return ok, "dirt %.2f, flat %.2f, bright %.0f, yellow %.0f, lines %.3f, fine %.3f" % (
        share, flat, bright, yellow, lines, fine)


def wrapped(image, op):
    """op on the picture tiled 3 x 3, the middle kept: what wraps round at its edges."""
    w, h = image.size
    big = Image.new(image.mode, (w * 3, h * 3))
    for y in range(3):
        for x in range(3):
            big.paste(image, (x * w, y * h))
    out = op(big)
    W, H = out.size
    return out.crop((W // 3, H // 3, 2 * W // 3, 2 * H // 3))


def wrap_blur(a, sigma):
    """A Gaussian blur of a (H x W or H x W x C, float) that wraps round, as the
    game tiles its pictures (through the FFT)."""
    h, w = a.shape[:2]
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    g = np.exp(-2 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy))
    if a.ndim == 3:
        g = g[..., None]
    return np.real(np.fft.ifft2(np.fft.fft2(a, axes=(0, 1)) * g, axes=(0, 1)))


def asphalt_texels(rgb):
    """Per texel of the game's picture, 0 to 1: its asphalt -- near the
    picture's own asphalt colour (the median of its texels that asphalt_share
    is surest of), in hue and in brightness, so that leaves, their shadows,
    dirt, grass and paint on it are not.  Read through a blur of a texel's
    width (16-bit colour steps are coarse), lone texels then following their
    neighbours.  With the asphalt's colour."""
    c = wrap_blur(rgb.astype(np.float32), 0.6)
    share = asphalt_share(np.clip(c, 0, 255).astype(np.uint8))
    sure = share > 0.5
    if sure.sum() < 8:
        return np.zeros(share.shape, np.float32), None
    ref = np.median(c[sure], axis=0)
    weights = np.array([0.299, 0.587, 0.114], np.float32)
    lum = c @ weights

    def near(x, a, b):
        return np.clip((b - x) / (b - a), 0, 1)

    reflum = float(ref @ weights)
    # Hue as each channel over the brightness: a dark green is as far from a
    # dark grey as a bright green from a bright grey.
    off = np.linalg.norm(((c - lum[..., None]) / (lum[..., None] + 16) - (ref - reflum) / (reflum + 16)) * 100, axis=-1)
    hue = near(off, ASPHALT_HUE_NEAR, ASPHALT_HUE_FAR)
    m = hue * near(np.abs(lum - reflum), ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR)
    # The brightness then against the asphalt's round each texel (a road
    # darker at one side than the other); the hue against the whole's.
    spread = rgb.shape[1] / 8
    weight = wrap_blur(m, spread)
    local = wrap_blur(lum * m, spread) / np.maximum(weight, 1e-4)
    trust = np.clip(weight / 0.3, 0, 1)
    m = hue * near(np.abs(lum - (local * trust + reflum * (1 - trust))), ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR)
    around = sum(np.roll(np.roll(m, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    m = np.where(around < 0.35, np.minimum(m, around), np.where(around > 0.7, np.maximum(m, around), m))
    return m.astype(np.float32), ref


def photo_tile(picture, side, span, metres):
    """The photograph laid over a picture of the road that spans span (its width
    and its height, in the world's units, metres) as it lies on a real road:
    a whole number of the photograph's tiles each way, each `metres` across,
    so the picture still tiles without a seam."""
    across = max(1, round(span[0] / metres))
    along = max(1, round(span[1] / metres))
    # Whole tiles side by side at the photograph's own size, then the lot made
    # the picture's size, wrapping round: no seam where a tile meets the next.
    tile = picture.resize((1024, 1024), Image.LANCZOS)
    tiled = Image.new("RGB", (1024 * across, 1024 * along))
    for y in range(along):
        for x in range(across):
            tiled.paste(tile, (x * 1024, y * 1024))
    out = wrapped(tiled, lambda im: im.resize((im.width * side // tiled.width, im.height * side // tiled.height),
                                                Image.LANCZOS))
    return np.asarray(out, np.float32), (across, along)


def remake(rgba, side, layers, span, takes=()):
    """The picture made again at side: for each material of layers -- (its
    colour test, its photograph, the metres of ground a tile of it covers) --
    the photograph where the game's picture is that colour, the game's own
    (made bigger) everywhere else."""
    small = Image.fromarray(rgba[..., :3])
    base = wrapped(small, lambda im: im.resize((im.width * side // small.width, im.height * side // small.width),
                                                Image.LANCZOS))
    scale = side / small.width
    looked = np.asarray(wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / 96))))

    def bigger(a):
        """A per-texel map of the game's picture at side, wrapping round, its
        edges a texel soft."""
        im = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
        im = wrapped(im, lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                           Image.BILINEAR).filter(ImageFilter.GaussianBlur(scale * 0.35)))
        return np.asarray(im, np.float32)[..., None] / 255
    out = np.asarray(base, np.float32)
    covered = np.zeros((side, side, 1), np.float32)
    tiles = []
    for name, share, picture, metres, kind, gain, soften in layers:
        if name == "dirt" and name not in takes:
            continue   # dirt only on the dirt's own pictures (not leaves, not kerbs)
        if kind == "photo":
            # Asphalt texel by texel of the game's own picture: under leaves,
            # paint or dirt the photograph's asphalt, not the game's.
            texels, ref = asphalt_texels(rgba[..., :3])
            if "dirt" in takes and "asphalt" not in takes:
                # On dirt's pictures only the truly grey (a road's asphalt
                # strip), never the pale dirt road it is near in colour to.
                blurred = wrap_blur(rgba[..., :3].astype(np.float32), 0.6)
                warm = blurred[..., 0] - blurred[..., 2]
                texels = texels * np.clip((DIRT_GREY_MOST + 6 - warm) / 12, 0, 1)
            mask = bigger(texels)
            # The road's colour, from its asphalt alone (leaves' colour left
            # out), wrapping round; where there is little asphalt, its own.
            sure = texels[..., None]
            spread = small.width / 16
            weight = wrap_blur(sure, spread)
            mean = wrap_blur(rgba[..., :3].astype(np.float32) * sure, spread) / np.maximum(weight, 1e-4)
            trust = np.clip(weight / 0.25, 0, 1)
            mean = mean * trust + (ref if ref is not None else mean.mean(axis=(0, 1))) * (1 - trust)
            colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                        lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                                           Image.BICUBIC)), np.float32)
        elif name == "dirt":
            # A dirt picture is dirt all over (its pale and its warm texels),
            # but for painted marks -- texels well over its median brightness,
            # kept sharp as the game's -- and grass-coloured bushes (the grass's).
            lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
            marks = np.clip((lum - np.median(lum) - DIRT_PAINT_OVER) / 10, 0, 1)
            white = bigger(marks)[..., 0]
            mask = np.asarray(wrapped(Image.fromarray(((1 - np.maximum(white, grass_share(looked))) * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
        else:
            mask = share(looked)
            mask = np.asarray(wrapped(Image.fromarray((mask * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
        mask = np.minimum(mask, 1 - covered)   # a texel is one material at most
        if float(mask.max()) <= 0:
            continue
        real, n = photo_tile(picture, side, span, metres)
        tiles.append(n)
        if kind == "photo":
            # The photograph as it is, its mean colour made the game's, place by place.
            layer = real * (colour / real.reshape(-1, 3).mean(axis=0))
        else:
            # The game's own clumps and colours (only its blocky texels blurred
            # away), with the photograph's fine light and shade -- blades, leaves
            # -- over them: it still looks like the game's grass, only sharp.
            # A darker field (Hometown's) keeps its rows as grass keeps its clumps.
            keep = soften if name != "dirt" or rgba[..., :3].reshape(-1, 3).mean(axis=0).max() >= DIRT_BRIGHT \
                else MATERIALS["grass"][6]
            near = np.asarray(wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / small.width * keep))),
                              np.float32)
            lum = real @ np.array([0.299, 0.587, 0.114], np.float32)
            lit = np.asarray(wrapped(Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8)),
                                     lambda im: im.filter(ImageFilter.GaussianBlur(side / DETAIL_REACH[name]))),
                              np.float32)
            fine = np.clip(1 + gain * (lum / (lit + 4) - 1), 0.2, 2.2)[..., None]
            layer = near * fine
        out = out * (1 - mask) + layer * mask
        covered += mask
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB"), tiles


def photo(name):
    shipped = ASSETS / (name + "_diff_2k.jpg")
    if shipped.exists():
        return Image.open(shipped).convert("RGB")
    PHOTOS.mkdir(parents=True, exist_ok=True)
    path = PHOTOS / (name + "_diff_2k.jpg")
    if not path.exists():
        url = PHOTO_URL.format(name)
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            path.write_bytes(r.read())
    return Image.open(path).convert("RGB")


def track_files(number):
    folder = TRACKS / ("trk%03d" % number)
    frd = folder / ("tr%02x.frd" % number)
    qfs = [folder / ("tr%02x%d.qfs" % (number, k)) for k in (0, 1)]
    return frd, [q for q in qfs if q.exists()]


MATERIALS = {
    # name: (its colour test, its picture test, Poly Haven's photograph, metres of ground
    # a tile covers, "photo" to lay the photograph recoloured or "detail" to keep the
    # game's picture and add the photograph's fine shade, how strongly that shade shows,
    # and for "detail" how much of the game's picture is blurred away, in its texels:
    # grass keeps its clumps, dirt's texels are only speckle)
    "asphalt": (asphalt_share, lambda rgba, flat: is_asphalt(rgba) if flat >= FLAT_SHARE else (False, "not flat"),
                "asphalt_pit_lane", 2.5, "photo", 1.0, 0.0),
    "dirt": (dirt_share, is_dirt, "dry_ground_rocks", 3.0, "detail", 1.5, 1.2),
    "grass": (grass_share, is_grass, "leafy_grass", 1.5, "detail", 1.8, 0.6),
}


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["all", "list"] + sorted(MATERIALS),
                        help="all the materials, one of them, or list what each would take")
    parser.add_argument("--tracks", default=",".join(str(k) for k in range(GAME_TRACKS)),
                        help="the game's tracks by number, 0 to 8 (default all)")
    parser.add_argument("--side", type=int, default=1024, help="the new pictures' side, a power of two (1024)")
    parser.add_argument("--out", default=str(PACK), help="the pack's folder (gamedata/texturepack)")
    args = parser.parse_args()
    if args.side & (args.side - 1) or not 16 <= args.side <= 4096:
        sys.exit("--side is a power of two, 16 to 4096")
    out = Path(args.out)
    names = sorted(MATERIALS) if args.what in ("all", "list") else [args.what]
    # Every material's layer goes on every picture made (the road's grass edges
    # too); which a picture was taken for decides the rest (remake).
    layers = [] if args.what == "list" else [(m, MATERIALS[m][0], photo(MATERIALS[m][2])) + MATERIALS[m][3:]
                                             for m in sorted(MATERIALS)]
    written = 0
    made = set()
    for number in (int(t) for t in args.tracks.split(",")):
        frd, qfss = track_files(number)
        if not frd.exists() or not qfss:
            print("trk%03d: no road or pictures, left out" % number)
            continue
        road = road_pictures(frd.read_bytes())
        chosen = {m: set() for m in names}
        for qfs in qfss:
            data, recs = fsh(qfs.read_bytes())
            for q, (area, flat, span) in sorted(road.items()):
                if q >= len(recs) or area < min(LEAST_AREA, GRASS_LEAST_AREA, DIRT_LEAST_AREA):
                    continue
                name, code, w, h, off = recs[q]
                if code != 0x7e or w != h or w < 16:
                    continue
                rgba = decode1555(data, off, w, h)
                file = "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))
                takes = []
                for m in names:
                    least = {"asphalt": LEAST_AREA, "dirt": DIRT_LEAST_AREA}.get(m, GRASS_LEAST_AREA)
                    ok, why = MATERIALS[m][1](rgba, flat) if area >= least else (False, "too little")
                    if ok and m == "dirt" and ("asphalt" in takes or "asphalt" not in names and area >= LEAST_AREA
                                               and flat >= FLAT_SHARE and is_asphalt(rgba)[0]):
                        ok, why = False, "asphalt first"
                    if qfs == qfss[0] and (ok or args.what == "list"):
                        print("trk%03d %s #%d %dx%d: %s -- %s" % (number, qfs.name, q, w, h, why, m if ok else "not " + m))
                    if ok:
                        takes.append(m)
                        chosen[m].add(file)
                if not takes or args.what == "list" or file in made:
                    continue
                made.add(file)
                out.mkdir(parents=True, exist_ok=True)
                image, tiles = remake(rgba, args.side, layers, span, takes)
                image.save(out / file)
                written += 1
        print("trk%03d: %s" % (number, ", ".join("%d %s" % (len(chosen[m]), m) for m in names)))
    if args.what != "list":
        print("%d written to %s" % (written, out))


if __name__ == "__main__":
    main()
