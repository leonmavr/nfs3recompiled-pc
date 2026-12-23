"""Capture car00.tga paintable alpha mask for experimental vinyl projection (NFS_VINYLS).

src/nfs3hp/native_vinyls.cpp has the implementation: sub_49cd00 receives the
decoded 32-bit car00.tga pixels before reducing them to 16-bit ARGB1555, so
noteCarPaintMask captures the primary-paint mask (1 <= alpha < 0x80) and
normalized panel-line shading into a companion RG8 texture.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_vinyls.py): defined in native_vinyls.cpp.\n"

DECLARATION = "void noteCarPaintMask(win32::WinApplication* app, x86::CPU& cpu);\n"

SITES = [
    ("nfs3hp.23.cpp", "0049cd00  56",
     "    app->getMemory<x86::reg32>(cpu.esp-4) = cpu.esi;",
     "    noteCarPaintMask(app, cpu.sync()); /* port: capture car00.tga paint mask (tools/apply_vinyls.py) */\n"
     "    app->getMemory<x86::reg32>(cpu.esp-4) = cpu.esi;"),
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
