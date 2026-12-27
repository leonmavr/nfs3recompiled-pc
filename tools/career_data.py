#!/usr/bin/env python3
"""The career's data: car prices, the road each event uses, and its time limits.

    python3 tools/career_data.py            # show what it would write
    python3 tools/career_data.py --write    # write assets/career/cars.txt and events.txt
    python3 tools/career_data.py --check    # the files as they stand: tracks, cars, limits doable

What it reads: each track's .col (its road, a record every 6 m or so), each
car's carp.txt, gamedata/subclasses.txt and carstats.txt.  What it writes is
plain text the game reads (src/nfs3hp/career_core.cpp), to be edited by hand.
Running --write again puts back what is worked out here, so change this file
rather than events.txt when a change is to last.

Adding a track: a line in TRACKS, then events that name it in EVENTS.

Time limits.  A limit is what the slowest car allowed in the event, with no
upgrades, needs for that road (`drive_time`: its own acceleration table, grip
and brakes on the road's middle line), times the event's LIMIT_SLACK.  So every
limit can be made in any car the event lets in.
"""
import argparse
import math
import struct
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_perf

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "assets" / "career"

# name -> folder.  Of the added tracks only Raceway #2 is used.
TRACKS = {
    "Hometown": "trk000", "Redrock Ridge": "trk001", "Atlantica": "trk002", "Rocky Pass": "trk003",
    "Country Woods": "trk004", "Lost Canyons": "trk005", "Aquatica": "trk006", "The Summit": "trk007",
    "Empire City": "trk008", "Raceway #2": "trk013",
}

# --- cars -------------------------------------------------------------------
CLASS_ORDER = ["C", "CC", "B", "BB", "A", "AA", "AAA"]
BANDS = {   # the cheapest and the dearest of each class, dollars
    "C": (14000, 24000), "CC": (22000, 32000), "B": (35000, 50000), "BB": (45000, 70000),
    "A": (80000, 120000), "AA": (110000, 180000), "AAA": (220000, 400000),
}
PRICE_STEP = 500
PRICE_WEIGHTS = (0.5, 0.25, 0.25)       # acceleration, top speed, handling
POLICE = {"lcop", "vcop", "pmf1", "peln"}
NOT_CARS = {"knoc", "traffic"}
# Far out of their class (a 900 km/h Impala, a Speedster as quick as an AA car): neither sold nor raced.
OUT_OF_CLASS = {"63im", "opsp"}
LOANER = "plem"                         # the basic car, always given, so never sold
PRIZES_ONLY = {"diab", "mac2", "zonf"}  # won in the story, never sold
NAMES = {   # where the game's own text is cut short or odd
    "elni": "El Nino", "walm": "Corvette Indy 500 Pace Car", "slr3": "Mercedes 300 SLR Uhlenhaut",
    "ae86": "Toyota Sprinter Trueno AE86", "mcob": "Ford Mustang SVT Cobra", "bcsl": "BMW 3.0 CSL", "yenk": "Chevrolet Yenko Camaro",
    "lcop": "Police Diablo SV", "vcop": "Police Corvette", "pmf1": "Police McLaren F1 GTR", "peln": "Police El Nino",
    "68bu": "Volkswagen Beetle 1500", "plem": "Pontiac Le Mans", "hell": "Dodge Challenger Hellcat",
    "gt5e": "Shelby GT500 Eleanor", "fogt": "Ford GT", "ff50": "Ferrari F50", "cama": "Chevrolet Camaro SS396",
    "a166": "Alfa Romeo 166", "amvq": "Aston Martin V12 Vanquish", "hum3": "AM General Hummer H2", "p959": "Porsche 959",
    "69gx": "Plymouth GTX 426 Hemi", "79ok": "Opel Kadett GT/E", "95gs": "Mitsubishi Eclipse GS", "b164": "Bugatti Veyron 16.4",
    "tv12": "TVR Cerbera Speed 12", "sr42": "Spectre R42", "rx7r": "Mazda RX-7 Bathurst R",
}

# --- the drive model ----------------------------------------------------------
GRAVITY = 9.81
GRIP_G = 0.30                   # as native_car_handling.cpp and car_handling.py
DOWNFORCE = 0.03
BRAKE_SHARE = 0.75
CORNER_MARGIN = 0.95
DRIVE_STEP_MIN = 2.0            # m/s: no slower than this in the model
CURVE_WINDOW = 24.0             # m: a bend's radius is its turn over this much road


