#!/usr/bin/env python3
"""Raceway #3's own pictures (and #4's, the red ones): canyon rock and ground of its two climates, sand over the road, concrete, signs.

    python3 tools/make_desert_textures.py /tmp/look      # write them as PNGs, to look at

build_desert_track.py makes them as it builds, the ones it uses.  All from Poly Haven's
photographs (CC0, assets/textures/): cliff_side is the dry side's red strata, marble_cliff_03
the wetter side's ochre rock, gravelly_sand, sandy_gravel_02 and forrest_ground_03 (fallen pine
needles) the ground, asphalt_pit_lane the road, concrete_wall_008 the bridge's concrete.  The
noise, the ragged edges and the lettering are make_canyon_textures.py's: every picture has a
size in metres and wraps round, so one's edge is the next one's.
"""
import sys
from functools import lru_cache
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy.spatial import cKDTree

sys.path.insert(0, str(Path(__file__).resolve().parent))
from make_canyon_textures import (  # noqa: E402
    LUMA, blur, lettered, mix, noise, photo, picture, step, timber)

TILE = 12.0                      # metres a rock or ground picture is, each way: two slices of road
FRINGE = (12.0, 2.6)             # sand run up against a rock's foot: along, high
CREEP = (24.0, 5.0)              # sand run out over the asphalt: along, across
ROAD = (6.5, 12.0)               # half the road, two slices
SHOULDER = (4.5, 12.0)
CLIMATES = ("dry", "med", "red")   # Raceway #3 right of the canyon, and left of it; Raceway #4

ROCK_PHOTO = {"dry": "cliff_side", "med": "marble_cliff_03", "red": "cliff_side"}
ROCK_COLOUR = {"dry": (158, 104, 66), "med": (166, 140, 108), "red": (160, 90, 62)}
ROCK_HUE = {"dry": .80, "med": .85, "red": .70}          # how much of the photograph's own colour is kept
GROUND_COLOUR = {"dry": (176, 122, 80), "med": (158, 130, 94), "red": (172, 108, 78)}
ASPHALT_COLOUR = np.array([72, 68, 65], np.float32)          # old and bleached
CONCRETE_COLOUR = np.array([176, 168, 154], np.float32)
# How far sand lies in from the road's outer edge at each depth, metres (4: all but the wheels' ruts; 5: all).
SAND_LINE = (-1.6, .8, 2.1, 3.5)
DEPTHS = 6
RUTS = (1.75, 3.65)
PEBBLES = 6                      # steps from bare asphalt to a bed of pebbles, one a picture
PEBBLE_COLOUR = {"dry": ((168, 122, 92), (146, 104, 82), (184, 156, 128), (128, 112, 102), (198, 178, 156), (150, 88, 66)),
                 "med": ((160, 150, 134), (134, 126, 114), (184, 174, 156), (120, 116, 112), (204, 198, 184), (152, 122, 94)),
                 "red": ((168, 104, 78), (146, 88, 66), (184, 134, 108), (128, 98, 88), (196, 160, 138), (150, 74, 52))}


def repeated(name, side, metres, tile):
    """A photograph that is `tile` metres wide, over a picture of so many metres."""
    p = photo(name, 2048)
    reps = [max(1, round(m / tile)) for m in metres]
    x, y = ((np.arange(side) * r * 2048 / side).astype(int) % 2048 for r in reps)
    if min(reps) * 2048 / side > 1.5:                          # smaller than it is: no sparkle
        p = blur(p, min(reps) * 2048 / side / 2.6)
    return p[y][:, x]


