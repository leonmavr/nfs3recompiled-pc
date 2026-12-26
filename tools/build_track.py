#!/usr/bin/env python3
"""Build a custom Need For Speed III: Hot Pursuit track (v2.1) from a JSON specification.

    python3 tools/build_track.py tools/tracks/alpine_circuit.json --slot trk012 --preview /tmp/preview.png
    python3 tools/build_track.py tools/tracks/alpine_circuit.json --name "My Circuit" --no-texturepack
    python3 tools/build_track.py tools/tracks/alpine_circuit.json --dry-run

Features:
  - Reserves trNN0.qfs slots 0..7 (HOR1..HOR8) for the real 360-degree horizon panorama
    extracted from a retail track (or sliced from a custom wide horizon PNG).
  - Correct FRD object polygon corner ordering (sub_41b640 reads p1, p0, p3, p2).
  - Multi-segment terrain & surface themes per control point (alpine, snow, dirt, desert, city).
  - Per-control-point cross-section style (canyon, vista, bridge) + clamped inner terrain skirts.
  - Shaped jump ramps with raised simhts.dat ceiling.
  - Skybox/base-track selection (0..8) and HRZ atmosphere presets + overrides.
  - Properly proportioned built-in props (arch, lamp with arm & head, 1:1 pine tree, sign,
    barrier, pillar, crate, building, billboard) plus UV-textured .mesh/.obj prop baking
    (haystack, cow, corn, or arbitrary files) with shared textures and UV quantization.
  - Clean library API: build_track_from_spec(...) for tools/edit_track.py.
"""

import argparse
import configparser
import hashlib
import json
import math
import re
import shutil
import struct
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track  # noqa: E402
from export_textures import fsh as read_fsh  # noqa: E402
from texture_pack import fnv as fnv1a, decode1555  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
TRACKS_DIR = ROOT / "gamedata" / "tracks"
ASSETS_TEX_DIR = ROOT / "assets" / "textures"
IMPORT_TEX_DIR = ROOT / "import" / "textures"
TEXPACK_DIR = ROOT / "gamedata" / "texturepack"

GAME_TRACKS = 9
MOST_IMPORTED = 32
NAME_MOST = 24
MAX_TEXBLOCKS = 2047  # FRD tex_id is 11-bit (0..2047)
HORIZON_SLOTS = 8    # trNN0.qfs entries 0..7 are HOR1..HOR8

# 11-column (10-quad) cross-section per slice (left -> right).
COLS = 11
QUADS_PER_SLICE = COLS - 1
SLICES_PER_BLOCK = 8
ROW_ORDER = [0, 4, 8, 2, 6, 1, 3, 5, 7]
ROW_INDEX = {r: i for i, r in enumerate(ROW_ORDER)}

C_OUTER_L = 0
C_WALL_L = 1
C_VERGE_L = 2
C_ROAD_L = 3
C_ROAD_CL = 4
C_ROAD_CR = 5
C_ROAD_R = 6
C_VERGE_R = 7
C_WALL_R = 8
C_OUTER_R = 9

COL_TEX_SIZE = 128
TEXPACK_SIZE = 512

SKYBOX_NAMES = [
    "Hometown",
    "Redrock Ridge",
    "Atlantica",
    "Rocky Pass",
    "Country Woods",
    "Lost Canyons",
    "Aquatica",
    "The Summit",
    "Empire City",
]
SKYBOX_ALIASES = {
    "hometown": 0, "home": 0,
    "redrock": 1, "redrock_ridge": 1, "redr": 1,
    "atlantica": 2, "atla": 2,
    "rocky_pass": 3, "rocky": 3, "rock": 3,
    "country_woods": 4, "country": 4, "coun": 4,
    "lost_canyons": 5, "lost": 5,
    "aquatica": 6, "aqua": 6,
    "summit": 7, "the_summit": 7, "summ": 7,
    "empire_city": 8, "empire": 8, "empi": 8,
}

DEFAULT_MATERIALS = {
    "asphalt": "asphalt_pit_lane_diff_2k.jpg",
    "grass": "leafy_grass_diff_2k.jpg",
    "rock": "rock_06_diff_2k.jpg",
    "wall": "stone_wall_diff_2k.jpg",
    "wood": "wood_planks_diff_2k.jpg",
    "concrete": "white_plaster_02_diff_2k.jpg",
    "snow": "snow_02_diff_2k.jpg",
    "dirt": "dry_ground_rocks_diff_2k.jpg",
    "desert_rock": "rock_boulder_dry_diff_2k.jpg",
}

CROSS_STYLES = ("canyon", "vista", "bridge", "flat_concrete", "canyon_fence", "canyon_stone", "tunnel", "grandstand")

# Rounded-hill cross-section layout for raceway theme (15 cols / 14 quads; 3 curved hill quads each side).
COLS_HILL = 15
QUADS_HILL = COLS_HILL - 1
HC_OUTER_L3 = 0
HC_OUTER_L2 = 1
HC_OUTER_L1 = 2
HC_WALL_L = 3
HC_VERGE_L = 4
HC_ROAD_L = 5
HC_ROAD_CL = 6
HC_ROAD_CR = 7
HC_ROAD_R = 8
HC_VERGE_R = 9
HC_WALL_R = 10
HC_OUTER_R1 = 11
HC_OUTER_R2 = 12
HC_OUTER_R3 = 13

# Rounded-hill shortcut cross-section layout (22 cols / 21 quads).
SC_COLS_HILL = 22
SC_QUADS_HILL = SC_COLS_HILL - 1
HSC_OUTER_L3 = 0
HSC_OUTER_L2 = 1
HSC_OUTER_L1 = 2
HSC_WALL_L = 3
HSC_VERGE_L = 4
HSC_ROAD_L = 5
HSC_ROAD_R = 6
HSC_VERGE_R = 7
HSC_DIV_WL = 8
HSC_DIV_TOP = 9
HSC_DIV_WR = 10
HSC_MAIN_VL = 11
HSC_MAIN_ROAD_L = 12
HSC_MAIN_ROAD_CL = 13
HSC_MAIN_ROAD_CR = 14
HSC_MAIN_ROAD_R = 15
HSC_MAIN_VR = 16
HSC_WALL_R = 17
HSC_OUTER_R1 = 18
HSC_OUTER_R2 = 19
HSC_OUTER_R3 = 20

# Shortcut cross-section layout (18 columns, 17 quads, left -> right).
SC_COLS = 18
SC_QUADS = SC_COLS - 1
SC_C_OUTER_L = 0
SC_C_WALL_L = 1
SC_C_VERGE_L = 2
SC_C_ROAD_L = 3
SC_C_ROAD_R = 4
SC_C_VERGE_R = 5
SC_C_DIV_WL = 6
SC_C_DIV_TOP = 7
SC_C_DIV_WR = 8
SC_C_MAIN_VL = 9
SC_C_MAIN_ROAD_L = 10
SC_C_MAIN_ROAD_CL = 11
SC_C_MAIN_ROAD_CR = 12
SC_C_MAIN_ROAD_R = 13
SC_C_MAIN_VR = 14
SC_C_WALL_R = 15
SC_C_OUTER_R = 16

THEMES = {
    "alpine": {
        "road_l": "road_l", "road_cl": "road_cl", "road_cr": "road_cr", "road_r": "road_r",
        "verge": "grass", "wall": "wall_guard", "outer": "rock",
        "road_surf": 0x0A, "verge_surf": 0x83, "outer_surf": 0x0E,
        "preview_road": (68, 138, 86), "preview_verge": (72, 168, 72),
    },
    "raceway": {
        "road_l": "race_road_l", "road_cl": "race_road_cl", "road_cr": "race_road_cr", "road_r": "race_road_r",
        "verge": "race_grass", "wall": "wall_concrete", "outer": "race_grass_outer",
        "road_surf": 0x0A, "verge_surf": 0x83, "outer_surf": 0x0E,
        "preview_road": (56, 64, 72), "preview_verge": (58, 138, 56),
    },
    "snow": {
        "road_l": "snow_road_l", "road_cl": "snow_road_cl", "road_cr": "snow_road_cr", "road_r": "snow_road_r",
        "verge": "snow", "wall": "snow_wall", "outer": "snow_rock",
        "road_surf": 0x0A, "verge_surf": 0x8F, "outer_surf": 0x8F,
        "preview_road": (140, 178, 212), "preview_verge": (215, 232, 248),
    },
    "dirt": {
        "road_l": "dirt_road_l", "road_cl": "dirt_road_c", "road_cr": "dirt_road_c", "road_r": "dirt_road_r",
        "verge": "dirt", "wall": "desert_wall", "outer": "desert_rock",
        "road_surf": 0x8D, "verge_surf": 0x8D, "outer_surf": 0x8D,
        "preview_road": (168, 126, 78), "preview_verge": (192, 148, 92),
    },
    "desert": {
        "road_l": "desert_road_l", "road_cl": "road_cl", "road_cr": "road_cr", "road_r": "desert_road_r",
        "verge": "dirt", "wall": "desert_wall", "outer": "desert_rock",
        "road_surf": 0x0A, "verge_surf": 0x8D, "outer_surf": 0x8D,
        "preview_road": (188, 142, 76), "preview_verge": (216, 176, 108),
    },
    "city": {
        "road_l": "city_road_l", "road_cl": "city_road_cl", "road_cr": "city_road_cr", "road_r": "city_road_r",
        "verge": "city_verge", "wall": "city_wall", "outer": "city_outer",
        "road_surf": 0x0A, "verge_surf": 0x0C, "outer_surf": 0x0C,
        "preview_road": (108, 114, 128), "preview_verge": (164, 168, 178),
    },
}

ATMOSPHERE_PRESETS = {
    "clear_alpine": {
        "fog_rgb": (150, 165, 182), "fog_density": 4, "fog_effect": 60,
        "sky_top": (78, 148, 224), "sky_sun": (235, 225, 192), "sky_opp": (122, 174, 218),
        "earth_top": (102, 118, 62), "earth_base": (146, 152, 118),
        "cloud_bright": (235, 208, 80), "ambient_rgb": (100, 100, 100),
        "weather_type": 0, "lightning": (0, 0),
    },
    "golden_sunset": {
        "fog_rgb": (196, 150, 118), "fog_density": 7, "fog_effect": 68,
        "sky_top": (84, 96, 158), "sky_sun": (255, 172, 86), "sky_opp": (132, 108, 148),
        "earth_top": (124, 96, 62), "earth_base": (168, 120, 82),
        "cloud_bright": (245, 195, 82), "ambient_rgb": (100, 92, 84),
        "weather_type": 0, "lightning": (0, 0),
    },
    "snowy_peaks": {
        "fog_rgb": (198, 210, 224), "fog_density": 14, "fog_effect": 75,
        "sky_top": (132, 162, 196), "sky_sun": (222, 228, 236), "sky_opp": (158, 176, 198),
        "earth_top": (176, 188, 204), "earth_base": (210, 220, 232),
        "cloud_bright": (220, 200, 65), "ambient_rgb": (96, 98, 100),
        "weather_type": 2, "lightning": (0, 0),
    },
    "desert_haze": {
        "fog_rgb": (208, 176, 134), "fog_density": 9, "fog_effect": 70,
        "sky_top": (104, 152, 208), "sky_sun": (252, 212, 138), "sky_opp": (168, 166, 152),
        "earth_top": (168, 122, 74), "earth_base": (212, 164, 102),
        "cloud_bright": (235, 202, 72), "ambient_rgb": (100, 96, 86),
        "weather_type": 0, "lightning": (0, 0),
    },
    "coastal_breeze": {
        "fog_rgb": (158, 186, 208), "fog_density": 5, "fog_effect": 58,
        "sky_top": (62, 146, 228), "sky_sun": (244, 238, 202), "sky_opp": (108, 178, 224),
        "earth_top": (76, 132, 164), "earth_base": (146, 178, 192),
        "cloud_bright": (242, 218, 76), "ambient_rgb": (100, 100, 100),
        "weather_type": 0, "lightning": (0, 0),
    },
    "storm_rain": {
        "fog_rgb": (102, 110, 120), "fog_density": 22, "fog_effect": 78,
        "sky_top": (56, 64, 78), "sky_sun": (128, 134, 144), "sky_opp": (68, 76, 90),
        "earth_top": (64, 68, 72), "earth_base": (88, 94, 100),
        "cloud_bright": (148, 120, 88), "ambient_rgb": (78, 82, 88),
        "weather_type": 1, "lightning": (1, 140),
    },
    "night_neon": {
        "fog_rgb": (14, 18, 30), "fog_density": 38, "fog_effect": 82,
        "sky_top": (8, 12, 26), "sky_sun": (42, 52, 88), "sky_opp": (18, 24, 46),
        "earth_top": (12, 14, 22), "earth_base": (22, 26, 38),
        "cloud_bright": (78, 60, 72), "ambient_rgb": (48, 52, 68),
        "weather_type": 0, "lightning": (0, 0),
    },
}

BUILTIN_MODELS = {
    "haystack": {
        "kind": "mesh",
        "file": "assets/objects/haystack.mesh",
        "texture": "assets/objects/haystack.png",
        "xobj_kind": 1, "b16": 4, "cutout": False, "double_sided": False, "default_scale": 1.0,
    },
    "cow": {
        "kind": "mesh",
        "file": "assets/objects/cow.mesh",
        "texture": "assets/objects/cow.png",
        "xobj_kind": 1, "b16": 4, "cutout": False, "double_sided": False, "default_scale": 1.0,
    },
    "corn": {
        "kind": "mesh",
        "file": "assets/trees/corn_row.mesh",
        "texture": "assets/trees/corn.png",
        "xobj_kind": 1, "b16": 9, "cutout": True, "double_sided": True, "default_scale": 1.0,
    },
}


# ---------------------------------------------------------------------------
# Math helpers (left-handed Y-up: +X right, +Y up, +Z forward)
# ---------------------------------------------------------------------------

def v_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def v_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def v_dot(a, b):
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2]


def v_cross(a, b):
    return (
        a[1] * b[2] - a[2] * b[1],
        a[2] * b[0] - a[0] * b[2],
        a[0] * b[1] - a[1] * b[0],
    )


def v_len(a):
    return math.sqrt(a[0] * a[0] + a[1] * a[1] + a[2] * a[2])


def v_norm(a, fallback=(0.0, 1.0, 0.0)):
    ln = v_len(a)
    return fallback if ln < 1e-8 else (a[0] / ln, a[1] / ln, a[2] / ln)


def clamp_int(v, lo, hi):
    return max(lo, min(hi, int(round(v))))


def clamp_i16(v):
    return clamp_int(v * 32767.0, -32767, 32767)


def clamp_i8(v):
    return clamp_int(v * 127.0, -127, 127)


def to_fixed16(v):
    return int(round(v * 65536.0))


def resolve_base_slot(val) -> int:
    if val is None:
        return 0
    if isinstance(val, int):
        slot = val
    else:
        s = str(val).strip().lower()
        if s.isdigit():
            slot = int(s)
        elif s.startswith("trk") and s[3:].isdigit():
            slot = int(s[3:])
        elif s in SKYBOX_ALIASES:
            slot = SKYBOX_ALIASES[s]
        else:
            raise ValueError(f"Unknown base/skybox: {val!r} (use 0..8 or name alias)")
    if not 0 <= slot < GAME_TRACKS:
        raise ValueError(f"base slot must be 0..8, got {slot}")
    return slot


def resolve_repo_path(path_str: str) -> Path:
    p = Path(path_str)
    return p if p.is_absolute() else (ROOT / p)


# ---------------------------------------------------------------------------
# RefPack (0x10fb) + SHPI (ARGB1555 0x7e) QFS encoder
# ---------------------------------------------------------------------------

