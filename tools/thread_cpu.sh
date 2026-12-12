#!/bin/bash
# Each of the running game's threads' CPU, while you play: run it in a second
# terminal during a race.
#
#     tools/thread_cpu.sh            # 30 s
#     tools/thread_cpu.sh 60
#
# Once every 2 s the busiest threads, as a share of one core (100% = a whole
# core); the game thread is the process's first (its id is the process's).
# Each line also goes to build/game/bench/threads.log.
SECONDS_WANTED=${1:-30}
pid=$(pgrep -n -x nfs3hp)
[ -n "$pid" ] || { echo "no nfs3hp running"; exit 1; }
hz=$(getconf CLK_TCK)
out="$(dirname "$0")/../build/game/bench/threads.log"
mkdir -p "$(dirname "$out")"
: > "$out"
declare -A last
sample() {
    for t in /proc/"$pid"/task/*; do
        tid=${t##*/}
        echo "$tid $(awk '{print $14 + $15}' "$t/stat" 2>/dev/null) $(cat "$t/comm" 2>/dev/null)"
    done
}
while read -r tid ticks name; do last[$tid]=$ticks; done < <(sample)
end=$((SECONDS + SECONDS_WANTED))
while [ $SECONDS -lt $end ] && kill -0 "$pid" 2>/dev/null; do
    sleep 2
    line=""
    while read -r tid ticks name; do
        used=$(( ticks - ${last[$tid]:-$ticks} ))
        last[$tid]=$ticks
        [ "$used" -gt 0 ] || continue
        label=$name; [ "$tid" = "$pid" ] && label="GAME"
        line+="$(( used * 100 / (2 * hz) ))% $label($tid)  "
    done < <(sample)
    echo "$(date +%T) $line" | tr -s ' ' | tee -a "$out"
done
