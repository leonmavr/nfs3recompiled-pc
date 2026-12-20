#!/usr/bin/env bash
# Packs, installs and checks the game data that the port needs but git does not
# keep (see .gitignore): gamedata/ and fedata/ -- the disc's data with the cars,
# tracks, texture pack, car stats and art added here -- and, if asked, USER/
# (your music) and your settings and saves.
#
#   tools/game_assets.sh pack [--with-music] [--with-settings] [ARCHIVE]
#       In the repo you play from: writes one archive, by default
#       ../nfs3-assets-YYYYMMDD.tar.zst (.tar.gz without zstd), beside the repo.
#   tools/game_assets.sh install ARCHIVE [--force]
#       In a fresh clone: unpacks the archive at the repo root, makes build/game
#       (executables, install.win and links to the data) and runs `check`.
#       --force moves an existing gamedata/ and fedata/ aside (*.old-DATE).
#   tools/game_assets.sh check
#       Says what is missing for the game to run as it does here.
#
# Then build and play as usual:
#   cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j"$(nproc)"
#   ./build/nfs3hp build/game
#
# The archive holds EA's game data: keep it private, never in a public repo.
set -euo pipefail

CALLER_DIR=$(pwd)
ROOT=$(cd "$(dirname "$0")/.." && pwd)
cd "$ROOT"

# ---- Settings, in one place ------------------------------------------------
GAME_DIR=build/game
GAME_BINARY=build/nfs3hp
EXECUTABLES_DIR=nfs3hp                       # nfs3.exe and its three DLLs
INSTALL_WIN=android/app/src/main/assets/gamefiles/install.win
DATA_DIRS=(gamedata fedata)                  # always packed
MUSIC_DIR=USER                               # --with-music
GAME_LINKS=(fedata gamedata USER)            # linked into GAME_DIR when present
SETTINGS_PATHS=(fedata/config fedata/save "$GAME_DIR/nfs3hp.ini")  # --with-settings
MANIFEST=gamedata/.assets-manifest.txt       # what was packed, to check against
REQUIRED_FILES=(gamedata/carstats.txt gamedata/subclasses.txt gamedata/carorder.txt)
REQUIRED_DIRS=(gamedata/carmodel gamedata/tracks gamedata/texturepack
               gamedata/audio gamedata/dashhud fedata/art fedata/plac)
STOCK_TRACK_SLOTS=9                          # trk000..trk008
UNPACKED_CAR_FILE=car.fce                    # what tools/extract_viv.py makes
CAR_FOLDERS_WITHOUT_MODEL=(traffic)          # a folder of folders, not a car
ZSTD_LEVEL=3                                 # most data is packed already
GZIP_LEVEL=1
MANIFEST_DIFF_SHOWN=10
# -----------------------------------------------------------------------------

die()  { echo "error: $*" >&2; exit 1; }
note() { echo "== $*"; }

