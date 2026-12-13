"""A car past the fiftieth place is painted in its race colour, not left white.

`sub_4b7d30` loads a race car's texture.  A car whose number ([record+0x14])
is 0 to 49 takes it painted in the colour its race record chose (`sub_4b7a60`
with ecx = record + 0x20: the paint, `sub_49d450`, puts the car's colour on
every texel of `car00.tga` whose alpha is under 0x80).  Any other number --
traffic, the police -- shares a texture with a car of the same body, or
loads one with no colour (ecx = 0).  With more than fifty cars installed, a
car's place is a number from 50 on too, so every car past the fiftieth (the
Eleanor, and many opponents) came out in its texture's own grey or white,
whatever colour was chosen; its dot on the minimap had that colour.  A number
from 50 to 0x1f3 with a car loaded at that place (`sub_439a50`) now takes
the painted path, unless the record is one of the race's traffic (the last
[0x6fd528] of the [0x6fd510] records at 0x6fd52c), whose ids, 50 to 66, are
places too.
"""
from pathlib import Path

FILE = "nfs3hp.25.cpp"
OLD = ("    // 004b7db8  7f3f                   -jg 0x4b7df9\n"
       "    if (!cpu.flags.zf && (cpu.flags.sf == cpu.flags.of))\n"
       "    {\n"
       "        goto L_0x004b7df9;\n"
       "    }\n")
NEW = ("    // 004b7db8  7f3f                   -jg 0x4b7df9\n"
       "    // Port (tools/apply_car_paint.py): a racer's number from 50 on is painted too where a car is loaded at that place.\n"
       "    if (!cpu.flags.zf && (cpu.flags.sf == cpu.flags.of))\n"
       "    {\n"
       "        // The race's records: players, opponents, cops, then traffic (sub_473bf0, sub_474640).\n"
       "        constexpr x86::reg32 kRecords = 0x6fd52c, kRecordSize = 0x6c;\n"
       "        constexpr x86::reg32 kRaceCars = 0x6fd510, kTrafficCount = 0x6fd528;\n"
       "        constexpr x86::reg32 kLastTrafficId = 0x1f3, kCarRecord = 0x220;\n"
       "        const x86::reg32 record = app->getMemory<x86::reg32>(app->getMemory<x86::reg32>(cpu.ebp - 4) + kCarRecord);\n"
       "        const x86::reg32 firstTraffic =\n"
       "            app->getMemory<x86::reg32>(kRaceCars) - app->getMemory<x86::reg32>(kTrafficCount);\n"
       "        const bool traffic = record >= kRecords && (record - kRecords) / kRecordSize >= firstTraffic;\n"
       "        bool loadedCar = false;\n"
       "        if (!traffic && cpu.esi <= kLastTrafficId)\n"
       "        {\n"
       "            const x86::reg32 eax = cpu.eax, edx = cpu.edx;\n"
       "            cpu.eax = cpu.esi;\n"
       "            cpu.esp -= 4;\n"
       "            sub_439a50(app, cpu.sync());\n"
       "            cpu.reload();\n"
       "            if (cpu.terminate) return;\n"
       "            loadedCar = cpu.eax != 0;\n"
       "            cpu.eax = eax;\n"
       "            cpu.edx = edx;\n"
       "        }\n"
       "        if (!loadedCar)\n"
       "            goto L_0x004b7df9;\n"
       "    }\n")


def apply(root: Path) -> None:
    path = root / "src/nfs3hp/disassembly" / FILE
    with open(path, newline="") as handle:
        text = handle.read()
    if "apply_car_paint" in text:
        return
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    old = OLD.replace("\n", eol)
    if text.count(old) != 1:
        raise RuntimeError("%s: unexpected shape at 004b7db8" % FILE)
    text = text.replace(old, NEW.replace("\n", eol))
    with open(path, "w", newline="") as handle:
        handle.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
