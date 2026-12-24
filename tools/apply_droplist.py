"""Droplists scroll at their edge and jump to a letter; never patch input EXEs.

src/nfs3hp/native_droplist.cpp has the why:
- dropListRow, where an open droplist's frame (sub_4634d0) has the pointer's
  row (sub_49c1c0, after the call at 0x46362e): the pointer on the top or
  bottom few pixels of the rows counts as above or below them, so the list
  scrolls as it does with the pointer past its edge;
- dropListKey, at the top of a droplist's key handler (sub_463ff0): a letter
  or a digit goes to the next row whose text starts with it;
- dropListChosen, there where a row of an open list is picked (0x4642b2): the
  setting it was picked for is kept, for the car screens to rev the car.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_droplist.py): defined in native_droplist.cpp.\n"

DECLARATIONS = {
    "nfs3hp.16.cpp": "x86::reg32 dropListRow(win32::WinApplication* app, x86::CPU& cpu);\n"
                     "bool dropListKey(win32::WinApplication* app, x86::CPU& cpu);\n"
                     "void dropListChosen(x86::reg32 choice);\n",
}

MOV_EDX_EAX = "    cpu.edx = cpu.eax;"
STORE_CHOICE = "    app->getMemory<x86::reg32>(cpu.edx) = cpu.eax;"
PUSH_ECX = "    app->getMemory<x86::reg32>(cpu.esp-4) = cpu.ecx;"

# (generated file, address and bytes of the instruction, original code, patched code)
SITES = [
    ("nfs3hp.16.cpp", "00463633  89c2", MOV_EDX_EAX,
     "    cpu.eax = dropListRow(app, cpu.sync()); /* port: the rows' edges scroll (tools/apply_droplist.py) */\n"
     + MOV_EDX_EAX),
    ("nfs3hp.16.cpp", "00463ff0  51", PUSH_ECX,
     "    if (dropListKey(app, cpu.sync())) /* port: a letter jumps to its row (tools/apply_droplist.py) */\n"
     "    {\n"
     "        cpu.reload();\n"
     "        return;\n"
     "    }\n" + PUSH_ECX),
    ("nfs3hp.16.cpp", "004642b2  8902", STORE_CHOICE,
     STORE_CHOICE + "\n    dropListChosen(cpu.edx); /* port: a row picked (tools/apply_droplist.py) */"),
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