@lru_cache(None)
def rock(climate, side):
    """The cliff's photograph, its broad light and dark evened out so that it can repeat, sand on its ledges."""
    k = side / 1024
    p, high = photo(ROCK_PHOTO[climate], side), photo(ROCK_PHOTO[climate], side, "disp")
    lum = p @ LUMA
    even = lum / (blur(lum, 190 * k) + 1)
    hue = p / (lum[..., None] + 1)
    hue = 1 + (hue / hue.mean((0, 1)) - 1) * ROCK_HUE[climate]
    high = blur(high, 1.2 * k)
    facing = np.roll(high, -2, 0) - np.roll(high, 2, 0)
    light = 1 + np.clip(facing * .016 * k, -.24, .26)
    weather = noise(side, (TILE,) * 2, (6.0, 2.2), 11) * .06
    out = np.array(ROCK_COLOUR[climate], np.float32) * hue * (np.clip(even, .1, 1.7) * light * (1 + weather))[..., None]
    out *= np.array(ROCK_COLOUR[climate], np.float32).mean() / out.mean()
    ledge = blur(facing, 4 * k) * k * 1.6 + noise(side, (TILE,) * 2, 1.5, 21) * 1.0
    line = np.percentile(ledge, 95.5)
    return mix(out, ground(climate, side, (TILE,) * 2) * .96, step(ledge, line, line + 1.6) * .8)


def ground(climate, side, metres, seed=3):
    """Dry: gravelly sand blown smooth in places.  Med: the same earth paler, fallen needles and dead grass in drifts."""
    sand = repeated("gravelly_sand", side, metres, 3.0)
    fine = repeated("sandy_gravel_02", side, metres, 4.0)
    sand, fine = sand / sand.mean((0, 1)), fine / fine.mean((0, 1))
    blown = step(noise(side, metres, 4.0, seed) + .3 * noise(side, metres, .6, seed + 1), -.4, 1.0)
    out = mix(sand, fine, blown * .8) * np.array(GROUND_COLOUR[climate], np.float32)
    if climate == "med":
        litter = repeated("forrest_ground_03", side, metres, 3.0)
        litter = litter / litter.mean((0, 1)) * np.array([146, 122, 86], np.float32)
        out = mix(out, litter, step(noise(side, metres, 3.4, seed + 5) + .35 * noise(side, metres, .5, seed + 6), -.7, .7) * .9)
        moss = step(noise(side, metres, 2.6, seed + 8) + .8 * noise(side, metres, .22, seed + 9, 1.0), 1.0, 2.2)
        out = mix(out, np.array([118, 118, 66], np.float32) * (out @ LUMA / 125)[..., None], moss * .62)
    return out * (1 + .045 * noise(side, metres, 5.0, seed + 11))[..., None]


def fringe(climate):
    """Sand and fallen stones against a rock face: whole at the bottom, the top a ragged line."""
    def make(side):
        y = 1 - (np.arange(side) + .5)[:, None] / side
        n = noise(side, FRINGE, (2.6, 9.0), 61) * .15 + noise(side, FRINGE, .42, 62, 1.2) * .085
        a = step(.50 + n * step(y, 0, .25) - y + .9 * step(-y, -.06, 0), -.05, .05) * step(1 - y, .01, .03)
        rim = np.clip(blur(1 - a, (side / 26, side / 120)) * 1.3, 0, 1)
        return picture(ground(climate, side, FRINGE, 63) * (1 - .16 * rim[..., None]), a)
    return make


def creep(climate):
    """Sand run out over the asphalt from its edge (the picture's foot): tongues of it, thinner and thinner, the last of it grains."""
    def make(side):
        y = 1 - (np.arange(side) + .5)[:, None] / side
        tongues = noise(side, CREEP, (4.5, 2.4), 161) * .17 + noise(side, CREEP, (1.1, .7), 162) * .075
        grains = noise(side, CREEP, .09, 163, .7) * .085
        thick = .60 + (tongues + grains) * step(y, .02, .30) - y + .8 * step(-y, -.05, 0)
        a = step(thick, -.10, .13) * step(1 - y, .02, .10)
        return picture(ground(climate, side, CREEP, 63) * (1 - .10 * step(-thick, -.35, .05))[..., None], a)
    return make


def asphalt(side, metres):
    q = repeated("asphalt_pit_lane", side, metres, 2.4)
    worn = 1 + .07 * noise(side, metres, (1.2, 9.0), 71) + .05 * noise(side, metres, .9, 72)
    return ASPHALT_COLOUR * np.clip(q / q.mean((0, 1)), .3, 2.2) * worn[..., None]


def covered(x, depth, wander):
    if depth < len(SAND_LINE):
        return (SAND_LINE[depth] - x) / 1.1 + wander
    rut = sum(np.exp(-((x - r) / .42) ** 2) for r in RUTS)
    return 1.15 + .35 * wander - rut * (1.9 if depth == 4 else .25)


