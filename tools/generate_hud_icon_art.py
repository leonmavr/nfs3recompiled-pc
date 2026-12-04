#!/usr/bin/env python3
"""Bake the race HUD's icon atlases from the PNGs they are drawn in.

  assets/actions/<name>-day.png, <name>-night.png
      -> assets/actions/action-atlas.png: the action icons (native_slipstream.cpp,
         the action slot), a column an action in ACTIONS' order, the day row
         over the night row, each TILE texels square with GUTTER clear round it.
  assets/nitro/nos-bottle-day.png, nos-bottle-night.png
      -> assets/nitro/nitro-atlas.png: the nitro bottle (native_nitro_gauge.cpp),
         three tiles side by side, all cut to the same box: the liquid's mask
         (the inside of the bottle, white), the day art and the night art.

The mask is what is left of the day picture once the outside of it has been
flooded from its edges: the enclosed places, of which the bottle's body is the
biggest; the ones inside its box (the label's window) are kept with it, the cap's
dropped.  It is grown 2 texels under the outline, so no seam shows.  The rows the
body spans are printed: the gauge's kInsideTop and kInsideBottom, the level's 0 and 1.

    python3 tools/generate_hud_icon_art.py [--preview DIR]

The atlases are committed, so this is only needed when the pictures change.
"""
import argparse
from collections import deque
from pathlib import Path

import numpy as np
from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
ACTIONS_DIR = ROOT / "assets" / "actions"
NITRO_DIR = ROOT / "assets" / "nitro"
ACTIONS = ["drifting", "air-time", "near-miss", "perfect-start", "slipstream"]
TILE = 256
GUTTER = 8
SOLID = 128          # alpha at or over this is the outline


def load(path):
    image = Image.open(path).convert("RGBA")
    if image.size != (TILE, TILE):
        image = image.resize((TILE, TILE), Image.LANCZOS)
    return image


def action_atlas():
    names = ACTIONS
    width = len(names) * (TILE + GUTTER) + GUTTER
    height = 2 * (TILE + GUTTER) + GUTTER
    atlas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for column, name in enumerate(names):
        for row, when in enumerate(("day", "night")):
            atlas.paste(load(ACTIONS_DIR / f"{name}-{when}.png"),
                        (GUTTER + column * (TILE + GUTTER), GUTTER + row * (TILE + GUTTER)))
    atlas.save(ACTIONS_DIR / "action-atlas.png", optimize=True)
    print(f"action-atlas.png {width}x{height}: {', '.join(names)}")
    return atlas


def flood_outside(solid):
    h, w = solid.shape
    outside = np.zeros_like(solid)
    queue = deque()
    for x in range(w):
        for y in (0, h - 1):
            if not solid[y, x] and not outside[y, x]:
                outside[y, x] = True
                queue.append((y, x))
    for y in range(h):
        for x in (0, w - 1):
            if not solid[y, x] and not outside[y, x]:
                outside[y, x] = True
                queue.append((y, x))
    while queue:
        y, x = queue.popleft()
        for ny, nx in ((y + 1, x), (y - 1, x), (y, x + 1), (y, x - 1)):
            if 0 <= ny < h and 0 <= nx < w and not solid[ny, nx] and not outside[ny, nx]:
                outside[ny, nx] = True
                queue.append((ny, nx))
    return outside


def components(region):
    h, w = region.shape
    label = np.zeros(region.shape, dtype=np.int32)
    found = []
    for y in range(h):
        for x in range(w):
            if region[y, x] and not label[y, x]:
                n = len(found) + 1
                label[y, x] = n
                queue = deque([(y, x)])
                ys, xs = [], []
                while queue:
                    cy, cx = queue.popleft()
                    ys.append(cy)
                    xs.append(cx)
                    for ny, nx in ((cy + 1, cx), (cy - 1, cx), (cy, cx + 1), (cy, cx - 1)):
                        if 0 <= ny < h and 0 <= nx < w and region[ny, nx] and not label[ny, nx]:
                            label[ny, nx] = n
                            queue.append((ny, nx))
                found.append((len(ys), min(ys), max(ys), min(xs), max(xs)))
    return label, found


def nitro_atlas():
    day = load(NITRO_DIR / "nos-bottle-day.png")
    night = load(NITRO_DIR / "nos-bottle-night.png")
    alpha = np.asarray(day)[:, :, 3]
    solid = alpha >= SOLID
    outside = flood_outside(solid)
    inside = ~solid & ~outside
    label, found = components(inside)
    body = max(range(len(found)), key=lambda i: found[i][0])
    _, top, bottom, left, right = found[body]
    mask = np.zeros_like(inside)
    for i, (_, t, b, l, r) in enumerate(found):
        if t >= top and b <= bottom and l >= left and r <= right:
            mask |= label == i + 1
    for _ in range(2):   # grown under the outline, never outside it
        grown = mask.copy()
        grown[1:, :] |= mask[:-1, :]
        grown[:-1, :] |= mask[1:, :]
        grown[:, 1:] |= mask[:, :-1]
        grown[:, :-1] |= mask[:, 1:]
        mask = grown & ~outside
    # One box for all three: what either picture covers.
    boxes = [Image.fromarray(alpha).getbbox(), night.getchannel("A").getbbox()]
    x0 = min(b[0] for b in boxes); y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes); y1 = max(b[3] for b in boxes)
    tw, th = x1 - x0, y1 - y0
    mask_image = Image.new("RGBA", (TILE, TILE), (0, 0, 0, 0))
    mask_image.putalpha(Image.fromarray((mask * 255).astype(np.uint8)))
    white = Image.new("RGBA", (TILE, TILE), (255, 255, 255, 0))
    white.putalpha(mask_image.getchannel("A"))
    width, height = 3 * tw + 4 * GUTTER, th + 2 * GUTTER
    atlas = Image.new("RGBA", (width, height), (0, 0, 0, 0))
    for k, tile in enumerate((white, day, night)):
        atlas.paste(tile.crop((x0, y0, x1, y1)), (GUTTER + k * (tw + GUTTER), GUTTER))
    atlas.save(NITRO_DIR / "nitro-atlas.png", optimize=True)
    print(f"nitro-atlas.png {width}x{height}: tiles {tw}x{th}; "
          f"the body's rows {top - y0} to {bottom + 1 - y0} of {th} "
          f"(kInsideTop {(top - y0) / th:.4f}, kInsideBottom {(bottom + 1 - y0) / th:.4f})")
    return atlas, mask


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--preview", metavar="DIR", help="write both atlases over grey, to look at")
    args = parser.parse_args()
    actions = action_atlas()
    nitro, _ = nitro_atlas()
    if args.preview:
        out = Path(args.preview)
        out.mkdir(parents=True, exist_ok=True)
        for name, atlas in (("actions", actions), ("nitro", nitro)):
            grey = Image.new("RGBA", atlas.size, (70, 70, 70, 255))
            grey.alpha_composite(atlas)
            grey.save(out / f"{name}-preview.png")


if __name__ == "__main__":
    main()
