#!/usr/bin/env python3
"""Raceway #3's Mediterranean pines: an umbrella (stone) pine, an Aleppo pine and a young one.

    python3 tools/make_pines.py            # assets/trees/pine_*.{mesh,png}, assets/textures/pine_*_card.png

Their needles and bark are photographs: Poly Haven's pine_tree_01 (CC0), its twig and bark pictures.  The
model itself is 17 million triangles, so the trees are grown here: a bent trunk, limbs that fork, and at their
ends tufts, each a picture of many twigs on two crossed cards, lit as the crown's round outside is.  Half of the
tufts and the thin branches are drawn near by only; past 460 m the game's own card stands for the tree, the same
tree seen from its side (models.txt's usual trees: the card is its left half, the trunk at its right edge).
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
from model_mesh import Mesh  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SOURCES = ROOT / "assets" / "textures"
SIDE = 1024                      # the trees' picture: bark down its left eighth, four tufts beside it
BARK = 128
TUFTS = [(128, 0), (576, 0), (128, 512), (576, 512)]
TUFT = 448
TWIGS = ((60, 70, 460, 900), (1310, 690, 1910, 1040))       # the two in the 2k picture: left, top, right, bottom
NEEDLE = np.array([104, 122, 62], np.float32)

# name: height and reach, metres; the crown's foot (share of the height); its form
TREES = {
    "pine_umbrella": dict(high=12.0, reach=6.24, foot=.60, form="umbrella", seed=5, limbs=9, tufts=120, size=2.5, trunk=.30),
    "pine_aleppo": dict(high=12.0, reach=4.80, foot=.26, form="clouds", seed=12, limbs=15, tufts=130, size=2.2, trunk=.27),
    "pine_young": dict(high=6.0, reach=2.16, foot=.10, form="cone", seed=23, limbs=16, tufts=84, size=1.25, trunk=.11),
}


def twigs():
    rgb = Image.open(SOURCES / "pine_tree_01_twig_diff_2k.jpg").convert("RGB")
    a = Image.open(SOURCES / "pine_tree_01_twig_alpha_2k.jpg").convert("L")
    out = []
    for box in TWIGS:
        t = rgb.crop(box)
        t.putalpha(a.crop(box))
        if box[2] - box[0] > box[3] - box[1]:                 # lying down: stood up on its stalk
            t = t.rotate(68, expand=True, resample=Image.Resampling.BICUBIC)
        t = t.crop(t.getbbox())
        out.append(t)
    return out


def tuft(kinds, rng):
    """A branch's end: twigs laid over each other in a fan, the back ones darker."""
    im = Image.new("RGBA", (TUFT, TUFT), (0, 0, 0, 0))
    many = 46
    for k in range(many):
        t = kinds[int(rng.integers(2))]
        long = TUFT * rng.uniform(.30, .44)
        t = t.resize((max(8, int(long * t.width / t.height * 1.25)), int(long)), Image.Resampling.LANCZOS)
        out = rng.uniform(0, 1) ** .6
        way = rng.uniform(-1.9, 1.9)                          # from straight up
        px = np.asarray(t, np.float32).copy()
        lum = px[..., :3].mean(-1, keepdims=True)
        px[..., :3] = (px[..., :3] * .35 + lum / 66 * NEEDLE * .65) * (.62 + .62 * k / many) * rng.uniform(.88, 1.14)
        px[..., 3] = np.clip((px[..., 3] - 60) * 2.2, 0, 255)
        t = Image.fromarray(np.clip(px, 0, 255).astype(np.uint8), "RGBA").rotate(-math.degrees(way), expand=True, resample=Image.Resampling.BICUBIC)
        cx, cy = TUFT / 2 + math.sin(way) * out * TUFT * .27, TUFT * .56 - math.cos(way) * out * TUFT * .27
        im.alpha_composite(t, (int(np.clip(cx - t.width / 2, 0, TUFT - t.width)), int(np.clip(cy - t.height / 2, 0, TUFT - t.height))))
    return im


