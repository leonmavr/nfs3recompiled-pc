#!/usr/bin/env python3
"""A loading screen for an added track: the view from its start line, and over it the track's
height map -- the land beside the road alone, see-through everywhere else -- in the frame of
the game's own loading screens, with the track's name.

    python3 tools/make_loading_screen.py trk014            # one track, or several
    python3 tools/make_loading_screen.py --all             # every added track without a screen of its own
    python3 tools/make_loading_screen.py trk014 --back 20 --side 3 --up 3    # another place to look from

Writes tB_00.qfs (B the track's base) into the track's folder, which the game shows in place of
the base's (native_track_imports.cpp); --out DIR writes it there instead, --preview DIR a .png
of it as well.  Run it again whenever the track is built again.  A screen that came with an
imported track (Mystic Peaks) is left alone unless --force.

The view is taken by the game itself: a race on the track with no window (NFS_AUTORACE,
NFS_HEADLESS), the camera put behind the start line (NFS_VIEW_FROM) and one frame kept
before the HUD is drawn (NFS_WORLD_DUMP).  So the game has to be built first; --game and
--gamedir say which one (build/nfs3hp, build/game).  Needs numpy, Pillow and a C++ compiler.
"""
import argparse
import configparser
import math
import os
import struct
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from build_track import encode_refpack, read_fsh  # noqa: E402

TRACKS = ROOT / "gamedata" / "tracks"
SLIDES = ROOT / "fedata" / "art" / "slides"
FONT = ROOT / "assets" / "fonts" / "NFSVelocity.ttf"
SIZE = (640, 480)
VIEW = (0, 60, 640, 386)          # where the game's own screens have their picture
MAP = (236, 72, 626, 376)         # and the map in it, as on theirs: to the right
FINE = 3                          # the map is drawn this many times larger, then made smaller
FADE = 4                          # pixels, the land's edges'
MARK = b"nfs3-loading"            # at the file's end: made here, so it may be made again
BACK, SIDE, UP = 14.0, 0.0, 2.2   # metres from the start line's middle: behind it, right of it, over it
# Tracks whose start line is elsewhere, or not in the road's middle.
VIEWS = {"Proving Grounds": (12.0, 4.0, 2.2), "Autumn Valley Speedway": (30.0, 0.0, 2.2)}
BLUE, HUE, VIGNETTE = (0.55, 0.85, 1.45), 0.65, 0.85   # the view's tint, how much of it, how dark its corners
AHEAD = 70.0                      # metres past the line: what is looked at


def track_ini(folder):
    ini = configparser.ConfigParser()
    ini.read(folder / "track.ini", encoding="utf-8")
    return ini["track"]["name"], int(ini["track"]["base"])


def road_nodes(col):
    data = col.read_bytes()
    for t in range(struct.unpack_from("<I", data, 12)[0]):
        at = 16 + struct.unpack_from("<I", data, 16 + 4 * t)[0]
        kind, count = struct.unpack_from("<2H", data, at + 4)
        if kind == 15:
            return [[v / 65536 for v in struct.unpack_from("<3i", data, at + 8 + 36 * i)] for i in range(count)]
    raise SystemExit(f"{col}: no road in it")


