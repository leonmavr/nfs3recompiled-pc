"""A car past the fiftieth place has its name in the race summary.

`sub_439250` names a car or a traffic body by its number: 0x1f4 on from a
table, 50 to 0x1f3 a traffic body's fixed text (blank), else the car record's
name.  With more than fifty cars a car's place is a number from 50 on too, so
its name came out blank in the race summary.  A number in that range that has
a car loaded at that place (`sub_439a50`) now takes the record's name.
"""
from pathlib import Path

FILE = "nfs3hp.9.cpp"
OLD = ("    // 00439276  b8804f5500             -mov eax, 0x554f80\n"
       "    cpu.eax = 5590912 /*0x554f80*/;\n")
NEW = ("    // Port (tools/apply_car_name.py): a car loaded at this place is named by its record.\n"
       "    {\n"
       "        cpu.esp -= 4;\n"
       "        sub_439a50(app, cpu.sync());\n"
       "        cpu.reload();\n"
       "        if (cpu.terminate) return;\n"
       "        if (cpu.eax != 0)\n"
       "        {\n"
       "            cpu.eax += 0x10;\n"
       "            cpu.ebp = app->getMemory<x86::reg32>(cpu.esp);\n"
       "            cpu.esp += 4;\n"
       "            cpu.esp += 4;\n"
       "            return;\n"
       "        }\n"
       "    }\n"
       "    // 00439276  b8804f5500             -mov eax, 0x554f80\n"
       "    cpu.eax = 5590912 /*0x554f80*/;\n")


def apply(root: Path) -> None:
    path = root / "src/nfs3hp/disassembly" / FILE
    with open(path, newline="") as handle:
        text = handle.read()
    if "apply_car_name" in text:
        return
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    old = OLD.replace("\n", eol)
    if text.count(old) != 1:
        raise RuntimeError("%s: unexpected shape at 00439276" % FILE)
    text = text.replace(old, NEW.replace("\n", eol))
    with open(path, "w", newline="") as handle:
        handle.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