def picture():
    rng = np.random.default_rng(3)
    kinds = twigs()
    im = Image.new("RGBA", (SIDE, SIDE), (0, 0, 0, 0))
    bark = np.asarray(Image.open(SOURCES / "pine_tree_01_bark_diff_2k.jpg").convert("RGB").resize((512, 1024), Image.Resampling.LANCZOS), np.float32)[:, :BARK]
    bark = bark / bark.mean() * np.array([112, 95, 82], np.float32)
    bark = bark.mean() + (bark - bark.mean()) * 1.35
    im.paste(Image.fromarray(np.clip(bark, 0, 255).astype(np.uint8)), (0, 0))
    for x, y in TUFTS:
        im.paste(tuft(kinds, rng), (x, y))
    a = np.asarray(im).copy()
    from scipy import ndimage
    near = ndimage.distance_transform_edt(a[..., 3] < 100, return_distances=False, return_indices=True)
    a[..., :3] = a[..., :3][tuple(near)]                      # no dark halo: a see-through texel has its nearest needle's colour
    return Image.fromarray(a, "RGBA")


class Tree(Mesh):
    def limb(self, pts, r0, r1, sides=6, near=False):
        pts = np.array(pts, float)
        rings, run = [], 0.0
        for i, p in enumerate(pts):
            d = pts[min(i + 1, len(pts) - 1)] - pts[max(i - 1, 0)]
            d /= np.linalg.norm(d) + 1e-9
            u = np.cross(d, [0, 0, 1.0] if abs(d[2]) < .9 else [1.0, 0, 0])
            u /= np.linalg.norm(u)
            w = np.cross(d, u)
            r = r0 + (r1 - r0) * i / (len(pts) - 1)
            run += np.linalg.norm(p - pts[i - 1]) if i else 0
            rings.append(([p + (u * math.cos(a) + w * math.sin(a)) * r for a in np.linspace(0, 2 * math.pi, sides + 1)],
                          [math.cos(a) * w[1] + .3 * math.sin(a) for a in np.linspace(0, 2 * math.pi, sides + 1)], run))
        for (a, la, va), (b, lb, vb) in zip(rings, rings[1:]):
            v0 = (va / 5.0) % 1
            v1 = min(1.0, v0 + (vb - va) / 5.0)
            for k in range(sides):
                u0, u1 = (k / sides * .9 + .05) * BARK / SIDE, ((k + 1) / sides * .9 + .05) * BARK / SIDE
                self.quad([a[k], a[k + 1], b[k + 1], b[k]], [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], [.72 + .22 * x for x in (la[k], la[k + 1], lb[k + 1], lb[k])], near)

    def needles(self, at, out, size, light, rng, near):
        """A tuft: two crossed cards that open the way the branch goes."""
        out = out / (np.linalg.norm(out) + 1e-9)
        a = np.cross(out, rng.normal(size=3))
        a /= np.linalg.norm(a)
        b = np.cross(out, a)
        x, y = TUFTS[int(rng.integers(4))]
        u0, u1, v0, v1 = (x + 4) / SIDE, (x + TUFT - 4) / SIDE, (y + 4) / SIDE, (y + TUFT - 4) / SIDE
        for w in (a, b):
            p = at - out * size * .42
            q = [p - w * size / 2 + out * size, p + w * size / 2 + out * size, p + w * size / 2, p - w * size / 2]
            self.quad(q, [(u0, v0), (u1, v0), (u1, v1), (u0, v1)], [light * 1.10, light * 1.10, light * .78, light * .78], near)