def lower_col(folder):
    base = car_perf.CARMODEL.parent / "tracks" / folder
    found = sorted(p for p in base.iterdir() if p.suffix.lower() == ".col")
    if not found:
        raise SystemExit(f"{base}: no .col")
    return found[0]


class Road:
    """A track's road: its middle line, from the .col's block of virtual road (type 15)."""
    ROAD_BLOCK = 15
    RECORD = 36

    def __init__(self, folder):
        data = lower_col(folder).read_bytes()
        blocks = struct.unpack_from("<i", data, 12)[0]
        self.points = []
        for k in range(blocks):
            at = 16 + struct.unpack_from("<i", data, 16 + 4 * k)[0]
            _, kind, _, count = struct.unpack_from("<iBBH", data, at)
            if kind == self.ROAD_BLOCK:
                self.points = [tuple(v / 65536 for v in struct.unpack_from("<3i", data, at + 8 + self.RECORD * i))
                               for i in range(count)]
        n = len(self.points)
        if n < 2:
            raise SystemExit(f"{folder}: no road in its .col")
        self.at = [0.0]
        for i in range(n):
            self.at.append(self.at[-1] + math.dist(self.points[i], self.points[(i + 1) % n]))
        self.length = self.at.pop()
        self.bend = self._bends()

    def _bends(self):
        n = len(self.points)
        step = self.length / n
        w = max(1, round(CURVE_WINDOW / step / 2))
        out = []
        for i in range(n):
            a, b, c = self.points[(i - w) % n], self.points[i], self.points[(i + w) % n]
            h1 = math.atan2(b[0] - a[0], b[2] - a[2])
            h2 = math.atan2(c[0] - b[0], c[2] - b[2])
            turn = (h2 - h1 + math.pi) % (2 * math.pi) - math.pi
            out.append(abs(turn) / (w * step))
        return out

    def node(self, metres):
        metres %= self.length
        lo, hi = 0, len(self.at)
        while hi - lo > 1:
            mid = (lo + hi) // 2
            lo, hi = (mid, hi) if self.at[mid] <= metres else (lo, mid)
        return lo

    def stretch(self, start, length, backward):
        """The bends met over `length` m from `start` m, in the order driven, a value a node."""
        n, step = len(self.points), self.length / len(self.points)
        count = max(2, round(length / step))
        first, way = self.node(start), -1 if backward else 1
        return [self.bend[(first + way * k) % n] for k in range(count + 1)], step

    def twist(self, start, length):
        bends, step = self.stretch(start, length, False)
        return sum(bends) * step / length      # radians a metre

    def straight(self, length, wide=16.0, climb=12.0):
        """Where the straightest `length` m begin: the least distance from the line between its
        ends, and no hill (a car climbing 1 in 7 shows nothing of its power)."""
        n, best = len(self.points), None
        for s in range(n):
            count = (self.node(self.at[s] + length) - s) % n
            part = [self.points[(s + k) % n] for k in range(count + 1)]
            a, b = part[0], part[-1]
            run = math.hypot(b[0] - a[0], b[2] - a[2])
            if run < 1.0 or max(p[1] for p in part) - min(p[1] for p in part) > climb:
                continue
            off = max(abs((p[0] - a[0]) * (b[2] - a[2]) - (p[2] - a[2]) * (b[0] - a[0])) for p in part) / run
            if best is None or off < best[0]:
                best = (off, s)
        if best is None or best[0] > wide:
            raise SystemExit(f"no straight of {length} m")
        return self.at[best[1]]

    def pick(self, kind, length, away=()):
        """Where a stretch of `length` m begins: `kind` "fast", "technical" or "mixed" (the middle
        of the road's own range), clear of the stretches in `away` [(start, length)]."""
        found = []
        for start in range(0, int(self.length), 60):
            clash = 0.0
            for s, l in away:
                gap = min((start - s) % self.length, (s - start) % self.length)
                clash = max(clash, 1.0 - gap / max(l, 1.0))
            if clash < 0.6:
                found.append((self.twist(start, length), start))
        if not found:
            raise SystemExit("no clear stretch left")
        found.sort()
        return float({"fast": found[0], "technical": found[-1], "mixed": found[len(found) // 2]}[kind][1])


class Car:
    def __init__(self, folder):
        car = car_perf.find_car(folder)
        self.accel = [float(v) for v in car_perf.accel_samples(car)]
        text = car_perf.read_carp_text(car_perf.CARMODEL / folder)[0]
        values = field_values(text)
        self.brake, self.grip, self.down = values[18][0], values[30][0], values[31][0]
        self.top = values[14][0]

    def pull(self, v):
        i = min(int(v), len(self.accel) - 2)
        return max(0.0, self.accel[i] + (self.accel[i + 1] - self.accel[i]) * (v - i))

    def corner(self, bend):
        if bend < 1e-4:
            return 1e3
        side = self.grip * GRIP_G * GRAVITY
        lift = side * self.down * DOWNFORCE
        spare = bend - lift
        return math.sqrt(side / spare) * CORNER_MARGIN if spare > 0 else 1e3


def field_values(text):
    if isinstance(text, bytes):
        text = text.decode("latin1")
    out, lines = {}, text.replace("\r", "").split("\n")
    for i, line in enumerate(lines):
        if line.endswith(")") and "(" in line:
            number = line[line.rindex("(") + 1:-1]
            if number.isdigit():
                numbers = []
                for word in lines[i + 1].split(","):
                    try:
                        numbers.append(float(word))
                    except ValueError:
                        pass
                out[int(number)] = numbers
    return out


def drag_time(folder):
    """Seconds for the drag's 400 m from standing, straight."""
    step = 2.0
    return drive_time(Car(folder), [0.0] * int(DRAG / step + 1), step)


def drive_time(car, bends, step, rolling=0.0, marks=None):
    """Seconds over the stretch from `rolling` m/s: brake for each bend, pull between them.
    marks: a list that gets the time at each step."""
    v = [min(car.corner(b), car.top) for b in bends]
    v[0] = min(v[0], rolling)
    for k in range(len(v) - 2, 0, -1):
        v[k] = min(v[k], math.sqrt(v[k + 1] ** 2 + 2 * car.brake * BRAKE_SHARE * step))
    seconds = 0.0
    for k in range(1, len(v)):
        reach = math.sqrt(v[k - 1] ** 2 + 2 * car.pull(v[k - 1]) * step)
        v[k] = max(DRIVE_STEP_MIN, min(v[k], reach))
        seconds += step / max(DRIVE_STEP_MIN, (v[k] + v[k - 1]) / 2)
        if marks is not None:
            marks.append(seconds)
    return seconds


# --- the events ---------------------------------------------------------------
SPRINT, SHORT = 3000, 2200
DRAG = 400
DRAG_ROOM = 40                          # m more than it that are straight: the grid, the line
# The model above is slow: opponents of the class take 0.45 to 0.6 of its time, and the test driver
# (NFS_CAREER_DRIVE) in the slowest car 0.79 of it (c1_check, 102.8 s of 130; 2026-12-25).
LIMIT_SLACK = {1: 0.58, 2: 0.55, 3: 0.53, 4: 0.51}      # by chapter: Leo took c1_check in some 62 s, of 130 (Eclipse)
# A lap that beats the class's opponents: c2_test's took 166 to 182 s where the model says 254.
BAND_PACE = 0.634
GATES = 5
FIRST_PRIZE = {1: 8000, 2: 18000, 3: 40000, 4: 90000}
CHAPTER_CLASSES = {1: ["C", "CC"], 2: ["B", "BB"], 3: ["A", "AA"], 4: ["AAA"]}
RIVALS = {1: "CC", 2: "BB", 3: "AA", 4: "AAA"}
SKILL = {1: 0.25, 2: 0.45, 3: 0.60, 4: 0.75}

# id, chapter, type, title, track, the road ("full N" laps, "fast"/"mixed"/"technical" M m, "drag"),
# hour, then any of: wet, backward, mirror, traffic, and key=value (slack=N in place of LIMIT_SLACK).
EVENTS = [
    ("c1_circuit", 1, "circuit", "Home Roads", "Hometown", "full 2", 16, ""),
    ("c1_sprint", 1, "sprint", "Woodland Run", "Country Woods", "mixed 3000", 18, ""),
    ("c1_check", 1, "checkpoint", "Against the Clock", "Aquatica", "fast 3000", 12, ""),
    ("c1_drag", 1, "drag", "Quarter Mile", "Atlantica", "drag", 23, ""),
    ("c1_police", 1, "pursuit", "Outrun the Law", "Hometown", "mixed 3000", 21, "backward police=2 opponents=1"),
    ("c1_test", 1, "line", "Not Your Line", "Country Woods", "technical 2200", 20, "backward opponents=3"),
    ("c1_boss1", 1, "duel", "Danny Reyes", "Country Woods", "full 1", 22, "wet rival=supr driver=Danny archetype=Drifter"),
    ("c1_boss2", 1, "duel", "Danny Reyes: The Return", "Aquatica", "technical 3000", 23,
     "backward traffic rival=supr driver=Danny archetype=Drifter prize_car=supr"),

    ("c2_circuit", 2, "circuit", "Desert Laps", "Redrock Ridge", "full 1", 15, ""),
    ("c2_sprint", 2, "sprint", "Rockfall", "Rocky Pass", "technical 3000", 9, "wet"),
    ("c2_last", 2, "lastcar", "Last Car Out", "Atlantica", "mixed 4200", 21, "mirror"),
    ("c2_drag", 2, "drag", "City Strip", "Empire City", "drag", 23, ""),
    ("c2_police", 2, "pursuit", "Uninvited Guests", "Redrock Ridge", "fast 4200", 19, "backward police=3 opponents=6"),
    ("c2_test", 2, "band", "Too Familiar", "Atlantica", "full 2", 17, "opponents=3"),
    ("c2_boss1", 2, "duel", "Rita Kowalski", "Redrock Ridge", "fast 4200", 18, "traffic rival=gt5e driver=Rita archetype=Bully"),
    ("c2_boss2", 2, "duel", "Rita Kowalski: Paid in Full", "Rocky Pass", "mixed 4200", 23,
     "rival=gt5e driver=Rita archetype=Bully prize_car=gt5e"),

    ("c3_circuit", 3, "circuit", "Cold Circuit", "Raceway #2", "full 1", 10, ""),
    ("c3_sprint", 3, "sprint", "Canyon Descent", "Lost Canyons", "fast 4200", 14, ""),
    ("c3_check", 3, "checkpoint", "Thin Air", "Rocky Pass", "technical 3000", 7,
     "wet slack=0.65"),     # AA opponents take 66 to 75 s here, 17 to 23 s to the first gate (2026-12-27)
    ("c3_drag", 3, "drag", "Harbour Lights", "Atlantica", "drag", 22, "backward wet"),
    ("c3_police", 3, "pursuit", "Mountain Hunt", "The Summit", "mixed 4200", 20, "police=4 opponents=3"),
    ("c3_test", 3, "look", "Eyes on Him", "The Summit", "full 1", 22, ""),
    ("c3_boss1", 3, "duel", "Grizzly: Your Own Car", "The Summit", "full 1", 2, "wet rival=diab driver=Grizzly archetype=Bully"),
    ("c3_boss2", 3, "duel", "Grizzly: The Heavy", "Raceway #2", "mixed 4200", 3,
     "backward rival=cl63 driver=Grizzly archetype=Bully prize_car=cl63"),

    ("c4_circuit", 4, "circuit", "Empire Laps", "Empire City", "full 2", 20, "mirror"),
    ("c4_sprint", 4, "sprint", "Glass Tunnel", "Aquatica", "fast 4200", 23, "backward"),
    ("c4_last", 4, "lastcar", "Nobody Waits", "Lost Canyons", "technical 4200", 5, "backward"),
    ("c4_drag", 4, "drag", "The Long Light", "Empire City", "drag", 1, "backward"),
    ("c4_police", 4, "pursuit", "County Line", "Rocky Pass", "fast 4200", 22, "backward police=5 opponents=3"),
    ("c4_cop", 4, "cop", "Badge for a Night", "Hometown", "full 2", 22, "arrests=3 if=sent replaces=c4_police"),
    ("c4_test", 4, "wreck", "Prove It", "Lost Canyons", "full 1", 21, "opponents=5 wrecks=3"),
    ("c4_boss1", 4, "duel", "Ray Dunning", "Empire City", "full 1", 0, "rival=mac2 driver=Ray archetype=Maniac"),
    ("c4_boss2", 4, "duel", "Ray Dunning: No Excuses", "The Summit", "technical 4200", 1,
     "backward rival=zonf driver=Ray archetype=Maniac prize_car=zonf"),
    ("c4_escape", 4, "escape", "Captain Boyd", "Empire City", "full 1", 3, "backward police=6 opponents=0"),

    ("recovery", 0, "sprint", "Get It Back", "Hometown", "fast 2200", 22, "opponents=3"),
]
PRIZE_SHARE = {"circuit": 1.0, "sprint": 0.9, "checkpoint": 0.8, "lastcar": 1.0, "drag": 0.8, "pursuit": 1.1,
               "cop": 1.2, "line": 0.6, "band": 0.6, "look": 0.0, "wreck": 0.8, "duel": 1.0, "escape": 2.0}
FEE_SHARE = 0.12
FREE_TO_ENTER = {"look", "duel", "escape", "line", "band", "wreck", "cop"}   # the story's: no fee
TIMED = {"checkpoint", "escape", "cop"}
RECOVERY = {"prize": 4000, "class": "C", "skill": 0.15, "slack": 1.4}


def read_table(path, columns):
    out = {}
    for line in path.read_text().splitlines():
        words = line.split()
        if words and not line.startswith("#") and len(words) >= columns:
            out[words[0]] = words[1:]
    return out


def car_table():
    game = car_perf.CARMODEL.parent
    subs = {k: v[0] for k, v in read_table(game / "subclasses.txt", 2).items()}
    stats = {k: [float(x) for x in v[:3]] for k, v in read_table(game / "carstats.txt", 7).items()}
    rows = []
    for folder in sorted(subs):
        if folder in NOT_CARS or folder not in stats or not (car_perf.CARMODEL / folder).is_dir():
            continue
        worth = sum(w * s for w, s in zip(PRICE_WEIGHTS, stats[folder]))
        rows.append([folder, subs[folder], worth, *stats[folder]])
    for sub in CLASS_ORDER:
        group = [r for r in rows if r[1] == sub and r[0] not in POLICE | OUT_OF_CLASS]
        lo, hi = min(r[2] for r in group), max(r[2] for r in group)
        for r in rows:
            if r[1] == sub:
                share = min(1.0, max(0.0, (r[2] - lo) / (hi - lo)))
                price = BANDS[sub][0] + share * (BANDS[sub][1] - BANDS[sub][0])
                r.append(int(round(price / PRICE_STEP) * PRICE_STEP))
    return rows


def car_name(folder):
    if folder in NAMES:
        return NAMES[folder]
    data = (car_perf.CARMODEL / folder / "fedata.eng").read_bytes().decode("latin1")
    runs, run = [], ""
    for c in data:
        if 32 <= ord(c) < 127:
            run += c
        else:
            if len(run) >= 3 and any(ch.isalpha() for ch in run):
                runs.append(run.strip())
            run = ""
    return runs[3] if len(runs) > 3 else folder


def write_cars(rows):
    lines = ["# The career's cars, by tools/career_data.py: folder | name | class | price | use | acceleration, top speed, handling (0 to 1) | 400 m, s",
             "# use: shop (sold once its class is open), prize (won only), police (won; Hot Pursuit's), none (not in the career)"]
    for folder, sub, _, acc, top, hand, price in rows:
        use = ("police" if folder in POLICE else "none" if folder in OUT_OF_CLASS or folder == LOANER else
               "prize" if folder in PRIZES_ONLY else "shop")
        lines.append(f"{folder} | {car_name(folder)} | {sub} | {price} | {use} | {acc:.3f} {top:.3f} {hand:.3f} | {drag_time(folder):.1f}")
    return "\n".join(lines) + "\n"


def slowest(rows, classes):
    """The cars of these classes that are sold: a limit has to be doable in each."""
    return [r[0] for r in rows if r[1] in classes and r[0] not in POLICE | OUT_OF_CLASS | PRIZES_ONLY]


def write_events(rows):
    roads = {name: Road(folder) for name, folder in TRACKS.items()}
    used, cars = {}, {}
    lines = ["# The career's tracks and events, by tools/career_data.py; see CAREER.md for every key.",
             "# start and length are metres along the road (start from the start line, the way the track is numbered)."]
    for name, folder in TRACKS.items():
        lines += ["", f"[track {name}]", f"folder = {folder}", f"length = {roads[name].length:.0f}"]
    table = []
    for ident, chapter, kind, title, track, road_spec, hour, extra in EVENTS:
        road = roads[track]
        words = extra.split()
        flags = {w for w in words if "=" not in w}
        keys = dict(w.split("=", 1) for w in words if "=" in w)
        backward = "backward" in flags
        what, _, amount = road_spec.partition(" ")
        laps, start, length = 1, 0.0, road.length
        if what == "full":
            laps = int(amount)
        elif what == "drag":
            length = float(DRAG)
            start = road.straight(DRAG + DRAG_ROOM)
            if backward:
                start += DRAG + DRAG_ROOM
        else:
            length = float(amount)
            begin = road.pick(what, length, used.get(track, []))
            used.setdefault(track, []).append((begin, length))
            start = begin + (length if backward else 0.0)
        start %= road.length
        recovery = ident == "recovery"
        classes = [RECOVERY["class"]] if recovery else CHAPTER_CLASSES[chapter]
        bends, step = road.stretch(start, length, backward)
        times = []
        for folder in slowest(rows, classes):
            car = cars[folder] = cars.get(folder) or Car(folder)
            times.append((drive_time(car, bends, step), folder))
        slow, slow_car = max(times)
        lap = slow if laps == 1 else sorted(times)[len(times) // 2][0]
        first = RECOVERY["prize"] if recovery else FIRST_PRIZE[chapter] * PRIZE_SHARE[kind]
        fee = 0 if kind in FREE_TO_ENTER or recovery else first * FEE_SHARE
        out = ["", f"[event {ident}]", f"chapter = {chapter}", f"type = {kind}", f"title = {title}", f"track = {track}",
               f"start = {start:.0f}", f"length = {length * laps:.0f}", f"laps = {laps if what == 'full' else 0}",
               f"hour = {hour}", f"class = {keys.pop('class', classes[-1])}",
               f"rivals = {'C' if recovery else RIVALS[chapter]}",
               f"skill = {RECOVERY['skill'] if recovery else SKILL[chapter]:.2f}",
               f"prize = {round(first, -2):.0f}", f"fee = {round(fee, -1):.0f}"]
        for flag in ("wet", "backward", "mirror", "traffic"):
            if flag in flags:
                out.append(f"{flag} = 1")
        slack = float(keys.pop("slack", RECOVERY["slack"] if recovery else LIMIT_SLACK[chapter]))
        if kind in TIMED:
            limit = slow * laps * slack
            if kind == "cop":
                limit *= 1.7            # the racers have to be caught as well
            if kind == "escape":
                limit *= 1.2            # and the police shaken off
            out.append(f"limit = {limit:.0f}")
        if kind == "checkpoint":
            # Each gate's share of the limit as the slowest car takes the road: a slow part gets more.
            marks = []
            drive_time(cars[slow_car], bends, step, marks=marks)
            at = [0.0] + [marks[min(len(marks) - 1, round(len(marks) * (k + 1) / GATES) - 1)] for k in range(GATES)]
            out.append("splits = " + " ".join(f"{limit * (b - a) / at[-1]:.0f}" for a, b in zip(at, at[1:])))
        if kind in ("checkpoint", "lastcar"):
            out.append(f"gates = {GATES if kind == 'checkpoint' else 7}")
        if kind == "band":
            # A clean lap of the class's middle car, standing start apart: right where a good lap falls.
            flying = sorted(drive_time(cars[f], bends, step, 40.0) for _, f in times)
            out.append(f"band = {flying[len(flying) // 2] * BAND_PACE:.1f}")
        for key, value in keys.items():
            out.append(f"{key} = {value}")
        if kind == "duel":
            out.append("opponents = 1")
        lines += out
        table.append((ident, kind, track, f"{start:.0f}", f"{length * laps:.0f}", f"{slow:.0f}", slow_car,
                      f"{min(times)[0]:.0f}", next((x for x in out if x.startswith("limit")), "")))
    return "\n".join(lines) + "\n", table


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--write", action="store_true")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    rows = car_table()
    cars = write_cars(rows)
    events, table = write_events(rows)
    if args.check:
        same = (OUT / "events.txt").read_text() == events and (OUT / "cars.txt").read_text() == cars
        print("assets/career matches this tool" if same else "assets/career was edited by hand, or is out of date")
        return
    if args.write:
        OUT.mkdir(parents=True, exist_ok=True)
        (OUT / "cars.txt").write_text(cars)
        (OUT / "events.txt").write_text(events)
        print(f"written: {len(rows)} cars, {len(table)} events")
        return
    print(cars)
    for row in table:
        print("%-11s %-10s %-14s start %6s length %6s  slowest %4s s (%s)  quickest %4s s  %s" % row)


if __name__ == "__main__":
    main()
