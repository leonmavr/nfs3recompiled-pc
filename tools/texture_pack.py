#!/usr/bin/env python3
"""Make a texture pack for the game: its pictures, sharper, in place of its own.

    python3 tools/texture_pack.py asphalt [--tracks 0,2,...] [--side 512] [--out DIR] [--photo NAME]
    python3 tools/texture_pack.py list [--tracks ...]     # what it takes for asphalt, and nothing written

The game puts a picture of the pack in place of one of its own when the pack
has one by the right name (NFS_TEXTURE_PACK, by default gamedata/texturepack;
src/lib/thrashrenderer.cpp, texturepack): <side>_<hash>.png, the side of the
game's own and an FNV-1a hash of its full-size texels as the game uploads them
-- for a track's pictures (gamedata/tracks/trkNNN/trNN0.qfs and trNN1.qfs, 16-bit
1555) the bytes the .fsh holds, so a pack is made from the game's files alone,
without running it.  NFS_TEXTURE_PACK_DUMP=DIR has the game write every picture
it uploads under that name, to check against.

**asphalt.** The road's asphalt, a photograph of the real thing: Poly Haven's
asphalt_pit_lane (CC0, in assets/textures/; --photo for another of theirs,
downloaded once into import/textures/), whose 2K scan tiles seamlessly.  Which of a track's
pictures are asphalt is read from the track itself: the pictures of its road --
the polygons of each block's high-detail set (the FRD's chunk 4) that lie flat
(their normal within 32 degrees of upright), lanes left out (the texture blocks'
flag) -- that cover 1000 square units or more, are mostly asphalt-coloured (35%
of their texels or more grey, saturation under 0.16, brightness 0.10 to 0.62)
and are even along the road (their rows' means within 0.01 of each other, and
little fine contrast: no planks, cobbles or grates).  Each polygon of the road
spans its whole picture, so how much road a picture covers is the polygons'
own size (their median edges, in metres: 5 x 6 on Atlantica's road, 3 x 6 at
its edges).  Each picture is then made again at --side (1024):

  - the photograph laid on it as on a real road: a whole number of its tiles
    each way, each --metres (2.5) of road, stretched a little to come out whole,
    so the picture still tiles without a seam;
  - its colour made the game's road's, place by place: the photograph times
    the game's colour (its own grain blurred away, wrapping round) over the
    photograph's mean -- so a road keeps its shade and its edges' gradients,
    and the photograph its own stones, patches and contrast;
  - only where the game's picture is asphalt-coloured (the same test, texel by
    texel, softened); everything else of it -- lane lines and arrows painted on
    it (white and yellow), grass and dirt at its edges, leaves -- as the game's,
    made bigger (Lanczos, wrapping round as the game tiles it) and smooth.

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
ASPHALT_SHARE = 0.35         # of its texels asphalt-coloured
GREY = 0.16                  # saturation under this
DARKEST, LIGHTEST = 0.10, 0.62
EVEN_ROWS = 0.01             # its rows' means' spread: even along the road
FINE_MOST = 0.04             # its fine contrast at most (planks, cobbles, grates have more)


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


def is_asphalt(rgba):
    rgb = rgba[..., :3]
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    share = float((asphalt_share(rgb) > 0.5).mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    rows = float(lum.mean(axis=1).std())
    blurred = np.asarray(Image.fromarray(rgb).convert("L").filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    fine = float((lum - blurred).std())
    ok = share >= ASPHALT_SHARE and rows <= EVEN_ROWS and fine <= FINE_MOST
    return ok, "asphalt %.2f, rows %.3f, fine %.3f" % (share, rows, fine)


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


def remake(rgba, side, picture, span, metres):
    small = Image.fromarray(rgba[..., :3])
    base = wrapped(small, lambda im: im.resize((im.width * side // small.width, im.height * side // small.width),
                                                Image.LANCZOS))
    # The game's colour of the road, its grain blurred away, wrapping round.
    colour = np.asarray(wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / 16))), np.float32)
    looked = wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / 96)))
    mask = asphalt_share(np.asarray(looked))
    mask = np.asarray(wrapped(Image.fromarray((mask * 255).astype(np.uint8)),
                              lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))), np.float32)[..., None] / 255
    real, tiles = photo_tile(picture, side, span, metres)
    # The photograph as it is, its mean colour made the game's road's, place by place.
    asphalt = real * (colour / real.reshape(-1, 3).mean(axis=0))
    out = np.clip(np.asarray(base, np.float32) * (1 - mask) + asphalt * mask, 0, 255).astype(np.uint8)
    return Image.fromarray(out, "RGB"), tiles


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


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["asphalt", "list"])
    parser.add_argument("--tracks", default=",".join(str(k) for k in range(GAME_TRACKS)),
                        help="the game's tracks by number, 0 to 8 (default all)")
    parser.add_argument("--side", type=int, default=1024, help="the new pictures' side, a power of two (1024)")
    parser.add_argument("--metres", type=float, default=2.5, help="how much road one tile of the photograph covers (2.5 m)")
    parser.add_argument("--out", default=str(PACK), help="the pack's folder (gamedata/texturepack)")
    parser.add_argument("--photo", default="asphalt_pit_lane", help="Poly Haven's texture to lay on the road")
    args = parser.parse_args()
    if args.side & (args.side - 1) or not 16 <= args.side <= 4096:
        sys.exit("--side is a power of two, 16 to 4096")
    out = Path(args.out)
    picture = photo(args.photo) if args.what == "asphalt" else None
    written = 0
    made = set()
    for number in (int(t) for t in args.tracks.split(",")):
        frd, qfss = track_files(number)
        if not frd.exists() or not qfss:
            print("trk%03d: no road or pictures, left out" % number)
            continue
        road = road_pictures(frd.read_bytes())
        chosen = []
        for qfs in qfss:
            data, recs = fsh(qfs.read_bytes())
            for q, (area, flat, span) in sorted(road.items()):
                if q >= len(recs) or area < LEAST_AREA or flat < FLAT_SHARE:
                    continue
                name, code, w, h, off = recs[q]
                if code != 0x7e or w != h or w < 16:
                    continue
                rgba = decode1555(data, off, w, h)
                ok, why = is_asphalt(rgba)
                if qfs == qfss[0]:
                    print("trk%03d %s #%d %dx%d: %s -- %s" % (number, qfs.name, q, w, h, why, "asphalt" if ok else "not"))
                if not ok:
                    continue
                file = "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))
                chosen.append(file)
                if args.what == "asphalt" and file not in made:
                    made.add(file)
                    out.mkdir(parents=True, exist_ok=True)
                    image, tiles = remake(rgba, args.side, picture, span, args.metres)
                    image.save(out / file)
                    print("  %s: %.1f x %.1f m, the photograph %d x %d" % (file, span[0], span[1], tiles[0], tiles[1]))
                    written += 1
        print("trk%03d: %d asphalt pictures" % (number, len(set(chosen))))
    if args.what == "asphalt":
        print("%d written to %s" % (written, out))


if __name__ == "__main__":
    main()