def grow(o):
    rng = np.random.default_rng(o["seed"])
    m = Tree()
    H, R = o["high"], o["reach"]
    lean = rng.uniform(.03, .06) * H if o["form"] != "cone" else 0
    way = rng.uniform(0, 6.28)
    axis = lambda t: np.array([math.cos(way), 0, math.sin(way)]) * lean * math.sin(t * 2.6) + np.array([0, t * H, 0])
    top = {"umbrella": .84, "clouds": .90, "cone": .97}[o["form"]]
    m.limb([axis(t) for t in np.linspace(0, top, 9)], o["trunk"], o["trunk"] * .25, 8)
    # What the crown is: balls (middle, half sizes); its outside carries the needles.
    balls = []
    if o["form"] == "umbrella":
        balls = [(axis(.80) + np.array([0, H * .015, 0]), np.array([R * .78, H * .145, R * .78]))]
        balls += [(axis(.76) + np.array([math.cos(a), 0, math.sin(a)]) * R * .52 + np.array([0, rng.uniform(-.02, .05) * H, 0]), np.array([R * .40, H * .105, R * .40])) for a in np.arange(6) * 1.047 + rng.uniform(-.2, .2, 6)]
    elif o["form"] == "clouds":
        for k, t in enumerate(np.linspace(.34, .93, 13)):
            a, wide = k * 2.4 + rng.uniform(-.4, .4), math.sin(min(1, (1.06 - t) * 1.7) * 1.57)
            r = R * .54 * wide * rng.uniform(.7, 1.15)
            balls.append((axis(t) + np.array([math.cos(a), 0, math.sin(a)]) * r, np.array([R * .40, H * .085, R * .40]) * rng.uniform(.8, 1.15) * (.62 + .38 * wide)))
    else:
        for t in np.linspace(.14, .95, 10):
            w = (1.04 - t) ** .8
            balls.append((axis(t), np.array([R * .80 * w, H * .085, R * .80 * w])))
    middle = np.mean([b[0] for b in balls], 0)
    lo, hi = min(b[0][1] - b[1][1] for b in balls), max(b[0][1] + b[1][1] for b in balls)
    # Limbs from the trunk to the balls.
    for k in range(o["limbs"]):
        c, r = balls[k % len(balls)]
        t0 = np.clip(c[1] / H - rng.uniform(.10, .24) * (1.0 if o["form"] != "cone" else .25), o["foot"] * .8, top - .02)
        a = axis(t0)
        goal = c + rng.uniform(-.35, .35, 3) * r
        bend = np.array([0, .35 * np.linalg.norm(goal - a) * (.35 if o["form"] == "umbrella" else .15), 0])
        m.limb([a, a * .62 + goal * .38 - bend, a * .25 + goal * .75 - bend * .5, goal], o["trunk"] * rng.uniform(.26, .36), o["trunk"] * .08, 5, k % 2 == 1)
    # The needles, over the balls' outsides, evenly (a spiral) and shaken.
    share = np.array([r[0] * r[2] for _, r in balls])
    share = np.maximum(4, np.round(share / share.sum() * o["tufts"]).astype(int))
    number = 0
    for (c, r), many in zip(balls, share):
        for k in range(many):
            y = 1 - 2 * (k + .5) / many
            y = y * .92 + .08 if o["form"] == "umbrella" else y
            s, a = math.sqrt(max(0, 1 - y * y)), k * 2.39996
            n = np.array([s * math.cos(a), y, s * math.sin(a)]) + rng.normal(size=3) * .14
            p = c + n * r * rng.uniform(.70, 1.0)
            outward = n * np.array([1, .8, 1]) + np.array([0, .55, 0])
            up = (p[1] - lo) / (hi - lo)
            deep = np.linalg.norm((p - middle) / np.array([R, H * .3, R]))
            light = .50 + .34 * up + .16 * max(0, n[1]) + .10 * min(deep, 1) + rng.uniform(-.06, .06)
            m.needles(p, outward, o["size"] * rng.uniform(.8, 1.15), light, rng, number % 5 > 2)
            number += 1
    # Exactly as tall and as wide as said.
    v = np.array(m.v)
    v[:, 1] *= H / v[:, 1].max()
    wide = np.hypot(v[:, 0], v[:, 2]).max()
    v[:, [0, 2]] *= R / wide
    m.v = [tuple(x) for x in v]
    return m


def main():
    pic = picture()
    for name, o in TREES.items():
        m = grow(o)
        m.write(ROOT / f"assets/trees/{name}.mesh", f"Raceway #3's {name.replace('_', ' ')} (tools/make_pines.py)", o["high"], o["reach"])
        pic.save(ROOT / f"assets/trees/{name}.png", compress_level=6)
        m.flat(pic, -o["reach"], 0, 0, o["high"], 512, near=True).save(SOURCES / f"{name}_card.png")
        if len(sys.argv) > 1:
            m.flat(pic, -o["high"] / 2, o["high"] / 2, 0, o["high"], 700, near=True).save(Path(sys.argv[1]) / f"{name}.png")
        print(f"{name}: {len(m.t)} triangles, {sum(m.lod)} of them near only")
    if len(sys.argv) > 1:
        pic.save(Path(sys.argv[1]) / "atlas.png")


if __name__ == "__main__":
    main()
