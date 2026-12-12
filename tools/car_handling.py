"""Handling for tools/car_perf.py: the fields of a `carp.txt` that decide how a
car turns, brakes and slides -- listed, edited, charted, and driven round a corner.

    python3 tools/car_perf.py handling list [car]
    python3 tools/car_perf.py handling show f355 [--speed 120 --radius 60 --angle 90 --margin 0.9] [--out h.png]
    python3 tools/car_perf.py handling compare f355 diab clkg --speed 140
    python3 tools/car_perf.py handling set f355 grip=3.9 "turn in=12" [--dry-run] [--out DIR]
    python3 tools/car_perf.py edit_handling [f355]       # a window: boxes and the corner, live

`list` prints every handling field with its value, the range across the cars
and a line on what it is; `set` is `car_perf.py set` limited to these fields
(any other field is refused, so a stray mass or gear ratio cannot slip in);
`show` and `compare` draw the fields against the other cars, and the corner.

THE CORNER IS A MODEL, not the game's physics.  The game's handling code is not
decompiled here, so what each field does is taken from its name in EA's car
editor and from how the values sit across the cars.  A driver brakes to the
corner's speed, steers the line and powers out, in a point-mass model with a
friction circle.  Every guess is a constant in the block below.  Fields the
corner reads are marked `*` in `list`; the slide and spin caps, slide assist,
push factor, front grip, g transfer and the AI turn cutoffs are shown and
editable but do not move the path.  Use it to compare cars, and to see which way
a number pushes; do not read its figures as the game's.
"""
import math

# ---------------------------------------------------------------------------
# The model's constants.  Every guess is here; tune them against the game.
# ---------------------------------------------------------------------------
TICK = 1.0 / 64.0              # s: the game's tick
G = 9.81                       # m/s2
G_PER_GRIP = 0.30              # g of lateral grip per unit of the `grip` field (3.7 -> 1.1 g)
DOWNFORCE_SCALE = 0.03         # grip gained = downforce * v^2 * this (f355 at 290 km/h: +27%)
SLIDING_GRIP = 0.85            # the share of grip left once well past the limit (it fades in over 20% excess)
STEER_LOSS = 1.0               # lock lost with speed: 1 + this * turn factor * v
DRIVER_MARGIN = 0.90           # the share of the grip limit the driver aims at
BRAKE_MARGIN = 0.90            # the share of the brakes the driver uses
LOOKAHEAD = 0.5                # s of speed the driver looks ahead
ROAD_HALF = 7.0                # m: the line plus this is off the road
APPROACH = 260.0               # m of straight before the corner
EXIT = 120.0                   # m after it

# index, short name, what it is
HANDLING = [
    (30, "grip", "lateral grip (g multiplier): what the tyres hold in a turn"),
    (31, "downforce", "aerodynamic downforce: grip added with speed squared"),
    (18, "brake decel", "the hardest the brakes slow the car (m/s2)"),
    (34, "turning circle", "radius at full lock, low speed (m)"),
    (28, "turn in", "ticks to turn the wheel into a corner (64 a second)"),
    (29, "turn out", "ticks to bring it back"),
    (43, "low turn", "steering lost with speed, low end: lower turns better"),
    (44, "high turn", "steering lost with speed, high end: lower turns better"),
    (25, "front grip", "front share of the grip: not modelled"),
    (33, "g transfer", "how far weight moves in a turn: not modelled"),
    (19, "brake bias", "front share of braking: not modelled"),
    (17, "abs", "antilock brakes: not modelled"),
    (32, "gas off", "slowing when the throttle is lifted: not modelled"),
    (24, "wheelbase", "m: not modelled"),
    (26, "power steering", "boolean: not modelled"),
    (27, "steer accel", "the least the steering moves by: not modelled"),
    (38, "slide mult", "how the car slides: not modelled"),
    (40, "slide cap", "sideways speed a slide is held to: not modelled"),
    (39, "spin cap", "spin a slide is held to: not modelled"),
    (41, "slide assist", "the game's help in a slide: not modelled"),
    (42, "push factor", "not modelled"),
    (45, "pitch roll", "body pitch and roll in the view: not modelled"),
    (46, "bumpiness", "how the road shakes the car: not modelled"),
    (49, "gradual turn", "the AI's turn cutoff (km/h?): not modelled"),
    (50, "medium turn", "AI turn cutoff: not modelled"),
    (51, "sharp turn", "AI turn cutoff: not modelled"),
    (52, "medium turn speed", "AI speed factor: not modelled"),
    (53, "sharp turn speed", "AI speed factor: not modelled"),
    (54, "extreme turn speed", "AI speed factor: not modelled"),
]
HANDLING_INDEXES = {index for index, _, _ in HANDLING}
FIELDS_USED = {30, 31, 18, 34, 28, 29, 43, 44}   # and the car's top speed and acceleration table


