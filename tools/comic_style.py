#!/usr/bin/env python3
"""The look of the career's comic pictures: noir ink, and the sodium light apart.

    python3 tools/comic_style.py raw/ assets/career/art/       # the whole folder
    python3 tools/comic_style.py raw/danny_calm.png out/       # one picture
    python3 tools/comic_style.py raw/ out/ --compare           # also before | night | lit, in raw/compare/
    python3 tools/comic_style.py raw/ out/ --outline 5 --dark 0.4

Each picture gives two, with the same lines and shapes to the pixel:
    danny_calm.png        at night, in blue
    danny_calm_lit.png    the same under a sodium lamp, in orange
The lamp itself is in neither.  Whoever draws the page shows the night picture and
lays the lit one over it where the moving lamp shines.

No AI: plain arithmetic, so the same picture and settings always give the same
result, and every panel gets the same colours.  Needs numpy and Pillow.
The pictures in raw/ themselves are never changed.

What it does to each picture
  1. crops it to 5:3 and scales it to 1200 x 720 (look_yard: 2000 x 600);
  2. melts small detail into flat shapes;
  3. sets its tones so that every panel has about the same share of shadow, and
     cuts them into a few flat steps, each with one night and one sodium colour;
  4. draws thick black outlines round the shapes, and drops specks.
Colours of the picture itself do not matter, only light and dark.

A picture that needs other settings: comic_style.ini in the input folder.
    [danny_calm]
    dark = 0.2
    size = 700x900
"""
import argparse
import configparser
import os
import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
from PIL import Image, ImageOps

KINDS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
SIZES = {"look_yard": "2000x600"}          # every other picture: --size

# name: (default, type, help); each one is an option and a key of comic_style.ini
SETTINGS = {
    "size": ("1200x720", str, "size of the result, or keep: its own shape, at most 1600 long"),
    "outline": (4.0, float, "width of the outlines in pixels; 0 is none"),
    "lines": (0.5, float, "0 to 1: how faint an edge still gets an outline"),
    "flat": (4.0, float, "size in pixels of the detail that melts into flat shapes; 0 keeps all"),
    "steps": (5, int, "flat tones from black to paper"),
    "dark": (0.3, float, "0 to 1: how much of the picture goes to shadow"),
    "contrast": (1.2, float, "1 is soft; 2 leaves little between black and paper"),
    "detail": (0.25, float, "local contrast, which brings faces out of the shadow"),
    "focus_x": (0.5, float, "0 to 1: which part the crop keeps, left to right"),
    "focus_y": (0.5, float, "the same, top to bottom"),
}

# The colours, from shadow to light; edit them here to change every panel.
NIGHT = ["#07080d", "#121a31", "#283860", "#566a92", "#a3b1c8"]
SODIUM = ["#07080d", "#6b2a0e", "#d0620f", "#ff9f2e", "#ffeab8"]


def blur(a, sigma):
    """Gaussian blur, along the rows and then the columns."""
    r = max(1, int(np.ceil(sigma * 3)))
    k = np.exp(-np.arange(-r, r + 1) ** 2 / (2 * max(sigma, 0.1) ** 2))
    k = (k / k.sum()).astype(np.float32)
    for _ in range(2):
        n = a.shape[1]
        full = np.pad(a, ((0, 0), (r, r)), "edge").astype(np.float32)
        a = sum(k[i] * full[:, i:i + n] for i in range(2 * r + 1)).T
    return a


def step(lo, hi, x):
    t = np.clip((x - lo) / (hi - lo), 0, 1)
    return t * t * (3 - 2 * t)


def ink(text):
    text = text.strip().lstrip("#")
    if len(text) != 6:
        raise ValueError(f"colour '{text}': write it as #ff9a2e")
    return np.array([int(text[i:i + 2], 16) for i in (0, 2, 4)], np.uint8)


