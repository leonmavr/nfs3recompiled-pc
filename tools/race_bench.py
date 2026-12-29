#!/usr/bin/env python3
"""Time the opening of a race, driven by the game itself: no hands needed.

    python3 tools/race_bench.py                    # one run, the settings as they are
    python3 tools/race_bench.py --preset gpu       # the GPU question: pacing, frames in flight, effects
    python3 tools/race_bench.py --variant fast NFS_FPS_CAP=0 NFS_FRAMES_IN_FLIGHT=2
    python3 tools/race_bench.py --build --preset pacing
    python3 tools/race_bench.py --serve            # run requests dropped in build/game/bench/requests/

Each run is an automatic race (NFS_AUTORACE, src/nfs3hp/native_autorace.cpp):
the game goes from its first screen straight into a single race -- Atlantica at
night by default, a full grid, no traffic -- and from the start the player's car
is held at full throttle (NFS_AUTORACE_THROTTLE), straight ahead, for --seconds
of the race's clock (NFS_AUTORACE_LIMIT, 10); then the game ends by itself.  The
opponents are the ones the settings name, as in your own races.

Measured over the driving only, from "[AUTORACE] go" to the end, the first
second left out (the start's own work), from the port's traces:

  [FRAME]       NFS_FRAME_TRACE: ms a frame, the game thread's CPU, its waits
  [GPU]         NFS_GPU_TIMERS: ms a frame of each pass on the GPU
  [CARDETAIL]   NFS_CAR_DETAIL_TRACE: cars at each level of detail
  picture       NFS_SCREENSHOT: the window every SHOT_MS (each a glReadPixels,
                the GPU drained -- a hitch of up to 150 ms on an Intel UHD:
                --no-pictures, or "pictures": false, when timing hitches), so
                race-bench-<variant>.bmp is the drive near its end -- to see
                what a switch changed
  profile       NFS_PROFILE (--no-profile for none): the game thread's samples
                after the "go" mark (lib/profiler.cpp), kept as
                profile-<variant>.raw, and tools/profile_report.py's top
                functions of them put in the summary

Every run's whole log goes to build/game/bench/race-bench-<variant>.log, and the
medians of all of them to build/game/bench/race-bench.json -- written so that
the next person (or Claude) reads the answer, not the logs.

Every run starts with BASE (nothing: the port's defaults, as a player has
them) and then the variant's switches; --set adds switches to all runs.  A
switch already in the environment is overridden by these.
"""
import argparse
import json
import os
import re
import statistics
import glob
import subprocess
import sys
import threading
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BENCH = "bench"                    # under the game folder, as the port's own traces
TRACES = {"NFS_FRAME_TRACE": "1", "NFS_GPU_TIMERS": "1", "NFS_CAR_DETAIL_TRACE": "1"}
BASE = {}                          # the port's own defaults; a request's "set" for anything else
SKIP_SECONDS = 1                   # trace lines after "go" left out: the start's own work
SHOT_MS = 4000                     # ms between pictures of the window
REPORT_LINES = 25                  # of each list of tools/profile_report.py's, kept in the summary
LOAD_TIMEOUT = 120.0               # s to reach the race and drive it, over --seconds

POST_OFF = {"NFS_HAZE": "0", "NFS_HEIGHT_FOG": "0", "NFS_GRADE": "0", "NFS_BLOOM": "0",
            "NFS_SUN_GLARE": "0", "NFS_SHARPEN": "0", "NFS_MOTION_BLUR": "0"}
