#!/usr/bin/env python3
"""The EMP shield's icon (assets/career/emp_shield.png) from a picture of it on black:

    tools/make_shield_icon.py PICTURE.png

The black taken away, the picture cut to the disc and made SIZE pixels square."""
import os
import sys
import numpy as np
from PIL import Image

SIZE = 160
BLACK, SOLID = 24.0, 84.0      # the brightest channel: under the first is background, over the second all picture
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "assets", "career", "emp_shield.png")


def main():
    rgb = np.asarray(Image.open(sys.argv[1]).convert("RGB")).astype(np.float32)
    alpha = np.clip((rgb.max(axis=2) - BLACK) / (SOLID - BLACK), 0.0, 1.0)
    ys, xs = np.where(alpha > 0.5)
    side = max(xs.max() - xs.min(), ys.max() - ys.min()) + 7
    left, top = (xs.min() + xs.max() - side) // 2, (ys.min() + ys.max() - side) // 2
    # The edges' colours without the black mixed into them, then made smaller premultiplied.
    colour = np.clip(rgb / np.maximum(alpha, 0.2)[..., None], 0.0, 255.0) * (alpha[..., None] > 0)
    plain = np.where(alpha[..., None] >= 1.0, rgb, np.minimum(colour, 235.0))
    layers = np.dstack([plain * alpha[..., None], alpha * 255.0])
    small = [np.asarray(Image.fromarray(layers[..., k]).crop((left, top, left + side, top + side)).resize((SIZE, SIZE), Image.LANCZOS))
             for k in range(4)]
    a = np.clip(small[3], 0.0, 255.0)
    out = np.dstack([np.clip(small[k] * 255.0 / np.maximum(a, 1.0), 0.0, 255.0) for k in range(3)] + [a])
    Image.fromarray((out + 0.5).clip(0, 255).astype(np.uint8), "RGBA").save(OUT)


main()
