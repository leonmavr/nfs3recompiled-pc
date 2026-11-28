"""A cascade's rows are drawn in the menu's light blue when it can be used.

`sub_44fc70` draws an open cascade's rows, each in 0xff649dfd or, when
`sub_449df0` says the screen is one of the greyed kinds (a dialog is up, or a
network screen of flag 4), in 0x4a96, which shows as near black over the
popup.  The multiplayer screen's class list (None, Class A, B, C) opened that
way though its item is enabled and can be used.  The cascade's own item state
(+4, bit 1: disabled) now decides: an enabled cascade's rows are never greyed.
"""
from pathlib import Path

FILE = "nfs3hp.14.cpp"
OLD = ("    // 0044fd29  89457a                 -mov dword ptr [ebp + 0x7a], eax\n"
       "    app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(122) /* 0x7a */) = cpu.eax;\n")
NOTE = ("    // Port (tools/apply_cascade_colour.py): an enabled cascade's rows are not drawn greyed.\n"
        "    if (!(app->getMemory<x86::reg8>(app->getMemory<x86::reg32>(cpu.ebp + x86::reg32(126) /* 0x7e */) + 4) & 1))\n"
        "        cpu.eax = 0;\n")


def apply(root: Path) -> None:
    path = root / "src/nfs3hp/disassembly" / FILE
    with open(path, newline="") as handle:
        text = handle.read()
    eol = "\r\n" if text.count("\r\n") * 2 > text.count("\n") else "\n"
    if "apply_cascade_colour" in text:
        return
    old = OLD.replace("\n", eol)
    if text.count(old) != 1:
        raise RuntimeError("%s: unexpected shape at 0044fd29" % FILE)
    text = text.replace(old, NOTE.replace("\n", eol) + old)
    with open(path, "w", newline="") as handle:
        handle.write(text)


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