# A preset's own race, over the defaults: Raceway #5 has nothing at its start; the car is put at places of it in turn, PLACE_SECONDS
# at each from the clock's 9th second on (NFS_GROUND_TEST: node, across, x and z it is sent towards, m/s).
PLACE_SECONDS = 4
CITY = ["440 2 -1314 640 25", "1395 2 1012 700 25", "1590 0 606 500 20", "1845 0 40 350 20", "700 0 -900 1700 20", "1040 0 150 1915 15"]
PRESET_RACES = {
    "city": {"track": "trk016", "seconds": 9.0 + PLACE_SECONDS * len(CITY),
             "set": ["NFS_GROUND_TEST=" + ";".join(CITY), "NFS_GROUND_TEST_SECONDS=%d" % PLACE_SECONDS]},
}
PRESETS = {
    # Raceway #5, and what leaving out the unseen and thinning the far saves there (src/lib/modelview.h).
    # and the shaders' savings at the same picture (NFS_LEAN).
    "city": [("now", {}), ("not-lean", {"NFS_LEAN": "0"}), ("all-drawn", {"NFS_LEAN": "0", "NFS_MODELS_CULL": "0", "NFS_MODELS_THIN": "0"})],
    "now": [("now", {})],
    # Where a frame's time goes now that the cars are light: the clock's pacing,
    # the GPU kept a frame behind or two, and the post-processing passes.
    "gpu": [
        ("now", {}),
        ("no-cap", {"NFS_FPS_CAP": "0"}),
        ("no-cap-2-in-flight", {"NFS_FPS_CAP": "0", "NFS_FRAMES_IN_FLIGHT": "2"}),
        ("no-cap-2-in-flight-no-post", dict({"NFS_FPS_CAP": "0", "NFS_FRAMES_IN_FLIGHT": "2"}, **POST_OFF)),
    ],
    # The pacer (lib/renderer.cpp, paceFrame) with the GPU one frame behind or two.
    "pacing": [
        ("now", {}),
        ("2-in-flight", {"NFS_FRAMES_IN_FLIGHT": "2"}),
        ("no-cap-2-in-flight", {"NFS_FPS_CAP": "0", "NFS_FRAMES_IN_FLIGHT": "2"}),
    ],
    # Which of the post-processing passes costs what: each off on its own.
    "post": [("2-in-flight", {"NFS_FPS_CAP": "0", "NFS_FRAMES_IN_FLIGHT": "2"})] + [
        ("without-" + name[4:].lower().replace("_", "-"),
         {"NFS_FPS_CAP": "0", "NFS_FRAMES_IN_FLIGHT": "2", name: value})
        for name, value in POST_OFF.items()],
}

FRAME = re.compile(r"^\[FRAME\] (\d+) frames, ([\d.]+) ms a frame: the game thread's CPU ([\d.]+); "
                   r"waiting: (.*); the rest ([\d.]+)")
FRAME_GL = re.compile(r"the GL thread busy ([\d.]+) ms; ([\d.]+) batches, ([\d.]+) vertices")
GPU = re.compile(r"^\[GPU\] ms a frame over (\d+) frames: (.*); all ([\d.]+)")
STEP = re.compile(r"^\[STEP\] frames with 0/1/2/3/4\+ ticks: (\d+)/(\d+)/(\d+)/(\d+)/(\d+)")
CARDETAIL = re.compile(r"^\[CARDETAIL\] .*?cars=(\d+) L0=(\d+) L1=(\d+) L2=(\d+) L3=(\d+) hidden=(\d+)")


def pairs(text):
    """'present 2.4, pace 26.0' -> {'present': 2.4, 'pace': 26.0}."""
    out = {}
    for item in text.split(","):
        name, _, value = item.strip().rpartition(" ")
        try:
            out[name] = float(value)
        except ValueError:
            pass
    return out


# The machine while a run goes: the GPU's clock, the CPU's, the package's
# temperature and power, every SAMPLE_SECONDS -- on a laptop the integrated GPU
# and the CPU share one power and heat budget, so a frame's time can move with
# the clocks rather than with the scene.  Whatever this machine does not let
# be read is left out.
SAMPLE_SECONDS = 0.5


def read_number(path):
    try:
        with open(path) as f:
            return float(f.read().split()[0])
    except (OSError, ValueError, IndexError):
        return None


COMPOSITORS = ("gnome-shell", "mutter", "kwin_wayland", "kwin_x11", "Xwayland", "Xorg", "sway", "Hyprland",
               "weston", "labwc", "wayfire")
CLOCK_TICKS = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100


def cpu_jiffies(stat_path):
    """utime + stime of a /proc stat file, and its name; None if gone."""
    try:
        text = open(stat_path).read()
    except OSError:
        return None
    close = text.rfind(")")
    name = text[text.find("(") + 1:close]
    fields = text[close + 2:].split()
    return name, int(fields[11]) + int(fields[12])


OTHERS_WAIT = 600      # s to wait for other copies of the game to end


def other_games():
    """The other copies of the game that run now: they share the GPU, and no time taken beside them means anything."""
    out = []
    for stat in glob.glob("/proc/[0-9]*/stat"):
        got = cpu_jiffies(stat)
        if got and got[0] == "nfs3hp":
            out.append(int(stat.split("/")[2]))
    return sorted(out)


