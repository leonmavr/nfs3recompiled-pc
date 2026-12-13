#!/usr/bin/env python3
"""Add an NFS3 add-on track to the game as a track of its own.

    python3 tools/import_track.py                       # every .zip in import/tracks
    python3 tools/import_track.py PATH.zip [--name "Mystic Peaks"] [--base 7]
    python3 tools/import_track.py --list
    python3 tools/import_track.py --remove trk010 | --remove "Mystic Peaks"
    python3 tools/import_track.py --dry-run ...

An add-on track for Need for Speed III is made to replace one of the game's
nine: its files carry that track's number (tr00.frd for Hometown, tr07.frd for
The Summit) and its readme says to put them over gamedata/tracks/trk00N.  This
tool puts them in a folder of their own instead -- gamedata/tracks/trk009,
trk010, ... -- with a track.ini that names the track and the slot it was made
for (its base):

    [track]
    name=Mystic Peaks
    base=7
    source=nfsaddons.com__1616372339_1271104852-mystic-peaks.zip

The game's own nine tracks are not touched.  The port lists every such folder
on the Location screen after the game's nine (src/nfs3hp/native_track_imports.cpp)
and, for a race on one, reads that folder where the game asks for its base's
(trk00N): the game itself still races on track N -- its tables of nine, the
place names, the music, the cops' region, the weather's kind, the leaves -- with
the add-on's road, objects, textures, horizon and collision, which is what the
add-on was made and tested for.

What goes in the folder: every file of the archive, flattened out of its
folders and in lower case (the readmes and the like left out); a slide for the
loading screen (T7_00.QFS) is kept too, and shown in place of the base's.
Nothing is borrowed from the base: a file the add-on lacks is missing for the
game, as it was when the readme's own install put the add-on in place of the
whole folder (the speed tables, for one: the opponents then aim for 64 m/s).

The road (trNN.frd) is checked before anything is written: read the way the
game's loader reads it, every byte, and its size against the 0x310000-byte
arena the game reads a track into (tools/port_track.py).

The base is taken from the files' names (trNN.frd); --base says it when an
archive has none.  The name is the archive's, made readable
("nfsaddons.com__1615937684_autumn-valley-speedway.zip" is "Autumn Valley
Speedway"); --name gives another.  An archive whose road is already imported
(the same trNN.frd, byte for byte) is skipped.
"""

import argparse
import configparser
import hashlib
import re
import sys
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track  # noqa: E402  (the FRD reader and the arena's size)

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "gamedata" / "tracks"
IMPORT = ROOT / "import" / "tracks"

GAME_TRACKS = 9                 # trk000 .. trk008, the game's own
FIRST_IMPORTED = GAME_TRACKS    # trk009 is the first folder this tool writes
MOST_IMPORTED = 32              # the port's room for them (native_track_imports.h, kMostImported)
INI = "track.ini"
BASE_NAMES = ["Hometown", "Redrock Ridge", "Atlantica", "Rocky Pass", "Country Woods",
              "Lost Canyons", "Aquatica", "The Summit", "Empire City"]

# Files of an archive that are not the track's: its readme and the like.
NOT_TRACK = re.compile(r"(?i)(\.txt|\.doc|\.htm|\.html|\.url|\.diz|\.nfo|\.jpg|\.gif|\.png|\.bmp)$")
ROAD = re.compile(r"(?i)^tr([0-9a-f]{2})\.frd$")
SLIDE = re.compile(r"(?i)^t(\d)_\d\d\.qfs$")
# A name long enough to be the track's is at most this many characters: the
# Location list's column.
NAME_MOST = 24


class ImportError_(Exception):
    pass


def readable_name(archive):
    stem = Path(archive).stem
    stem = re.sub(r"^nfsaddons\.com__\d+_", "", stem)    # the site's prefix and upload number
    stem = re.sub(r"^\d+-", "", stem)                    # and a second number some carry
    words = [w for w in re.split(r"[-_ ]+", stem) if w]
    return " ".join(w.capitalize() for w in words)[:NAME_MOST] or "Imported Track"


def imported():
    """{folder name: (folder, ini section)} for every imported track, in order."""

    found = {}
    if not TRACKS.is_dir():
        return found
    for folder in sorted(TRACKS.iterdir()):
        ini = folder / INI
        if folder.is_dir() and ini.is_file():
            parser = configparser.ConfigParser(interpolation=None)
            parser.read(ini, encoding="utf-8")
            if parser.has_section("track"):
                found[folder.name] = (folder, parser["track"])
    return found


def next_folder():
    taken = {p.name for p in TRACKS.iterdir()} if TRACKS.is_dir() else set()
    for number in range(FIRST_IMPORTED, FIRST_IMPORTED + MOST_IMPORTED):
        name = f"trk{number:03d}"
        if name not in taken:
            return name
    raise ImportError_(f"no room: the port lists at most {MOST_IMPORTED} imported tracks")


def read_archive(path):
    """The archive's track files as {lower-case name: bytes}, flattened."""

    files = {}
    with zipfile.ZipFile(path) as archive:
        for info in archive.infolist():
            if info.is_dir():
                continue
            name = Path(info.filename.replace("\\", "/")).name.lower()
            if not name or NOT_TRACK.search(name):
                continue
            if name in files:
                raise ImportError_(f"{path.name}: two files called {name}")
            files[name] = archive.read(info)
    return files