class HandlingError(Exception):
    pass


def handling_changes(carp, changes):
    """The assignments if every one names a handling field; else an error."""
    from car_perf import FIELDS
    for name, _ in changes:
        index = carp.index_of(name)
        if index not in HANDLING_INDEXES:
            raise HandlingError("%s is not a handling field (`handling list` names them; `set` changes any)"
                               % FIELDS[index][1])
    return changes


def _fmt(value):
    return ("%.4g" % value) if isinstance(value, float) else str(value)


def list_handling(cars, car=None):
    """Every handling field of `car` (or just the range across the cars)."""
    print("%-19s %-10s %-23s %s" % ("field", "value" if car else "", "least .. most (all cars)", "what it is"))
    for index, short, what in HANDLING:
        seen = [c.carp.number(index) for c in cars if index in c.carp.fields]
        rng = "%s .. %s" % (_fmt(min(seen)), _fmt(max(seen))) if seen else ""
        value = _fmt(car.carp.number(index)) if car and index in car.carp.fields else ""
        print("%-19s %-10s %-23s %s%s" % (short, value, rng, "*" if index in FIELDS_USED else " ", what))
    print("\n* the corner model reads it; the others are shown and editable only.")


# ---------------------------------------------------------------------------
# the model
# ---------------------------------------------------------------------------

class Params:
    """What the corner reads of a car."""

    def __init__(self, car, edited=None, key=None):
        """`edited` is {field number: value} laid over the car's own figures
        (the editor's pending changes)."""
        carp = car.carp
        edited = edited or {}

        def number(index):
            return edited.get(index, carp.number(index))

        self.car = car
        self.key = key or car.key
        self.grip = number(30)
        self.downforce = number(31)
        self.brake = number(18)
        self.circle = max(number(34), 1.0)
        self.turn_in = max(number(28), 1.0)
        self.turn_out = max(number(29), 1.0)
        self.low_turn = number(43)
        self.high_turn = number(44)
        self.vmax = car.vmax
        self.curve = car.accel_curve()

    def lateral(self, v):
        """The most lateral acceleration the tyres give at speed v, m/s2."""
        return self.grip * G_PER_GRIP * G * (1.0 + self.downforce * v * v * DOWNFORCE_SCALE)

    def lock(self, v):
        """The tightest curvature the steering reaches at speed v, 1/m."""
        blend = min(max(v / max(self.vmax, 1.0), 0.0), 1.0)
        factor = self.low_turn + (self.high_turn - self.low_turn) * blend
        return (1.0 / self.circle) / (1.0 + STEER_LOSS * factor * v)

    def thrust(self, v):
        return max(self.car.accel_at(v, self.curve), 0.0)

    def corner_speed(self, radius, margin=DRIVER_MARGIN):
        v = 10.0
        for _ in range(30):
            v = margin * math.sqrt(self.lateral(v) * radius)
        return v


def _wrap(a):
    return (a + math.pi) % (2.0 * math.pi) - math.pi


