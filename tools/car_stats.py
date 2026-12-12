"""Each car's three performance stats for the car screens: acceleration, top
speed and handling, each a share of the best any car has.

    python3 tools/car_stats.py                # show the stats
    python3 tools/car_stats.py --write        # and write gamedata/carstats.txt
    python3 tools/car_stats.py show f355      # one car

The car screens draw them as bars under the turning car (native_car_stats.cpp).
Every figure comes from the car's own carp.txt (tools/car_perf.py) and is
measured the same way for every car, so the stats are objective: a bar full is
the best figure that any installed car has, and an empty bar is 0 (handling:
the worst car's figure, see below).  An outlier
-- a figure past the field's upper fence, Q3 + OUTLIER_FENCE x IQR (Tukey's),
such as a 720 km/h car -- does not set the best: the best is the highest figure
inside the fence, and an outlier's bar is just full.

  acceleration  the area under the car's acceleration curve -- the game's own
                table, acceleration against speed (car_perf.Car.accel_curve)
                -- from 0 to the car's top speed: m/s of speed gained a second,
                summed over every m/s of the car's range.  A car that pulls
                harder, or keeps pulling to a higher speed, has more of it.
  top speed     the car's maximum velocity (carp.txt's field 14), km/h.
  handling      mostly cornering, a little braking.  Cornering is the car's
                mean speed inside CORNERS -- three corners from tight to fast,
                the arc alone, not the braking before it -- in the corner model
                of tools/car_handling.py (grip, downforce, steering lock and
                speed), km/h.  Every car is given the same engine there
                (HANDLING_THRUST, no top speed), so only the handling fields set
                it.  Braking is the brakes' deceleration (carp.txt's field 18),
                m/s2, BRAKE_SHARE of the stat.  Each of the two is put on the
                field's own range -- 0 for the worst car, 1 for the best -- and
                the stat is their weighted sum: an empty handling bar is the
                worst car's handling, not 0 km/h.

The cars counted are the folders right under gamedata/carmodel (the ones the
car screens list); traffic and pursuit bodies under carmodel/traffic are not.
Run it again (--write) after a car is added or its carp.txt changed.

The file, gamedata/carstats.txt: a car a line -- its folder, then its three
shares (0 to 1) in the order above, then the three figures they come from.
Lines from `#` are comments; the best figures are named in them.
"""
import argparse
import statistics
import sys
from pathlib import Path

import car_handling
import car_perf

FILE = "carstats.txt"
ACCEL_STEP = 0.1          # m/s: the acceleration curve is summed in steps this wide
HANDLING_THRUST = 6.0     # m/s2: the one engine every car has in the corner model
HANDLING_VMAX = 200.0     # m/s: and no top speed that could cap a corner
BRAKE_SHARE = 0.15        # the share of the handling stat that is braking; the rest is cornering
# radius (m), angle (degrees), speed before it (km/h): a tight right angle, a wide one, a fast
# sweep.  No hairpin: car_handling's Corner holds no line past 90 degrees, and every car left it.
CORNERS = [(30.0, 90.0, 110.0), (80.0, 90.0, 200.0), (200.0, 60.0, 280.0)]
OUTLIER_FENCE = 1.5      # IQRs over the upper quartile from where a figure is an outlier
STATS = ("acceleration", "top speed", "handling")
UNITS = ("m2/s3", "km/h", "km/h")
BRAKE_FIELD = 18          # carp.txt: the brakes' deceleration, m/s2


class _SameEngine(car_handling.Params):
    """A car's handling fields, with the engine every car is given here."""

    def thrust(self, v):
        return HANDLING_THRUST


def acceleration(car):
    """The area under the acceleration curve, 0 to the top speed."""
    curve = car.accel_curve()
    if not curve:
        return 0.0
    steps = int(car.vmax / ACCEL_STEP)
    return sum(max(car.accel_at(i * ACCEL_STEP, curve), 0.0) for i in range(steps)) * ACCEL_STEP


def top_speed(car):
    return car.vmax * 3.6


def handling(car):
    """The mean speed inside each corner's arc, km/h, averaged over CORNERS."""
    params = _SameEngine(car)
    params.vmax = HANDLING_VMAX
    speeds = []
    for radius, angle, entry in CORNERS:
        corner = car_handling.Corner(radius, angle)
        samples, _ = car_handling.simulate(params, entry, radius, angle)
        inside = [s[3] for s in samples if s[2] >= 0.0 and corner.state(s[1], s[2])[3] <= 0.0]
        if inside:
            speeds.append(statistics.mean(inside) * 3.6)
    return statistics.mean(speeds) if speeds else 0.0


