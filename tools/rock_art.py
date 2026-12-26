"""Raceway #3's rock art: figures as the desert's petroglyphs have them, cut into the tunnels' rock and some of them painted, in
shades of orange alone.  Drawn here, stroke by stroke; the shadows of the cut are in the picture.

    python3 tools/rock_art.py /tmp/look          # the panels on their rock, to look at

desert_props.py's rock_art() puts them on the walls.  A panel is LONG metres along the road and HIGH up the wall.
"""
import math
import sys
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw
from scipy import ndimage

LONG, HIGH = 12.0, 6.04
WIDE = 2048                      # pixels a panel is along the road; half as many up the wall
FINE = 2                         # drawn this many times larger
ORANGE = {"deep": (206, 66, 14), "bright": (255, 116, 26), "amber": (255, 142, 58), "pale": (255, 172, 116)}
DEEP = .045                      # metres from a cut's edge to its floor


class Panel:
    """Figures in metres: x along the wall, y up from the road."""

    def __init__(self, seed):
        self.rng = np.random.default_rng(seed)
        self.px = WIDE * FINE / LONG
        self.masks = {}
        self.ox = self.oy = 0.0
        self.k, self.flip = 1.0, 1

    def at(self, x, y, k=1.0, paint=None, flip=False):
        self.ox, self.oy, self.k, self.flip = x, y, k, -1 if flip else 1
        if paint not in self.masks:
            self.masks[paint] = Image.new("L", (WIDE * FINE, WIDE * FINE // 2), 0)
        self.pen = ImageDraw.Draw(self.masks[paint])
        return self

    def to(self, p):
        return ((self.ox + p[0] * self.k * self.flip) * self.px, (HIGH - self.oy - p[1] * self.k) * self.px)

    def disc(self, x, y, r, fill=255):
        (a, b), r = self.to((x, y)), r * self.k * self.px
        self.pen.ellipse((a - r, b - r, a + r, b + r), fill=fill)

    def line(self, points, w):
        """A stroke as wide as the stone that pecked it, now a little more, now less."""
        p = np.array(points, float)
        for a, b in zip(p, p[1:]):
            n = max(1, int(np.linalg.norm(b - a) / .02))
            for t in np.arange(n + 1) / n:
                self.disc(*(a + (b - a) * t), w / 2 * self.rng.uniform(.9, 1.1))

    def shape(self, points, fill=255):
        self.pen.polygon([self.to(p) for p in points], fill=fill)

    def ring(self, x, y, r, w):
        self.line([(x + r * math.cos(t), y + r * math.sin(t)) for t in np.linspace(0, 2 * math.pi, 49)], w)

    # -- the figures, about a metre each, their feet at y = 0 ----------------

    def spiral(self, turns=3.5, w=.07):
        t = np.linspace(.4, turns * 2 * math.pi, 150)
        self.line([(.5 * q / t[-1] * math.cos(q), .5 + .5 * q / t[-1] * math.sin(q)) for q in t], w)

    def circles(self):
        self.disc(0, .5, .07)
        for r in (.2, .34, .48):
            self.ring(0, .5, r, .06)

    def sun(self, rays=16):
        self.ring(0, .5, .26, .06)
        self.disc(0, .5, .12)
        for i in range(rays):
            a = 2 * math.pi * i / rays
            r = .52 if i % 2 else .44
            self.line([(.33 * math.cos(a), .5 + .33 * math.sin(a)), (r * math.cos(a), .5 + r * math.sin(a))], .05)

    def sheep(self):
        """A bighorn: a boat of a body, thin legs, horns swept back over it."""
        self.shape([(-.55, .62), (-.42, .70), (0, .60), (.34, .70), (.46, .72), (.40, .40), (.18, .32), (-.25, .32), (-.46, .42)])
        for x in (-.40, -.28, .22, .34):
            self.line([(x, .40), (x + .02, 0)], .055)
        self.line([(.38, .62), (.52, .84), (.70, .78)], .10)
        for r in (.20, .31):
            self.line([(.50 - r + r * math.cos(t), .86 + r * .95 * math.sin(t)) for t in np.linspace(.1, 2.9, 24)], .05)
        self.line([(-.54, .62), (-.64, .70)], .05)

    def deer(self):
        self.shape([(-.42, .62), (.32, .66), (.38, .46), (.10, .40), (-.36, .40)])
        for x in (-.36, -.26, .22, .31):
            self.line([(x, .46), (x - .03, .2), (x, 0)], .045)
        self.line([(.33, .58), (.46, .86), (.62, .82)], .08)
        for s in (0, .10):
            self.line([(.46 + s, .88), (.42 + s, 1.08), (.52 + s, 1.26)], .035)
            self.line([(.43 + s, 1.04), (.32 + s, 1.16)], .03)
            self.line([(.46 + s, 1.14), (.38 + s, 1.27)], .03)

    def chief(self, rays=7):
        """A tall one, broad at the shoulders and narrow at the foot, his hands up and feathers round his head."""
        self.shape([(-.30, .98), (.30, .98), (.12, .30), (-.12, .30)])
        self.line([(0, .96), (0, 1.08)], .08)
        self.disc(0, 1.16, .11)
        for s in (-1, 1):
            self.line([(.26 * s, .94), (.50 * s, .86), (.52 * s, 1.18)], .06)
            for a in (-.4, 0, .4):
                self.line([(.52 * s, 1.18), (.52 * s + .11 * math.sin(a), 1.18 + .11 * math.cos(a))], .028)
            self.line([(.06 * s, .34), (.09 * s, 0), (.20 * s, .0)], .06)
        for a in np.linspace(-1.15, 1.15, rays):
            self.line([(.15 * math.sin(a), 1.16 + .15 * math.cos(a)), (.32 * math.sin(a), 1.16 + .32 * math.cos(a))], .035)
        self.line([(-.17, .82), (0, .66), (.17, .82)], .035) if self.carve() else None
        self.line([(-.13, .64), (0, .50), (.13, .64)], .035)
        self.carve(False)

    def carve(self, on=True):
        """What is drawn from here on is left standing in the figure drawn before it."""
        if on:
            self.kept, self.disc = self.disc, lambda x, y, r, fill=0: Panel.disc(self, x, y, r, 0)
        else:
            del self.disc
        return on

    def hunter(self):
        self.line([(0, .36), (0, .82)], .11)
        self.disc(.01, .96, .085)
        self.line([(0, .38), (-.16, .18), (-.22, 0)], .055)
        self.line([(0, .38), (.17, .22), (.20, 0)], .055)
        self.line([(0, .76), (.42, .72)], .045)
        self.line([(0, .76), (-.20, .66), (-.02, .70)], .045)
        self.line([(.30 + .15 * math.cos(t), .72 + .36 * math.sin(t)) for t in np.linspace(-1.45, 1.45, 20)], .035)
        self.line([(-.06, .72), (.72, .72)], .022)
        self.shape([(.70, .77), (.82, .72), (.70, .67)])

    def hand(self):
        self.shape([(-.17, .20), (-.20, .45), (.20, .47), (.18, .20), (.08, .10), (-.08, .10)])
        for x, y, w in ((-.17, .84, .075), (-.055, .94, .08), (.065, .92, .08), (.175, .80, .07)):
            self.line([(x * .85, .42), (x * 1.08, y)], w * 1.05)
        self.line([(-.12, .24), (-.36, .52)], .085)

    def snake(self, waves=5, long=2.6):
        x = np.linspace(0, 1, waves * 2 + 1)
        self.line([(long * (q - .5), .12 if i % 2 else -.12) for i, q in enumerate(x)], .07)
        self.shape([(long / 2 - .03, -.20), (long / 2 + .20, -.12), (long / 2 + .06, .0), (long / 2 - .06, -.04)])

    def lizard(self):
        self.shape([(0, 1.0), (.10, .88), (.08, .78), (.12, .60), (.07, .38), (-.07, .38), (-.12, .60), (-.08, .78), (-.10, .88)])
        self.line([(0, .40), (.05, .20), (-.04, 0)], .05)
        for s in (-1, 1):
            self.line([(.08 * s, .72), (.30 * s, .70), (.32 * s, .88)], .045)
            self.line([(.07 * s, .44), (.28 * s, .44), (.30 * s, .26)], .045)

    def bird(self):
        self.shape([(-.10, .78), (.10, .78), (.09, .40), (.18, .12), (-.18, .12), (-.09, .40)])
        self.disc(0, .88, .09)
        self.shape([(.05, .93), (.22, .87), (.05, .82)])
        for s in (-1, 1):
            self.shape([(.08 * s, .76), (.72 * s, .84), (.72 * s, .70), (.08 * s, .60)])
            for i in range(5):
                self.line([((.20 + .115 * i) * s, .70), ((.20 + .118 * i) * s, .46 + .012 * i)], .05)

    def steps(self, long=11.0, n=11):
        """A band of stepped frets."""
        w = long / n
        for i in range(n):
            x = -long / 2 + i * w
            self.line([(x + .02, 0), (x + .02, .22), (x + w * .26, .22), (x + w * .26, .40), (x + w * .74, .40), (x + w * .74, .16), (x + w * .5, .16)], .085)
        self.line([(-long / 2, -.02), (long / 2, -.02)], .08)

    def corn(self):
        self.line([(0, 0), (0, 1.15)], .05)
        for i, y in enumerate((.30, .55, .80)):
            for s in (-1, 1):
                self.line([(0, y), (.17 * s, y + .22), (.30 * s, y + .12)], .045)
        self.line([(0, 1.1), (-.09, 1.28)], .035)
        self.line([(0, 1.1), (.09, 1.28)], .035)

    # -- cut into the rock ----------------------------------------------------

    def cut(self, rock):
        """The panel's rock with the figures in it, and where they are: RGB, 0..1."""
        h, w = rock.shape[:2]
        rng = self.rng
        def rough(s):
            q = ndimage.gaussian_filter(rng.standard_normal((h, w)).astype(np.float32), s)
            return q / q.std()
        edge, grain, pecks, wear = rough(3.2), rough(1.1), rough(2.2), rough(26) * .8 + rough(7) * .6
        any_, colour, share = np.zeros((h, w), bool), rock.copy(), np.zeros((h, w), np.float32)
        lum = rock @ np.array([.299, .587, .114], np.float32)
        lum = np.clip(lum / (ndimage.gaussian_filter(lum, 40) + 1), .5, 1.5)
        for paint, mask in self.masks.items():
            m = np.asarray(mask.resize((w, h), Image.Resampling.BOX), np.float32) / 255
            m = ndimage.gaussian_filter(m, 1.6) + edge * .07 > .5
            any_ |= m
            if paint:
                c = np.array(ORANGE[paint], np.float32) * (lum ** .7)[..., None]
                k = np.clip(.90 - .34 * np.clip(wear - .7, 0, 1.6), .25, .92)[..., None]      # worn off here and there
            else:
                c = np.array((250, 176, 134), np.float32) * (lum ** 1.1)[..., None]           # the lighter stone under the weathered skin
                k = np.full((h, w, 1), .72, np.float32)
            colour = np.where(m[..., None], rock * (1 - k) + c * k, colour)
        metre = w / LONG
        inside = ndimage.distance_transform_edt(any_) / metre
        floor = np.clip(inside / DEEP, 0, 1)
        floor = floor * floor * (3 - 2 * floor)
        deep = ndimage.gaussian_filter(-floor * 9.0 - any_ * (pecks * .55 + grain * .35), .8)
        slope = np.gradient(deep, axis=0)                     # the light comes from above: an upper edge in the dark, a lower one bright
        light = 1 + np.clip(-slope * .95, -.62, .60)
        light = np.where(any_, light, 1)
        cast = 0
        for d, k in ((.03, .42), (.06, .32), (.10, .20)):     # the upper lip's shadow on the floor
            n = int(d * metre)
            up = np.zeros_like(any_)
            up[n:] = any_[:-n]
            cast = cast + k * ndimage.gaussian_filter((any_ & ~up).astype(np.float32), 1.2)
        light = light * (1 - np.where(any_, cast, 0)) * np.where(any_, .80 + .20 * np.clip(inside / .07, 0, 1), 1)
        lip = np.clip(1 - ndimage.distance_transform_edt(~any_) / metre / .035, 0, 1) * ~any_
        below = np.zeros((h, w), bool)
        n = int(.05 * metre)
        below[n:] = any_[:-n]
        light = light + lip * np.where(below, .42, -.34)      # the lip under a figure catches it, the one over it turns away
        out = np.clip(colour * light[..., None], 0, 255)
        return out, ndimage.binary_dilation(any_, iterations=max(1, int(.03 * metre)))


def hunt(p):
    p.at(6, 5.05, 1.0, "deep").steps()
    for x, y, k, c in ((1.5, 2.6, 1.7, "bright"), (4.1, 1.5, 2.0, None), (4.4, 3.4, 1.35, "amber")):
        p.at(x, y, k, c, True).sheep()
    p.at(7.3, 1.1, 2.5, "deep", True).hunter()
    p.at(6.3, 3.6, 1.2, "bright").sun()
    p.at(9.9, .9, 2.55, "bright").chief()
    p.at(1.5, .95, 1.25, None).spiral()
    p.at(8.55, 3.2, 1.2, "pale").hand()


def people(p):
    p.at(6, .62, 1.0, "bright").steps()
    p.at(3.0, 1.35, 2.7, "deep").chief(9)
    p.at(5.1, 1.4, 2.0, "amber").chief(5)
    p.at(1.1, 1.4, 1.9, None).chief(5)
    p.at(8.2, 1.7, 3.1, "bright").spiral(4.5, .06)
    p.at(10.85, 1.4, 1.9, "deep").corn()
    p.at(10.8, 4.05, 1.15, "pale").hand()
    p.at(5.2, 4.45, 1.05, None).circles()
    p.at(1.1, 4.4, 1.0, "bright").hand()


def beasts(p):
    p.at(6, 5.05, 1.0, "bright").steps()
    p.at(2.5, 1.0, 2.6, "deep").bird()
    p.at(5.6, 1.2, 2.3, "amber").deer()
    p.at(8.3, 1.0, 2.5, None).lizard()
    p.at(10.6, 1.1, 2.2, "bright").circles()
    p.at(3.0, 4.1, 1.35, "bright").snake()
    p.at(8.4, 4.1, 1.35, "deep", True).snake(4, 2.0)
    p.at(10.7, 3.75, 1.0, None, True).sheep()


def sky(p):
    p.at(6, .62, 1.0, "deep").steps()
    p.at(3.0, 1.4, 3.3, "bright").sun(20)
    p.at(6.5, 1.45, 2.1, "deep").bird()
    p.at(9.4, 1.3, 1.8, "amber").sheep()
    p.at(9.6, 3.5, 1.45, None).sheep()
    p.at(6.0, 4.15, 1.2, None).spiral()
    p.at(11.2, 1.45, 1.35, "pale").hand()
    p.at(.75, 1.5, 1.6, "amber").corn()
    p.at(11.0, 3.4, 1.2, "deep").hand()


PANELS = (hunt, people, beasts, sky)


def cut(k, rock):
    p = Panel(400 + k)
    PANELS[k](p)
    return p.cut(rock)


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import make_desert_textures as art
    to = Path(sys.argv[1])
    to.mkdir(parents=True, exist_ok=True)
    for c in ("dry", "med"):
        rock = np.asarray(art.picture(art.rock(c, WIDE)).convert("RGB"), np.float32)[:WIDE // 2]
        for k in range(len(PANELS)):
            Image.fromarray(cut(k, rock)[0].astype(np.uint8)).save(to / f"{c}_{k}.png")