def wait_alone():
    """Waits for them to end; False where they have not in OTHERS_WAIT."""
    began, told = time.time(), 0.0
    while True:
        others = other_games()
        if not others:
            return True
        if time.time() - began > OTHERS_WAIT:
            print("    other copies of the game still run (%s): these times are not the game's own" % ", ".join(map(str, others)))
            return False
        if time.time() - told > 60:
            told = time.time()
            print("    waiting: %d other cop%s of the game run%s beside this one, on the same GPU (%s)"
                  % (len(others), "y" if len(others) == 1 else "ies", "s" if len(others) == 1 else "", ", ".join(map(str, others))),
                  flush=True)
        time.sleep(2)


class Sampler(threading.Thread):
    """The machine every SAMPLE_SECONDS while a run goes: clocks, heat, power,
    and CPU: all the cores, the compositor's, and each of the game's threads."""

    def __init__(self):
        super().__init__(daemon=True)
        self.samples = []
        self.pid = None            # the game's, once started
        self.compositors = []
        for stat in glob.glob("/proc/[0-9]*/stat"):
            got = cpu_jiffies(stat)
            if got and got[0] in COMPOSITORS:
                self.compositors.append((got[0], stat))
        self.threads = {}          # the game's: name -> jiffies over the run
        self.processes = {}        # every process: "name/pid" -> jiffies over the run
        self.last_processes = None
        self.done = threading.Event()
        self.gpu = (sorted(glob.glob("/sys/class/drm/card*/gt_act_freq_mhz"))
                    + sorted(glob.glob("/sys/class/drm/card*/gt/gt0/rps_act_freq_mhz")))[:1]
        self.temp = []
        for zone in sorted(glob.glob("/sys/class/thermal/thermal_zone*")):
            kind = (open(zone + "/type").read().strip() if os.path.exists(zone + "/type") else "")
            if kind in ("x86_pkg_temp", "TCPU", "cpu_thermal", "coretemp"):
                self.temp.append(zone + "/temp")
        self.energy = "/sys/class/powercap/intel-rapl:0/energy_uj"
        self.cpus = sorted(glob.glob("/sys/devices/system/cpu/cpu[0-9]*/cpufreq/scaling_cur_freq"))

    def all_cores(self):
        try:
            fields = open("/proc/stat").readline().split()[1:]
            values = [int(v) for v in fields]
            return sum(values), values[3] + (values[4] if len(values) > 4 else 0)   # total, idle + iowait
        except (OSError, ValueError):
            return None

    def game_threads(self):
        out = {}
        if not self.pid:
            return out
        for stat in glob.glob("/proc/%d/task/[0-9]*/stat" % self.pid):
            got = cpu_jiffies(stat)
            if got:
                key = "%s/%s" % (got[0], stat.split("/")[-2])
                out[key] = got[1]
        return out

    def run(self):
        last_energy, last_t = read_number(self.energy), time.time()
        last_cores = self.all_cores()
        last_comp = {name: (cpu_jiffies(stat) or ("", 0))[1] for name, stat in self.compositors}
        last_threads = {}
        while not self.done.wait(SAMPLE_SECONDS):
            now = time.time()
            span = now - last_t
            sample = {"t": now}
            cores = self.all_cores()
            if cores and last_cores and cores[0] > last_cores[0]:
                total, idle = cores[0] - last_cores[0], cores[1] - last_cores[1]
                sample["cpu_busy_pct"] = 100.0 * (total - idle) / total     # of all the cores
            last_cores = cores
            comp_pct = 0.0
            for name, stat in self.compositors:
                got = cpu_jiffies(stat)
                if got:
                    comp_pct += 100.0 * (got[1] - last_comp.get(name, got[1])) / CLOCK_TICKS / span
                    last_comp[name] = got[1]
            if self.compositors:
                sample["compositor_pct"] = comp_pct                        # of one core
            threads = self.game_threads()
            game_pct = 0.0
            for key, jiffies in threads.items():
                if key in last_threads:
                    used = jiffies - last_threads[key]
                    game_pct += 100.0 * used / CLOCK_TICKS / span
                    self.threads[key] = self.threads.get(key, 0) + used
            if last_threads:
                sample["game_pct"] = game_pct                              # of one core
            last_threads = threads
            procs = {}
            for stat in glob.glob("/proc/[0-9]*/stat"):
                got = cpu_jiffies(stat)
                if got:
                    procs["%s/%s" % (got[0], stat.split("/")[2])] = got[1]
            beside = sum(key.startswith("nfs3hp/") and key != "nfs3hp/%s" % self.pid for key in procs)
            sample["games_beside"] = beside
            if self.last_processes is not None:
                for key, jiffies in procs.items():
                    if key in self.last_processes:
                        self.processes[key] = self.processes.get(key, 0) + jiffies - self.last_processes[key]
            self.last_processes = procs
            if self.gpu:
                sample["gpu_mhz"] = read_number(self.gpu[0])
            khz = [v for v in (read_number(c) for c in self.cpus) if v]
            if khz:
                sample["cpu_mhz"] = sum(khz) / len(khz) / 1000.0
                sample["cpu_mhz_max"] = max(khz) / 1000.0
            if self.temp:
                t = read_number(self.temp[0])
                sample["temp_c"] = t / 1000.0 if t else None
            energy = read_number(self.energy)
            if energy is not None and last_energy is not None and energy >= last_energy:
                sample["watts"] = (energy - last_energy) / 1e6 / (now - last_t)
            last_energy, last_t = energy, now
            self.samples.append(sample)

    def seconds(self, last):
        """Per whole second of the last `last` seconds, the mean of each reading."""
        if not self.samples:
            return []
        end = self.samples[-1]["t"]
        out = []
        for k in range(int(last), 0, -1):
            chunk = [s for s in self.samples if end - k < s["t"] <= end - k + 1]
            row = {}
            for key in ("gpu_mhz", "cpu_mhz", "cpu_mhz_max", "temp_c", "watts", "cpu_busy_pct", "compositor_pct",
                        "game_pct", "games_beside"):
                values = [s[key] for s in chunk if s.get(key) is not None]
                if values:
                    row[key] = round(sum(values) / len(values), 1)
            out.append(row)
        return out