def racer_folders():
    return [f for f in car_perf.car_folders() if "/" not in f]


def measure():
    """[(folder, (acceleration, top speed, cornering), braking)] for every car that reads."""
    rows = []
    for folder in racer_folders():
        try:
            car = car_perf.Car(car_perf.CARMODEL / folder)
            rows.append((folder.lower(), (acceleration(car), top_speed(car), handling(car)),
                         car.carp.number(BRAKE_FIELD)))
        except Exception as error:   # a car whose carp.txt does not read has no stats
            print("%s: no stats (%s)" % (folder, error), file=sys.stderr)
    return rows


def best_inside_fence(values):
    """The highest of `values` not past the upper fence (Q3 + OUTLIER_FENCE x IQR)."""
    if len(values) < 4:
        return max(values, default=0.0)
    q1, _, q3 = statistics.quantiles(values, n=4)
    fence = q3 + OUTLIER_FENCE * (q3 - q1)
    return max(v for v in values if v <= fence)


def worst_inside_fence(values):
    """The lowest of `values` not past the lower fence (Q1 - OUTLIER_FENCE x IQR)."""
    if len(values) < 4:
        return min(values, default=0.0)
    q1, _, q3 = statistics.quantiles(values, n=4)
    fence = q1 - OUTLIER_FENCE * (q3 - q1)
    return min(v for v in values if v >= fence)


def on_range(value, low, high):
    """0 at `low`, 1 at `high`, held to 0..1."""
    return min(max((value - low) / (high - low), 0.0), 1.0) if high > low else 1.0


def shares(rows):
    """[(folder, shares, figures)] and the best figures.  Acceleration and top
    speed: the figure over the best inside the fence, an outlier's held to 1.
    Handling: cornering and braking each put on the field's range (worst to
    best inside the fences), weighted by BRAKE_SHARE."""
    best = [best_inside_fence([figures[k] for _, figures, _ in rows]) for k in range(len(STATS))]
    corners = [figures[2] for _, figures, _ in rows]
    brakes = [braking for _, _, braking in rows]
    corner_low, brake_low, brake_high = worst_inside_fence(corners), worst_inside_fence(brakes), best_inside_fence(brakes)
    out = []
    for folder, figures, braking in rows:
        handling_share = ((1.0 - BRAKE_SHARE) * on_range(figures[2], corner_low, best[2])
                          + BRAKE_SHARE * on_range(braking, brake_low, brake_high))
        share = (min(figures[0] / best[0], 1.0) if best[0] > 0 else 0.0,
                 min(figures[1] / best[1], 1.0) if best[1] > 0 else 0.0,
                 handling_share)
        out.append((folder, share, figures))
    print("handling: cornering %.1f .. %.1f km/h, braking %.1f .. %.1f m/s2 (%.0f%% of it)"
          % (corner_low, best[2], brake_low, brake_high, BRAKE_SHARE * 100.0))
    return out, best


def show(table, best, only=None):
    print("%-8s %14s %14s %14s" % ("car", *STATS))
    for folder, share, figures in sorted(table, key=lambda row: -sum(row[1])):
        if only and folder != only.lower():
            continue
        print("%-8s " % folder + " ".join("%5.0f%% %7.1f" % (s * 100.0, f) for s, f in zip(share, figures)))
    print("best (outliers aside): " + ", ".join("%s %.1f %s" % (s, b, u) for s, b, u in zip(STATS, best, UNITS)))


def write(table, best):
    path = car_perf.CARMODEL.parent / FILE
    lines = ["# written by tools/car_stats.py: folder, acceleration, top speed, handling (shares of the best),",
             "# then the figures: m2/s3, km/h, km/h (handling: the cornering speed).  The best, outliers aside: " +
             ", ".join("%s %.1f %s" % (s, b, u) for s, b, u in zip(STATS, best, UNITS))]
    for folder, share, figures in table:
        lines.append("%s %.4f %.4f %.4f %.1f %.1f %.1f" % ((folder,) + share + figures))
    path.write_text("\n".join(lines) + "\n")
    print("%s: %d cars" % (path, len(table)))


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", nargs="?", choices=["show"], help="show one car")
    parser.add_argument("car", nargs="?")
    parser.add_argument("--write", action="store_true", help="write gamedata/" + FILE)
    args = parser.parse_args()
    table, best = shares(measure())
    show(table, best, args.car if args.command == "show" else None)
    if args.write:
        write(table, best)


if __name__ == "__main__":
    main()