def start_view(folder, name, args, work):
    """The picture from behind the start line, as the game draws it by day."""
    back, side, up = VIEWS.get(name, (BACK, SIDE, UP))
    back, side, up = (a if a is not None else b for a, b in ((args.back, back), (args.side, side), (args.up, up)))
    road = road_nodes(next(folder.glob("tr0?.col")))
    start, far = road[0], next(p for p in road if math.dist(p, road[0]) >= AHEAD)
    length = math.hypot(far[0] - start[0], far[2] - start[2])
    fx, fz = (far[0] - start[0]) / length, (far[2] - start[2]) / length
    eye = (start[0] - fx * back + fz * side, start[1] + up, start[2] - fz * back - fx * side)
    to = (far[0] + fz * side, far[1] + up, far[2] - fx * side)
    env = dict(os.environ, NFS_AUTORACE="1", NFS_AUTORACE_TRACK=folder.name, NFS_AUTORACE_TIME="day",
               NFS_AUTORACE_WEATHER="dry", NFS_AUTORACE_LIMIT="60", NFS_AUTORACE_RESULT=str(work / "race.json"),
               NFS_HEADLESS="1", NFS_VOLUME="0", NFS_WINDOW="2560x1440", NFS_FULLSCREEN="off",
               NFS_LEAVES="0", NFS_PARTICLES="0", NFS_TYRE_SMOKE="0", NFS_MOTION_BLUR="0",
               NFS_WORLD_DUMP=str(work), NFS_VIEW_FROM=" ".join(f"{v:.3f}" for v in (*eye, *to)))
    picture, log = work / "frame-00000.bmp", work / "game.log"
    picture.unlink(missing_ok=True)
    with open(log, "w") as out:
        game = subprocess.Popen([str(args.game.resolve()), str(args.gamedir.resolve())],
                                cwd=args.game.resolve().parent, env=env, stdout=out, stderr=subprocess.STDOUT)
        try:
            limit = time.time() + 180
            while not picture.exists() and game.poll() is None and time.time() < limit:
                time.sleep(0.2)
            time.sleep(0.5)       # the file whole
        finally:
            if game.poll() is None:
                game.kill()       # nothing of an automatic race is kept
            game.wait()
    if not picture.exists():
        raise SystemExit(f"{name}: the game gave no picture (built with NFS_WORLD_DUMP?); its last lines:\n"
                         + "\n".join(log.read_text(errors="replace").splitlines()[-8:]))
    return Image.open(picture).convert("RGB")


