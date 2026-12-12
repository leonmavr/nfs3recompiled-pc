"""A car past the fiftieth place is loaded from its own folder, not traffic's.

`sub_42c950` builds the path of a race car's model from its number: 0 to 49
is a car (carmodel/<name>), 50 to 0x1f3 a traffic body (carmodel/traffic/
<name>).  With more than fifty cars installed a car's place is a number from
50 on too, so a player's or an opponent's car at place 50 or more went down the
traffic path and came up as a traffic body.  A number in that range that has a
car loaded at that place (`sub_439a50`) now takes the car's path; only one with
none is a traffic body.

Traffic is never tested so: its ids are 50 to 66 as well, and with more than
fifty cars a car is loaded at each of those places, so traffic came up as
player cars (a Zonda among the traffic).  A record from the race's traffic --
the last [0x6fd528] of the [0x6fd510] records at 0x6fd52c, which run players,
opponents, cops, traffic -- always takes the traffic path.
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
       "    // Port (tools/apply_car_model_path.py): a racer's number from 50 on is still a car where one is loaded at that place; traffic's is always a traffic body.\n"
       "    if (!cpu.flags.zf && (cpu.flags.sf == cpu.flags.of))\n"
       "    {\n"
       "        // The race's records: players, opponents, cops, then traffic (sub_473bf0, sub_474640).\n"
       "        constexpr x86::reg32 kRecords = 0x6fd52c, kRecordSize = 0x6c;\n"
       "        constexpr x86::reg32 kRaceCars = 0x6fd510, kTrafficCount = 0x6fd528;\n"
       "        constexpr x86::reg32 kLastTrafficId = 0x1f3;\n"
       "        const x86::reg32 slot = (cpu.edx - kRecords) / kRecordSize;\n"
       "        const x86::reg32 firstTraffic =\n"
       "            app->getMemory<x86::reg32>(kRaceCars) - app->getMemory<x86::reg32>(kTrafficCount);\n"
       "        const bool traffic = cpu.edx >= kRecords && slot >= firstTraffic;\n"
       "        bool loadedCar = false;\n"
       "        if (!traffic && cpu.ebx <= kLastTrafficId)\n"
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