def shown_path(path):
    """A path relative to the repository where it is inside it."""
    try:
        return str(Path(path).resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def median(values):
    values = list(values)
    return round(statistics.median(values), 2) if values else None


def measure(lines):
    """The medians of the trace lines from "[AUTORACE] go" on, the first
    SKIP_SECONDS of each kind left out."""
    start = next((i for i, line in enumerate(lines) if line.startswith("[AUTORACE] go")), None)
    if start is None:
        return None
    frames, gpus, details, steps = [], [], [], []
    for line in lines[start:]:
        m = FRAME.match(line)
        if m:
            frame = {"frames": int(m.group(1)), "ms": float(m.group(2)), "cpu": float(m.group(3)),
                     "waits": pairs(m.group(4)), "rest": float(m.group(5))}
            gl = FRAME_GL.search(line)
            if gl:
                frame.update(gl_ms=float(gl.group(1)), batches=float(gl.group(2)), vertices=float(gl.group(3)))
            frames.append(frame)
            continue
        m = GPU.match(line)
        if m and "world" in m.group(2):
            gpus.append(dict(pairs(m.group(2)), all=float(m.group(3))))
            continue
        m = STEP.match(line)
        if m:
            steps.append([int(g) for g in m.groups()])
            continue
        m = CARDETAIL.match(line)
        if m:
            details.append([int(g) for g in m.groups()])
    frames, gpus, details = frames[SKIP_SECONDS:], gpus[SKIP_SECONDS:], details[SKIP_SECONDS:]
    steps = steps[SKIP_SECONDS:]
    # NFS_TICK_TRACE: the frames by the race's ticks they moved -- an even 2 a
    # frame is smooth motion, 1s and 4+s the cars jumping (2026-12-12).
    tick_counts = [sum(row[k] for row in steps) for k in range(5)] if steps else None
    if not frames:
        return None
    ms = median(f["ms"] for f in frames)
    waits = sorted({k for f in frames for k in f["waits"]})
    passes = sorted({k for g in gpus for k in g}, key=lambda k: (k == "all", k))
    gpu_by_second = gpus[:len(frames)] if len(gpus) >= len(frames) else gpus + [{}] * (len(frames) - len(gpus))
    return {
        "_per_second": [{"fps": f["frames"], "ms": f["ms"], "cpu": f["cpu"], "gl_ms": f.get("gl_ms"),
                         "gpu_all": g.get("all"), "composite": g.get("composite"), "world": g.get("world")}
                        for f, g in zip(frames, gpu_by_second)],
        "seconds": len(frames),
        "ms_a_frame": ms,
        "fps": round(1000.0 / ms, 1) if ms else None,
        "fps_worst_second": round(min(f["frames"] for f in frames), 1),
        "fps_best_second": round(max(f["frames"] for f in frames), 1),
        "fps_spread": round(statistics.pstdev([f["frames"] for f in frames]), 2),   # how much it jumps
        "scale_steps": sum(1 for line in lines[start:] if line.startswith("[GFX] the world at")),
        "slow_presents": sum(1 for line in lines[start:] if line.startswith("[GLSLOW] present")),
        "game_thread_cpu_ms": median(f["cpu"] for f in frames),
        "waiting_ms": {k: median(f["waits"].get(k, 0.0) for f in frames) for k in waits},
        "rest_ms": median(f["rest"] for f in frames),
        "gl_thread_ms": median(f["gl_ms"] for f in frames if "gl_ms" in f),
        "batches": median(f["batches"] for f in frames if "batches" in f),
        "vertices": median(f["vertices"] for f in frames if "vertices" in f),
        "gpu_ms": {k: median(g.get(k, 0.0) for g in gpus) for k in passes},
        "ticks_a_frame": ({"0": tick_counts[0], "1": tick_counts[1], "2": tick_counts[2], "3": tick_counts[3],
                           "4+": tick_counts[4],
                           "share_2": round(tick_counts[2] / max(1, sum(tick_counts)), 3),
                           "share_4plus": round(tick_counts[4] / max(1, sum(tick_counts)), 3)}
                          if tick_counts else None),
        "cars_by_level": ({"L0": median(d[1] for d in details), "L1": median(d[2] for d in details),
                           "L2": median(d[3] for d in details), "L3": median(d[4] for d in details),
                           "hidden": median(d[5] for d in details)} if details else None),
    }


def profile_report(raw, binary):
    """tools/profile_report.py over the samples after the "go" mark: its two
    lists, REPORT_LINES of each."""
    lines = raw.read_text(errors="replace").splitlines()
    go = next((int(line.split()[1]) for line in lines if line.startswith("mark ") and line.split()[2:3] == ["go"]),
              None)
    if go is None:
        return ["no 'go' mark in the profile"]
    kept, sample = [], 0
    for line in lines:
        if line.startswith("s"):
            if sample >= go:
                kept.append(line)
            sample += 1
        elif line.startswith("map "):
            kept.append(line)
    driving = raw.with_suffix(".driving.raw")
    driving.write_text("\n".join(kept) + "\n")
    done = subprocess.run([sys.executable, str(ROOT / "tools" / "profile_report.py"), str(driving), str(binary),
                           str(REPORT_LINES)], capture_output=True, text=True)
    return [line for line in done.stdout.splitlines() if line.strip()] or [done.stderr.strip()]


def run(name, switches, args, out_dir):
    env = dict(os.environ)
    env.update(BASE)
    env.update(TRACES)
    env.update({"NFS_AUTORACE": "1", "NFS_AUTORACE_THROTTLE": "1", "NFS_AUTORACE_TRACK": args.track,
                "NFS_AUTORACE_TIME": args.time, "NFS_AUTORACE_LIMIT": str(args.seconds),
                "NFS_AUTORACE_RESULT": str(out_dir / ("race-bench-%s.result.json" % name))})
    raw = out_dir / ("profile-%s.raw" % name)
    picture = out_dir / ("race-bench-%s.bmp" % name)
    if picture.exists():
        picture.unlink()
    if getattr(args, "pictures", True):
        env["NFS_SCREENSHOT"] = str(picture)
        env["NFS_SCREENSHOT_MS"] = str(SHOT_MS)
    else:
        env.pop("NFS_SCREENSHOT", None)
    if args.profile:
        env["NFS_PROFILE"] = "1"
        env["NFS_PROFILE_OUT"] = str(raw)
        if raw.exists():
            raw.unlink()
    for item in args.set:
        key, _, value = item.partition("=")
        env[key] = value
    env.update(switches)
    log_path = out_dir / ("race-bench-%s.log" % name)
    shown = " ".join("%s=%s" % kv for kv in switches.items()) or "(as set)"
    print("[%s] %s" % (name, shown), flush=True)
    wait_alone()
    started = time.time()
    sampler = Sampler()
    with open(log_path, "w") as log:
        game = subprocess.Popen([str(args.binary), str(args.game)], cwd=str(ROOT), env=env, stdout=log,
                                stderr=subprocess.STDOUT)
        sampler.pid = game.pid
        sampler.start()
        try:
            code = game.wait(timeout=LOAD_TIMEOUT + args.seconds)
        except subprocess.TimeoutExpired:
            game.kill()
            game.wait()
            code = "timed out"
    sampler.done.set()
    sampler.join()
    lines = log_path.read_text(errors="replace").splitlines()
    result = measure(lines) or {"error": "no race measured (exit %s): see %s" % (code, log_path)}
    # The frames of each second of the drive, beside the machine's readings for
    # the same seconds, counted back from the end (the game ends with the drive).
    if "seconds" in result:
        per_second = result.pop("_per_second", [])
        machine = sampler.seconds(len(per_second))
        result["by_second"] = [dict(frame, **reading) for frame, reading in zip(per_second, machine)]
        busiest = sorted(sampler.threads.items(), key=lambda kv: -kv[1])[:8]
        seconds_run = max(1.0, sampler.samples[-1]["t"] - sampler.samples[0]["t"]) if sampler.samples else 1.0
        result["game_threads_pct"] = {k: round(100.0 * v / CLOCK_TICKS / seconds_run, 1) for k, v in busiest}
        heaviest = sorted(sampler.processes.items(), key=lambda kv: -kv[1])[:12]
        result["processes_pct"] = {k: round(100.0 * v / CLOCK_TICKS / seconds_run, 1) for k, v in heaviest}
        result["cores"] = os.cpu_count()
        for key in ("gpu_mhz", "cpu_mhz", "temp_c", "watts", "cpu_busy_pct", "compositor_pct", "game_pct", "games_beside"):
            values = [row[key] for row in result["by_second"] if key in row]
            if values:
                result["machine_" + key] = {"median": median(values), "least": min(values), "most": max(values)}
    result["switches"] = switches
    result["exit"] = code
    result["wall_seconds"] = round(time.time() - started, 1)
    result["log"] = shown_path(log_path)
    if picture.exists():
        result["picture"] = shown_path(picture)
    if args.profile and raw.exists():
        result["profile"] = shown_path(raw)
        result["profile_report"] = profile_report(raw, args.binary)
    if "fps" in result:
        beside = [row.get("games_beside", 0) for row in result["by_second"]]
        if any(beside):
            print("    NOT ALONE: other copies of the game ran beside it for %d of %d s; its times are not its own"
                  % (sum(1 for n in beside if n), len(beside)))
        print("    %.1f fps (%.1f ms; worst second %d frames)  game thread %.1f ms  GPU %.1f ms"
              % (result["fps"], result["ms_a_frame"], result["fps_worst_second"], result["game_thread_cpu_ms"],
                 result["gpu_ms"].get("all") or 0.0), flush=True)
    else:
        print("    " + result["error"], flush=True)
    return result


def table(results):
    names = list(results)
    rows = [("fps", lambda r: r.get("fps")), ("worst second", lambda r: r.get("fps_worst_second")),
            ("best second", lambda r: r.get("fps_best_second")), ("fps spread (sd)", lambda r: r.get("fps_spread")),
            ("scale steps", lambda r: r.get("scale_steps")),
            ("slow presents", lambda r: r.get("slow_presents")),
            ("frames of 2 ticks", lambda r: (r.get("ticks_a_frame") or {}).get("share_2")),
            ("frames of 4+ ticks", lambda r: (r.get("ticks_a_frame") or {}).get("share_4plus")),
            ("ms a frame", lambda r: r.get("ms_a_frame")),
            ("game thread CPU", lambda r: r.get("game_thread_cpu_ms")),
            ("GL thread busy", lambda r: r.get("gl_thread_ms")),
            ("batches", lambda r: r.get("batches")), ("vertices", lambda r: r.get("vertices"))]
    waits = sorted({k for r in results.values() for k in r.get("waiting_ms", {})})
    rows += [("wait: " + k, lambda r, k=k: r.get("waiting_ms", {}).get(k)) for k in waits]
    passes = []
    for r in results.values():
        for k in r.get("gpu_ms", {}):
            if k not in passes:
                passes.append(k)
    rows += [("GPU: " + k, lambda r, k=k: r.get("gpu_ms", {}).get(k)) for k in passes]
    width = max(len(n) for n in names + ["GPU: shadow rays"]) + 2
    print("\n" + "".ljust(18) + "".join(n.rjust(width) for n in names))
    for label, get in rows:
        cells = []
        for n in names:
            value = get(results[n])
            cells.append(("%.1f" % value if isinstance(value, (int, float)) else "-").rjust(width))
        print(label.ljust(18) + "".join(cells))


def bench(args, log=print):
    """Build if asked, run the variants, write race-bench.json: the summary."""
    if args.build:
        log("building ...")
        built = subprocess.run(["cmake", "--build", str(ROOT / "build"), "-j%d" % (os.cpu_count() or 2)],
                               capture_output=True, text=True)
        if built.returncode:
            tail = (built.stdout + built.stderr).strip().splitlines()[-40:]
            raise BenchError("the build failed:\n" + "\n".join(tail))
    variants = list(PRESETS[args.preset]) if args.preset else []
    race = PRESET_RACES.get(args.preset or "", {})
    args.track, args.seconds = race.get("track", args.track), race.get("seconds", args.seconds)
    args.set = race.get("set", []) + args.set
    variants += [(name, dict(switches)) for name, switches in args.variants]
    if not variants:
        variants = PRESETS["now"]
    out_dir = Path(args.game) / BENCH
    out_dir.mkdir(parents=True, exist_ok=True)
    log("%s at %s, %g s at full throttle, %d run%s" % (args.track, args.time, args.seconds, len(variants),
                                                        "" if len(variants) == 1 else "s"))
    results = {}
    for name, switches in variants:
        results[name] = run(name, switches, args, out_dir)
    table(results)
    summary = {"when": time.strftime("%Y-%m-%d %H:%M:%S"), "track": args.track, "time": args.time,
               "seconds": args.seconds, "base": BASE, "set": args.set, "runs": results}
    path = out_dir / "race-bench.json"
    path.write_text(json.dumps(summary, indent=2) + "\n")
    log("\nwrote %s" % path)
    return summary


class BenchError(Exception):
    pass


# --serve: requests as files, for someone who can write into the repository but
# not run the game (Claude, from a shell with no display).  Only this tool's own
# options are taken -- presets, variants of NFS_* switches, the track, the time,
# the seconds, a build first -- nothing else is run.
REQUESTS = "requests"              # under bench/: <id>.json each, done ones moved to requests/done/
POLL_SECONDS = 2.0
SWITCH = re.compile(r"^(NFS_[A-Z0-9_]{1,40}|INTEL_DEBUG|MESA_DEBUG|SDL_VIDEO_DRIVER)$")   # Mesa's traces, SDL's driver
VIDEO_DRIVERS = ("wayland", "x11")
VALUE = re.compile(r"^[A-Za-z0-9_.:+-]{0,40}$")
NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,40}$")