def height_map(folder, work):
    """The land and the road, RGBA, as large as it fits in MAP."""
    tool = work.parent / "height_map"
    if not tool.exists():
        subprocess.run([os.environ.get("CXX", "g++"), "-O2", "-std=c++20", f"-I{ROOT / 'src/nfs3hp'}",
                        str(ROOT / "tools/height_map.cpp"), str(ROOT / "src/nfs3hp/native_height_map.cpp"),
                        "-o", str(tool)], check=True)
    stem = next(folder.glob("tr0?.frd")).with_suffix("")
    bmp = work / "map.bmp"

    def draw(width):
        subprocess.run([str(tool), str(stem), str(bmp), str(width), "--clear", "--road", str(3 * FINE),
                        "--step", "20"], check=True, stdout=subprocess.DEVNULL)
        raw = bmp.read_bytes()
        w, h = struct.unpack_from("<2i", raw, 18)
        return Image.frombytes("RGBA", (w, abs(h)), raw[54:], "raw", "BGRA")

    room = ((MAP[2] - MAP[0]) * FINE, (MAP[3] - MAP[1]) * FINE)
    picture = draw(room[0])
    box = picture.getbbox()
    scale = min(room[0] / (box[2] - box[0]), room[1] / (box[3] - box[1]))
    picture = draw(int(room[0] * scale))
    picture = picture.crop(picture.getbbox())
    return fade(picture.resize((max(1, picture.width // FINE), max(1, picture.height // FINE)), Image.LANCZOS))


def fade(relief):
    """The land's outer edges fading away over some FADE pixels, the road whole."""
    pad = 3 * FADE
    whole = Image.new("L", (relief.width + 2 * pad, relief.height + 2 * pad))
    whole.paste(relief.getchannel("A"), (pad, pad))
    soft = whole.filter(ImageFilter.GaussianBlur(FADE / 2)).crop((pad, pad, pad + relief.width, pad + relief.height))
    inside = np.clip((np.asarray(soft, float) / 255 - 0.45) / 0.5, 0, 1)      # about a half at the edge itself
    inside = inside * inside * (3 - 2 * inside)
    rgba = np.asarray(relief, float)
    road = Image.fromarray(np.uint8(np.clip((rgba[..., 0] - rgba[..., 2]) * 2, 0, 255)))   # orange, the land being grey
    road = np.asarray(road.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(0.6)), float) / 255
    faded = relief.copy()
    faded.putalpha(Image.fromarray(np.uint8(rgba[..., 3] * np.maximum(inside, road))))
    return faded


def frame():
    """The game's own screens without their picture and name."""
    data, records = read_fsh((SLIDES / "t7_00.qfs").read_bytes())
    at = data.index(b"SHPI") + struct.unpack_from("<I", data, 20)[0] + 16
    v = np.frombuffer(data, "<u2", SIZE[0] * SIZE[1], at).reshape(SIZE[1], SIZE[0])
    rgb = np.stack([(v >> 11) * 255 // 31, (v >> 5 & 63) * 255 // 63, (v & 31) * 255 // 31], -1).astype(np.uint8)
    rgb[:VIEW[1]] = rgb[:VIEW[1], 8:9]      # the name is at the right: the left edge carried across
    return Image.fromarray(rgb)


def title(name, size):
    """The name's letters, their foot at the picture's; a # drawn here, the font having none."""
    font = ImageFont.truetype(str(FONT), size)
    _, top, _, foot = font.getbbox("H")
    tall, lean = foot - top, 0.22
    picture = Image.new("L", (int(size * (len(name) + 1)), tall))
    pen, x = ImageDraw.Draw(picture), 0.0
    for letter in name:
        if letter != "#":
            pen.text((x, -top), letter, 255, font)
            x += font.getlength(letter)
            continue
        wide, thick = tall * 0.80, tall * 0.15
        slant = lambda u, v: (x + u + (tall - v) * lean, v)   # noqa: E731
        for u in (wide * 0.22, wide * 0.62):
            pen.polygon([slant(u, 0), slant(u + thick * 1.2, 0), slant(u + thick * 1.2, tall), slant(u, tall)], 255)
        for v in (tall * 0.24, tall * 0.61):
            pen.polygon([slant(0, v), slant(wide, v), slant(wide, v + thick), slant(0, v + thick)], 255)
        x += wide + tall * 0.16
    return picture.crop((0, 0, picture.getbbox()[2], tall))


def compose(view, relief, name):
    left, top, right, bottom = VIEW
    width, height = right - left, bottom - top
    # The view's middle, a little more of the road's side than the sky's, brought up to a photograph's light.
    tall = round(view.width * height / width)
    cut = round((view.height - tall) * 0.45)
    view = view.crop((0, cut, view.width, cut + tall)).resize((width, height), Image.LANCZOS)
    bright = np.percentile(np.asarray(view).max(-1), 98)      # its strongest colour: a blue sky stays blue
    pixels = np.clip(np.asarray(view, float) / max(bright, 60.0) * 0.96, 0, 1)
    middle = float(np.median(pixels.mean(-1)))
    pixels = pixels ** np.clip(math.log(0.40) / math.log(max(middle, 0.02)), 0.6, 1.0)
    # A blue hue, and its edges darker: the map, laid over it after, keeps its own colours.
    grey = pixels @ (0.30, 0.59, 0.11)
    pixels += (grey[..., None] * BLUE - pixels) * HUE
    across, down = np.meshgrid(np.linspace(-1, 1, width), np.linspace(-1, 1, height))
    away = np.clip((np.hypot(across, down) - 0.45) / (math.sqrt(2) - 0.45), 0, 1)
    pixels = np.clip(pixels * (1 - VIGNETTE * away ** 1.3)[..., None], 0, 1)
    screen = frame()
    screen.paste(Image.fromarray((pixels * 255).astype(np.uint8)), (left, top))

    at = (MAP[2] - relief.width - (MAP[2] - MAP[0] - relief.width) // 2, MAP[1] + (MAP[3] - MAP[1] - relief.height) // 2)
    whole = Image.new("L", SIZE)
    whole.paste(relief.getchannel("A"), at)
    # A soft dark edge, so the land stands off the view; only just round it.
    shade = whole.filter(ImageFilter.MaxFilter(3)).filter(ImageFilter.GaussianBlur(4)).point(lambda a: int(a * 0.75))
    shade.paste(0, (0, 0, SIZE[0], top))
    shade.paste(0, (0, bottom, *SIZE))
    screen.paste((0, 0, 0), (0, 0), shade)
    screen.paste(relief, at, relief)

    # The name, as the game's: yellow, its foot on the picture's upper edge, to the right.
    big, size = 4, 27
    while title(name, size * big).width > 420 * big:
        size -= 1
    text = title(name, size * big)
    letters = Image.new("L", (SIZE[0] * big, 90 * big))
    letters.paste(text, (610 * big - text.width, 68 * big - text.height))
    letters = letters.resize((SIZE[0], 90), Image.LANCZOS)
    dark = Image.new("L", SIZE)
    dark.paste(letters, (2, 2))
    screen.paste((0, 0, 0), (0, 0), dark.filter(ImageFilter.GaussianBlur(1.5)))
    ramp = np.linspace(0, 1, 24)[:, None] * (np.array((206, 172, 32)) - (252, 232, 84)) + (252, 232, 84)
    colour = np.repeat(np.vstack([np.repeat(ramp[:1], 46, 0), ramp, np.repeat(ramp[-1:], 20, 0)])[:, None], SIZE[0], 1)
    screen.paste(Image.fromarray(colour.astype(np.uint8)), (0, 0), letters)
    return screen


def slide(screen):
    """The .qfs: one 640 x 480 picture, 16 bits a pixel, as the game's own."""
    rgb = np.asarray(screen, np.int32)
    spread = (np.array([[0, 8, 2, 10], [12, 4, 14, 6], [3, 11, 1, 9], [15, 7, 13, 5]]) + 0.5) / 16   # no bands in a sky
    spread = np.tile(spread, (SIZE[1] // 4, SIZE[0] // 4))
    r, g, b = (np.minimum((rgb[..., k] * most / 255 + spread).astype(int), most) for k, most in ((0, 31), (1, 63), (2, 31)))
    pixels = (r << 11 | g << 5 | b).astype("<u2").tobytes()
    head = b"SHPI" + struct.pack("<2I", 24 + 16 + len(pixels), 1) + b"GIMX" + b"back" + struct.pack("<I", 24)
    return encode_refpack(head + struct.pack("<I2H4H", 0x78, *SIZE, 0, 0, 0, 0) + pixels) + MARK


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("tracks", nargs="*", help="folders of gamedata/tracks: trk014")
    parser.add_argument("--all", action="store_true", help="every added track, but those that brought their own screen")
    parser.add_argument("--game", type=Path, default=ROOT / "build" / "nfs3hp")
    parser.add_argument("--gamedir", type=Path, default=ROOT / "build" / "game")
    parser.add_argument("--back", type=float, help=f"metres behind the start line ({BACK:g})")
    parser.add_argument("--side", type=float, help=f"metres to the right of the road's line ({SIDE:g})")
    parser.add_argument("--up", type=float, help=f"metres over the road ({UP:g})")
    parser.add_argument("--out", type=Path, help="write the screens there, not into the tracks' folders")
    parser.add_argument("--preview", type=Path, help="a folder for a .png of each")
    parser.add_argument("--force", action="store_true", help="also over a screen the track brought with it")
    args = parser.parse_args()
    folders = [TRACKS / t for t in args.tracks]
    if args.all:
        folders = sorted(f.parent for f in TRACKS.glob("trk*/track.ini"))
    if not folders:
        parser.error("which track? trk0NN, or --all")
    with tempfile.TemporaryDirectory() as temporary:
        for folder in folders:
            if not (folder / "track.ini").exists():
                raise SystemExit(f"{folder}: not an added track (no track.ini)")
            name, base = track_ini(folder)
            own = folder / f"t{base}_00.qfs"
            target = args.out / folder.name / own.name if args.out else own
            if own.exists() and not own.read_bytes().endswith(MARK) and not args.force:
                print(f"{folder.name} {name}: has a loading screen of its own, left alone")
                continue
            work = Path(temporary) / folder.name
            work.mkdir()
            screen = compose(start_view(folder, name, args, work), height_map(folder, work), name)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(slide(screen))
            if args.preview:
                args.preview.mkdir(parents=True, exist_ok=True)
                screen.save(args.preview / f"{folder.name}.png")
            print(f"{folder.name} {name}: {target}")


if __name__ == "__main__":
    main()
