"""An added track's own 3D map in the menus; never patch input EXEs.

The menus' map is a model loaded by the track's number, [0x6fd4ac]: sub_468670
loads another when the one shown is not that one's, sub_467c40 begins the
loading and keeps the number.  An added track has its base's number there, so
it got the base's map, and two of one base would have shared one.  Both go
through native_track_imports.cpp: trackMapNumber gives an added track a number
of its own, loadingTrackMap also has its map made (native_track_map.cpp).
"""
from pathlib import Path

from tools.apply_track_detail import apply as apply_sites

HEADER = "// Port (tools/apply_added_track_map.py): defined in native_track_imports.cpp.\n"

SITES = [
    ("nfs3hp.17.cpp", "0046871d  8b35acd46f00",
     "    cpu.esi = app->getMemory<x86::reg32>(x86::reg32(7328940) /* 0x6fd4ac */);",
     "    cpu.esi = trackMapNumber(app->getMemory<x86::reg32>(x86::reg32(7328940) /* 0x6fd4ac */)); /* port: an added track's own map */",
     "x86::reg32 trackMapNumber(x86::reg32 track);\n"),
    ("nfs3hp.17.cpp", "00467ce4  66a1acd46f00",
     "    cpu.ax = app->getMemory<x86::reg16>(x86::reg32(7328940) /* 0x6fd4ac */);",
     "    cpu.ax = x86::reg16(loadingTrackMap(app->getMemory<x86::reg32>(x86::reg32(7328940) /* 0x6fd4ac */))); /* port: an added track's own map */",
     "x86::reg32 loadingTrackMap(x86::reg32 track);\n"),
]


def apply(root):
    apply_sites(root, SITES, HEADER)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
