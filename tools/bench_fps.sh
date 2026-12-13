#!/bin/bash
# Frame rate of a race, one configuration at a time, with no one driving.
#
#     tools/bench_fps.sh                 # the configurations below
#     tools/bench_fps.sh "NFS_PAINT=gloss" "NFS_PAINT=pearl NFS_SIGN_REFLECT=0"
#
# Each configuration is an automatic race (NFS_AUTORACE, native_autorace.cpp):
# your last settings and nfs3hp.ini, your car parked on the grid, the
# opponents racing, the window hidden and unpaced (NFS_HEADLESS, NFS_FPS_CAP=0)
# so the GPU draws as fast as it can.  Its frames a second are read from
# NFS_TICK_TRACE's [TICKS] lines once the race's clock runs, the first
# BENCH_SKIP seconds left out.  Nothing you do is needed; nothing is saved.
# BENCH_TRACK (atlantica), BENCH_TIME (night), BENCH_SECONDS (30 of race),
# BENCH_SKIP (4) change the race.  Logs stay in build/game/bench/.
# The CPU a frame, ms: the game thread's, the GL thread's (the busiest other)
# and all the process's threads' -- the driver's own among them.
# BENCH_GAME, BENCH_GAMEDIR and BENCH_OUT run another build (tools/bench_commit.sh).
# Your car stands still, so the motion blur is drawn only with NFS_BLUR_BENCH=1
# (the blur whole, as at 250 km/h).
cd "$(dirname "$0")/.." || exit 1
GAME=${BENCH_GAME:-./build/nfs3hp}
GAMEDIR=${BENCH_GAMEDIR:-./build/game}
[ -x "$GAME" ] || { echo "no $GAME: build first"; exit 1; }
TRACK=${BENCH_TRACK:-atlantica}
TIME=${BENCH_TIME:-night}
SECONDS_RACED=${BENCH_SECONDS:-30}
SKIP=${BENCH_SKIP:-4}
OUT=${BENCH_OUT:-build/game/bench}
mkdir -p "$OUT"

if [ $# -eq 0 ]; then
    set -- "" "NFS_BLUR_BENCH=1" "NFS_BLUR_BENCH=1 NFS_BLUR_HALF=0" "NFS_MOTION_BLUR=0"
fi

printf "%-48s %6s %7s %5s %9s %9s %9s\n" "configuration ($TRACK, $TIME)" "fps" "worst" "s" "game ms" "GL ms" "all ms"
for config in "$@"; do
    name=${config:-as set}
    log="$OUT/$(echo "${name}" | tr ' =/' '_-_').log"
    cpu="$log.cpu"
    : > "$cpu"
    env NFS_AUTORACE=1 NFS_HEADLESS=1 NFS_FPS_CAP=0 NFS_TICK_TRACE=1 \
        NFS_AUTORACE_TRACK="$TRACK" NFS_AUTORACE_TIME="$TIME" NFS_AUTORACE_LAPS=5 \
        NFS_AUTORACE_LIMIT="$SECONDS_RACED" NFS_AUTORACE_RESULT="$OUT/result.json" \
        $config "$GAME" "$GAMEDIR" > "$log" 2>&1 &
    pid=$!
    # Each thread's CPU time once a second (its clock ticks, utime + stime), for
    # the CPU a frame: the game thread is the process's first, the GL thread
    # the busiest of the rest.
    start=$(date +%s)
    while kill -0 "$pid" 2>/dev/null; do
        now=$(date +%s%N)
        for t in /proc/"$pid"/task/*; do
            echo "$now ${t##*/} $(awk '{print $14 + $15}' "$t/stat" 2>/dev/null)"
        done >> "$cpu" 2>/dev/null
        if [ $(( $(date +%s) - start )) -gt $((SECONDS_RACED + 120)) ]; then kill "$pid"; fi
        sleep 1
    done
    wait "$pid" 2>/dev/null
    python3 - "$log" "$SKIP" "$name" "$pid" "$(getconf CLK_TCK)" <<'PY'
import re, sys
log, skip, name, pid, hz = sys.argv[1], int(sys.argv[2]), sys.argv[3], sys.argv[4], int(sys.argv[5])
seconds = []   # (frames, ms) a [TICKS] line, once the race's clock runs
for line in open(log, errors="replace"):
    m = re.match(r"\[TICKS\] (\d+) in (\d+) ms .*?, (\d+) frames", line)
    if m and int(m.group(1)) > 0:
        seconds.append((int(m.group(3)), int(m.group(2))))
seconds = seconds[skip:]
if not seconds:
    print("%-48s %6s" % (name, "no race (see %s)" % log))
    sys.exit()
frames = sum(f for f, _ in seconds)
ms = sum(t for _, t in seconds)
worst = min(f * 1000.0 / t for f, t in seconds)
# The CPU over the race's counted seconds: the last samples before the end.
samples = {}   # time -> {tid: ticks}
for line in open(log + ".cpu"):
    parts = line.split()
    if len(parts) == 3 and parts[2].isdigit():
        samples.setdefault(int(parts[0]), {})[parts[1]] = int(parts[2])
times = sorted(samples)
cols = ["", "", ""]
if len(times) > 2:
    end = times[-2]   # the last whole sample
    begin = min(times, key=lambda t: abs((end - t) / 1e6 - ms))
    a, b = samples[begin], samples[end]
    used = {tid: (b[tid] - a.get(tid, 0)) * 1000.0 / hz for tid in b}
    game = used.get(pid, 0.0)
    rest = sorted((v for k, v in used.items() if k != pid), reverse=True)
    span = (end - begin) / 1e6 / ms   # the share of the counted time the samples cover
    per = lambda v: "%9.1f" % (v / max(frames * span, 1))
    cols = [per(game), per(rest[0] if rest else 0.0), per(sum(used.values()))]
print("%-48s %6.1f %7.1f %5d %s %s %s" % (name[:48], frames * 1000.0 / ms, worst, ms // 1000, *cols))
PY
done
