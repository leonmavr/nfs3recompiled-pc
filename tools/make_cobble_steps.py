#!/usr/bin/env python3
"""Raceway #1's asphalt going over to cobbles in small steps: assets/textures/raceway1_cobble_step_NN.png.

    python3 tools/make_cobble_steps.py [FOLDER]

Made from the four pictures there are (25, 50, 75% and all cobbles, the same stones in the same
places): when each spot's asphalt gives way is read from them, and a picture made for every step
between, so that from one to the next only a few stones more come up.  build_track.py names them
cobble_step_NN for a paint stroke's surface_preset.
"""
import sys
from pathlib import Path

import numpy as np
from PIL import Image

SOURCES = Path(__file__).resolve().parents[1] / "assets" / "textures"
STEPS = 11                        # between bare asphalt and all cobbles
SOFT = .05                        # of the way, a stone's coming up


def blur(a, px):
    fy, fx = np.fft.fftfreq(a.shape[0])[:, None], np.fft.rfftfreq(a.shape[1])[None]
    return np.fft.irfft2(np.fft.rfft2(a) * np.exp(-2 * np.pi ** 2 * px ** 2 * (fy ** 2 + fx ** 2)), a.shape)


def main():
    folder = Path(sys.argv[1]) if len(sys.argv) > 1 else SOURCES
    read = lambda n: np.asarray(Image.open(SOURCES / f"raceway1_cobble_{n}.png").convert("RGB"), np.float32)
    quarter, half, most, full = (read(n) for n in ("25", "50", "75", "full"))
    # The asphalt under it all: a bare corner of the first picture, its grain strewn at random over the whole.
    side = len(full)
    bare = quarter[260:388, 60:188]
    grain = np.zeros_like(full)
    window = np.outer(np.hanning(128), np.hanning(128))[..., None]
    grain[:128, :128] = (bare - bare.mean((0, 1))) * window
    grain *= bare.std() / (np.sqrt((grain ** 2).sum((0, 1))).mean() + 1e-6)
    white = np.fft.rfft2(np.random.default_rng(3).normal(size=(side, side)))
    asphalt = np.stack([np.fft.irfft2(np.fft.rfft2(grain[..., k]) * white, (side, side)) for k in range(3)], -1) + bare.mean((0, 1))
    # How much cobble each picture shows at a spot, and from that the step it comes up at.
    room = np.abs(asphalt - full).sum(-1) + 1e-3
    shown = [np.zeros((side, side))] + [np.clip(1 - blur(np.abs(p - full).sum(-1), 3.0) / blur(room, 3.0), 0, 1) for p in (quarter, half, most)] + [np.ones((side, side))]
    shown = np.maximum.accumulate(np.stack(shown), 0)
    at, turn = np.array([0, .25, .5, .75, 1.0]), np.zeros((side, side))
    for k in range(4):
        here = (shown[k] < .5) & (shown[k + 1] >= .5)
        turn[here] = (at[k] + .25 * (.5 - shown[k]) / (shown[k + 1] - shown[k] + 1e-6))[here]
    turn = turn + .05 * (blur(np.random.default_rng(5).normal(size=(side, side)), 9.0) * 32)
    order = np.argsort(np.argsort(turn.ravel())).reshape(side, side) / side ** 2      # so that a step is that share of the ground
    for k in range(1, STEPS + 1):
        share = k / (STEPS + 1)
        t = np.clip((share - order) / SOFT + .5, 0, 1)[..., None]
        Image.fromarray(np.clip(asphalt + (full - asphalt) * t + .5, 0, 255).astype(np.uint8)).save(folder / f"raceway1_cobble_step_{k:02d}.png")


if __name__ == "__main__":
    main()
