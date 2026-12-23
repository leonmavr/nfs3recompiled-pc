"""The gear change heard in every view; never patch input EXEs.

src/nfs3hp/native_shift_sound.cpp has the why.  sub_416d90 plays a gear
change only when sub_423b00 answers 1, the cockpit: shiftSound, between that
call and the test of its answer (0x416e17), answers 1 for the other views and
sets the volume there.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_shift_sound.py): defined in native_shift_sound.cpp.\n"

DECLARATION = ("void shiftSound(win32::WinApplication* app, x86::reg32 frame, x86::reg32& mode, "
               "x86::reg32& volume);\n")

CMP = "    {\n        x86::reg32 tmp1 = cpu.eax;\n        x86::reg32 tmp2 = x86::reg32(x86::sreg32(1 /*0x1*/));"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.3.cpp", "00416e17  83f801", CMP,
     "    shiftSound(app, cpu.ebp, cpu.eax, cpu.ecx); /* port: the gear change in every view (tools/apply_shift_sound.py) */\n" + CMP),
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