class Corner:
    """A straight, a left arc of `radius` through `angle`, a straight."""

    def __init__(self, radius, angle_deg):
        self.r = radius
        self.angle = math.radians(angle_deg)
        self.end = (-radius + radius * math.cos(self.angle), radius * math.sin(self.angle))
        self.exit_heading = math.pi / 2.0 + self.angle

    def state(self, x, y):
        """(curvature, heading, offset left of the line, metres past the corner)."""
        if y < 0.0:
            return 0.0, math.pi / 2.0, -x, -1.0
        a = math.atan2(y, x + self.r)
        if a <= self.angle:
            return 1.0 / self.r, math.pi / 2.0 + max(a, 0.0), self.r - math.hypot(x + self.r, y), 0.0
        h = self.exit_heading
        dx, dy = x - self.end[0], y - self.end[1]
        return 0.0, h, -math.sin(h) * dx + math.cos(h) * dy, math.cos(h) * dx + math.sin(h) * dy

    def line(self):
        pts = [(0.0, -APPROACH), (0.0, 0.0)]
        pts += [(-self.r + self.r * math.cos(self.angle * i / 60), self.r * math.sin(self.angle * i / 60))
                for i in range(1, 61)]
        h = self.exit_heading
        pts.append((self.end[0] + math.cos(h) * EXIT, self.end[1] + math.sin(h) * EXIT))
        return pts


def simulate(p, entry_kmh, radius, angle_deg, margin=DRIVER_MARGIN):
    """Drive it.  Returns the samples (t, x, y, v, lateral g, sliding) and a summary."""
    corner = Corner(radius, angle_deg)
    target_speed = p.corner_speed(radius, margin)
    v = entry_kmh / 3.6
    x, y, heading, steer, t = 0.0, -APPROACH, math.pi / 2.0, 0.0, 0.0
    samples, slid, worst, slowest = [], 0, 0.0, v
    for _ in range(int(60.0 / TICK)):
        kappa, href, offset, past = corner.state(x, y)
        # speed: brake so as to arrive at the corner's speed; on the exit, power out
        if y < 0.0:
            # The deceleration the car really gets: the brakes' or the tyres', the lower (as `a` below).
            decel = min(p.brake * BRAKE_MARGIN, p.lateral(v))
            need = max((v * v - target_speed * target_speed) / (2.0 * decel), 0.0)
            want = target_speed if -y <= need + 3.0 else p.vmax
        else:
            want = target_speed if past <= 0.0 else p.vmax
        # steering: the line's curvature plus a pull back to it
        look = max(LOOKAHEAD * v, 6.0)
        wanted = kappa + 2.0 * _wrap(href - heading) / look - 2.0 * offset / (look * look)
        full = p.lock(v)
        wanted = max(-full, min(full, wanted))
        ticks = p.turn_in if abs(wanted) > abs(steer) else p.turn_out
        step = full / ticks
        steer += max(-step, min(step, wanted - steer))
        # tyres: the friction circle
        lat_max = p.lateral(v)
        demand = v * v * steer
        sliding = abs(demand) > lat_max
        excess = min(max(abs(demand) / lat_max - 1.0, 0.0) * 5.0, 1.0) if sliding else 0.0
        lat = math.copysign(lat_max * (1.0 - (1.0 - SLIDING_GRIP) * excess), demand) if sliding else demand
        left = math.sqrt(max(lat_max * lat_max - lat * lat, 0.0))
        if v > want + 0.3:
            a = -min(p.brake * BRAKE_MARGIN, left)
        elif v < want - 0.3:
            a = min(p.thrust(v), left)
        else:
            a = 0.0
        v = max(v + a * TICK, 2.0)
        heading += lat / v * TICK
        x += v * math.cos(heading) * TICK
        y += v * math.sin(heading) * TICK
        t += TICK
        samples.append((t, x, y, v, lat / G, sliding))
        slid += sliding
        if y >= 0.0:
            worst = max(worst, abs(offset))
            slowest = min(slowest, v)
        if past > EXIT:
            break
    summary = {"entry": entry_kmh, "grip_holds": target_speed * 3.6, "slowest": slowest * 3.6,
               "lat_g": max((abs(s[4]) for s in samples), default=0.0), "slide_s": slid * TICK,
               "off_line": worst, "time": t, "off_road": worst > ROAD_HALF}
    return samples, summary