@lru_cache(None)
def stones(climate, side, metres, seed):
    """Pebbles 4 to 15 cm across packed side by side, wrapping round: their picture, how much of a stone each
    pixel is (0 between them), and each one's turn to lie there, 0 the first to come and 1 the last."""
    rng = np.random.default_rng(seed)
    cell = .115
    nx, ny = round(metres[0] / cell), round(metres[1] / cell)
    size = np.array([metres[0], metres[1]])
    at = ((np.stack(np.meshgrid(np.arange(nx), np.arange(ny)), -1).reshape(-1, 2) + rng.uniform(0, 1, (nx * ny, 2))) / (nx, ny)) * size
    at = at % (size * (1 - 1e-9))
    y, x = np.mgrid[:side, :side]
    p = np.stack([(x + .5) / side * size[0], (y + .5) / side * size[1]], -1)
    for k, grain in ((0, .10), (1, .10)):                                       # not quite straight between two
        p[..., k] = p[..., k] + noise(side, metres, grain, seed + 20 + k, 1.0) * .0028
    d, i = cKDTree(at, boxsize=size).query(p % (size * (1 - 1e-9)), k=2)
    middle = (d[..., 1] - d[..., 0]) / (d.sum(-1) + 1e-6)                       # 0 on the line between two stones, 1 in one's middle
    i = i[..., 0]
    body = step(middle, .07, .20)
    dome = np.sqrt(np.clip(middle * 1.5, 0, 1))
    slope = np.roll(dome, -1, 0) - np.roll(dome, 1, 0) + .6 * (np.roll(dome, -1, 1) - np.roll(dome, 1, 1))
    n = len(at)
    tone = np.array(PEBBLE_COLOUR[climate], np.float32)[rng.integers(0, 6, n)] * rng.normal(1, .11, (n, 1))
    look = tone[i] * (.52 + .36 * dome + np.clip(slope * .9 * side / 1024, -.22, .26) + .05 * noise(side, metres, .05, seed + 3, 1.0))[..., None]
    patch = noise(side, metres, 1.3, seed + 4) + .6 * noise(side, metres, (.7, 4.0), seed + 5)
    row, column = (np.minimum((at[:, k] / size[k] * side).astype(int), side - 1) for k in (1, 0))
    turn = patch[row, column] * .55 + rng.normal(0, .8, n)
    turn = np.argsort(np.argsort(turn)) / n
    return look.astype(np.float32), body, turn[i]


def strewn(rgb, climate, side, metres, share, seed):
    """Pebbles over a picture, `share` (0 to 1, a number or one a pixel) of the ground under them: single ones first, then
    patches with grit between them, then a bed."""
    look, body, turn = stones(climate, side, metres, seed)
    lies = step(share - turn, 0, .03) * step(share, 0, .02)
    near = np.clip(blur(lies.astype(np.float32), (.10 / metres[1] * side, .10 / metres[0] * side)), 0, 1)
    grit = repeated("sandy_gravel_02", side, metres, 2.0)
    grit = grit / grit.mean((0, 1)) * np.array(GROUND_COLOUR[climate], np.float32) * .62
    rgb = mix(rgb, grit, step(near + .10 * noise(side, metres, .2, seed + 7), .22, .80))
    rgb = rgb * (1 - .30 * np.clip(near - lies * body, 0, 1) * step(near, .02, .4))[..., None]        # their shade on the road
    return mix(rgb, look, lies * body)


def pebbled(climate, side, metres, a, b, seed, base_x):
    """A stretch of road or shoulder whose pebbles go from step a to b (of PEBBLES) along it."""
    x = base_x + (np.arange(side)[None] + .5) / side * metres[0]
    t = 1 - (np.arange(side)[:, None] + .5) / side
    share = (a + (b - a) * t) / PEBBLES
    if base_x < 0:
        share = share * 2 - 1                                                  # the shoulder starts half way there
    rut = sum(np.exp(-((x - r) / .55) ** 2) for r in RUTS) if base_x >= 0 else 0
    share = share * (1 + (.12 - .30 * rut) * (1 - share))                      # the wheels keep their two ways clear the longest
    if base_x < 0:
        share = share * step(x - base_x, .1, 1.7)                              # the shoulder's runs out into the open ground
    share = np.broadcast_to(np.where(share > .985, 1.1, share), (side, side))
    under = np.asarray(sandy(climate, side, metres, 0, 0, seed, base_x), np.float32)[..., :3]
    return picture(strewn(under, climate, side, metres, share, seed + 40))


