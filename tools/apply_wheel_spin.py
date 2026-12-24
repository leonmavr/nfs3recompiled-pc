"""The cars' wheels turning as fast as they roll; never patch input EXEs.

src/nfs3hp/native_wheels.cpp has the why: sub_4b9140 (the front wheels) and
sub_4b9280 (the rear) hand carWheelTurn the ticks since they last turned them,
and are left none to add of their own when it has done it.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_wheel_spin.py): defined in native_wheels.cpp.\n"

DECLARATION = "bool carWheelTurn(win32::WinApplication* app, x86::reg32 car, x86::reg32 axle, x86::reg32 ticks);\n"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.26.cpp", "004b9172  89c6",
     "    cpu.esi = cpu.eax;",
     "    cpu.esi = carWheelTurn(app, cpu.ecx, 0u, cpu.eax) ? 0u : cpu.eax; /* port: as fast as they roll */"),
    ("nfs3hp.26.cpp", "004b92b1  89c3",
     "    cpu.ebx = cpu.eax;",
     "    cpu.ebx = carWheelTurn(app, cpu.ecx, 1u, cpu.eax) ? 0u : cpu.eax; /* port: as fast as they roll */"),
]

NAMESPACE = "namespace nfs3hp\n{\n"


def apply(root):
    for name in dict.fromkeys(site[0] for site in SITES):
        path = root / "src/nfs3hp/disassembly" / name
        with path.open("r", newline="") as source:
            text = source.read()
        eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"

        def native(s):
            return eol.join(s.split("\n"))

        declaration = native(HEADER + DECLARATION)
        if declaration not in text:
            namespace = native(NAMESPACE)
            if text.count(namespace) != 1:
                raise RuntimeError("%s: namespace opening changed" % name)
            text = text.replace(namespace, namespace + declaration, 1)

        for _, instruction, old, new in (site for site in SITES if site[0] == name):
            old, new = native(old), native(new)
            anchor = "    // " + instruction + "  "
            start = text.find(anchor)
            if start < 0:
                raise RuntimeError("%s: no instruction %s" % (name, instruction))
            stop = text.find(eol + "L_0x", start + len(anchor))
            following = text.find(eol + "    // 00", start + len(anchor))
            if stop < 0 or (0 <= following < stop):
                stop = following
            if stop < 0:
                raise RuntimeError("%s: runaway block at %s" % (name, instruction))
            block = text[start:stop]
            if new in block:
                continue
            if block.count(old) != 1:
                raise RuntimeError("%s: unexpected shape at %s" % (name, instruction))
            text = text[:start] + block.replace(old, new, 1) + text[stop:]

        with path.open("w", newline="") as out:
            out.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