# ---------------------------------------------------------------------------
# charts
# ---------------------------------------------------------------------------

def _style(ax, title, xlabel=None, ylabel=None):
    ax.set_title(title, fontsize=10, loc="left")
    if xlabel:
        ax.set_xlabel(xlabel, fontsize=9)
    if ylabel:
        ax.set_ylabel(ylabel, fontsize=9)
    ax.grid(color="#e6e6e6", linewidth=0.6)
    ax.set_axisbelow(True)
    ax.tick_params(labelsize=8)


def _draw_fields(ax, car, cars):
    rows = [(short, index) for index, short, _ in HANDLING if index in
            (30, 31, 18, 34, 28, 29, 43, 44, 25, 33, 19, 38, 39, 40, 41, 42)]
    labels, rels, texts, colors = [], [], [], []
    for short, index in rows:
        seen = [c.carp.number(index) for c in cars if index in c.carp.fields]
        value = car.carp.number(index)
        low, high = min(seen), max(seen)
        rels.append(0.5 if high == low else (value - low) / (high - low))
        used = index in FIELDS_USED
        labels.append(short + ("" if used else " (not modelled)"))
        colors.append("#2a6f97" if used else "#b8c4cc")
        texts.append(_fmt(value))
    y = list(range(len(labels)))
    ax.barh(y, rels, color=colors, height=0.62)
    ax.set_yticks(y)
    ax.set_yticklabels(labels, fontsize=8)
    ax.invert_yaxis()
    ax.set_xlim(0, 1.3)
    ax.set_xticks([0, 1])
    ax.set_xticklabels(["the field's least", "its most"], fontsize=8)
    for yy, rel, text in zip(y, rels, texts):
        ax.text(rel + 0.02, yy, text, va="center", fontsize=8)
    _style(ax, "fields against the other %d cars" % (len(cars) - 1))
    ax.grid(axis="y", visible=False)


def _top(params):
    return max(p.vmax for p in params) * 3.6


def _draw_grip(ax, params):
    for p in params:
        s = [i * _top(params) / 100.0 for i in range(101)]
        ax.plot(s, [p.lateral(v / 3.6) / G for v in s], linewidth=2, label=p.key)
    _style(ax, "lateral grip against speed (downforce adds)", "road speed (km/h)", "g (model)")
    ax.legend(fontsize=8, frameon=False)


def _draw_steering(ax, params):
    for p in params:
        s = [(i + 1) * _top(params) / 100.0 for i in range(100)]
        ax.plot(s, [1.0 / p.lock(v / 3.6) for v in s], linewidth=2, label=p.key)
    ax.set_yscale("log")
    _style(ax, "tightest circle at full lock against speed", "road speed (km/h)", "radius (m)")
    ax.legend(fontsize=8, frameon=False)


def _draw_path(ax, runs, corner):
    line = corner.line()
    ax.plot([q[0] for q in line], [q[1] for q in line], color="#888888", linestyle="--", linewidth=1, label="the line")
    for p, samples, _ in runs:
        ax.plot([s[1] for s in samples], [s[2] for s in samples], linewidth=2, label=p.key)
        dots = [s for s in samples if s[5]]
        if dots:
            ax.plot([s[1] for s in dots], [s[2] for s in dots], ".", color="#d33", markersize=3)
    near = [q for q in line if q[1] > -90.0] + [(s[1], s[2]) for _, ss, _ in runs for s in ss if s[2] > -90.0]
    xs, ys = [q[0] for q in near], [q[1] for q in near]
    ax.set_xlim(min(xs) - 15, max(xs) + 15)
    ax.set_ylim(min(ys) - 15, max(ys) + 15)
    ax.set_aspect("equal", adjustable="box")
    _style(ax, "from above (red: past the grip limit)")
    ax.legend(fontsize=8, frameon=False)


