#!/usr/bin/env python3
"""See and change the opponents' speed tables (speedsf.bin, speedsr.bin).

    python3 tools/ai_speeds.py list
    python3 tools/ai_speeds.py show hometown                 # the editor: see it and change it
    python3 tools/ai_speeds.py show 6 --out aquatica.png     # a picture instead
    python3 tools/ai_speeds.py get hometown 540 600          # the values, slice by slice
    python3 tools/ai_speeds.py set hometown 540 600 --kmh 200
    python3 tools/ai_speeds.py set hometown 540 600 --scale 1.1 --reverse
    python3 tools/ai_speeds.py set hometown 900 40 --add 15  # past the start line, round
    python3 tools/ai_speeds.py restore hometown

A track is its name (any start of it: "rocky", "summit"), its slot (0 to 8) or
its folder (trk003).  It is the folder of gamedata/tracks, which build/game
links to, so a change is in the next race; the game reads the table as a race
loads.

What the file is.  The road is cut into slices about 6 m long, one road vector
each in the track's .col (block 15: 36 bytes a slice, its centre in 16.16 fixed
point, y up).  speedsf.bin is for the track run forwards, speedsr.bin
backwards, and each is two parts:

- ceil(N/2) bytes, N the slices: the speed an opponent aims for, one byte for
  every two slices, in metres a second (sub_40e080 reads byte [slice / 2] as a
  float; 64 when the file is missing).  km/h is the byte x 3.6: 36 is 130 km/h,
  69 is 248, 88 is 317.
- N bytes, one a slice, of which only the top four bits are used (sub_40e0c0:
  the byte >> 4; 7 when missing).  What the game does with it is not known yet;
  this tool leaves it as it is.

What an opponent does with the speed (sub_409330, into car + 0x7b0): over
67.0545 m/s (150 mph, 241 km/h) it is pulled towards that, by a factor of the
car's (car + 0x700, when under 1); then it is held to the car's own top speed
(its data table's +0x1cc, times a factor), and last multiplied by the
difficulty's factors (at most 1).  So a value over the car's top speed means
flat out, and the tracks' long runs of 88, 112 or 128 say just that.

The editor (`show` without --out).  Pick a stretch: drag across the graph, or
click the map at one end and again at the other (the shorter way round between
them; right-click clears).  Then type a speed in the km/h box and press Set, or
use the buttons: -10, -5, +5, +10 km/h, x0.9, x1.1.  Up and down arrows are +5
and -5 km/h, u undoes, Ctrl+S saves.  "Backwards" switches to speedsr.bin.
Nothing is written until Save; a window closed with changes asks in the
terminal.  The toolbar's zoom and pan work as ever (the map takes no clicks
while either is on).

Before a table is first changed, the file is copied beside itself as
speedsf.bin.orig (or speedsr.bin.orig); `restore` puts it back.
"""
import argparse
import math
import shutil
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
TRACKS_DIR = ROOT / "gamedata" / "tracks"
TRACKS = ["Hometown", "Redrock Ridge", "Atlantica", "Rocky Pass", "Country Woods", "Lost Canyons", "Aquatica",
          "The Summit", "Empire City"]

KMH_PER_UNIT = 3.6            # a speed byte is m/s
SPEED_LEAST, SPEED_MOST = 1, 255
TOP_BLEND = 67.0545 * 3.6     # km/h: over this the game pulls the aim towards it for weaker cars (sub_409330)
COL_ROAD_BLOCK = 15           # the .col's block of road vectors
COL_RECORD = 36               # bytes a road vector
FIXED = 65536.0               # 16.16
LABEL_EVERY = 50              # slices between numbers on the map
COLOUR_LEAST, COLOUR_MOST = 100.0, 330.0   # km/h the colours span


# ---------------------------------------------------------------- the files

