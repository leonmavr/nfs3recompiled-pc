"""The car screens' camera goes up and down: the car's reflection follows; never patch input EXEs.

src/nfs3hp/native_car_view.cpp has the why: the 3D item's drawing (sub_466cf0)
has just put the reflection two half heights lower in the picture (0x467127),
which is the floor's place only from the floor's level.  carViewReflection
moves it down the car's own upright, the second row of its matrix.
"""
from pathlib import Path

HEADER = "// Port (tools/apply_car_view.py): defined in native_car_view.cpp.\n"
DECLARATION = ("void carViewReflection(win32::WinApplication* app, x86::reg32 item, x86::reg32 place, "
               "x86::reg32 upright);\n")
NAMESPACE = "namespace nfs3hp\n{\n"
FILE = "src/nfs3hp/disassembly/nfs3hp.17.cpp"
ANCHOR = "    // 0046712a  e8e1520300             -call 0x49c410\n"
CALL = ("    carViewReflection(app, app->getMemory<x86::reg32>(cpu.ebp + 0x7a), cpu.ebp + 0x2a, cpu.ebp - 0x1e);"
        " /* port: on the floor (tools/apply_car_view.py) */\n")


def apply(root):
    path = root / FILE
    with path.open("r", newline="") as source:
        text = source.read()
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"

    def native(s):
        return s.replace("\n", eol)

    if native(HEADER) not in text:
        if text.count(native(NAMESPACE)) != 1:
            raise RuntimeError("%s: namespace opening changed" % FILE)
        text = text.replace(native(NAMESPACE), native(NAMESPACE + HEADER + DECLARATION), 1)
    if native(CALL) not in text:
        if text.count(native(ANCHOR)) != 1:
            raise RuntimeError("%s: no call at 0046712a" % FILE)
        text = text.replace(native(ANCHOR), native(ANCHOR + CALL), 1)
    with path.open("w", newline="") as out:
        out.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
