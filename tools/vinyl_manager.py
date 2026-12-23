#!/usr/bin/env python3
"""NFS3 Vinyl Manager — desktop GUI & CLI for importing, previewing, editing, and deleting decals.

Supports:
  - Importing single images or multi-vinyl sprite sheets (PNG, JPG, WEBP, BMP)
  - Automatic background removal (transparent, white, black, or solid border color)
  - Automatic multi-decal detection with interactive bounding-box merge & include/exclude
  - Live checkerboard & car-paint preview, live tint preview for monochrome/strip decals
  - Editing display name, category (strip/mono/color), tintable & full-length strip flags
  - Permanent deletion (removes PNG from assets/vinyls & build/assets/vinyls and repacks atlas)
  - Automatic dynamic atlas repacking (2048x2048 -> 4096x4096) & sync to build/assets/vinyls

Run with no arguments to launch the desktop GUI, or use --help for CLI mode.
"""

from __future__ import annotations

import argparse
import dataclasses
import os
import re
import shutil
import sys
import tempfile
from collections import deque
from pathlib import Path
from typing import Callable, Optional

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

REPO_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_ASSETS_DIR = REPO_ROOT / "assets" / "vinyls"
DEFAULT_BUILD_DIR = REPO_ROOT / "build" / "assets" / "vinyls"
THUMB_CACHE_DIR = Path(tempfile.gettempdir()) / "nfs3_vinyl_manager_cache"
_CHECKER_CACHE: dict[tuple, Image.Image] = {}

# Matching the in-game 8-color palette from src/nfs3hp/native_vinyls.cpp
VINYL_PALETTE = [
    ("White",  (240, 240, 235)),
    ("Black",  (23, 23, 28)),
    ("Red",    (219, 31, 31)),
    ("Yellow", (242, 199, 26)),
    ("Blue",   (31, 87, 224)),
    ("Silver", (194, 199, 209)),
    ("Orange", (240, 102, 20)),
    ("Green",  (31, 173, 61)),
]

PREVIEW_BGS = [
    ("Checker", None),
    ("Red",     (175, 32, 32)),
    ("Blue",    (28, 68, 150)),
    ("Black",   (18, 20, 26)),
    ("White",   (238, 240, 242)),
    ("Silver",  (168, 174, 184)),
]

# UI theme palette
C_BG       = "#141923"
C_PANEL    = "#1d2432"
C_CARD     = "#232c3d"
C_CARD_SEL = "#2b3d5c"
C_CTRL     = "#2b354a"
C_CTRL_HOV = "#37445e"
C_BORDER   = "#34415a"
C_ACCENT   = "#4d8cff"
C_ACC_HOV  = "#669eff"
C_DANGER   = "#d64545"
C_DNG_HOV  = "#e65c5c"
C_TEXT     = "#eef2f8"
C_MUTED    = "#9aa8c0"
C_BADGE_S  = "#d99a26"
C_BADGE_M  = "#3aa6b8"
C_BADGE_C  = "#7b6be0"


@dataclasses.dataclass
class VinylEntry:
    id: str
    name: str
    category: str  # "strip" | "mono" | "color"
    tintable: bool
    strip: bool
    u0: float = 0.0
    v0: float = 0.0
    u1: float = 1.0
    v1: float = 1.0
    aspect: float = 1.0


@dataclasses.dataclass
class DetectedItem:
    index: int
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in sheet coords
    include: bool
    name: str
    category: str
    tintable: bool
    strip: bool
    rgba: Optional[np.ndarray] = None
    selected: bool = False
    is_dup: bool = False


# ---------------------------------------------------------------------------
# Manifest I/O & Helpers
# ---------------------------------------------------------------------------

def slugify(text: str) -> str:
    s = re.sub(r"[^a-zA-Z0-9]+", "_", text.strip().lower()).strip("_")
    return s or "vinyl"


def humanize_id(vid: str) -> str:
    return " ".join(part.capitalize() for part in vid.replace("-", "_").split("_") if part) or "Vinyl"


def unique_id(base: str, existing: set[str]) -> str:
    slug = slugify(base)
    if slug not in existing:
        return slug
    n = 2
    while f"{slug}_{n}" in existing:
        n += 1
    return f"{slug}_{n}"


def load_manifest(assets_dir: Path) -> list[VinylEntry]:
    manifest_path = assets_dir / "manifest.txt"
    entries: list[VinylEntry] = []
    if not manifest_path.is_file():
        return entries
    for raw in manifest_path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        parts = line.split("|")
        if len(parts) < 10:
            continue
        entries.append(VinylEntry(
            id=parts[0].strip(),
            name=parts[1].strip(),
            category=parts[2].strip() if parts[2].strip() in ("strip", "mono", "color") else "color",
            tintable=(parts[3].strip() == "1"),
            strip=(parts[4].strip() == "1"),
            u0=float(parts[5]),
            v0=float(parts[6]),
            u1=float(parts[7]),
            v1=float(parts[8]),
            aspect=float(parts[9]),
        ))
    return entries


def save_manifest(assets_dir: Path, entries: list[VinylEntry]) -> None:
    assets_dir.mkdir(parents=True, exist_ok=True)
    lines = [
        f"{e.id}|{e.name.replace('|', ' ').strip()}|{e.category}|"
        f"{1 if e.tintable else 0}|{1 if e.strip else 0}|"
        f"{e.u0:.6f}|{e.v0:.6f}|{e.u1:.6f}|{e.v1:.6f}|{e.aspect:.4f}"
        for e in entries
    ]
    (assets_dir / "manifest.txt").write_text("\n".join(lines) + ("\n" if lines else ""), encoding="utf-8")


# ---------------------------------------------------------------------------
# Dynamic Atlas Packer & Build Sync
# ---------------------------------------------------------------------------

