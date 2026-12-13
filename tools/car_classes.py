"""Sort the cars of each class into sub-classes by how they perform.

    python3 tools/car_classes.py                 # show the groups
    python3 tools/car_classes.py --write         # and write gamedata/subclasses.txt
    python3 tools/car_classes.py --min 5         # at least 5 cars to a sub-class
    python3 tools/car_classes.py show hgts       # one car: its score, its sub-class

The game has three classes, A, B and C -- the word at 0x0a of the car's
fedata.eng, which is what the game races by (`car_perf.class_of`; carp.txt's
field 1 is not) -- and its menus and race rules know only those.  The port adds sub-classes on top
of them, more letters meaning better performance:

    class A: A, AA, AAA        class B: B, BB        class C: C, CC

A car's sub-class is never outside its class: a weak A car is an A, not a BB.
(What the sub-classes are for in the game: TECHNICAL.md, "Sub-classes".)

How the cars are grouped.  Each car's whole acceleration curve is the evidence
-- the game's own table (carp.txt, the eight AI ACC sections: acceleration
against speed in 1 m/s steps, which ends at the car's top speed), taken at every
m/s from 0 to the fastest car's top speed, and 0 beyond the car's own, so that
top speed counts as much as the pull on the way to it.  The curves are centred
and reduced to their first principal component, the one direction in which cars
differ most (it is turned to point towards the quicker cars); that is the car's
score.  Within a class the cars, sorted by score, are cut into as many groups
as the class has sub-classes where the cut leaves the least spread inside the
groups (the best one-dimensional k-means, found exactly by dynamic programming),
with at least --min cars (4) in each.  A group is as big as the cars say it is:
a gap in the field is a boundary, an even field is cut where it hurts least.

The result, gamedata/subclasses.txt, is a car and its sub-class a line; a car
not in it (an added car, one that is new) is just its class's base letter.
"""
import argparse
import sys
from pathlib import Path

import car_perf

# A class's sub-classes, the base letter first and the best last.
SUBCLASSES = {"A": ["A", "AA", "AAA"], "B": ["B", "BB"], "C": ["C", "CC"]}
FILE = "subclasses.txt"
MIN_CARS = 4
CLIP = 0.10             # the share of the field at each end whose score is held to the next one's
BALANCE = 4.0           # how much an uneven cut costs against spread inside the groups
CURVE_TOP = 125          # m/s: the curve is sampled 0..this, a 450 km/h car's


def curve_of(car):
    """The car's acceleration at 0, 1, 2 .. CURVE_TOP m/s, 0 past its top speed."""
    samples = car.accel_curve()
    top = car.vmax
    out = []
    for speed in range(CURVE_TOP + 1):
        out.append(car.accel_at(float(speed), samples) if speed <= top and samples else 0.0)
    return out


def scores(cars):
    """{folder: score}: the first principal component of the curves, quicker
    cars higher."""
    import numpy as np
    names = [car.key for car in cars]
    data = np.array([curve_of(car) for car in cars], dtype=float)
    centred = data - data.mean(axis=0)
    _u, singular, vt = np.linalg.svd(centred, full_matrices=False)
    direction = vt[0]
    score = centred @ direction
    # Turned so that more acceleration and speed is more score.
    if np.corrcoef(score, data.sum(axis=1))[0, 1] < 0:
        score = -score
    share = float(singular[0] ** 2 / (singular ** 2).sum())
    return dict(zip(names, (float(s) for s in score))), share


def spread_of(values):
    mean = sum(values) / len(values)
    return sum((v - mean) ** 2 for v in values)


