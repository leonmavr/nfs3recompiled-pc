# The career

**One Player… > Career**, in the list of race types. Four chapters, each with five events, a test and a boss.
Complete three of the five events to open the test; pass the test to meet the boss.

## How it plays

| | |
|---|---|
| Money at the start | $30,000 |
| Complete an event | First three with a full grid; a win in a drag, one against one, or the police events |
| 2 events completed | The chapter's second cars open in the shop |
| 3 events completed | The chapter's test opens, then the boss (two races, one against one, both to be won) |
| 5 events completed | A car as a bonus |
| Race again | 60% of the prize |
| Entry fee | 12% of the first prize; none for tests and bosses. Without the money you race free, and are paid only if you complete the event |
| Sell a car | 60% of what you paid for it and its upgrades |

There is no damage to your car and nothing to repair. Only in Ray's test do the rivals have
health bars. The locks exist in the career alone: every other race has every car.

**Restart and quit.** Restart is free in every race. If you quit, you lose the entry fee; a test or a boss
race that you leave is lost. A game closed in a race counts as leaving it.

### Races

| Type | Rule |
|---|---|
| `circuit` | Laps, first three |
| `sprint` | From a point to a point, first three |
| `checkpoint` | Gates; each adds time |
| `lastcar` | At each gate the last car goes out; the last three are paid |
| `drag` | 400 m, one against one, manual gears; shift when the needle is green, steer for the next lane |
| `pursuit` | Hot Pursuit: finish and do not get arrested. The cops chase from the go, and the first stop is the arrest |
| `cop` | Hot Pursuit in the police Corvette: stop three racers (any of them, each stop counts) (only if you sent the recording) |
| `line`, `band`, `look`, `wreck` | The tests, below |
| `duel` | One against one; never in the boss's own model |
| `escape` | The last run, from Boyd: a time limit, Pursuit Diablos |

### Suspicion

The bar fills in a test and is empty again after every race. When it is full they know you: the car you
drive goes to Grizzly's yard with its upgrades. Pay 25% of its price in the garage, or win
*Get It Back*. You get a basic car (Pontiac Le Mans) with it, which every race lets in.

- **Danny** (`line`): your old racing line is red in some bends. Time on it fills the bar.
- **Rita** (`band`): a lap within 1.5 s of your old lap time fills it.
- **Grizzly** (`look`): not a race. Hold Left to keep your eyes off the Diablo.
- **Ray** (`wreck`): wreck three rivals, and win.

### Upgrades

| | Levels | Price, share of the car's | In the car's file |
|---|---|---|---|
| Acceleration | 3 | 6, 10, 14% | the whole torque curve up 6, 12, 20% |
| Top speed | 3 | 4, 7, 9% | top speed up 3, 6, 10%, more torque near the redline, a longer last gear |
| Handling | 3 | 3, 5, 7% | grip up 4, 8, 13%, brakes and steering with it |
| Nitro | 1 | $5,000 C, $10,000 CC, $17,000 B, $25,000 BB, $40,000 A, $60,000 AA, $80,000 AAA | nothing: one bottle for this car, full at the start of each race. Without it the car has no nitro in the career |
| EMP shield | up to 9 | $500 C, $800 CC, $1,500 B, $2,000 BB, $4,000 A, $7,000 AA, $10,000 AAA, each | nothing: E (Controls > EMP shield) in a pursuit uses one; it ends the EMP on you and stops all others for 15 s |
| Gearbox | 1 | 10% | the final drive and each gear can be set, whenever you want |

The upgrades go into a copy of the car's `car.viv` made for the race (`career/car.viv` beside
`nfs3hp.ini`) and removed after it. The game's files stay as they are, and so do its records:
career races keep theirs in `career/records.dat`.

## The files

All of it is text in `assets/career`, read when the game starts. A mistake is named in the log
(`[CAREER] not available: ...`) and the career is then left out.

| File | What |
|---|---|
| `cars.txt` | folder, name, class, price, use, three stats, s for 400 m |
| `events.txt` | the tracks and the events |
| `story.txt` | the chapters and the pages |
| `art/` | the pictures ([its list](assets/career/art/README.md)); a placeholder is drawn for a missing one |

`cars.txt` and `events.txt` are written by `tools/career_data.py --write`, which works out prices
from the cars' files, picks the stretch of road for each event and sets the time limits. Change
that file for a change that is to last; `--check` tests the files as they stand.

### An event

```
[event c1_sprint]
chapter = 1
type = sprint
title = Woodland Run
track = Country Woods
start = 4020
length = 3000
laps = 0
hour = 18
class = CC
rivals = CC
skill = 0.25
prize = 7200
fee = 860
```

| Key | |
|---|---|
| `track` | a `[track NAME]` of the same file |
| `start`, `length` | metres along the road, the way the track is numbered |
| `laps` | 0: from a point to a point; else a circuit from the start line |
| `hour`, `wet`, `backward`, `mirror`, `traffic` | the conditions; the last four are 1 or left out |
| `class` | the best class let in |
| `rivals`, `opponents`, `skill` | their class, how many (7), how good (0 to 1) |
| `rival`, `driver`, `archetype` | a boss: his car's folder, name, way of driving (`native_ai_brain.cpp`) |
| `police`, `arrests` | cops in it; arrests to make |
| `limit`, `gates`, `band`, `wrecks` | s; how many gates; the lap time to stay away from, s; rivals to wreck |
| `splits` | a checkpoint's s for each gate; together they are `limit` |
| `prize`, `fee`, `prize_car` | |
| `if`, `replaces` | a decision it needs (`!sent`: without it); the event whose tile it takes |

### Another track

1. Put the track in the game as any imported one (`gamedata/tracks/trkNNN` with its `track.ini`).
2. Add a line to `TRACKS` in `tools/career_data.py`, and events that name it to `EVENTS`.
3. Run `python3 tools/career_data.py --write`, then `tools/career_checks/run.sh`.

### A page of the story

```
[slide danny_after]
when = won:c1_boss2
art = danny_beaten.png
speaker = Danny Reyes
text = "..."
choice = Keep him as a friend | danny_friend
choice = Take his money | danny_paid | 8000
```

`when` is `begin`, `open:EVENT` or `won:EVENT`; `if` takes flags as an event's does. A choice is
its text, the flag it sets, money, suspicion.

## The save

`career.sav` beside `nfs3hp.ini`, text with a checksum, written whole after every step; the one
before it is `career.sav.old`. A damaged one is kept as `career.sav.bad`; that, an empty or a missing one, and the old one is read.

## The code

| | |
|---|---|
| `career_core.cpp` | the rules, data and save; knows nothing of the game's memory |
| `career_tune.cpp` | a car's file with its upgrades |
| `native_career_race.cpp` | the races: set up, watched each step, ended; their HUD |
| `native_career_menu.cpp` | the screens |
| `tools/career_checks/` | the rules, the save and every car's tuning, tested without the game |

To see everything: `NFS_CAREER_UNLOCK=1` opens all four chapters, every event and every car, with
$5,000,000, in a save of its own (`career-open.sav`).

For tests: `NFS_CAREER=0` takes the career away; `NFS_CAREER_SAVE=FILE` uses another save;
`NFS_CAREER_OPEN=shop`, `garage:FOLDER`, `detail:EVENT` or `race:EVENT,EVENT` goes straight there;
`NFS_CAREER_DRIVE=1` has the car drive itself; `NFS_DRAW_EVERY=2500` draws a frame every 2.5 s
only, for a machine with no GPU.