def from_request(request, defaults):
    """The request's options over the defaults, each checked; BenchError if not."""
    args = argparse.Namespace(**vars(defaults))
    allowed = {"preset", "variants", "set", "track", "time", "seconds", "build", "profile", "pictures"}
    unknown = set(request) - allowed
    if unknown:
        raise BenchError("unknown keys: %s" % ", ".join(sorted(unknown)))

    def switches(pairs):
        for key, value in pairs.items():
            if not SWITCH.match(str(key)) or not VALUE.match(str(value)):
                raise BenchError("not a switch: %r=%r" % (key, value))
            if key == "SDL_VIDEO_DRIVER" and value not in VIDEO_DRIVERS:
                raise BenchError("SDL_VIDEO_DRIVER is one of %s" % ", ".join(VIDEO_DRIVERS))
        return {str(k): str(v) for k, v in pairs.items()}

    if "preset" in request:
        if request["preset"] not in PRESETS:
            raise BenchError("no preset %r" % request["preset"])
        args.preset = request["preset"]
    args.variants = []
    for item in request.get("variants", []):
        name, pairs = item
        if not NAME.match(str(name)):
            raise BenchError("not a run's name: %r" % name)
        args.variants.append((str(name), switches(pairs)))
    args.set = ["%s=%s" % kv for kv in switches(request.get("set", {})).items()]
    if "track" in request:
        if not VALUE.match(str(request["track"])):
            raise BenchError("not a track: %r" % request["track"])
        args.track = str(request["track"])
    if "time" in request:
        if request["time"] not in ("day", "night"):
            raise BenchError("time is day or night")
        args.time = request["time"]
    if "seconds" in request:
        args.seconds = float(request["seconds"])
        if not 1.0 <= args.seconds <= 120.0:
            raise BenchError("seconds from 1 to 120")
    args.build = bool(request.get("build", False))
    args.profile = bool(request.get("profile", True))
    args.pictures = bool(request.get("pictures", True))
    return args


