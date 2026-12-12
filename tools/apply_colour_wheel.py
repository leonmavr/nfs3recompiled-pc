"""The custom colour wheel previews as it is moved; never patch input EXEs.

src/nfs3hp/native_frontend_cars.cpp has the why (colourWheelOpened,
colourWheelMoved):
- colourWheelOpened, after sub_43dd50 (the wheel opened) has read the car's
  colour into it with sub_43dbe0: the colour it opened with, taken as shown;
- colourWheelMoved, in the wheel's frame (sub_43ebc0, once it is shown): when
  its colour is not the one last shown, sub_43dc90 (the old Preview) puts it
  on the car;
- the second button (prevtxt, native_frontend_menus.cpp has its text) cancels
  now: sub_43ddd0, Esc's, the colour it opened with put back, where it called
  sub_43dc90, on a click (sub_43ead0) and on Enter (sub_43ec40).
"""
from pathlib import Path

HEADER = "// Port (tools/apply_colour_wheel.py): defined in native_frontend_cars.cpp.\n"

DECLARATIONS = {
    "nfs3hp.10.cpp": "void colourWheelOpened(win32::WinApplication* app, x86::CPU& cpu);\n"
                     "bool colourWheelMoved(win32::WinApplication* app, x86::CPU& cpu);\n",
}


def call(target):
    return ("    cpu.esp -= 4;\n"
            "    sub_%s(app, cpu.sync());\n"
            "    cpu.reload();\n"
            "    if (cpu.terminate) return;" % target)


MOV_EAX_ECX = "    cpu.eax = cpu.ecx;"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.10.cpp", "0043dd6c  e86ffeffff", call("43dbe0"),
     call("43dbe0") + "\n"
     "    colourWheelOpened(app, cpu.sync()); /* port: the colour it opened with (tools/apply_colour_wheel.py) */"),
    ("nfs3hp.10.cpp", "0043ebd7  89c8", MOV_EAX_ECX,
     "    if (colourWheelMoved(app, cpu.sync())) /* port: the colour on the car as it moves (tools/apply_colour_wheel.py) */\n"
     "    {\n"
     "        cpu.eax = cpu.ecx;\n"
     "        cpu.esp -= 4;\n"
     "        sub_43dc90(app, cpu.sync());\n"
     "        cpu.reload();\n"
     "        if (cpu.terminate) return;\n"
     "    }\n" + MOV_EAX_ECX),
    ("nfs3hp.10.cpp", "0043eb84  e807f1ffff", call("43dc90"),
     call("43ddd0").replace("cpu.sync());", "cpu.sync()); /* port: Cancel, not Preview (tools/apply_colour_wheel.py) */", 1)),
    ("nfs3hp.10.cpp", "0043ef73  e818edffff", call("43dc90"),
     call("43ddd0").replace("cpu.sync());", "cpu.sync()); /* port: Cancel, not Preview (tools/apply_colour_wheel.py) */", 1)),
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

        declaration = native(HEADER + DECLARATIONS[name])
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