absolute() {   # a path the caller gave, made absolute from where they ran us
    case $1 in /*) echo "$1" ;; *) echo "$CALLER_DIR/$1" ;; esac
}

compress_cmd() {
    case $1 in
        *.zst) echo "zstd -q -T0 -$ZSTD_LEVEL" ;;
        *.gz)  echo "gzip -$GZIP_LEVEL" ;;
        *.tar) echo "cat" ;;
        *) die "unknown archive type: $1 (.tar.zst, .tar.gz or .tar)" ;;
    esac
}

decompress_cmd() {
    case $1 in
        *.zst) echo "zstd -q -dc" ;;
        *.gz)  echo "gzip -dc" ;;
        *.tar) echo "cat" ;;
        *) die "unknown archive type: $1 (.tar.zst, .tar.gz or .tar)" ;;
    esac
}

# "size path" for every file under the given paths, sorted by path.
list_files() {
    local existing=()
    for p in "$@"; do [ -e "$p" ] && existing+=("$p"); done
    [ ${#existing[@]} -eq 0 ] && return 0
    find "${existing[@]}" -type f ! -path "$MANIFEST" -printf '%s %p\n' | sort -k2
}

cmd_pack() {
    local with_music=0 with_settings=0 archive=""
    for arg in "$@"; do
        case $arg in
            --with-music) with_music=1 ;;
            --with-settings) with_settings=1 ;;
            -*) die "unknown option: $arg" ;;
            *) archive=$(absolute "$arg") ;;
        esac
    done
    if [ -z "$archive" ]; then
        local ext=tar.gz
        command -v zstd >/dev/null && ext=tar.zst
        archive="$(dirname "$ROOT")/nfs3-assets-$(date +%Y%m%d).$ext"
    fi
    local compressor; compressor=$(compress_cmd "$archive")
    for d in "${DATA_DIRS[@]}"; do [ -d "$d" ] || die "no $d/ here: pack from the repo you play from"; done

    local paths=("${DATA_DIRS[@]}") excludes=()
    if [ $with_music = 1 ]; then
        [ -d "$MUSIC_DIR" ] && paths+=("$MUSIC_DIR") || echo "note: no $MUSIC_DIR/, no music packed"
    fi
    if [ $with_settings = 1 ]; then
        for p in "${SETTINGS_PATHS[@]}"; do
            case $p in fedata/*) ;; *) [ -e "$p" ] && paths+=("$p") ;; esac
        done
    else
        excludes=("${SETTINGS_PATHS[@]}")
    fi

    local tar_excludes=() find_paths=()
    for e in "${excludes[@]}"; do tar_excludes+=(--exclude="$e"); done

    note "manifest ($MANIFEST)"
    {
        echo "# nfs3 assets packed $(date -Iseconds) from $(git rev-parse --short HEAD 2>/dev/null || echo '?')"
        list_files "${paths[@]}" | while read -r size path; do
            skip=0
            for e in "${excludes[@]}"; do case $path in "$e"|"$e"/*) skip=1 ;; esac; done
            [ $skip = 0 ] && echo "$size $path"
        done
    } > "$MANIFEST"
    local count; count=$(grep -vc '^#' "$MANIFEST")
    local bytes; bytes=$(grep -v '^#' "$MANIFEST" | awk '{s+=$1} END{print s+0}')
    echo "$count files, $((bytes / 1000000)) MB before compression"

    note "packing ${paths[*]} -> $archive"
    tar -cf - "${tar_excludes[@]}" "${paths[@]}" | $compressor > "$archive.part"
    mv "$archive.part" "$archive"
    echo "done: $(du -h "$archive" | cut -f1) $archive"
}

setup_game_dir() {
    note "game folder ($GAME_DIR)"
    mkdir -p "$GAME_DIR"
    for f in "$EXECUTABLES_DIR"/* "$INSTALL_WIN"; do
        [ -e "$GAME_DIR/$(basename "$f")" ] || cp "$f" "$GAME_DIR/"
    done
    for l in "${GAME_LINKS[@]}"; do
        if [ -e "$l" ] && [ ! -e "$GAME_DIR/$l" ] && [ ! -L "$GAME_DIR/$l" ]; then
            ln -s "../../$l" "$GAME_DIR/$l"
        fi
    done
}

cmd_install() {
    local force=0 archive=""
    for arg in "$@"; do
        case $arg in
            --force) force=1 ;;
            -*) die "unknown option: $arg" ;;
            *) archive=$(absolute "$arg") ;;
        esac
    done
    [ -n "$archive" ] || die "usage: tools/game_assets.sh install ARCHIVE [--force]"
    [ -f "$archive" ] || die "no such archive: $archive"
    local decompressor; decompressor=$(decompress_cmd "$archive")
    case $decompressor in zstd*) command -v zstd >/dev/null || die "install zstd first (apt install zstd)" ;; esac

    local stamp; stamp=$(date +%Y%m%d-%H%M%S)
    for d in "${DATA_DIRS[@]}"; do
        if [ -e "$d" ] && [ -n "$(ls -A "$d" 2>/dev/null)" ]; then
            [ $force = 1 ] || die "$d/ is already here: use --force to move it aside"
            mv "$d" "$d.old-$stamp"
            echo "moved $d/ to $d.old-$stamp/"
        fi
    done

    note "unpacking $archive"
    # Files already here (your music, your settings) are kept.
    $decompressor "$archive" | tar -xf - --skip-old-files
    setup_game_dir
    cmd_check
}

cmd_check() {
    local errors=0 warnings=0
    err()  { echo "MISSING: $*"; errors=$((errors + 1)); }
    warn() { echo "warning: $*"; warnings=$((warnings + 1)); }

    note "game data"
    for d in "${REQUIRED_DIRS[@]}"; do
        [ -d "$d" ] && [ -n "$(ls -A "$d")" ] || err "$d/"
    done
    for f in "${REQUIRED_FILES[@]}"; do [ -f "$f" ] || err "$f"; done

    if [ -d gamedata/carmodel ]; then
        local cars=0 unpacked=0
        for car in gamedata/carmodel/*/; do
            name=$(basename "$car")
            [[ " ${CAR_FOLDERS_WITHOUT_MODEL[*]} " == *" $name "* ]] && continue
            cars=$((cars + 1))
            if [ -f "$car$UNPACKED_CAR_FILE" ]; then unpacked=$((unpacked + 1))
            else err "car $name has no $UNPACKED_CAR_FILE (run: python3 tools/extract_viv.py $GAME_DIR)"; fi
        done
        echo "$unpacked of $cars cars unpacked"
    fi
    for ((i = 0; i < STOCK_TRACK_SLOTS; i++)); do
        t=$(printf 'gamedata/tracks/trk%03d' "$i")
        compgen -G "$t/*.frd" >/dev/null || err "$t (no .frd)"
    done
    echo "$(ls -d gamedata/tracks/trk* 2>/dev/null | wc -l) track folders"

    if [ -f "$MANIFEST" ]; then
        note "against the manifest ($(head -1 "$MANIFEST" | sed 's/^# //'))"
        # The top folders packed (gamedata, fedata, USER), and single files under build/.
        local packed_paths; packed_paths=$(grep -v '^#' "$MANIFEST" | cut -d' ' -f2- |
            awk '/^build\// {print; next} {split($0, a, "/"); print a[1]}' | sort -u)
        # shellcheck disable=SC2086
        local diff; diff=$(comm -23 <(grep -v '^#' "$MANIFEST" | sort) \
                                    <(list_files $packed_paths | sort))
        if [ -n "$diff" ]; then
            warn "$(echo "$diff" | wc -l) packed files are missing or changed since the pack:"
            echo "$diff" | head -n "$MANIFEST_DIFF_SHOWN" | sed 's/^/    /'
        else
            echo "every packed file is here, the same size"
        fi
    else
        warn "no $MANIFEST: data not installed with this script, not compared"
    fi

    note "game folder"
    for f in nfs3.exe eacsnd.dll softtria.dll voodoo2a.dll install.win fedata gamedata; do
        [ -e "$GAME_DIR/$f" ] || err "$GAME_DIR/$f (run: tools/game_assets.sh install, or see TECHNICAL.md, Desktop (Linux))"
    done
    [ -e "$MUSIC_DIR" ] || echo "note: no $MUSIC_DIR/ -- the radio has no music of yours"
    [ -x "$GAME_BINARY" ] || warn "$GAME_BINARY not built yet: cmake -B build -DCMAKE_BUILD_TYPE=Release && cmake --build build -j\"\$(nproc)\""

    echo
    if [ $errors -gt 0 ]; then echo "NOT READY: $errors missing, $warnings warnings"; return 1; fi
    echo "ready ($warnings warnings): ./$GAME_BINARY $GAME_DIR"
}

case ${1:-} in
    pack)    shift; cmd_pack "$@" ;;
    install) shift; cmd_install "$@" ;;
    check)   shift; cmd_check "$@" ;;
    *) sed -n '2,19p' "$0" | sed 's/^# \{0,1\}//'; exit 1 ;;
esac
