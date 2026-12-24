"""The cars standing on the road, and what lies under them; never patch input EXEs.

src/nfs3hp/native_suspension.cpp has the why: the height a car's model is drawn
over its place (sub_4bae00, sub_4bb200) goes through carRide, the height its
shadow is laid over the road (sub_4b81a0) through carShadowRaise, and the
shadow's vertices are told to noteCarShadow for the patches under the tyres.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_suspension.py): defined in native_suspension.cpp.\n"

DECLARATION = (
    "float carRide(win32::WinApplication* app, x86::reg32 car, float lift);\n"
    "float carShadowRaise(win32::WinApplication* app, x86::reg32 car, x86::reg32 view);\n"
    "void noteCarShadow(win32::WinApplication* app, x86::reg32 vertices, x86::reg32 car, x86::reg32 view);\n"
)

# Those functions' own: [ebp + 0x7e] or [ebp + 0x7a] the car, [ebp + 0x72] the view.
RIDE_CAR = "app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(126))"
SHADOW_CAR = "app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(122))"
SHADOW_VIEW = "app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(114))"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.26.cpp", "004baecd  d80524015400",
     "x86::Float(app->getMemory<float>(x86::reg32(5505316) /* 0x540124 */))",
     "x86::Float(carRide(app, " + RIDE_CAR + ", app->getMemory<float>(x86::reg32(5505316) /* 0x540124 */)))"),
    ("nfs3hp.26.cpp", "004bb2c5  d8052c015400",
     "x86::Float(app->getMemory<float>(x86::reg32(5505324) /* 0x54012c */))",
     "x86::Float(carRide(app, " + RIDE_CAR + ", app->getMemory<float>(x86::reg32(5505324) /* 0x54012c */)))"),
    ("nfs3hp.25.cpp", "004b840a  d805c0ff5300",
     "x86::Float(app->getMemory<float>(x86::reg32(5504960) /* 0x53ffc0 */))",
     "x86::Float(carShadowRaise(app, " + SHADOW_CAR + ", " + SHADOW_VIEW + ") /* port, was [0x53ffc0] */)"),
    ("nfs3hp.25.cpp", "004b86da  c74070ffffff6f",
     "    app->getMemory<x86::reg32>(cpu.eax + x86::reg32(112) /* 0x70 */) = 1879048191 /*0x6fffffff*/;",
     "    noteCarShadow(app, cpu.eax, " + SHADOW_CAR + ", " + SHADOW_VIEW + "); /* port: the patches under its tyres */\n"
     "    app->getMemory<x86::reg32>(cpu.eax + x86::reg32(112) /* 0x70 */) = 1879048191 /*0x6fffffff*/;"),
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