def _draw_trace(ax, runs, field, scale, ylabel, title):
    for p, samples, _ in runs:
        ax.plot([s[0] for s in samples], [s[field] * scale for s in samples], linewidth=1.8, label=p.key)
    _style(ax, title, "time (s)", ylabel)
    ax.legend(fontsize=8, frameon=False)


def _summary(runs):
    return "\n".join("%-6s slowest %3.0f km/h (grip holds %3.0f)   %.2f g   %.1f s past the limit   "
                     "%.1f m off the line%s   %.1f s"
                     % (p.key, s["slowest"], s["grip_holds"], s["lat_g"], s["slide_s"], s["off_line"],
                        "  OFF THE ROAD" if s["off_road"] else "", s["time"]) for p, _, s in runs)


def draw_handling(cars, all_cars, speed, radius, angle, out=None, show=True, margin=DRIVER_MARGIN):
    from car_perf import _pyplot, _finish
    plt = _pyplot(show)
    from matplotlib.gridspec import GridSpec
    params = [Params(c) for c in cars]
    runs = [(p,) + simulate(p, speed, radius, angle, margin) for p in params]
    fig = plt.figure(figsize=(14.0, 9.6))
    fig.suptitle("handling: %s -- %.0f km/h into a %.0f degree corner of %.0f m radius (driver at %.0f%% of grip)"
                 % (", ".join(c.key for c in cars), speed, angle, radius, margin * 100), fontsize=15, x=0.012, ha="left", y=0.985)
    fig.text(0.012, 0.945, _summary(runs), fontsize=8.5, color="#333333", va="top", family="monospace")
    grid = GridSpec(2, 3, figure=fig, left=0.12, right=0.97, top=0.85 - 0.016 * len(cars), bottom=0.07,
                    hspace=0.38, wspace=0.34)
    single = len(cars) == 1
    if single:
        _draw_fields(fig.add_subplot(grid[0, 0]), cars[0], all_cars)
    else:
        _draw_grip(fig.add_subplot(grid[0, 0]), params)
    _draw_path(fig.add_subplot(grid[0, 1:]), runs, Corner(radius, angle))
    _draw_trace(fig.add_subplot(grid[1, 0]), runs, 3, 3.6, "km/h", "speed through the corner")
    _draw_trace(fig.add_subplot(grid[1, 1]), runs, 4, 1.0, "g (model)", "lateral acceleration")
    (_draw_grip if single else _draw_steering)(fig.add_subplot(grid[1, 2]), params)
    fig.text(0.012, 0.012, "A model, not the game's physics (see tools/car_handling.py): compare cars "
             "with it, don't take the figures as the game's.", fontsize=8, color="#777777")
    return _finish(fig, out, show)


# ---------------------------------------------------------------------------
# the editor window
# ---------------------------------------------------------------------------