def track_folder(text):
    """The track folder `text` names: a slot, a folder or a name's start."""
    t = text.strip().lower()
    if t.isdigit() and int(t) < len(TRACKS):
        slot = int(t)
    elif t.startswith("trk") and t[3:].isdigit():
        slot = int(t[3:])
    else:
        found = [i for i, name in enumerate(TRACKS)
                 if name.lower().startswith(t) or name.lower().replace("the ", "").startswith(t)
                 or name.lower().replace(" ", "").startswith(t.replace(" ", ""))]
        if len(found) != 1:
            sys.exit(f"no single track called {text!r}: {', '.join(TRACKS)}")
        slot = found[0]
    folder = TRACKS_DIR / f"trk{slot:03d}"
    if not folder.is_dir():
        sys.exit(f"{folder} is not there")
    return slot, folder


def road(folder, slot):
    """The road vectors of the track's .col: [(x, y, z, right_x, right_z, left_wall, right_wall)], y up."""
    data = (folder / f"tr{slot:02x}.col").read_bytes()
    tag, version, size, blocks = struct.unpack_from("<4sIII", data, 0)
    if tag != b"COLL" or version != 11:
        sys.exit(f"{folder.name}: not a COLL 11 file")
    offsets = struct.unpack_from(f"<{blocks}I", data, 16)
    for offset in offsets:
        block_size, kind, count = struct.unpack_from("<IHH", data, 16 + offset)
        if kind != COL_ROAD_BLOCK:
            continue
        at = 16 + offset + 8
        if block_size != 8 + count * COL_RECORD:
            sys.exit(f"{folder.name}: the road block is {block_size} bytes for {count} vectors")
        vectors = []
        for i in range(count):
            r = at + COL_RECORD * i
            x, y, z = (v / FIXED for v in struct.unpack_from("<iii", data, r))
            right = struct.unpack_from("<4b", data, r + 24)
            left_wall, right_wall = (v / FIXED for v in struct.unpack_from("<ii", data, r + 28))
            vectors.append((x, y, z, right[0] / 128.0, right[2] / 128.0, left_wall, right_wall))
        return vectors
    sys.exit(f"{folder.name}: no road vectors in the .col")


def table_path(folder, reverse):
    return folder / ("speedsr.bin" if reverse else "speedsf.bin")


def read_table(folder, reverse, slices):
    """(speeds, rest): one byte for every two slices, then the N bytes left alone."""
    data = table_path(folder, reverse).read_bytes()
    half = (slices + 1) // 2
    if len(data) != half + slices:
        sys.exit(f"{table_path(folder, reverse)}: {len(data)} bytes, not {half + slices} for {slices} slices")
    return bytearray(data[:half]), data[half:]


def write_table(folder, reverse, speeds, rest):
    path = table_path(folder, reverse)
    backup = path.with_name(path.name + ".orig")
    if not backup.exists():
        shutil.copy2(path, backup)
        print(f"kept the original as {backup.relative_to(ROOT)}")
    path.write_bytes(bytes(speeds) + rest)


def slices_between(first, last, slices):
    """The slices first to last, round past the start when last < first."""
    if not (0 <= first < slices and 0 <= last < slices):
        sys.exit(f"slices go from 0 to {slices - 1}")
    if last >= first:
        return list(range(first, last + 1))
    return list(range(first, slices)) + list(range(0, last + 1))


def kmh(byte):
    return byte * KMH_PER_UNIT


# ---------------------------------------------------------------- commands

def cmd_list(_args):
    for slot, name in enumerate(TRACKS):
        folder = TRACKS_DIR / f"trk{slot:03d}"
        if not folder.is_dir():
            continue
        vectors = road(folder, slot)
        length = sum(math.dist(vectors[i][:3], vectors[(i + 1) % len(vectors)][:3]) for i in range(len(vectors)))
        changed = [n for n in ("speedsf.bin", "speedsr.bin") if (folder / (n + ".orig")).exists()]
        note = f"  changed: {', '.join(changed)}" if changed else ""
        print(f"{slot}  {name:14s} {folder.name}  {len(vectors):5d} slices  {length / 1000:5.2f} km{note}")


