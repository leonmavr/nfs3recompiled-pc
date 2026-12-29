# NFS III: Hot Pursuit — Recompiled

Need for Speed III: Hot Pursuit (1998) running natively on a modern desktop.

Not an emulator: the original Windows executable is statically recompiled into
portable C++ (built on [motor-dev/nfs-recompiled](https://github.com/motor-dev/nfs-recompiled)),
and its Windows, DirectX and Glide calls are reimplemented on SDL3 and OpenGL.
Much of the game is decompiled into readable native code, and the port adds
graphics, HUD, gameplay and modding work on top — every switch is in
`nfs3hp.ini`, so the original look and behaviour are always one line away.

<img src="screenshots/title.jpg" alt="the title screen" width="49%">
<img src="screenshots/race-widescreen.jpg" alt="a widescreen race" width="49%">

## Features

- **Picture**: any resolution and widescreen, full-colour textures, sharper
  filtering, anti-aliasing (FXAA/SMAA), glow, colour grade, ambient occlusion,
  shadows of cars and trackside objects, longer and projected headlights,
  texture packs (asphalt, grass, rock, snow, buildings…).
- **World**: 3D trees, palms, forests, hedges, fences and guardrails in place
  of the flat cards, animated objects (Hometown's cows), objects you can knock
  down, wet roads with reflections, rain and snow on the lens, lightning,
  leaves and dust on the wind, tyre smoke, sparks, exhaust flames, tyre marks.
- **HUD**: a see-through rotating minimap that glows at night, the nearest
  opponent's place and distance with markers over the cars on screen, a radio
  that plays your own MP3s, nitro and slipstream gauges.
- **Gameplay**: nitro, slipstreaming, near misses, cops with EMP and backup,
  smarter and tunable opponents (each with a character), a full grid with
  traffic, car sub-classes (AAA…C), crashes you feel.
- **Career** (One Player… > Career): four chapters, 34 events chosen from
  tiles, tests and four bosses, a story in comic pages, cars to unlock, buy,
  sell and tune, and a police side to it ([CAREER.md](CAREER.md)).
- **Cars and tracks**: add-on cars past the original fifty, live performance
  stats on the car and tuning screens, High Stakes tracks ported, add-on
  tracks, and custom tracks built from a JSON spec.
- **Network races** over TCP/IP, also against a PC running the Modern Patch.

## Getting started

### 1. Download

```bash
git clone https://github.com/leonmavr/nfs3recompiled-pc.git
cd nfs3recompiled-pc
```

### 2. Game data

The game's data is Electronic Arts' and is **not** in this repository. Get it
one of two ways:

- **From your own disc**: copy its `FEDATA` and `GAMEDATA` folders to the repo
  root as `fedata/` and `gamedata/`, then unpack the cars:
  `python3 tools/extract_viv.py gamedata fedata`
- **From a packed copy of an installed game** (yours, with its added cars,
  tracks and texture pack — see *Packing the game data* below):

  ```bash
  tools/game_assets.sh install /path/to/nfs3-assets.tar.zst
  # or straight from a Google Drive share link, with its checksum:
  tools/game_assets.sh install "<archive link>" --sha256 "<checksum link>"
  ```

  This unpacks the data, sets up `build/game` and checks every file. Your own
  music goes in `USER/MUSIC/` (MP3s).

### 3. Build and run (Linux)

```bash
sudo apt install build-essential cmake ninja-build libsdl3-dev libgl-dev zstd
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j"$(nproc)"
./build/nfs3hp build/game
```

`build/game` holds the executables from `nfs3hp/`, `install.win` and links to
`fedata/`, `gamedata/` and `USER/` (`game_assets.sh install` makes it; by hand,
see [TECHNICAL.md](TECHNICAL.md#desktop-linux)). Windows: see *Desktop
(Windows)* in TECHNICAL.md.

Settings live in `build/game/nfs3hp.ini`, written on the first run with every
switch and its default — uncomment a line to change it.
`tools/game_assets.sh check` tells what is missing if the game will not start.

### Notes while you drive (debug builds)

To add notes on a track from inside a race, build with the debug tools (still
fully optimised; a `Debug` build always has them, a plain `Release` never):

```bash
cmake -B build -DNFS_DEBUG_TOOLS=ON
cmake --build build -j"$(nproc)"
```

Press the backtick (`` ` ``) while driving: the race stops with no pause menu
and a bar opens at the bottom to type in. Press it again to save and drive on.
The track, the nearest node, the car's position and orientation (against the
track's direction, its slope and lean) and the text are added to
`nfs3_feedback.log` in this folder; `NFS_FEEDBACK_LOG=/path/to/file` picks
another file. `tools/feedback_notes.py` lists the notes not dealt with yet.
`-DNFS_DEBUG_TOOLS=OFF` takes the tools out again.

### Packing the game data

After adding or tuning cars, adding tracks or rebuilding the texture pack,
pack the data again from the repo you play from, and replace your private
copy (for example a new version of the same Drive file, so its link stays):

```bash
tools/game_assets.sh pack --with-music --with-settings nfs3-assets.tar.zst
sha256sum nfs3-assets.tar.zst > nfs3-assets.tar.zst.sha256
tools/game_assets.sh check      # lists files changed since the last pack
```

Keep the archive private: it is the game's data.

## Tools

All in `tools/`, Python 3 unless named `.sh`. Each one's header says how to use
it; TECHNICAL.md has the details.

**Cars**

| Tool | What for |
|---|---|
| `car_perf.py` | Show, compare and tune a car's performance (`carp.txt` inside `car.viv`): `show CAR`, `compare A B`, `set CAR "final gear=4.1"`, `edit` (a window), `derive` (rebuild the AI's acceleration tables) |
| `import_car.py` / `import_tmp_cars.sh` | Add downloaded cars (zip, `.viv`, folder) without touching the others; the `.sh` installs everything in `tmp_cars/` and refreshes the classes and stats |
| `car_stats.py --write` | The car screens' Acceleration / Top Speed / Handling bars (`gamedata/carstats.txt`) |
| `car_classes.py --write` | Sort the cars into sub-classes AAA…C (`gamedata/subclasses.txt`) |
| `engine_sound.py` | Engine sound editor, in the browser: sliders and a preset for every car, played as the game plays them; `install CAR` puts a sound in the game, `restore CAR` takes it out, `render CAR` writes WAVs of every state and speed |
| `car_model.py`, `car_exhausts.py` | Look at or swap a car's model; mark its exhausts for the flames |
| `detail_corv.py` | Make the Corvette's detailed model and its 2048 texture from the game's own |
| `detail_cout.py` | The same for the Countach |
| `detail_diab.py` | The same for the Diablo SV |
| `detail_dcdy.py` | The same for the Charger Daytona |
| `detail_dvgr.py` | The same for the Viper GTS-R Concept |
| `detail_lrgt.py` | The Murcielago R-GT: new paint and wheels, its own body |
| `detail_scig.py` | The Scighera: side vents cut open and new wheels, its own body |
| `detail_lgt1.py` | The Elise GT1: a new body from a reference model, fitted to the game's car |
| `detail_rx7r.py` | The RX-7 Bathurst: a new body from a reference model, lamps under see-through covers |
| `detail_a90q.py`, `add_a90q.py` | The Audi 90 quattro IMSA GTO: its body from a reference model; the car made of it, with its figures |
| `make_mac2.py` | Makes the Mustang Mach-2, an added car of our own, from code |
| `car_report.py` | Report sheets (PNG + CSV) comparing every car |

**Tracks**

| Tool | What for |
|---|---|
| `build_track.py` | Build a custom track from a JSON spec (`tools/tracks/alpine_circuit.json`) into a track slot |
| `build_canyon_track.py` | Build a snowy canyon track (Raceway #2, `tools/tracks/raceway_2.json`) from a drawn route, its visible blocks worked out from what the road really sees |
| `make_canyon_textures.py` | Raceway #2's rock, ice, snow borders, snowy road, lakes and boards, from CC0 photographs (run by `build_canyon_track.py`) |
| `build_desert_track.py` | Build the desert track (Raceway #3, `tools/tracks/raceway_3.json`): two jumps over a canyon, split tunnels, an arched bridge, streams over the road |
| `build_mexican_track.py` | Build the red desert track (Raceway #4, `tools/tracks/raceway_4.json`): a spiral with bridges, a lake, a village, two jumps |
| `make_desert_textures.py` | Raceway #3's rock, sand, sanded road and signs, from CC0 photographs (run by `build_desert_track.py`) |
| `desert_backdrop.py`, `desert_props.py`, `track_model.py` | Raceway #3's far valleys and tall rock, and its rock arch, ghost town, ruins, torches and skulls (run by `build_desert_track.py`; `track_model.py` writes their models) |
| `make_pines.py`, `make_arch_bridge.py` | Raceway #3's three pines and its bridge's span, models and cards (`model_mesh.py` writes them) |
| `make_snow_lodges.py` | Glacier Village's houses: CC0 timber-frame houses put under snow with their windows lit (Blender) |
| `height_map.cpp` | A track's sculpted height map with iso-height lines, from its files (`src/nfs3hp/native_height_map.cpp`, a draft) |
| `track_map.py` | A track's coloured map from above: land, road, water, houses, node numbers (`track_map.cpp` draws it). `just track-map trk015`; `just track-height trk015` for the height map |
| `edit_track.py` | A live 3D track editor in the browser for those specs |
| `port_track.py` | Port a Need for Speed: High Stakes track (`--list`, `--reset` to undo) |
| `import_track.py` | Add an NFS3 add-on track as a track of its own |
| `place_objects.py` | Place the world's objects (cows, haystacks…) on a top-down map |
| `texture_pack.py` | Make the sharper texture pack (`gamedata/texturepack/`) |

**Art, testing and the rest**

| Tool | What for |
|---|---|
| `game_assets.sh` | Pack, install and check the game data (above) |
| `race_bench.py`, `bench_fps.sh` | A race driven by the game itself, timed: frame rate and pacing |
| `tune_difficulty.py` | Time the opponents against a lap target and tune them to it |
| `make_tree3d.py`, `make_fence3d.py`, `make_forest.py`, … | Generate the 3D trees, fences and objects (Blender) |
| `make_velocity_font.py`, `generate_*.py` | Bake the HUD's fonts and sprite atlases |
| `extract_viv.py`, `export_textures.py` | Unpack a disc's archives; export every texture as PNG |

The `apply_*.py` scripts are the patches applied to the generated code when
the recompilation is made again — see *Regenerating the recompilation*.

## More

- [TECHNICAL.md](TECHNICAL.md) — how everything works, every setting
  (*Environment variables*), building for Windows and Android, adding cars and
  tracks.
- [TODOs.md](TODOs.md) — what is planned next.
- The Android build (`android/`) is kept as a reference.

Need for Speed III: Hot Pursuit is the property of Electronic Arts. This
repository contains no game content.