# what each editable field does, for the note that comes up over its box
EDITOR_ROWS = [
    ("Lateral grip (g)", 30,
     "The cornering force the tyres hold, in g. It sets the speed through a bend. In the corner model it is "
     "the friction limit: more grip is a higher speed through the arc and less time past the limit."),
    ("Downforce", 31,
     "Aerodynamic downforce multiplier: grip added with the square of speed. It matters in fast corners and "
     "nowhere else; see the grip-against-speed chart."),
    ("Brakes (m/s2)", 18, "The hardest the brakes slow the car. The driver brakes later into the corner with more."),
    ("Brake bias front", 19, "Front share of the braking. Not modelled in the corner; the game reads it."),
    ("Turning circle (m)", 34,
     "Radius at full lock and low speed. A smaller circle gives a tighter lock; at speed the low/high turn "
     "factors take it away."),
    ("Turn in (ticks)", 28, "Ticks (64 a second) the steering takes to reach a turn: fewer is a sharper response."),
    ("Turn out (ticks)", 29, "Ticks the steering takes to come back: more makes the car overshoot on the exit."),
    ("Low turn factor", 43, "Steering lost with speed, low end. Lower turns better."),
    ("High turn factor", 44, "Steering lost with speed, high end. Lower turns better."),
    ("Front grip bias", 25, "Front share of the grip. Not modelled in the corner; the game reads it."),
    ("G transfer", 33, "How far weight moves in a turn. Not modelled in the corner; the game reads it."),
    ("Slide mult", 38, "How the car slides. Not modelled in the corner; the game reads it."),
    ("Slide cap", 40, "Sideways speed a slide is held to. Not modelled; the game reads it."),
    ("Spin cap", 39, "Spin a slide is held to. Not modelled; the game reads it."),
    ("Slide assist", 41, "The game's help in a slide. Not modelled; the game reads it."),
    ("Push factor", 42, "Not modelled; the game reads it."),
]