def melt(rgb, radius):
    """Flat shapes with sharp edges: a bilateral filter, along the rows and then the
    columns, three times.  A pixel is averaged with neighbours of a like colour only."""
    r = max(1, int(round(radius * 2)))
    for _ in range(3):
        for _ in range(2):
            n = rgb.shape[1]
            full = np.pad(rgb, ((0, 0), (r, r), (0, 0)), "edge")
            total, weight = np.zeros_like(rgb), np.zeros(rgb.shape[:2] + (1,), np.float32)
            for i in range(2 * r + 1):
                other = full[:, i:i + n]
                far = ((other - rgb) ** 2).sum(2, keepdims=True)
                k = np.exp(-(i - r) ** 2 / (2 * radius ** 2) - far / (2 * 0.12 ** 2))
                total += k * other
                weight += k
            rgb = (total / weight).transpose(1, 0, 2)
    return rgb


def flat_steps(tone, steps):
    """tone (0..1) cut into flat steps 0..1, with edges about a pixel wide."""
    at = tone * steps - 0.5
    slope = np.hypot(*np.gradient(at))
    low = np.floor(at)
    cut = np.clip((at - low - 0.5) / np.maximum(slope, 1e-4) + 0.5, 0, 1)
    return np.clip(low + cut, 0, steps - 1) / (steps - 1)


def coloured(level, pen, colours):
    table = np.array([ink(c) for c in colours], np.float32)
    where = np.linspace(0, 1, len(colours))
    out = np.stack([np.interp(level, where, table[:, c]) for c in range(3)], 2)
    out = out * (1 - pen[..., None]) + table[0] * pen[..., None]
    return Image.fromarray((out + 0.5).astype(np.uint8))


def outlines(shapes, drawn, width, faint):
    """1 where an outline goes: the dark side of each edge between `shapes`, and the
    lines that are already `drawn` in the picture, made as wide."""
    def dark_side(rgb, near, far):
        return np.max([blur(rgb[..., c], far) - blur(rgb[..., c], near) for c in range(3)], 0)
    def no_specks(pen, share):                      # a speck has little ink round it; a line has much
        return pen * (blur(pen, width * 2.5) > share)
    limit = 0.015 + 0.05 * (1 - faint)
    pen = no_specks((dark_side(shapes, width * 0.4, width * 1.1) > limit).astype(np.float32), 0.10)
    thin = no_specks((dark_side(drawn, width * 0.25, width * 0.9) > limit * 2.5).astype(np.float32), 0.08)
    wide = blur(thin, width * 0.3) > 0.25
    return step(0.35, 0.65, blur(np.maximum(pen, wide), width * 0.3))


def stylize(picture, s):
    """The picture (an RGB image already at its final size) at night and lit, and its share of black."""
    src = np.asarray(picture, np.float32) / 255
    unit = src.shape[0] / 720                       # the sizes below are for 720 lines
    lum = np.array([0.30, 0.59, 0.11], np.float32)

    raw = src @ lum
    lo, hi = np.percentile(raw, (1, 99.3))
    src = np.clip((src - lo) / max(hi - lo, 0.05), 0, 1)
    rgb = src
    if s["flat"] > 0:
        rgb = melt(src, s["flat"] * unit)
    grey = rgb @ lum
    tone = np.clip(grey + s["detail"] * (grey - blur(grey, 40 * unit)), 0, 1)
    # Bring the tone that `dark` of the pixels lie below to the same dark step in every
    # picture.  Limited: a picture meant to be nearly black or white stays so.
    pivot = float(np.clip(np.quantile(tone, np.clip(s["dark"], 0.02, 0.98)), 0.04, 0.7))
    curve = float(np.clip(np.log(0.25) / np.log(pivot), 0.45, 2.2))
    tone = np.clip((tone ** curve - 0.4) * s["contrast"] + 0.4, 0, 1)
    tone = blur(tone, 1.5 * unit)                   # round corners, as a pen makes them

    steps = max(2, s["steps"])
    level = flat_steps(tone, steps)
    pen = np.zeros_like(tone)
    if s["outline"] > 0:
        # Lines are looked for in the lifted picture, so that a dark panel gets them too.
        lift = min(curve, 1.0)
        pen = outlines(rgb ** lift, src ** lift, s["outline"] * unit, s["lines"])
    return coloured(level, pen, NIGHT), coloured(level, pen, SODIUM), float((level < 0.5 / steps).mean())


