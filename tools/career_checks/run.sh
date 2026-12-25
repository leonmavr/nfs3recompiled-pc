#!/bin/sh
# The career's rules, its data files and the tuned cars, checked without the game:
#   tools/career_checks/run.sh
set -e
root=$(cd "$(dirname "$0")/../.." && pwd)
out=$(mktemp -d)
trap 'rm -rf "$out"' EXIT
g++ -std=c++17 -Wall -Wextra -O1 -g -fsanitize=address,undefined -I "$root/src/nfs3hp" "$root/tools/career_checks/career_checks.cpp" \
    "$root/src/nfs3hp/career_core.cpp" "$root/src/nfs3hp/career_tune.cpp" -o "$out/career_checks"
"$out/career_checks" "$root"
