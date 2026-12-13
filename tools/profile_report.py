#!/usr/bin/env python3
"""A report of NFS_PROFILE's samples of the game thread (src/lib/profiler.cpp).

    tools/profile_report.py                       # build/game/bench/profile.raw, build/nfs3hp
    tools/profile_report.py profile.raw nfs3hp 40

Each sample's addresses are put back to the executable's functions (nm), the
return addresses one byte back into their call.  Two lists: where the thread
was when stopped (self), and the functions on its stack (each counted once a
sample: what it and what it called took).  Addresses outside the executable
(the C library, the GL driver) are named by their library."""
import bisect
import collections
import os
import subprocess
import sys

root = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..")
raw = sys.argv[1] if len(sys.argv) > 1 else os.path.join(root, "build/game/bench/profile.raw")
exe = sys.argv[2] if len(sys.argv) > 2 else os.path.join(root, "build/nfs3hp")
top = int(sys.argv[3]) if len(sys.argv) > 3 else 30

maps = []      # (start, end, file offset)
samples = []
for line in open(raw, errors="replace"):
    if line.startswith("map "):
        parts = line.split()
        lo, hi = (int(x, 16) for x in parts[1].split("-"))
        maps.append((lo, hi, int(parts[3], 16)))
    elif line.startswith("s"):
        samples.append([int(x, 16) for x in line.split()[1:]])
if not samples:
    sys.exit("no samples in %s" % raw)

symbols = []
for line in subprocess.run(["nm", "-C", "--defined-only", "-n", exe], capture_output=True, text=True).stdout.splitlines():
    parts = line.split(" ", 2)
    if len(parts) == 3 and parts[1] in "tTwW":
        symbols.append((int(parts[0], 16), parts[2]))
starts = [a for a, _ in symbols]


def name(address):
    for lo, hi, offset in maps:
        if lo <= address < hi:
            vaddr = address - lo + offset
            i = bisect.bisect_right(starts, vaddr) - 1
            return symbols[i][1] if i >= 0 else "?"
    return "(outside the executable)"


def short(text, width=110):
    text = text.replace("(win32::WinApplication*, x86::CPU&)", "")
    return text if len(text) <= width else text[: width - 3] + "..."


cache = {}
selfs = collections.Counter()
inclusive = collections.Counter()
for stack in samples:
    names = []
    for depth, address in enumerate(stack):
        key = address if depth == 0 else address - 1
        if key not in cache:
            cache[key] = name(key)
        names.append(cache[key])
    # The signal's own frames first -- the handler and the C library's
    # trampoline -- then the frame it stopped.
    handler = next((k for k, n in enumerate(names) if "onSignal" in n), -1)
    if handler >= 0:
        names = names[handler + 2:]
    if not names:
        continue
    selfs[names[0]] += 1
    for n in set(names):
        inclusive[n] += 1

total = len(samples)
print("%d samples (about %.1f s of the game thread's CPU)\n" % (total, total / 1000.0))
print("Where it was (self):")
for n, c in selfs.most_common(top):
    print("  %5.1f%%  %s" % (100.0 * c / total, short(n)))
print("\nOn its stack (inclusive):")
for n, c in inclusive.most_common(top):
    print("  %5.1f%%  %s" % (100.0 * c / total, short(n)))