def opened(path, s):
    with Image.open(path) as im:
        im = ImageOps.exif_transpose(im)
        if "A" in im.getbands() or "transparency" in im.info:
            im = im.convert("RGBA")
            im = Image.alpha_composite(Image.new("RGBA", im.size, (0, 0, 0, 255)), im)
        if s["size"].lower() == "keep":
            share = min(1, 1600 / max(im.size))
            size = tuple(max(1, round(n * share)) for n in im.size)
        else:
            w, _, h = s["size"].lower().partition("x")
            size = int(w), int(h)
        return ImageOps.fit(im.convert("RGB"), size, Image.LANCZOS, centering=(s["focus_x"], s["focus_y"]))


def make(path, output, s, compare):
    """One picture; what went wrong with it, or None, and its share of black."""
    try:
        before = opened(path, s)
        night, lit, dark = stylize(before, s)
        night.save(output / f"{path.stem}.png", optimize=True)
        lit.save(output / f"{path.stem}_lit.png", optimize=True)
        if compare:
            w, h = before.size
            row = Image.new("RGB", (w * 3 + 24, h), (128, 128, 128))
            for i, im in enumerate((before, night, lit)):
                row.paste(im, (i * (w + 12), 0))
            row.save(path.parent / "compare" / f"{path.stem}.png")
        return None, dark
    except (OSError, ValueError) as why:
        return str(why), 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("input", type=Path, help="a picture, or a folder of them")
    p.add_argument("output", type=Path, help="the folder for the results")
    p.add_argument("--compare", action="store_true", help="also save before | night | lit in compare/ in the input folder")
    for name, (default, kind, text) in SETTINGS.items():
        p.add_argument("--" + name.replace("_", "-"), type=kind, help=f"{text} ({default})")
    a = p.parse_args()

    if not a.input.exists():
        p.error(f"{a.input} is not there")
    folder = a.input if a.input.is_dir() else a.input.parent
    if a.output.resolve() == folder.resolve():
        p.error("the output folder must not be the input folder: the originals would be lost")
    found = sorted(a.input.iterdir()) if a.input.is_dir() else [a.input]
    files = [f for f in found if f.suffix.lower() in KINDS]
    if not files:
        p.error(f"no pictures in {a.input}")
    names = [n for f in files for n in (f.stem, f.stem + "_lit")]
    twice = sorted({n for n in names if names.count(n) > 1})
    if twice:
        p.error("two pictures would get one name: " + ", ".join(twice))

    own = configparser.ConfigParser(inline_comment_prefixes=(";",))
    own.read(folder / "comic_style.ini", encoding="utf-8")
    jobs = []
    for f in files:
        # The defaults, then the command line, then the picture's own section.
        s = {k: d for k, (d, _, _) in SETTINGS.items()}
        if f.stem in SIZES:
            s["size"] = SIZES[f.stem]
        s.update({k: getattr(a, k) for k in SETTINGS if getattr(a, k) is not None})
        for key, value in own[f.stem].items() if own.has_section(f.stem) else ():
            if key not in SETTINGS:
                p.error(f"comic_style.ini [{f.stem}]: unknown setting '{key}'")
            try:
                s[key] = SETTINGS[key][1](value)
            except ValueError:
                p.error(f"comic_style.ini [{f.stem}]: {key} = {value} is not a number")
        jobs.append((f, s))

    a.output.mkdir(parents=True, exist_ok=True)
    if a.compare:
        (folder / "compare").mkdir(exist_ok=True)
    failed = 0
    with ProcessPoolExecutor(max_workers=min(len(jobs), os.cpu_count() or 1, 6)) as pool:
        doing = [(f, pool.submit(make, f, a.output, s, a.compare)) for f, s in jobs]
        for n, (f, job) in enumerate(doing, 1):
            why, dark = job.result()
            failed += why is not None
            print(f"{n:3}/{len(jobs)}  {f.name}: " + (f"FAILED: {why}" if why else f"{dark:.0%} black"), flush=True)
    print(f"{len(jobs) - failed} of {len(jobs)} pictures done, in {a.output}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
