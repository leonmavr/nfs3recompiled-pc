"""Track objects hit by their own walls; never patch input EXEs.

src/nfs3hp/native_objects.cpp has the why.  In sub_430da0, the cars' touch of
the track's objects, objectTouch is asked at 0x430eaf -- before the game's own
test of the object's circle -- and answers hit (on to sub_41d350 at 0x430efc,
the label L_port_object_hit), not (on to the next object at 0x4310a9) or the
game's test; and in sub_4311d0 objectNeighbours runs after sub_430da0
(0x43122b) for the blocks either side of the car's, and both run whether or
not the car's slice of road is flagged for objects (0x431223).  So does the
walls' test, sub_4304b0 (0x431237), on a track whose walls are its driven
ground's edges (groundWalled, native_ground.cpp).
"""
from pathlib import Path

NAME = "nfs3hp.7.cpp"
HEADER = "// Port (tools/apply_object_shapes.py): defined in native_objects.cpp.\n"
DECLARATION = ("int objectTouch(win32::WinApplication* app, x86::reg32 ebp);\n"
               "bool objectsEveryTick();\n"
               "bool groundWalled(win32::WinApplication* app);\n"
               "void objectNeighbours(win32::WinApplication* app, x86::CPU& cpu, x86::reg32 car);\n")
NAMESPACE = "namespace nfs3hp\n{\n"

# (instruction, original code, patched code)
SITES = [
    # The objects tested whatever the road's slice says (its flag 0x40 in [car+0x188]).
    ("00431223  740b",
     "    if (cpu.flags.zf)\n",
     "    if (cpu.flags.zf && !objectsEveryTick()) /* port: tools/apply_object_shapes.py */\n"),
    # The walls tested whatever the ground under the car's middle says (its flag 0x80).
    ("00431237  7407",
     "    if (cpu.flags.zf)\n",
     "    if (cpu.flags.zf && !groundWalled(app)) /* port: tools/apply_object_shapes.py */\n"),
    ("00430eaf  8b45f0",
     "    cpu.eax = app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(-16) /* -0x10 */);\n",
     "    {  /* port: objects hit by their own walls (tools/apply_object_shapes.py) */\n"
     "        const int touch = objectTouch(app, cpu.ebp);\n"
     "        if (touch >= 0)\n"
     "        {\n"
     "            cpu.fpu.count -= 1;   // as at this block's end\n"
     "            if (touch == 0)\n"
     "                goto L_0x004310a9;\n"
     "            goto L_port_object_hit;\n"
     "        }\n"
     "    }\n"
     "    cpu.eax = app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(-16) /* -0x10 */);\n"),
    ("0043122b  e870fbffff",
     "    cpu.esp -= 4;\n"
     "    sub_430da0(app, cpu.sync());\n"
     "    cpu.reload();\n"
     "    if (cpu.terminate) return;\n",
     "    cpu.esp -= 4;\n"
     "    sub_430da0(app, cpu.sync());\n"
     "    cpu.reload();\n"
     "    if (cpu.terminate) return;\n"
     "    {  /* port: the next blocks' objects (tools/apply_object_shapes.py) */\n"
     "        const x86::reg32 car = cpu.edx;\n"
     "        objectNeighbours(app, cpu.sync(), car);\n"
     "        cpu.reload();\n"
     "        if (cpu.terminate) return;\n"
     "    }\n"),
]
LABEL_AT = "    // 00430efc  8b55ec"
LABEL = "L_port_object_hit:\n"


def apply(root):
    path = root / "src/nfs3hp/disassembly" / NAME
    with path.open("r", newline="") as source:
        text = source.read()
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"

    def native(s):
        return eol.join(s.split("\n"))

    declaration = native(HEADER + DECLARATION)
    # An older script's declarations, replaced by this one's.
    start = text.find(native(HEADER))
    if start >= 0 and declaration not in text:
        stop = text.find(native("\n// "), start + len(native(HEADER)))
        stop = text.find(native("\nnamespace"), start) if stop < 0 else stop
        text = text[:start] + text[stop + len(native("\n")):]
    if declaration not in text:
        namespace = native(NAMESPACE)
        if text.count(namespace) != 1:
            raise RuntimeError("%s: namespace opening changed" % NAME)
        text = text.replace(namespace, namespace + declaration, 1)

    for instruction, old, new in SITES:
        # A block ends before the newline of its last line.
        old, new = native(old.rstrip("\n")), native(new.rstrip("\n"))
        anchor = "    // " + instruction + "  "
        start = text.find(anchor)
        if start < 0:
            raise RuntimeError("%s: no instruction %s" % (NAME, instruction))
        stop = text.find(eol + "L_0x", start + len(anchor))
        following = text.find(eol + "    // 00", start + len(anchor))
        if stop < 0 or (0 <= following < stop):
            stop = following
        if stop < 0:
            raise RuntimeError("%s: runaway block at %s" % (NAME, instruction))
        block = text[start:stop]
        if new in block:
            continue
        if block.count(old) != 1:
            raise RuntimeError("%s: unexpected shape at %s" % (NAME, instruction))
        text = text[:start] + block.replace(old, new, 1) + text[stop:]

    label = native(LABEL)
    if label + LABEL_AT not in text:
        if text.count(LABEL_AT) != 1:
            raise RuntimeError("%s: no instruction at the label's place" % NAME)
        text = text.replace(LABEL_AT, label + LABEL_AT, 1)

    with path.open("w", newline="") as out:
        out.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
