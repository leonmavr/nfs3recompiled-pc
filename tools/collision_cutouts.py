#!/usr/bin/env python3
"""The see-through pictures' shapes, for the scenery's walls (assets/collision/cutouts.txt).

    python3 tools/collision_cutouts.py

A polygon of the track that stands in the road with a picture cut out by its key (the
texture block's flag 4: fences, railings, grates, a tree's or a hedge's card) is a wall only
where its picture is solid (src/nfs3hp/native_objects.cpp, sceneryOf): a fence is hit, the
empty sides of a tree's card are driven through.  So for each such picture of each track,
its solid texels (alpha 128 or more) as a GRID x GRID map -- a cell solid when SOLID of its
texels are -- written as

    track N
    picture <its index in trNN0.qfs> <GRID x GRID bits, a row at a time from the picture's top,
            each row's first column its highest bit: hex>
"""
import struct
import sys
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track                       # noqa: E402
from export_textures import fsh         # noqa: E402
from texture_pack import decode1555, track_files, GAME_TRACKS   # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "collision" / "cutouts.txt"
GRID = 16
SOLID = 0.3
CUT_OUT = 4


def main():
    lines = ["# Made by python3 tools/collision_cutouts.py: the cut-out pictures' solid texels, %d x %d" % (GRID, GRID),
             "# (src/nfs3hp/native_objects.cpp: a cut-out polygon in the road is a wall only where it is solid)"]
    for number in range(GAME_TRACKS):
        frd, qfss = track_files(number)
        if not frd.exists() or not qfss:
            continue
        track = port_track.read_nfs3(frd.read_bytes())
        wanted = sorted({struct.unpack_from("<H", e, 45)[0] for e in track["lights"] if e[40] & CUT_OUT})
        data, recs = fsh(qfss[0].read_bytes())
        lines.append("track %d" % number)
        made = 0
        for q in wanted:
            if q >= len(recs):
                continue
            name, code, w, h, off = recs[q]
            if code != 0x7e or w % GRID or h % GRID:
                continue
            solid = decode1555(data, off, w, h)[..., 3] >= 128
            cells = solid.reshape(GRID, h // GRID, GRID, w // GRID).mean(axis=(1, 3)) >= SOLID
            bits = 0
            for row in cells:
                for cell in row:
                    bits = bits << 1 | int(cell)
            lines.append("picture %d %0*x" % (q, GRID * GRID // 4, bits))
            made += 1
        print("trk%03d: %d cut-out pictures" % (number, made))
    OUT.parent.mkdir(parents=True, exist_ok=True)
    OUT.write_text("\n".join(lines) + "\n")
    print("written", OUT)


if __name__ == "__main__":
    main()
