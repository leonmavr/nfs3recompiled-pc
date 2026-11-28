"""A car past the fiftieth place is loaded from its own folder, not traffic's.

`sub_42c950` builds the path of a race car's model from its number: 0 to 49
is a car (carmodel/<name>), 50 to 0x1f3 a traffic body (carmodel/traffic/
<name>).  With more than fifty cars installed a car's place is a number from
50 on too, so a player's or an opponent's car at place 50 or more went down the
traffic path and came up as a traffic body.  A number in that range that has a
car loaded at that place (`sub_439a50`) now takes the car's path; only one with
none is a traffic body.
"""
from pathlib import Path

FILE = "nfs3hp.7.cpp"
OLD = ("    // 0042c9e3  7f1e                   -jg 0x42ca03\n"
       "    if (!cpu.flags.zf && (cpu.flags.sf == cpu.flags.of))\n"
       "    {\n"
       "        goto L_0x0042ca03;\n"
       "    }\n"
       "    // 0042c9e5  8b4214 ")
NEW = ("    // 0042c9e3  7f1e                   -jg 0x42ca03\n"
       "    // Port (tools/apply_car_model_path.py): a number from 50 on is still a car where one is loaded at that place.\n"
       "    if (!cpu.flags.zf && (cpu.flags.sf == cpu.flags.of))\n"
       "    {\n"
       "        bool loadedCar = false;\n"
       "        if (cpu.ebx <= 0x1f3)\n"
       "        {\n"
       "            cpu.eax = cpu.ebx;\n"
       "            cpu.esp -= 4;\n"
       "            sub_439a50(app, cpu.sync());\n"
       "            cpu.reload();\n"
       "            if (cpu.terminate) return;\n"
       "            loadedCar = cpu.eax != 0;\n"
       "        }\n"
       "        if (!loadedCar)\n"
       "            goto L_0x0042ca03;\n"
       "    }\n"
       "    // 0042c9e5  8b4214 ")


def apply(root: Path) -> None:
    path = root / "src/nfs3hp/disassembly" / FILE
    with open(path, newline="") as handle:
        text = handle.read()
    if "apply_car_model_path" in text:
        return
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    old = OLD.replace("\n", eol)
    if text.count(old) != 1:
        raise RuntimeError("%s: unexpected shape at 0042c9e3" % FILE)
    text = text.replace(old, NEW.replace("\n", eol))
    with open(path, "w", newline="") as handle:
        handle.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
