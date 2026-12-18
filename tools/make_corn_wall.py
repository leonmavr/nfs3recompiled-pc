#!/usr/bin/env python3
"""Hometown's corn field's wall cards (trk000 #73) drawn as grass, behind the 3D rows of
corn thrashmodels.cpp draws along them ("keep" in assets/trees/models.txt): the cards
still fill the gap where the game's wall stood (no sky shows under or behind the plants),
but as the ground beside them, not as a flat picture of corn.

    python3 tools/make_corn_wall.py     (after tools/texture_pack.py has made the grass)

The pack's picture of Hometown's grass (#83, tools/texture_pack.py) copied as the wall's
(gamedata/texturepack/64_390c8004.png), turned a quarter (the wall's picture lies on its
side: its ground at the right edge), so its grain runs as on the ground beside it.
(A first try drew the field seen deep -- rows of the corn rendered going back -- and
it read as a cheap flat picture, 2026-12-18.)
"""
import sys
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
PACK = ROOT / "gamedata" / "texturepack"
GRASS = PACK / "64_1b01d17e.png"    # Hometown's grass (trk000 #83), the pack's
WALL = PACK / "64_390c8004.png"     # the corn field's wall (trk000 #73)


def main():
    if not GRASS.exists():
        sys.exit("%s: no grass in the pack (python3 tools/texture_pack.py grass --tracks 0)" % GRASS)
    Image.open(GRASS).convert("RGB").transpose(Image.Transpose.ROTATE_90).save(WALL)
    print("written", WALL)


if __name__ == "__main__":
    main()
