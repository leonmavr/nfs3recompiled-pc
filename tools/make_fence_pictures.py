#!/usr/bin/env python3
"""Generate 512x512 textures for all 3D fences (assets/trees/fence_*.png) and update models.txt.

    python3 tools/make_fence_pictures.py

Uses the repository's CC0 wood planks texture (assets/textures/wood_planks_diff_2k.jpg)
tinted to each track's own original QFS fence colours for wood fences, and crisp
procedural PBR-inspired diffuse textures (brushed aluminum, galvanized steel, crimson
painted steel, forged charcoal-black wrought iron, yellow/black hazard stripes, orange/
white pennants, and alpha-cutout diamond chain-link wire mesh) for metal fences.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "trees"
TRACKS = ROOT / "gamedata" / "tracks"
WOOD_PHOTO = ROOT / "assets" / "textures" / "wood_planks_diff_2k.jpg"
SIDE = 512

sys.path.insert(0, str(Path(__file__).resolve().parent))
import fences3d  # noqa: E402
from make_tree_pictures import dilate  # noqa: E402
from texture_pack import decode1555, fnv, fsh  # noqa: E402


def game_picture(track, number):
    folder = TRACKS / ("trk%03d" % track)
    qfs = folder / ("tr%02x0.qfs" % track)
    if not qfs.exists():
        qfs = sorted(folder.glob("tr*0.qfs"))[0]
    data, recs = fsh(qfs.read_bytes())
    name, code, w, h, off = recs[number]
    return decode1555(data, off, w, h), "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))


def load_wood_grain():
    im = Image.open(WOOD_PHOTO).convert("RGB")
    # Crop a clean grain tile and convert to normalized luminance variation centered at 1.0
    arr = np.asarray(im.resize((SIDE, SIDE), Image.LANCZOS), dtype=float)
    lum = 0.299 * arr[..., 0] + 0.587 * arr[..., 1] + 0.114 * arr[..., 2]
    lum = lum / max(1.0, lum.mean())
    return np.clip(lum, 0.45, 1.55)


def fbm_noise(h, w, rng, scales=((4, 0.45), (12, 0.30), (32, 0.25))):
    acc = np.zeros((h, w), dtype=float)
    for sc, wt in scales:
        gh, gw = max(2, h // sc), max(2, w // sc)
        g = rng.normal(size=(gh, gw))
        g = (g - g.min()) / max(1e-6, np.ptp(g))
        im = Image.fromarray((g * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
        acc += wt * (np.asarray(im, dtype=float) / 255.0 - 0.5)
    std = acc.std()
    return acc / std if std > 1e-6 else acc


def sample_rgb(rgba, percentile=60):
    px = rgba[rgba[..., 3] > 0][:, :3].astype(float)
    if not len(px):
        return np.array([140.0, 140.0, 140.0])
    # Slightly brighter than raw mean so textured wood/metal reads clearly under vertex shade
    return np.percentile(px, percentile, axis=0)


def make_wood(grain, base_rgb, painted=False, rng=None):
    # Painted wood uses gentler grain contrast; rustic wood preserves stronger planks & dirt
    contrast = 0.18 if painted else 0.42
    g = 1.0 + (grain - 1.0) * contrast
    yy = np.linspace(0, 1, SIDE)[:, None]
    # Subtle ground-splash weathering near the bottom (v near 1.0)
    dirt = 1.0 - (0.08 if painted else 0.18) * (yy ** 3.0)
    n = 1.0 + 0.04 * fbm_noise(SIDE, SIDE, rng, ((8, 0.5), (24, 0.5)))
    rgb = base_rgb[None, None, :] * (g * dirt * n)[..., None]
    out = np.empty((SIDE, SIDE, 4), dtype=np.uint8)
    out[..., :3] = np.clip(rgb, 0, 255).astype(np.uint8)
    out[..., 3] = 255
    return out


def make_metal_region(h, w, base_rgb, rng, brushed=True, iron=False):
    n_macro = fbm_noise(h, w, rng, ((16, 0.5), (48, 0.5)))
    if brushed:
        # Fine horizontal brushed streaks
        row_noise = rng.normal(size=(h, max(4, w // 32)))
        row_noise = (row_noise - row_noise.min()) / max(1e-6, np.ptp(row_noise)) - 0.5
        im = Image.fromarray(((row_noise + 0.5) * 255).astype(np.uint8)).resize((w, h), Image.BILINEAR)
        streak = (np.asarray(im, dtype=float) / 255.0 - 0.5) * 0.16
        mod = 1.0 + streak + n_macro * 0.05
    elif iron:
        # Forged hammered iron speckles
        ham = fbm_noise(h, w, rng, ((4, 0.55), (12, 0.45)))
        mod = 1.0 + ham * 0.16 + n_macro * 0.06
    else:
        # Galvanized spangle
        sp = fbm_noise(h, w, rng, ((6, 0.6), (18, 0.4)))
        mod = 1.0 + sp * 0.12 + n_macro * 0.05
    rgb = base_rgb[None, None, :] * mod[..., None]
    return np.clip(rgb, 0, 255).astype(np.uint8)


def make_hazard_stripes(h, w, yellow=(225, 190, 28), black=(28, 28, 30), period=64, rng=None):
    yy, xx = np.mgrid[0:h, 0:w]
    stripe = ((xx + yy) // (period // 2)) % 2 == 0
    rgb = np.empty((h, w, 3), dtype=float)
    rgb[stripe] = yellow
    rgb[~stripe] = black
    if rng is not None:
        grime = 1.0 + 0.06 * fbm_noise(h, w, rng, ((8, 0.5), (32, 0.5)))
        rgb *= grime[..., None]
    return np.clip(rgb, 0, 255).astype(np.uint8)


def make_pennant_fabric(h, w, orange=(205, 82, 42), white=(228, 222, 210), rng=None):
    yy = np.mgrid[0:h, 0:w][0]
    band = (yy // 42) % 2 == 0
    rgb = np.empty((h, w, 3), dtype=float)
    rgb[band] = orange
    rgb[~band] = white
    if rng is not None:
        weave = 1.0 + 0.05 * fbm_noise(h, w, rng, ((4, 0.6), (16, 0.4)))
        rgb *= weave[..., None]
    return np.clip(rgb, 0, 255).astype(np.uint8)


def make_chainlink_mesh(h, w, wire_rgb, rng):
    """Crisp alpha-cutout diamond wire mesh on transparent background."""
    super_s = 2
    big = Image.new("RGBA", (w * super_s, h * super_s), (0, 0, 0, 0))
    draw = ImageDraw.Draw(big)
    step = 28 * super_s
    lw = max(3, int(3.8 * super_s))
    col = tuple(int(max(0, min(255, v))) for v in wire_rgb) + (255,)
    hi = tuple(int(max(0, min(255, v * 1.15 + 18))) for v in wire_rgb) + (255,)
    W, H = w * super_s, h * super_s
    for k in range(-H, W + H, step):
        draw.line([(k, 0), (k + H, H)], fill=col, width=lw)
        draw.line([(k, 0), (k - H, H)], fill=hi, width=lw)
    out = np.asarray(big.resize((w, h), Image.LANCZOS)).copy()
    a = out[..., 3].astype(float) / 255.0
    out[..., 3] = (np.clip((a - 0.35) * 3.5 + 0.5, 0, 1) * 255).astype(np.uint8)
    out = dilate(out, rounds=24)
    return out


def make_texture(rgba, kind, grain, seed):
    rng = np.random.default_rng(seed)
    half = SIDE // 2
    out = np.empty((SIDE, SIDE, 4), dtype=np.uint8)
    out[..., 3] = 255

    if kind == "wood_painted":
        base = sample_rgb(rgba, 72)
        base = np.maximum(base, np.array([150.0, 146.0, 138.0]))  # keep painted white clean
        return make_wood(grain, base, painted=True, rng=rng)

    if kind == "wood_rustic":
        base = sample_rgb(rgba, 62)
        base = np.clip(base, np.array([58.0, 42.0, 28.0]), np.array([185.0, 135.0, 95.0]))
        return make_wood(grain, base, painted=False, rng=rng)

    if kind == "metal_brushed":
        base = sample_rgb(rgba, 68)
        lum = float(base.mean())
        base = np.array([lum * 1.02, lum * 1.03, lum * 1.06])
        base = np.clip(base, 118.0, 185.0)
        out[..., :3] = make_metal_region(SIDE, SIDE, base, rng, brushed=True)
        return out

    if kind == "metal_galv":
        base = sample_rgb(rgba, 65)
        lum = float(base.mean())
        base = np.array([lum * 0.99, lum * 1.0, lum * 1.03])
        base = np.clip(base, 95.0, 178.0)
        out[..., :3] = make_metal_region(SIDE, SIDE, base, rng, brushed=False)
        return out

    if kind == "metal_painted":
        base = sample_rgb(rgba, 68)
        # Keep crimson rich and readable
        out[..., :3] = make_metal_region(SIDE, SIDE, np.clip(base, 40.0, 210.0), rng, brushed=True)
        return out

    if kind == "metal_painted_slat":
        base = sample_rgb(rgba, 68)
        frame = np.clip(base * 0.62, 32.0, 125.0)
        out[:, :half, :3] = make_metal_region(SIDE, half, np.clip(base, 45.0, 210.0), rng, brushed=True)
        out[:, half:, :3] = make_metal_region(SIDE, half, frame, rng, brushed=False)
        return out

    if kind == "iron_black":
        # Forged charcoal-black (lifted slightly from pure 0 so scrollwork reads against dark foliage)
        base = np.array([34.0, 38.0, 44.0])
        out[..., :3] = make_metal_region(SIDE, SIDE, base, rng, brushed=False, iron=True)
        return out

    if kind == "hazard_guardrail":
        galv = np.array([150.0, 152.0, 158.0])
        out[:, :half, :3] = make_hazard_stripes(SIDE, half, rng=rng)
        out[:, half:, :3] = make_metal_region(SIDE, half, galv, rng, brushed=False)
        return out

    if kind == "hazard_barricade":
        cream = make_wood(grain, np.array([182.0, 174.0, 156.0]), painted=True, rng=rng)[:, half:, :3]
        out[:, :half, :3] = make_hazard_stripes(SIDE, half, period=56, rng=rng)
        out[:, half:, :3] = cream
        return out

    if kind == "pennant":
        rail = np.array([115.0, 110.0, 102.0])
        out[:, :half, :3] = make_wood(grain, rail, painted=False, rng=rng)[:, :half, :3]
        out[:, half:, :3] = make_pennant_fabric(SIDE, half, rng=rng)
        return out

    if kind == "chainlink":
        base = sample_rgb(rgba, 65)
        wire = np.clip(base * 0.92, 130.0, 215.0)
        post = np.clip(wire * 0.82, 105.0, 180.0)
        out[:, :half, :3] = make_metal_region(SIDE, half, post, rng, brushed=False)
        out[:, :half, 3] = 255
        out[:, half:, :] = make_chainlink_mesh(SIDE, half, wire, rng)
        return out

    raise ValueError("unknown material_kind: %s" % kind)


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    grain = load_wood_grain()
    fence_lines = []
    for idx, (track, qidx, mesh, tex_name, axis, panel_len, kind, title) in enumerate(fences3d.FENCES):
        rgba, pack = game_picture(track, qidx)
        tex = make_texture(rgba, kind, grain, 4200 + 37 * track + qidx)
        Image.fromarray(tex).save(OUT / (tex_name + ".png"))
        fence_lines.append("%s %s.mesh %s.png fence %s %.1f   # %s (trk%03d #%d)"
                           % (pack, mesh, tex_name, axis, panel_len, title, track, qidx))
        print("%s.png: %s (%s -> %s.mesh)" % (tex_name, title, pack, mesh))

    # Preserve all non-fence lines in models.txt
    models_txt = OUT / "models.txt"
    kept = []
    if models_txt.exists():
        for line in models_txt.read_text().splitlines():
            w = line.split()
            if len(w) >= 4 and not line.startswith("#") and w[3] == "fence":
                continue
            kept.append(line)
    # Remove trailing blank lines
    while kept and not kept[-1].strip():
        kept.pop()
    with open(models_txt, "w") as f:
        for line in kept:
            f.write(line + "\n")
        for line in fence_lines:
            f.write(line + "\n")
    print("Updated %s with %d fence entries (%d existing lines kept)." % (models_txt, len(fence_lines), len(kept)))


if __name__ == "__main__":
    main()
