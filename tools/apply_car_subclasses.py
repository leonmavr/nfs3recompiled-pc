"""The sub-class rows of the opponent list, where the game builds the list.

The opponent screen's list is a table of its own (car_arrays.h): None, Class
A, B, C - all, then Class AAA, AA, A, BB, B, CC, C, written at startup
(native_ai.cpp, installOpponentRows); no individual cars.

The screens that show one car, the showcase and the comparison, find it by the
opponent setting less four (`lea ecx, [edx - 4]` at 0x45356b, 0x45452c and
0x4545b0), and for a sub-class row there is no such place: opponentPlace
answers the first car of the sub-class instead.
"""
from pathlib import Path

DISASSEMBLY = "src/nfs3hp/disassembly"
NOTE = "    // Port (tools/apply_car_subclasses.py): %s\n"
INCLUDE = '#include "native_car_classes.h"\n'
# (file, instruction address, old, new, why)
SITES = [
    # The class the car lists show in italics beside a car's name: its class's
    # text (0xbe + the class), now its sub-class's.
    ("nfs3hp.16.cpp", "00463bc5", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = carClassTextBias(app, c.eax); c.esp += 4; }", "the sub-class, not the class."),
    # The game names its three class rows each time it builds its lists.
    ("nfs3hp.9.cpp", "0043a354", "cpu.edx = 190 /*0xbe*/;", "cpu.edx = classRowText(190);", "\"Class A - all\"."),
    ("nfs3hp.9.cpp", "0043a359", "cpu.ebx = 191 /*0xbf*/;", "cpu.ebx = classRowText(191);", "\"Class B - all\"."),
    ("nfs3hp.9.cpp", "0043a35e", "cpu.ecx = 192 /*0xc0*/;", "cpu.ecx = classRowText(192);", "\"Class C - all\"."),
    # The list's length (a car's row after four), where the game wraps a row
    # round it, and the class of a row, where it looks for a car of the
    # player's class (sub_43aaf0 and what it calls): the list is the sub-classes
    # now, not the cars.
    ("nfs3hp.10.cpp", "0043ac45", "cpu.ebx = x86::reg32(cpu.esi + x86::reg32(4) /* 0x4 */);",
     "cpu.ebx = opponentRowCount();", "the list's rows."),
    ("nfs3hp.10.cpp", "0043ae3c", "cpu.ebx = x86::reg32(cpu.eax + x86::reg32(4) /* 0x4 */);",
     "cpu.ebx = opponentRowCount();", "the list's rows."),
    ("nfs3hp.10.cpp", "0043ae0d", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = opponentRowClass(app, c.eax); c.esp += 4; }", "a sub-class row's class."),
    ("nfs3hp.10.cpp", "0043ae28", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = opponentRowClass(app, c.eax); c.esp += 4; }", "a sub-class row's class."),
    # The opponent screen shows a 3D car for a car chosen (setting 4 and up),
    # none for a class; a sub-class is a class (opponentSettingForModel).
    ("nfs3hp.14.cpp", "00453560", "cpu.edx = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);",
     "cpu.edx = opponentSettingForModel(app);", "no car for a sub-class row."),
    ("nfs3hp.15.cpp", "00454521", "cpu.ecx = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);",
     "cpu.ecx = opponentSettingForModel(app);", "no car for a sub-class row."),
    ("nfs3hp.15.cpp", "004545a5", "cpu.ecx = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);",
     "cpu.ecx = opponentSettingForModel(app);", "no car for a sub-class row."),
    # And the code that loads and draws that car: "setting 4 and up is a car".
    ("nfs3hp.17.cpp", "00466d4f", "x86::reg32 tmp1 = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);", "x86::reg32 tmp1 = opponentSettingForModel(app);", "no car for a sub-class row."),
    ("nfs3hp.17.cpp", "00467603", "x86::reg32 tmp1 = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);", "x86::reg32 tmp1 = opponentSettingForModel(app);", "no car for a sub-class row."),
    ("nfs3hp.17.cpp", "00467679", "x86::reg32 tmp1 = app->getMemory<x86::reg32>(x86::reg32(7328980) /* 0x6fd4d4 */);", "x86::reg32 tmp1 = opponentSettingForModel(app);", "no car for a sub-class row."),
    # sub_461aa0 puts the game's own " (A)", " (B)", " (C)" after a car's name
    # in a list's closed text; the name carries its sub-class now (specialText),
    # so only the one stays.  Answer 3, which it takes for no class.
    ("nfs3hp.16.cpp", "00461b0b", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = 3; c.esp += 4; }", "no class letter after a sub-class row."),
    ("nfs3hp.16.cpp", "00461b94", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = classSuffixKey(app, c.eax); c.esp += 4; }", "the sub-class replaces the class letter."),
    ("nfs3hp.16.cpp", "00461c19", "sub_439730(app, cpu.sync());",
     "{ x86::CPU& c = cpu.sync(); c.eax = classSuffixKey(app, c.eax); c.esp += 4; }", "the sub-class replaces the class letter."),
    # The italic class beside a list's text is the car's, not a sub-class row's.
    ("nfs3hp.16.cpp", "00463ba0", "if (cpu.flags.zf || (cpu.flags.sf != cpu.flags.of))",
     "if (true)", "the opponent list has no cars: no italic class for it."),
]


def site(text, file, address, old, new, what):
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    anchor = "// " + address
    found = text.find(anchor)
    if found < 0:
        raise RuntimeError("%s: no instruction %s" % (file, address))
    start = text.rfind("\n", 0, found) + 1
    ends = [text.find(eol + indent + "// 00", found) for indent in ("", "    ")]
    ends = [end for end in ends if end >= 0]
    stop = min(ends)
    block = text[start:stop]
    new = new.replace("\n", eol)
    if new in block:
        return text
    if block.count(old) != 1:
        raise RuntimeError("%s: unexpected shape at %s" % (file, address))
    return text[:start] + block.replace(old, (NOTE % what).replace("\n", eol) + "    " + new, 1) + text[stop:]


def apply(root: Path) -> None:
    files = sorted({file for file, *_ in SITES})
    for file in files:
        path = root / DISASSEMBLY / file
        text = path.read_text(newline="")
        eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
        for f, address, old, new, what in SITES:
            if f == file:
                text = site(text, file, address, old, new, what)
        include = INCLUDE.replace("\n", eol)
        if include not in text:
            first = text.find("namespace nfs3hp")
            text = text[:first] + include + eol + text[first:]
        path.write_text(text, newline="")


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
