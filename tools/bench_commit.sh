#!/bin/bash
# The frame rate of an older commit, by the same race as tools/bench_fps.sh.
#
#     tools/bench_commit.sh 32d659c                    # your settings as they are
#     tools/bench_commit.sh 32d659c "NFS_PAINT=gloss"  # any configurations, as bench_fps.sh takes them
#
# The commit's tracked files are taken out (git archive) into
# build-bench/<commit>/, built there (Release, the SDL3 your own build uses)
# and raced with your game's files (build/game, linked, not copied).  Your
# working tree and your own build are not touched.  A commit already built is
# not built again.
#
# The race needs the automatic race (NFS_AUTORACE), which is not committed: it
# is put over the commit as it is in your working tree -- native_autorace.cpp,
# tools/apply_autorace.py run on the commit's generated code, and its hooks in
# the frontend loop, nfs3hp_main.cpp and lib/ (tools/bench_autorace.patch).
# None of it draws anything, so the frame rate is the commit's own.
set -e
cd "$(dirname "$0")/.."
ROOT=$PWD
COMMIT=${1:?a commit, e.g. tools/bench_commit.sh 32d659c}
shift
[ $# -eq 0 ] && set -- ""   # your settings as they are
SHORT=$(git rev-parse --short "$COMMIT^{commit}")
DIR=$ROOT/build-bench/$SHORT
PREFIX=$(sed -n 's/^CMAKE_PREFIX_PATH:[A-Z]*=//p' build/CMakeCache.txt 2>/dev/null)

if [ ! -x "$DIR/build/nfs3hp" ]; then
    echo "== $SHORT: $(git log -1 --format='%ad %s' --date=format:'%m-%d %H:%M' "$SHORT")"
    rm -rf "$DIR.src" && mkdir -p "$DIR.src"
    git archive "$SHORT" -- . ':!android' ':!screenshots' ':!sdl3/lib' | tar -x -C "$DIR.src"
    rm -rf "$DIR" && mv "$DIR.src" "$DIR"
    ( cd "$DIR"
      [ -f src/nfs3hp/native_autorace.cpp ] || cp "$ROOT/src/nfs3hp/native_autorace.cpp" src/nfs3hp/
      [ -f tools/apply_autorace.py ] || cp "$ROOT/tools/apply_autorace.py" tools/
      patch -p1 --forward -F3 -s < "$ROOT/tools/bench_autorace.patch"
      python3 tools/apply_autorace.py )
    cmake -S "$DIR" -B "$DIR/build" -G Ninja -DCMAKE_BUILD_TYPE=Release ${PREFIX:+-DCMAKE_PREFIX_PATH="$PREFIX"} > "$DIR/cmake.log" \
        || { echo "configure failed: $DIR/cmake.log"; exit 1; }
    echo "   building (the log is $DIR/build.log) ..."
    ninja -C "$DIR/build" nfs3hp > "$DIR/build.log" 2>&1 || { echo "build failed: $DIR/build.log"; exit 1; }
fi

# The game's files: yours, linked.
mkdir -p "$DIR/build/game"
for entry in "$ROOT"/build/game/*; do
    name=$(basename "$entry")
    case "$name" in bench|autorace) continue ;; esac
    [ -e "$DIR/build/game/$name" ] || ln -s "$(readlink -f "$entry")" "$DIR/build/game/$name"
done

echo "== $SHORT: $(git log -1 --format='%ad %s' --date=format:'%m-%d %H:%M' "$SHORT")"
BENCH_GAME="$DIR/build/nfs3hp" BENCH_GAMEDIR="$DIR/build/game" BENCH_OUT="$DIR/bench" \
    "$ROOT/tools/bench_fps.sh" "$@"