def encode_refpack(raw: bytes) -> bytes:
    n = len(raw)
    if n >= (1 << 24):
        raise ValueError(f"SHPI too large for 24-bit RefPack header: {n} bytes")
    out = bytearray(b"\x10\xfb" + n.to_bytes(3, "big"))
    pos = 0
    while pos + 4 <= n:
        dwords = min(28, (n - pos) // 4)
        out.append(0xE0 | (dwords - 1))
        chunk_len = dwords * 4
        out.extend(raw[pos:pos + chunk_len])
        pos += chunk_len
    rem = n - pos
    out.append(0xFC | rem)
    if rem:
        out.extend(raw[pos:])
    return bytes(out)


def rgba_to_argb1555_bytes(img: Image.Image) -> bytes:
    arr = np.asarray(img.convert("RGBA"), dtype=np.uint16)
    r = (arr[..., 0] >> 3) & 0x1F
    g = (arr[..., 1] >> 3) & 0x1F
    b = (arr[..., 2] >> 3) & 0x1F
    a = np.where(arr[..., 3] >= 128, 0x8000, 0x0000).astype(np.uint16)
    return (a | (r << 10) | (g << 5) | b).astype("<u2").tobytes()


def load_horizon_panels(horizon_slot: int, horizon_image: str | None = None) -> list[tuple[str, int, int, bytes]]:
    """Return 8 entries [(name, w, h, argb1555_bytes), ...] for trNN0.qfs slots 0..7."""
    if horizon_image:
        p = resolve_repo_path(horizon_image)
        if p.exists():
            src = Image.open(p).convert("RGBA").resize((128 * HORIZON_SLOTS, 128), Image.Resampling.LANCZOS)
            panels = []
            for k in range(HORIZON_SLOTS):
                crop = src.crop((k * 128, 0, (k + 1) * 128, 128))
                panels.append((f"HOR{k + 1}", 128, 128, rgba_to_argb1555_bytes(crop)))
            return panels

    qfs_path = TRACKS_DIR / f"trk{horizon_slot:03d}" / f"tr{horizon_slot:02x}0.qfs"
    if qfs_path.exists():
        data, recs = read_fsh(qfs_path.read_bytes())
        if len(recs) >= HORIZON_SLOTS:
            panels = []
            for k in range(HORIZON_SLOTS):
                _, code, w, h, off = recs[k]
                if code == 0x7E and w > 0 and h > 0 and (w == h) and (w & (w - 1)) == 0:
                    raw_px = data[off + 16:off + 16 + w * h * 2]
                    panels.append((f"HOR{k + 1}", w, h, raw_px))
                else:
                    # Safe transparent fallback if a source slot is unusual.
                    blank = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
                    panels.append((f"HOR{k + 1}", 64, 64, rgba_to_argb1555_bytes(blank)))
            return panels

    blank = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    bpx = rgba_to_argb1555_bytes(blank)
    return [(f"HOR{k + 1}", 64, 64, bpx) for k in range(HORIZON_SLOTS)]


def build_qfs(
    horizon_panels: list[tuple[str, int, int, bytes]],
    images: list[Image.Image],
    names: list[str] | None = None,
) -> tuple[bytes, list[tuple[int, int]]]:
    """Pack HOR1..HOR8 at indices 0..7 followed by track/object textures at indices 8.."""
    assert len(horizon_panels) == HORIZON_SLOTS
    count = HORIZON_SLOTS + len(images)
    dir_end = 16 + count * 8
    pad = (16 - (dir_end % 16)) % 16
    offset = dir_end + pad

    payloads = []
    offsets = []
    dir_names = []
    tex_hashes = []

    # Entries 0..7: horizon panorama (never emitted into texturepack!).
    for label, w, h, raw_px in horizon_panels:
        hdr = struct.pack("<B3sHHHH4s", 0x7E, b"\x00\x00\x00", w, h, 0, 0, b"\x00\x00\x00\x00")
        entry = hdr + raw_px
        offsets.append(offset)
        payloads.append(entry)
        dir_names.append(label)
        offset += len(entry)

    # Entries 8..: track, terrain, and baked prop textures.
    for idx, img in enumerate(images):
        w, h = img.size
        if w != h or (w & (w - 1)) != 0:
            raise ValueError(f"Texture {idx} must be square power-of-two, got {w}x{h}")
        px_bytes = rgba_to_argb1555_bytes(img)
        tex_hashes.append((w, fnv1a(px_bytes)))
        hdr = struct.pack("<B3sHHHH4s", 0x7E, b"\x00\x00\x00", w, h, 0, 0, b"\x00\x00\x00\x00")
        entry = hdr + px_bytes
        offsets.append(offset)
        payloads.append(entry)
        dir_names.append((names[idx] if names and idx < len(names) else f"{HORIZON_SLOTS + idx:04d}")[:4].ljust(4))
        offset += len(entry)

    total_len = offset
    out = bytearray(b"SHPI" + struct.pack("<II", total_len, count) + b"GIMX")
    for idx in range(count):
        out.extend(dir_names[idx][:4].ljust(4).encode("ascii", errors="replace")[:4])
        out.extend(struct.pack("<I", offsets[idx]))
    if pad:
        out.extend(b"\x00" * pad)
    for entry in payloads:
        out.extend(entry)

    qfs = encode_refpack(bytes(out))
    unpacked, recs = read_fsh(qfs)
    if len(recs) != count or len(unpacked) != total_len:
        raise RuntimeError(f"QFS round-trip failed: {len(recs)}/{count}, {len(unpacked)}/{total_len}")
    return qfs, tex_hashes


# ---------------------------------------------------------------------------
# Procedural & PNG/JPG texture synthesis
# ---------------------------------------------------------------------------

def load_tile_image(path: Path, size: int) -> Image.Image:
    img = Image.open(path).convert("RGBA")
    if img.size != (size, size):
        img = img.resize((size, size), Image.Resampling.LANCZOS)
    return img


def make_fallback_noise(rgb: tuple[int, int, int], spread: int, size: int, seed: int) -> Image.Image:
    rng = np.random.default_rng(seed)
    base = np.array(rgb, dtype=np.int16)[None, None, :]
    noise = rng.integers(-spread, spread + 1, size=(size, size, 3), dtype=np.int16)
    arr = np.clip(base + noise, 0, 255).astype(np.uint8)
    alpha = np.full((size, size, 1), 255, dtype=np.uint8)
    return Image.fromarray(np.concatenate([arr, alpha], axis=2), mode="RGBA")


def resolve_material_image(spec_mats: dict, key: str, size: int, fallback_rgb, seed: int) -> Image.Image:
    val = spec_mats.get(key)
    if val:
        p = resolve_repo_path(val)
        if p.exists():
            return load_tile_image(p, size)
    default_name = DEFAULT_MATERIALS.get(key)
    if default_name:
        for base in (ASSETS_TEX_DIR, IMPORT_TEX_DIR):
            p = base / default_name
            if p.exists():
                return load_tile_image(p, size)
    return make_fallback_noise(fallback_rgb, 18, size, seed)


def tint_image(img: Image.Image, mult: tuple[float, float, float]) -> Image.Image:
    arr = np.asarray(img, dtype=np.float32)
    arr[..., 0] = np.clip(arr[..., 0] * mult[0], 0, 255)
    arr[..., 1] = np.clip(arr[..., 1] * mult[1], 0, 255)
    arr[..., 2] = np.clip(arr[..., 2] * mult[2], 0, 255)
    return Image.fromarray(arr.astype(np.uint8), mode="RGBA")


def add_snow_dust(img: Image.Image, side: str | None = None, amount: float = 0.25) -> Image.Image:
    arr = np.asarray(img, dtype=np.float32).copy()
    w = arr.shape[1]
    if side == "left":
        xs = np.linspace(1.0, 0.0, w, dtype=np.float32)[None, :]
        mask = np.clip((xs - 0.35) * 1.9, 0.0, 1.0) * (amount * 1.8)
    elif side == "right":
        xs = np.linspace(0.0, 1.0, w, dtype=np.float32)[None, :]
        mask = np.clip((xs - 0.35) * 1.9, 0.0, 1.0) * (amount * 1.8)
    else:
        mask = amount * 0.45
    snow = np.array([228.0, 238.0, 248.0], dtype=np.float32)[None, None, :]
    m = mask[..., None] if np.ndim(mask) == 2 else mask
    arr[..., :3] = arr[..., :3] * (1.0 - m) + snow * m
    return Image.fromarray(np.clip(arr, 0, 255).astype(np.uint8), mode="RGBA")


def add_edge_kerb_and_line(base: Image.Image, side: str, kerb_a=(205, 36, 36, 255), kerb_b=(238, 238, 232, 255)) -> Image.Image:
    img = base.copy()
    w, h = img.size
    draw = ImageDraw.Draw(img)
    kw = max(6, w // 10)
    lw = max(2, w // 28)
    seg = h // 4
    for i in range(4):
        color = kerb_a if i % 2 == 0 else kerb_b
        y0, y1 = i * seg, (i + 1) * seg if i < 3 else h
        draw.rectangle([0, y0, kw, y1] if side == "left" else [w - kw, y0, w, y1], fill=color)
    lx = kw + max(4, w // 20) if side == "left" else w - kw - max(4, w // 20) - lw
    draw.rectangle([lx, 0, lx + lw, h], fill=(238, 240, 235, 255))
    return img


def add_center_dash(base: Image.Image, side: str, color=(242, 204, 62, 255)) -> Image.Image:
    img = base.copy()
    w, h = img.size
    draw = ImageDraw.Draw(img)
    lw = max(2, w // 32)
    y0, y1 = h // 5, int(h * 0.72)
    draw.rectangle([w - lw, y0, w, y1] if side == "left" else [0, y0, lw, y1], fill=color)
    return img


def make_start_finish_road(asphalt: Image.Image, edge_side: str | None = None) -> Image.Image:
    img = asphalt.copy()
    w, h = img.size
    draw = ImageDraw.Draw(img)
    cells_x, rows = 8, 2
    cw, ch = w / cells_x, h * 0.22
    y_start = (h - ch * rows) * 0.5
    for ry in range(rows):
        for cx in range(cells_x):
            col = (242, 242, 238, 255) if (cx + ry) % 2 == 0 else (28, 30, 32, 255)
            draw.rectangle([cx * cw, y_start + ry * ch, (cx + 1) * cw, y_start + (ry + 1) * ch], fill=col)
    if edge_side == "left":
        draw.rectangle([0, 0, max(6, w // 10), h], fill=(220, 42, 42, 255))
    elif edge_side == "right":
        draw.rectangle([w - max(6, w // 10), 0, w, h], fill=(220, 42, 42, 255))
    return img


def make_guardrail_wall(wall_base: Image.Image, rail_tint=(195, 202, 208, 255)) -> Image.Image:
    img = tint_image(wall_base, (0.95, 0.95, 0.95))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, int(h * 0.26), w, int(h * 0.31)], fill=(45, 50, 56, 255))
    draw.rectangle([0, int(h * 0.31), w, int(h * 0.56)], fill=rail_tint)
    draw.rectangle([0, int(h * 0.41), w, int(h * 0.46)], fill=(140, 148, 156, 255))
    draw.rectangle([0, int(h * 0.56), w, int(h * 0.61)], fill=(40, 45, 50, 255))
    draw.rectangle([0, 0, w, int(h * 0.08)], fill=(210, 212, 210, 255))
    for x in (w // 4, 3 * w // 4):
        draw.rectangle([x - max(2, w // 48), int(h * 0.56), x + max(2, w // 48), h], fill=(80, 84, 88, 255))
    return img


def make_collision_marker_wall(wall_base: Image.Image) -> Image.Image:
    img = tint_image(wall_base, (0.85, 0.85, 0.88))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    band_y0, band_y1 = int(h * 0.22), int(h * 0.64)
    draw.rectangle([0, band_y0, w, band_y1], fill=(242, 240, 236, 255))
    stripe_w = max(8, w // 4)
    skew = (band_y1 - band_y0) // 2
    for x in range(-w, w * 2, stripe_w * 2):
        draw.polygon([
            (x, band_y0), (x + stripe_w, band_y0),
            (x + stripe_w - skew, band_y1), (x - skew, band_y1),
        ], fill=(215, 32, 32, 255))
    draw.rectangle([0, band_y0 - 3, w, band_y0], fill=(24, 24, 26, 255))
    draw.rectangle([0, band_y1, w, band_y1 + 3], fill=(24, 24, 26, 255))
    draw.rectangle([0, 0, w, max(4, h // 16)], fill=(230, 178, 36, 255))
    return img


def make_start_banner(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (24, 34, 52, 255))
    draw = ImageDraw.Draw(img)
    sq = max(4, size // 16)
    for x in range(0, size, sq):
        c1 = (245, 245, 242, 255) if (x // sq) % 2 == 0 else (20, 20, 22, 255)
        c2 = (20, 20, 22, 255) if (x // sq) % 2 == 0 else (245, 245, 242, 255)
        draw.rectangle([x, 0, x + sq, sq], fill=c1)
        draw.rectangle([x, sq, x + sq, sq * 2], fill=c2)
        draw.rectangle([x, size - sq * 2, x + sq, size - sq], fill=c2)
        draw.rectangle([x, size - sq, x + sq, size], fill=c1)
    draw.rectangle([0, int(size * 0.36), size, int(size * 0.64)], fill=(208, 38, 38, 255))
    draw.rectangle([0, int(size * 0.42), size, int(size * 0.58)], fill=(245, 245, 240, 255))
    for cx in (0.25, 0.50, 0.75):
        px = int(size * cx)
        draw.polygon([
            (px - sq, int(size * 0.56)), (px, int(size * 0.44)), (px + sq, int(size * 0.56)),
            (px + sq // 2, int(size * 0.56)), (px, int(size * 0.49)), (px - sq // 2, int(size * 0.56)),
        ], fill=(24, 34, 52, 255))
    return img


def make_hazard_crate(wood: Image.Image) -> Image.Image:
    img = tint_image(wood, (0.95, 0.88, 0.72))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    bw = max(4, w // 12)
    draw.rectangle([0, 0, w - 1, h - 1], outline=(210, 152, 28, 255), width=bw)
    draw.line([(bw, bw), (w - bw, h - bw)], fill=(65, 42, 20, 255), width=max(3, w // 24))
    draw.line([(w - bw, bw), (bw, h - bw)], fill=(65, 42, 20, 255), width=max(3, w // 24))
    return img


def make_metal_texture(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (68, 74, 82, 255))
    draw = ImageDraw.Draw(img)
    for y in range(0, size, max(4, size // 16)):
        draw.line([(0, y), (size, y)], fill=(78, 84, 92, 255), width=1)
    return img


def make_building_facade(concrete: Image.Image) -> Image.Image:
    img = tint_image(concrete, (0.72, 0.75, 0.80))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    rows, cols = 5, 4
    pad_x, pad_y = w // 24, h // 24
    cw, ch = w // cols, h // rows
    for ry in range(rows):
        for cx in range(cols):
            lit = (ry * 7 + cx * 13) % 5 == 0
            col = (242, 224, 148, 255) if lit else (42, 58, 78, 255)
            x0, y0 = cx * cw + pad_x, ry * ch + pad_y
            x1, y1 = (cx + 1) * cw - pad_x, (ry + 1) * ch - pad_y
            draw.rectangle([x0, y0, x1, y1], fill=col, outline=(32, 36, 42, 255))
    return img


def make_billboard_face(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (24, 48, 84, 255))
    draw = ImageDraw.Draw(img)
    m = max(4, size // 18)
    draw.rectangle([0, 0, size - 1, size - 1], outline=(235, 238, 244, 255), width=m)
    draw.rectangle([m * 2, int(size * 0.25), size - m * 2, int(size * 0.75)], fill=(214, 44, 42, 255))
    draw.rectangle([m * 3, int(size * 0.36), size - m * 3, int(size * 0.64)], fill=(246, 206, 54, 255))
    return img


def make_chevron_sign_cutout(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    pw = max(4, size // 18)
    draw.rectangle([size // 2 - pw // 2, int(size * 0.56), size // 2 + pw // 2, size - 1], fill=(135, 140, 145, 255))
    x0, y0, x1, y1 = int(size * 0.08), int(size * 0.14), int(size * 0.92), int(size * 0.58)
    draw.rectangle([x0, y0, x1, y1], fill=(24, 24, 26, 255))
    m = max(3, size // 32)
    draw.rectangle([x0 + m, y0 + m, x1 - m, y1 - m], fill=(242, 198, 26, 255))
    cy = (y0 + y1) // 2
    cw = int(size * 0.22)
    for ox in (int(size * 0.22), int(size * 0.50)):
        draw.polygon([
            (ox, y0 + m * 2), (ox + cw // 2, y0 + m * 2), (ox + cw, cy),
            (ox + cw // 2, y1 - m * 2), (ox, y1 - m * 2), (ox + cw // 2, cy),
        ], fill=(20, 20, 22, 255))
    return img


def make_concrete_barrier_wall(concrete: Image.Image) -> Image.Image:
    """Clean weathered Nürburgring-style concrete racing wall with joints & cap."""
    img = tint_image(concrete, (0.74, 0.76, 0.78))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    # Top bevel cap
    draw.rectangle([0, 0, w, max(4, h // 14)], fill=(198, 200, 198, 255))
    draw.rectangle([0, max(4, h // 14), w, max(6, h // 10)], fill=(96, 100, 104, 255))
    # Subtle lower tire/grime band
    draw.rectangle([0, int(h * 0.76), w, h], fill=(104, 106, 102, 255))
    # Panel seam lines
    for x in (0, w // 2):
        draw.rectangle([x, 0, x + max(1, w // 96), h], fill=(82, 85, 88, 255))
    # Subtle concrete mid-rib
    draw.rectangle([0, int(h * 0.56), w, int(h * 0.60)], fill=(116, 118, 120, 255))
    return img


def make_chevron_arrow_wall(concrete: Image.Image, direction: str = "right") -> Image.Image:
    """Concrete racing wall with bold red-and-white corner chevron arrows."""
    img = make_concrete_barrier_wall(concrete)
    w, h = img.size
    draw = ImageDraw.Draw(img)
    y0, y1 = int(h * 0.16), int(h * 0.68)
    cy = (y0 + y1) // 2
    draw.rectangle([0, y0, w, y1], fill=(244, 244, 240, 255))
    draw.rectangle([0, y0 - max(2, h // 48), w, y0], fill=(32, 34, 38, 255))
    draw.rectangle([0, y1, w, y1 + max(2, h // 48)], fill=(32, 34, 38, 255))
    # Bold red chevrons pointing either right (>>>) or left (<<<)
    n_chev = 2
    span = w // n_chev
    thick = int(span * 0.34)
    tip = int(span * 0.38)
    pad_y = max(3, (y1 - y0) // 10)
    for i in range(n_chev):
        x0 = i * span + span // 6
        if direction == "right":
            pts = [
                (x0, y0 + pad_y),
                (x0 + thick, y0 + pad_y),
                (x0 + thick + tip, cy),
                (x0 + thick, y1 - pad_y),
                (x0, y1 - pad_y),
                (x0 + tip, cy),
            ]
        else:
            xr = x0 + thick + tip
            pts = [
                (xr, y0 + pad_y),
                (xr - thick, y0 + pad_y),
                (xr - thick - tip, cy),
                (xr - thick, y1 - pad_y),
                (xr, y1 - pad_y),
                (xr - tip, cy),
            ]
        draw.polygon(pts, fill=(214, 28, 28, 255))
    return img


def make_metal_fence_wall(grass: Image.Image) -> Image.Image:
    """Opaque fallback metal racing fence + Armco guardrail over grass bank."""
    img = tint_image(grass, (0.58, 0.72, 0.54))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    # Catch-fence diamond wire mesh (upper half)
    step = max(8, w // 12)
    for x in range(-h, w + h, step):
        draw.line([(x, 0), (x + h // 2, h // 2)], fill=(158, 166, 174, 255), width=max(1, w // 128))
        draw.line([(x, h // 2), (x + h // 2, 0)], fill=(142, 150, 158, 255), width=max(1, w // 128))
    # Top rail
    draw.rectangle([0, 0, w, max(3, h // 26)], fill=(182, 190, 198, 255))
    # Vertical steel I-posts
    pw = max(3, w // 32)
    for x in (w // 4, 3 * w // 4):
        draw.rectangle([x - pw, 0, x + pw, h], fill=(118, 126, 134, 255))
    # Lower galvanized Armco double W-beam guardrail
    for ry0, ry1 in ((0.48, 0.62), (0.68, 0.82)):
        ya, yb = int(h * ry0), int(h * ry1)
        draw.rectangle([0, ya, w, yb], fill=(196, 202, 208, 255))
        draw.rectangle([0, (ya + yb) // 2 - 1, w, (ya + yb) // 2 + 1], fill=(128, 136, 144, 255))
        draw.rectangle([0, ya, w, ya + max(1, h // 64)], fill=(228, 232, 236, 255))
    return img


def make_metal_fence_cutout(size: int) -> Image.Image:
    """Cutout metal racing catch-fence + lower guardrail for chunks[5] / 3D overlay."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    # Diamond mesh wires (upper 65%)
    top_h = int(size * 0.66)
    step = max(8, size // 10)
    wire_w = max(2, size // 72)
    for x in range(-size, size * 2, step):
        draw.line([(x, 0), (x + top_h, top_h)], fill=(176, 184, 192, 255), width=wire_w)
        draw.line([(x, top_h), (x + top_h, 0)], fill=(162, 170, 178, 255), width=wire_w)
    # Top and mid horizontal steel rails
    rail_h = max(3, size // 28)
    draw.rectangle([0, 0, size, rail_h], fill=(186, 194, 202, 255))
    draw.rectangle([0, int(size * 0.34), size, int(size * 0.34) + rail_h], fill=(168, 176, 184, 255))
    # Lower Armco W-beam steel guardrail
    ya, yb = int(size * 0.60), int(size * 0.86)
    draw.rectangle([0, ya, size, yb], fill=(196, 202, 208, 255))
    draw.rectangle([0, (ya + yb) // 2 - max(1, size // 64), size, (ya + yb) // 2 + max(1, size // 64)],
                   fill=(118, 126, 134, 255))
    draw.rectangle([0, ya, size, ya + max(2, size // 48)], fill=(230, 234, 238, 255))
    # Steel posts at edges and middle
    pw = max(3, size // 28)
    for x in (0, size // 2, size - pw):
        draw.rectangle([x, 0, x + pw, size], fill=(112, 118, 126, 255))
    return img


def make_shortcut_road(asphalt: Image.Image, side: str) -> Image.Image:
    """Lighter weathered gray tarmac with subtle white dashed edge line."""
    img = tint_image(asphalt, (1.16, 1.15, 1.12))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    lw = max(3, w // 24)
    y0, y1 = h // 10, int(h * 0.82)
    if side == "left":
        draw.rectangle([max(3, w // 18), y0, max(3, w // 18) + lw, y1], fill=(224, 224, 218, 255))
    elif side == "right":
        draw.rectangle([w - max(3, w // 18) - lw, y0, w - max(3, w // 18), y1], fill=(224, 224, 218, 255))
    return img


def make_grandstand_seats(concrete: Image.Image) -> Image.Image:
    """Crisp stadium seating rows (red/light-grey bench tiers + concrete stair aisles)."""
    img = tint_image(concrete, (0.62, 0.64, 0.68))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    rows = 2
    rh = h // rows
    for ry in range(rows):
        y0 = ry * rh
        # Dark riser underside
        draw.rectangle([0, y0, w, y0 + rh // 3], fill=(48, 52, 58, 255))
        # Continuous seating bench band
        bench_col = (188, 36, 36, 255) if ry % 2 == 0 else (216, 218, 214, 255)
        draw.rectangle([0, y0 + rh // 3, w, y0 + int(rh * 0.86)], fill=bench_col)
        # Subtle seat dividers
        seat_w = max(8, w // 14)
        for sx in range(0, w, seat_w):
            draw.line([(sx, y0 + rh // 3), (sx, y0 + int(rh * 0.86))], fill=(62, 42, 42, 255) if ry % 2 == 0 else (112, 116, 120, 255), width=max(1, w // 160))
    # Clean concrete stair aisles
    for ax in (w // 4, 3 * w // 4):
        aw = max(6, w // 22)
        draw.rectangle([ax - aw, 0, ax + aw, h], fill=(166, 168, 164, 255))
        for sy in range(0, h, max(6, h // 12)):
            draw.line([(ax - aw, sy), (ax + aw, sy)], fill=(108, 110, 108, 255), width=1)
    return img


def make_grandstand_wall(concrete: Image.Image) -> Image.Image:
    """Clean stadium concrete parapet/fascia with red/white motorsport stripe."""
    img = tint_image(concrete, (0.78, 0.80, 0.82))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    draw.rectangle([0, int(h * 0.12), w, int(h * 0.28)], fill=(188, 34, 34, 255))
    draw.rectangle([0, int(h * 0.28), w, int(h * 0.36)], fill=(238, 238, 234, 255))
    draw.rectangle([0, int(h * 0.82), w, h], fill=(92, 96, 100, 255))
    for x in (0, w // 2):
        draw.rectangle([x, 0, x + max(1, w // 96), h], fill=(84, 88, 92, 255))
    return img


def make_tunnel_concrete(concrete: Image.Image) -> Image.Image:
    """Ribbed darker poured concrete for the open-bay pillared tunnel."""
    img = tint_image(concrete, (0.58, 0.60, 0.63))
    w, h = img.size
    draw = ImageDraw.Draw(img)
    for y in range(0, h, max(8, h // 6)):
        draw.line([(0, y), (w, y)], fill=(86, 88, 92, 255), width=max(1, h // 128))
    for x in (0, w // 2):
        draw.line([(x, 0), (x, h)], fill=(78, 80, 84, 255), width=max(2, w // 96))
    return img


def make_oak_tree_cutout(size: int, bright: bool = False) -> Image.Image:
    """Organic leafy German oak silhouette (alpha cutout, 1:1 sprite for distant fallback + 3D replacement)."""
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    rng = np.random.default_rng(301 if not bright else 307)
    cx = size // 2
    # Narrower natural oak trunk + subtle root flare + forked boughs
    tw = max(2, int(size * 0.042))
    draw.rectangle([cx - tw, int(size * 0.56), cx + tw, size - 1], fill=(78, 56, 38, 255))
    draw.polygon([(cx - tw, int(size * 0.62)), (cx - int(size * 0.16), int(size * 0.44)),
                  (cx - int(size * 0.13), int(size * 0.42)), (cx, int(size * 0.56))], fill=(72, 52, 34, 255))
    draw.polygon([(cx + tw, int(size * 0.60)), (cx + int(size * 0.17), int(size * 0.43)),
                  (cx + int(size * 0.14), int(size * 0.41)), (cx, int(size * 0.55))], fill=(72, 52, 34, 255))
    # Many small organic overlapping leaf clusters with shaded bottom and sunlit top
    base_rgb = np.array((68, 110, 38) if bright else (44, 80, 30), dtype=np.float32)
    centers = [
        (0.50, 0.24, 0.13), (0.37, 0.29, 0.12), (0.63, 0.29, 0.12),
        (0.26, 0.39, 0.11), (0.74, 0.39, 0.11), (0.40, 0.40, 0.13),
        (0.60, 0.40, 0.13), (0.50, 0.36, 0.14), (0.20, 0.50, 0.09),
        (0.80, 0.50, 0.09), (0.33, 0.51, 0.11), (0.67, 0.51, 0.11),
        (0.50, 0.50, 0.12),
    ]
    for bx, by, br in centers:
        for _ in range(11):
            ox = bx + float(rng.uniform(-br * 0.85, br * 0.85))
            oy = by + float(rng.uniform(-br * 0.72, br * 0.72))
            rx = br * float(rng.uniform(0.32, 0.58)) * size
            ry = br * float(rng.uniform(0.26, 0.50)) * size
            # Higher clusters catch warmer sunlight
            shade = 0.72 + 0.52 * max(0.0, min(1.0, (0.60 - oy) / 0.42)) + float(rng.uniform(-0.14, 0.14))
            col = tuple(int(max(12, min(235, c * shade))) for c in base_rgb) + (255,)
            px, py = ox * size, oy * size
            draw.ellipse([px - rx, py - ry, px + rx, py + ry], fill=col)
    return img


def make_pine_tree_cutout(size: int) -> Image.Image:
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)
    rng = np.random.default_rng(7)
    cx = size // 2
    tw = max(4, int(size * 0.07))
    draw.rectangle([cx - tw, int(size * 0.72), cx + tw, size - 1], fill=(82, 54, 34, 255))
    layers = [
        (0.05, 0.28, 0.14, (38, 92, 46, 255)),
        (0.18, 0.44, 0.24, (32, 82, 40, 255)),
        (0.32, 0.60, 0.34, (28, 74, 36, 255)),
        (0.46, 0.76, 0.42, (24, 66, 33, 255)),
        (0.58, 0.80, 0.36, (30, 76, 38, 255)),
    ]
    for yt, yb, half_w, base_col in layers:
        y0, y1 = int(size * yt), int(size * yb)
        hw = int(size * half_w)
        draw.polygon([
            (cx, y0), (cx + hw, y1), (cx + hw // 2, y1 - int(size * 0.03)),
            (cx, y1), (cx - hw // 2, y1 - int(size * 0.03)), (cx - hw, y1),
        ], fill=base_col)
    arr = np.asarray(img).copy()
    mask = (arr[..., 3] > 128) & (arr[..., 1] > arr[..., 0])
    ys, xs = np.where(mask)
    if len(ys):
        delta = rng.integers(-16, 24, size=len(ys))
        arr[ys, xs, 0] = np.clip(arr[ys, xs, 0].astype(int) + delta // 2, 0, 255)
        arr[ys, xs, 1] = np.clip(arr[ys, xs, 1].astype(int) + delta, 0, 255)
        arr[ys, xs, 2] = np.clip(arr[ys, xs, 2].astype(int) + delta // 3, 0, 255)
    return Image.fromarray(arr, mode="RGBA")


def build_material_library(
    spec_mats: dict,
    used_themes: set[str],
    extra_tex_paths: list[tuple[str, str, bool]],
    size: int,
) -> tuple[list[Image.Image], dict[str, tuple[int, bool]]]:
    """Return (images, mapping) where mapping values are (HORIZON_SLOTS + idx, is_cutout)."""
    asphalt = tint_image(resolve_material_image(spec_mats, "asphalt", size, (76, 78, 82), 1), (0.95, 0.95, 0.98))
    grass = tint_image(resolve_material_image(spec_mats, "grass", size, (68, 108, 52), 2), (0.86, 1.04, 0.78))
    rock = tint_image(resolve_material_image(spec_mats, "rock", size, (108, 104, 96), 3), (0.96, 0.94, 0.90))
    wall = resolve_material_image(spec_mats, "wall", size, (132, 130, 126), 4)
    wood = resolve_material_image(spec_mats, "wood", size, (140, 102, 66), 5)
    concrete = tint_image(resolve_material_image(spec_mats, "concrete", size, (186, 188, 190), 6), (0.88, 0.90, 0.92))

    entries: list[tuple[str, Image.Image, bool]] = [
        ("start_l", make_start_finish_road(asphalt, "left"), False),
        ("start_c", make_start_finish_road(asphalt, None), False),
        ("start_r", make_start_finish_road(asphalt, "right"), False),
        ("wall_marker", make_collision_marker_wall(concrete), False),
        ("banner", make_start_banner(size), False),
        ("pillar", concrete, False),
        ("metal", make_metal_texture(size), False),
        ("lamp_head", Image.new("RGBA", (size, size), (255, 248, 210, 255)), False),
        ("building", make_building_facade(concrete), False),
        ("billboard", make_billboard_face(size), False),
        ("crate", make_hazard_crate(wood), False),
        ("tree", load_tile_image(resolve_repo_path(spec_mats["tree"]), size)
         if spec_mats.get("tree") and resolve_repo_path(spec_mats["tree"]).exists()
         else make_pine_tree_cutout(size), True),
        ("sign", load_tile_image(resolve_repo_path(spec_mats["sign"]), size)
         if spec_mats.get("sign") and resolve_repo_path(spec_mats["sign"]).exists()
         else make_chevron_sign_cutout(size), True),
    ]
    seen = {e[0] for e in entries}

    def add_mat(key: str, img: Image.Image, cutout: bool = False):
        if key not in seen:
            seen.add(key)
            entries.append((key, img, cutout))

    if "alpine" in used_themes or "desert" in used_themes:
        add_mat("road_cl", add_center_dash(asphalt, "left"))
        add_mat("road_cr", add_center_dash(asphalt, "right"))
    if "alpine" in used_themes:
        add_mat("road_l", add_edge_kerb_and_line(asphalt, "left"))
        add_mat("road_r", add_edge_kerb_and_line(asphalt, "right"))
        add_mat("grass", grass)
        add_mat("rock", rock)
        add_mat("wall_guard", make_guardrail_wall(wall))

    if "snow" in used_themes:
        snow = resolve_material_image(spec_mats, "snow", size, (218, 228, 240), 11)
        s_asph = add_snow_dust(asphalt, None, 0.22)
        add_mat("snow_road_l", add_edge_kerb_and_line(add_snow_dust(asphalt, "left", 0.45), "left",
                                                      (64, 128, 208, 255), (242, 246, 252, 255)))
        add_mat("snow_road_cl", add_center_dash(s_asph, "left", (236, 242, 248, 255)))
        add_mat("snow_road_cr", add_center_dash(s_asph, "right", (236, 242, 248, 255)))
        add_mat("snow_road_r", add_edge_kerb_and_line(add_snow_dust(asphalt, "right", 0.45), "right",
                                                      (64, 128, 208, 255), (242, 246, 252, 255)))
        add_mat("snow", snow)
        add_mat("snow_wall", make_guardrail_wall(tint_image(concrete, (0.94, 0.98, 1.06)), (210, 224, 240, 255)))
        add_mat("snow_rock", add_snow_dust(rock, None, 0.58))

    if "dirt" in used_themes or "desert" in used_themes:
        dirt = resolve_material_image(spec_mats, "dirt", size, (156, 122, 82), 12)
        d_rock = resolve_material_image(spec_mats, "desert_rock", size, (162, 118, 78), 13)
        add_mat("dirt", dirt)
        add_mat("desert_rock", d_rock)
        add_mat("desert_wall", make_guardrail_wall(tint_image(d_rock, (1.05, 0.95, 0.85)), (212, 184, 140, 255)))
    if "dirt" in used_themes:
        dirt_road = tint_image(dirt, (0.86, 0.82, 0.78))
        add_mat("dirt_road_l", add_edge_kerb_and_line(dirt_road, "left", (186, 142, 86, 255), (124, 92, 58, 255)))
        add_mat("dirt_road_c", dirt_road)
        add_mat("dirt_road_r", add_edge_kerb_and_line(dirt_road, "right", (186, 142, 86, 255), (124, 92, 58, 255)))
    if "desert" in used_themes:
        warm_a = tint_image(asphalt, (1.06, 0.99, 0.90))
        add_mat("desert_road_l", add_edge_kerb_and_line(warm_a, "left", (214, 134, 42, 255), (242, 234, 212, 255)))
        add_mat("desert_road_r", add_edge_kerb_and_line(warm_a, "right", (214, 134, 42, 255), (242, 234, 212, 255)))

    if "city" in used_themes:
        dark_a = tint_image(asphalt, (0.76, 0.78, 0.84))
        add_mat("city_road_l", add_edge_kerb_and_line(dark_a, "left", (222, 182, 34, 255), (228, 232, 238, 255)))
        add_mat("city_road_cl", add_center_dash(dark_a, "left", (245, 245, 248, 255)))
        add_mat("city_road_cr", add_center_dash(dark_a, "right", (245, 245, 248, 255)))
        add_mat("city_road_r", add_edge_kerb_and_line(dark_a, "right", (222, 182, 34, 255), (228, 232, 238, 255)))
        add_mat("city_verge", tint_image(concrete, (0.74, 0.76, 0.80)))
        add_mat("city_wall", make_guardrail_wall(concrete, (215, 218, 224, 255)))
        add_mat("city_outer", tint_image(concrete, (0.54, 0.56, 0.62)))

    if "raceway" in used_themes:
        race_a = tint_image(resolve_material_image(spec_mats, "asphalt", size, (76, 78, 82), 1), (0.86, 0.87, 0.90))
        race_g = tint_image(resolve_material_image(spec_mats, "grass", size, (62, 108, 48), 2), (0.84, 1.05, 0.76))
        race_g_outer = tint_image(resolve_material_image(spec_mats, "grass", size, (56, 98, 44), 2), (0.76, 0.98, 0.70))
        add_mat("race_road_l", add_edge_kerb_and_line(race_a, "left", (202, 34, 34, 255), (240, 240, 236, 255)))
        add_mat("race_road_cl", add_center_dash(race_a, "left", (215, 216, 212, 255)))
        add_mat("race_road_cr", add_center_dash(race_a, "right", (215, 216, 212, 255)))
        add_mat("race_road_r", add_edge_kerb_and_line(race_a, "right", (202, 34, 34, 255), (240, 240, 236, 255)))
        add_mat("race_grass", race_g)
        add_mat("race_grass_outer", race_g_outer)
        add_mat("wall_concrete", make_concrete_barrier_wall(concrete))
        add_mat("wall_chevron_right", make_chevron_arrow_wall(concrete, "right"))
        add_mat("wall_chevron_left", make_chevron_arrow_wall(concrete, "left"))
        # Real Poly Haven mossy stone-block wall (enhanced via tile-generator).
        ms_p = ASSETS_TEX_DIR / "raceway1_mossy_stone.png"
        add_mat("wall_mossy_stone", load_tile_image(ms_p, size) if ms_p.exists() else make_concrete_barrier_wall(concrete))
        # Real Poly Haven rounded European cobblestones + organic asphalt blend transitions.
        for cp_key in ("cobble_full", *(f"cobble_step_{k:02d}" for k in range(1, 12))):   # tools/make_cobble_steps.py
            cp_p = ASSETS_TEX_DIR / f"raceway1_{cp_key}.png"
            add_mat(cp_key, load_tile_image(cp_p, size) if cp_p.exists() else race_a)
        add_mat("sc_road_l", make_shortcut_road(race_a, "left"))
        add_mat("sc_road_r", make_shortcut_road(race_a, "right"))
        add_mat("tunnel_concrete", make_tunnel_concrete(concrete))
        # Blender-rendered light-blue & white contoured molded plastic stadium bucket seats.
        seat_p = ASSETS_TEX_DIR / "raceway1_seats_blue_white.png"
        if seat_p.exists():
            add_mat("seats_blue_white", load_tile_image(seat_p, size))
        else:
            add_mat("seats_blue_white", make_grandstand_seats(concrete))
        # Matching light-blue & white stadium fascia parapet wall
        gwall = tint_image(concrete, (0.80, 0.82, 0.85))
        gw_d = ImageDraw.Draw(gwall)
        gw_d.rectangle([0, int(size * 0.14), size, int(size * 0.30)], fill=(54, 152, 232, 255))
        gw_d.rectangle([0, int(size * 0.30), size, int(size * 0.40)], fill=(238, 242, 246, 255))
        gw_d.rectangle([0, int(size * 0.82), size, size], fill=(88, 94, 102, 255))
        add_mat("grandstand_wall", gwall)
        # 5 Blender-rendered photorealistic far-LOD woodland tree sprites + treeline strip.
        for sp_name in ("oak_tall", "oak_spread", "birch", "beech", "spruce"):
            sp_p = ASSETS_TEX_DIR / f"raceway1_card_{sp_name}.png"
            if sp_p.exists():
                add_mat(sp_name, load_tile_image(sp_p, size), cutout=True)
            else:
                add_mat(sp_name, make_oak_tree_cutout(size, bright=(sp_name in ("oak_spread", "birch"))), cutout=True)
        fc_p = ASSETS_TEX_DIR / "raceway1_forest_card.png"
        if fc_p.exists():
            add_mat("forest_strip", load_tile_image(fc_p, size), cutout=True)
        else:
            add_mat("forest_strip", make_oak_tree_cutout(size, bright=False), cutout=True)
        # Full-detail CC0 German houses (medieval Fachwerk + modern-traditional):
        # billboard cards replaced by GPU-VBO row meshes within 200 m.
        for hk, fname in (
            ("house_fachwerk_a", "raceway1_card_fachwerk_a.png"),
            ("house_fachwerk_b", "raceway1_card_fachwerk_b.png"),
            ("house_fachwerk_inn", "raceway1_card_fachwerk_inn.png"),
            ("house_german_mod_1", "raceway1_card_german_mod_1.png"),
            ("house_german_mod_2", "raceway1_card_german_mod_2.png"),
            ("house_german_mod_3", "raceway1_card_german_mod_3.png"),
            ("house_german_mod_4", "raceway1_card_german_mod_4.png"),
        ):
            hp = ASSETS_TEX_DIR / fname
            if hp.exists():
                add_mat(hk, load_tile_image(hp, size), cutout=True)

    for key, path_str, cutout in extra_tex_paths:
        if key in seen:
            continue
        p = resolve_repo_path(path_str)
        add_mat(key, load_tile_image(p, size) if p.exists() else make_fallback_noise((168, 160, 148), 24, size, 99), cutout)

    images = [e[1] for e in entries]
    # IMPORTANT: offset every material's QFS index past HOR1..HOR8 (slots 0..7).
    mapping = {name: (HORIZON_SLOTS + idx, cutout) for idx, (name, _, cutout) in enumerate(entries)}
    return images, mapping


# ---------------------------------------------------------------------------
# Closed 3D Catmull-Rom spline + jumps + arc-length resampling + frames
# ---------------------------------------------------------------------------

def catmull_rom(p0, p1, p2, p3, t):
    t2 = t * t
    t3 = t2 * t
    return 0.5 * (
        (2.0 * p1)
        + (-p0 + p2) * t
        + (2.0 * p0 - 5.0 * p1 + 4.0 * p2 - p3) * t2
        + (-p0 + 3.0 * p1 - 3.0 * p2 + p3) * t3
    )


def sample_closed_spline(
    control_points: list[dict],
    blocks: int,
    jumps: list[dict] | None = None,
    paint: list[dict] | None = None,
    sculpt: list[dict] | None = None,
    shortcuts: list[dict] | None = None,
) -> list[dict]:
    n_cp = len(control_points)
    if n_cp < 4:
        raise ValueError("Track needs at least 4 control points")

    keys = ("x", "z", "y", "bank_deg", "road_half", "verge_left", "verge_right", "wall_height")
    defaults = {
        "y": 0.0, "bank_deg": 0.0, "road_half": 9.0,
        "verge_left": 3.5, "verge_right": 3.5, "wall_height": 2.4,
    }
    cps = []
    for cp in control_points:
        row = {k: float(cp.get(k, defaults.get(k, 0.0))) for k in keys}
        row["marker"] = bool(cp.get("marker", False))
        theme = str(cp.get("theme", "alpine")).strip().lower()
        row["theme"] = theme if theme in THEMES else "alpine"
        style = str(cp.get("style", "canyon")).strip().lower()
        row["style"] = style if style in CROSS_STYLES else "canyon"
        cps.append(row)

    sub = 64
    dense = []
    for i in range(n_cp):
        c0, c1, c2, c3 = cps[(i - 1) % n_cp], cps[i], cps[(i + 1) % n_cp], cps[(i + 2) % n_cp]
        for j in range(sub):
            t = j / sub
            sample = {k: catmull_rom(c0[k], c1[k], c2[k], c3[k], t) for k in keys}
            sample["marker"] = c1["marker"] if t < 0.5 else c2["marker"]
            sample["theme"] = c1["theme"] if t < 0.5 else c2["theme"]
            sample["style"] = c1["style"] if t < 0.5 else c2["style"]
            dense.append(sample)

    arc = [0.0]
    for i in range(len(dense)):
        a, b = dense[i], dense[(i + 1) % len(dense)]
        arc.append(arc[-1] + math.sqrt((b["x"] - a["x"]) ** 2 + (b["y"] - a["y"]) ** 2 + (b["z"] - a["z"]) ** 2))
    total_len = arc[-1]

    n_slices = blocks * SLICES_PER_BLOCK
    slices = []
    di = 0
    for s in range(n_slices):
        target = (s / n_slices) * total_len
        while di + 1 < len(dense) and arc[di + 1] < target:
            di += 1
        s0, s1 = dense[di], dense[(di + 1) % len(dense)]
        f = max(0.0, min(1.0, (target - arc[di]) / max(1e-8, arc[di + 1] - arc[di])))
        rec = {k: s0[k] + (s1[k] - s0[k]) * f for k in keys}
        rec["marker_hint"] = s0["marker"] or s1["marker"]
        rec["theme"] = s0["theme"] if f < 0.5 else s1["theme"]
        rec["style"] = s0["style"] if f < 0.5 else s1["style"]
        rec["arc"] = target
        rec["total_len"] = total_len
        rec["spacing"] = total_len / n_slices
        rec["jump_marker"] = False
        rec["marker_override"] = None
        rec["road_tex"] = None
        rec["verge_tex"] = None
        rec["wall_tex"] = None
        rec["outer_tex"] = None
        rec["surface_preset"] = None
        rec["shortcut"] = None
        slices.append(rec)

    # Apply slice-level paint strokes (theme, style, marker, or custom PNG textures).
    for stroke in (paint or []):
        s0 = int(stroke.get("start", 0)) % n_slices
        s1 = int(stroke.get("end", s0)) % n_slices
        if s0 <= s1:
            indices = range(s0, s1 + 1)
        else:
            indices = list(range(s0, n_slices)) + list(range(0, s1 + 1))
        for idx in indices:
            sl = slices[idx]
            if stroke.get("theme") in THEMES:
                sl["theme"] = str(stroke["theme"]).strip().lower()
            if stroke.get("style") in CROSS_STYLES:
                sl["style"] = str(stroke["style"]).strip().lower()
            if "marker" in stroke and stroke["marker"] is not None:
                sl["marker_override"] = bool(stroke["marker"])
            if "surface_preset" in stroke:
                sl["surface_preset"] = str(stroke["surface_preset"]).strip().lower() or None
            for tkey in ("road_tex", "verge_tex", "wall_tex", "outer_tex"):
                if tkey in stroke:
                    sl[tkey] = str(stroke[tkey]).strip() or None

    # Apply slice-level sculpt deltas (elevation, banking, road width, wall height).
    for sc in (sculpt or []):
        idx = int(sc.get("s", 0)) % n_slices
        sl = slices[idx]
        if "dy" in sc:
            sl["y"] += float(sc["dy"])
        if "dbank" in sc:
            sl["bank_deg"] = max(-22.0, min(22.0, sl["bank_deg"] + float(sc["dbank"])))
        if "droad" in sc:
            sl["road_half"] = max(5.0, min(16.0, sl["road_half"] + float(sc["droad"])))
        if "dwall" in sc:
            sl["wall_height"] = max(1.1, min(6.0, sl["wall_height"] + float(sc["dwall"])))

    # Apply shaped jump ramps BEFORE computing normals/forwards/curvature.
    for jmp in (jumps or []):
        j_start = int(jmp.get("slice", 0)) % n_slices
        j_len = max(6, int(jmp.get("length", 16)))
        j_height = float(jmp.get("height", 4.0))
        ratio = max(0.25, min(0.85, float(jmp.get("launch_ratio", 0.65))))
        j_mark = bool(jmp.get("marker", True))
        for k in range(j_len + 1):
            u = k / j_len
            dy = (j_height * (math.sin(0.5 * math.pi * (u / ratio)) ** 2)
                  if u <= ratio
                  else j_height * (math.cos(0.5 * math.pi * ((u - ratio) / (1.0 - ratio))) ** 2))
            idx = (j_start + k) % n_slices
            slices[idx]["y"] += dy
            if j_mark:
                slices[idx]["jump_marker"] = True

    for s in range(n_slices):
        pm, pp = slices[(s - 1) % n_slices], slices[(s + 1) % n_slices]
        fwd = v_norm(v_sub((pp["x"], pp["y"], pp["z"]), (pm["x"], pm["y"], pm["z"])), (0.0, 0.0, 1.0))
        flat_right = v_norm(v_cross((0.0, 1.0, 0.0), fwd), (1.0, 0.0, 0.0))
        up0 = v_norm(v_cross(fwd, flat_right), (0.0, 1.0, 0.0))
        bank = math.radians(slices[s]["bank_deg"])
        cb, sb = math.cos(bank), math.sin(bank)
        right = v_norm((cb * flat_right[0] + sb * up0[0], cb * flat_right[1] + sb * up0[1], cb * flat_right[2] + sb * up0[2]), flat_right)
        normal = v_norm((-sb * flat_right[0] + cb * up0[0], -sb * flat_right[1] + cb * up0[1], -sb * flat_right[2] + cb * up0[2]), up0)

        road_half = max(5.0, slices[s]["road_half"])
        left_wall = road_half + max(1.0, slices[s]["verge_left"])
        right_wall = road_half + max(1.0, slices[s]["verge_right"])
        style = slices[s]["style"]
        wh = slices[s]["wall_height"]
        if style == "vista":
            wh = min(wh, 1.25)
        elif style == "bridge":
            wh = min(wh, 1.35)
        elif style == "flat_concrete":
            wh = max(1.5, min(wh, 1.85))
        elif style == "canyon_fence":
            wh = max(1.5, min(wh, 1.85))
        elif style == "canyon_stone":
            wh = max(1.55, min(wh, 1.95))
        elif style == "tunnel":
            wh = max(1.3, min(wh, 1.55))
        elif style == "grandstand":
            wh = max(1.4, min(wh, 1.65))

        slices[s]["pos"] = (slices[s]["x"], slices[s]["y"], slices[s]["z"])
        slices[s]["forward"] = fwd
        slices[s]["right"] = right
        slices[s]["normal"] = normal
        slices[s]["road_half"] = road_half
        slices[s]["left_wall"] = left_wall
        slices[s]["right_wall"] = right_wall
        slices[s]["wall_height"] = max(1.1, wh)

    for s in range(n_slices):
        f0 = slices[(s - 2) % n_slices]["forward"]
        f1 = slices[(s + 2) % n_slices]["forward"]
        a0, a1 = math.atan2(f0[0], f0[2]), math.atan2(f1[0], f1[2])
        da = (a1 - a0 + math.pi) % (2.0 * math.pi) - math.pi
        curv = da / max(4.0 * slices[s]["spacing"], 1e-6)
        slices[s]["curvature"] = curv
        mo = slices[s].get("marker_override")
        if mo is not None:
            slices[s]["marker_left"] = bool(mo)
            slices[s]["marker_right"] = bool(mo)
        else:
            slices[s]["marker_left"] = slices[s]["marker_hint"] or slices[s]["jump_marker"] or curv > 0.008
            slices[s]["marker_right"] = slices[s]["marker_hint"] or slices[s]["jump_marker"] or curv < -0.008

        # Clamp inner terrain skirt width so tight curves never fold over themselves.
        is_rw = slices[s].get("theme") == "raceway"
        base_skirt = 56.0 if is_rw else 35.0
        skirt_l = skirt_r = base_skirt
        if abs(curv) > 1e-4:
            rad = 1.0 / abs(curv)
            if curv > 0:  # turning right -> right side is inside
                skirt_r = min(base_skirt, max(6.0, 0.78 * rad - slices[s]["right_wall"]))
            else:         # turning left -> left side is inside
                skirt_l = min(base_skirt, max(6.0, 0.78 * rad - slices[s]["left_wall"]))
        slices[s]["skirt_left"] = skirt_l
        slices[s]["skirt_right"] = skirt_r

    # Smooth longitudinal rounded hill heights (zero sharp terrain wedges across transitions!).
    raw_hl, raw_hr = [], []
    for s in range(n_slices):
        sl = slices[s]
        st = sl.get("style", "canyon")
        arc_s = sl["arc"]
        roll_l = 3.2 * math.sin(arc_s / 145.0 + 0.4) + 1.8 * math.cos(arc_s / 82.0)
        roll_r = 3.2 * math.cos(arc_s / 138.0 + 0.9) + 1.8 * math.sin(arc_s / 79.0)
        if st in ("canyon_stone", "canyon_fence"):
            hl, hr = 11.5 + max(-1.5, roll_l), 11.5 + max(-1.5, roll_r)
        elif st == "tunnel":
            hl, hr = 5.5 + 0.5 * roll_l, 5.5 + 0.5 * roll_r
        elif st == "grandstand":
            hl, hr = 0.0, 0.0
        elif st == "flat_concrete":
            hl, hr = 3.6 + 0.65 * max(-2.0, roll_l), 3.6 + 0.65 * max(-2.0, roll_r)
        else:
            hl, hr = 2.5, 2.5
        raw_hl.append(hl)
        raw_hr.append(hr)
    # Gaussian-like circular smoothing kernel (±14 slices ~ 90 m)
    win = 14
    weights = [math.exp(-0.5 * (k / 6.5) ** 2) for k in range(-win, win + 1)]
    w_sum = sum(weights)
    for s in range(n_slices):
        sl_h = sum(weights[k + win] * raw_hl[(s + k) % n_slices] for k in range(-win, win + 1)) / w_sum
        sr_h = sum(weights[k + win] * raw_hr[(s + k) % n_slices] for k in range(-win, win + 1)) / w_sum
        # Keep grandstand apron flat right next to track (let smooth ramp fade in outside)
        if slices[s].get("style") == "grandstand":
            sl_h *= 0.25
            sr_h *= 0.25
        slices[s]["hill_h_left"] = max(0.0, sl_h)
        slices[s]["hill_h_right"] = max(0.0, sr_h)

    # Apply drivable left-side gray shortcut metadata (expanded 18-col cross-section per block).
    for sc in (shortcuts or []):
        sb = max(0, int(sc.get("start_block", 0)))
        eb = min(blocks - 1, int(sc.get("end_block", sb)))
        if eb < sb:
            continue
        s_start = sb * SLICES_PER_BLOCK
        s_end = (eb + 1) * SLICES_PER_BLOCK  # exclusive upper boundary (last vertex row is s_end)
        total_sc = max(1, s_end - s_start)
        max_div = float(sc.get("max_div", sc.get("max_offset", 34.0)))
        sc_road_half = float(sc.get("road_half", 6.5))
        sc_verge = float(sc.get("verge", 2.0))
        mouth = max(2, int(sc.get("mouth_slices", 5)))
        for s_idx in range(s_start, s_end):
            k = s_idx - s_start
            u = k / total_sc
            u_next = (k + 1) / total_sc
            # Smooth plateau curve: opens quickly, holds wide middle, closes cleanly at u=0 and u=1.
            def _sc_params(ut, kk):
                s_val = max(0.0, math.sin(math.pi * ut))
                div_w = max_div * (s_val ** 1.05)
                sc_open = min(1.0, kk / max(1, mouth), (total_sc - kk) / max(1, mouth))
                # Divider rises only past the entry/exit mouths where it is wide enough.
                if kk <= mouth or (total_sc - kk) <= mouth or div_w < 2.5:
                    div_h = 0.0
                    is_mouth = True
                else:
                    ramp_m = min(1.0, (kk - mouth) / 3.0, (total_sc - kk - mouth) / 3.0)
                    div_h = 1.65 * ramp_m
                    is_mouth = (div_h < 0.2)
                return div_w, sc_open, div_h, is_mouth
            div_w, sc_open, div_h, is_mouth = _sc_params(u, k)
            slices[s_idx]["shortcut"] = {
                "block_range": (sb, eb),
                "div_w": div_w,
                "sc_open": sc_open,
                "div_h": div_h,
                "is_mouth": is_mouth,
                "road_half": sc_road_half,
                "verge": sc_verge,
                "s_start": s_start,
                "s_end": s_end,
                "mouth": mouth,
                "max_div": max_div,
            }
            # Ensure outer wall skirt clearance on left accommodates shortcut
            sc_total_l = div_w + 2.0 * (sc_road_half + sc_verge) * sc_open
            slices[s_idx]["sc_total_left"] = sc_total_l
            # Raise slight elevation continuity? Already shares main sl["pos"][1]

    return slices


def skirt_height_delta(style: str, wall_h: float) -> float:
    if style == "vista":
        return -8.0
    if style == "bridge":
        return -12.0
    if style == "flat_concrete":
        return wall_h + 0.6
    if style == "canyon_fence":
        return wall_h + 8.5
    if style == "canyon_stone":
        return wall_h + 9.5
    if style == "tunnel":
        return wall_h + 3.2
    if style == "grandstand":
        return 0.0
    return wall_h + 2.5


def _sc_params_at_row(sc_info: dict, s_idx_exact: int) -> tuple[float, float, float, bool]:
    s_start, s_end = sc_info["s_start"], sc_info["s_end"]
    total_sc = max(1, s_end - s_start)
    kk = max(0, min(total_sc, s_idx_exact - s_start))
    ut = kk / total_sc
    max_div = sc_info["max_div"]
    mouth = sc_info["mouth"]
    s_val = max(0.0, math.sin(math.pi * ut))
    div_w = max_div * (s_val ** 1.05)
    sc_open = min(1.0, kk / max(1, mouth), (total_sc - kk) / max(1, mouth))
    if kk <= mouth or (total_sc - kk) <= mouth or div_w < 2.5:
        div_h = 0.0
        is_mouth = True
    else:
        ramp_m = min(1.0, (kk - mouth) / 3.0, (total_sc - kk - mouth) / 3.0)
        div_h = 1.65 * ramp_m
        is_mouth = (div_h < 0.2)
    return div_w, sc_open, div_h, is_mouth


def hill_height_at(sl: dict, sign: float, extra_m: float) -> float:
    """Exact height above road level on the 3-segment rounded rolling hill profile."""
    wh = sl["wall_height"]
    if sl.get("theme") != "raceway":
        skirt_w = sl.get("skirt_left" if sign < 0 else "skirt_right", 35.0)
        oy = skirt_height_delta(sl.get("style", "canyon"), wh)
        t = max(0.0, min(1.0, extra_m / max(1.0, skirt_w)))
        return wh + (oy - wh) * t
    skirt_w = sl.get("skirt_left" if sign < 0 else "skirt_right", 56.0)
    H = sl.get("hill_h_left" if sign < 0 else "hill_h_right", 6.0)
    u = max(0.0, min(1.0, extra_m / max(1.0, skirt_w)))
    # Piecewise linear through the exact vertices: (0,0), (0.28,0.50), (0.62,0.96), (1.0,0.72)
    pts = ((0.0, 0.0), (0.28, 0.50), (0.62, 0.96), (1.0, 0.72))
    for i in range(len(pts) - 1):
        u0, f0 = pts[i]
        u1, f1 = pts[i + 1]
        if u <= u1:
            t = (u - u0) / max(1e-6, u1 - u0)
            return wh + H * (f0 + (f1 - f0) * t)
    return wh + H * 0.72


def cross_section_points(sl: dict, sc_row_override: tuple[dict, int] | None = None,
                         hill_mode: bool = False) -> list[tuple[float, float, float]]:
    p, r, n = sl["pos"], sl["right"], sl["normal"]
    rh, lw, rw, wh = sl["road_half"], sl["left_wall"], sl["right_wall"], sl["wall_height"]
    skirt_l, skirt_r = sl.get("skirt_left", 35.0), sl.get("skirt_right", 35.0)
    style = sl.get("style", "canyon")
    outer_y = skirt_height_delta(style, wh)
    wall_out = 0.18

    if hill_mode:
        hl = sl.get("hill_h_left", 6.0)
        hr = sl.get("hill_h_right", 6.0)
        def _left_hill(edge_x):
            return [
                (edge_x - wall_out - skirt_l,        wh + hl * 0.72),
                (edge_x - wall_out - skirt_l * 0.62, wh + hl * 0.96),
                (edge_x - wall_out - skirt_l * 0.28, wh + hl * 0.50),
                (edge_x - wall_out,                  wh),
            ]
        def _right_hill(edge_x):
            return [
                (edge_x + wall_out,                  wh),
                (edge_x + wall_out + skirt_r * 0.28, wh + hr * 0.50),
                (edge_x + wall_out + skirt_r * 0.62, wh + hr * 0.96),
                (edge_x + wall_out + skirt_r,        wh + hr * 0.72),
            ]
        if sc_row_override is not None:
            sc_info, s_exact = sc_row_override
            div_w, sc_open, div_h, _ = _sc_params_at_row(sc_info, s_exact)
            sc_w = 2.0 * sc_info["road_half"] * sc_open
            sc_v = sc_info["verge"] * sc_open
            div_cap = min(0.15, div_w * 0.2) if div_h > 0.0 else 0.0
            sc_r_edge = -lw - div_w
            sc_l_edge = sc_r_edge - 2.0 * sc_v - sc_w
            profile = (
                _left_hill(sc_l_edge)
                + [
                    (sc_l_edge, 0.0),
                    (sc_l_edge + sc_v, 0.0),
                    (sc_l_edge + sc_v + sc_w * 0.5, 0.0),
                    (sc_r_edge - sc_v, 0.0),
                    (sc_r_edge, 0.0),
                    (sc_r_edge + div_cap, div_h),
                    (-lw - div_cap, div_h),
                    (-lw, 0.0),
                    (-rh, 0.0),
                    (-rh * 0.5, 0.0),
                    (0.0, 0.0),
                    (rh * 0.5, 0.0),
                    (rh, 0.0),
                    (rw, 0.0),
                ]
                + _right_hill(rw)
            )
        else:
            profile = (
                _left_hill(-lw)
                + [
                    (-lw, 0.0),
                    (-rh, 0.0),
                    (-rh * 0.5, 0.0),
                    (0.0, 0.0),
                    (rh * 0.5, 0.0),
                    (rh, 0.0),
                    (rw, 0.0),
                ]
                + _right_hill(rw)
            )
        return [
            (p[0] + lat * r[0] + h * n[0], p[1] + lat * r[1] + h * n[1], p[2] + lat * r[2] + h * n[2])
            for lat, h in profile
        ]

    wall_out = 2.0 if style == "canyon_fence" else 0.15
    if sc_row_override is not None:
        sc_info, s_exact = sc_row_override
        div_w, sc_open, div_h, _ = _sc_params_at_row(sc_info, s_exact)
        sc_w = 2.0 * sc_info["road_half"] * sc_open
        sc_v = sc_info["verge"] * sc_open
        div_cap = min(0.15, div_w * 0.2) if div_h > 0.0 else 0.0
        sc_r_edge = -lw - div_w
        sc_l_edge = sc_r_edge - 2.0 * sc_v - sc_w
        profile = [
            (sc_l_edge - skirt_l, outer_y),
            (sc_l_edge - wall_out, wh),
            (sc_l_edge, 0.0),
            (sc_l_edge + sc_v, 0.0),
            (sc_l_edge + sc_v + sc_w * 0.5, 0.0),
            (sc_r_edge - sc_v, 0.0),
            (sc_r_edge, 0.0),
            (sc_r_edge + div_cap, div_h),
            (-lw - div_cap, div_h),
            (-lw, 0.0),
            (-rh, 0.0),
            (-rh * 0.5, 0.0),
            (0.0, 0.0),
            (rh * 0.5, 0.0),
            (rh, 0.0),
            (rw, 0.0),
            (rw + wall_out, wh),
            (rw + skirt_r, outer_y),
        ]
    else:
        profile = [
            (-lw - skirt_l, outer_y),
            (-lw - wall_out, wh),
            (-lw, 0.0),
            (-rh, 0.0),
            (-rh * 0.5, 0.0),
            (0.0, 0.0),
            (rh * 0.5, 0.0),
            (rh, 0.0),
            (rw, 0.0),
            (rw + wall_out, wh),
            (rw + skirt_r, outer_y),
        ]
    return [
        (p[0] + lat * r[0] + h * n[0], p[1] + lat * r[1] + h * n[1], p[2] + lat * r[2] + h * n[2])
        for lat, h in profile
    ]


# ---------------------------------------------------------------------------
# FRD texture-block table (with 2048-entry safety guard)
# ---------------------------------------------------------------------------

class TexBlockTable:
    def __init__(self, mat_map: dict[str, tuple[int, bool]], base_side: int = COL_TEX_SIZE):
        self.mat_map = mat_map
        self.base_side = base_side
        self.blocks: list[bytes] = []
        self.cache: dict[tuple, int] = {}

    def get(self, name: str, uvs=None, flags: int | None = None, quant: int = 0) -> int:
        qfs_idx, is_cutout = self.mat_map[name]
        if flags is None:
            flags = 0x04 if is_cutout else 0x00
        if uvs is None:
            uvs = (0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0)
        if quant > 0:
            uvs = tuple(round(float(x) * quant) / quant for x in uvs)
        else:
            uvs = tuple(round(float(x), 4) for x in uvs)
        key = (qfs_idx, flags, uvs)
        if key in self.cache:
            return self.cache[key]
        if len(self.blocks) >= MAX_TEXBLOCKS:
            for (k_qfs, k_flg, _), k_idx in self.cache.items():
                if k_qfs == qfs_idx and k_flg == flags:
                    return k_idx
            return 0
        # Offset +44 (0x2c) MUST be 0 so native_loading.cpp resolves qfs_idx inside trNN0.qfs.
        tb = struct.pack(
            "<HH4s8f5BH",
            self.base_side, self.base_side,
            b"\x00\x00\x00\x00",
            *uvs,
            flags, 0, 0, 0, 0,
            qfs_idx,
        )
        idx = len(self.blocks)
        self.blocks.append(tb)
        self.cache[key] = idx
        return idx


# ---------------------------------------------------------------------------
# 3D Baked Object Builders (with sub_41b640 corner-order fix: p1, p0, p3, p2)
# ---------------------------------------------------------------------------

def pack_obj_poly(v0: int, v1: int, v2: int, v3: int, tex_id: int, double_sided: bool = False) -> bytes:
    """Pack an FRD object polygon so sub_41b640 reconstructs (v0, v1, v2, v3) cleanly.

    src/nfs3hp/native_vertices.cpp:5056-5059 reads object corners as (p1, p0, p3, p2).
    """
    poly_flags = 0x10 if double_sided else 0x00
    return struct.pack("<4HHBBH", v1, v0, v3, v2, tex_id, 0, poly_flags, 0)


def _obj_quad(verts, polys, p0, p1, p2, p3, tex_id, double_sided: bool = False):
    base = len(verts)
    verts.extend([p0, p1, p2, p3])
    polys.append(pack_obj_poly(base, base + 1, base + 2, base + 3, tex_id, double_sided))


def _box_mesh(cx, cy, cz, sx, sy, sz, right, up, fwd, tex_id):
    hx, hz = sx * 0.5, sz * 0.5

    def pt(lx, ly, lz):
        return (
            cx + lx * right[0] + ly * up[0] + lz * fwd[0],
            cy + lx * right[1] + ly * up[1] + lz * fwd[1],
            cz + lx * right[2] + ly * up[2] + lz * fwd[2],
        )

    c000, c100 = pt(-hx, 0.0, -hz), pt(+hx, 0.0, -hz)
    c101, c001 = pt(+hx, 0.0, +hz), pt(-hx, 0.0, +hz)
    c010, c110 = pt(-hx, sy, -hz), pt(+hx, sy, -hz)
    c111, c011 = pt(+hx, sy, +hz), pt(-hx, sy, +hz)

    verts, polys = [], []
    # Outward-facing CW winding when viewed from outside (left-handed Y-up: +Y up, +Z fwd, +X right).
    for a, b, c, d in (
        (c010, c110, c100, c000),  # back (-Z)
        (c111, c011, c001, c101),  # front (+Z)
        (c011, c010, c000, c001),  # left (-X)
        (c110, c111, c101, c100),  # right (+X)
        (c011, c111, c110, c010),  # top (+Y)
        (c000, c100, c101, c001),  # bottom (-Y)
    ):
        _obj_quad(verts, polys, a, b, c, d, tex_id)
    return verts, polys


def _append_submesh(v_all, p_all, vv, pp):
    off = len(v_all)
    v_all.extend(vv)
    for poly in pp:
        a, b, c, d, t, f0, f1, an = struct.unpack("<4HHBBH", poly)
        p_all.append(struct.pack("<4HHBBH", a + off, b + off, c + off, d + off, t, f0, f1, an))


def _rotate_local_vec(x, y, z, right, up, fwd):
    return (
        x * right[0] + y * up[0] + z * fwd[0],
        x * right[1] + y * up[1] + z * fwd[1],
        x * right[2] + y * up[2] + z * fwd[2],
    )


def _uv_quant_for_tris(tri_count: int) -> int:
    if tri_count > 600:
        return 8
    if tri_count > 120:
        return 16
    return 32


def load_nfs3_mesh(path: Path, scale: float, right, up, fwd, tex_table: TexBlockTable, tex_key: str,
                   cutout: bool = False, double_sided: bool = False, uv_quant: int | None = None):
    raw_v, raw_t = [], []
    lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    if not lines or lines[0].split()[:2] != ["nfs3-model", "1"]:
        raise ValueError(f"{path}: not an nfs3-model 1 .mesh file")
    for line in lines[1:]:
        w = line.split()
        if not w:
            continue
        if w[0] == "v" and len(w) >= 7:
            raw_v.append((float(w[1]) * scale, float(w[2]) * scale, float(w[3]) * scale,
                          float(w[4]), float(w[5]), float(w[6])))
        elif w[0] == "t" and len(w) >= 5:
            raw_t.append((int(w[1]), int(w[2]), int(w[3]), int(w[4])))

    lod0 = [t for t in raw_t if t[3] == 0]
    tris = lod0 if lod0 else raw_t
    if not tris:
        return [], [], []

    quant = _uv_quant_for_tris(len(tris)) if uv_quant is None else int(uv_quant)
    flags = 0x04 if cutout else 0x00

    used_map: dict[int, int] = {}
    verts, shades, polys = [], [], []

    def emit_vert(idx: int) -> int:
        if idx in used_map:
            return used_map[idx]
        x, y, z, _, _, sh = raw_v[idx]
        verts.append(_rotate_local_vec(x, y, z, right, up, fwd))
        lum = clamp_int(sh * 235.0, 95, 250)
        shades.append((lum, lum, lum, 255))
        ni = len(verts) - 1
        used_map[idx] = ni
        return ni

    for a, b, c, _ in tris:
        if max(a, b, c) >= len(raw_v):
            continue
        va, vb, vc = emit_vert(a), emit_vert(b), emit_vert(c)
        ua, va_t = raw_v[a][3], raw_v[a][4]
        ub, vb_t = raw_v[b][3], raw_v[b][4]
        uc, vc_t = raw_v[c][3], raw_v[c][4]
        tex_id = tex_table.get(tex_key, uvs=(ua, va_t, ub, vb_t, uc, vc_t, uc, vc_t), flags=flags, quant=quant)
        # sub_41b640 reads (p1, p0, p3, p2) -> reconstructs (va, vb, vc, vc) with matching UVs.
        polys.append(pack_obj_poly(va, vb, vc, vc, tex_id, double_sided=double_sided))

    return verts, shades, polys


def load_obj_mesh(path: Path, scale: float, right, up, fwd, tex_table: TexBlockTable, tex_key: str,
                  cutout: bool = False, double_sided: bool = False):
    raw_v, raw_vt, faces = [], [], []
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        parts = line.strip().split()
        if not parts:
            continue
        if parts[0] == "v" and len(parts) >= 4:
            raw_v.append(_rotate_local_vec(float(parts[1]) * scale, float(parts[2]) * scale,
                                           float(parts[3]) * scale, right, up, fwd))
        elif parts[0] == "vt" and len(parts) >= 3:
            raw_vt.append((float(parts[1]), 1.0 - float(parts[2])))
        elif parts[0] == "f" and len(parts) >= 4:
            corners = []
            for tok in parts[1:]:
                sp = tok.split("/")
                vi = int(sp[0])
                vi = vi - 1 if vi > 0 else len(raw_v) + vi
                ti = None
                if len(sp) >= 2 and sp[1]:
                    ti = int(sp[1])
                    ti = ti - 1 if ti > 0 else len(raw_vt) + ti
                corners.append((vi, ti))
            if len(corners) == 4:
                faces.append(corners)
            else:
                for k in range(1, len(corners) - 1):
                    faces.append([corners[0], corners[k], corners[k + 1], corners[k + 1]])

    quant = _uv_quant_for_tris(len(faces))
    flags = 0x04 if cutout else 0x00
    shades = [(225, 225, 225, 255) for _ in raw_v]
    polys = []
    for fc in faces:
        idxs = [c[0] for c in fc]
        uvs = []
        for _, ti in fc:
            uvs.extend(raw_vt[ti] if (ti is not None and 0 <= ti < len(raw_vt)) else (0.0, 0.0))
        tex_id = tex_table.get(tex_key, uvs=tuple(uvs), flags=flags, quant=quant)
        polys.append(pack_obj_poly(idxs[0], idxs[1], idxs[2], idxs[3], tex_id, double_sided=double_sided))
    return raw_v, shades, polys


def _prop_tex_key(path_str: str) -> str:
    return f"prop_{hashlib.sha1(path_str.encode('utf-8')).hexdigest()[:8]}"


def _paint_tex_key(path_str: str) -> str:
    return f"paint_{hashlib.sha1(path_str.encode('utf-8')).hexdigest()[:8]}"


def collect_painted_textures(slices: list[dict]) -> list[tuple[str, str, bool]]:
    found = {}
    for sl in slices:
        for tkey in ("road_tex", "verge_tex", "wall_tex", "outer_tex"):
            p = sl.get(tkey)
            if p:
                key = _paint_tex_key(p)
                if key not in found:
                    found[key] = (key, p, False)
    return list(found.values())


def collect_custom_prop_textures(objects_spec: list[dict]) -> list[tuple[str, str, bool]]:
    found = {}
    for obj in objects_spec:
        t = str(obj.get("type", "")).lower()
        tex_path = None
        cutout = bool(obj.get("cutout", False))
        if t in BUILTIN_MODELS:
            meta = BUILTIN_MODELS[t]
            tex_path = obj.get("texture") or meta["texture"]
            cutout = bool(obj.get("cutout", meta["cutout"]))
        elif t in ("mesh", "obj") and obj.get("texture"):
            tex_path = obj["texture"]
        if tex_path:
            key = _prop_tex_key(tex_path)
            if key not in found:
                found[key] = (key, tex_path, cutout)
    return list(found.values())


def build_object_geometry(obj_spec: dict, sl: dict, tex_table: TexBlockTable,
                          slices: list[dict] | None = None, sl_idx: int = 0):
    kind_name = str(obj_spec.get("type", "crate")).lower()
    across = float(obj_spec.get("across", 0.0))
    up_off = float(obj_spec.get("up", 0.0))
    default_scale = BUILTIN_MODELS[kind_name]["default_scale"] if kind_name in BUILTIN_MODELS else 1.0
    scale = float(obj_spec.get("scale", default_scale))
    yaw_deg = float(obj_spec.get("yaw", 0.0))

    p, r, n, f = sl["pos"], sl["right"], sl["normal"], sl["forward"]
    ox = p[0] + across * r[0] + up_off * n[0]
    oy = p[1] + across * r[1] + up_off * n[1]
    oz = p[2] + across * r[2] + up_off * n[2]

    # Optional vertical altitude along world +Y (supports aerial props like zeppelins).
    alt_mode = str(obj_spec.get("alt_mode", "rel")).strip().lower()
    if "altitude" in obj_spec and obj_spec["altitude"] is not None:
        alt_val = float(obj_spec["altitude"])
        if alt_mode == "abs":
            oy = alt_val
        else:
            oy += alt_val

    yaw = math.radians(yaw_deg)
    cy, sy = math.cos(yaw), math.sin(yaw)
    oright = v_norm((r[0] * cy + f[0] * sy, 0.0, r[2] * cy + f[2] * sy), r)
    ofwd = v_norm((-r[0] * sy + f[0] * cy, 0.0, -r[2] * sy + f[2] * cy), f)
    oup = (0.0, 1.0, 0.0)

    verts, shades, polys = [], [], []
    xobj_kind, b16 = 1, 4
    uv_upright = (0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0)

    if kind_name == "tree":
        # 1:1 natural pine aspect ratio (matches make_pine_tree_cutout), double-sided flag 0x10.
        tex_id = tex_table.get("tree", uvs=uv_upright, flags=0x04)
        hw, ht = 4.4 * scale, 8.8 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, -hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, -hw, oright, oup, ofwd),
        ]
        polys = [
            pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True),
            pack_obj_poly(4, 5, 6, 7, tex_id, double_sided=True),
        ]
        xobj_kind, b16 = 1, 9
    elif kind_name in ("oak_tall", "oak_spread", "birch", "beech", "spruce"):
        # 5 varied Blender Sapling woodland species (crossed centre cards, replaced by 3D meshes in thrashmodels.cpp).
        dims = {
            "oak_tall":   (6.4, 15.8),
            "oak_spread": (6.8, 14.0),
            "birch":      (4.8, 15.2),
            "beech":      (6.0, 13.0),
            "spruce":     (4.8, 20.0),
        }
        hw0, ht0 = dims[kind_name]
        mat_key = kind_name if kind_name in tex_table.mat_map else "tree"
        tex_id = tex_table.get(mat_key, uvs=uv_upright, flags=0x04)
        hw, ht = hw0 * scale, ht0 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, -hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, -hw, oright, oup, ofwd),
        ]
        polys = [
            pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True),
            pack_obj_poly(4, 5, 6, 7, tex_id, double_sided=True),
        ]
        xobj_kind, b16 = 1, 9
    elif kind_name == "forest_strip":
        # Wide upright treeline card replaced by dense 3D forest_hometown.mesh row in thrashmodels.cpp!
        mat_key = "forest_strip" if "forest_strip" in tex_table.mat_map else "tree"
        tex_id = tex_table.get(mat_key, uvs=uv_upright, flags=0x04)
        hw, ht = 14.0 * scale, 16.5 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
        ]
        polys = [pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True)]
        xobj_kind, b16 = 0, 9
    elif kind_name in (
        "fachwerk_a", "fachwerk_b", "fachwerk_inn",
        "german_mod_1", "german_mod_2", "german_mod_3", "german_mod_4",
    ):
        # Single vertical ground-anchored house card replaced by full-detail 3D GPU-VBO row mesh within 200 m.
        hdims = {
            "fachwerk_a":   (16.02, 10.50, "house_fachwerk_a"),
            "fachwerk_b":   (17.26, 11.20, "house_fachwerk_b"),
            "fachwerk_inn": (18.55, 13.80, "house_fachwerk_inn"),
            "german_mod_1": (18.47, 8.40,  "house_german_mod_1"),
            "german_mod_2": (14.40, 10.40, "house_german_mod_2"),
            "german_mod_3": (14.81, 8.60,  "house_german_mod_3"),
            "german_mod_4": (14.03, 9.80,  "house_german_mod_4"),
        }
        w0, h0, mat_key = hdims[kind_name]
        if mat_key not in tex_table.mat_map:
            mat_key = "tree"
        tex_id = tex_table.get(mat_key, uvs=uv_upright, flags=0x04)
        hw, ht = 0.5 * w0 * scale, h0 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
        ]
        polys = [pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True)]
        xobj_kind, b16 = 0, 9
    elif kind_name == "lamp_block":
        # Batched left+right street lamps spanning span_slices inside 1 xobj (saves object slots!).
        span_s = max(1, int(obj_spec.get("span_slices", 8)))
        step_s = max(1, int(obj_spec.get("lamp_step", 4)))
        metal_tex = tex_table.get("metal")
        head_tex = tex_table.get("lamp_head")
        n_all = len(slices) if slices else 1
        origin_pt = (ox, oy, oz)
        v_all, p_all = [], []
        for k in range(0, span_s, step_s):
            ss = slices[(sl_idx + k) % n_all] if slices else sl
            pp, rr, ff = ss["pos"], ss["right"], ss["forward"]
            su = (0.0, 1.0, 0.0)
            for side_sign in (-1.0, 1.0):
                edge = (ss["left_wall"] if side_sign < 0 else ss["right_wall"]) + 0.55
                lx = pp[0] + side_sign * edge * rr[0] - origin_pt[0]
                ly = pp[1] - origin_pt[1]
                lz = pp[2] + side_sign * edge * rr[2] - origin_pt[2]
                arm_dir = -side_sign
                vv, pp_b = _box_mesh(lx, ly, lz, 0.24 * scale, 6.6 * scale, 0.24 * scale, rr, su, ff, metal_tex)
                _append_submesh(v_all, p_all, vv, pp_b)
                vv, pp_b = _box_mesh(lx + arm_dir * 0.95 * scale * rr[0], ly + 6.35 * scale, lz + arm_dir * 0.95 * scale * rr[2],
                                     1.9 * scale, 0.16 * scale, 0.16 * scale, rr, su, ff, metal_tex)
                _append_submesh(v_all, p_all, vv, pp_b)
                vv, pp_b = _box_mesh(lx + arm_dir * 1.75 * scale * rr[0], ly + 6.12 * scale, lz + arm_dir * 1.75 * scale * rr[2],
                                     0.85 * scale, 0.22 * scale, 0.45 * scale, rr, su, ff, head_tex)
                _append_submesh(v_all, p_all, vv, pp_b)
        verts, polys = v_all, p_all
        xobj_kind, b16 = 0, 9
    elif kind_name in ("oak_a", "oak_b"):
        # Broad leafy German oak (crossed centre cards, replaced by 3D cambridge_oak in thrashmodels.cpp).
        mat_key = kind_name if kind_name in tex_table.mat_map else "tree"
        tex_id = tex_table.get(mat_key, uvs=uv_upright, flags=0x04)
        hw, ht = 5.6 * scale, 12.2 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, -hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, ht, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, hw, oright, oup, ofwd),
            _rotate_local_vec(0.0, 0.0, -hw, oright, oup, ofwd),
        ]
        polys = [
            pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True),
            pack_obj_poly(4, 5, 6, 7, tex_id, double_sided=True),
        ]
        xobj_kind, b16 = 1, 9
    elif kind_name == "tunnel_section":
        # Open-bay concrete pillar-gallery tunnel spanning span_slices (default 8) along slice geometry.
        conc_key = "tunnel_concrete" if "tunnel_concrete" in tex_table.mat_map else "pillar"
        conc_tex = tex_table.get(conc_key, uvs=(0.0, 0.0, 2.0, 0.0, 2.0, 1.0, 0.0, 1.0))
        pillar_tex = tex_table.get(conc_key, uvs=(0.0, 0.0, 1.0, 0.0, 1.0, 2.0, 0.0, 2.0))
        light_tex = tex_table.get("lamp_head")
        span_s = max(2, int(obj_spec.get("span_slices", SLICES_PER_BLOCK)))
        roof_y = float(obj_spec.get("roof_y", 7.2))
        roof_thick = float(obj_spec.get("roof_thick", 1.35))
        pillar_every = max(1, int(obj_spec.get("pillar_step", 2)))
        n_all = len(slices) if slices else 1
        origin_pt = (ox, oy, oz)
        v_all, p_all = [], []

        def _rel(pt):
            return (pt[0] - origin_pt[0], pt[1] - origin_pt[1], pt[2] - origin_pt[2])

        def _sl_pt(s_i, lat, h):
            ss = slices[s_i % n_all] if slices else sl
            pp, rr, nn = ss["pos"], ss["right"], ss["normal"]
            return _rel((pp[0] + lat * rr[0] + h * nn[0],
                         pp[1] + lat * rr[1] + h * nn[1],
                         pp[2] + lat * rr[2] + h * nn[2]))

        # Continuous thick concrete roof slab + side eaves fascia following slice centerline.
        for k in range(span_s):
            s0 = (sl_idx + k) % n_all
            s1 = (sl_idx + k + 1) % n_all
            ss0 = slices[s0] if slices else sl
            ss1 = slices[s1] if slices else sl
            lw0, rw0 = ss0["left_wall"] + 1.9, ss0["right_wall"] + 1.9
            lw1, rw1 = ss1["left_wall"] + 1.9, ss1["right_wall"] + 1.9
            # Underside ceiling (facing down toward road)
            _obj_quad(v_all, p_all,
                      _sl_pt(s0, -lw0, roof_y), _sl_pt(s0, rw0, roof_y),
                      _sl_pt(s1, rw1, roof_y), _sl_pt(s1, -lw1, roof_y),
                      conc_tex, double_sided=True)
            # Top deck (facing up)
            _obj_quad(v_all, p_all,
                      _sl_pt(s0, -lw0, roof_y + roof_thick), _sl_pt(s1, -lw1, roof_y + roof_thick),
                      _sl_pt(s1, rw1, roof_y + roof_thick), _sl_pt(s0, rw0, roof_y + roof_thick),
                      conc_tex, double_sided=True)
            # Left eaves fascia
            _obj_quad(v_all, p_all,
                      _sl_pt(s0, -lw0, roof_y + roof_thick), _sl_pt(s0, -lw0, roof_y),
                      _sl_pt(s1, -lw1, roof_y), _sl_pt(s1, -lw1, roof_y + roof_thick),
                      conc_tex, double_sided=True)
            # Right eaves fascia
            _obj_quad(v_all, p_all,
                      _sl_pt(s0, rw0, roof_y), _sl_pt(s0, rw0, roof_y + roof_thick),
                      _sl_pt(s1, rw1, roof_y + roof_thick), _sl_pt(s1, rw1, roof_y),
                      conc_tex, double_sided=True)
            # Low concrete parapet curb on outside top edges
            # Heavy open-bay pillars & transverse ceiling ribs every pillar_every slices
            if k % pillar_every == 0:
                sr = ss0["right"]
                sf = ss0["forward"]
                su = (0.0, 1.0, 0.0)
                for side_x in (-(ss0["left_wall"] + 1.05), (ss0["right_wall"] + 1.05)):
                    base_pt = _sl_pt(s0, side_x, 0.0)
                    vv, pp = _box_mesh(base_pt[0], base_pt[1], base_pt[2], 1.25, roof_y + 0.15, 1.25, sr, su, sf, pillar_tex)
                    _append_submesh(v_all, p_all, vv, pp)
                # Transverse structural beam under ceiling
                rib_c = _sl_pt(s0, 0.5 * (ss0["right_wall"] - ss0["left_wall"]), roof_y - 0.65)
                rib_w = ss0["left_wall"] + ss0["right_wall"] + 3.2
                vv, pp = _box_mesh(rib_c[0], rib_c[1], rib_c[2], rib_w, 0.70, 0.95, sr, su, sf, pillar_tex)
                _append_submesh(v_all, p_all, vv, pp)
                # Warm overhead tunnel light fixture every 4 slices
                if k % (pillar_every * 2) == 0:
                    lt_c = _sl_pt(s0, 0.0, roof_y - 0.22)
                    vv, pp = _box_mesh(lt_c[0], lt_c[1], lt_c[2], 2.8, 0.22, 0.65, sr, su, sf, light_tex)
                    _append_submesh(v_all, p_all, vv, pp)
        verts, polys = v_all, p_all
        # Non-collidable visual scenery (kind=0): pillars stand outside left_wall/right_wall,
        # preventing hardObjects() from projecting the road-spanning bounding hull across the track.
        xobj_kind, b16 = 0, 4
    elif kind_name == "grandstand":
        # Multi-level stadium seating rows facing the track (ready for future 3D audience models).
        side = str(obj_spec.get("side", "left")).strip().lower()
        length = float(obj_spec.get("length", 60.0)) * scale
        tiers = max(3, int(obj_spec.get("tiers", 6)))
        parapet_h = 1.55
        step_h = 0.78
        step_d = 1.25
        total_d = tiers * step_d + 1.2
        total_h = parapet_h + tiers * step_h + 0.8
        # Local +X points AWAY from the track so the tiered seats step upward away from the road.
        away_sign = -1.0 if side == "left" else 1.0
        g_away = v_mul(oright, away_sign)
        g_fwd = v_mul(ofwd, away_sign)
        seat_key = "seats_blue_white" if "seats_blue_white" in tex_table.mat_map else ("grandstand_seats" if "grandstand_seats" in tex_table.mat_map else "building")
        wall_key = "grandstand_wall" if "grandstand_wall" in tex_table.mat_map else "pillar"
        conc_key = "tunnel_concrete" if "tunnel_concrete" in tex_table.mat_map else "pillar"
        # Tile ~6 molded seats per 3.4 m -> ~19 repeats along 64.8 m bay
        u_rep = max(4.0, round(length / 3.4))
        seat_tex = tex_table.get(seat_key, uvs=(0.0, 0.0, u_rep, 0.0, u_rep, 1.0, 0.0, 1.0))
        wall_tex = tex_table.get(wall_key, uvs=(0.0, 0.0, 4.0, 0.0, 4.0, 1.0, 0.0, 1.0))
        conc_tex = tex_table.get(conc_key, uvs=(0.0, 0.0, 2.0, 0.0, 2.0, 1.0, 0.0, 1.0))
        metal_tex = tex_table.get("metal")
        v_all, p_all = [], []

        def _gbox(ax, ay, az, sx, sy, sz, tid):
            cx = ax * g_away[0] + az * g_fwd[0]
            cz = ax * g_away[2] + az * g_fwd[2]
            vv, pp = _box_mesh(cx, ay, cz, sx, sy, sz, g_away, oup, g_fwd, tid)
            _append_submesh(v_all, p_all, vv, pp)

        def _gpt(ax, ay, az):
            return (ax * g_away[0] + az * g_fwd[0], ay, ax * g_away[2] + az * g_fwd[2])

        # Front concrete parapet wall facing the road (light blue & white motorsport stripe)
        _gbox(0.35, 0.0, 0.0, 0.70, parapet_h, length, wall_tex)
        # Concrete step risers + angled 3D molded light-blue & white bucket-seat rows!
        hl = 0.5 * length
        for ti in range(tiers):
            ax0 = 0.70 + ti * step_d
            ax = ax0 + 0.5 * step_d
            top_y = parapet_h + (ti + 1) * step_h
            # Solid poured-concrete terrace deck base
            _gbox(ax, 0.0, 0.0, step_d + 0.05, top_y - 0.14, length, conc_tex)
            # 3D contoured L-shaped seat-row strip (angled backrest + horizontal seat pan) facing track (-g_away)
            pan_y = top_y - 0.04
            back_top_y = top_y + 0.44
            _obj_quad(
                v_all, p_all,
                _gpt(ax0 + 0.12, pan_y, -hl), _gpt(ax0 + 0.12, pan_y, hl),
                _gpt(ax0 + 0.72, back_top_y, hl), _gpt(ax0 + 0.72, back_top_y, -hl),
                seat_tex, double_sided=True,
            )
            # Front seat riser edge lip facing track
            _obj_quad(
                v_all, p_all,
                _gpt(ax0 + 0.10, top_y - 0.16, -hl), _gpt(ax0 + 0.10, top_y - 0.16, hl),
                _gpt(ax0 + 0.12, pan_y, hl), _gpt(ax0 + 0.12, pan_y, -hl),
                conc_tex, double_sided=True,
            )
        # Rear concrete wall
        _gbox(0.70 + tiers * step_d + 0.6, 0.0, 0.0, 1.2, total_h, length, conc_tex)
        # Side end-walls (omit interior walls on seamless middle bays via open_ends)
        if not obj_spec.get("open_end_start", False):
            _gbox(0.5 * total_d, 0.0, -0.5 * length + 0.35, total_d, total_h + 0.2, 0.70, conc_tex)
        if not obj_spec.get("open_end_end", False):
            _gbox(0.5 * total_d, 0.0, 0.5 * length - 0.35, total_d, total_h + 0.2, 0.70, conc_tex)
        # Rear steel roof columns + cantilevered sloped stadium canopy
        roof_base_y = total_h + 2.4
        n_posts = max(3, int(round(length / 15.0)) + 1)
        for pi in range(n_posts):
            pz = -0.5 * length + 1.2 + (pi / max(1, n_posts - 1)) * (length - 2.4)
            _gbox(total_d - 0.7, total_h - 0.2, pz, 0.48, 2.75, 0.48, metal_tex)
        # Cantilever roof fascia & flat upper canopy shading the top seating rows
        _gbox(0.52 * total_d, roof_base_y, 0.0, total_d * 0.96, 0.45, length + 0.6, conc_tex)
        _gbox(0.06 * total_d, roof_base_y - 0.25, 0.0, 0.55, 0.75, length + 0.6, wall_tex)
        verts, polys = v_all, p_all
        xobj_kind, b16 = 0, 4
    elif kind_name == "sign":
        tex_id = tex_table.get("sign", uvs=uv_upright, flags=0x04)
        hw, ht = 1.8 * scale, 3.4 * scale
        verts = [
            _rotate_local_vec(-hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, ht, 0.0, oright, oup, ofwd),
            _rotate_local_vec(hw, 0.0, 0.0, oright, oup, ofwd),
            _rotate_local_vec(-hw, 0.0, 0.0, oright, oup, ofwd),
        ]
        polys = [pack_obj_poly(0, 1, 2, 3, tex_id, double_sided=True)]
        xobj_kind, b16 = 2, 9
    elif kind_name == "lamp":
        # Real street lamp: slim metal pole + overhang arm reaching toward the road + lamp head.
        arm_dir = 1.0 if across < 0 else -1.0
        v_all, p_all = [], []
        vv, pp = _box_mesh(0.0, 0.0, 0.0, 0.22 * scale, 6.2 * scale, 0.22 * scale, oright, oup, ofwd, tex_table.get("metal"))
        _append_submesh(v_all, p_all, vv, pp)
        vv, pp = _box_mesh(arm_dir * 0.85 * scale * oright[0], 5.95 * scale, arm_dir * 0.85 * scale * oright[2],
                           1.7 * scale, 0.16 * scale, 0.16 * scale, oright, oup, ofwd, tex_table.get("metal"))
        _append_submesh(v_all, p_all, vv, pp)
        vv, pp = _box_mesh(arm_dir * 1.55 * scale * oright[0], 5.75 * scale, arm_dir * 1.55 * scale * oright[2],
                           0.75 * scale, 0.22 * scale, 0.42 * scale, oright, oup, ofwd, tex_table.get("lamp_head"))
        _append_submesh(v_all, p_all, vv, pp)
        verts, polys = v_all, p_all
        xobj_kind, b16 = 1, 9
    elif kind_name == "pillar":
        verts, polys = _box_mesh(0.0, 0.0, 0.0, 1.8 * scale, 5.0 * scale, 1.8 * scale, oright, oup, ofwd, tex_table.get("pillar"))
        xobj_kind, b16 = 1, 4
    elif kind_name == "barrier":
        verts, polys = _box_mesh(0.0, 0.0, 0.0, 4.2 * scale, 1.35 * scale, 0.9 * scale, oright, oup, ofwd, tex_table.get("wall_marker"))
        xobj_kind, b16 = 1, 4
    elif kind_name == "crate":
        verts, polys = _box_mesh(0.0, 0.0, 0.0, 1.8 * scale, 1.8 * scale, 1.8 * scale, oright, oup, ofwd, tex_table.get("crate"))
        xobj_kind, b16 = 1, 4
    elif kind_name == "building":
        verts, polys = _box_mesh(0.0, 0.0, 0.0, 8.5 * scale, 11.0 * scale, 6.5 * scale, oright, oup, ofwd, tex_table.get("building"))
        xobj_kind, b16 = 1, 4
    elif kind_name == "billboard":
        v_all, p_all = [], []
        for lx in (-2.4 * scale, 2.4 * scale):
            vv, pp = _box_mesh(lx * oright[0], 0.0, lx * oright[2], 0.35 * scale, 4.5 * scale, 0.35 * scale,
                               oright, oup, ofwd, tex_table.get("metal"))
            _append_submesh(v_all, p_all, vv, pp)
        vv, pp = _box_mesh(0.0, 3.6 * scale, 0.0, 6.4 * scale, 2.6 * scale, 0.35 * scale,
                           oright, oup, ofwd, tex_table.get("billboard"))
        _append_submesh(v_all, p_all, vv, pp)
        verts, polys = v_all, p_all
        xobj_kind, b16 = 1, 4
    elif kind_name == "zeppelin":
        # Procedural tapered airship (~22 m long) for instant aerial/skybox placement.
        hull_tex = tex_table.get("billboard")
        cap_tex = tex_table.get("pillar")
        fin_tex = tex_table.get("wall_marker")
        gon_tex = tex_table.get("metal")
        v_all, p_all = [], []
        def _zseg(lz, cy, sx, sy, sz, tid):
            vv, pp = _box_mesh(lz * ofwd[0], cy, lz * ofwd[2], sx, sy, sz, oright, oup, ofwd, tid)
            _append_submesh(v_all, p_all, vv, pp)
        # Main hull + tapered nose/tail rings
        _zseg(0.0,         -3.2 * scale, 6.4 * scale, 6.4 * scale, 10.0 * scale, hull_tex)
        _zseg(6.8 * scale, -2.5 * scale, 5.0 * scale, 5.0 * scale,  3.8 * scale, cap_tex)
        _zseg(-6.8 * scale,-2.5 * scale, 5.0 * scale, 5.0 * scale,  3.8 * scale, cap_tex)
        _zseg(9.8 * scale, -1.4 * scale, 2.8 * scale, 2.8 * scale,  2.4 * scale, cap_tex)
        _zseg(-9.8 * scale,-1.4 * scale, 2.8 * scale, 2.8 * scale,  2.4 * scale, cap_tex)
        # 4 tail fins
        _zseg(-8.4 * scale,  2.2 * scale, 0.35 * scale, 2.6 * scale, 3.4 * scale, fin_tex)
        _zseg(-8.4 * scale, -4.8 * scale, 0.35 * scale, 2.6 * scale, 3.4 * scale, fin_tex)
        for sx_fin in (-3.6 * scale, 3.6 * scale):
            vv, pp = _box_mesh(sx_fin * oright[0] - 8.4 * scale * ofwd[0], -0.2 * scale,
                               sx_fin * oright[2] - 8.4 * scale * ofwd[2],
                               2.6 * scale, 0.35 * scale, 3.4 * scale, oright, oup, ofwd, fin_tex)
            _append_submesh(v_all, p_all, vv, pp)
        # Underside gondola
        _zseg(0.5 * scale, -4.9 * scale, 2.2 * scale, 1.7 * scale, 5.2 * scale, gon_tex)
        verts, polys = v_all, p_all
        xobj_kind, b16 = int(obj_spec.get("kind", 1)), 4
    elif kind_name == "arch":
        # Properly aligned along slice right vector `r` with tiled banner UV (4:1 repeat).
        lw, rw = sl["left_wall"], sl["right_wall"]
        span = lw + rw + 2.0
        mid_shift = (rw - lw) * 0.5
        pillar_tex = tex_table.get("metal")
        banner_tex = tex_table.get("banner", uvs=(0.0, 0.0, 4.0, 0.0, 4.0, 1.0, 0.0, 1.0))
        leg_h, beam_h = 7.4 * scale, 1.8 * scale
        v_all, p_all = [], []
        for lx in (-lw - 0.8, rw + 0.8):
            vv, pp = _box_mesh(lx * r[0], lx * r[1], lx * r[2], 1.1, leg_h + beam_h, 1.1, r, oup, f, pillar_tex)
            _append_submesh(v_all, p_all, vv, pp)
        vv, pp = _box_mesh(mid_shift * r[0], leg_h + mid_shift * r[1], mid_shift * r[2],
                           span, beam_h, 1.0, r, oup, f, banner_tex)
        _append_submesh(v_all, p_all, vv, pp)
        verts, polys = v_all, p_all
        xobj_kind, b16 = 0, 4
    elif kind_name in BUILTIN_MODELS:
        meta = BUILTIN_MODELS[kind_name]
        mesh_path = resolve_repo_path(obj_spec.get("file") or meta["file"])
        tex_key = _prop_tex_key(obj_spec.get("texture") or meta["texture"])
        cutout = bool(obj_spec.get("cutout", meta["cutout"]))
        double_sided = bool(obj_spec.get("double_sided", meta["double_sided"]))
        verts, shades, polys = load_nfs3_mesh(mesh_path, scale, oright, oup, ofwd, tex_table, tex_key, cutout, double_sided,
                                              uv_quant=meta.get("uv_quant"))
        xobj_kind, b16 = int(obj_spec.get("kind", meta["xobj_kind"])), int(meta["b16"])
    elif kind_name == "mesh" and obj_spec.get("file"):
        mesh_path = resolve_repo_path(obj_spec["file"])
        tex_key = _prop_tex_key(obj_spec["texture"]) if obj_spec.get("texture") else "pillar"
        verts, shades, polys = load_nfs3_mesh(mesh_path, scale, oright, oup, ofwd, tex_table, tex_key,
                                              bool(obj_spec.get("cutout", False)), bool(obj_spec.get("double_sided", False)))
        xobj_kind, b16 = int(obj_spec.get("kind", 1)), 4
    elif kind_name == "obj" and obj_spec.get("file"):
        obj_path = resolve_repo_path(obj_spec["file"])
        tex_key = _prop_tex_key(obj_spec["texture"]) if obj_spec.get("texture") else obj_spec.get("material", "pillar")
        if tex_key not in tex_table.mat_map:
            tex_key = "pillar"
        verts, shades, polys = load_obj_mesh(obj_path, scale, oright, oup, ofwd, tex_table, tex_key,
                                             bool(obj_spec.get("cutout", False)), bool(obj_spec.get("double_sided", False)))
        xobj_kind, b16 = int(obj_spec.get("kind", 1)), 4
    else:
        raise ValueError(f"Unknown object type: {kind_name!r}")

    if not shades:
        shades = [(225, 225, 225, 255) for _ in verts]
    rad_m = max((math.hypot(vx, vz) for vx, _, vz in verts), default=1.0)
    return (ox, oy, oz), xobj_kind, b16, verts, shades, polys, rad_m


# ---------------------------------------------------------------------------
# Unified FRD + COL + simhts + AI speeds + HRZ builders
# ---------------------------------------------------------------------------

def sun_shade(normal: tuple[float, float, float]) -> tuple[int, int, int, int]:
    sun = v_norm((0.38, 0.78, 0.49))
    dot = max(0.0, v_dot(v_norm(normal), sun))
    lum = clamp_int(138 + 104 * dot, 128, 245)
    return (lum, lum, min(255, lum + 3), 255)


def quad_tex_and_surface(col_idx: int, sl: dict, sl_idx: int, tex_table: TexBlockTable, v_scale: float,
                         collision_markers: bool) -> tuple[int, int]:
    theme_name = sl.get("theme", "alpine")
    theme = THEMES.get(theme_name, THEMES["alpine"])
    style = sl.get("style", "canyon")
    is_start = (sl_idx == 0)
    road_tex = sl.get("road_tex")
    verge_tex = sl.get("verge_tex")
    wall_tex = sl.get("wall_tex")
    outer_tex = sl.get("outer_tex")
    surf_preset = sl.get("surface_preset")
    uv_flat = (0.0, v_scale, 1.0, v_scale, 1.0, 0.0, 0.0, 0.0)
    if col_idx in (C_ROAD_L, C_ROAD_CL, C_ROAD_CR, C_ROAD_R) and not is_start and surf_preset in tex_table.mat_map:
        return tex_table.get(surf_preset, uvs=uv_flat), theme["road_surf"]
    if col_idx == C_ROAD_L:
        name = "start_l" if is_start else (_paint_tex_key(road_tex) if road_tex else theme["road_l"])
        return tex_table.get(name, uvs=uv_flat), theme["road_surf"]
    if col_idx == C_ROAD_CL:
        name = "start_c" if is_start else (_paint_tex_key(road_tex) if road_tex else theme["road_cl"])
        return tex_table.get(name, uvs=uv_flat), theme["road_surf"]
    if col_idx == C_ROAD_CR:
        name = "start_c" if is_start else (_paint_tex_key(road_tex) if road_tex else theme["road_cr"])
        return tex_table.get(name, uvs=uv_flat), theme["road_surf"]
    if col_idx == C_ROAD_R:
        name = "start_r" if is_start else (_paint_tex_key(road_tex) if road_tex else theme["road_r"])
        return tex_table.get(name, uvs=uv_flat), theme["road_surf"]
    if col_idx in (C_VERGE_L, C_VERGE_R):
        name = _paint_tex_key(verge_tex) if verge_tex else theme["verge"]
        return tex_table.get(name, uvs=uv_flat), theme["verge_surf"]
    if col_idx == C_WALL_L:
        if style == "canyon_stone" and "wall_mossy_stone" in tex_table.mat_map and not wall_tex:
            return tex_table.get("wall_mossy_stone", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        if style == "canyon_fence" and "race_grass" in tex_table.mat_map and not wall_tex:
            return tex_table.get("race_grass", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        if collision_markers and sl["marker_left"]:
            if theme_name == "raceway":
                cname = "wall_chevron_right" if sl["curvature"] >= 0.0 else "wall_chevron_left"
                # Forward on left wall is right-on-screen (r0=0 -> r1=v_scale).
                return tex_table.get(cname, uvs=(v_scale, 0.0, v_scale, 1.0, 0.0, 1.0, 0.0, 0.0)), 0x0E
            return tex_table.get("wall_marker", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        name = _paint_tex_key(wall_tex) if wall_tex else theme["wall"]
        return tex_table.get(name, uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
    if col_idx == C_WALL_R:
        if style == "canyon_stone" and "wall_mossy_stone" in tex_table.mat_map and not wall_tex:
            return tex_table.get("wall_mossy_stone", uvs=(0.0, 1.0, 0.0, 0.0, v_scale, 0.0, v_scale, 1.0)), 0x0E
        if style == "canyon_fence" and "race_grass" in tex_table.mat_map and not wall_tex:
            return tex_table.get("race_grass", uvs=(0.0, 1.0, 0.0, 0.0, v_scale, 0.0, v_scale, 1.0)), 0x0E
        if collision_markers and sl["marker_right"]:
            if theme_name == "raceway":
                cname = "wall_chevron_left" if sl["curvature"] <= 0.0 else "wall_chevron_right"
                # Forward on right wall is left-on-screen (r1=0 -> r0=v_scale).
                return tex_table.get(cname, uvs=(0.0, 1.0, 0.0, 0.0, v_scale, 0.0, v_scale, 1.0)), 0x0E
            return tex_table.get("wall_marker", uvs=(0.0, 1.0, 0.0, 0.0, v_scale, 0.0, v_scale, 1.0)), 0x0E
        name = _paint_tex_key(wall_tex) if wall_tex else theme["wall"]
        return tex_table.get(name, uvs=(0.0, 1.0, 0.0, 0.0, v_scale, 0.0, v_scale, 1.0)), 0x0E
    name = _paint_tex_key(outer_tex) if outer_tex else theme["outer"]
    return tex_table.get(name, uvs=(0.0, v_scale, 3.0, v_scale, 3.0, 0.0, 0.0, 0.0)), theme["outer_surf"]


def sc_quad_tex_and_surface(col_idx: int, sl: dict, sl_idx: int, tex_table: TexBlockTable, v_scale: float,
                            collision_markers: bool) -> tuple[int, int]:
    """Texture & surface lookup for 18-col (17-quad) left-side gray shortcut slices."""
    theme_name = sl.get("theme", "raceway")
    theme = THEMES.get(theme_name, THEMES["alpine"])
    style = sl.get("style", "canyon_fence")
    sc = sl["shortcut"]
    is_mouth = bool(sc.get("is_mouth", False))
    uv_flat = (0.0, v_scale, 1.0, v_scale, 1.0, 0.0, 0.0, 0.0)
    if col_idx == SC_C_OUTER_L:
        return tex_table.get(theme["outer"], uvs=(0.0, v_scale, 3.0, v_scale, 3.0, 0.0, 0.0, 0.0)), theme["outer_surf"]
    if col_idx == SC_C_WALL_L:
        if style == "canyon_stone" and "wall_mossy_stone" in tex_table.mat_map:
            return tex_table.get("wall_mossy_stone", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        if style == "canyon_fence" and "race_grass" in tex_table.mat_map:
            return tex_table.get("race_grass", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        return tex_table.get(theme["wall"], uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
    if col_idx in (SC_C_VERGE_L, SC_C_VERGE_R):
        return tex_table.get(theme["verge"], uvs=uv_flat), theme["verge_surf"]
    if col_idx == SC_C_ROAD_L:
        key = "sc_road_l" if "sc_road_l" in tex_table.mat_map else theme["road_l"]
        return tex_table.get(key, uvs=uv_flat), theme["road_surf"]
    if col_idx == SC_C_ROAD_R:
        key = "sc_road_r" if "sc_road_r" in tex_table.mat_map else theme["road_r"]
        return tex_table.get(key, uvs=uv_flat), theme["road_surf"]
    if col_idx in (SC_C_DIV_WL, SC_C_DIV_TOP, SC_C_DIV_WR):
        if is_mouth:
            # Open entry/exit mouth: flush drivable asphalt!
            key = "sc_road_r" if col_idx == SC_C_DIV_WL else ("race_road_cl" if "race_road_cl" in tex_table.mat_map else theme["road_cl"])
            return tex_table.get(key, uvs=uv_flat), theme["road_surf"]
        if col_idx == SC_C_DIV_TOP:
            return tex_table.get(theme["outer"], uvs=(0.0, v_scale, 2.0, v_scale, 2.0, 0.0, 0.0, 0.0)), 0x83
        if style == "canyon_stone" and "wall_mossy_stone" in tex_table.mat_map:
            return tex_table.get("wall_mossy_stone", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        if style == "canyon_fence" and "race_grass" in tex_table.mat_map:
            return tex_table.get("race_grass", uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
        return tex_table.get(theme["wall"], uvs=(0.0, 0.0, 0.0, 1.0, v_scale, 1.0, v_scale, 0.0)), 0x0E
    # Remaining columns map straight to normal C_VERGE_L .. C_OUTER_R
    normal_col = C_VERGE_L + (col_idx - SC_C_MAIN_VL)
    return quad_tex_and_surface(normal_col, sl, sl_idx, tex_table, v_scale, collision_markers)


HOUSE_FOOTPRINTS = {
    "fachwerk_a":   (16.02, 11.29),
    "fachwerk_b":   (17.26, 11.58),
    "fachwerk_inn": (18.55, 9.60),
    "german_mod_1": (18.47, 12.28),
    "german_mod_2": (14.40, 13.82),
    "german_mod_3": (14.81, 10.75),
    "german_mod_4": (14.03, 12.90),
    "building":     (8.50,  6.50),
}


def collect_house_pads(objects_spec: list[dict], slices: list[dict]) -> list[dict]:
    """Compute gentle raise-only earthworks pads under every placed house."""
    n_slices = len(slices)
    pads: list[dict] = []
    for obj in objects_spec:
        kind_name = str(obj.get("type", "")).lower()
        if kind_name not in HOUSE_FOOTPRINTS or obj.get("auto_pad") is False:
            continue
        w0, d0 = HOUSE_FOOTPRINTS[kind_name]
        sl = slices[int(obj["slice"]) % n_slices]
        across = float(obj.get("across", 0.0))
        up_off = float(obj.get("up", 0.0))
        scale = float(obj.get("scale", 1.0))
        yaw_deg = float(obj.get("yaw", 0.0))
        p, r, n, f = sl["pos"], sl["right"], sl["normal"], sl["forward"]
        ox = p[0] + across * r[0] + up_off * n[0]
        oy = p[1] + across * r[1] + up_off * n[1]
        oz = p[2] + across * r[2] + up_off * n[2]
        base_ground_y = p[1] + up_off * n[1]
        alt_mode = str(obj.get("alt_mode", "rel")).strip().lower()
        if "altitude" in obj and obj["altitude"] is not None:
            alt_val = float(obj["altitude"])
            oy = alt_val if alt_mode == "abs" else oy + alt_val
        if oy > base_ground_y + 5.0:
            continue  # intentionally aerial
        yaw = math.radians(yaw_deg)
        cy, sy = math.cos(yaw), math.sin(yaw)
        oright = v_norm((r[0] * cy + f[0] * sy, 0.0, r[2] * cy + f[2] * sy), r)
        ofwd = v_norm((-r[0] * sy + f[0] * cy, 0.0, -r[2] * sy + f[2] * cy), f)
        pads.append({
            "ox": ox, "oy": oy, "oz": oz,
            "target_y": oy + 0.55,
            "oright": oright, "ofwd": ofwd,
            "hx": 0.5 * w0 * scale + 3.2,
            "hz": 0.5 * d0 * scale + 3.2,
            "r_blend": 26.0,
            "side": -1 if across < 0 else 1,
        })
    return pads


def write_buildings(objects_spec: list[dict], slices: list[dict], folder: Path) -> int:
    """buildings.txt: the houses, stands and tunnels the track's 3D map in the menu shows (native_track_map.cpp)."""
    lines = ["# made by tools/build_track.py: what the track's 3D map in the menu shows beside the road"]
    houses = [{**o, "auto_pad": True} for o in objects_spec]
    for pad in collect_house_pads(houses, slices):
        r = pad["oright"]
        lines.append(f"building {pad['ox']:.2f} {pad['oy']:.2f} {pad['oz']:.2f} {r[0]:.4f} {r[2]:.4f} "
                     f"{pad['hx'] - 3.2:.2f} {pad['hz'] - 3.2:.2f} 10.00")
    for obj in objects_spec:
        kind = str(obj.get("type", "")).lower()
        at = int(obj.get("slice", 0)) % len(slices)
        if kind == "tunnel_section":
            lines.append(f"covered {at} {min(at + int(obj.get('span_slices', SLICES_PER_BLOCK)), len(slices) - 1)}")
        elif kind == "grandstand":
            sl, across = slices[at], float(obj.get("across", 0.0))
            p, r, f = sl["pos"], sl["right"], sl["forward"]
            deep = max(3, int(obj.get("tiers", 6))) * 1.25 + 1.2
            across += math.copysign(deep / 2, across)
            lines.append(f"building {p[0] + across * r[0]:.2f} {p[1]:.2f} {p[2] + across * r[2]:.2f} {f[0]:.4f} {f[2]:.4f} "
                         f"{float(obj.get('length', 60.0)) / 2:.2f} {deep / 2:.2f} 8.00")
    (folder / "buildings.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return len(lines) - 1


def lift_terrain_point(
    pt: tuple[float, float, float],
    side: int,
    is_wall_top: bool,
    pads: list[dict],
) -> tuple[float, float, float]:
    """Raise-only smooth C1 cosine-blended earthworks lift for outer terrain vertices."""
    if not pads:
        return pt
    px, py, pz = pt
    best_y = py
    for pad in pads:
        if pad["side"] != side:
            continue
        limit = max(pad["hx"], pad["hz"]) + pad["r_blend"] + 2.0
        dx = px - pad["ox"]
        dz = pz - pad["oz"]
        if abs(dx) > limit or abs(dz) > limit:
            continue
        lx = dx * pad["oright"][0] + dz * pad["oright"][2]
        lz = dx * pad["ofwd"][0] + dz * pad["ofwd"][2]
        qx = max(0.0, abs(lx) - pad["hx"])
        qz = max(0.0, abs(lz) - pad["hz"])
        dist_out = math.hypot(qx, qz)
        if dist_out >= pad["r_blend"]:
            continue
        if pad["target_y"] <= py:
            continue
        w = 1.0 if dist_out <= 0.0 else 0.5 * (1.0 + math.cos(math.pi * dist_out / pad["r_blend"]))
        cand_y = py + w * (pad["target_y"] - py)
        if cand_y > best_y:
            best_y = cand_y
    return (px, best_y, pz) if best_y > py else pt


def build_frd(slices: list[dict], blocks: int, mat_map: dict[str, tuple[int, bool]],
              objects_spec: list[dict], collision_markers: bool) -> tuple[bytes, dict]:
    n_slices = len(slices)
    assert n_slices == blocks * SLICES_PER_BLOCK
    tex_table = TexBlockTable(mat_map, COL_TEX_SIZE)

    objs_by_block: list[list[dict]] = [[] for _ in range(blocks)]
    for obj in objects_spec:
        sl_idx = int(obj["slice"]) % n_slices
        objs_by_block[sl_idx // SLICES_PER_BLOCK].append({**obj, "slice": sl_idx})

    track = {"header": port_track.NFS3_HEADER_OPENING + b"\x00" * 24, "blocks": [], "objects": [[]], "lights": []}

    house_pads = collect_house_pads(objects_spec, slices)
    centres = [
        tuple(sum(slices[(b * SLICES_PER_BLOCK + r) % n_slices]["pos"][k] for r in range(SLICES_PER_BLOCK)) / SLICES_PER_BLOCK for k in range(3))
        for b in range(blocks)
    ]

    global_obj_no = 0
    total_objs = 0
    vis_seq_count = min(blocks, 45)
    vis_max_count = min(blocks, 160)
    placed_summary = []
    has_cutout_fence = "fence_metal_cutout" in mat_map
    use_hill_mode = any(s.get("theme") == "raceway" for s in slices)

    for b in range(blocks):
        base_s = b * SLICES_PER_BLOCK
        block_sc = slices[base_s].get("shortcut")
        is_sc_block = block_sc is not None
        if use_hill_mode:
            b_cols = SC_COLS_HILL if is_sc_block else COLS_HILL
        else:
            b_cols = SC_COLS if is_sc_block else COLS
        b_quads = b_cols - 1

        verts_3d, shades = [], []
        xs_all, ys_all, zs_all = [], [], []
        for r in ROW_ORDER:
            s_exact = base_s + r
            s_idx = s_exact % n_slices
            sl = slices[s_idx]
            pts = cross_section_points(sl, (block_sc, s_exact) if is_sc_block else None, hill_mode=use_hill_mode)
            for c_idx, pt in enumerate(pts):
                if house_pads:
                    if use_hill_mode:
                        if c_idx in (0, 1, 2):
                            pt = lift_terrain_point(pt, -1, False, house_pads)
                        elif c_idx == 3:
                            pt = lift_terrain_point(pt, -1, True, house_pads)
                        elif c_idx == b_cols - 4:
                            pt = lift_terrain_point(pt, 1, True, house_pads)
                        elif c_idx in (b_cols - 3, b_cols - 2, b_cols - 1):
                            pt = lift_terrain_point(pt, 1, False, house_pads)
                    else:
                        if c_idx == 0:
                            pt = lift_terrain_point(pt, -1, False, house_pads)
                        elif c_idx == 1:
                            pt = lift_terrain_point(pt, -1, True, house_pads)
                        elif c_idx == b_cols - 2:
                            pt = lift_terrain_point(pt, 1, True, house_pads)
                        elif c_idx == b_cols - 1:
                            pt = lift_terrain_point(pt, 1, False, house_pads)
                verts_3d.append(pt)
                xs_all.append(pt[0]); ys_all.append(pt[1]); zs_all.append(pt[2])
                if use_hill_mode and not is_sc_block and c_idx == HC_WALL_L:
                    nrm = sl["right"]
                elif use_hill_mode and not is_sc_block and c_idx == HC_WALL_R:
                    nrm = v_mul(sl["right"], -1.0)
                elif not use_hill_mode and not is_sc_block and c_idx == C_WALL_L:
                    nrm = sl["right"]
                elif not use_hill_mode and not is_sc_block and c_idx == C_WALL_R:
                    nrm = v_mul(sl["right"], -1.0)
                else:
                    nrm = sl["normal"]
                shades.append(sun_shade(nrm))

        # Optional 3D-replaceable metal fence quads along canyon_fence sides in chunks[5] (and [1]/[3]).
        fence_lo_polys, fence_med_polys, fence_hi_polys = bytearray(), bytearray(), bytearray()
        if has_cutout_fence:
            fence_h = 1.90
            fence_tex_id = tex_table.get("fence_metal_cutout", uvs=(0.0, 0.0, 1.0, 0.0, 1.0, 1.0, 0.0, 1.0), flags=0x04)
            # Only emit fence vertices for rows that have canyon_fence on this block.
            need_fence = any(slices[(base_s + r) % n_slices].get("style") == "canyon_fence" for r in range(SLICES_PER_BLOCK))
            if need_fence:
                fence_row_idx: dict[tuple[int, int], tuple[int, int]] = {}  # (r, side_id) -> (top_v, bot_v)
                def _add_fence_post(r_val: int, side_id: int, lat_x: float):
                    key = (r_val, side_id)
                    if key in fence_row_idx:
                        return fence_row_idx[key]
                    s_idx = (base_s + r_val) % n_slices
                    sl = slices[s_idx]
                    p, rr, nn = sl["pos"], sl["right"], sl["normal"]
                    pt_bot = (p[0] + lat_x * rr[0], p[1] + lat_x * rr[1], p[2] + lat_x * rr[2])
                    pt_top = (pt_bot[0] + fence_h * nn[0], pt_bot[1] + fence_h * nn[1], pt_bot[2] + fence_h * nn[2])
                    v_top = len(verts_3d)
                    verts_3d.append(pt_top)
                    verts_3d.append(pt_bot)
                    sh = sun_shade(nn)
                    shades.append(sh)
                    shades.append(sh)
                    fence_row_idx[key] = (v_top, v_top + 1)
                    return fence_row_idx[key]

                def _emit_fence_span(buf: bytearray, r0: int, r1: int):
                    s_exact0 = base_s + r0
                    sl0 = slices[s_exact0 % n_slices]
                    if sl0.get("style") != "canyon_fence":
                        return
                    s_exact1 = base_s + r1
                    sl1 = slices[s_exact1 % n_slices]
                    # Compute fence lateral lines: outer left, outer right, and shortcut divider sides.
                    def _sides_at(se, slx):
                        if is_sc_block:
                            dw, so, dh, ism = _sc_params_at_row(block_sc, se)
                            sw = 2.0 * block_sc["road_half"] * so
                            sv = block_sc["verge"] * so
                            sc_r = -slx["left_wall"] - dw
                            sc_l = sc_r - 2.0 * sv - sw
                            out = [(0, sc_l - 0.12), (1, slx["right_wall"] + 0.12)]
                            if not ism and dh > 0.2:
                                out.append((2, sc_r + 0.12))
                                out.append((3, -slx["left_wall"] - 0.12))
                            return out
                        return [(0, -slx["left_wall"] - 0.12), (1, slx["right_wall"] + 0.12)]

                    sd0 = dict(_sides_at(s_exact0, sl0))
                    sd1 = dict(_sides_at(s_exact1, sl1))
                    for side_id, x0 in sd0.items():
                        if side_id not in sd1:
                            continue
                        x1 = sd1[side_id]
                        t0, b0 = _add_fence_post(r0, side_id, x0)
                        t1, b1 = _add_fence_post(r1, side_id, x1)
                        # Double-sided vertical quad (flag 0x10) with t=0 at top, t=1 at bottom.
                        buf += struct.pack("<4HHBBH", t0, t1, b1, b0, fence_tex_id, 0, 0x10, 0)

                for r in range(SLICES_PER_BLOCK):
                    _emit_fence_span(fence_hi_polys, r, r + 1)
                for r0, r1 in ((0, 2), (2, 4), (4, 6), (6, 8)):
                    _emit_fence_span(fence_med_polys, r0, r1)
                for r0, r1 in ((0, 4), (4, 8)):
                    _emit_fence_span(fence_lo_polys, r0, r1)

        vertex_data = b"".join(struct.pack("<3f", *p) for p in verts_3d)
        shading_data = b"".join(struct.pack("<4B", *sh) for sh in shades)

        centre = centres[b]

        # Build objects first so block bounding box covers tall/wide scenery, trees, and houses.
        xobj_bytes, obj_chunk = bytearray(), []
        local_ref_idx = 0
        for obj in objs_by_block[b]:
            sl = slices[obj["slice"]]
            origin, xobj_kind, b16, o_verts, o_shades, o_polys, rad_m = build_object_geometry(
                obj, sl, tex_table, slices=slices, sl_idx=obj["slice"]
            )
            ox, oy, oz = origin
            for vx, vy, vz in o_verts:
                xs_all.append(ox + vx)
                ys_all.append(oy + vy)
                zs_all.append(oz + vz)
            if xobj_kind == 0:
                # Explicitly non-collidable visual scenery: cross_type=1 (world-space vertices),
                # omitted from REFXOBJ so sub_430da0 never falls back to a solid road-center circle.
                world_verts = [(ox + vx, oy + vy, oz + vz) for vx, vy, vz in o_verts]
                obj_chunk.append({
                    "cross_type": 1, "cross_no": 0, "unknown": 0,
                    "head": struct.pack("<3f", ox, oy, oz), "extra": b"",
                    "vertices": len(world_verts),
                    "vertex_data": b"".join(struct.pack("<3f", *p) for p in world_verts),
                    "shading": b"".join(struct.pack("<4B", *sh) for sh in o_shades),
                    "polygons": len(o_polys), "poly_data": b"".join(o_polys),
                })
            else:
                rad_word = max(16, min(65535, int(round(rad_m * 16.0))))
                xobj_bytes += struct.pack(
                    "<3iHH4B",
                    to_fixed16(ox), to_fixed16(oy), to_fixed16(oz),
                    rad_word, global_obj_no, b16, 0, 0, xobj_kind,
                )
                obj_chunk.append({
                    "cross_type": 4, "cross_no": local_ref_idx, "unknown": 0,
                    "head": struct.pack("<3f", ox, oy, oz), "extra": b"",
                    "vertices": len(o_verts),
                    "vertex_data": b"".join(struct.pack("<3f", *p) for p in o_verts),
                    "shading": b"".join(struct.pack("<4B", *sh) for sh in o_shades),
                    "polygons": len(o_polys), "poly_data": b"".join(o_polys),
                })
                local_ref_idx += 1
                global_obj_no += 1
            placed_summary.append({"type": obj.get("type"), "slice": obj["slice"], "x": ox, "y": oy, "z": oz, "kind": xobj_kind})
            total_objs += 1

        min_x, max_x = min(xs_all) - 12.0, max(xs_all) + 12.0
        min_y, max_y = min(ys_all), max(ys_all) + 2.0
        min_z, max_z = min(zs_all) - 12.0, max(zs_all) + 12.0
        bounding = [
            (min_x, min_y, max_z),
            (max_x, max_y, max_z),
            (max_x, min_y, min_z),
            (min_x, max_y, min_z),
        ]

        # Contiguous road neighbours plus all spatially nearby blocks within 560 m across bends.
        nb = [(b, -1)]
        seen_nb = {b}
        step = 1
        while len(nb) < vis_seq_count and step < blocks:
            for cand in ((b + step) % blocks, (b - step) % blocks):
                if cand not in seen_nb and len(nb) < vis_seq_count:
                    nb.append((cand, -1)); seen_nb.add(cand)
            step += 1
        spatial_cands = []
        cx0, _, cz0 = centre
        for cand in range(blocks):
            if cand in seen_nb:
                continue
            d = math.hypot(centres[cand][0] - cx0, centres[cand][2] - cz0)
            if d <= 560.0:
                spatial_cands.append((d, cand))
        spatial_cands.sort()
        for _, cand in spatial_cands:
            if len(nb) >= vis_max_count:
                break
            nb.append((cand, -1))
            seen_nb.add(cand)
        while len(nb) < 300:
            nb.append((-1, -1))
        neighbours = b"".join(struct.pack("<hh", a, c) for a, c in nb)

        def build_strip_chunk(row_pairs, v_scale):
            polys, meta = bytearray(), []
            for r0, r1 in row_pairs:
                s_idx = (base_s + r0) % n_slices
                ri0, ri1 = ROW_INDEX[r0], ROW_INDEX[r1]
                for c in range(b_quads):
                    v0, v1, v2, v3 = ri1 * b_cols + c, ri1 * b_cols + c + 1, ri0 * b_cols + c + 1, ri0 * b_cols + c
                    if use_hill_mode:
                        if is_sc_block:
                            if c <= HSC_OUTER_L1 or c >= HSC_OUTER_R1:
                                tex_id, surf = tex_table.get(THEMES["raceway"]["outer"], uvs=(0.0, v_scale, 2.0, v_scale, 2.0, 0.0, 0.0, 0.0)), THEMES["raceway"]["outer_surf"]
                            else:
                                tex_id, surf = sc_quad_tex_and_surface(c - 2, slices[s_idx], s_idx, tex_table, v_scale, collision_markers)
                        else:
                            if c <= HC_OUTER_L1 or c >= HC_OUTER_R1:
                                tex_id, surf = tex_table.get(THEMES["raceway"]["outer"], uvs=(0.0, v_scale, 2.0, v_scale, 2.0, 0.0, 0.0, 0.0)), THEMES["raceway"]["outer_surf"]
                            else:
                                tex_id, surf = quad_tex_and_surface(c - 2, slices[s_idx], s_idx, tex_table, v_scale, collision_markers)
                    elif is_sc_block:
                        tex_id, surf = sc_quad_tex_and_surface(c, slices[s_idx], s_idx, tex_table, v_scale, collision_markers)
                    else:
                        tex_id, surf = quad_tex_and_surface(c, slices[s_idx], s_idx, tex_table, v_scale, collision_markers)
                    polys += struct.pack("<4HHBBH", v0, v1, v2, v3, tex_id, 0, 0, 0)
                    meta.append((s_idx, c, surf, v0, v1, v2, v3))
            return {"room": len(polys) // 14, "data": bytes(polys)}, meta

        c_lo, _ = build_strip_chunk([(0, 4), (4, 8)], 4.0)
        c_med, _ = build_strip_chunk([(0, 2), (2, 4), (4, 6), (6, 8)], 2.0)
        c_hi, hi_meta = build_strip_chunk([(r, r + 1) for r in range(SLICES_PER_BLOCK)], 1.0)
        c_lo_f = {"room": len(fence_lo_polys) // 14, "data": bytes(fence_lo_polys)} if fence_lo_polys else None
        c_med_f = {"room": len(fence_med_polys) // 14, "data": bytes(fence_med_polys)} if fence_med_polys else None
        c_hi_f = {"room": len(fence_hi_polys) // 14, "data": bytes(fence_hi_polys)} if fence_hi_polys else None

        road_vectors, rvec_index = [], {}
        polygon_road = bytearray()
        for s_idx, c, surf, v0, v1, v2, v3 in hi_meta:
            p0, p1, p2 = verts_3d[v0], verts_3d[v1], verts_3d[v2]
            if use_hill_mode:
                is_flat_col = (HSC_VERGE_L <= c <= HSC_MAIN_VR) if is_sc_block else (HC_VERGE_L <= c <= HC_VERGE_R)
            else:
                is_flat_col = (SC_C_VERGE_L <= c <= SC_C_MAIN_VR) if is_sc_block else (C_VERGE_L <= c <= C_VERGE_R)
            nrm = slices[s_idx]["normal"] if is_flat_col else v_norm(v_cross(v_sub(p1, p0), v_sub(p2, p0)), slices[s_idx]["normal"])
            fwd = slices[s_idx]["forward"]
            vec6 = (clamp_i16(nrm[0]), clamp_i16(nrm[1]), clamp_i16(nrm[2]),
                    clamp_i16(fwd[0]), clamp_i16(fwd[1]), clamp_i16(fwd[2]))
            if vec6 not in rvec_index:
                rvec_index[vec6] = len(road_vectors); road_vectors.append(vec6)
            polygon_road += bytes([rvec_index[vec6] & 0xFF, surf, 0, 0, 0, 0, 0, 0])

        road_data = b"".join(struct.pack("<6h", *v) for v in road_vectors)
        position_data = b"".join(struct.pack("<4H", s * b_quads, b_quads, 0xFFFF, 0xFFFF) for s in range(SLICES_PER_BLOCK))

        track["blocks"].append({
            "centre": centre, "bounding": bounding,
            "vertices": len(verts_3d), "hires": len(verts_3d),
            "lores": 3 * b_cols, "medres": 5 * b_cols, "dup": len(verts_3d), "object_vertices": 0,
            "vertex_data": vertex_data, "shading": shading_data, "neighbours": neighbours,
            "start_positions": b * SLICES_PER_BLOCK, "positions": SLICES_PER_BLOCK,
            "polygons": len(hi_meta), "road_vectors": len(road_vectors),
            "xobj": local_ref_idx, "polyobj": 0, "sounds": 0, "lights": 0,
            "position_data": position_data, "polygon_road": bytes(polygon_road), "road_data": road_data,
            "xobj_data": bytes(xobj_bytes), "polyobj_data": b"", "sound_data": b"", "light_data": b"",
            "chunks": [c_lo, c_lo_f, c_med, c_med_f, c_hi, c_hi_f, None],
            "polyobj_chunks": [None, None, None, None],
            "object_chunks": [obj_chunk, [], [], []],
        })

    if len(tex_table.blocks) > MAX_TEXBLOCKS:
        raise RuntimeError(f"Too many texblocks: {len(tex_table.blocks)} > {MAX_TEXBLOCKS}")
    track["lights"] = tex_table.blocks
    port_track.check(track)
    frd_bytes = port_track.write_nfs3(track)

    stopped = port_track.loader_reads(frd_bytes)
    if stopped != len(frd_bytes):
        raise RuntimeError(f"FRD loader_reads stopped at {stopped:#x} of {len(frd_bytes):#x}")
    arena_used = port_track.arena(track)
    if arena_used > int(port_track.ARENA * 0.85):
        raise RuntimeError(f"FRD exceeds 85% arena budget: {arena_used} / {port_track.ARENA}")
    port_track.read_nfs3(frd_bytes)

    return frd_bytes, {
        "blocks": blocks, "slices": n_slices, "objects": total_objs, "refxobj": global_obj_no,
        "texblocks": len(tex_table.blocks), "arena_used": arena_used,
        "arena_share": arena_used / port_track.ARENA, "placed": placed_summary,
    }


def build_col(slices: list[dict]) -> bytes:
    n = len(slices)
    blk0_size, blk1_size = 16, 8 + 36 * n
    total_size = 16 + 8 + blk0_size + blk1_size
    out = bytearray(b"COLL" + struct.pack("<III", 11, total_size, 2) + struct.pack("<2I", 8, 24))
    out += struct.pack("<IHH", blk0_size, 2, 1) + b"\x00" * 8
    out += struct.pack("<IHH", blk1_size, 15, n)
    for sl in slices:
        px, py, pz = sl["pos"]
        nx, ny, nz = sl["normal"]
        fx, fy, fz = sl["forward"]
        rx, ry, rz = sl["right"]
        lw, rw = sl["left_wall"], sl["right_wall"]
        mask = 0x1FC0
        sc = sl.get("shortcut")
        if sc is not None:
            div_w, sc_open, div_h, is_mouth = sc["div_w"], sc["sc_open"], sc["div_h"], sc["is_mouth"]
            sc_w = 2.0 * sc["road_half"] * sc_open
            sc_v = sc["verge"] * sc_open
            sc_r_edge = -lw - div_w
            sc_l_edge = sc_r_edge - 2.0 * sc_v - sc_w
            lw = min(120.0, -sc_l_edge)
            if is_mouth or div_h <= 0.2:
                mask = 0xFFFF
            else:
                # 16 bins across [-lw .. +rw]: bit 15 is leftmost (-lw), bit 0 is rightmost (+rw).
                total_w = lw + rw
                m = 0
                for bit in range(16):
                    b_left = -lw + (15 - bit) / 16.0 * total_w
                    b_right = -lw + (16 - bit) / 16.0 * total_w
                    in_sc = (b_right > sc_l_edge) and (b_left < sc_r_edge)
                    in_main = (b_right > -sl["left_wall"]) and (b_left < rw)
                    if in_sc or in_main:
                        m |= (1 << bit)
                mask = m if m else 0x1FC0
        b13 = 0x22  # 2 lanes left, 2 lanes right (matches native_ai_brain.cpp nibble decoding)
        b17 = min(127, max(4, int(round(lw if sc is not None else sl["road_half"]))))
        b1b = min(127, max(4, int(round(sl["road_half"]))))
        out += struct.pack("<3i", to_fixed16(px), to_fixed16(py), to_fixed16(pz))
        out += struct.pack("<HBB", mask, 0x11, 0)
        out += struct.pack("<4b", clamp_i8(nx), clamp_i8(ny), clamp_i8(nz), b13)
        out += struct.pack("<4b", clamp_i8(fx), clamp_i8(fy), clamp_i8(fz), b17)
        out += struct.pack("<4b", clamp_i8(rx), clamp_i8(ry), clamp_i8(rz), b1b)
        out += struct.pack("<2i", to_fixed16(lw), to_fixed16(rw))
    assert len(out) == total_size
    return bytes(out)


def build_speeds(slices: list[dict], reverse: bool = False) -> bytes:
    n = len(slices)
    ordered = list(reversed(slices)) if reverse else slices
    lat_grip, brake_dec, accel_acc, v_max, v_min = 19.5, 13.0, 9.0, 94.0, 22.0
    limits = [v_max if abs(sl["curvature"]) < 1e-4 else max(v_min, min(v_max, math.sqrt(lat_grip / abs(sl["curvature"])))) for sl in ordered]
    speeds = limits[:]
    for _ in range(2):
        for i in range(n - 1, -1, -1):
            nxt = (i + 1) % n
            speeds[i] = min(speeds[i], math.sqrt(speeds[nxt] ** 2 + 2.0 * brake_dec * ordered[i]["spacing"]))
    for _ in range(2):
        for i in range(n):
            prv = (i - 1) % n
            speeds[i] = min(speeds[i], math.sqrt(speeds[prv] ** 2 + 2.0 * accel_acc * ordered[prv]["spacing"]))
    out = bytearray()
    for p in range((n + 1) // 2):
        s0 = speeds[2 * p]
        s1 = speeds[2 * p + 1] if (2 * p + 1) < n else s0
        out.append(clamp_int(min(s0, s1), 1, 255))
    out.extend(b"\x70" * n)
    return bytes(out)


def _replace_hrz_section(text: str, marker_regex: str, replacement: str) -> str:
    pat = re.compile(rf"({marker_regex}\s*)([^\r\n/]+)", re.IGNORECASE)
    return pat.sub(rf"\g<1>{replacement}", text, count=1) if pat.search(text) else text


def apply_hrz_preset(src_path: Path, preset: dict | None, variant: str) -> str:
    text = src_path.read_text(encoding="latin-1")
    fog_pat = re.compile(r"(/\*Number of Dynamic Fog Regions\*/\s*)(.*?)(/\*Cloud Type)", re.DOTALL)
    if fog_pat.search(text):
        text = fog_pat.sub(r"\g<1>0,\r\n\r\n\g<3>", text, count=1)
    if not preset:
        return text
    is_night, is_wet = ("n" in variant), ("w" in variant)
    scale_rgb = lambda rgb, f: tuple(clamp_int(c * f, 0, 255) for c in rgb)
    sky_f = 0.22 if is_night else (0.72 if is_wet else 1.0)
    amb_f = 0.45 if is_night else (0.82 if is_wet else 1.0)

    if "fog_rgb" in preset:
        r, g, b = scale_rgb(preset["fog_rgb"], 0.28 if is_night else (0.90 if is_wet else 1.0))
        dens = clamp_int(preset.get("fog_density", 5) + (14 if is_wet else 0), 0, 95)
        text = _replace_hrz_section(text, r"/\*Fog Color.*?\*/", f"{r},{g},{b},\t{dens},\t{clamp_int(preset.get('fog_effect', 65), 0, 100)},")
    if "lightning" in preset and is_wet:
        text = _replace_hrz_section(text, r"/\*Has Lightning\?.*?\*/", f"{int(preset['lightning'][0])},{int(preset['lightning'][1])},")
    if "cloud_bright" in preset:
        cb, cv, nm = preset["cloud_bright"]
        cb = clamp_int(cb * (0.35 if is_night else 1.0), 0, 255)
        cv = clamp_int(cv * (0.35 if is_night else 1.0), 0, max(0, cb - 1))
        text = _replace_hrz_section(text, r"/\*Cloud bright.*?\*/", f"{cb},{cv},{int(nm)},")
    if "earth_top" in preset:
        r, g, b = scale_rgb(preset["earth_top"], sky_f)
        text = _replace_hrz_section(text, r"/\* r,g,b value at top of Gourad shaded EARTH area \*/", f"{r},{g},{b},")
    if "earth_base" in preset:
        r, g, b = scale_rgb(preset["earth_base"], sky_f)
        text = _replace_hrz_section(text, r"/\* r,g,b value at base of Gourad shaded EARTH area \*/", f"{r},{g},{b},")
    if "sky_top" in preset:
        r, g, b = scale_rgb(preset["sky_top"], sky_f)
        text = _replace_hrz_section(text, r"/\* r,g,b value at top of Gourad shaded SKY area \*/", f"{r},{g},{b},")
    if "sky_sun" in preset and "sky_opp" in preset:
        sr, sg, sb = scale_rgb(preset["sky_sun"], sky_f)
        opr, opg, opb = scale_rgb(preset["sky_opp"], sky_f)
        sky_base_pat = re.compile(r"(/\* r,g,b values for base of Gourad shaded SKY area \*/\s*)([^\r\n/]+)([^\r\n]*\r?\n)([^\r\n/]+)", re.IGNORECASE)
        if sky_base_pat.search(text):
            text = sky_base_pat.sub(rf"\g<1>{sr},{sg},{sb},\t\t\t\g<3>{opr},{opg},{opb},\t\t\t", text, count=1)
    if "weather_type" in preset:
        wt = int(preset["weather_type"]) if is_wet or int(preset.get("always_weather", 0)) else 0
        text = _replace_hrz_section(text, r"/\* type \*/", f"{wt},")
    if "ambient_rgb" in preset:
        ar, ag, ab = scale_rgb(preset["ambient_rgb"], amb_f)
        text = _replace_hrz_section(text, r"/\* Ambient Light Percentages.*?\*/", f"{ar},{ag},{ab},")
    return text


def render_preview(slices: list[dict], placed: list[dict], speeds_bytes: bytes, title: str, out_path: Path):
    w, h = 1280, 860
    img = Image.new("RGB", (w, h), (18, 22, 28))
    draw = ImageDraw.Draw(img)
    mx0, my0, mx1, my1 = 36, 52, w - 36, 610
    draw.rectangle([mx0, my0, mx1, my1], fill=(24, 30, 38), outline=(65, 76, 92), width=2)
    themes_used = ", ".join(sorted({s.get("theme", "alpine") for s in slices}))
    draw.text((38, 18), f"{title}  |  {len(slices)} slices ({len(slices)//8} blocks)  |  {slices[0]['total_len']:.0f} m  |  themes: {themes_used}  |  {len(placed)} objects", fill=(235, 240, 248))

    all_x, all_z = [sl["pos"][0] for sl in slices], [sl["pos"][2] for sl in slices]
    min_x, max_x, min_z, max_z = min(all_x) - 35, max(all_x) + 35, min(all_z) - 35, max(all_z) + 35
    scale = min((mx1 - mx0 - 40) / max(1.0, max_x - min_x), (my1 - my0 - 40) / max(1.0, max_z - min_z))
    cx, cy, mid_x, mid_z = 0.5 * (mx0 + mx1), 0.5 * (my0 + my1), 0.5 * (min_x + max_x), 0.5 * (min_z + max_z)
    to_px = lambda x, z: (cx + (x - mid_x) * scale, cy - (z - mid_z) * scale)

    n = len(slices)
    for i in range(n):
        s0, s1 = slices[i], slices[(i + 1) % n]
        # Draw gray shortcut ribbon if present on this slice
        if s0.get("shortcut") is not None and s1.get("shortcut") is not None:
            sc0, sc1 = s0["shortcut"], s1["shortcut"]
            def _sc_edges(slx, scx):
                sw = 2.0 * scx["road_half"] * scx["sc_open"]
                sv = scx["verge"] * scx["sc_open"]
                r_e = -slx["left_wall"] - scx["div_w"] - sv
                l_e = r_e - sw
                return l_e, r_e
            l0, r0 = _sc_edges(s0, sc0)
            l1, r1 = _sc_edges(s1, sc1)
            if r0 - l0 > 0.5:
                draw.polygon([
                    to_px(s0["pos"][0] + s0["right"][0] * l0, s0["pos"][2] + s0["right"][2] * l0),
                    to_px(s0["pos"][0] + s0["right"][0] * r0, s0["pos"][2] + s0["right"][2] * r0),
                    to_px(s1["pos"][0] + s1["right"][0] * r1, s1["pos"][2] + s1["right"][2] * r1),
                    to_px(s1["pos"][0] + s1["right"][0] * l1, s1["pos"][2] + s1["right"][2] * l1),
                ], fill=(156, 160, 168))
        road_col = (248, 198, 62) if s0.get("jump_marker") else THEMES.get(s0.get("theme", "alpine"), THEMES["alpine"])["preview_road"]
        draw.polygon([
            to_px(s0["pos"][0] - s0["right"][0] * s0["road_half"], s0["pos"][2] - s0["right"][2] * s0["road_half"]),
            to_px(s0["pos"][0] + s0["right"][0] * s0["road_half"], s0["pos"][2] + s0["right"][2] * s0["road_half"]),
            to_px(s1["pos"][0] + s1["right"][0] * s1["road_half"], s1["pos"][2] + s1["right"][2] * s1["road_half"]),
            to_px(s1["pos"][0] - s1["right"][0] * s1["road_half"], s1["pos"][2] - s1["right"][2] * s1["road_half"]),
        ], fill=road_col)
        for m0, m1, marked in ((-s0["left_wall"], -s1["left_wall"], s0["marker_left"]), (s0["right_wall"], s1["right_wall"], s0["marker_right"])):
            draw.line([to_px(s0["pos"][0] + s0["right"][0] * m0, s0["pos"][2] + s0["right"][2] * m0),
                       to_px(s1["pos"][0] + s1["right"][0] * m1, s1["pos"][2] + s1["right"][2] * m1)],
                      fill=(255, 82, 82) if marked else (175, 185, 200), width=2 if marked else 1)

    obj_cols = {"tree": (72, 210, 96), "oak_a": (46, 146, 56), "oak_b": (88, 186, 62),
                "sign": (248, 208, 48), "lamp": (240, 240, 160), "pillar": (150, 190, 255),
                "barrier": (255, 128, 64), "crate": (214, 152, 82), "arch": (255, 255, 255), "haystack": (242, 196, 68),
                "cow": (235, 235, 245), "corn": (176, 214, 72), "building": (165, 185, 225), "billboard": (248, 128, 168),
                "zeppelin": (130, 210, 255), "tunnel_section": (215, 110, 235), "grandstand": (235, 86, 180)}
    for o in placed:
        ox, oy = to_px(o["x"], o["z"])
        rr = 5 if o["type"] in ("arch", "cow", "haystack", "building") else 3
        draw.ellipse([ox - rr, oy - rr, ox + rr, oy + rr], fill=obj_cols.get(o["type"], (220, 220, 220)))

    for i in range(0, n, 40):
        px, py = to_px(slices[i]["pos"][0], slices[i]["pos"][2])
        draw.text((px + 4, py - 6), str(i), fill=(255, 255, 255) if i == 0 else (200, 212, 226))
    sx, sy = to_px(slices[0]["pos"][0], slices[0]["pos"][2])
    draw.ellipse([sx - 6, sy - 6, sx + 6, sy + 6], outline=(255, 255, 255), width=2)

    ex0, ey0, ex1, ey1 = 36, 636, w - 36, h - 32
    draw.rectangle([ex0, ey0, ex1, ey1], fill=(24, 30, 38), outline=(65, 76, 92), width=2)
    ys = [sl["pos"][1] for sl in slices]
    ymin, ymax = min(ys) - 2.0, max(ys) + 4.0
    draw.text((ex0 + 12, ey0 + 8), f"Elevation profile: {min(ys):.1f} m .. {max(ys):.1f} m  (gold = bank angle)", fill=(220, 228, 240))
    pts_elev, pts_bank = [], []
    for i, sl in enumerate(slices):
        x = ex0 + 18 + (i / max(1, n - 1)) * (ex1 - ex0 - 36)
        pts_elev.append((x, ey1 - 22 - ((sl["pos"][1] - ymin) / max(1.0, ymax - ymin)) * (ey1 - ey0 - 54)))
        pts_bank.append((x, (ey0 + ey1) * 0.52 - (sl["bank_deg"] / 20.0) * 48.0))
    draw.polygon([(pts_elev[0][0], ey1 - 22)] + pts_elev + [(pts_elev[-1][0], ey1 - 22)], fill=(44, 72, 92))
    draw.line(pts_elev, fill=(112, 206, 255), width=2)
    draw.line(pts_bank, fill=(244, 198, 72), width=2)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path)


def pick_slot(requested: str | None) -> Path:
    if requested:
        num = int(requested[3:]) if requested.startswith("trk") else int(requested)
        if num < GAME_TRACKS:
            raise SystemExit(f"Refusing to overwrite retail track slot trk{num:03d} (must be >= {GAME_TRACKS})")
        return TRACKS_DIR / f"trk{num:03d}"
    taken = {p.name for p in TRACKS_DIR.iterdir()} if TRACKS_DIR.is_dir() else set()
    for num in range(GAME_TRACKS, GAME_TRACKS + MOST_IMPORTED):
        if f"trk{num:03d}" not in taken:
            return TRACKS_DIR / f"trk{num:03d}"
    raise SystemExit("No free imported track slot available")


def expand_object_rules(spec: dict, slices: list[dict]) -> tuple[list[dict], list[str]]:
    """Keep ALL explicit user objects first, then fill auto-objects up to 460."""
    n = len(slices)
    explicit = list(spec.get("objects", []))
    warnings = []
    auto_list = []
    auto = spec.get("auto_objects", {})

    def _in_ranges(idx: int, ranges: list) -> bool:
        for rng in ranges:
            if len(rng) >= 2:
                a, b = int(rng[0]) % n, int(rng[1]) % n
                if (a <= idx <= b) if a <= b else (idx >= a or idx <= b):
                    return True
        return False

    if auto.get("tree_clusters"):
        import random as _rnd
        rng_t = _rnd.Random(int(auto.get("tree_seed", 4242)))
        species = list(auto.get("tree_types", ["oak_tall", "oak_spread", "birch", "beech", "spruce"]))
        exclude_ranges = list(auto.get("tree_exclude_slices", []))
        push_ranges = list(auto.get("tree_push_ranges", []))
        cluster_step = max(6, int(auto.get("cluster_step", 24)))
        for s in range(10, n - 10, cluster_step):
            for side_sign in (-1.0, 1.0):
                # ~78% chance of a lush grove on this side (leaves natural meadow clearings!)
                if rng_t.random() > 0.78:
                    continue
                center_s = (s + rng_t.randint(-4, 6)) % n
                if _in_ranges(center_s, exclude_ranges):
                    continue
                grove_size = rng_t.randint(3, 6)
                base_extra = rng_t.uniform(5.5, 22.0)
                for gi in range(grove_size):
                    idx_s = (center_s + rng_t.randint(-4, 4)) % n
                    if _in_ranges(idx_s, exclude_ranges):
                        continue
                    sl = slices[idx_s]
                    if side_sign < 0 and sl.get("shortcut") is not None:
                        wall = sl["left_wall"] + sl.get("sc_total_left", 0.0)
                    else:
                        wall = sl["left_wall"] if side_sign < 0 else sl["right_wall"]
                    eff_extra = max(4.2, min(46.0, base_extra + rng_t.uniform(-3.0, 14.0)))
                    for rng in push_ranges:
                        if len(rng) >= 3:
                            a, b, push_d = int(rng[0]) % n, int(rng[1]) % n, float(rng[2])
                            if (a <= idx_s <= b) if a <= b else (idx_s >= a or idx_s <= b):
                                eff_extra = max(eff_extra, push_d + rng_t.uniform(0.0, 12.0))
                    up_y = hill_height_at(sl, side_sign, eff_extra)
                    ttype = rng_t.choice(species)
                    sc = rng_t.uniform(0.82, 1.38)
                    auto_list.append({
                        "type": ttype, "slice": idx_s,
                        "across": round(side_sign * (wall + eff_extra), 2),
                        "up": round(up_y - 0.35, 2),
                        "scale": round(sc, 2),
                    })
        # Background 3D forest strips along hill crests for lush continuous woodland depth!
        if auto.get("forest_strips"):
            strip_step = max(14, int(auto.get("forest_strip_step", 48)))
            for s in range(18, n - 18, strip_step):
                for side_sign in (-1.0, 1.0):
                    idx_s = (s + (0 if side_sign < 0 else strip_step // 2)) % n
                    if _in_ranges(idx_s, exclude_ranges):
                        continue
                    sl = slices[idx_s]
                    if side_sign < 0 and sl.get("shortcut") is not None:
                        wall = sl["left_wall"] + sl.get("sc_total_left", 0.0)
                    else:
                        wall = sl["left_wall"] if side_sign < 0 else sl["right_wall"]
                    eff_extra = 28.0
                    for rng in push_ranges:
                        if len(rng) >= 3:
                            a, b, push_d = int(rng[0]) % n, int(rng[1]) % n, float(rng[2])
                            if (a <= idx_s <= b) if a <= b else (idx_s >= a or idx_s <= b):
                                eff_extra = max(eff_extra, push_d + 16.0)
                    up_y = hill_height_at(sl, side_sign, eff_extra)
                    auto_list.append({
                        "type": "forest_strip", "slice": idx_s,
                        "across": round(side_sign * (wall + eff_extra), 2),
                        "up": round(up_y - 0.5, 2),
                        "yaw": 90.0,
                        "scale": 1.05,
                    })
    elif auto.get("trees"):
        step = max(2, int(auto.get("tree_step", 14)))
        extra = float(auto.get("tree_offset", 4.5))
        tree_types = list(auto.get("tree_types", ["tree"]))
        exclude_ranges = list(auto.get("tree_exclude_slices", []))
        push_ranges = list(auto.get("tree_push_ranges", []))
        second_row = bool(auto.get("tree_second_row", False))
        second_offset = float(auto.get("tree_second_offset", 16.0))
        second_step = max(4, int(auto.get("tree_second_step", step * 2)))
        for s in range(0, n, step):
            if s < 6 or s > n - 6:
                continue
            for idx_s, sign in ((s, -1.0), ((s + step // 2) % n, 1.0)):
                if _in_ranges(idx_s, exclude_ranges):
                    continue
                sl = slices[idx_s]
                # On shortcut slices, push left-side trees past the outer shortcut wall!
                if sign < 0 and sl.get("shortcut") is not None:
                    wall = sl["left_wall"] + sl.get("sc_total_left", 0.0)
                else:
                    wall = sl["left_wall"] if sign < 0 else sl["right_wall"]
                eff_extra = extra + (4.0 * (((s * 3 + (1 if sign > 0 else 0)) % 3) / 2.0) if second_row else 0.0)
                for rng in push_ranges:
                    if len(rng) >= 3:
                        a, b, push_d = int(rng[0]) % n, int(rng[1]) % n, float(rng[2])
                        if (a <= idx_s <= b) if a <= b else (idx_s >= a or idx_s <= b):
                            eff_extra = max(eff_extra, push_d)
                skirt_w = sl.get("skirt_left" if sign < 0 else "skirt_right", 35.0)
                outer_y = skirt_height_delta(sl.get("style", "canyon"), sl["wall_height"])
                t_skirt = max(0.0, min(1.0, eff_extra / max(1.0, skirt_w)))
                up_y = sl["wall_height"] + (outer_y - sl["wall_height"]) * t_skirt
                sc = 0.88 + 0.36 * (((s * (7 if sign < 0 else 11)) % 5) / 4.0)
                ttype = tree_types[(idx_s // max(1, step // 2) + (0 if sign < 0 else 1)) % len(tree_types)]
                auto_list.append({"type": ttype, "slice": idx_s, "across": sign * (wall + eff_extra), "up": round(up_y, 2), "scale": round(sc, 2)})
        if second_row:
            for s in range(step // 3, n, second_step):
                if s < 8 or s > n - 8:
                    continue
                for idx_s, sign in ((s, -1.0), ((s + second_step // 2) % n, 1.0)):
                    if _in_ranges(idx_s, exclude_ranges):
                        continue
                    sl = slices[idx_s]
                    if sign < 0 and sl.get("shortcut") is not None:
                        wall = sl["left_wall"] + sl.get("sc_total_left", 0.0)
                    else:
                        wall = sl["left_wall"] if sign < 0 else sl["right_wall"]
                    eff_extra = second_offset + 6.0 * (((s * 5 + (2 if sign > 0 else 0)) % 4) / 3.0)
                    for rng in push_ranges:
                        if len(rng) >= 3:
                            a, b, push_d = int(rng[0]) % n, int(rng[1]) % n, float(rng[2])
                            if (a <= idx_s <= b) if a <= b else (idx_s >= a or idx_s <= b):
                                eff_extra = max(eff_extra, push_d + 8.0)
                    skirt_w = sl.get("skirt_left" if sign < 0 else "skirt_right", 35.0)
                    outer_y = skirt_height_delta(sl.get("style", "canyon"), sl["wall_height"])
                    t_skirt = max(0.0, min(1.0, eff_extra / max(1.0, skirt_w)))
                    up_y = sl["wall_height"] + (outer_y - sl["wall_height"]) * t_skirt
                    sc = 1.05 + 0.35 * (((s * (13 if sign < 0 else 17)) % 5) / 4.0)
                    ttype = tree_types[(idx_s + (1 if sign < 0 else 0)) % len(tree_types)]
                    auto_list.append({"type": ttype, "slice": idx_s, "across": sign * (wall + eff_extra), "up": round(up_y, 2), "scale": round(sc, 2)})
    if auto.get("corner_signs"):
        step = max(2, int(auto.get("sign_step", 8)))
        thresh = float(auto.get("sign_curvature", 0.011))
        for s in range(0, n, step):
            sl = slices[s]
            k = sl["curvature"]
            if k > thresh:
                auto_list.append({"type": "sign", "slice": s, "across": -(sl["left_wall"] - 1.2), "yaw": 12.0, "scale": 1.0})
            elif k < -thresh:
                auto_list.append({"type": "sign", "slice": s, "across": (sl["right_wall"] - 1.2), "yaw": 168.0, "scale": 1.0})
    if auto.get("lamps"):
        step = max(2, int(auto.get("lamp_step", 10)))
        span = auto.get("lamp_slices", [n - 30, n + 40])
        for s in range(int(span[0]), int(span[1]), step):
            sl = slices[s % n]
            auto_list.append({"type": "lamp", "slice": s % n, "across": -(sl["road_half"] + 1.4), "scale": 1.0})
            auto_list.append({"type": "lamp", "slice": s % n, "across": (sl["road_half"] + 1.4), "scale": 1.0})

    cap = int(auto.get("object_cap", 460))
    if len(explicit) >= cap:
        warnings.append(f"{len(explicit)} explicit objects reached the {cap} cap; auto-objects skipped.")
        return explicit, warnings
    room = cap - len(explicit)
    if len(auto_list) > room:
        warnings.append(f"Trimmed auto-objects from {len(auto_list)} to {room} to keep all {len(explicit)} user objects.")
        auto_list = auto_list[:room]
    return explicit + auto_list, warnings


def build_track_from_spec(
    spec: dict,
    out_dir: Path | None = None,
    slot: str | None = None,
    name_override: str | None = None,
    preview_path: Path | None = None,
    write_texturepack: bool = True,
    overwrite_texturepack: bool = False,
    collision_markers_override: bool | None = None,
    dry_run: bool = False,
    source_label: str = "build_track.py",
) -> dict:
    name = (name_override or spec.get("name") or "Custom Track")[:NAME_MOST]
    blocks = max(8, int(spec.get("blocks", 68)))
    base = resolve_base_slot(spec.get("base", 0))
    horizon_slot = resolve_base_slot(spec.get("horizon", base))
    horizon_image = spec.get("horizon_image")
    bn = f"{base:02x}"
    base_dir = TRACKS_DIR / f"trk{base:03d}"
    collision_markers = (
        bool(collision_markers_override)
        if collision_markers_override is not None
        else bool(spec.get("collision_markers", True))
    )

    slices = sample_closed_spline(spec["control_points"], blocks, spec.get("jumps", []),
                                  spec.get("paint", []), spec.get("sculpt", []), spec.get("shortcuts", []))
    used_themes = {s.get("theme", "alpine") for s in slices}
    objects_spec, warnings = expand_object_rules(spec, slices)
    extra_tex = collect_custom_prop_textures(objects_spec) + collect_painted_textures(slices)
    spec_mats = spec.get("materials", {})

    horizon_panels = load_horizon_panels(horizon_slot, horizon_image)
    imgs_128, mat_map = build_material_library(spec_mats, used_themes, extra_tex, COL_TEX_SIZE)
    qfs_bytes, qfs_hashes = build_qfs(horizon_panels, imgs_128)
    frd_bytes, stats = build_frd(slices, blocks, mat_map, objects_spec, collision_markers)
    col_bytes = build_col(slices)

    max_jump = max((float(j.get("height", 0.0)) for j in spec.get("jumps", [])), default=0.0)
    sim_ceiling = max(65.0, max_jump * 4.5) if max_jump > 0 else 10.0
    simhts_bytes = struct.pack(f"<{len(slices)}f", *([sim_ceiling] * len(slices)))
    speedsf_bytes = build_speeds(slices, reverse=False)
    speedsr_bytes = build_speeds(slices, reverse=True)

    preset_name = spec.get("atmosphere")
    preset = dict(ATMOSPHERE_PRESETS[preset_name]) if preset_name in ATMOSPHERE_PRESETS else {}
    if isinstance(spec.get("hrz"), dict):
        preset.update(spec["hrz"])
    if spec.get("weather") in ("dry", "rain", "snow"):
        wmap = {"dry": 0, "rain": 1, "snow": 2}
        preset["weather_type"] = wmap[spec["weather"]]
        if wmap[spec["weather"]] > 0:
            preset["always_weather"] = 1
    hrz_payload = preset if preset else None

    if preview_path:
        render_preview(slices, stats["placed"], speedsf_bytes, name, preview_path)

    target_dir = None
    if not dry_run:
        target_dir = out_dir if out_dir else pick_slot(slot)
        target_dir.mkdir(parents=True, exist_ok=True)
        for old_pat in ("tr??.frd", "tr??.col", "tr???*.qfs", "3tr??*.hrz", "tr????*.can"):
            for old_f in target_dir.glob(old_pat):
                old_f.unlink()

        (target_dir / f"tr{bn}.frd").write_bytes(frd_bytes)
        (target_dir / f"tr{bn}.col").write_bytes(col_bytes)
        (target_dir / "simhts.dat").write_bytes(simhts_bytes)
        write_buildings(objects_spec, slices, target_dir)
        (target_dir / "speedsf.bin").write_bytes(speedsf_bytes)
        (target_dir / "speedsr.bin").write_bytes(speedsr_bytes)
        for suffix in ("0.qfs", "1.qfs", "0_8.qfs", "1_8.qfs"):
            (target_dir / f"tr{bn}{suffix}").write_bytes(qfs_bytes)
        for variant in ("", "n", "w", "nw"):
            hname = f"3tr{bn}{variant}.hrz"
            src_h = base_dir / hname
            if src_h.exists():
                (target_dir / hname).write_text(apply_hrz_preset(src_h, hrz_payload, variant), encoding="latin-1")
        if (base_dir / "sky.fsh").exists():
            shutil.copy2(base_dir / "sky.fsh", target_dir / "sky.fsh")
        for can_src in base_dir.glob(f"tr{bn}*.can"):
            shutil.copy2(can_src, target_dir / can_src.name)

        ini = configparser.ConfigParser(interpolation=None)
        ini["track"] = {"name": name, "base": str(base), "source": source_label, "road": hashlib.sha1(frd_bytes).hexdigest()}
        with open(target_dir / "track.ini", "w", encoding="utf-8") as handle:
            ini.write(handle)

        if write_texturepack:
            imgs_hi, _ = build_material_library(spec_mats, used_themes, extra_tex, TEXPACK_SIZE)
            TEXPACK_DIR.mkdir(parents=True, exist_ok=True)
            # qfs_hashes excludes HOR1..HOR8 (slots 0..7) so retail horizons are never overridden.
            for (side, digest), img_hi in zip(qfs_hashes, imgs_hi):
                tp_path = TEXPACK_DIR / f"{side}_{digest:08x}.png"
                if overwrite_texturepack or not tp_path.exists():
                    img_hi.save(tp_path)

    ys = [s["pos"][1] for s in slices]
    mat_hashes = {
        mat_name: f"{qfs_hashes[idx - HORIZON_SLOTS][0]}_{qfs_hashes[idx - HORIZON_SLOTS][1]:08x}.png"
        for mat_name, (idx, _) in mat_map.items()
        if idx >= HORIZON_SLOTS
    }
    return {
        "name": name, "base": base, "base_name": SKYBOX_NAMES[base],
        "horizon": horizon_slot, "horizon_name": SKYBOX_NAMES[horizon_slot],
        "out_dir": str(target_dir) if target_dir else None,
        "blocks": blocks, "slices": len(slices),
        "loop_m": slices[0]["total_len"], "spacing_m": slices[0]["spacing"],
        "min_y": min(ys), "max_y": max(ys), "max_bank": max(abs(s["bank_deg"]) for s in slices),
        "themes": sorted(used_themes),
        "textures": HORIZON_SLOTS + len(imgs_128), "qfs_bytes": len(qfs_bytes),
        "frd_bytes": len(frd_bytes), "col_bytes": len(col_bytes),
        "texblocks": stats["texblocks"], "objects": stats["objects"],
        "arena_used": stats["arena_used"], "arena_total": port_track.ARENA,
        "arena_share": stats["arena_share"], "placed": stats["placed"],
        "warnings": warnings,
        "mat_hashes": mat_hashes,
    }


def main():
    parser = argparse.ArgumentParser(description="Build a custom NFS3 track (v2.1) from a JSON specification.")
    parser.add_argument("spec", type=Path, help="Track JSON spec file")
    parser.add_argument("--slot", help="Target track folder (e.g. trk012 or 12; must be >= 9)")
    parser.add_argument("--name", help="Override display name in track.ini")
    parser.add_argument("--out", type=Path, help="Explicit output directory (overrides --slot)")
    parser.add_argument("--preview", type=Path, help="Write top-down + elevation preview PNG")
    parser.add_argument("--no-texturepack", action="store_true", help="Skip 512px PNG overrides in gamedata/texturepack/")
    parser.add_argument("--overwrite-texturepack", action="store_true", help="Overwrite existing texturepack PNGs")
    parser.add_argument("--no-collision-markers", action="store_true", help="Disable chevron collision marker walls")
    parser.add_argument("--dry-run", action="store_true", help="Validate in memory without writing files")
    args = parser.parse_args()

    spec = json.loads(args.spec.read_text(encoding="utf-8"))
    res = build_track_from_spec(
        spec, out_dir=args.out, slot=args.slot, name_override=args.name, preview_path=args.preview,
        write_texturepack=not args.no_texturepack, overwrite_texturepack=args.overwrite_texturepack,
        collision_markers_override=False if args.no_collision_markers else None,
        dry_run=args.dry_run, source_label=f"build_track.py:{args.spec.name}",
    )
    print(f"[BUILD] {res['name']}: {res['blocks']} blocks ({res['slices']} slices), base={res['base']} ({res['base_name']}), horizon={res['horizon']} ({res['horizon_name']})")
    print(f"[BUILD] loop={res['loop_m']:.1f} m, slice={res['spacing_m']:.2f} m, altitude={res['min_y']:.1f}..{res['max_y']:.1f} m, max_bank={res['max_bank']:.1f} deg, themes={','.join(res['themes'])}")
    print(f"[BUILD] QFS={res['textures']} textures (8 HOR + {res['textures']-8} track, {res['qfs_bytes']} B), FRD={res['frd_bytes']} B (arena {res['arena_used']}/{res['arena_total']} = {res['arena_share']:.1%}, texblocks {res['texblocks']}/{MAX_TEXBLOCKS}, {res['objects']} objects), COL={res['col_bytes']} B")
    for mk in ("oak_a", "oak_b", "oak_tall", "oak_spread", "birch", "beech", "spruce", "forest_strip",
               "house_fachwerk_a", "house_fachwerk_b", "house_fachwerk_inn",
               "house_german_mod_1", "house_german_mod_2", "house_german_mod_3", "house_german_mod_4",
               "fence_metal_cutout"):
        if mk in res.get("mat_hashes", {}):
            print(f"[BUILD] hash {mk} -> {res['mat_hashes'][mk]}")
    for w in res["warnings"]:
        print(f"[WARN] {w}")
    if args.preview:
        print(f"[BUILD] preview written: {args.preview}")
    print(f"[BUILD] track written to {res['out_dir']}" if res["out_dir"] else "[BUILD] dry run complete — nothing written")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