def edit_handling(carmodel, start=None):
    """A window like `edit`'s, for handling: every car in a list, the fields as
    boxes on the right, and the corner driven live in the middle -- the car as
    saved dashed grey under the car as edited.  Save writes the changed fields
    (car.viv and the loose carp.txt); Cancel puts the car back."""
    import os
    import sys
    sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
    import car_perf
    import car_report as cr
    plt = cr.plt
    from matplotlib.widgets import Button, RadioButtons, Slider

    folders = car_perf.car_folders(carmodel)
    if not folders:
        raise SystemExit("no cars with a carp.txt under %s" % carmodel)
    state = {"index": folders.index(start) if start in folders else 0, "page": 0, "radio": None,
             "cars": {}, "edited": {}}
    per_page = 22
    state["page"] = state["index"] // per_page
    rows = EDITOR_ROWS

    def load(folder):
        if folder not in state["cars"]:
            state["cars"][folder] = car_perf.Car(car_perf.Path(carmodel) / folder)
            state["edited"][folder] = {}
        return state["cars"][folder]

    def edited(folder):
        load(folder)
        return state["edited"][folder]

    def has(car, index):
        return index in car.carp.fields and len(car.carp.fields[index].values) == 1

    def value_of(folder, index):
        car = load(folder)
        return edited(folder).get(index, car.carp.number(index))

    def changed(folder):
        return folder in state["edited"] and bool(state["edited"][folder])

    plt.rcParams["toolbar"] = "None"
    fig = plt.figure(figsize=(16, 9), facecolor=cr.SURFACE)
    try:
        fig.canvas.manager.set_window_title("NFS III handling")
    except AttributeError:
        pass
    axes = {"path": fig.add_axes((0.215, 0.52, 0.30, 0.33)),
            "speed": fig.add_axes((0.565, 0.52, 0.23, 0.33)),
            "grip": fig.add_axes((0.215, 0.22, 0.17, 0.22)),
            "lat": fig.add_axes((0.425, 0.22, 0.17, 0.22)),
            "steer": fig.add_axes((0.635, 0.22, 0.17, 0.22))}
    title = fig.text(0.215, 0.965, "", fontsize=16, color=cr.INK, fontweight="bold", va="top")
    subtitle = fig.text(0.215, 0.93, "", fontsize=8.5, color=cr.INK_2, va="top", family="monospace")
    status = fig.text(0.825, 0.025, "", fontsize=8.5, color=cr.INK_2)
    fig.text(0.215, 0.012, "A model, not the game's physics (tools/car_handling.py): compare, don't take "
             "the numbers as the game's.", fontsize=8, color=cr.INK_2)

    # the corner's own settings, as sliders
    corner = {}
    for n, (label, low, high, init, fmt) in enumerate((("km/h in", 40, 300, 120, "%d"),
                                                       ("radius m", 20, 300, 60, "%d"),
                                                       ("angle", 30, 180, 90, "%d"),
                                                       ("driver", 0.6, 1.3, 0.9, "%.2f"))):
        ax = fig.add_axes((0.26 + n * 0.15, 0.075, 0.07, 0.02))
        slider = Slider(ax, label, low, high, valinit=init, valfmt=fmt, color=cr.SERIES[0])
        slider.label.set_fontsize(8)
        slider.valtext.set_fontsize(8)
        corner[label] = slider
    fig.text(0.215, 0.115, "the corner: speed in, radius, angle, and the share of grip the driver aims at",
             fontsize=8.5, color=cr.INK_2)

    # the list of cars
    fig.text(0.008, 0.965, "Cars", fontsize=13, color=cr.INK, fontweight="bold", va="top")
    page_text = fig.text(0.08, 0.075, "", fontsize=8.5, color=cr.INK_2, ha="center")

    def show_list():
        if state["radio"] is not None:
            state["radio"].ax.remove()
        first = state["page"] * per_page
        names = folders[first:first + per_page]
        ax = fig.add_axes([0.005, 0.11, 0.16, 0.78])
        ax.set_facecolor(cr.SURFACE)
        for side in ax.spines.values():
            side.set_visible(False)
        labels = []
        for f in names:
            name = cr.car_name(os.path.join(carmodel, f), "")
            labels.append("%s%s%s" % ("* " if changed(f) else "", f, ("  " + name[:22]) if name else ""))
        active = state["index"] - first if first <= state["index"] < first + per_page else 0
        radio = RadioButtons(ax, labels, active=active, activecolor=cr.SERIES[0], useblit=False)
        radio.drawon = False
        for label in radio.labels:
            label.set_fontsize(8.5)
            label.set_color(cr.INK)
        radio.on_clicked(lambda label: pick(first + labels.index(label)))
        state["radio"] = radio
        pages = (len(folders) + per_page - 1) // per_page
        page_text.set_text("page %d of %d" % (state["page"] + 1, pages))

    def page(step):
        pages = (len(folders) + per_page - 1) // per_page
        state["page"] = (state["page"] + step) % pages
        show_list()
        fig.canvas.draw_idle()

    up = cr.hovering(fig, Button(fig.add_axes((0.008, 0.9, 0.07, 0.03)), "^ up", color=cr.GRID, hovercolor="#d4d3cf"))
    down = cr.hovering(fig, Button(fig.add_axes((0.083, 0.9, 0.07, 0.03)), "v down", color=cr.GRID,
                                    hovercolor="#d4d3cf"))
    up.on_clicked(lambda _: page(-1))
    down.on_clicked(lambda _: page(1))

    # the boxes
    fig.text(0.825, 0.965, "Handling", fontsize=13, color=cr.INK, fontweight="bold", va="top")
    fig.text(0.825, 0.935, "click, type, Enter (Esc: undo)", fontsize=8.5, color=cr.INK_2, va="top")

    def shown(folder, index):
        car = load(folder)
        if not has(car, index):
            return ""
        v = value_of(folder, index)
        return ("%d" % v) if float(v).is_integer() and abs(v) >= 10 else ("%.5g" % v)

    def apply(n, text):
        folder = folders[state["index"]]
        label, index, _ = rows[n]
        car = load(folder)
        if not has(car, index):
            status.set_text("%s: this car has no such field" % label)
            return
        if text.strip() == shown(folder, index):
            return
        try:
            value = float(text)
            if value < 0 or (index in (28, 29) and value < 1):
                raise ValueError
        except ValueError:
            status.set_text("%s: %r is not a value it takes" % (label, text))
            return
        if value == car.carp.number(index):
            edited(folder).pop(index, None)
        else:
            edited(folder)[index] = value
        status.set_text("%s: %s (not saved)" % (label, text.strip()))
        show_list()
        redraw()

    boxes = cr.Fields(fig, apply)
    for n, (label, index, _) in enumerate(rows):
        boxes.add((0.895, 0.885 - n * 0.0485, 0.1, 0.032), label)
    state["hints"] = cr.Hints(fig, [b[0] for b in boxes.boxes], [note for _, _, note in rows])

    def redraw(*_):
        folder = folders[state["index"]]
        car = load(folder)
        for ax in axes.values():
            ax.clear()
        speed, radius = corner["km/h in"].val, corner["radius m"].val
        angle, margin = corner["angle"].val, corner["driver"].val
        now = Params(car, edited(folder))
        runs = [(now,) + simulate(now, speed, radius, angle, margin)]
        saved = None
        if edited(folder):
            saved = Params(car, None, key="saved")
            runs.insert(0, (saved,) + simulate(saved, speed, radius, angle, margin))
        _draw_path(axes["path"], runs, Corner(radius, angle))
        _draw_trace(axes["speed"], runs, 3, 3.6, "km/h", "speed through the corner")
        _draw_trace(axes["lat"], runs, 4, 1.0, "g (model)", "lateral acceleration")
        _draw_grip(axes["grip"], [r[0] for r in runs])
        _draw_steering(axes["steer"], [r[0] for r in runs])
        for ax in axes.values():
            for line in ax.get_lines():
                if line.get_label() == "saved":
                    line.set_color("#9a9a9a")
                    line.set_linestyle("--")
                elif line.get_label() == now.key:
                    line.set_color(cr.SERIES[0])
            if ax.get_legend() is not None:
                ax.legend(fontsize=8, frameon=False)
        name = cr.car_name(os.path.join(carmodel, folder), folder)
        title.set_text("%s%s" % (name, "  (edited)" if edited(folder) else ""))
        subtitle.set_text(_summary(runs[-1:]) if saved is None else _summary(runs))
        for n, (label, index, _) in enumerate(rows):
            boxes.set(n, shown(folder, index))
        fig.canvas.draw_idle()

    def save(_):
        folder = folders[state["index"]]
        if not changed(folder):
            status.set_text("%s: nothing to save" % folder)
            fig.canvas.draw_idle()
            return
        car = load(folder)
        try:
            changes = [(str(index), [value]) for index, value in sorted(edited(folder).items())]
            car_perf.apply_changes(car.carp, changes, quiet=True)
            written = car.carp.save()
        except Exception as error:
            status.set_text("not saved: %s" % error)
            fig.canvas.draw_idle()
            return
        state["cars"].pop(folder)
        state["edited"].pop(folder)
        status.set_text("%s saved (%s)" % (folder, ", ".join(os.path.basename(w) for w in written)))
        show_list()
        redraw()

    def cancel(_):
        folder = folders[state["index"]]
        state["edited"].pop(folder, None)
        state["cars"].pop(folder, None)
        status.set_text("%s: changes dropped" % folder)
        show_list()
        redraw()

    save_button = cr.hovering(fig, Button(fig.add_axes((0.825, 0.06, 0.08, 0.04)), "Save", color=cr.SERIES[0],
                                          hovercolor="#1c5cab"))
    save_button.label.set_color("white")
    cancel_button = cr.hovering(fig, Button(fig.add_axes((0.912, 0.06, 0.08, 0.04)), "Cancel", color=cr.GRID,
                                            hovercolor="#d4d3cf"))
    save_button.on_clicked(save)
    cancel_button.on_clicked(cancel)
    for slider in corner.values():
        slider.on_changed(redraw)

    def pick(index):
        state["index"] = index
        redraw()

    show_list()
    redraw()
    state["fig"], state["pick"], state["apply"], state["save"], state["cancel"] = fig, pick, apply, save, cancel
    state["corner"] = corner
    if cr.matplotlib.get_backend().lower() != "agg":
        plt.show()
    return state