def _choose_atlas_layout(num_strips: int, num_decals: int) -> tuple[int, int, int, int, int, int, int]:
    """Return (atlas_w, atlas_h, sc_w, sc_h, dc_w, dc_h, d_pad)."""
    for size in (2048, 4096, 8192):
        sc_w, sc_h = 640, 140
        s_cols = max(1, (size - 8) // sc_w)
        s_rows = (num_strips + s_cols - 1) // s_cols if num_strips > 0 else 0
        s_height = s_rows * sc_h + (8 if s_rows > 0 else 0)

        dc_w, dc_h = 256, 256
        d_cols = max(1, (size - 16) // dc_w)
        d_rows = (num_decals + d_cols - 1) // d_cols if num_decals > 0 else 0
        d_height = d_rows * dc_h

        if s_height + d_height <= size:
            return size, size, sc_w, sc_h, dc_w, dc_h, 10
    raise RuntimeError(f"Too many vinyls to fit in atlas ({num_strips} strips, {num_decals} decals)")


def sync_to_build(assets_dir: Path, build_dir: Optional[Path]) -> bool:
    """Mirror vinyl-atlas.png, manifest.txt, and decals/ to build/assets/vinyls if build exists."""
    if build_dir is None:
        return False
    # Only sync when build_dir or its build root (build/) exists
    if not build_dir.exists():
        # Check whether build/ exists (e.g. build/assets/vinyls not created yet)
        if len(build_dir.parents) >= 2 and build_dir.parents[1].exists():
            build_dir.mkdir(parents=True, exist_ok=True)
        else:
            return False

    build_decals = build_dir / "decals"
    build_decals.mkdir(parents=True, exist_ok=True)
    src_decals = assets_dir / "decals"

    src_names = set()
    if src_decals.is_dir():
        for png in src_decals.glob("*.png"):
            src_names.add(png.name)
            dst = build_decals / png.name
            s_st = png.stat()
            if dst.is_file():
                d_st = dst.stat()
                if d_st.st_size == s_st.st_size and d_st.st_mtime_ns == s_st.st_mtime_ns:
                    continue
            shutil.copy2(png, dst)

    # Prune deleted PNGs from build/assets/vinyls/decals
    for stale in build_decals.glob("*.png"):
        if stale.name not in src_names:
            stale.unlink()

    for fname in ("vinyl-atlas.png", "manifest.txt"):
        src = assets_dir / fname
        if src.is_file():
            shutil.copy2(src, build_dir / fname)
    return True


def repack_and_sync(
    assets_dir: Path = DEFAULT_ASSETS_DIR,
    build_dir: Optional[Path] = DEFAULT_BUILD_DIR,
    entries: Optional[list[VinylEntry]] = None,
) -> tuple[list[VinylEntry], tuple[int, int], bool]:
    """Rebuild vinyl-atlas.png + manifest.txt from decals/*.png and sync to build."""
    decal_dir = assets_dir / "decals"
    decal_dir.mkdir(parents=True, exist_ok=True)
    if entries is None:
        entries = load_manifest(assets_dir)

    valid: list[tuple[VinylEntry, Image.Image]] = []
    for e in entries:
        png = decal_dir / f"{e.id}.png"
        if not png.is_file():
            continue
        im = Image.open(png).convert("RGBA")
        if im.width < 1 or im.height < 1:
            continue
        valid.append((e, im))

    strips = [(e, im) for (e, im) in valid if e.strip]
    decals = [(e, im) for (e, im) in valid if not e.strip]

    atlas_w, atlas_h, sc_w, sc_h, dc_w, dc_h, d_pad = _choose_atlas_layout(len(strips), len(decals))
    atlas = np.zeros((atlas_h, atlas_w, 4), dtype=np.uint8)

    s_pad_x, s_pad_y = 8, 10
    s_cols = max(1, (atlas_w - 8) // sc_w)
    s_rows = (len(strips) + s_cols - 1) // s_cols if strips else 0
    s_start_x = (atlas_w - s_cols * sc_w) // 2

    out_entries: list[VinylEntry] = []

    for idx, (e, im) in enumerate(strips):
        col = idx % s_cols
        row = idx // s_cols
        cx = s_start_x + col * sc_w
        cy = row * sc_h
        inner_w = sc_w - 2 * s_pad_x
        inner_h = sc_h - 2 * s_pad_y

        rw = inner_w
        rh = max(24, min(inner_h, int(round(im.height * (inner_w / max(1, im.width))))))
        resized = np.array(im.resize((rw, rh), Image.Resampling.LANCZOS))
        px = cx + s_pad_x
        py = cy + (sc_h - rh) // 2
        atlas[py:py + rh, px:px + rw] = resized
        # Edge-extrude horizontally into gutter so strips have zero end seams under mipmaps
        for g in range(1, s_pad_x):
            atlas[py:py + rh, px - g] = resized[:, 0]
            atlas[py:py + rh, px + rw - 1 + g] = resized[:, -1]

        out_entries.append(VinylEntry(
            id=e.id,
            name=e.name,
            category=e.category,
            tintable=e.tintable,
            strip=e.strip,
            u0=px / atlas_w,
            v0=py / atlas_h,
            u1=(px + rw) / atlas_w,
            v1=(py + rh) / atlas_h,
            aspect=im.width / max(1.0, float(im.height)),
        ))

    d_top = s_rows * sc_h + (8 if s_rows > 0 else 8)
    d_cols = max(1, (atlas_w - 16) // dc_w)
    d_start_x = (atlas_w - d_cols * dc_w) // 2

    for idx, (e, im) in enumerate(decals):
        col = idx % d_cols
        row = idx // d_cols
        cx = d_start_x + col * dc_w
        cy = d_top + row * dc_h
        inner = dc_w - 2 * d_pad

        scale = min(inner / max(1, im.width), inner / max(1, im.height))
        rw = max(1, int(round(im.width * scale)))
        rh = max(1, int(round(im.height * scale)))
        resized = np.array(im.resize((rw, rh), Image.Resampling.LANCZOS))
        px = cx + (dc_w - rw) // 2
        py = cy + (dc_h - rh) // 2
        atlas[py:py + rh, px:px + rw] = resized

        out_entries.append(VinylEntry(
            id=e.id,
            name=e.name,
            category=e.category,
            tintable=e.tintable,
            strip=e.strip,
            u0=px / atlas_w,
            v0=py / atlas_h,
            u1=(px + rw) / atlas_w,
            v1=(py + rh) / atlas_h,
            aspect=im.width / max(1.0, float(im.height)),
        ))

    Image.fromarray(atlas, mode="RGBA").save(assets_dir / "vinyl-atlas.png", compress_level=1)
    save_manifest(assets_dir, out_entries)
    synced = sync_to_build(assets_dir, build_dir)
    return out_entries, (atlas_w, atlas_h), synced


def delete_vinyls(
    ids: list[str],
    assets_dir: Path = DEFAULT_ASSETS_DIR,
    build_dir: Optional[Path] = DEFAULT_BUILD_DIR,
) -> tuple[int, tuple[int, int], bool]:
    """Permanently delete vinyl PNG(s) from disk, manifest, atlas, and build folder."""
    id_set = set(ids)
    entries = load_manifest(assets_dir)
    remaining = [e for e in entries if e.id not in id_set]
    deleted = len(entries) - len(remaining)

    decal_dir = assets_dir / "decals"
    for vid in id_set:
        png = decal_dir / f"{vid}.png"
        if png.is_file():
            png.unlink()
        if build_dir is not None:
            bpng = build_dir / "decals" / f"{vid}.png"
            if bpng.is_file():
                bpng.unlink()
        if THUMB_CACHE_DIR.is_dir():
            for stale_thumb in THUMB_CACHE_DIR.glob(f"{vid}_*.png"):
                try:
                    stale_thumb.unlink()
                except OSError:
                    pass

    _, size, synced = repack_and_sync(assets_dir, build_dir, remaining)
    return deleted, size, synced


# ---------------------------------------------------------------------------
# Background Detection, Auto-Segmentation & Cutout Extraction
# ---------------------------------------------------------------------------

def detect_background(sheet_rgba: np.ndarray, bg_mode: str = "auto") -> tuple[str, np.ndarray]:
    """Return (effective_mode, bg_rgb_float[3]). effective_mode in {'transparent','white','black','solid'}."""
    if bg_mode == "transparent":
        return "transparent", np.array([255.0, 255.0, 255.0], dtype=np.float32)
    if bg_mode == "white":
        return "white", np.array([255.0, 255.0, 255.0], dtype=np.float32)
    if bg_mode == "black":
        return "black", np.array([0.0, 0.0, 0.0], dtype=np.float32)

    # Auto mode: check alpha channel first
    alpha = sheet_rgba[..., 3]
    if np.mean(alpha < 245) > 0.08:
        return "transparent", np.array([255.0, 255.0, 255.0], dtype=np.float32)

    # Sample border pixels (4px frame) to find median background color
    rgb = sheet_rgba[..., :3].astype(np.float32)
    h, w = rgb.shape[:2]
    b = max(1, min(6, h // 20, w // 20))
    border = np.concatenate([
        rgb[:b, :, :].reshape(-1, 3),
        rgb[-b:, :, :].reshape(-1, 3),
        rgb[:, :b, :].reshape(-1, 3),
        rgb[:, -b:, :].reshape(-1, 3),
    ], axis=0)
    med = np.median(border, axis=0)
    luma = float(0.299 * med[0] + 0.587 * med[1] + 0.114 * med[2])
    sat = float(med.max() - med.min())
    if luma >= 220.0 and sat <= 28.0:
        return "white", med
    if luma <= 35.0 and sat <= 28.0:
        return "black", med
    return "solid", med


def _foreground_mask(sheet_rgba: np.ndarray, eff_mode: str, bg_rgb: np.ndarray, bg_tol: int) -> np.ndarray:
    if eff_mode == "transparent":
        return sheet_rgba[..., 3] > 18
    rgb = sheet_rgba[..., :3].astype(np.float32)
    diff = np.linalg.norm(rgb - bg_rgb[None, None, :], axis=2)
    if eff_mode == "white":
        mn = rgb.min(axis=2)
        sat = rgb.max(axis=2) - mn
        is_bg = (mn >= max(160.0, 255.0 - bg_tol * 1.1)) & (sat <= max(20.0, bg_tol * 0.9))
        return ~is_bg
    if eff_mode == "black":
        mx = rgb.max(axis=2)
        sat = mx - rgb.min(axis=2)
        is_bg = (mx <= min(95.0, bg_tol * 1.1)) & (sat <= max(20.0, bg_tol * 0.9))
        return ~is_bg
    return diff > float(bg_tol)


def _tight_crop(rgba: np.ndarray, pad: int = 4) -> np.ndarray:
    ys, xs = np.where(rgba[..., 3] > 12)
    if len(ys) == 0:
        return rgba
    x0 = max(0, int(xs.min()) - pad)
    y0 = max(0, int(ys.min()) - pad)
    x1 = min(rgba.shape[1], int(xs.max()) + 1 + pad)
    y1 = min(rgba.shape[0], int(ys.max()) + 1 + pad)
    return rgba[y0:y1, x0:x1]


def extract_cutout(
    sheet_rgba: np.ndarray,
    box: tuple[int, int, int, int],
    bg_mode: str = "auto",
    bg_tol: int = 34,
    tintable: bool = False,
    strip: bool = False,
) -> np.ndarray:
    """Extract one cutout RGBA array from sheet_rgba[y0:y1, x0:x1] with clean background removal."""
    h_full, w_full = sheet_rgba.shape[:2]
    x0, y0, x1, y1 = box
    # Add a small 4px exterior border when possible so exterior flood-fill always reaches around edges
    p = 4
    bx0, by0 = max(0, x0 - p), max(0, y0 - p)
    bx1, by1 = min(w_full, x1 + p), min(h_full, y1 + p)
    crop = sheet_rgba[by0:by1, bx0:bx1]
    h, w = crop.shape[:2]

    eff_mode, bg_rgb = detect_background(sheet_rgba, bg_mode)

    if eff_mode == "transparent":
        out = crop.copy()
        if tintable:
            out[..., :3] = 255
        return _tight_crop(out, pad=0 if strip else 4)

    rgb = crop[..., :3]
    f = rgb.astype(np.float32)

    if tintable:
        luma = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
        if eff_mode == "black":
            alpha = np.clip((luma - 14.0) / max(80.0, 220.0 - bg_tol), 0.0, 1.0)
        elif eff_mode == "white":
            low_cut = max(180.0, 250.0 - bg_tol * 0.45)
            alpha = np.clip((low_cut - luma) / 165.0, 0.0, 1.0)
        else:
            dist = np.linalg.norm(f - bg_rgb[None, None, :], axis=2)
            alpha = np.clip((dist - bg_tol * 0.5) / max(60.0, bg_tol * 2.5), 0.0, 1.0)
        alpha[alpha < 0.06] = 0.0
        alpha[alpha > 0.94] = 1.0
        solid = alpha > 0.15
        lbl, n = ndimage.label(solid)
        if n > 0:
            sizes = ndimage.sum(solid, lbl, range(1, n + 1))
            small = np.isin(lbl, [i + 1 for i, s in enumerate(sizes) if s < 12])
            alpha[small] = 0.0
        out = np.zeros((h, w, 4), dtype=np.uint8)
        out[..., :3] = 255
        out[..., 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
        return _tight_crop(out, pad=0 if strip else 4)

    # Full-color extraction: 4-connected exterior flood-fill preserves interior whites/blacks!
    bg_cand = ~_foreground_mask(crop, eff_mode, bg_rgb, bg_tol)
    visited = np.zeros((h, w), dtype=bool)
    q: deque[tuple[int, int]] = deque()

    def push(x: int, y: int) -> None:
        if 0 <= x < w and 0 <= y < h and not visited[y, x] and bg_cand[y, x]:
            visited[y, x] = True
            q.append((x, y))

    for x in range(w):
        push(x, 0)
        push(x, h - 1)
    for y in range(h):
        push(0, y)
        push(w - 1, y)

    while q:
        x, y = q.popleft()
        if x > 0 and not visited[y, x - 1] and bg_cand[y, x - 1]:
            visited[y, x - 1] = True
            q.append((x - 1, y))
        if x + 1 < w and not visited[y, x + 1] and bg_cand[y, x + 1]:
            visited[y, x + 1] = True
            q.append((x + 1, y))
        if y > 0 and not visited[y - 1, x] and bg_cand[y - 1, x]:
            visited[y - 1, x] = True
            q.append((x, y - 1))
        if y + 1 < h and not visited[y + 1, x] and bg_cand[y + 1, x]:
            visited[y + 1, x] = True
            q.append((x, y + 1))

    fg = ~visited
    lbl, n = ndimage.label(fg)
    if n > 0:
        sizes = ndimage.sum(fg, lbl, range(1, n + 1))
        keep = np.isin(lbl, [i + 1 for i, s in enumerate(sizes) if s >= 18])
        visited |= fg & (~keep)
        fg = keep

    bg_adj1 = ndimage.binary_dilation(visited, iterations=1) & fg
    bg_adj2 = ndimage.binary_dilation(visited, iterations=2) & fg

    alpha = fg.astype(np.float32)
    dist = np.linalg.norm(f - bg_rgb[None, None, :], axis=2)

    if eff_mode == "white":
        luma = 0.299 * f[..., 0] + 0.587 * f[..., 1] + 0.114 * f[..., 2]
        sat_f = f.max(axis=2) - f.min(axis=2)
        fringe = bg_adj2 & (sat_f < 48.0) & (luma > 180.0)
        alpha[fringe] = np.minimum(alpha[fringe], np.clip((244.0 - luma[fringe]) / 64.0, 0.0, 1.0))
        outer = bg_adj1 & (sat_f < 36.0) & (luma > 155.0)
        alpha[outer] = np.minimum(alpha[outer], np.clip((238.0 - luma[outer]) / 83.0, 0.0, 1.0))
    else:
        fringe = bg_adj2 & (dist < bg_tol * 2.2)
        alpha[fringe] = np.minimum(alpha[fringe], np.clip(dist[fringe] / max(1.0, bg_tol * 2.2), 0.0, 1.0))

    rgb_out = f.copy()
    decontam = bg_adj2 & (alpha > 0.05) & (alpha < 0.98)
    if np.any(decontam):
        a = alpha[decontam, None]
        rgb_out[decontam] = np.clip((rgb_out[decontam] - bg_rgb[None, :] * (1.0 - a)) / np.maximum(a, 0.15), 0.0, 255.0)

    rgb_out[alpha < 0.02] = 0.0
    alpha[alpha < 0.02] = 0.0

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., :3] = np.clip(np.round(rgb_out), 0, 255).astype(np.uint8)
    out[..., 3] = np.clip(np.round(alpha * 255.0), 0, 255).astype(np.uint8)
    return _tight_crop(out, pad=0 if strip else 4)


def classify_cutout(rgba: np.ndarray, sheet_w: int) -> tuple[bool, bool, str]:
    """Heuristically guess (tintable, strip, category) for a newly extracted cutout."""
    ch, cw = rgba.shape[:2]
    aspect = cw / max(1.0, float(ch))
    strip = (aspect >= 4.2 and cw >= sheet_w * 0.28) or aspect >= 5.2

    a = rgba[..., 3]
    fg = a > 128
    tintable = False
    if np.any(fg):
        rgb = rgba[..., :3][fg].astype(np.float32)
        sat = rgb.max(axis=1) - rgb.min(axis=1)
        luma = 0.299 * rgb[:, 0] + 0.587 * rgb[:, 1] + 0.114 * rgb[:, 2]
        vivid_frac = float(np.mean(sat > 45.0))
        low_sat_frac = float(np.mean(sat < 28.0))
        bright_white_frac = float(np.mean((luma > 225.0) & (sat < 20.0)))
        dark_frac = float(np.mean(luma < 90.0))
        mid_grey_frac = float(np.mean((luma >= 75.0) & (luma <= 215.0)))
        # Any noticeable colored detail (e.g. yellow eyes / red tongue on a black panther) => full-color
        # Shaded greyscale / silver / chrome art (lots of mid-grey tones) also stays full-color so shading is kept
        if vivid_frac >= 0.008 or mid_grey_frac >= 0.22:
            tintable = False
        elif strip and low_sat_frac > 0.92:
            tintable = True
        elif low_sat_frac > 0.92 and dark_frac >= 0.55 and bright_white_frac < 0.15:
            # Solid black shapes/tribals/claws
            tintable = True
        elif low_sat_frac > 0.96 and dark_frac < 0.35:
            # Pure black line-art enclosing white background (e.g. spiderweb)
            tintable = True

    cat = "strip" if strip else ("mono" if tintable else "color")
    return tintable, strip, cat


def auto_segment_sheet(
    sheet_rgba: np.ndarray,
    base_name: str,
    bg_mode: str = "auto",
    bg_tol: int = 34,
    merge_gap: int = 18,
    single_mode: bool = False,
) -> list[DetectedItem]:
    """Detect vinyl boxes in a sheet and extract initial RGBA cutouts with auto-classification."""
    h, w = sheet_rgba.shape[:2]
    eff_mode, bg_rgb = detect_background(sheet_rgba, bg_mode)

    if single_mode:
        fg = _foreground_mask(sheet_rgba, eff_mode, bg_rgb, bg_tol)
        ys, xs = np.where(fg)
        box = (int(xs.min()), int(ys.min()), int(xs.max()) + 1, int(ys.max()) + 1) if len(ys) else (0, 0, w, h)
        boxes = [box]
    else:
        fg = _foreground_mask(sheet_rgba, eff_mode, bg_rgb, bg_tol)
        fg = ndimage.binary_opening(fg, iterations=1)
        if merge_gap > 0:
            r = int(merge_gap)
            # Elliptical dilation merges separated multi-part decals cleanly without bridging corners
            yy, xx = np.ogrid[-r:r + 1, -r:r + 1]
            struct = (xx * xx + yy * yy) <= (r * r)
            merged = ndimage.binary_dilation(fg, structure=struct)
        else:
            merged = fg

        lbl, n = ndimage.label(merged)
        raw_boxes: list[tuple[int, int, int, int]] = []
        for i in range(1, n + 1):
            sub = (lbl == i) & fg
            count = int(sub.sum())
            if count < 180:
                continue
            ys, xs = np.where(sub)
            x0, y0 = int(xs.min()), int(ys.min())
            x1, y1 = int(xs.max()) + 1, int(ys.max()) + 1
            if (x1 - x0) < 12 or (y1 - y0) < 12:
                continue
            raw_boxes.append((x0, y0, x1, y1))

        # Sort reading-order: group into rows by vertical overlap / center y
        raw_boxes.sort(key=lambda b: (b[1] + b[3]) * 0.5)
        rows: list[list[tuple[int, int, int, int]]] = []
        for b in raw_boxes:
            cy = (b[1] + b[3]) * 0.5
            placed = False
            for row in rows:
                rcy = sum((rb[1] + rb[3]) * 0.5 for rb in row) / len(row)
                avg_h = sum((rb[3] - rb[1]) for rb in row) / len(row)
                if abs(cy - rcy) < max(55.0, avg_h * 0.45):
                    row.append(b)
                    placed = True
                    break
            if not placed:
                rows.append([b])
        boxes = []
        for row in rows:
            row.sort(key=lambda b: b[0])
            boxes.extend(row)

    items: list[DetectedItem] = []
    prefix = humanize_id(slugify(base_name))
    for i, box in enumerate(boxes):
        # First pass as color to auto-classify accurately (preserves interior white checkers for detection)
        probe = extract_cutout(sheet_rgba, box, bg_mode=bg_mode, bg_tol=bg_tol, tintable=False, strip=False)
        tintable, strip, cat = classify_cutout(probe, w)
        if tintable or strip:
            rgba = extract_cutout(sheet_rgba, box, bg_mode=bg_mode, bg_tol=bg_tol, tintable=tintable, strip=strip)
        else:
            rgba = probe
        name = prefix if len(boxes) == 1 else f"{prefix} {i + 1}"
        items.append(DetectedItem(
            index=i,
            box=box,
            include=True,
            name=name,
            category=cat,
            tintable=tintable,
            strip=strip,
            rgba=rgba,
        ))
    return items


# ---------------------------------------------------------------------------
# Rendering Helpers (Checkerboard & Thumbnails)
# ---------------------------------------------------------------------------

def make_checker_bg(w: int, h: int, tile: int = 10, c1=(36, 44, 58), c2=(50, 60, 78)) -> Image.Image:
    key = (w, h, tile, c1, c2)
    cached = _CHECKER_CACHE.get(key)
    if cached is not None:
        return cached.copy()
    yy, xx = np.indices((h, w))
    mask = ((xx // tile) + (yy // tile)) % 2
    arr = np.empty((h, w, 3), dtype=np.uint8)
    arr[mask == 0] = c1
    arr[mask == 1] = c2
    im = Image.fromarray(arr, mode="RGB")
    if len(_CHECKER_CACHE) < 32:
        _CHECKER_CACHE[key] = im
    return im.copy()


def load_or_build_thumb(png_path: Path, vid: str, tintable: bool, w: int, h: int) -> Image.Image:
    """Return a cached checkerboard-composited thumbnail from /tmp, building on miss."""
    try:
        st = png_path.stat()
        key_name = f"{vid}_{st.st_mtime_ns}_{st.st_size}_t{1 if tintable else 0}_{w}x{h}.png"
        cache_path = THUMB_CACHE_DIR / key_name
        if cache_path.is_file():
            with Image.open(cache_path) as cached:
                return cached.convert("RGB")
    except OSError:
        cache_path = None

    arr = np.array(Image.open(png_path).convert("RGBA"))
    tint = (255, 224, 110) if tintable else None
    im = composite_preview(arr, w, h, bg_rgb=None, tint_rgb=tint, pad=4)

    if cache_path is not None:
        try:
            THUMB_CACHE_DIR.mkdir(parents=True, exist_ok=True)
            tmp_path = cache_path.with_suffix(".tmp")
            im.save(tmp_path, format="PNG", compress_level=1)
            os.replace(tmp_path, cache_path)
        except OSError:
            pass
    return im


def composite_preview(
    rgba_arr: np.ndarray,
    w: int,
    h: int,
    bg_rgb: Optional[tuple[int, int, int]] = None,
    tint_rgb: Optional[tuple[int, int, int]] = None,
    pad: int = 8,
) -> Image.Image:
    if bg_rgb is None:
        canvas = make_checker_bg(w, h, tile=10)
    else:
        canvas = Image.new("RGB", (w, h), bg_rgb)

    arr = rgba_arr
    if tint_rgb is not None:
        arr = rgba_arr.copy()
        arr[..., 0] = tint_rgb[0]
        arr[..., 1] = tint_rgb[1]
        arr[..., 2] = tint_rgb[2]

    im = Image.fromarray(arr, mode="RGBA")
    mw, mh = max(1, w - 2 * pad), max(1, h - 2 * pad)
    sc = min(mw / max(1, im.width), mh / max(1, im.height))
    rw = max(1, int(round(im.width * sc)))
    rh = max(1, int(round(im.height * sc)))
    im_s = im.resize((rw, rh), Image.Resampling.LANCZOS)
    canvas.paste(im_s, ((w - rw) // 2, (h - rh) // 2), im_s)
    return canvas


# ---------------------------------------------------------------------------
# Desktop UI (Tkinter)
# ---------------------------------------------------------------------------

def _launch_gui(assets_dir: Path, build_dir: Optional[Path], auto_import: Optional[Path] = None):
    import tkinter as tk
    from tkinter import filedialog, messagebox, ttk
    from PIL import ImageTk

    def bind_mousewheel(widget, target_canvas):
        def _on_wheel(event):
            if getattr(event, "num", None) == 4:
                target_canvas.yview_scroll(-2, "units")
            elif getattr(event, "num", None) == 5:
                target_canvas.yview_scroll(2, "units")
            elif getattr(event, "delta", 0):
                target_canvas.yview_scroll(int(-event.delta / 60) or (-1 if event.delta > 0 else 1), "units")

        widget.bind("<MouseWheel>", _on_wheel, add="+")
        widget.bind("<Button-4>", _on_wheel, add="+")
        widget.bind("<Button-5>", _on_wheel, add="+")

    class ImportSheetDialog(tk.Toplevel):
        def __init__(self, parent, sheet_path: Path, on_imported: Callable[[int, tuple[int, int], bool, int], None]):
            super().__init__(parent)
            self.title(f"Import Vinyl Sheet — {sheet_path.name}")
            sw = self.winfo_screenwidth()
            sh = self.winfo_screenheight()
            w = min(1320, max(1060, sw - 60))
            h = min(820, max(660, sh - 80))
            self.geometry(f"{w}x{h}")
            self.minsize(980, 620)
            self.configure(bg=C_BG)
            self.transient(parent)
            self.grab_set()

            self.sheet_path = sheet_path
            self.on_imported = on_imported
            self.sheet_im = Image.open(sheet_path).convert("RGBA")
            self.sheet_rgba = np.array(self.sheet_im)

            self.bg_var = tk.StringVar(value="auto")
            self.merge_var = tk.IntVar(value=18)
            self.tol_var = tk.IntVar(value=34)
            self.single_var = tk.BooleanVar(value=False)

            self.items: list[DetectedItem] = []
            self.existing_ids: set[str] = set()
            self._anchor_idx: Optional[int] = None
            self._sheet_photo = None
            self._row_photos: list = []
            self._disp_scale = 1.0
            self._disp_off = (0, 0)

            self._build_ui()
            self.redetect()

        def _build_ui(self):
            # Top controls bar
            bar = tk.Frame(self, bg=C_PANEL, padx=10, pady=6)
            bar.pack(fill="x", padx=10, pady=(10, 4))

            tk.Label(bar, text="BG:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -12)).pack(side="left")
            bg_cb = ttk.Combobox(bar, textvariable=self.bg_var, values=("auto", "white", "black", "transparent"),
                                 state="readonly", width=11, font=("Sans", -12))
            bg_cb.pack(side="left", padx=(4, 12))
            bg_cb.bind("<<ComboboxSelected>>", lambda _e: self.redetect())

            tk.Label(bar, text="Merge Gap:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -12)).pack(side="left")
            mg = tk.Scale(bar, from_=0, to=45, orient="horizontal", variable=self.merge_var,
                          bg=C_PANEL, fg=C_TEXT, highlightthickness=0, troughcolor=C_CTRL,
                          activebackground=C_ACCENT, length=110, showvalue=True, font=("Sans", -10))
            mg.pack(side="left", padx=(4, 12))
            mg.bind("<ButtonRelease-1>", lambda _e: self.redetect())

            tk.Label(bar, text="Tolerance:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -12)).pack(side="left")
            tl = tk.Scale(bar, from_=10, to=80, orient="horizontal", variable=self.tol_var,
                          bg=C_PANEL, fg=C_TEXT, highlightthickness=0, troughcolor=C_CTRL,
                          activebackground=C_ACCENT, length=110, showvalue=True, font=("Sans", -10))
            tl.pack(side="left", padx=(4, 12))
            tl.bind("<ButtonRelease-1>", lambda _e: self.redetect())

            single_chk = tk.Checkbutton(
                bar, text="Single Vinyl", variable=self.single_var,
                command=self.redetect, bg=C_PANEL, fg=C_TEXT, selectcolor=C_CTRL,
                activebackground=C_PANEL, activeforeground=C_TEXT, font=("Sans", -12),
            )
            single_chk.pack(side="left", padx=(0, 12))

            tk.Button(bar, text="Re-Detect", command=self.redetect, bg=C_CTRL, fg=C_TEXT,
                      activebackground=C_CTRL_HOV, activeforeground=C_TEXT, relief="flat",
                      padx=10, pady=4, font=("Sans", -12)).pack(side="right")

            # Main split pane
            body = tk.Frame(self, bg=C_BG)
            body.pack(fill="both", expand=True, padx=10, pady=4)

            # Right: scrollable cutout review list (packed first so it NEVER clips!)
            right = tk.Frame(body, bg=C_PANEL, width=540)
            right.pack(side="right", fill="y", padx=(6, 0))
            right.pack_propagate(False)

            rhead = tk.Frame(right, bg=C_PANEL, padx=10, pady=6)
            rhead.pack(fill="x")
            self.detect_lbl = tk.Label(rhead, text="0 detected", bg=C_PANEL, fg=C_TEXT, font=("Sans", -12, "bold"))
            self.detect_lbl.pack(side="left")
            tk.Button(rhead, text="All", command=lambda: self._set_all_include(True),
                      bg=C_CTRL, fg=C_TEXT, relief="flat", padx=8, pady=2, font=("Sans", -11)).pack(side="right", padx=(4, 0))
            tk.Button(rhead, text="None", command=lambda: self._set_all_include(False),
                      bg=C_CTRL, fg=C_TEXT, relief="flat", padx=8, pady=2, font=("Sans", -11)).pack(side="right")

            list_wrap = tk.Frame(right, bg=C_BG)
            list_wrap.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self.list_canvas = tk.Canvas(list_wrap, bg=C_BG, highlightthickness=0)
            sb = ttk.Scrollbar(list_wrap, orient="vertical", command=self.list_canvas.yview)
            self.list_inner = tk.Frame(self.list_canvas, bg=C_BG)
            self.list_inner.bind("<Configure>", lambda _e: self.list_canvas.configure(scrollregion=self.list_canvas.bbox("all")))
            self._list_win = self.list_canvas.create_window((0, 0), window=self.list_inner, anchor="nw")
            self.list_canvas.bind("<Configure>", lambda e: self.list_canvas.itemconfigure(self._list_win, width=e.width))
            self.list_canvas.configure(yscrollcommand=sb.set)
            self.list_canvas.pack(side="left", fill="both", expand=True)
            sb.pack(side="right", fill="y")
            bind_mousewheel(self.list_canvas, self.list_canvas)

            # Left: annotated sheet preview
            left = tk.Frame(body, bg=C_PANEL)
            left.pack(side="left", fill="both", expand=True)

            lhead = tk.Frame(left, bg=C_PANEL, padx=8, pady=6)
            lhead.pack(fill="x")
            tk.Label(lhead, text="Click boxes:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -11)).pack(side="left")
            tk.Button(lhead, text="Toggle", command=self.toggle_selected_include,
                      bg=C_CTRL, fg=C_TEXT, activebackground=C_CTRL_HOV, relief="flat",
                      padx=7, pady=2, font=("Sans", -11)).pack(side="right", padx=(3, 0))
            tk.Button(lhead, text="Merge", command=self.merge_selected,
                      bg=C_CTRL, fg=C_TEXT, activebackground=C_CTRL_HOV, relief="flat",
                      padx=7, pady=2, font=("Sans", -11)).pack(side="right", padx=(3, 0))
            tk.Button(lhead, text="As Mono", command=lambda: self.set_selected_mode("mono"),
                      bg=C_BADGE_M, fg="#10141c", activebackground="#4bc0d2", relief="flat",
                      padx=7, pady=2, font=("Sans", -11, "bold")).pack(side="right", padx=(3, 0))
            tk.Button(lhead, text="As Color", command=lambda: self.set_selected_mode("color"),
                      bg=C_BADGE_C, fg="#ffffff", activebackground="#9080f0", relief="flat",
                      padx=7, pady=2, font=("Sans", -11, "bold")).pack(side="right")

            self.sheet_canvas = tk.Canvas(left, bg="#0f131b", highlightthickness=0, cursor="hand2")
            self.sheet_canvas.pack(fill="both", expand=True, padx=8, pady=(0, 8))
            self.sheet_canvas.bind("<Configure>", lambda _e: self._draw_sheet_preview())
            self.sheet_canvas.bind("<Button-1>", self._on_sheet_click)

            # Footer
            foot = tk.Frame(self, bg=C_PANEL, padx=12, pady=8)
            foot.pack(fill="x", padx=10, pady=(4, 10))
            tk.Button(foot, text="Cancel", command=self.destroy, bg=C_CTRL, fg=C_TEXT,
                      activebackground=C_CTRL_HOV, relief="flat", padx=14, pady=5, font=("Sans", -12)).pack(side="right", padx=(8, 0))
            self.import_btn = tk.Button(foot, text="Import 0 Vinyls into Game", command=self._do_import,
                                        bg=C_ACCENT, fg="#ffffff", activebackground=C_ACC_HOV,
                                        relief="flat", padx=16, pady=5, font=("Sans", -12, "bold"))
            self.import_btn.pack(side="right")

        def redetect(self):
            self.existing_ids = {e.id for e in load_manifest(assets_dir)}
            self.items = auto_segment_sheet(
                self.sheet_rgba,
                base_name=self.sheet_path.stem,
                bg_mode=self.bg_var.get(),
                bg_tol=int(self.tol_var.get()),
                merge_gap=int(self.merge_var.get()),
                single_mode=bool(self.single_var.get()),
            )
            for it in self.items:
                it.is_dup = slugify(it.name) in self.existing_ids
                if it.is_dup:
                    it.include = False
            self._rebuild_rows()
            self._draw_sheet_preview()
            self._update_counts()

        def _update_counts(self):
            n_dup = sum(1 for it in self.items if it.is_dup)
            n_inc = sum(1 for it in self.items if it.include and not it.is_dup)
            if n_dup > 0:
                self.detect_lbl.config(text=f"{len(self.items)} detected ({n_inc} new, {n_dup} dup)")
            else:
                self.detect_lbl.config(text=f"{len(self.items)} detected ({n_inc} selected)")
            self.import_btn.config(text=f"Import {n_inc} Vinyl{'s' if n_inc != 1 else ''} into Game",
                                   state="normal" if n_inc > 0 else "disabled")

        def _set_all_include(self, val: bool):
            for it in self.items:
                it.include = (val and not it.is_dup)
            self._rebuild_rows()
            self._draw_sheet_preview()
            self._update_counts()

        def _draw_sheet_preview(self):
            cw = max(200, self.sheet_canvas.winfo_width())
            ch = max(200, self.sheet_canvas.winfo_height())
            sw, sh = self.sheet_im.size
            sc = min((cw - 20) / max(1, sw), (ch - 20) / max(1, sh))
            dw, dh = max(1, int(round(sw * sc))), max(1, int(round(sh * sc)))
            ox, oy = (cw - dw) // 2, (ch - dh) // 2
            self._disp_scale = sc
            self._disp_off = (ox, oy)

            bg = make_checker_bg(dw, dh, tile=10, c1=(230, 232, 236), c2=(204, 208, 216))
            im_s = self.sheet_im.resize((dw, dh), Image.Resampling.LANCZOS)
            bg.paste(im_s, (0, 0), im_s)
            draw = ImageDraw.Draw(bg)

            for it in self.items:
                x0, y0, x1, y1 = [int(round(v * sc)) for v in it.box]
                if it.selected:
                    col = (255, 214, 51)
                    width = 3
                elif it.is_dup:
                    col = (195, 130, 55)
                    width = 1
                elif it.include:
                    col = (60, 210, 110)
                    width = 2
                else:
                    col = (120, 130, 145)
                    width = 1
                draw.rectangle([x0, y0, x1, y1], outline=col, width=width)
                tag_char = "S" if it.category == "strip" else ("M" if it.category == "mono" else "C")
                tag = f"{it.index + 1} DUP" if it.is_dup else f"{it.index + 1} {tag_char}"
                tag_w = max(34, len(tag) * 7 + 8)
                draw.rectangle([x0, y0, x0 + tag_w, y0 + 17], fill=col)
                draw.text((x0 + 4, y0 + 2), tag, fill=(15, 18, 24))

            self._sheet_photo = ImageTk.PhotoImage(bg)
            self.sheet_canvas.delete("all")
            self.sheet_canvas.create_image(ox, oy, anchor="nw", image=self._sheet_photo)

        def _on_sheet_click(self, event):
            ox, oy = self._disp_off
            sc = self._disp_scale
            if sc <= 0:
                return
            sx = (event.x - ox) / sc
            sy = (event.y - oy) / sc
            for it in self.items:
                x0, y0, x1, y1 = it.box
                if x0 <= sx <= x1 and y0 <= sy <= y1:
                    shift = (event.state & 0x1) != 0
                    if shift and self._anchor_idx is not None and 0 <= self._anchor_idx < len(self.items):
                        lo = min(self._anchor_idx, it.index)
                        hi = max(self._anchor_idx, it.index)
                        for k in range(lo, hi + 1):
                            self.items[k].selected = True
                    else:
                        it.selected = not it.selected
                        self._anchor_idx = it.index
                    self._draw_sheet_preview()
                    self._rebuild_rows()
                    return

        def set_selected_mode(self, mode: str):
            sel = [it for it in self.items if it.selected]
            if not sel:
                messagebox.showinfo("Select Regions", "Click one or more bounding boxes on the left first.", parent=self)
                return
            for it in sel:
                if mode == "color":
                    it.category = "color"
                    it.tintable = False
                    it.strip = False
                elif mode == "mono":
                    it.category = "mono"
                    it.tintable = True
                    it.strip = False
                self._reextract_item(it)
            self._rebuild_rows()
            self._draw_sheet_preview()

        def toggle_selected_include(self):
            changed = False
            for it in self.items:
                if it.selected and not it.is_dup:
                    it.include = not it.include
                    changed = True
            if changed:
                self._rebuild_rows()
                self._draw_sheet_preview()
                self._update_counts()

        def merge_selected(self):
            sel = [it for it in self.items if it.selected]
            if len(sel) < 2:
                messagebox.showinfo("Merge Regions", "Click 2 or more bounding boxes on the left first.", parent=self)
                return
            x0 = min(it.box[0] for it in sel)
            y0 = min(it.box[1] for it in sel)
            x1 = max(it.box[2] for it in sel)
            y1 = max(it.box[3] for it in sel)
            keep = sel[0]
            drop = set(id(it) for it in sel[1:])
            keep.box = (x0, y0, x1, y1)
            keep.selected = False
            probe = extract_cutout(self.sheet_rgba, keep.box, bg_mode=self.bg_var.get(),
                                   bg_tol=int(self.tol_var.get()), tintable=False, strip=False)
            tintable, strip, cat = classify_cutout(probe, self.sheet_im.width)
            keep.tintable = tintable
            keep.strip = strip
            keep.category = cat
            keep.rgba = extract_cutout(self.sheet_rgba, keep.box, bg_mode=self.bg_var.get(),
                                       bg_tol=int(self.tol_var.get()), tintable=tintable, strip=strip) if (tintable or strip) else probe
            self.items = [it for it in self.items if id(it) not in drop]
            for i, it in enumerate(self.items):
                it.index = i
                it.is_dup = slugify(it.name) in self.existing_ids
                if it.is_dup:
                    it.include = False
            self._rebuild_rows()
            self._draw_sheet_preview()
            self._update_counts()

        def _reextract_item(self, item: DetectedItem):
            item.rgba = extract_cutout(
                self.sheet_rgba, item.box, bg_mode=self.bg_var.get(),
                bg_tol=int(self.tol_var.get()), tintable=item.tintable, strip=item.strip,
            )

        def _rebuild_rows(self):
            for w in self.list_inner.winfo_children():
                w.destroy()
            self._row_photos.clear()

            for it in self.items:
                card_bg = C_CARD_SEL if it.selected else C_CARD
                row = tk.Frame(self.list_inner, bg=card_bg, padx=6, pady=6,
                               highlightbackground=C_ACCENT if it.selected else C_CARD,
                               highlightthickness=1)
                row.pack(fill="x", padx=2, pady=3)
                bind_mousewheel(row, self.list_canvas)

                inc_var = tk.BooleanVar(value=it.include)

                def on_inc(item=it, v=inc_var):
                    item.include = bool(v.get())
                    self._draw_sheet_preview()
                    self._update_counts()

                chk = tk.Checkbutton(row, variable=inc_var, command=on_inc, bg=card_bg, selectcolor=C_CTRL,
                                     activebackground=card_bg, state="disabled" if it.is_dup else "normal")
                chk.pack(side="left", padx=(0, 4))

                # Live cutout thumbnail (tintable shown in crisp warm white-gold)
                tint = (255, 222, 100) if it.tintable else None
                thumb = composite_preview(it.rgba, 104, 58, bg_rgb=None, tint_rgb=tint, pad=3)
                photo = ImageTk.PhotoImage(thumb)
                self._row_photos.append(photo)
                tlbl = tk.Label(row, image=photo, bg=card_bg, text=f"#{it.index + 1}", compound="bottom",
                                fg=C_MUTED, font=("Sans", -10))
                tlbl.pack(side="left", padx=(0, 8))
                bind_mousewheel(tlbl, self.list_canvas)

                meta = tk.Frame(row, bg=card_bg)
                meta.pack(side="left", fill="x", expand=True)
                bind_mousewheel(meta, self.list_canvas)

                name_row = tk.Frame(meta, bg=card_bg)
                name_row.pack(fill="x", pady=(0, 4))
                bind_mousewheel(name_row, self.list_canvas)

                dup_lbl = tk.Label(name_row, text="DUP (already in game)", bg=card_bg, fg="#f0a040",
                                   font=("Sans", -10, "bold"))
                if it.is_dup:
                    dup_lbl.pack(side="right", padx=(6, 0))

                name_var = tk.StringVar(value=it.name)
                name_ent = tk.Entry(name_row, textvariable=name_var, bg=C_CTRL, fg=C_TEXT, insertbackground=C_TEXT,
                                    relief="flat", font=("Sans", -11))
                name_ent.pack(side="left", fill="x", expand=True)

                def on_name_change(*_a, item=it, v=name_var, iv=inc_var, cb=chk, dl=dup_lbl):
                    item.name = v.get()
                    now_dup = slugify(item.name) in self.existing_ids
                    if now_dup != item.is_dup:
                        item.is_dup = now_dup
                        if now_dup:
                            item.include = False
                            iv.set(False)
                            cb.config(state="disabled")
                            dl.pack(side="right", padx=(6, 0))
                        else:
                            cb.config(state="normal")
                            item.include = True
                            iv.set(True)
                            dl.pack_forget()
                        self._draw_sheet_preview()
                        self._update_counts()

                name_var.trace_add("write", on_name_change)

                ctrl = tk.Frame(meta, bg=card_bg)
                ctrl.pack(fill="x")
                bind_mousewheel(ctrl, self.list_canvas)

                tint_var = tk.BooleanVar(value=it.tintable)

                btn_color = tk.Button(ctrl, text="Color", relief="flat", padx=8, pady=1, font=("Sans", -10, "bold"))
                btn_mono = tk.Button(ctrl, text="Mono", relief="flat", padx=8, pady=1, font=("Sans", -10, "bold"))
                btn_strip = tk.Button(ctrl, text="Strip", relief="flat", padx=8, pady=1, font=("Sans", -10, "bold"))
                tint_chk = tk.Checkbutton(ctrl, text="Tint", variable=tint_var,
                                          bg=card_bg, fg=C_TEXT, selectcolor=C_CTRL,
                                          activebackground=card_bg, activeforeground=C_TEXT,
                                          font=("Sans", -10))

                def paint_mode_btns(item=it, bc=btn_color, bm=btn_mono, bs=btn_strip, tc=tint_chk, tv=tint_var):
                    bc.config(bg=C_BADGE_C if item.category == "color" else C_CTRL,
                              fg="#ffffff" if item.category == "color" else C_MUTED,
                              activebackground="#9080f0")
                    bm.config(bg=C_BADGE_M if item.category == "mono" else C_CTRL,
                              fg="#10141c" if item.category == "mono" else C_MUTED,
                              activebackground="#4bc0d2")
                    bs.config(bg=C_BADGE_S if item.category == "strip" else C_CTRL,
                              fg="#10141c" if item.category == "strip" else C_MUTED,
                              activebackground="#ebb040")
                    tv.set(item.tintable)
                    if item.strip:
                        tc.pack(side="left", padx=(4, 0))
                    else:
                        tc.pack_forget()

                def refresh_thumb(item=it, lbl=tlbl):
                    self._reextract_item(item)
                    t = (255, 222, 100) if item.tintable else None
                    p = ImageTk.PhotoImage(composite_preview(item.rgba, 104, 58, bg_rgb=None, tint_rgb=t, pad=3))
                    self._row_photos.append(p)
                    lbl.config(image=p)

                def choose_mode(mode: str, item=it, bc=btn_color, bm=btn_mono, bs=btn_strip, tc=tint_chk, tv=tint_var, lbl=tlbl):
                    if mode == "color":
                        item.category = "color"
                        item.tintable = False
                        item.strip = False
                    elif mode == "mono":
                        item.category = "mono"
                        item.tintable = True
                        item.strip = False
                    else:
                        item.category = "strip"
                        item.strip = True
                        item.tintable = True
                    paint_mode_btns(item, bc, bm, bs, tc, tv)
                    refresh_thumb(item, lbl)
                    self._draw_sheet_preview()

                def on_tint(item=it, tv=tint_var, lbl=tlbl):
                    item.tintable = bool(tv.get())
                    refresh_thumb(item, lbl)

                btn_color.config(command=lambda cm=choose_mode: cm("color"))
                btn_mono.config(command=lambda cm=choose_mode: cm("mono"))
                btn_strip.config(command=lambda cm=choose_mode: cm("strip"))
                tint_chk.config(command=on_tint)

                btn_color.pack(side="left", padx=(0, 3))
                btn_mono.pack(side="left", padx=(0, 3))
                btn_strip.pack(side="left")
                paint_mode_btns()

        def _do_import(self):
            chosen = [it for it in self.items if it.include and not it.is_dup and it.rgba is not None]
            if not chosen:
                return
            entries = load_manifest(assets_dir)
            existing_ids = {e.id for e in entries}
            decal_dir = assets_dir / "decals"
            decal_dir.mkdir(parents=True, exist_ok=True)

            added = 0
            skipped_dups = sum(1 for it in self.items if it.is_dup)
            for it in chosen:
                vid = slugify(it.name)
                if vid in existing_ids:
                    skipped_dups += 1
                    continue
                existing_ids.add(vid)
                rgba = extract_cutout(
                    self.sheet_rgba, it.box, bg_mode=self.bg_var.get(),
                    bg_tol=int(self.tol_var.get()), tintable=it.tintable, strip=it.strip,
                )
                Image.fromarray(rgba, mode="RGBA").save(decal_dir / f"{vid}.png")
                ch, cw = rgba.shape[:2]
                entries.append(VinylEntry(
                    id=vid,
                    name=it.name.strip() or humanize_id(vid),
                    category=it.category,
                    tintable=it.tintable,
                    strip=it.strip,
                    aspect=cw / max(1.0, float(ch)),
                ))
                added += 1

            if added == 0:
                self.on_imported(0, (0, 0), False, skipped_dups)
                self.destroy()
                return

            _, atlas_size, synced = repack_and_sync(assets_dir, build_dir, entries)
            self.on_imported(added, atlas_size, synced, skipped_dups)
            self.destroy()

    class VinylManagerApp:
        def __init__(self, root: tk.Tk):
            self.root = root
            self.root.title("NFS3 Vinyl Manager")
            sw = self.root.winfo_screenwidth()
            sh = self.root.winfo_screenheight()
            w = min(1300, max(1060, sw - 60))
            h = min(820, max(660, sh - 80))
            self.root.geometry(f"{w}x{h}")
            self.root.minsize(980, 620)
            self.root.configure(bg=C_BG)

            style = ttk.Style()
            try:
                style.theme_use("clam")
            except tk.TclError:
                pass
            style.configure("TScrollbar", background=C_CTRL, troughcolor=C_BG, bordercolor=C_BG, arrowcolor=C_TEXT)
            style.configure("TCombobox", fieldbackground=C_CTRL, background=C_CTRL, foreground=C_TEXT, arrowcolor=C_TEXT)
            style.map("TCombobox",
                      fieldbackground=[("readonly", C_CTRL)],
                      foreground=[("readonly", C_TEXT)],
                      selectbackground=[("readonly", C_ACCENT)],
                      selectforeground=[("readonly", "#ffffff")])

            self.entries: list[VinylEntry] = []
            self.filtered: list[VinylEntry] = []
            self.selected_ids: set[str] = set()
            self.primary_id: Optional[str] = None
            self.anchor_id: Optional[str] = None
            self._grid_cols: int = 5
            self.filter_cat = "all"
            self.search_var = tk.StringVar()
            self.preview_bg_rgb: Optional[tuple[int, int, int]] = None
            self.preview_tint_rgb: Optional[tuple[int, int, int]] = (255, 222, 100)

            self._thumb_refs: list = []
            self._photo_cache: dict[tuple, ImageTk.PhotoImage] = {}
            self._insp_cache: tuple[str, int, Optional[np.ndarray]] = ("", 0, None)
            self._preview_ref = None
            self._card_rects: dict[str, tuple[int, int, int]] = {}  # id -> (rect_id, y0, y1)
            self._grid_total_h: int = 1

            # Inspector vars
            self.name_var = tk.StringVar()
            self.cat_var = tk.StringVar(value="color")
            self.tint_var = tk.BooleanVar(value=False)
            self.strip_var = tk.BooleanVar(value=False)

            self._build_ui()
            # Keyboard multi-selection shortcuts on the main library grid
            self.root.bind("<Left>",        lambda e: self._on_grid_key(e, -1, 0, False))
            self.root.bind("<Right>",       lambda e: self._on_grid_key(e,  1, 0, False))
            self.root.bind("<Up>",          lambda e: self._on_grid_key(e,  0, -1, False))
            self.root.bind("<Down>",        lambda e: self._on_grid_key(e,  0,  1, False))
            self.root.bind("<Shift-Left>",  lambda e: self._on_grid_key(e, -1, 0, True))
            self.root.bind("<Shift-Right>", lambda e: self._on_grid_key(e,  1, 0, True))
            self.root.bind("<Shift-Up>",    lambda e: self._on_grid_key(e,  0, -1, True))
            self.root.bind("<Shift-Down>",  lambda e: self._on_grid_key(e,  0,  1, True))
            self.root.bind("<Control-a>",   self._on_select_all)
            self.root.bind("<Delete>",      self._on_delete_key)
            self.reload_library()
            if auto_import is not None and auto_import.is_file():
                self.root.after(150, lambda: self.open_import_dialog(auto_import))

        def _build_ui(self):
            # Header bar
            hdr = tk.Frame(self.root, bg=C_PANEL, padx=14, pady=8)
            hdr.pack(fill="x", padx=10, pady=(10, 4))

            title_box = tk.Frame(hdr, bg=C_PANEL)
            title_box.pack(side="left")
            tk.Label(title_box, text="NFS3 Vinyl Manager", bg=C_PANEL, fg=C_TEXT,
                     font=("Sans", -18, "bold")).pack(anchor="w")
            self.count_lbl = tk.Label(title_box, text="0 vinyls", bg=C_PANEL, fg=C_MUTED, font=("Sans", -11))
            self.count_lbl.pack(anchor="w")

            tk.Button(hdr, text="Repack & Sync", command=self._repack_clicked, bg=C_CTRL, fg=C_TEXT,
                      activebackground=C_CTRL_HOV, activeforeground=C_TEXT, relief="flat",
                      padx=12, pady=6, font=("Sans", -12)).pack(side="right", padx=(8, 0))
            tk.Button(hdr, text="+ Import Sheet / Image...", command=self.import_clicked,
                      bg=C_ACCENT, fg="#ffffff", activebackground=C_ACC_HOV, activeforeground="#ffffff",
                      relief="flat", padx=16, pady=6, font=("Sans", -13, "bold")).pack(side="right")

            # Filter / search bar
            fbar = tk.Frame(self.root, bg=C_BG, padx=12, pady=4)
            fbar.pack(fill="x")
            self.filter_btns: dict[str, tk.Button] = {}
            for key, label in (("all", "All"), ("strip", "Strips"), ("mono", "Mono"), ("color", "Color")):
                b = tk.Button(fbar, text=label, command=lambda k=key: self.set_filter(k),
                              bg=C_ACCENT if key == "all" else C_CTRL, fg=C_TEXT,
                              activebackground=C_CTRL_HOV, activeforeground=C_TEXT,
                              relief="flat", padx=12, pady=4, font=("Sans", -12, "bold"))
                b.pack(side="left", padx=(0, 6))
                self.filter_btns[key] = b

            # Pack right-to-left: Entry first, then "Search:" label to its left
            s_ent = tk.Entry(fbar, textvariable=self.search_var, bg=C_PANEL, fg=C_TEXT,
                             insertbackground=C_TEXT, relief="flat", width=22, font=("Sans", -12))
            s_ent.pack(side="right", ipady=3)
            tk.Label(fbar, text="Search:", bg=C_BG, fg=C_MUTED, font=("Sans", -12)).pack(side="right", padx=(0, 6))
            self.search_var.trace_add("write", lambda *_a: self.refresh_grid())

            # Main split: inspector (right, packed first so NEVER clipped) + thumbnail grid (left)
            main = tk.Frame(self.root, bg=C_BG)
            main.pack(fill="both", expand=True, padx=10, pady=4)

            insp = tk.Frame(main, bg=C_PANEL, width=320, padx=12, pady=8)
            insp.pack(side="right", fill="y", padx=(8, 0))
            insp.pack_propagate(False)

            grid_wrap = tk.Frame(main, bg=C_PANEL)
            grid_wrap.pack(side="left", fill="both", expand=True)

            self.grid_canvas = tk.Canvas(grid_wrap, bg=C_BG, highlightthickness=0, cursor="hand2")
            vsb = ttk.Scrollbar(grid_wrap, orient="vertical", command=self.grid_canvas.yview)
            self.grid_canvas.configure(yscrollcommand=vsb.set)
            self.grid_canvas.pack(side="left", fill="both", expand=True, padx=4, pady=4)
            vsb.pack(side="right", fill="y", pady=4)
            self.grid_canvas.bind("<Configure>", lambda e: self._on_grid_resize(e.width))
            self.grid_canvas.bind("<Button-1>", self._on_canvas_click)
            bind_mousewheel(self.grid_canvas, self.grid_canvas)

            # Right Inspector contents (compact so Save & Delete are always visible!)
            tk.Label(insp, text="Inspector", bg=C_PANEL, fg=C_TEXT, font=("Sans", -14, "bold")).pack(anchor="w", pady=(0, 4))

            self.preview_lbl = tk.Label(insp, bg="#0f131b", width=292, height=130)
            self.preview_lbl.pack(fill="x", pady=(0, 5))

            # Background swatches
            bg_row = tk.Frame(insp, bg=C_PANEL)
            bg_row.pack(fill="x", pady=(0, 3))
            tk.Label(bg_row, text="BG:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -11), width=4, anchor="w").pack(side="left")
            for _lbl, rgb in PREVIEW_BGS:
                sw_col = "#364258" if rgb is None else f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
                tk.Button(bg_row, text="C" if rgb is None else " ", bg=sw_col, fg="#eef2f8",
                          relief="flat", bd=0, font=("Sans", -10, "bold"), padx=6, pady=1,
                          command=lambda c=rgb: self._set_preview_bg(c)).pack(side="left", padx=2)

            # Tint preview swatches (for tintable decals)
            self.tint_row = tk.Frame(insp, bg=C_PANEL)
            self.tint_row.pack(fill="x", pady=(0, 6))
            tk.Label(self.tint_row, text="Tint:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -11), width=4, anchor="w").pack(side="left")
            for _cname, rgb in VINYL_PALETTE:
                sw_col = f"#{rgb[0]:02x}{rgb[1]:02x}{rgb[2]:02x}"
                tk.Button(self.tint_row, text=" ", bg=sw_col, relief="flat", bd=0,
                          font=("Sans", -10), padx=6, pady=1,
                          command=lambda c=rgb: self._set_preview_tint(c)).pack(side="left", padx=1)

            # Info readout
            self.meta_lbl = tk.Label(insp, text="Select a vinyl from the grid", bg=C_PANEL, fg=C_MUTED,
                                     font=("Sans", -10), justify="left", anchor="w")
            self.meta_lbl.pack(fill="x", pady=(0, 5))

            # Edit form
            tk.Label(insp, text="Display Name", bg=C_PANEL, fg=C_MUTED, font=("Sans", -10)).pack(anchor="w")
            tk.Entry(insp, textvariable=self.name_var, bg=C_CTRL, fg=C_TEXT, insertbackground=C_TEXT,
                     relief="flat", font=("Sans", -12)).pack(fill="x", pady=(1, 5), ipady=2)

            cat_row = tk.Frame(insp, bg=C_PANEL)
            cat_row.pack(fill="x", pady=(0, 4))
            tk.Label(cat_row, text="Category:", bg=C_PANEL, fg=C_MUTED, font=("Sans", -11)).pack(side="left")
            ttk.Combobox(cat_row, textvariable=self.cat_var, values=("strip", "mono", "color"),
                         state="readonly", width=10, font=("Sans", -11)).pack(side="right")

            chk_row = tk.Frame(insp, bg=C_PANEL)
            chk_row.pack(fill="x", pady=(0, 6))
            tk.Checkbutton(chk_row, text="Tintable", variable=self.tint_var,
                           bg=C_PANEL, fg=C_TEXT, selectcolor=C_CTRL, activebackground=C_PANEL,
                           activeforeground=C_TEXT, font=("Sans", -11)).pack(side="left", padx=(0, 8))
            tk.Checkbutton(chk_row, text="Strip", variable=self.strip_var,
                           bg=C_PANEL, fg=C_TEXT, selectcolor=C_CTRL, activebackground=C_PANEL,
                           activeforeground=C_TEXT, font=("Sans", -11)).pack(side="left")

            btn_row = tk.Frame(insp, bg=C_PANEL)
            btn_row.pack(fill="x", pady=(2, 4))
            self.save_btn = tk.Button(btn_row, text="Save", command=self._save_selected,
                                      bg=C_ACCENT, fg="#ffffff", activebackground=C_ACC_HOV,
                                      activeforeground="#ffffff", relief="flat", pady=6,
                                      font=("Sans", -12, "bold"))
            self.save_btn.pack(side="left", fill="x", expand=True, padx=(0, 4))
            self.del_btn = tk.Button(btn_row, text="Delete", command=self._delete_selected,
                                     bg=C_DANGER, fg="#ffffff", activebackground=C_DNG_HOV,
                                     activeforeground="#ffffff", relief="flat", pady=6,
                                     font=("Sans", -12, "bold"))
            self.del_btn.pack(side="right", fill="x", expand=True, padx=(4, 0))

            tk.Label(insp, text="Shift+Click, Shift+Arrows, or\nCtrl+Click to multi-select",
                     bg=C_PANEL, fg=C_MUTED, font=("Sans", -10), justify="center").pack(pady=(2, 0))

            # Status bar
            self.status_lbl = tk.Label(self.root, text="Ready", bg=C_PANEL, fg=C_MUTED,
                                       anchor="w", padx=12, pady=5, font=("Sans", -11))
            self.status_lbl.pack(fill="x", padx=10, pady=(2, 8))

        def _on_grid_resize(self, width: int):
            self._last_grid_w = width
            new_cols = max(2, (max(480, width) - 16) // (158 + 10))
            if new_cols != self._grid_cols or not self._card_rects:
                self.refresh_grid()

        def set_filter(self, key: str):
            self.filter_cat = key
            for k, btn in self.filter_btns.items():
                btn.config(bg=C_ACCENT if k == key else C_CTRL)
            self.refresh_grid()

        def _set_preview_bg(self, rgb):
            self.preview_bg_rgb = rgb
            self._refresh_inspector()

        def _set_preview_tint(self, rgb):
            self.preview_tint_rgb = rgb
            self._refresh_inspector()

        def reload_library(self):
            self.entries = load_manifest(assets_dir)
            ns = sum(1 for e in self.entries if e.category == "strip")
            nm = sum(1 for e in self.entries if e.category == "mono")
            nc = sum(1 for e in self.entries if e.category == "color")
            self.count_lbl.config(text=f"{len(self.entries)} vinyls  ·  {ns} Strips  ·  {nm} Mono  ·  {nc} Color")
            valid_ids = {e.id for e in self.entries}
            self.selected_ids &= valid_ids
            if self.primary_id not in valid_ids:
                self.primary_id = self.entries[0].id if self.entries else None
                self.anchor_id = self.primary_id
                if self.primary_id:
                    self.selected_ids = {self.primary_id}
            elif self.anchor_id not in valid_ids:
                self.anchor_id = self.primary_id
            self.refresh_grid()
            self._refresh_inspector()

        def refresh_grid(self):
            q = self.search_var.get().strip().lower()
            self.filtered = [
                e for e in self.entries
                if (self.filter_cat == "all" or e.category == self.filter_cat)
                and (not q or q in e.name.lower() or q in e.id.lower())
            ]
            self.grid_canvas.delete("all")
            self._thumb_refs.clear()
            self._card_rects.clear()

            avail_w = max(480, getattr(self, "_last_grid_w", 820))
            card_w = 158
            card_h = 128
            gap = 10
            pad_outer = 8
            cols = max(2, (avail_w - 16) // (card_w + gap))
            self._grid_cols = cols
            decal_dir = assets_dir / "decals"
            tw, th = card_w - 16, 86

            for idx, e in enumerate(self.filtered):
                r = idx // cols
                c = idx % cols
                x0 = pad_outer + c * (card_w + gap)
                y0 = pad_outer + r * (card_h + gap)
                x1 = x0 + card_w
                y1 = y0 + card_h

                is_sel = e.id in self.selected_ids
                bg_col = C_CARD_SEL if is_sel else C_CARD
                border_col = ("#ffe066" if (is_sel and e.id == self.primary_id and len(self.selected_ids) > 1)
                              else (C_ACCENT if is_sel else C_BORDER))

                rect_id = self.grid_canvas.create_rectangle(
                    x0, y0, x1, y1, fill=bg_col, outline=border_col, width=2,
                    tags=("card", f"id:{e.id}"),
                )
                self._card_rects[e.id] = (rect_id, y0, y1)

                png = decal_dir / f"{e.id}.png"
                if png.is_file():
                    try:
                        st = png.stat()
                        pkey = (e.id, st.st_mtime_ns, st.st_size, int(e.tintable), tw, th)
                    except OSError:
                        pkey = None
                    photo = self._photo_cache.get(pkey) if pkey is not None else None
                    if photo is None:
                        im = load_or_build_thumb(png, e.id, e.tintable, tw, th)
                        photo = ImageTk.PhotoImage(im)
                        if pkey is not None:
                            self._photo_cache[pkey] = photo
                else:
                    im = make_checker_bg(tw, th)
                    photo = ImageTk.PhotoImage(im)
                self._thumb_refs.append(photo)

                self.grid_canvas.create_image(x0 + 8, y0 + 8, image=photo, anchor="nw", tags=(f"id:{e.id}",))
                badge_col = C_BADGE_S if e.category == "strip" else (C_BADGE_M if e.category == "mono" else C_BADGE_C)
                badge_txt = "S" if e.category == "strip" else ("M" if e.category == "mono" else "C")
                self.grid_canvas.create_rectangle(x0 + 8, y0 + 101, x0 + 28, y0 + 119, fill=badge_col, outline="",
                                                  tags=(f"id:{e.id}",))
                self.grid_canvas.create_text(x0 + 18, y0 + 110, text=badge_txt, fill="#10141c",
                                             font=("Sans", -10, "bold"), tags=(f"id:{e.id}",))
                label = e.name if len(e.name) <= 17 else (e.name[:16] + "…")
                self.grid_canvas.create_text(x0 + 34, y0 + 110, text=label, fill=C_TEXT,
                                             font=("Sans", -11), anchor="w", tags=(f"id:{e.id}",))

            rows = (len(self.filtered) + cols - 1) // cols if self.filtered else 1
            total_w = pad_outer * 2 + cols * (card_w + gap) - gap
            self._grid_total_h = max(1, pad_outer * 2 + rows * (card_h + gap) - gap)
            self.grid_canvas.configure(scrollregion=(0, 0, total_w, self._grid_total_h))

        def _on_canvas_click(self, event):
            cx = self.grid_canvas.canvasx(event.x)
            cy = self.grid_canvas.canvasy(event.y)
            hits = self.grid_canvas.find_overlapping(cx, cy, cx, cy)
            for item in reversed(hits):
                for tag in self.grid_canvas.gettags(item):
                    if tag.startswith("id:"):
                        self._on_card_click(event, tag[3:])
                        return

        def _filtered_index(self, vid: Optional[str]) -> Optional[int]:
            if vid is None:
                return None
            for idx, e in enumerate(self.filtered):
                if e.id == vid:
                    return idx
            return None

        def _update_card_highlights(self):
            multi = len(self.selected_ids) > 1
            for eid, (rect_id, _y0, _y1) in self._card_rects.items():
                sel = eid in self.selected_ids
                bg_col = C_CARD_SEL if sel else C_CARD
                border_col = "#ffe066" if (sel and eid == self.primary_id and multi) else (C_ACCENT if sel else C_BORDER)
                self.grid_canvas.itemconfigure(rect_id, fill=bg_col, outline=border_col)

        def _scroll_card_into_view(self, vid: str):
            info = self._card_rects.get(vid)
            if info is None:
                return
            _rect_id, cy0, cy1 = info
            total_h = max(1, self._grid_total_h)
            v0, v1 = self.grid_canvas.yview()
            top = v0 * total_h
            bot = v1 * total_h
            if cy0 < top:
                self.grid_canvas.yview_moveto(max(0.0, (cy0 - 6) / total_h))
            elif cy1 > bot:
                self.grid_canvas.yview_moveto(max(0.0, (cy1 - (bot - top) + 6) / total_h))

        def _is_text_input_focused(self) -> bool:
            w = self.root.focus_get()
            if w is None:
                return False
            return isinstance(w, (tk.Entry, ttk.Entry, ttk.Combobox, tk.Text))

        def _on_select_all(self, _event=None):
            if self._is_text_input_focused() or not self.filtered:
                return
            self.selected_ids = {e.id for e in self.filtered}
            if self.primary_id is None:
                self.primary_id = self.filtered[0].id
            if self.anchor_id is None:
                self.anchor_id = self.filtered[0].id
            self._update_card_highlights()
            self._refresh_inspector()
            return "break"

        def _on_delete_key(self, _event=None):
            if self._is_text_input_focused():
                return
            self._delete_selected()
            return "break"

        def _on_grid_key(self, _event, delta_col: int, delta_row: int, extend: bool):
            if self._is_text_input_focused() or not self.filtered:
                return
            cur_idx = self._filtered_index(self.primary_id)
            if cur_idx is None:
                cur_idx = 0
            next_idx = max(0, min(len(self.filtered) - 1, cur_idx + delta_col + delta_row * self._grid_cols))
            next_id = self.filtered[next_idx].id
            if extend:
                anchor_idx = self._filtered_index(self.anchor_id)
                if anchor_idx is None:
                    anchor_idx = cur_idx
                    self.anchor_id = self.filtered[anchor_idx].id
                lo, hi = (anchor_idx, next_idx) if anchor_idx <= next_idx else (next_idx, anchor_idx)
                self.selected_ids = {self.filtered[i].id for i in range(lo, hi + 1)}
                self.primary_id = next_id
            else:
                self.selected_ids = {next_id}
                self.primary_id = next_id
                self.anchor_id = next_id
            self._scroll_card_into_view(next_id)
            self._update_card_highlights()
            self._refresh_inspector()
            return "break"

        def _on_card_click(self, event, vid: str):
            self.grid_canvas.focus_set()
            shift = (event.state & 0x1) != 0
            ctrl = (event.state & 0x4) != 0
            idx = self._filtered_index(vid)
            anchor_idx = self._filtered_index(self.anchor_id)
            if shift and idx is not None and anchor_idx is not None:
                lo, hi = (anchor_idx, idx) if anchor_idx <= idx else (idx, anchor_idx)
                rng = {self.filtered[i].id for i in range(lo, hi + 1)}
                if ctrl:
                    self.selected_ids |= rng
                else:
                    self.selected_ids = rng
                self.primary_id = vid
            elif ctrl:
                if vid in self.selected_ids:
                    self.selected_ids.remove(vid)
                else:
                    self.selected_ids.add(vid)
                self.anchor_id = vid
                self.primary_id = vid if vid in self.selected_ids else (next(iter(self.selected_ids), None))
            else:
                self.selected_ids = {vid}
                self.primary_id = vid
                self.anchor_id = vid
            self._update_card_highlights()
            self._refresh_inspector()

        def _refresh_inspector(self):
            entry = next((e for e in self.entries if e.id == self.primary_id), None)
            if entry is None:
                self.preview_lbl.config(image="")
                self.meta_lbl.config(text="No vinyl selected")
                self.save_btn.config(state="disabled")
                self.del_btn.config(state="disabled", text="Delete Permanently")
                return

            png = assets_dir / "decals" / f"{entry.id}.png"
            if png.is_file():
                try:
                    mtime = png.stat().st_mtime_ns
                except OSError:
                    mtime = 0
                if self._insp_cache[0] == entry.id and self._insp_cache[1] == mtime and self._insp_cache[2] is not None:
                    arr = self._insp_cache[2]
                else:
                    arr = np.array(Image.open(png).convert("RGBA"))
                    self._insp_cache = (entry.id, mtime, arr)
                tint = self.preview_tint_rgb if entry.tintable else None
                im = composite_preview(arr, 292, 130, bg_rgb=self.preview_bg_rgb, tint_rgb=tint, pad=6)
                self._preview_ref = ImageTk.PhotoImage(im)
                self.preview_lbl.config(image=self._preview_ref)
                dims = f"{arr.shape[1]}×{arr.shape[0]} px"
            else:
                self.preview_lbl.config(image="")
                dims = "missing PNG"

            self.meta_lbl.config(text=(
                f"ID: {entry.id}\n"
                f"{dims}  ·  aspect {entry.aspect:.2f}"
            ))
            self.name_var.set(entry.name)
            self.cat_var.set(entry.category)
            self.tint_var.set(entry.tintable)
            self.strip_var.set(entry.strip)
            self.save_btn.config(state="normal")
            n = len(self.selected_ids)
            del_txt = f"Delete ({n})" if n > 1 else "Delete"
            self.del_btn.config(state="normal", text=del_txt)

        def _save_selected(self):
            entry = next((e for e in self.entries if e.id == self.primary_id), None)
            if entry is None:
                return
            entry.name = self.name_var.get().strip() or entry.name
            entry.category = self.cat_var.get()
            entry.tintable = bool(self.tint_var.get())
            entry.strip = bool(self.strip_var.get())
            _, atlas_size, synced = repack_and_sync(assets_dir, build_dir, self.entries)
            self.reload_library()
            sync_note = " & synced to build/" if synced else ""
            self.status_lbl.config(text=f"Saved '{entry.name}' — repacked {atlas_size[0]}×{atlas_size[1]} atlas{sync_note}.")

        def _delete_selected(self):
            if not self.selected_ids:
                return
            to_del = [e for e in self.entries if e.id in self.selected_ids]
            names = "\n".join(f"  • {e.name} ({e.id})" for e in to_del[:12])
            if len(to_del) > 12:
                names += f"\n  … and {len(to_del) - 12} more"
            ok = messagebox.askyesno(
                "Delete Vinyl Permanently",
                f"Permanently delete {len(to_del)} vinyl(s) from the game?\n\n{names}\n\n"
                "This removes the PNG file(s) from assets/vinyls/decals/ and rebuilds the game atlas.",
                icon="warning",
                parent=self.root,
            )
            if not ok:
                return
            del_ids = set(self.selected_ids)
            deleted, atlas_size, synced = delete_vinyls(list(del_ids), assets_dir, build_dir)
            self._photo_cache = {k: v for k, v in self._photo_cache.items() if k[0] not in del_ids}
            if self._insp_cache[0] in del_ids:
                self._insp_cache = ("", 0, None)
            self.selected_ids.clear()
            self.primary_id = None
            self.anchor_id = None
            self.reload_library()
            sync_note = " & synced to build/" if synced else ""
            self.status_lbl.config(
                text=f"Deleted {deleted} vinyl(s) permanently — repacked {atlas_size[0]}×{atlas_size[1]} atlas{sync_note}."
            )

        def _repack_clicked(self):
            ents, atlas_size, synced = repack_and_sync(assets_dir, build_dir)
            self.reload_library()
            sync_note = " & synced to build/assets/vinyls" if synced else ""
            self.status_lbl.config(
                text=f"Repacked {len(ents)} vinyls into {atlas_size[0]}×{atlas_size[1]} atlas{sync_note}."
            )

        def import_clicked(self):
            path = filedialog.askopenfilename(
                parent=self.root,
                title="Select Vinyl Image or Sprite Sheet",
                filetypes=[
                    ("Images", "*.png *.jpg *.jpeg *.webp *.bmp"),
                    ("All files", "*.*"),
                ],
            )
            if path:
                self.open_import_dialog(Path(path))

        def open_import_dialog(self, path: Path):
            def done(count: int, atlas_size: tuple[int, int], synced: bool, skipped: int = 0):
                self.reload_library()
                if count == 0:
                    self.status_lbl.config(
                        text=f"No new vinyls imported from {path.name} ({skipped} duplicate(s) skipped)."
                    )
                    return
                sync_note = " & synced to build/" if synced else ""
                dup_note = f" (skipped {skipped} dup)" if skipped else ""
                self.status_lbl.config(
                    text=f"Imported {count} vinyl(s) from {path.name}{dup_note} — {atlas_size[0]}×{atlas_size[1]} atlas{sync_note}."
                )

            return ImportSheetDialog(self.root, path, done)

    root = tk.Tk()
    # Keep consistent readable layout regardless of extreme X11 DPI scaling
    try:
        if float(root.tk.call("tk", "scaling")) > 1.35:
            root.tk.call("tk", "scaling", 1.25)
    except Exception:
        pass
    app = VinylManagerApp(root)
    return root, app


# ---------------------------------------------------------------------------
# CLI Entrypoint
# ---------------------------------------------------------------------------

def main() -> int:
    parser = argparse.ArgumentParser(description="NFS3 Vinyl Manager (GUI + CLI)")
    parser.add_argument("--assets-dir", type=Path, default=DEFAULT_ASSETS_DIR,
                        help="Path to assets/vinyls directory")
    parser.add_argument("--build-dir", type=Path, default=DEFAULT_BUILD_DIR,
                        help="Path to build/assets/vinyls mirror directory")
    parser.add_argument("--list", action="store_true", help="List all in-game vinyls and exit")
    parser.add_argument("--repack", action="store_true", help="Repack atlas and sync build directory")
    parser.add_argument("--import-sheet", type=Path, default=None, help="Headlessly import a sheet or image")
    parser.add_argument("--bg", choices=("auto", "white", "black", "transparent"), default="auto",
                        help="Background removal mode for --import-sheet")
    parser.add_argument("--merge-gap", type=int, default=18, help="Dilation merge gap in px for --import-sheet")
    parser.add_argument("--bg-tol", type=int, default=34, help="Background color tolerance for --import-sheet")
    parser.add_argument("--single", action="store_true", help="Treat --import-sheet image as a single vinyl")
    parser.add_argument("--delete", nargs="+", metavar="ID", help="Permanently delete vinyl ID(s)")
    parser.add_argument("--gui-import", type=Path, default=None, help="Open GUI directly on Import Sheet dialog")
    args = parser.parse_args()

    assets_dir: Path = args.assets_dir.resolve()
    build_dir: Optional[Path] = args.build_dir.resolve() if args.build_dir else None

    if args.list:
        entries = load_manifest(assets_dir)
        print(f"{len(entries)} vinyl(s) in {assets_dir}:")
        for e in entries:
            print(f"  [{e.category:5s}] {e.id:20s}  tint={int(e.tintable)} strip={int(e.strip)}  aspect={e.aspect:5.2f}  {e.name}")
        return 0

    if args.repack:
        entries, size, synced = repack_and_sync(assets_dir, build_dir)
        print(f"Repacked {len(entries)} vinyls into {size[0]}x{size[1]} atlas (synced={synced})")
        return 0

    if args.delete:
        deleted, size, synced = delete_vinyls(args.delete, assets_dir, build_dir)
        print(f"Deleted {deleted} vinyl(s); repacked {size[0]}x{size[1]} atlas (synced={synced})")
        return 0

    if args.import_sheet:
        sheet_path = args.import_sheet.resolve()
        if not sheet_path.is_file():
            print(f"Error: file not found: {sheet_path}", file=sys.stderr)
            return 1
        sheet_rgba = np.array(Image.open(sheet_path).convert("RGBA"))
        detected = auto_segment_sheet(
            sheet_rgba, base_name=sheet_path.stem, bg_mode=args.bg,
            bg_tol=args.bg_tol, merge_gap=args.merge_gap, single_mode=args.single,
        )
        entries = load_manifest(assets_dir)
        existing_ids = {e.id for e in entries}
        decal_dir = assets_dir / "decals"
        decal_dir.mkdir(parents=True, exist_ok=True)
        added = 0
        skipped = 0
        for it in detected:
            vid = slugify(it.name)
            if vid in existing_ids:
                skipped += 1
                print(f"  = [skip ] {vid:24s} (duplicate - already exists)")
                continue
            existing_ids.add(vid)
            Image.fromarray(it.rgba, mode="RGBA").save(decal_dir / f"{vid}.png")
            ch, cw = it.rgba.shape[:2]
            entries.append(VinylEntry(
                id=vid, name=it.name, category=it.category, tintable=it.tintable,
                strip=it.strip, aspect=cw / max(1.0, float(ch)),
            ))
            added += 1
            print(f"  + [{it.category:5s}] {vid:24s} {cw:4d}x{ch:<4d} tint={int(it.tintable)} strip={int(it.strip)}")
        if added > 0:
            _, size, synced = repack_and_sync(assets_dir, build_dir, entries)
            print(f"Imported {added} vinyl(s) (skipped {skipped} duplicate(s)); atlas {size[0]}x{size[1]} (synced={synced})")
        else:
            print(f"Imported 0 vinyl(s) (skipped {skipped} duplicate(s)); atlas unchanged.")
        return 0

    root, _app = _launch_gui(assets_dir, build_dir, auto_import=args.gui_import)
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