def road_pebbles(climate, a, b):
    return lambda side: pebbled(climate, side, ROAD, a, b, 170, 0.0)


def shoulder_pebbles(climate, a, b):
    return lambda side: pebbled(climate, side, SHOULDER, a, b, 190, -1.9)


def sandy(climate, side, metres, a, b, seed, base_x):
    """A stretch of road (or shoulder) whose sand goes from depth a to b along it; base_x: metres in at its left edge."""
    x = base_x + (np.arange(side)[None] + .5) / side * metres[0]
    t = 1 - step((np.arange(side)[:, None] + .5) / side, 0, 1)                  # the picture's bottom is the near end
    wander = noise(side, metres, (3.0, 4.5), seed) * .36 + noise(side, metres, .8, seed + 1) * .22
    f = covered(x, a, wander) * (1 - t) + covered(x, b, wander) * t
    lies = step(f + noise(side, metres, .16, seed + 2, .9) * .2, -.15, .45)
    dust = step(f + noise(side, metres, .7, seed + 3) * .45, -1.9, .3) * .42
    sand = ground(climate, side, metres, seed + 4)
    road = mix(asphalt(side, metres), np.array(GROUND_COLOUR[climate], np.float32), dust)
    if max(a, b) >= 4:                                                          # driven: ruts pressed into it
        rut = sum(np.exp(-((x - r) / .40) ** 2) for r in RUTS)
        deep = t if b >= 4 and a < 4 else 1 - t if a >= 4 and b < 4 else 1
        sand = sand * (1 - .15 * np.clip(rut * (.6 + .4 * step(noise(side, metres, (.3, 2.5), seed + 5), -1, 1)) * deep, 0, 1))[..., None]
    rim = np.clip(lies * (1 - lies) * 4, 0, 1)
    out = mix(road, sand, lies) * (1 - .08 * rim[..., None])
    # Pebbles where it thins out, so that it is no line: some in its edge, single ones beyond.
    strew = step(f + noise(side, metres, 1.1, seed + 6) * .4, -1.7, .1) * (1 - step(f, .2, 1.4)) * .30
    return picture(strewn(out, climate, side, metres, strew, seed + 40))


def road_sand(climate, a, b):
    return lambda side: sandy(climate, side, ROAD, a, b, 170, 0.0)


def shoulder_sand(climate, a, b):
    """The strip between the road's line and the land, its outer edge at the picture's left."""
    return lambda side: sandy(climate, side, SHOULDER, min(a, 1), min(b, 1), 190, -1.9)


def concrete(side, metres=(6.0, 6.0), seed=200):
    p = repeated("concrete_wall_008", side, metres, 6.0)
    p = p / p.mean((0, 1))
    grey = 1 + (p - 1) * .9
    streak = noise(side, metres, (.35, 5.0), seed, 1.3)
    stain = step(noise(side, metres, 1.8, seed + 1) + .6 * streak, .3, 2.0)
    out = CONCRETE_COLOUR * grey * (1 + .05 * streak - .20 * stain)[..., None]
    return mix(out, out * np.array([1.02, .92, .78], np.float32), step(noise(side, metres, 2.5, seed + 2), .2, 1.6) * .6)


def beam(side):
    return picture(np.array([134, 104, 76], np.float32) * (timber(side, 1) / timber(side, 1).mean((0, 1))))


def stone(side):
    p = photo("stone_wall", side)
    return picture(np.array([164, 138, 106], np.float32) * np.clip((p @ LUMA) / (p @ LUMA).mean(), .3, 1.6)[..., None])


START_BOARD = (10.4, 2.05)