def base_of(files, given):
    roads = [m for m in (ROAD.match(n) for n in files) if m]
    if given is not None:
        base = int(given)
    elif len(roads) == 1:
        base = int(roads[0].group(1), 16)
    else:
        raise ImportError_(f"{len(roads)} roads (trNN.frd) in the archive: --base says which track it replaces")
    if not 0 <= base < GAME_TRACKS:
        raise ImportError_(f"base {base} is not one of the game's tracks (0 to {GAME_TRACKS - 1})")
    return base


def check_files(files, base):
    """What the game asks a track folder for, against what the add-on has.
    Returns (missing that the game cannot race without, missing it can)."""

    n = f"{base:02x}"
    required = [f"tr{n}.frd", f"tr{n}.col", f"tr{n}0.qfs", "simhts.dat",
                f"3tr{n}.hrz", f"3tr{n}n.hrz", f"3tr{n}w.hrz", f"3tr{n}nw.hrz"]
    optional = ["sky.fsh", "speedsf.bin", "speedsr.bin", f"tr{n}.ccm", f"tut{n}b.bin", f"tut{n}f.bin",
                f"tr{n}1.qfs", f"tr{n}0_8.qfs", f"tr{n}1_8.qfs"]
    return [f for f in required if f not in files], [f for f in optional if f not in files]


def check_road(data):
    try:
        track = port_track.read_nfs3(data)
        end = port_track.loader_reads(data)
    except port_track.TrackError as error:
        raise ImportError_(f"the road cannot be read as the game reads it: {error}")
    if end != len(data):
        raise ImportError_(f"the game's loader would stop at {end:#x} of the road's {len(data):#x} bytes")
    share = port_track.arena(track) / port_track.ARENA
    if share > 1.0:
        raise ImportError_(f"the road wants {share:.0%} of the game's track arena")
    return len(track["blocks"]), share


def import_one(path, name=None, base=None, dry_run=False):
    files = read_archive(path)
    base = base_of(files, base)
    n = f"{base:02x}"
    road = files.get(f"tr{n}.frd")
    if road is None:
        raise ImportError_(f"{path.name}: no tr{n}.frd")
    digest = hashlib.sha1(road).hexdigest()
    for folder, section in imported().values():
        if section.get("road") == digest:
            return f"{path.name}: already imported as {folder.name} ({section.get('name')})"
    required, optional = check_files(files, base)
    if required:
        raise ImportError_(f"{path.name}: the game cannot race without {', '.join(required)}")
    blocks, share = check_road(road)
    name = (name or readable_name(path))[:NAME_MOST]
    folder = TRACKS / next_folder()
    lines = [f"{path.name}: {name} -> {folder.relative_to(ROOT)}, made for {BASE_NAMES[base]} (trk{base:03d}); "
             f"{blocks} blocks, {share:.0%} of the arena, {len(files)} files"]
    if optional:
        lines.append(f"  not in the add-on (the game goes without, as the readme's install had it): "
                     f"{', '.join(optional)}")
    for slide in (n for n in files if SLIDE.match(n)):
        if int(SLIDE.match(slide).group(1)) != base:
            lines.append(f"  {slide} is another track's slide: kept, but not shown")
        else:
            lines.append(f"  {slide}: the loading screen's slide")
    if dry_run:
        return "\n".join(lines) + "\n  (dry run: nothing written)"
    folder.mkdir(parents=True)
    for file_name, data in sorted(files.items()):
        (folder / file_name).write_bytes(data)
    ini = configparser.ConfigParser(interpolation=None)
    ini["track"] = {"name": name, "base": str(base), "source": path.name, "road": digest}
    with open(folder / INI, "w", encoding="utf-8") as handle:
        ini.write(handle)
    return "\n".join(lines)


def remove(which, dry_run=False):
    tracks = imported()
    match = [f for f, (_, s) in tracks.items() if which.lower() in (f.lower(), s.get("name", "").lower())]
    if not match:
        raise ImportError_(f"no imported track {which}; have: "
                           + ", ".join(f"{f} ({s.get('name')})" for f, (_, s) in tracks.items()))
    folder = tracks[match[0]][0]
    if not dry_run:
        for item in folder.iterdir():
            item.unlink()
        folder.rmdir()
    return f"removed {folder.relative_to(ROOT)}" + (" (dry run)" if dry_run else "")


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("archives", nargs="*", help=f"add-on .zip files (default: every one in {IMPORT})")
    parser.add_argument("--name", help="the track's name on the Location screen (one archive)")
    parser.add_argument("--base", type=int, help="the game's track the add-on replaces, 0 to 8 (one archive)")
    parser.add_argument("--list", action="store_true", help="the imported tracks")
    parser.add_argument("--remove", metavar="TRACK", help="take an imported track away (its folder or name)")
    parser.add_argument("--dry-run", action="store_true", help="say what would be done, write nothing")
    args = parser.parse_args()
    try:
        if args.list:
            for folder, (_, section) in imported().items():
                base = int(section.get("base", "0"))
                print(f"{folder}  {section.get('name')}  (made for {BASE_NAMES[base]}, from {section.get('source')})")
            return 0
        if args.remove:
            print(remove(args.remove, args.dry_run))
            return 0
        archives = [Path(a) for a in args.archives] or sorted(IMPORT.glob("*.zip"))
        if not archives:
            raise ImportError_(f"no archives given and none in {IMPORT}")
        if len(archives) > 1 and (args.name or args.base is not None):
            raise ImportError_("--name and --base are for one archive at a time")
        failed = 0
        for archive in archives:
            try:
                print(import_one(archive, args.name, args.base, args.dry_run))
            except (ImportError_, zipfile.BadZipFile) as error:
                print(f"{archive.name}: {error}", file=sys.stderr)
                failed += 1
        return 1 if failed else 0
    except ImportError_ as error:
        print(error, file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
