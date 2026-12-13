"""An automatic race, and the player's collisions off; never patch input EXEs.

src/nfs3hp/native_autorace.cpp has the why:
- autoRaceStep, where sub_4c67a0 has handed a step's inputs to the cars in
  the race loop (sub_4c4e40, after the call at 0x4c52f1): in an automatic
  race the player's car is given nothing, and the race ends once the
  opponents are done;
- carsCollide, at the top of sub_430c80 (two cars pushed apart and knocked):
  a pair with a player's car in it is left alone when the player's collisions
  are off.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_autorace.py): defined in native_autorace.cpp.\n"

DECLARATIONS = {
    "nfs3hp.27.cpp": "void autoRaceStep(win32::WinApplication* app, x86::CPU& cpu);\n",
    "nfs3hp.7.cpp": "bool carsCollide(win32::WinApplication* app, x86::CPU& cpu);\n",
}

CALL_4C67A0 = ("    sub_4c67a0(app, cpu.sync());\n"
               "    cpu.reload();\n"
               "    if (cpu.terminate) return;")

PUSH_EBX = "    app->getMemory<x86::reg32>(cpu.esp-4) = cpu.ebx;"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.27.cpp", "004c52f1  e8aa140000", CALL_4C67A0,
     CALL_4C67A0 + "\n"
     "    autoRaceStep(app, cpu.sync()); /* port: an automatic race's step (tools/apply_autorace.py) */"),
    ("nfs3hp.7.cpp", "00430c80  53", PUSH_EBX,
     "    if (carsCollide(app, cpu.sync())) /* port: the player's collisions off (tools/apply_autorace.py) */\n"
     "    {\n"
     "        cpu.reload();\n"
     "        return;\n"
     "    }\n" + PUSH_EBX),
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