def start_board(side):
    letters = lettered(side, "START", START_BOARD, 1.22, .30)
    x = (np.arange(side)[None] + .5) / side * START_BOARD[0]
    y = (np.arange(side)[:, None] + .5) / side * START_BOARD[1]
    wood = np.array([150, 112, 74], np.float32) * (timber(side, 0) / timber(side, 0).mean((0, 1)))
    edge = np.minimum(np.minimum(x, START_BOARD[0] - x), np.minimum(y, START_BOARD[1] - y))
    wood = wood * (1 - .5 * step(-edge, -.09, -.05))[..., None]
    return picture(mix(wood, np.array([240, 226, 196], np.float32), letters * .94))


def jump_sign(side):
    """A yellow diamond's face, for the square turned on its point: a car over a gap."""
    big = 512
    im = Image.new("RGB", (big, big), (247, 198, 24))
    d = ImageDraw.Draw(im)
    d.rectangle([14, 14, big - 15, big - 15], outline=(24, 22, 20), width=12)
    layer = Image.new("L", (big, big), 0)
    e = ImageDraw.Draw(layer)
    e.polygon([(66, 372), (66, 350), (196, 306), (196, 372)], fill=255)
    e.polygon([(446, 372), (446, 350), (316, 306), (316, 372)], fill=255)
    e.rounded_rectangle([168, 196, 340, 244], 14, fill=255)
    e.polygon([(196, 200), (222, 164), (292, 164), (320, 200)], fill=255)
    for cx in (206, 304):
        e.ellipse([cx - 24, 222, cx + 24, 270], fill=255)
    for k in range(3):
        e.line([(78 + k * 14, 216 + k * 16), (146, 216 + k * 16)], fill=255, width=7)
    layer = layer.rotate(45, resample=Image.Resampling.BICUBIC)               # upright once the board stands on its point
    im.paste((24, 22, 20), mask=layer)
    return im.convert("RGBA").resize((side, side), Image.Resampling.LANCZOS)


def hazard(side):
    x, y = np.meshgrid(np.arange(side) / side, np.arange(side) / side)
    band = ((x * 4 + y) % 1) < .5
    out = np.where(band[..., None], np.array([236, 184, 30], np.float32), np.array([30, 28, 26], np.float32))
    return picture(out * (1 + .07 * noise(side, (4.0, 1.0), .5, 240))[..., None])


def all_pictures():
    """Every picture: name, its maker (a side in, an RGBA picture out), its side in the pack, its side in the game's file."""
    out = {"concrete": (lambda s: picture(concrete(s)), 1024, 64), "beam": (beam, 512, 64), "stone": (stone, 1024, 64),
           "start": (start_board, 1024, 64), "jump": (jump_sign, 512, 64), "hazard": (hazard, 256, 32),
           "road_bare": (lambda s: picture(asphalt(s, ROAD)), 1024, 64), "shoulder_bare": (lambda s: picture(asphalt(s, SHOULDER)), 512, 64)}
    for c in CLIMATES:
        out[f"rock_{c}"] = (lambda s, c=c: picture(rock(c, s)), 2048, 128)
        out[f"ground_{c}"] = (lambda s, c=c: picture(ground(c, s, (TILE,) * 2)), 2048, 128)
        out[f"fringe_{c}"] = (fringe(c), 1024, 128)
        out[f"creep_{c}"] = (creep(c), 2048, 128)
        for a, b in ((0, 0), (1, 1), (0, 1), (1, 0)):
            out[f"shoulder_{c}_{a}{b}"] = (shoulder_sand(c, a, b), 1024, 64)
        for a in range(DEPTHS):
            for b in (a - 1, a, a + 1):
                if 0 <= b < DEPTHS:
                    out[f"road_{c}_{a}{b}"] = (road_sand(c, a, b), 1024, 64)
        for a in range(PEBBLES + 1):                                            # the way back is the same picture turned round
            b = min(a + 1, PEBBLES)
            out[f"road_{c}_pebbles_{a}{b}"] = (road_pebbles(c, a, b), 1024, 64)
            if a >= PEBBLES // 2:
                out[f"shoulder_{c}_pebbles_{a}{b}"] = (shoulder_pebbles(c, a, b), 1024, 64)
    return out


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    for name, (make, side, _) in all_pictures().items():
        if len(sys.argv) < 3 or any(x in name for x in sys.argv[2:]):
            make(side).save(folder / f"{name}.png", compress_level=1)
            print(name, side)


if __name__ == "__main__":
    main()
