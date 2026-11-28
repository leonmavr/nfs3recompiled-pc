"""A car's name in the car lists is not limited to fifty cars.

`sub_43a580`'s scan gives every car a language-text number, `place + 0x7bd`,
in two of the per-car tables (A and C of car_arrays.h), and the car lists show
the name that number stands for.  0x7bd to 0x7ee is fifty numbers, and the
numbers after them belong to other text -- the controllers' (0x855) and the
port's paint effects (0x900) -- so the fifty-first car's number named nothing
and its row in every car list was blank: the lists looked cut off at fifty.

The number is now `carTextId(place)` (car_slots.h): the first fifty cars keep
0x7bd + place, the rest start at kCarTextFar (0x940), clear of the other text,
and specialText answers both.  This patches the two places the scan adds the
base.
"""
from pathlib import Path

FILE = "nfs3hp.9.cpp"
OLD = "(cpu.eax) += x86::reg32(x86::sreg32(1981 /*0x7bd*/));"
NEW = "cpu.eax = carTextId(cpu.eax);"
NOTE = "    // Port (tools/apply_car_text.py): a car's name text number is carTextId(place), not 0x7bd + place.\n"
# 0043a3c2 and 0043a451: `add eax, 0x7bd` in the scan's two loops.
SITES = ("0043a3c2", "0043a451")


def apply(root: Path) -> None:
    path = root / "src/nfs3hp/disassembly" / FILE
    with open(path, newline="") as handle:
        text = handle.read()
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    for address in SITES:
        found = text.find("// " + address)
        if found < 0:
            raise RuntimeError("%s: no instruction %s" % (FILE, address))
        start = text.rfind("\n", 0, found) + 1
        stop = text.find(eol + "    // 00", found)
        block = text[start:stop]
        if NEW in block:
            continue
        if block.count(OLD) != 1:
            raise RuntimeError("%s: unexpected shape at %s" % (FILE, address))
        text = text[:start] + block.replace(OLD, NOTE.replace("\n", eol) + "    " + NEW, 1) + text[stop:]
    with open(path, "w", newline="") as handle:
        handle.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