def cmd_get(args):
    slot, folder = track_folder(args.track)
    slices = len(road(folder, slot))
    speeds, _ = read_table(folder, args.reverse, slices)
    rows = slices_between(args.first, args.last, slices)
    for s in rows:
        b = speeds[s // 2]
        print(f"slice {s:5d}  byte {s // 2:5d}  {b:3d} m/s  {kmh(b):5.0f} km/h")


def cmd_set(args):
    slot, folder = track_folder(args.track)
    slices = len(road(folder, slot))
    speeds, rest = read_table(folder, args.reverse, slices)
    rows = slices_between(args.first, args.last, slices)
    indices = list(dict.fromkeys(s // 2 for s in rows))
    before = [speeds[i] for i in indices]
    for i in indices:
        value = speeds[i]
        if args.kmh is not None:
            new = args.kmh / KMH_PER_UNIT
        elif args.scale is not None:
            new = value * args.scale
        else:
            new = value + args.add / KMH_PER_UNIT
        speeds[i] = int(min(SPEED_MOST, max(SPEED_LEAST, round(new))))
    after = [speeds[i] for i in indices]
    which = "backwards" if args.reverse else "forwards"
    print(f"{TRACKS[slot]} {which}, slices {args.first} to {args.last} ({len(indices)} bytes):")
    print(f"  before {kmh(min(before)):.0f} to {kmh(max(before)):.0f} km/h, "
          f"after {kmh(min(after)):.0f} to {kmh(max(after)):.0f} km/h")
    if any(a * KMH_PER_UNIT > TOP_BLEND for a in after):
        print(f"  note: over {TOP_BLEND:.0f} km/h the game pulls the aim back for weaker cars, "
              "and no car goes past its own top speed")
    if args.dry_run:
        print("  (dry run: nothing written)")
        return
    write_table(folder, args.reverse, speeds, rest)
    print(f"  written to {table_path(folder, args.reverse).relative_to(ROOT)}")


def cmd_restore(args):
    _, folder = track_folder(args.track)
    for reverse in ((False, True) if args.both else (args.reverse,)):
        path = table_path(folder, reverse)
        backup = path.with_name(path.name + ".orig")
        if not backup.exists():
            print(f"{path.relative_to(ROOT)}: never changed")
            continue
        shutil.copy2(backup, path)
        print(f"{path.relative_to(ROOT)}: the original is back")


def draw_picture(args):
    try:
        import matplotlib
        if args.out:
            matplotlib.use("Agg")
        import matplotlib.pyplot as plt
        from matplotlib.collections import LineCollection
        from matplotlib import colors as mcolors
    except ImportError:
        sys.exit("show needs matplotlib: pip install matplotlib")
    slot, folder = track_folder(args.track)
    vectors = road(folder, slot)
    slices = len(vectors)
    forward, _ = read_table(folder, False, slices)
    backward, _ = read_table(folder, True, slices)
    shown = backward if args.reverse else forward
    per_slice = [kmh(shown[s // 2]) for s in range(slices)]

    fig = plt.figure(figsize=(15, 8.5))
    grid = fig.add_gridspec(2, 2, width_ratios=[1.25, 1], height_ratios=[1, 1])
    ax_map = fig.add_subplot(grid[:, 0])
    ax_graph = fig.add_subplot(grid[0, 1])
    ax_hist = fig.add_subplot(grid[1, 1])
    which = "backwards (speedsr.bin)" if args.reverse else "forwards (speedsf.bin)"
    fig.suptitle(f"{TRACKS[slot]} — the opponents' aimed speed, {which}", fontsize=14)

    # The map: the road from above, x across and z up the page, coloured by speed.
    xs = [v[0] for v in vectors]
    zs = [v[2] for v in vectors]
    for sign, wall in ((-1, 5), (1, 6)):
        ex = [v[0] + sign * v[3] * v[wall] for v in vectors] + [vectors[0][0] + sign * vectors[0][3] * vectors[0][wall]]
        ez = [v[2] + sign * v[4] * v[wall] for v in vectors] + [vectors[0][2] + sign * vectors[0][4] * vectors[0][wall]]
        ax_map.plot(ex, ez, color="0.75", linewidth=0.8, zorder=1)
    points = [(xs[i], zs[i]) for i in range(slices)] + [(xs[0], zs[0])]
    segments = [[points[i], points[i + 1]] for i in range(slices)]
    norm = mcolors.Normalize(COLOUR_LEAST, COLOUR_MOST)
    lines = LineCollection(segments, cmap="turbo", norm=norm, linewidths=5, capstyle="round", zorder=2)
    lines.set_array(per_slice)
    ax_map.add_collection(lines)
    for s in range(0, slices, LABEL_EVERY):
        ax_map.annotate(str(s), (xs[s], zs[s]), textcoords="offset points", xytext=(6, 6), fontsize=8,
                        zorder=4, bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="0.6", lw=0.5, alpha=0.85))
        ax_map.plot(xs[s], zs[s], "o", color="black", markersize=2.5, zorder=3)
    # The start line and the way the slices run.
    step = 3 if not args.reverse else -3
    ax_map.annotate("", xy=(xs[step % slices], zs[step % slices]), xytext=(xs[0], zs[0]),
                    arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5), zorder=5)
    ax_map.plot(xs[0], zs[0], "s", color="black", markersize=7, zorder=5)
    ax_map.set_aspect("equal")
    ax_map.autoscale()
    ax_map.set_xlabel("x (m)")
    ax_map.set_ylabel("z (m)")
    ax_map.set_title("from above: slice numbers every 50, the square the start, the arrow the way raced",
                     fontsize=9)
    fig.colorbar(lines, ax=ax_map, shrink=0.7, label="aimed speed (km/h)")

    # The graph: both directions along the slices.
    s_axis = list(range(slices))
    ax_graph.plot(s_axis, [kmh(forward[s // 2]) for s in s_axis], label="forwards (speedsf)", lw=1.3,
                  alpha=1.0 if not args.reverse else 0.45)
    ax_graph.plot(s_axis, [kmh(backward[s // 2]) for s in s_axis], label="backwards (speedsr)", lw=1.3,
                  alpha=1.0 if args.reverse else 0.45)
    ax_graph.axhline(TOP_BLEND, color="0.4", lw=0.8, ls="--")
    ax_graph.text(slices * 0.01, TOP_BLEND + 4, "241 km/h: over it, weaker cars aim lower", fontsize=8, color="0.3")
    ax_graph.set_xlim(0, slices - 1)
    ax_graph.set_xlabel("slice (about 6 m each)")
    ax_graph.set_ylabel("km/h")
    ax_graph.grid(alpha=0.3)
    ax_graph.legend(fontsize=8, loc="lower right")
    secondary = ax_graph.secondary_yaxis("right", functions=(lambda k: k / KMH_PER_UNIT, lambda m: m * KMH_PER_UNIT))
    secondary.set_ylabel("byte (m/s)")

    # How much of the lap is at each speed.
    ax_hist.hist(per_slice, bins=30, color="tab:blue", alpha=0.8)
    ax_hist.set_xlabel("aimed speed (km/h)")
    ax_hist.set_ylabel("slices")
    ax_hist.set_title("how much of the lap at each speed", fontsize=9)
    ax_hist.grid(alpha=0.3)

    fig.tight_layout()
    if args.out:
        fig.savefig(args.out, dpi=130)
        print(f"written to {args.out}")
    else:
        plt.show()


class Editor:
    """The map and the graph in a window, a stretch picked with the mouse and
    changed with the buttons, both tables written on Save."""

    def __init__(self, slot, folder, vectors, reverse):
        import numpy as np
        import matplotlib.pyplot as plt
        from matplotlib.collections import LineCollection
        from matplotlib import colors as mcolors
        from matplotlib.widgets import Button, SpanSelector, TextBox

        plt.rcParams["keymap.save"] = []          # Ctrl+S is the tables' save here
        self.np, self.plt = np, plt
        self.slot, self.folder, self.vectors = slot, folder, vectors
        self.slices = len(vectors)
        self.reverse = reverse
        self.tables = {r: read_table(folder, r, self.slices) for r in (False, True)}
        self.saved = {r: bytes(self.tables[r][0]) for r in (False, True)}
        self.undo = []
        self.first = self.last = None            # the stretch picked
        self.pending = None                      # the map's first click
        self.xz = np.array([(v[0], v[2]) for v in vectors])

        self.fig = plt.figure(figsize=(16, 9))
        grid = self.fig.add_gridspec(2, 2, width_ratios=[1.25, 1], height_ratios=[1.1, 1])
        self.ax_map = self.fig.add_subplot(grid[:, 0])
        self.ax_graph = self.fig.add_subplot(grid[0, 1])
        self.ax_info = self.fig.add_subplot(grid[1, 1])
        self.ax_info.axis("off")

        # The map.
        for sign, wall in ((-1, 5), (1, 6)):
            ex = [v[0] + sign * v[3] * v[wall] for v in vectors] + [vectors[0][0] + sign * vectors[0][3] * vectors[0][wall]]
            ez = [v[2] + sign * v[4] * v[wall] for v in vectors] + [vectors[0][2] + sign * vectors[0][4] * vectors[0][wall]]
            self.ax_map.plot(ex, ez, color="0.75", linewidth=0.8, zorder=1)
        points = list(map(tuple, self.xz)) + [tuple(self.xz[0])]
        self.segments = [[points[i], points[i + 1]] for i in range(self.slices)]
        norm = mcolors.Normalize(COLOUR_LEAST, COLOUR_MOST)
        self.lines = LineCollection(self.segments, cmap="turbo", norm=norm, linewidths=5, capstyle="round", zorder=2)
        self.ax_map.add_collection(self.lines)
        self.picked = LineCollection([], colors="black", linewidths=10, alpha=0.35, capstyle="round", zorder=1.5)
        self.ax_map.add_collection(self.picked)
        for s in range(0, self.slices, LABEL_EVERY):
            self.ax_map.annotate(str(s), tuple(self.xz[s]), textcoords="offset points", xytext=(6, 6), fontsize=8, zorder=4,
                                 bbox=dict(boxstyle="round,pad=0.15", fc="white", ec="0.6", lw=0.5, alpha=0.85))
            self.ax_map.plot(*self.xz[s], "o", color="black", markersize=2.5, zorder=3)
        self.ax_map.plot(*self.xz[0], "s", color="black", markersize=7, zorder=5)
        self.arrow = None
        self.mark, = self.ax_map.plot([], [], "o", color="magenta", markersize=9, zorder=6)
        self.ax_map.set_aspect("equal")
        self.ax_map.autoscale()
        self.ax_map.set_xlabel("x (m)")
        self.ax_map.set_ylabel("z (m)")
        self.ax_map.set_title("click one end, then the other; right-click clears", fontsize=9)
        self.fig.colorbar(self.lines, ax=self.ax_map, shrink=0.7, label="aimed speed (km/h)")

        # The graph.
        axis = np.arange(self.slices)
        self.line_now, = self.ax_graph.plot(axis, axis * 0.0, lw=1.4, color="tab:blue")
        self.line_other, = self.ax_graph.plot(axis, axis * 0.0, lw=1.0, color="tab:orange", alpha=0.45)
        self.ax_graph.axhline(TOP_BLEND, color="0.4", lw=0.8, ls="--")
        self.ax_graph.text(self.slices * 0.01, TOP_BLEND - 14, "241 km/h: over it, weaker cars aim lower",
                           fontsize=8, color="0.3")
        self.span_patch = None
        self.ax_graph.set_xlim(0, self.slices - 1)
        self.ax_graph.set_ylim(0, 480)
        self.ax_graph.set_xlabel("slice (about 6 m each) -- drag to pick a stretch")
        self.ax_graph.set_ylabel("km/h")
        self.ax_graph.grid(alpha=0.3)
        self.ax_graph.secondary_yaxis("right", functions=(lambda k: k / KMH_PER_UNIT, lambda m: m * KMH_PER_UNIT)
                                      ).set_ylabel("byte (m/s)")
        self.span = SpanSelector(self.ax_graph, self.on_span, "horizontal", useblit=False, interactive=False,
                                 props=dict(alpha=0.15, facecolor="black"))

        # The controls, in the lower right.
        self.info = self.ax_info.text(0.0, 1.0, "", va="top", family="monospace", fontsize=10,
                                      transform=self.ax_info.transAxes)
        box = self.ax_info.get_position()
        x0, y0, w = box.x0, box.y0, box.width

        def axes_at(col, row, width=0.085, cols_from=0.0):
            return self.fig.add_axes([x0 + cols_from + col * (width + 0.008), y0 + row * 0.055, width, 0.042])

        self.text = TextBox(axes_at(0, 3, 0.09), "km/h ", initial="200")
        self.text.on_submit(lambda _t: self.apply_kmh())
        self.buttons = []

        def button(col, row, label, action, width=0.085):
            b = Button(axes_at(col, row, width), label)
            b.on_clicked(lambda _e: action())
            self.buttons.append(b)
            return b

        button(1, 3, "Set", self.apply_kmh)
        button(0, 2, "-10 km/h", lambda: self.change(lambda v: v - 10 / KMH_PER_UNIT))
        button(1, 2, "-5 km/h", lambda: self.change(lambda v: v - 5 / KMH_PER_UNIT))
        button(2, 2, "+5 km/h", lambda: self.change(lambda v: v + 5 / KMH_PER_UNIT))
        button(3, 2, "+10 km/h", lambda: self.change(lambda v: v + 10 / KMH_PER_UNIT))
        button(0, 1, "x0.9", lambda: self.change(lambda v: v * 0.9))
        button(1, 1, "x1.1", lambda: self.change(lambda v: v * 1.1))
        button(2, 1, "Undo", self.do_undo)
        self.direction_button = button(3, 1, "", self.flip)
        button(0, 0, "Save", self.save)
        button(1, 0, "Original", self.original)
        button(2, 0, "Clear pick", self.clear)

        self.fig.canvas.mpl_connect("button_press_event", self.on_click)
        self.fig.canvas.mpl_connect("motion_notify_event", self.on_move)
        self.fig.canvas.mpl_connect("key_press_event", self.on_key)
        self.hover = None
        self.redraw()

    # ------------------------------------------------------------ the data

    def speeds(self, reverse=None):
        return self.tables[self.reverse if reverse is None else reverse][0]

    def per_slice(self, reverse=None):
        sp = self.speeds(reverse)
        return self.np.array([kmh(sp[s // 2]) for s in range(self.slices)])

    def picked_slices(self):
        if self.first is None:
            return []
        return slices_between(self.first, self.last, self.slices)

    def dirty(self):
        return any(bytes(self.tables[r][0]) != self.saved[r] for r in (False, True))

    def change(self, how):
        rows = self.picked_slices()
        if not rows:
            self.say("pick a stretch first")
            return
        sp = self.speeds()
        self.undo.append((self.reverse, bytes(sp)))
        for i in dict.fromkeys(s // 2 for s in rows):
            sp[i] = int(min(SPEED_MOST, max(SPEED_LEAST, round(how(sp[i])))))
        self.redraw()

    def apply_kmh(self):
        try:
            value = float(self.text.text.strip())
        except ValueError:
            self.say("the km/h box wants a number")
            return
        self.change(lambda _v: value / KMH_PER_UNIT)

    def do_undo(self):
        if not self.undo:
            self.say("nothing to undo")
            return
        reverse, data = self.undo.pop()
        self.tables[reverse][0][:] = data
        self.reverse = reverse
        self.redraw()

    def flip(self):
        self.reverse = not self.reverse
        self.redraw()

    def original(self):
        """The shipped table back in the window (Save writes it)."""
        path = table_path(self.folder, self.reverse)
        source = path.with_name(path.name + ".orig")
        if not source.exists():
            source = path
        data = source.read_bytes()[:len(self.speeds())]
        self.undo.append((self.reverse, bytes(self.speeds())))
        self.speeds()[:] = data
        self.redraw()
        self.say("the original is in the window; Save to write it")

    def save(self):
        written = []
        for r in (False, True):
            speeds, rest = self.tables[r]
            if bytes(speeds) != self.saved[r]:
                write_table(self.folder, r, speeds, rest)
                self.saved[r] = bytes(speeds)
                written.append(table_path(self.folder, r).name)
        self.redraw()
        self.say("saved " + ", ".join(written) if written else "nothing changed to save")

    # ------------------------------------------------------------ the mouse and keys

    def nearest(self, x, y):
        return int(self.np.argmin(((self.xz - (x, y)) ** 2).sum(axis=1)))

    def toolbar_busy(self):
        toolbar = getattr(self.fig.canvas, "toolbar", None)
        return bool(toolbar is not None and getattr(toolbar, "mode", ""))

    def on_click(self, event):
        if event.inaxes is not self.ax_map or self.toolbar_busy() or event.xdata is None:
            return
        if event.button == 3:
            self.clear()
            return
        s = self.nearest(event.xdata, event.ydata)
        if self.pending is None:
            self.pending = s
            self.first = self.last = s
        else:
            a, b = self.pending, s
            forward = (b - a) % self.slices
            if forward > self.slices // 2:      # the shorter way round
                a, b = b, a
            self.first, self.last = a, b
            self.pending = None
        self.redraw()

    def on_span(self, lo, hi):
        lo, hi = int(round(max(0, lo))), int(round(min(self.slices - 1, hi)))
        if hi < lo:
            return
        self.first, self.last, self.pending = lo, hi, None
        self.redraw()

    def on_move(self, event):
        if event.inaxes is self.ax_map and event.xdata is not None:
            self.hover = self.nearest(event.xdata, event.ydata)
        elif event.inaxes is self.ax_graph and event.xdata is not None:
            self.hover = int(min(self.slices - 1, max(0, round(event.xdata))))
        else:
            return
        self.update_info()
        self.fig.canvas.draw_idle()

    def on_key(self, event):
        if self.text.capturekeystrokes:
            return
        if event.key == "up":
            self.change(lambda v: v + 5 / KMH_PER_UNIT)
        elif event.key == "down":
            self.change(lambda v: v - 5 / KMH_PER_UNIT)
        elif event.key == "u":
            self.do_undo()
        elif event.key in ("ctrl+s", "cmd+s"):
            self.save()

    def clear(self):
        self.first = self.last = self.pending = None
        self.redraw()

    # ------------------------------------------------------------ drawing

    def say(self, message):
        self.message = message
        self.update_info()
        self.fig.canvas.draw_idle()

    def update_info(self):
        sp = self.speeds()
        lines = []
        rows = self.picked_slices()
        if rows:
            values = [kmh(sp[s // 2]) for s in rows]
            end = "  (click the other end)" if self.pending is not None else ""
            lines.append(f"picked   slices {self.first}-{self.last}, {len(rows)} slices, "
                         f"{len(rows) * 6 / 1000:.2f} km{end}")
            lines.append(f"         {min(values):.0f} to {max(values):.0f} km/h")
        else:
            lines.append("picked   nothing: drag on the graph, or click the map twice")
            lines.append("")
        if self.hover is not None:
            b = sp[self.hover // 2]
            lines.append(f"pointer  slice {self.hover}: {b} m/s = {kmh(b):.0f} km/h")
        else:
            lines.append("")
        state = "UNSAVED CHANGES" if self.dirty() else "saved"
        lines.append(f"table    {'backwards (speedsr.bin)' if self.reverse else 'forwards (speedsf.bin)'}  {state}")
        lines.append("keys     up/down +-5 km/h   u undo   Ctrl+S save")
        message = getattr(self, "message", "")
        if message:
            lines.append(f"         {message}")
        self.info.set_text("\n".join(lines))

    def redraw(self):
        now = self.per_slice()
        self.lines.set_array(now)
        self.line_now.set_ydata(now)
        self.line_other.set_ydata(self.per_slice(not self.reverse))
        self.line_now.set_label("backwards (speedsr)" if self.reverse else "forwards (speedsf)")
        self.line_other.set_label("forwards (speedsf)" if self.reverse else "backwards (speedsr)")
        self.ax_graph.legend(handles=[self.line_now, self.line_other], fontsize=8, loc="upper right")
        rows = self.picked_slices()
        self.picked.set_segments([self.segments[s] for s in rows])
        if self.span_patch is not None:
            for p in self.span_patch:
                p.remove()
        self.span_patch = []
        if rows:
            if self.last >= self.first:
                spans = [(self.first, self.last)]
            else:
                spans = [(self.first, self.slices - 1), (0, self.last)]
            self.span_patch = [self.ax_graph.axvspan(a - 0.5, b + 0.5, color="magenta", alpha=0.15) for a, b in spans]
        if self.pending is not None:
            self.mark.set_data([self.xz[self.pending][0]], [self.xz[self.pending][1]])
        else:
            self.mark.set_data([], [])
        if self.arrow is not None:
            self.arrow.remove()
        step = -3 if self.reverse else 3
        self.arrow = self.ax_map.annotate("", xy=tuple(self.xz[step % self.slices]), xytext=tuple(self.xz[0]),
                                          arrowprops=dict(arrowstyle="-|>", color="black", lw=1.5), zorder=5)
        self.direction_button.label.set_text("Forwards" if self.reverse else "Backwards")
        star = " *" if self.dirty() else ""
        self.fig.suptitle(f"{TRACKS[self.slot]} -- the opponents' aimed speed, "
                          f"{'backwards' if self.reverse else 'forwards'}{star}", fontsize=14)
        self.message = ""
        self.update_info()
        self.fig.canvas.draw_idle()

    def run(self):
        self.plt.show()
        if self.dirty():
            answer = ""
            if sys.stdin.isatty():
                try:
                    answer = input("The window closed with changes not saved. Save them? [y/N] ")
                except EOFError:
                    pass
            if answer.strip().lower().startswith("y"):
                self.save()
                print("saved")
            else:
                print("changes not saved")


def cmd_show(args):
    if args.out:
        draw_picture(args)
        return
    try:
        import matplotlib.pyplot  # noqa: F401
        import numpy  # noqa: F401
    except ImportError:
        sys.exit("show needs matplotlib and numpy: pip install matplotlib numpy")
    slot, folder = track_folder(args.track)
    Editor(slot, folder, road(folder, slot), args.reverse).run()


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("list", help="the tracks, their slices and length")

    show = sub.add_parser("show", help="the editor: the map coloured by speed and the graph, changed with the mouse")
    show.add_argument("track")
    show.add_argument("--reverse", action="store_true", help="the backwards table")
    show.add_argument("--out", help="write a picture (.png) instead of opening a window")

    get = sub.add_parser("get", help="the values of some slices")
    get.add_argument("track")
    get.add_argument("first", type=int)
    get.add_argument("last", type=int)
    get.add_argument("--reverse", action="store_true")

    put = sub.add_parser("set", help="change the speed of some slices")
    put.add_argument("track")
    put.add_argument("first", type=int, help="the first slice")
    put.add_argument("last", type=int, help="the last slice; less than the first goes round past the start")
    how = put.add_mutually_exclusive_group(required=True)
    how.add_argument("--kmh", type=float, help="set to this many km/h")
    how.add_argument("--scale", type=float, help="multiply by this")
    how.add_argument("--add", type=float, help="add this many km/h (negative for less)")
    put.add_argument("--reverse", action="store_true", help="the backwards table")
    put.add_argument("--dry-run", action="store_true", help="say what would change, write nothing")

    restore = sub.add_parser("restore", help="put a table back as the game shipped it")
    restore.add_argument("track")
    restore.add_argument("--reverse", action="store_true")
    restore.add_argument("--both", action="store_true", help="both directions")

    args = parser.parse_args()
    {"list": cmd_list, "show": cmd_show, "get": cmd_get, "set": cmd_set, "restore": cmd_restore}[args.command](args)


if __name__ == "__main__":
    main()
