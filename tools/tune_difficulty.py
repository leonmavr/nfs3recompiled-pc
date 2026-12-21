#!/usr/bin/env python3
"""Time the opponents against a target and tune their difficulty to it.

Give a track and a target time once (your time there, or the one the opponents
should race against); it is remembered for that track, laps, weather and time of
day:

    tools/tune_difficulty.py atlantica --target 2:31.5      # remembered from now on
    tools/tune_difficulty.py atlantica --once               # 3 races as things are, car by car
    tools/tune_difficulty.py atlantica --laps 4 --weather wet --time night --class AA
    tools/tune_difficulty.py atlantica --only PACE,GRIP,GYRO --repeat 2
    tools/tune_difficulty.py atlantica --grid "PACE=1,1.06,1.12 GRIP=2,3"
    tools/tune_difficulty.py --targets                      # the targets remembered

Each race is the game run headless (NFS_AUTORACE, src/nfs3hp/native_autorace.cpp):
the race set up as asked over your last settings, no traffic, a full grid, your
own car parked on the grid with its collisions off, the opponents racing on
their own to the finish.  Every opponent's time and car are taken down.

What is tuned is read from tools/difficulty_params.ini (--params): a section a
switch, with the values to try (a list, or from : to : step), its default and
when it applies (wet or dry races, Expert or Beginner).  The goal is the fastest
opponent finishing within --gap seconds of the target.

  --search sweep (the default)  one switch at a time, from the defaults: each
      switch's values are raced with the rest held, the best is kept and the
      next switch is swept from there; then again (--passes) until nothing
      changes.  A few races a switch, however many switches there are, and it
      shows which of them matter on this track.
  --search grid  every combination of every switch's values: thorough, but the
      races multiply (3 switches of 5 values: 125).

The first races are the settings as they are now (the baseline), which also tell
the skill level the races run at.  At the end: the best settings found, the
switches that made no difference, the cars one by one, and the settings as
lines for nfs3hp.ini.  Races go --jobs at a time, at real time unless --speed
says faster (the port's per-frame opponent helpers then see a sped-up clock:
quicker, a little less faithful).  Each race's log and result, and the run as
CSV and JSON, are kept under build/game/autorace/.
"""
import argparse
import concurrent.futures
import configparser
import csv
import itertools
import json
import os
import signal
import statistics
import subprocess
import sys
import threading
import time
from dataclasses import dataclass
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PARAMS = ROOT / "tools" / "difficulty_params.ini"
TRACKS = ["Hometown", "Redrock Ridge", "Atlantica", "Rocky Pass", "Country Woods", "Lost Canyons", "Aquatica",
          "The Summit", "Empire City"]
CLASSES = ["A-all", "B-all", "C-all", "AAA", "AA", "A", "BB", "B", "CC", "C"]
WHEN = ("wet", "dry", "expert", "beginner")
STALL_SECONDS = 180.0      # a race whose log has not grown for this long is stuck, wall clock
LONGEST_FACTOR = 6.0       # and one taking more than this many times its race's limit, plus a start, is given up
START_SECONDS = 300.0
GRID_ASK_ABOVE = 100       # a grid of more combinations than this asks first

# ---------------------------------------------------------------- terminal

USE_COLOUR = sys.stdout.isatty() and os.environ.get("NO_COLOR") is None


def paint(text, code):
    return f"\033[{code}m{text}\033[0m" if USE_COLOUR else text


def bold(t): return paint(t, "1")
def dim(t): return paint(t, "2")
def green(t): return paint(t, "32")
def yellow(t): return paint(t, "33")
def red(t): return paint(t, "31")
def cyan(t): return paint(t, "36")


def visible(text):
    out, skip = [], False
    for ch in str(text):
        if ch == "\033":
            skip = True
        elif skip and ch == "m":
            skip = False
        elif not skip:
            out.append(ch)
    return "".join(out)


def table(rows, header, align):
    widths = [max(len(visible(r[i])) for r in [header] + rows) for i in range(len(header))]

    def line(cells):
        out = []
        for cell, width, a in zip(cells, widths, align):
            pad = " " * (width - len(visible(cell)))
            out.append(pad + str(cell) if a == ">" else str(cell) + pad)
        return "  " + "  ".join(out).rstrip()

    print(bold(line(header)))
    print(dim("  " + "  ".join("-" * w for w in widths)))
    for r in rows:
        print(line(r))


