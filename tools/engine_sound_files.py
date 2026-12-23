"""Where a car's engine sound is kept, for engine_sound.py and import_car.py.

The sound itself is in the car: car.viv, and the loose banks beside it.  Two
things of it are elsewhere, and go when the car does (forget):

    gamedata/carsounds_original/<car>/     its banks from before the first install
    tools/engine_sounds/presets.json       its line of slider settings

The first is under gamedata/ so that game_assets.sh packs it with the cars.
Nothing here needs more than Python itself.
"""
import json
import os
import shutil
from pathlib import Path

PRESETS = Path(__file__).resolve().parent / "engine_sounds" / "presets.json"
ORIGINALS = "carsounds_original"


def originals_of(carmodel, name):
    """The folder of a car's banks from before, whether or not it is there."""
    return Path(carmodel).parent / ORIGINALS / name.lower()


def write_whole(path, data):
    """Written beside and moved over it, so nothing is ever left half a file."""
    path = Path(path)
    temporary = path.with_name(path.name + ".new")
    temporary.write_bytes(data)
    os.replace(temporary, path)


def load_presets():
    return json.loads(PRESETS.read_text(encoding="utf-8"))


def save_presets(presets):
    """One line a family and a car, so a change to one is one line of the diff."""
    parts = []
    for section in ("families", "cars"):
        rows = ["    %s: %s" % (json.dumps(k), json.dumps(v, ensure_ascii=False))
                for k, v in sorted(presets[section].items())]
        parts.append('  "%s": {\n%s\n  }' % (section, ",\n".join(rows)))
    write_whole(PRESETS, ("{\n" + ",\n".join(parts) + "\n}\n").encode("utf-8"))


def kept_of(carmodel, name):
    """(its old banks' files, its preset or None): what forget() would take."""
    folder = originals_of(carmodel, name)
    files = sorted(p for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
    return files, load_presets()["cars"].get(name.lower()) if PRESETS.is_file() else None


def forget(carmodel, name):
    """Take out what is kept of a car's engine sound outside the car: a car
    imported later under the same name must not find it."""
    folder = originals_of(carmodel, name)
    if folder.is_dir():
        shutil.rmtree(folder)
    if PRESETS.is_file():
        presets = load_presets()
        if presets["cars"].pop(name.lower(), None) is not None:
            save_presets(presets)
