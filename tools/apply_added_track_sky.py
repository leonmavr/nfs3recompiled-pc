"""The sky over an added track, everywhere on it; never patch input EXEs.

sub_47a4c0 says whether a view has no sky.  Lost Canyons (track 5) has none at
its nodes 906 to 1064, its long tunnel, by those numbers in the code -- so a
track added in its place (gamedata/tracks/trk014, Raceway #3) had a black sky
between two of its own tunnels.  The track it compares goes through
nfs3hp::skylessTrack (native_track_imports.cpp), which is no track of the
game's in a race on an added one.
"""
from pathlib import Path

from tools.apply_track_detail import apply as apply_sites

HEADER = "// Port (tools/apply_added_track_sky.py): defined in native_track_imports.cpp.\n"

SITES = [
    ("nfs3hp.19.cpp", "0047a4f2  833dacd46f0005",
     "        x86::reg32 tmp1 = app->getMemory<x86::reg32>(x86::reg32(7328940) /* 0x6fd4ac */);",
     "        x86::reg32 tmp1 = skylessTrack(app->getMemory<x86::reg32>(x86::reg32(7328940) /* 0x6fd4ac */)); /* port: Lost Canyons' tunnel, not an added track's place */",
     "x86::reg32 skylessTrack(x86::reg32 track);\n"),
]


def apply(root):
    apply_sites(root, SITES, HEADER)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
