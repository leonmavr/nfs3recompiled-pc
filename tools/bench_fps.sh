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

printf "%-60s %8s %8s %8s\n" "configuration ($TRACK, $TIME)" "fps" "worst s" "seconds"
for config in "$@"; do
    name=${config:-as set}
    log="$OUT/$(echo "${name}" | tr ' =/' '_-_').log"
    env NFS_AUTORACE=1 NFS_HEADLESS=1 NFS_FPS_CAP=0 NFS_TICK_TRACE=1 \
        NFS_AUTORACE_TRACK="$TRACK" NFS_AUTORACE_TIME="$TIME" NFS_AUTORACE_LAPS=5 \
        NFS_AUTORACE_LIMIT="$SECONDS_RACED" NFS_AUTORACE_RESULT="$OUT/result.json" \
        $config timeout $((SECONDS_RACED + 120)) "$GAME" "$GAMEDIR" > "$log" 2>&1
    python3 - "$log" "$SKIP" "$name" <<'PY'
import re, sys
log, skip, name = sys.argv[1], int(sys.argv[2]), sys.argv[3]
seconds = []   # (frames, ms) a [TICKS] line, once the race's clock runs
for line in open(log, errors="replace"):
    m = re.match(r"\[TICKS\] (\d+) in (\d+) ms .*?, (\d+) frames", line)
    if m and int(m.group(1)) > 0:
        seconds.append((int(m.group(3)), int(m.group(2))))
seconds = seconds[skip:]
if not seconds:
    print("%-60s %8s" % (name, "no race (see %s)" % log))
else:
    frames = sum(f for f, _ in seconds)
    ms = sum(t for _, t in seconds)
    worst = min(f * 1000.0 / t for f, t in seconds)
    print("%-60s %8.1f %8.1f %8d" % (name, frames * 1000.0 / ms, worst, ms // 1000))
PY
done