def clock(seconds):
    if seconds is None:
        return "--:--.--"
    minutes = int(seconds // 60)
    return f"{minutes}:{seconds - 60 * minutes:05.2f}"


def signed(seconds):
    return "n/a" if seconds is None else f"{seconds:+.2f}"


def coloured_gap(gap, tolerance):
    if gap is None:
        return red("n/a")
    text = f"{gap:+.2f}"
    return green(text) if abs(gap) <= tolerance else (yellow(text) if abs(gap) <= 2 * tolerance else red(text))


def parse_time(text):
    """'2:31.5', '151.5' or '1:02:03' -> seconds."""
    seconds = 0.0
    for part in text.strip().split(":"):
        seconds = seconds * 60 + float(part)
    return seconds


def short(name):
    return name[7:] if name.startswith("NFS_AI_") else name

# ---------------------------------------------------------------- what is tuned


@dataclass
class Param:
    name: str
    values: list
    default: str
    when: str = None
    enabled: bool = True


def number_text(value, step):
    decimals = max(0, len(f"{step:g}".split(".")[1]) if "." in f"{step:g}" else 0)
    return f"{value:.{decimals}f}"


def parse_range(text):
    parts = [p.strip() for p in text.split(":")]
    if len(parts) != 3:
        raise ValueError(f"range '{text}' is not from : to : step")
    start, stop, step = (float(p) for p in parts)
    if step <= 0 or stop < start:
        raise ValueError(f"range '{text}': the step must be positive, from at most to")
    values, k = [], 0
    while start + k * step <= stop + step * 1e-6:
        values.append(number_text(start + k * step, step))
        k += 1
    return values


def same_value(value, values):
    """`value` as `values` write it, when it is one of them (1 and 1.0 alike)."""
    for v in values:
        try:
            if abs(float(v) - float(value)) < 1e-9:
                return v
        except ValueError:
            if v.lower() == value.lower():
                return v
    return value


def full_name(name):
    name = name.strip().upper()
    return name if name.startswith("NFS_") else "NFS_AI_" + name


def load_params(path):
    parser = configparser.ConfigParser(inline_comment_prefixes=("#", ";"))
    parser.optionxform = str
    if not parser.read(path):
        raise SystemExit(f"No parameters file at {path}")
    params = []
    for section in parser.sections():
        s = parser[section]
        try:
            if "range" in s:
                values = parse_range(s["range"])
            elif "values" in s:
                values = [v.strip() for v in s["values"].split(",") if v.strip()]
            else:
                raise ValueError("no values and no range")
        except ValueError as e:
            raise SystemExit(f"{path}, [{section}]: {e}")
        default = same_value(s.get("default", values[len(values) // 2]).strip(), values)
        when = s.get("when")
        if when is not None:
            when = when.strip().lower()
            if when not in WHEN:
                raise SystemExit(f"{path}, [{section}]: when = one of {', '.join(WHEN)}")
        params.append(Param(full_name(section), values, default, when, s.getboolean("enabled", True)))
    return params


def grid_params(text):
    params = []
    for item in text.split():
        name, _, values = item.partition("=")
        if not values:
            raise SystemExit(f"--grid: '{item}' is not NAME=v1,v2,... or NAME=from:to:step")
        values = parse_range(values) if values.count(":") == 2 else [v for v in values.split(",") if v]
        params.append(Param(full_name(name), values, values[len(values) // 2]))
    return params


def applies(param, weather, skill):
    if not param.enabled:
        return False
    if param.when in ("wet", "dry"):
        return param.when == weather
    if param.when in ("expert", "beginner"):
        return param.when == skill
    return True

# ---------------------------------------------------------------- the race asked for


def track_number(text):
    if text.isdigit():
        return int(text)
    key = text.lower().replace(" ", "").replace("_", "").replace("-", "")
    for i, name in enumerate(TRACKS):
        if name.lower().replace(" ", "").startswith(key):
            return i
    raise SystemExit(f"No track '{text}': one of {', '.join(TRACKS)}")


def race_key(track, laps, weather, time_of_day):
    return f"{TRACKS[track] if track < len(TRACKS) else track}|{laps} laps|{weather}|{time_of_day}"


def targets_path(game):
    return game / "autorace" / "targets.json"


def load_targets(game):
    try:
        with open(targets_path(game)) as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def save_targets(game, targets):
    path = targets_path(game)
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "w") as f:
        json.dump(targets, f, indent=2, sort_keys=True)


def subclasses(game):
    found = {}
    for path in (game / "gamedata" / "subclasses.txt", ROOT / "gamedata" / "subclasses.txt"):
        if path.is_file():
            for line in path.read_text().splitlines():
                parts = line.split()
                if len(parts) >= 2 and not line.startswith("#"):
                    found[parts[0].lower()] = parts[1]
            break
    return found

# ---------------------------------------------------------------- races


class Runner:
    """Starts one headless race and brings back its result."""

    def __init__(self, args, race_env, target, out):
        self.args, self.race_env, self.out = args, race_env, out
        self.children, self.lock, self.stopping = set(), threading.Lock(), False
        self.limit = target * 2.0 + 60.0                      # s of the race before the game gives up
        # Wall clock: the game runs slower than real time when several share the CPU, so
        # a race is given up only when it stops getting anywhere (its log stands still).
        self.longest = self.limit / args.speed * LONGEST_FACTOR + START_SECONDS
        self.count = 0

    def run(self, settings):
        with self.lock:
            self.count += 1
            name = f"race{self.count:04d}"
        result, log = self.out / f"{name}.json", self.out / f"{name}.log"
        env = dict(os.environ)
        env.update(self.race_env)
        env.update({
            "NFS_AUTORACE": "1",
            "NFS_AUTORACE_RESULT": str(result),
            "NFS_AUTORACE_LIMIT": f"{self.limit:.0f}",
            "NFS_HEADLESS": "1",
            "NFS_SKIP_MOVIES": "1",
            "NFS_TIME_SCALE": f"{self.args.speed:g}",
            "SDL_AUDIO_DRIVER": "dummy",
        })
        env.update(settings)
        command = [str(self.args.exe), str(self.args.game)]
        started = time.time()
        with open(log, "w") as logfile:
            logfile.write("# " + " ".join(f"{k}={v}" for k, v in sorted(settings.items())) + "\n")
            logfile.flush()
            if self.stopping:
                return {"error": "stopped"}
            try:
                child = subprocess.Popen(command, cwd=str(ROOT), env=env, stdout=logfile, stderr=subprocess.STDOUT,
                                         start_new_session=True)
            except OSError as e:
                return {"error": f"could not start {command[0]}: {e}"}
            with self.lock:
                self.children.add(child)
            try:
                size, moved = -1, time.time()
                while child.poll() is None:
                    time.sleep(2.0)
                    now = time.time()
                    grown = log.stat().st_size
                    if grown != size:
                        size, moved = grown, now
                    if now - moved > STALL_SECONDS:
                        kill(child)
                        return {"error": f"stuck: nothing logged for {STALL_SECONDS:.0f} s ({log.name})"}
                    if now - started > self.longest:
                        kill(child)
                        return {"error": f"gave up after {(now - started) / 60:.0f} min ({log.name})"}
            finally:
                with self.lock:
                    self.children.discard(child)
        if self.stopping:
            return {"error": "stopped"}
        if not result.is_file():
            return {"error": f"no result, exit {child.returncode} ({log.name})"}
        with open(result) as f:
            data = json.load(f)
        data["log"] = log.name
        data["wall_seconds"] = time.time() - started
        if data.get("race_seconds"):
            data["pace"] = data["race_seconds"] / max(data["wall_seconds"], 1.0)
        return data

    def stop(self):
        self.stopping = True
        with self.lock:
            for child in list(self.children):
                kill(child)


def stale_sources(exe):
    """A source file newer than the game, if there is one: the game was not rebuilt."""
    built = exe.stat().st_mtime
    for folder in (ROOT / "src", ROOT / "include"):
        for path in folder.rglob("*"):
            if path.suffix in (".cpp", ".h", ".c") and path.stat().st_mtime > built + 1:
                return path.relative_to(ROOT)
    return None


def kill(child):
    try:
        os.killpg(child.pid, signal.SIGKILL)
    except (OSError, AttributeError):
        child.kill()


def summarise(races, target, gap):
    """Settings over their races: the winner, the field's middle, how close to the target."""
    winners, middles, errors, unfinished = [], [], [], 0
    for r in races:
        if "error" in r:
            errors.append(r["error"])
            continue
        done = [o["seconds"] for o in r.get("opponents", []) if o.get("finished")]
        unfinished += sum(1 for o in r.get("opponents", []) if not o.get("finished"))
        if not done:
            errors.append(f"no opponent finished ({r.get('ended', '?')})")
            continue
        winners.append(min(done))
        middles.append(statistics.median(done))
    if not winners:
        return {"winner": None, "gap": None, "score": float("inf"), "errors": errors, "unfinished": unfinished}
    winner = statistics.mean(winners)
    paces = [r["pace"] for r in races if "pace" in r]
    return {"pace": statistics.mean(paces) if paces else None, "winner": winner, "gap": winner - target, "score": abs(winner - target),
            "median": statistics.mean(middles), "spread": max(winners) - min(winners),
            "within": abs(winner - target) <= gap, "errors": errors, "unfinished": unfinished}


def settings_key(settings):
    return tuple(sorted(settings.items()))


def settings_text(settings, only=None):
    names = only if only is not None else sorted(settings)
    return " ".join(f"{short(k)}={settings[k]}" for k in names) or "as set"


class Evaluator:
    """Races settings --repeat times each, --jobs at a time, and remembers what it raced."""

    def __init__(self, runner, args, target):
        self.runner, self.args, self.target = runner, args, target
        self.cache = {}           # settings key -> {"settings", "races", "summary"}
        self.done = self.total_planned = 0
        self.began = time.time()

    def evaluate(self, settings_list, label=None):
        wanted = []
        for settings in settings_list:
            if settings_key(settings) not in self.cache and settings_key(settings) not in [settings_key(w) for w in wanted]:
                wanted.append(settings)
        jobs = [s for s in wanted for _ in range(self.args.repeat)]
        races = {settings_key(s): [] for s in wanted}
        with concurrent.futures.ThreadPoolExecutor(max_workers=self.args.jobs) as pool:
            futures = {pool.submit(self.runner.run, s): s for s in jobs}
            for future in concurrent.futures.as_completed(futures):
                s = futures[future]
                key = settings_key(s)
                races[key].append(future.result())
                self.done += 1
                if len(races[key]) == self.args.repeat:
                    summary = summarise(races[key], self.target, self.args.gap)
                    self.cache[key] = {"settings": dict(s), "races": races[key], "summary": summary}
                    self.progress(s, summary, label)
        return [self.cache[settings_key(s)] for s in settings_list if settings_key(s) in self.cache]

    def progress(self, settings, s, label):
        mark = green("✓") if s.get("within") else (red("✗") if s["winner"] is None else yellow("·"))
        tail = f"winner {clock(s['winner'])} ({signed(s['gap'])} s)" if s["winner"] is not None \
            else red(s["errors"][0] if s["errors"] else "no result")
        if s.get("pace"):
            tail += dim(f"  ran at {s['pace']:.2f}x real time")
        what = settings_text(settings, label(settings) if label else None)
        left = ""
        if self.total_planned > self.done and self.done:
            per = (time.time() - self.began) / self.done
            left = dim(f"   ~{(self.total_planned - self.done) * per / 60:.0f} min left")
        print(f"    {mark} {what:<34} {tail}{left}", flush=True)

    def best(self):
        entries = [e for e in self.cache.values() if e["summary"]["winner"] is not None]
        return min(entries, key=lambda e: e["summary"]["score"]) if entries else None


def cars_table(races, target, gap, classes):
    """Each opponent car over the races: its best and mean time, against the target."""
    by_car = {}
    for r in races:
        for o in r.get("opponents", []):
            entry = by_car.setdefault(o.get("car", "?"), {"driver": o.get("driver", ""), "times": [], "dnf": 0})
            if o.get("finished"):
                entry["times"].append(o["seconds"])
            else:
                entry["dnf"] += 1
    rows = []
    for car, e in sorted(by_car.items(), key=lambda kv: min(kv[1]["times"]) if kv[1]["times"] else 1e9):
        mean = statistics.mean(e["times"]) if e["times"] else None
        best = min(e["times"]) if e["times"] else None
        rows.append([car, classes.get(car.lower(), "?"), e["driver"], clock(best), clock(mean),
                     coloured_gap(None if mean is None else mean - target, gap),
                     red(f"{e['dnf']} dnf") if e["dnf"] else ""])
    table(rows, ["car", "class", "driver", "best", "mean", "vs target", ""], ["<", "<", "<", ">", ">", ">", "<"])

# ---------------------------------------------------------------- searches


def sweep(evaluator, params, start, passes, gap):
    """One switch at a time from `start`; returns the settings reached and each switch's effect."""
    current = dict(start)
    effect = {}
    threshold = max(0.3, gap / 3)
    for number in range(1, passes + 1):
        print(bold(f"\n  Pass {number} of at most {passes}"))
        changed = False
        for p in params:
            values = list(dict.fromkeys(p.values + [current[p.name]]))
            candidates = [{**current, p.name: v} for v in values]
            print(dim(f"  {short(p.name)}: {', '.join(values)}  (now {current[p.name]})"))
            entries = evaluator.evaluate(candidates, label=lambda s, n=p.name: [n])
            scored = [(e["summary"]["score"], e["settings"][p.name], e["summary"]) for e in entries
                      if e["summary"]["winner"] is not None]
            if not scored:
                print(red(f"    no results for {short(p.name)}: kept at {current[p.name]}"))
                continue
            winners = [s["winner"] for _, _, s in scored]
            effect[p.name] = max(winners) - min(winners)
            best_score, best_value, _ = min(scored, key=lambda x: x[0])
            now_score = next((sc for sc, v, _ in scored if v == current[p.name]), None)
            # A change has to beat the value held by more than the noise between races.
            if best_value != current[p.name] and (now_score is None or best_score < now_score - 0.1):
                print(f"    → {short(p.name)} {current[p.name]} → {bold(best_value)}"
                      + (dim("   (little effect here)") if effect[p.name] < threshold else ""))
                current[p.name] = best_value
                changed = True
            else:
                print(f"    → {short(p.name)} stays {current[p.name]}"
                      + (dim("   (little effect here)") if effect[p.name] < threshold else ""))
        if not changed:
            print(dim("  nothing changed in this pass: done"))
            break
    return current, effect

# ---------------------------------------------------------------- main


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                 formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    ap.add_argument("track", nargs="?", help="a track: its name (or the start of it) or its number")
    ap.add_argument("--laps", type=int, default=2, help="laps (2)")
    ap.add_argument("--weather", choices=["dry", "wet"], default="dry", help="dry or wet (dry)")
    ap.add_argument("--time", dest="time_of_day", choices=["day", "night"], default="day", help="day or night (day)")
    ap.add_argument("--class", dest="cls", help="the opponents: AAA, AA, A, BB, B, CC, C, A-all, B-all, C-all "
                                                "(your last setting when not given)")
    ap.add_argument("--skill", choices=["beginner", "expert"], help="the skill level (your last setting when not given)")
    ap.add_argument("--difficulty", type=float, help="linear AI brain difficulty 0.0 (Beginner) to 1.0 (Aggressive)")
    ap.add_argument("--target", help="the target time for this track, laps, weather and time of day, e.g. 2:31.5; "
                                     "remembered for next time")
    ap.add_argument("--targets", action="store_true", help="list the targets remembered and stop")
    ap.add_argument("--once", action="store_true", help="only the races as things are (3 of them): car by car")
    ap.add_argument("--params", type=Path, default=DEFAULT_PARAMS,
                    help="the switches to tune and their values (tools/difficulty_params.ini)")
    ap.add_argument("--only", help="tune only these switches of the file, e.g. PACE,GRIP,GYRO")
    ap.add_argument("--grid", help='the switches and values to try instead of the file, every combination: '
                                   '"PACE=1,1.06,1.12 GRIP=1.5:3:0.5"')
    ap.add_argument("--search", choices=["sweep", "grid"], help="one switch at a time (sweep, the default) or every "
                                                                "combination (grid, the default with --grid)")
    ap.add_argument("--passes", type=int, default=2, help="sweeps over the switches at most (2)")
    ap.add_argument("--gap", type=float, default=1.0, help="how close the winner must come to the target, s (1)")
    ap.add_argument("--jobs", type=int, default=max(1, min(4, (os.cpu_count() or 4) // 4)),
                    help="games at once (a quarter of the CPUs, at most 4): more than the machine can run in "
                         "real time slows every race down and the opponents' per-frame helpers with it")
    ap.add_argument("--repeat", type=int, help="races of each setting, averaged (1; 3 with --once)")
    ap.add_argument("--speed", type=float, default=1.0, help="the race's clock this many times real time (1; up to 16)")
    ap.add_argument("--exe", type=Path, default=ROOT / "build" / "nfs3hp", help="the game (build/nfs3hp)")
    ap.add_argument("--game", type=Path, default=ROOT / "build" / "game", help="the game's data (build/game)")
    ap.add_argument("--dry-run", action="store_true", help="show what would be raced and stop")
    args = ap.parse_args()
    args.speed = min(max(args.speed, 1.0), 16.0)
    args.repeat = max(1, args.repeat if args.repeat else (3 if args.once else 1))
    args.jobs = max(1, args.jobs)
    if args.cls and args.cls not in CLASSES:
        raise SystemExit(f"--class: one of {', '.join(CLASSES)}")
    if args.difficulty is not None and not (0.0 <= args.difficulty <= 1.0):
        raise SystemExit("--difficulty: a number from 0.0 to 1.0")
    search = args.search or ("grid" if args.grid else "sweep")

    targets = load_targets(args.game)
    if args.targets:
        if not targets:
            print("No targets yet: give one with --target.")
        else:
            table([[k.replace("|", ", "), clock(v)] for k, v in sorted(targets.items())], ["race", "target"], ["<", ">"])
        return 0
    if args.track is None:
        ap.error("which track? (e.g. tools/tune_difficulty.py atlantica --target 2:31.5)")
    track = track_number(args.track)
    key = race_key(track, args.laps, args.weather, args.time_of_day)
    if args.target:
        targets[key] = parse_time(args.target)
        save_targets(args.game, targets)
    elif key not in targets:
        if not sys.stdin.isatty():
            raise SystemExit(f"No target for {key.replace('|', ', ')}: give one with --target")
        answer = input(f"Target time for {key.replace('|', ', ')} (e.g. 2:31.5): ").strip()
        if not answer:
            return 1
        targets[key] = parse_time(answer)
        save_targets(args.game, targets)
    target = targets[key]

    # What is tuned.
    params = [] if args.once else (grid_params(args.grid) if args.grid else load_params(args.params))
    if args.only and not args.grid:
        wanted = {full_name(n) for n in args.only.split(",") if n.strip()}
        unknown = wanted - {p.name for p in params}
        if unknown:
            raise SystemExit(f"--only: not in {args.params.name}: {', '.join(sorted(unknown))}")
        params = [p for p in params if p.name in wanted]
        for p in params:
            p.enabled = True
    params = [p for p in params if p.enabled]

    race_env = {"NFS_AUTORACE_TRACK": str(track), "NFS_AUTORACE_LAPS": str(args.laps),
                "NFS_AUTORACE_WEATHER": args.weather, "NFS_AUTORACE_TIME": args.time_of_day}
    if args.cls:
        race_env["NFS_AUTORACE_CLASS"] = args.cls
    if args.skill:
        race_env["NFS_AUTORACE_SKILL"] = args.skill
    if args.difficulty is not None:
        race_env["NFS_AUTORACE_DIFFICULTY"] = f"{args.difficulty:g}"

    # The races it will take, roughly (a skill-only switch counted once).
    def count_for(ps):
        if search == "grid":
            n = 1
            for p in ps:
                n *= len(p.values)
            return n
        return args.passes * sum(len(p.values) for p in ps)

    sure = [p for p in params if p.when not in ("expert", "beginner") or (args.skill and p.when == args.skill)]
    sure = [p for p in sure if p.when not in ("wet", "dry") or p.when == args.weather]
    unsure_skill = [p for p in params if p.when in ("expert", "beginner") and not args.skill]
    planned = 1 + count_for(sure + unsure_skill[:1])
    per_race = (target * 1.3 + 20) / args.speed + 20
    minutes = -(-planned * args.repeat // args.jobs) * per_race / 60

    print()
    print(bold("The opponents against your target"))
    print(f"  {cyan(key.replace('|', ', '))}, opponents {args.cls or 'as last set'}"
          + (f", {args.skill}" if args.skill else "")
          + (f", difficulty {args.difficulty:g}" if args.difficulty is not None else ""))
    print(f"  target {bold(clock(target))}; goal: the fastest opponent within {args.gap:g} s of it")
    if params:
        source = "--grid" if args.grid else args.params.name
        print(f"  tuning ({source}, {search}): " + ", ".join(
            f"{short(p.name)}" + (dim(f" [{p.when}]") if p.when else "") for p in params))
    print(f"  about {planned} setting{'s' if planned > 1 else ''} x {args.repeat} race{'s' if args.repeat > 1 else ''}, "
          f"{args.jobs} at a time, {'real time' if args.speed == 1 else f'{args.speed:g}x'}: "
          f"up to {minutes:.0f} min" + (", less as a sweep settles" if search == "sweep" and params else ""))
    if search == "grid" and planned > GRID_ASK_ABOVE and not args.dry_run:
        print(yellow(f"  a grid of {planned} settings is a long run; --search sweep is far fewer"))
        if sys.stdin.isatty() and input("  go on? [y/N] ").strip().lower() != "y":
            return 1
    if args.dry_run:
        for p in params:
            print(f"  {p.name:<20} {', '.join(p.values):<40} default {p.default}" + (f"  when {p.when}" if p.when else ""))
        return 0
    if not args.exe.is_file():
        raise SystemExit(f"No game at {args.exe}: build it first, or pass --exe")
    stale = stale_sources(args.exe)
    if stale:
        raise SystemExit(red(f"{args.exe} is older than {stale} (and maybe more): rebuild it first --\n"
                             f"  cmake --build build -j\"$(nproc)\""))

    stamp = time.strftime("%Y%m%d-%H%M%S")
    label = f"{(TRACKS[track] if track < len(TRACKS) else str(track)).replace(' ', '')}-{args.laps}laps-" \
            f"{args.weather}-{args.time_of_day}-{args.cls or 'lastset'}"
    out = args.game / "autorace" / f"{label}-{stamp}"
    out.mkdir(parents=True, exist_ok=True)
    runner = Runner(args, race_env, target, out)
    evaluator = Evaluator(runner, args, target)
    evaluator.total_planned = planned * args.repeat
    effect, final = {}, None

    try:
        # The baseline: the settings as they are -- and the skill level they race at.
        print(bold("\n  The settings as they are now"))
        base = evaluator.evaluate([{}], label=lambda s: [])[0]
        skill = args.skill
        if not skill:
            skill = next((r.get("skill") for r in base["races"] if "skill" in r), None)
        active = [p for p in params if applies(p, args.weather, skill)]
        left_out = [p for p in params if p not in active]
        if left_out:
            print(dim("  not for this race: " + ", ".join(f"{short(p.name)} ({p.when})" for p in left_out)))
        if active and search == "sweep":
            evaluator.total_planned = evaluator.done + args.repeat * count_for(active)
            start = {p.name: p.default for p in active}
            final, effect = sweep(evaluator, active, start, args.passes, args.gap)
        elif active:
            names = [p.name for p in active]
            combos = [dict(zip(names, vs)) for vs in itertools.product(*(p.values for p in active))]
            evaluator.total_planned = evaluator.done + args.repeat * len(combos)
            print(bold(f"\n  Every combination: {len(combos)}"))
            evaluator.evaluate(combos)
    except KeyboardInterrupt:
        print(yellow("\n  stopped; what was raced so far is below"))
        runner.stop()

    entries = list(evaluator.cache.values())
    best = evaluator.best()
    baseline = evaluator.cache.get(settings_key({}))

    # The ranked settings (a grid's, or the best a sweep went through).
    if params and len(entries) > 1:
        print()
        print(bold(f"The settings raced, the closest to {clock(target)} first (top 10)"))
        names = sorted({k for e in entries for k in e["settings"]}, key=lambda n: [p.name for p in params].index(n)
                       if n in [p.name for p in params] else 99)
        rows = []
        for rank, e in enumerate(sorted(entries, key=lambda e: e["summary"]["score"])[:10], 1):
            s = e["summary"]
            notes = []
            if args.repeat > 1 and s.get("spread") is not None:
                notes.append(f"±{s['spread'] / 2:.2f}")
            if s.get("unfinished"):
                notes.append(yellow(f"{s['unfinished']} dnf"))
            if s["errors"]:
                notes.append(red(f"{len(s['errors'])} failed"))
            if not e["settings"]:
                notes.append(dim("as set now"))
            rows.append([str(rank)] + [e["settings"].get(n, "-") for n in names]
                        + [clock(s["winner"]), coloured_gap(s["gap"], args.gap), clock(s.get("median")), " ".join(notes)])
        table(rows, ["#"] + [short(n) for n in names] + ["winner", "vs target", "field mid", ""],
              [">"] + [">"] * len(names) + [">", ">", ">", "<"])

    if effect:
        print()
        print(bold("What each switch did here (the winner's spread over its values)"))
        threshold = max(0.3, args.gap / 3)
        rows = [[short(n), f"{v:.2f} s", dim("little effect") if v < threshold else ""]
                for n, v in sorted(effect.items(), key=lambda kv: -kv[1])]
        table(rows, ["switch", "spread", ""], ["<", ">", "<"])

    with open(out / "results.csv", "w", newline="") as f:
        names = sorted({k for e in entries for k in e["settings"]})
        w = csv.writer(f)
        w.writerow(names + ["winner_s", "vs_target_s", "field_median_s", "errors"])
        for e in sorted(entries, key=lambda e: e["summary"]["score"]):
            s = e["summary"]
            w.writerow([e["settings"].get(n, "") for n in names]
                       + [s["winner"], s["gap"], s.get("median"), "; ".join(s["errors"])])
    with open(out / "results.json", "w") as f:
        json.dump({"race": key, "class": args.cls, "skill": args.skill, "target": target, "search": search,
                   "params": [p.__dict__ for p in params], "gap": args.gap, "speed": args.speed,
                   "effect": effect, "final": final,
                   "results": [{"settings": e["settings"], **e["summary"], "races": e["races"]} for e in entries]},
                  f, indent=2, default=str)

    print()
    if not best:
        print(red("No race gave a result: see the logs."))
        print(dim(f"\n  logs and results: {out}"))
        return 1
    s = best["summary"]
    shown = best if params else baseline or best
    heading = "Car by car" + (f" with the best settings ({settings_text(best['settings'])})" if params else "")
    print(bold(heading))
    cars_table([r for r in shown["races"] if "error" not in r], target, args.gap, subclasses(args.game))
    print()
    if baseline and baseline["summary"]["winner"] is not None and params:
        b = baseline["summary"]
        print(f"As set now: the winner {clock(b['winner'])}, {signed(b['gap'])} s against the target")
    verdict = green("within the goal") if s.get("within") else yellow("outside the goal")
    print(bold("Best: ") + f"the winner {clock(s['winner'])}, {signed(s['gap'])} s against the target "
          f"{clock(target)} -- " + verdict)
    if (params and best["settings"]) or args.difficulty is not None:
        print(dim(f"  for nfs3hp.ini ({key.replace('|', ', ')}, opponents {args.cls or 'as last set'}):"))
        if args.difficulty is not None:
            print(f"  NFS_DIFFICULTY = {args.difficulty:g}")
        defaults = {p.name: p.default for p in params}
        for k in [p.name for p in params if p.name in best["settings"]]:
            v = best["settings"][k]
            print(f"  {k} = {v}" + (dim("   (its default)") if defaults.get(k) == v else ""))
    print(dim(f"\n  logs and results: {out}"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