def cut(values, groups, smallest):
    """The cut of the sorted `values` into `groups` runs of at least `smallest`
    that has the least spread inside the runs, and sizes not far from equal
    (BALANCE of the cost): the sizes, low to high.  Exact (dynamic programming
    over the cut places).  A few extreme cars (a 525 km/h one) would otherwise
    make a class of their own; the spread is taken with the scores held to
    the middle of the field (CLIP), so that they are only the top of it."""
    n = len(values)
    low, high = values[int(n * CLIP)], values[min(n - 1, int(n * (1.0 - CLIP)))]
    values = [min(max(v, low), high) for v in values]
    if n < groups * smallest:
        raise SystemExit("%d cars cannot be cut into %d groups of at least %d" % (n, groups, smallest))
    prefix = [0.0]
    square = [0.0]
    for v in values:
        prefix.append(prefix[-1] + v)
        square.append(square[-1] + v * v)

    whole = max(spread_of(values), 1e-9)
    even = n / groups

    def spread(i, j):   # cars i..j-1: the spread inside, and how far from an even share
        count = j - i
        total = prefix[j] - prefix[i]
        inside = (square[j] - square[i]) - total * total / count
        return inside / whole + BALANCE * ((count - even) / n) ** 2 * groups

    inf = float("inf")
    best = [[inf] * (n + 1) for _ in range(groups + 1)]
    back = [[0] * (n + 1) for _ in range(groups + 1)]
    best[0][0] = 0.0
    for g in range(1, groups + 1):
        for j in range(g * smallest, n - (groups - g) * smallest + 1):
            for i in range((g - 1) * smallest, j - smallest + 1):
                if best[g - 1][i] == inf:
                    continue
                cost = best[g - 1][i] + spread(i, j)
                if cost < best[g][j]:
                    best[g][j], back[g][j] = cost, i
    sizes = []
    j = n
    for g in range(groups, 0, -1):
        i = back[g][j]
        sizes.append(j - i)
        j = i
    return sizes[::-1]


def classify(cars, smallest=MIN_CARS):
    """({folder: sub-class}, {folder: score}, the share of the curves' spread
    the score holds) for the cars that are in a class A, B or C."""
    score, share = scores(cars)
    result = {}
    for letter, names in SUBCLASSES.items():
        members = [car for car in cars if car_perf.CLASSES.get(car_perf.class_of(car)) == letter]
        members.sort(key=lambda car: score[car.key])
        if not members:
            continue
        groups = len(names) if len(members) >= len(names) * smallest else max(1, len(members) // smallest)
        sizes = cut([score[car.key] for car in members], groups, smallest)
        at = 0
        for name, size in zip(names, sizes):
            for car in members[at:at + size]:
                result[car.key] = name
            at += size
    return result, score, share


def read(path):
    """{folder: sub-class} out of subclasses.txt, {} where there is none."""
    out = {}
    try:
        lines = Path(path).read_text().splitlines()
    except OSError:
        return out
    for line in lines:
        line = line.split("#")[0].split()
        if len(line) == 2:
            out[line[0]] = line[1]
    return out


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", nargs="?", choices=["list", "show"], default="list")
    parser.add_argument("car", nargs="?")
    parser.add_argument("--write", action="store_true", help="write gamedata/subclasses.txt")
    parser.add_argument("--min", type=int, default=MIN_CARS, help="the fewest cars in a sub-class (4)")
    parser.add_argument("--root", default=None, help="the carmodel folder")
    args = parser.parse_args(argv)
    root = Path(args.root) if args.root else car_perf.CARMODEL
    cars = [c for c in car_perf.all_cars(root) if car_perf.class_of(c) in (0, 1, 2)]
    if not cars:
        raise SystemExit("no cars under %s" % root)
    result, score, share = classify(cars, args.min)
    if args.command == "show":
        if not args.car:
            raise SystemExit("show which car?")
        car = car_perf.find_car(args.car, root)
        print("%s  class %s  sub-class %s  score %+.2f" % (car.key, car_perf.CLASSES.get(car_perf.class_of(car)),
                                                         result.get(car.key, "-"), score.get(car.key, 0.0)))
        return 0
    print("score: the first principal component of the acceleration curves, %.0f%% of their spread" % (share * 100))
    for letter, names in SUBCLASSES.items():
        for name in reversed(names):
            members = sorted((c for c in cars if result.get(c.key) == name), key=lambda c: -score[c.key])
            if not members:
                continue
            quick = metrics_line(members[0]), metrics_line(members[-1])
            print("\n%-3s %2d cars   score %+.2f .. %+.2f" % (name, len(members), score[members[0].key],
                                                           score[members[-1].key]))
            print("    quickest %s\n    slowest  %s" % quick)
            print("    " + " ".join(c.key for c in members))
    if args.write:
        path = Path(root).parent / FILE
        lines = ["# Written by tools/car_classes.py: a car and its sub-class (A: A AA AAA, B: B BB, C: C CC).",
                 "# A car not here is just its class's base letter."]
        lines += ["%s %s" % (key, result[key]) for key in sorted(result)]
        path.write_text("\n".join(lines) + "\n")
        print("\nwritten: %s (%d cars)" % (path, len(result)))
    return 0


def metrics_line(car):
    m = car_perf.metrics(car)
    t100 = "%.1f s" % m["t100"] if m["t100"] else "-"
    return "%-5s 0-100 %-7s top %3.0f km/h" % (car.key, t100, m["top"])


if __name__ == "__main__":
    sys.exit(main())