def serve(defaults):
    """Wait for requests in bench/requests/ and run each: its log as
    requests/done/<id>.log, its summary as race-bench-<id>.json beside
    race-bench.json, and serve-status.json saying what is going on."""
    out_dir = Path(defaults.game) / BENCH
    inbox = out_dir / REQUESTS
    done = inbox / "done"
    done.mkdir(parents=True, exist_ok=True)
    status_path = out_dir / "serve-status.json"

    def status(**fields):
        fields["at"] = time.strftime("%Y-%m-%d %H:%M:%S")
        status_path.write_text(json.dumps(fields, indent=2) + "\n")

    status(state="waiting")
    print("waiting for requests in %s (Ctrl-C to stop)" % inbox, flush=True)
    try:
        while True:
            pending = sorted(inbox.glob("*.json"))
            if not pending:
                time.sleep(POLL_SECONDS)
                continue
            path = pending[0]
            ident = path.stem
            lines = []

            def log(text):
                print(text, flush=True)
                lines.append(text)

            log("== request %s" % ident)
            status(state="running", request=ident)
            taken = done / path.name
            path.rename(taken)
            result = out_dir / ("race-bench-%s.json" % ident)
            # Each request in a process of its own, with this file as it is
            # now: a change to the tool takes effect without restarting this.
            ran = subprocess.run([sys.executable, str(Path(__file__).resolve()), "--run-request", str(taken),
                                  "--result", str(result), "--binary", str(defaults.binary),
                                  "--game", str(defaults.game)],
                                 capture_output=True, text=True)
            for line in (ran.stdout + ran.stderr).splitlines():
                log(line)
            if ran.returncode == 0 and result.exists():
                status(state="waiting", last=ident, last_result=result.name)
            else:
                tail = (ran.stdout + ran.stderr).strip().splitlines()[-3:]
                status(state="waiting", last=ident, last_error=" / ".join(tail) or "exit %d" % ran.returncode)
            (done / ("%s.log" % ident)).write_text("\n".join(lines) + "\n")
    except KeyboardInterrupt:
        status(state="stopped")
        print("stopped", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--preset", choices=sorted(PRESETS), help="a set of variants (default: now)")
    parser.add_argument("--variant", nargs="+", action="append", default=[], metavar=("NAME", "KEY=VALUE"),
                        help="a run of your own: a name and its switches (repeatable)")
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE", help="a switch for every run")
    parser.add_argument("--track", default="Atlantica", help="a track's name or number (default Atlantica)")
    parser.add_argument("--time", default="night", choices=("day", "night"), help="(default night)")
    parser.add_argument("--seconds", type=float, default=10.0, help="seconds of driving (default 10)")
    parser.add_argument("--no-profile", dest="profile", action="store_false",
                        help="no NFS_PROFILE (on by default: a profile of the driving per run)")
    parser.add_argument("--build", action="store_true", help="cmake --build build first")
    parser.add_argument("--no-pictures", dest="pictures", action="store_false",
                        help="no NFS_SCREENSHOT (each picture drains the GPU: a hitch in the timing)")
    parser.add_argument("--serve", action="store_true",
                        help="wait for requests in build/game/bench/requests/ and run them (see serve())")
    parser.add_argument("--run-request", help=argparse.SUPPRESS)   # serve()'s: one request, in this process
    parser.add_argument("--result", help=argparse.SUPPRESS)
    parser.add_argument("--binary", default=str(ROOT / "build" / "nfs3hp"))
    parser.add_argument("--game", default=str(ROOT / "build" / "game"))
    args = parser.parse_args()
    args.variants = [(item[0], dict(kv.partition("=")[::2] for kv in item[1:])) for item in args.variant]

    if args.serve:
        serve(args)
        return
    if args.run_request:
        try:
            summary = bench(from_request(json.loads(Path(args.run_request).read_text()), args))
        except (BenchError, ValueError, TypeError, OSError) as error:
            sys.exit("request failed: %s" % error)
        Path(args.result).write_text(json.dumps(summary, indent=2) + "\n")
        return
    try:
        bench(args)
    except BenchError as error:
        sys.exit(str(error))


if __name__ == "__main__":
    main()
