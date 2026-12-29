# TODOs

Features to implement in the future. Generally try to implement them with
low-cost solutions. We want the game to be playable on low-end CPUs too.

## UI and HUD
- [ ] A less invasive minimap (2026-12-20):
  - Mostly transparent, and more transparent toward its edges: the panel and the
    grid behind the road fade out to the sides. The grey road line stays opaque.
  - Background grid begins from 10% transparency to 95% on edges.
  - Remove the metallic frame pieces on the corners.
  - Keep it movable and scalable with the HUD options and the HUD positions in
    the menu, as now.
  - Road line, nor opponents fade - they're all only 10% transparent no matter
    where.
  - Done (2026-12-20), to be tested: `native_minimap.cpp` (`Fade`, `fadedRect`,
    `fadedLine`, `kMarkAlpha`), TECHNICAL.md "The minimap". The game's own
    metal frame and navy fill round the map's HUD element are hidden too
    (`minimapHidesPanel`, `hudPanelNative` in `native_render.cpp`). 
- [ ] Remove the opponent list (`native_standings.cpp`). In its place, one line
  for the nearest opponent (2026-12-20):
  - At the bottom right of the screen: the opponent's position (1st, 2nd,
    3rd, ...), then the car or the name, then the distance - but ONLY one
    opponent. If first, the opponent behind (2nd). Else, the opponent in front.
    Show it like : <player position>th/<total cars> <prism pointer but bigger,
    same color as opponent> <Opponent name/car - car shortened like we shorten
    already in list> - <distance in units, based on imperial/metric in options>
  - The line pulses. At each pulse it changes between the opponent's name and
    car.
  - White by day, glowing green by night (not the opponent's colour).
  - In the NFS Velocity font, the font of the AIR TIME, SLIPSTREAMING, etc.
    labels, baked into a glyph atlas by a tool and drawn in the HUD pass. The
    markers over the opponents use the same atlas.
  - Done (2026-12-20), to be tested: `native_standings.cpp` (the line),
    `assets/fonts/` + `tools/make_velocity_font.py` + `native_velocity_font.cpp`
    (the font), TECHNICAL.md "The nearest opponent and the opponents' markers".
    Units follow the speedometer setting (Kph: metres/km; Mph: feet/miles).
- [ ] Markers over opponents on the screen (2026-12-20): a small pyramid that
  points down above each opponent that is visible on the screen, with the
  position, the car or the name, and the distance. It pulses and changes
  between name and car at each pulse, as the nearest-opponent line does. Same
  font and colours as that line. No marker for an opponent that is not visible
  on the screen.
  - Done (2026-12-20), to be tested: `markOpponents` (`native_particles.cpp`)
    projects a point over each racer; `drawMarkers` (`native_standings.cpp`).
    Up to 400 m away, smaller with distance.
  - Leo (2026-12-20): the markers show the place only ("2ND"); the line follows
    the HUD positions (the table's element, as the old list did); the table's
    metal frame and fill are hidden. To be tested.
- [x] Replace the 3,2,1,GO spinning text when race is beginning with a move race-relaced UI,
  such as a LED panel with circular lamps lighting 3,2,1,GO. You can remove it
  and add a native one, however keep the 3,2,1 voice sound and the cadence at
  3,2,1.
  - Done (2026-12-25), to be tested: `native_countdown.cpp`, `led_panel.cpp`.
    `NFS_LED_COUNTDOWN=off` brings the game's own back.
- [ ] When race is beginning, instead of directly panning/zooming into player's
  car, camera moves along the opponents car's, reaching player's car and
  adjusting behing it, in the same duration as before.
- [ ] Lap delta on the HUD: +/-0.00 against the best lap at each split, green
  or red, in a panel like the Now Playing one (`drawOverlay`, the HUD's font).
- [ ] Digital speed gauge: implement a segment-LED-like gauge instead of current that glows green
  at night. It gets red near top speed.
- [ ] Photo/screenshot mode: HAve a keybind for it; you already know  how to add
  a keybind in controls, e.g. ] for next song. By default have 'p' for 'Photo
  mode'. During photo mode, keys change; car and environment stay still and keys
  change; arrows rotate camera, p toggles the mode (returns to setting), +-
  change distance (up to a cap), space
  takes a photo, displays a flash effect and sound on screen and saves the pic
  in some default location in game's root folder. In photo mode,  HUD and racing
  overlay is temporarily remove and have simply an overlay on bottom right
  explaining the keys: Arrows: rotate camera (new line) Space: take photo (new
  line) p: return to settings (new line) +/-: change distance.

## Menus and settings
- [ ] Figure out how to add/create menu elements without breaking the visual
  style, make them seamless with the style of the game. Can you find any menu
  assets?
- [ ] Add those added graphics enhancements in graphics menu in game (e.g. as
  toggleable)
  - Done, the first half: every `NFS_*` switch the port reads now lives in
    `nfs3hp.ini` beside the game data, written out on the first run at its
    default and read once before the game starts (`settingsLoad`,
    `native_settings.cpp`). What is left is the menu: `settingsSet` and
    `settingsSave` are there for it to call.
- [ ] Add difficulty slider instead of just normal and agressive (presets in
  slider will still be normal and agressive but we can slide in between to
  adjust opponent AI). You already have some slider asset in volume control.
- [ ] Master difficulty: one `NFS_DIFFICULTY` switch, 0 to 1, that scales the
  opponents' skill parameters together (2026-11-29).
  - The parameters it drives: `NFS_AI_GRIP` (default 2.5), `NFS_AI_RAIN`,
    `NFS_AI_RUBBER`, `NFS_AI_GYRO`, `NFS_AI_DODGE`, `NFS_AI_CARS`,
    `NFS_AI_FAST`, `NFS_AI_BEND`, `NFS_AI_PACE`, `NFS_AI_BEGINNER` and
    `NFS_AI_EXPERT`.
  - Each track gets its own low and high bound for each of them; 0 puts every
    parameter at its track's low bound, 1 at its high bound, in between a
    straight blend (on/off switches like `FAST` flip at a set point).
  - A track with no bounds of its own gets a default range.
  - A parameter set by hand (its own `NFS_` variable) still wins over the
    scaled value.
  - The bounds per track are to come from Leo's own testing; until then only
    the mechanism and the default range are needed.
- [ ] In performance view/head to head comparison of each car, have an
  'Advanced...' option which shows acceleration curve, top speed and 0-100
  acceleration for each car (like car_perf.py tool does but in game's UI).
- [ ] More modern car selection menu: magnifier glass for find with text field
  to filter cars by typing.
- [ ] Be able to select any number of laps (1-99), not just 2,4,8.
- [ ] Instead of day night , be able to select time of day via a slider. The
  time of day modifies sky's color, sun position, etc. Doesn't have to be too
  complicated but just be impact. You already have day and night so you might be
  able to figure it out.

## Graphics

### Lighting
- [ ] Tracks at night are very dark. Needs higher ambient light or some other
  way to consistence keep tracks brighter at night.
  - Implemented (2026-11-19, `NFS_NIGHT_LIGHT`, 0.6; 0/off for none, up to
    2), not yet seen in a race: at night the whole-picture pass lifts the
    darks by a gamma of 1 / (1 + it) -- 0.1 to 0.24, 0.5 to 0.65, white kept
    -- the added part a little cool, before the lamps' halos and glow so they
    are not lifted with it.
- [ ] Cop lights on the world at night: pulsing red and blue pools of light on
  the road and the walls beside each cop car (the light pools of
  `NFS_FLAME_LIGHT`, the headlights' light on objects).
  - Implemented (2026-11-19, `NFS_COP_LIGHTS`, 1; 0/off, up to 3), not yet
    seen in a race: at night every cop within 200 m of the player lays three
    red pools down its left and three blue down its right, and a fainter wash
    of each out and up beside it (verge, wall, fence), flashing red twice then
    blue twice every 0.8 s by the race's clock (`native_particles.cpp`,
    `coplights`). The game's own "bar lit" state is not found yet, so a
    patrolling cop near the player flashes too.
- [ ] Reversing lights: a white glow and a small pool of light behind a car in
  reverse (`NFS_LIGHT_GLOW`, the light pools).
- [ ] Headlight beams seen in rain and haze: a soft additive cone ahead of each
  lit lamp, only when it rains or the air is hazy.
- [ ] Emissive light from environmental models that emit light. Note that this
  is partially implementned by the original game but check if it can improved
  (both performance and look).
- [ ] Sun rays: light shafts from the sun through trees, gaps between
  buildings and under bridges, on top of the existing glare (TECHNICAL.md,
  "Sun glare"). A radial blur towards the sun's place on the screen of what
  is sky there (the depth at the far plane), at quarter size, only while the
  sun is in or near the view, faded by the same occlusion as the glare; by
  day and with no weather.
- [ ] Long tail-light streaks darker at their far end than at the lamp, in any
  weather (2026-11-28).
  - Done, to be tested: the streak at speed keeps its brightness along its
    length and tapers over the last fifth (`u_trailOn`, `thrashrenderer.cpp`).
    The halo part is the world's own trail of glows (`taillightTrail`,
    `native_vertices.cpp`), evened the same way. The player's trail faded over the
    5 m nearest the camera, most of what a chase camera shows: now 1.5 m, with
    the glow size held below 6 m; the speed streak no longer lays over cars.
  - 2026-11-28, again, to be tested: the straight overlapping lines and their
    length (a third of the frame) were the stack of copies; now one short soft
    afterglow (6 glows, 2.5 m at most, exponential falloff) and a short
    horizontal lens streak (`NFS_LIGHT_FLARE`); the screen-space streak is a
    third as long.

### Weather
- [ ] Rain on lens refinements: make particles of rain drops on lens slowly
  slide down to simulate gravity (however keep their shape) - moving by about
  a total of 1/60th of the  screen's height in 1 sec. This can be
  computationally additive (?) (try to make it cheap) therefore make 2/3 of
  current number of rain particles appear on screen to make up for it. Also the
  number of particles on screen should depend on current density of rain - the
  2/3 current number should be the max and at lowest rain density we get 1/2 of
  it.
- [ ] Dirty lens behind other cars: close behind a car on a wet road the lens
  rain gets more drops (`NFS_LENS_RAIN`, `NFS_WHEEL_SPRAY`); on dirt or snow, a
  few specks.
- [ ] Gimmicky but fun: windshield wiper + graphic that wipes off snow/raindrops
  from screen.
- [ ] Lightning in night rain: now and then a flash over the whole picture,
  thunder a second or two later (the exposure pass, the mixer).
  - Done (2026-12-02), to be tested: `NFS_LIGHTNING` (1), `NFS_THUNDER` (1).
    Strikes of one to four strokes every 8 to 24 s at night in the rain; the
    flash in the whole-picture pass; a procedural bolt with branches drawn on
    the sky's pixels only, anchored to a world direction so it stays put as the
    camera turns; thunder from noise 0.8 to 3.6 s later, nearer ones louder
    with a crack, panned to the bolt's side (`native_lightning.cpp`,
    `lightningSky` in `thrashrenderer.cpp`, `addThunder` in `native_mixer.cpp`;
    TECHNICAL.md, "Lightning in night rain"). `NFS_LIGHTNING_TEST` for a strike
    every 3 s in any race.
- [ ] Puddles and aquaplaning: puddles that form on the road after a few
  minutes of rain, at fixed places per track (low spots, the road's edges),
  more reflective than the wet road, a big splash through one, and a short
  loss of grip at speed (aquaplaning) -- for the opponents too. They dry
  after the rain stops.
- [ ] Rain puddles in scattered placed on the road in rainy weather
  (randomlized size and location) - shouldn't have any grip effect, just
  splash more water particles and more dense water particles than normal,
  higher than normal ones (2x higher), depending on speed.
- [ ] Wet roads (`NFS_WET_ROADS`), next: splashes/ripples where rain hits puddles; drier line where cars
  drive; wet look on the cars' paint.
- [ ] Heat haze over the road on desert tracks by day.
- [ ] Height fog: thicker in valleys and low ground than on peaks.
  - Done (2026-11-26), to be tested: `NFS_HEIGHT_FOG` (0.7),
    `NFS_HEIGHT_FOG_SCALE` (50 m), in the world's shader after the haze
    (`u_heightFog`; TECHNICAL.md, "Height fog").

### Particles and sparks
- [ ] Sparks only on the solid parts of 3D fences (2026-12-20). Now, a hit on a
  fence makes sparks at fixed points over the full height of the fence. Most
  fences now have 3D models (`fence` models in `assets/trees/models.txt`,
  `drawModelFence`): horizontal and vertical rails with gaps between them. Make
  the sparks only on the rails and posts at the point of the hit: find the
  solid parts from the fence's model and the collision, and place the sparks
  there when the hit occurs. The sparks themselves stay as now (`NFS_SPARKS`).
  Walls, and fences that have no 3D model, keep the current sparks.
- [ ] Sparks on car-to-car scrapes, not only on walls (`NFS_SPARKS`).
- [ ] A puff of dust or snow where a car lands from a jump, sparks on a hard
  landing (the landing of `NFS_BODY_MOTION`, `NFS_PARTICLES`, `NFS_SPARKS`).
- [ ] Marks of their own on loose ground -- dirt, sand, gravel, mud, grass,
  snow -- where the asphalt's black rubber is not what a tyre would leave.
  - Researched (2026-11-19): a piece keeps no colour. It is one of four `skd`
    pictures, black and alpha only, and two alphas, drawn by `sub_4c6f00`;
    tinting it by the terrain would take a renderer path of its own for those
    batches or four more pictures, and a decal would take ground-mapped quads
    the particle pool cannot draw. But black blended over the ground is the
    ground's own colour, darkened -- so the terrain's hue comes for free and
    one alpha multiplier a surface is all the colour needed.
  - Plan, cheapest first:
    - Dirt, sand and gravel (kind 2; surfaces 8, 9, 13) and mud (kind 4):
      real marks through the same ring and picture, alpha x 0.5 and x 0.7 of
      the asphalt's, a little narrower (x 0.8) -- a turned rut over brown
      ground, a deep one over mud -- with the clods and the dust the wheels
      already throw on top.
    - Grass (kind 1): alpha x 0.3 and a life a third of the asphalt's, a
      flattened dark strip rather than a scar; the blades carry the rest. If
      it still reads as a black line, lay no ring here and leave the digging
      to the blades and a few dark grains of soil.
    - Snow (kind 3): no black ring -- over white it would read as asphalt
      showing through. The frost chips and spray are the digging effect
      already; if a mark is wanted, alpha x 0.1 for a few seconds, which only
      greys the snow. A pale, packed-snow mark cannot be made with the black
      pictures (nothing lightens with them) and would need a blend of its own,
      which is not worth it.
    - Other (kind 5): as dirt, alpha x 0.4.
  - Colour by rpm or gear: no. A black picture has no hue to set, and a rut's
    colour is whichever ground it is cut into; rpm and slip should say how
    much (the alpha already follows the speed and the handbrake) rather than
    what colour. One scale a surface, not one a frame.
  - Sketch: a table in `native_skids.cpp` (kind -> on, alpha scale, width
    scale, life scale) looked up where `skidPedals` and `skidLaid` skip
    `groundUnder(...) != 0` today (`groundAt`, already exported by
    `native_particles.cpp`, gives the kind at a game-laid piece); multiply the
    piece's alpha and cap its life by it. The ring, the fade, the smoke hook
    and the particle side stay as they are -- the wheels already throw the
    right dirt, blades and frost on those grounds. One lookup and one multiply
    a piece; no new draws and no new particles.
  - Tests: Country Woods' dirt, Summit's snow, Atlantica's grass, a mud
    stretch (and `NFS_SURFACE_TEST` for each); a launch, a lock-up and a slide
    at 30 and 100 km/h. Watch the game's lift (`kLift`) so a rut does not
    z-fight the terrain, and that a low alpha still reads at a grazing angle.

### Post-processing and camera
- [ ] Speed FOV kick: the chase view widens a few degrees from 150 km/h to
  300, eased like the camera pull. (A vignette was tried with it and dropped:
  the motion blur alone shows the speed.)
  - Implemented (2026-11-19, `NFS_SPEED_FOV`, 1; 0/off for none, 0.5 weaker,
    up to 3 stronger), not yet seen in a race: `cameraToView` eases a factor
    on the tangents (up to 1.1 at 300 km/h, by the switch), `projectionSet`
    (the top of `sub_4bf260`) widens both half angles of the main view's float
    projection by it. The edge blur is the motion blur already there. To check:
    no popping at the screen's edges (whether culling uses the same angles),
    the mirror untouched, in-car and replay cameras unchanged.
- [ ] SMAA instead of FXAA, with a switch.
  - Done (2026-11-26), to be tested: `NFS_AA` = `smaa` (default; `fxaa` on
    Android), `fxaa` or `off` (`runSmaa`, `thrashrenderer.cpp`; SMAA 2.8 in
    `third_party/smaa`; TECHNICAL.md, "The whole-picture pass").
- [ ] A light sharpening after the anti-aliasing and the upscale.
  - Done (2026-11-26), to be tested: `NFS_SHARPEN` (0.5), CAS in the window's
    blit, race frames only (`renderer.cpp`; TECHNICAL.md, "The whole-picture
    pass").
- [ ] Ambient occlusion (SSAO): soft dark contact areas where things meet --
  corners of buildings, the foot of walls and fences, under and round the cars,
  between a planter and the road -- from the depth buffer, at half size with a
  depth-aware blur, in the world's pass before the haze so the fog still covers
  it far away. Off on the HUD and the sky; a switch and a strength.
  - Done (2026-12-17), to be tested: `NFS_SSAO` (0.6), in the object
    shadows' half-size pass, blurred 4x4 by depth, applied in the composite
    (TECHNICAL.md, "Ambient occlusion").
- [ ] Alpha-to-coverage for the trees and fences (needs multisampling): the
  picture is copied mid-frame three times (the sky for the haze, the wet road's
  reflection, the post passes) and drawn into from seven places, each of which
  a multisampled buffer changes; to do with test runs.
- [ ] Better motion blur: instead of having two triangles to blur things, things
  are blurred based on distance or depth map; objects closer get blurred more.
  Also keep the fact that objects close to edges get longer streaks, that
  effectworks well. Bonus: if possible and computationally cheap, blur streaks
  should follow the motion direction (image change direction).
  - Done (2026-11-28), to be tested: `NFS_BLUR_MODE=depth` (default; `triangles`
    for the old one): no triangles, a streak by depth and by distance from the
    middle, along the camera-motion direction the old one already used
    (TECHNICAL.md, "Motion blur by depth"). Tune with `NFS_MOTION_BLUR`.
- [ ] Instead of projecting a fixed spherical map on car for reflections, obtain
  reflections from environment.

### Scenery and world
- [ ] Raceway #5 near node 938 (9 m left of the road, by the path to the radio
  tower): turning the car there, a grass texture took the upper half of the
  screen (Leo's note of 2026-12-27 19:35:30, 23 km/h, car rx7r; postponed by
  Leo). Not seen again so far: tried at that place in the cockpit and bumper
  views and both outside views, turned 18 to 36 ways, with the later track and
  fog, and another car. Not tried: the RX-7 and the build of that evening.
  - A lead, not proven to be the cause: with the car across the road, its back
    to the hill, the outside view's mirror shows only blue instead of the
    grass, as if its eye were under the hill's models.
- [ ] The scenic backdrops (the mountains, hills and fields round each track)
  are a horizon ring of small pictures (64x64 or 128x128) that turns with the
  camera and never comes nearer: flat, pixelated, a stepped skyline, no
  parallax. Plan (2026-12-18), in this order:
  1. Layered parallax panorama (the easiest, and it keeps the design).
     - For each backdrop strip, a script makes a map of its zones from the
       game's own picture: snow, bare rock, pine forest, grass and fields. Then
       it paints each zone again at 8-16x the resolution with CC0 photographic
       textures (aerial rock, forest canopy, snow, grass). The layout stays the
       same (the same peaks, snow patches and tree zones), but the picture
       becomes sharp and realistic, with a smooth skyline.
     - The same zone map divides the strip into 2-3 depth layers: far peaks
       and snow, middle ridges, and near forested hills. The renderer draws
       each layer as its own ring at a different distance (for example 3 km,
       1.5 km and 700 m) round the track, not round the camera. When you
       drive, the near ridges move against the far peaks: that is the
       parallax. Each far layer also gets more haze (bluer and lighter).
     - Medium work. Everything is pictures and one new draw pass, so the cost
       at run time is very small.
  2. True 3D terrain. A script makes a height mesh from the skyline of each
     layer, with ridges that fall off behind, textured from the same zone map,
     with sun shading, fog and LOD. Real parallax and lighting, but more work,
     more cost at run time, and it agrees less with the original design. For
     the nearest hills only.
  3. (Not recommended.) A parallax shader on the existing strip: cheap, but at
     that distance the effect is too small to see.
- [ ] Texture rework. Inspect the texture assets and rework them so that they
  are of high quality, then bake them in game again. This can include grass,
  buildings, desert, snow, dirt, fences, trees, etc.
- [ ] Texture detail (`NFS_TEXTURE_SHARP`), next: ground seen at a grazing angle is still the GPU's anisotropic
  blur; real detail there needs higher-resolution track textures.
- [ ] Distant terrain patches pale and low in detail beside whole terrain as
  far away (Rocky Pass's cliffs).
  - Done (2026-11-26), to be tested: the tracks' lists of what each block
    draws fix some blocks at their lowest or middle detail (levels 0 and 1,
    ~100 entries over nine tracks) whatever the distance; those are now left to
    the distance like the rest, so all of it at View Distance Full
    (`NFS_BLOCK_DETAIL`, `blockDetailTick`; TECHNICAL.md, "Blocks held at less
    detail").
- [ ] After extracting assets, make 3d models such as cops animating (e.g when
  fined/arrested) or be able to add custom model in whatever format the game
  uses (e.g. girls/crowd before race begins)
- [ ] Water that moves, on every track that has it (TECHNICAL.md, "Water").
  - Done (2026-12-24), to be tested: clear streams with a bed on Hometown, Redrock
    Ridge, Rocky Pass, Country Woods and Lost Canyons; a deep sea on Atlantica and
    Aquatica; the waterfalls of Atlantica, Aquatica and Redrock Ridge, with foam.
    Not measured yet on a real GPU: Atlantica with `NFS_WATER=1` against `0`.
  - Left: the lamps' streaks on it at night.
- [ ] Trees and flags in the wind: billboard trees, palms, bushes, banners and
  flags sway with the track's wind (Hometown's, Rocky Pass's; TECHNICAL.md,
  "Leaves on the wind"): a vertex offset in the world's shader growing towards
  a tree's top, gusting with the wind, none on solid objects.
- [ ] Life by the track: animals and people that react to the cars -- birds
  flying up from the roadside as a car passes at speed (seagulls on Atlantica,
  crows on Country Woods), cows and sheep in the fields that look up and trot
  off, deer by the forest roads, people on Atlantica's and Hometown's
  pavements who step back or turn to watch. Sprites or small models with short
  animations, set off by how near and how fast a car is; never on the road
  itself, and none hit.
- [ ] Real 3D objects in place of the flat ones: the trees, palms, bushes,
  lamp posts and signs drawn as billboards (one or two crossed quads) replaced
  by low-poly 3D models (CC0), drawn by the port where the game's billboard
  is, the same size and place, keeping the game's own collisions and knock-downs
  (TECHNICAL.md, "Trees and lamp posts knocked down", "Objects hit by their
  own walls").
  Trees, palms, cacti, bushes, hedges, forest strips, and fences/guardrails done
  across all nine stock tracks plus Alpine Circuit (`TECHNICAL.md`, "3D trees";
  106 model entries + 2 hidden top cards in `assets/trees/models.txt`, including
  `centre` mode for whole/crossed cards, procedural saguaros & fan-palm rosettes,
  frustum-culled row patches, and UV-locked slope-following `fence` bays). Next:
  lamp posts, signs -- the how-to is in `TECHNICAL.md`.
- [ ] More and moving sky effects. For example  in summit, there are already
  northern lights at night which nicely glow on track. Make them more
  pronounced, higher quality and smoothly and proceduraly slowly move and glow.
  At day time in hometown and rocky pass u can add moving clouds which occlude 
  sun and reduce glare when in front of it.

## Cars: models and customization
- [ ] Less blocky car models: the Corvette, the Countach, the Diablo SV, the Charger Daytona
  and the Viper GTS-R Concept are done; the Murcielago R-GT has new paint and wheels, its body left as it was;
  the Scighera has open side vents and new wheels, the rest left as it was;
  the Elise GT1 and the RX-7 Bathurst have a new body from a reference model
  (`tools/detail_corv.py`, `tools/detail_cout.py`, `tools/detail_diab.py`, `tools/detail_dcdy.py`,
  `tools/detail_dvgr.py`, `tools/detail_lrgt.py`, `tools/detail_scig.py`, `tools/detail_lgt1.py`, `tools/detail_rx7r.py`, `tools/detail_a90q.py`;
  TECHNICAL.md, "The Corvette in detail" and the eight after it);
  the Corvette is the reference for the rest: smoothing and wheels carry
  over, lamps, slots and letters are measured per car.
- [ ] Vinyls on a car with an HD texture: their mask and panel shading are still 256.
- [ ] Car visual customization; vinyls (at least some simple ones, like stripes,
  stars, checkflag flags, tribals)
- [ ] Car visual customization; bodykits and spoiler and side vents, rims etc - these
  also change the performance/weight distribution/traction.
- [ ] Simple vinyls: a Vinyl row near Color on the car screens -- which vinyl
  (central stripe, single or double; racing flag on the sides; skull on the
  hood or the sides; flames...), its colour, and where it goes, from preset
  places. The vinyls are pre-made pictures (alpha). Medium to hard; what is
  known and what is not, as of 2026-11-26:
  - Known: which car a part belongs to and its body pass (`setCarPaint`,
    `u_paintPass` 1); a pixel's place in the view from its 1/w (the
    headlights', the height fog's); the camera's matrix (`view+0x44`,
    `noteSun`) and a car's axes and position (`+0xc0`, `+0x98`) -- so in the
    body pass a pixel's place on the car, in the car's own axes, can be had,
    and its surface's facing from that place's screen derivatives.
  - The way: projected, not painted into the skin. Per batch, the car's
    view-to-car matrix as a uniform; in the body pass the pixel's place on the
    car picks the vinyl's texel by a projection -- from above for a stripe or
    the hood (across and along the car), from the side for the doors -- only
    where the surface faces that way (its derivatives' normal), mixed over
    the paint by the vinyl's alpha, in its colour. Under the reflection pass
    it shines with the car. Preset places as boxes in the car's axes,
    scaled to the car's length and width.
  - Not known yet: each car's size in its own axes (the model's extent --
    from its parts' vertices as they are turned, or from the model's data);
    where its glass is, which a vinyl from above would cross (the windscreen,
    the rear window: kept off by how steep the surface is, or by the
    texture's darkness there -- to try); painting into each car's skin
    instead would need every car's texture layout, by hand.
  - The menu: the recipe is in TECHNICAL.md ("Adding an item to a menu
    screen"), but the menus' list table has no room left after "paint" --
    the vinyl, its colour and its place are three lists, so the table moves
    first (as the car arrays did, car_arrays.h). The colour: a list of a few
    colours rather than the colour wheel. Kept per player in nfs3hp.ini; the
    opponents could draw theirs as their paint is drawn.

## Tracks and track tools
- [ ] Raceway #5: models of people on the pavements outside the shops (the figures in the windows are good; asked for later, 2026-12-26).
- [ ] Raceway #5: a more detailed crane model (asked for later, 2026-12-26).
- [ ] High Stakes-only tracks (Park, UK, GT1-3): the road loads now, the race
  then faults in the collision code because the `.col` is another place's.
  Found and fixed on 2026-11-18, in this order, with `tools/port_track.py` and a
  race driven from the frontend by `NFS_TOUCH_SCRIPT` (which makes this
  testable without a pair of hands):
  - **High Stakes' `SKY.QFS` stops the whole track's setup**, silently: this
    game's horizon loader (`sub_478340`, before `sub_41d960`) sets the load's
    flag `[0x55e88c]` and the road is never read at all -- `[VIEW] 1 blocks`,
    then the frontend faults on the way back.  The port now keeps the game's
    own `sky.fsh` and puts it back if an earlier run left High Stakes' there
    (`--sky` still asks for High Stakes').
  - **The track arena overflows.** `sub_419bc0` returns 0 past the end of the
    3 211 264-byte arena and the read that follows copies into address 0:
    `[FRD] the arena is full: 10920 wanted with 3200428 used of 0x310000`, and
    the game runs a race with no track in it.  High Stakes carries ~10x this
    game's road polygons (Park's medium set alone is 800 a block against Rocky
    Pass's 107), so `port_track.py` now sheds detail until the track fits 85%
    of the arena -- the levels this game never uses (1, 3, 5, 7..10), then the
    high road set (4), then the coarsest (0), then the lanes (6), then the
    scenery.  Park lands at 85% with its medium road and lanes.
  - **Animated objects were written in a layout the loader cannot read**: the
    keyframes have to sit in the length-prefixed block the loader reads
    (`sub_4198e0`), not inline.  One mis-framed object read as 196608 vertices.
    The tool now reads and writes objects in the loader's own order and
    `loader_reads()` walks a ported file exactly as the game will, refusing one
    it would not read whole (all nine retail files read exactly, so the walk is
    known good).
  - **`--borrow` takes the .col from the snapshot**, not from the slot, which
    may already hold a ported track.
  - **The road's positions are the next thing.** Every retail block carries
    exactly eight `posData` records (8 bytes each) and a `start_positions`, and
    `port_track.py` writes 0 for both: HS's block header has a `positions` count
    but its block data has no such array where the reader looks, so the
    converter has nothing to copy.  With a ported road and *nothing else of
    Park's* (`--road-only`) the race still faults in the drawing, in
    `sub_41e6a0` — the function that turns a road polygon's four u16 corner
    indices into pointers into the block's 12-byte vertex records — which is
    what an empty positions array looks like once it is used as one.
- [ ] The `.col` of an HS-only track has to be generated (its vroad block
    is one 36-byte record a slice, in the road vectors' order at 1.3x, so it is
    mechanical; the walls are not).  Until then the port says so and the race
    faults where the road and the borrowed collision meet.
- [ ] Track editor. Tool to copy, edit, add new tracks with custom terrain and
  environemtn too.
- [ ] Create a track editor tool which can: edit/remove track blocks to design
  the road, add textures, objects, etc with live preview.
- [ ] Expand track limit/figure out how to add new tracks.
- [ ] Figure out how to copy and modify an existing track (and its .col map) to
  generate a new one
- [ ] Figure out how a track is made, what its files consist of (partially done)
  and build a tool in python which can design a track, e.g. build a road, the
  texture and objects and sounds around it. 
- [ ] Asset extractor (roads, signposts, lamps including emmission, buildings, etc) and re-injecter. Figure
  out a way to export assets and view/edit them in a tool, or add custom assets
  and place them in locations in games. 3D model (such as for cops etc) extractor.
- [ ]  Make a way to convert 3d models .obj files into game environment ones OR 
  directly proceduraly make models and insert them.

## Opponents and AI
- [ ] Opponents' nitro at three more moments: back on the road after a reset,
  off the line, and after suddenly losing speed -- each only lined up with the
  road and nothing in front, so not into a wall.
  - Done (2026-11-27), to be tested (`boostWhy` in `aiNitro`, `native_ai.cpp`;
    TECHNICAL.md, "Nitro").
- [ ] Opponents: can u investigate if increased opponent skill/AI pull violates
  opponent car performance (torque curve, transmission, acceleration, top speed
  etc.). It shouldn't if that'sthe case. I think top speed is respected.
  - Investigated (2026-11-25), nothing changed yet: opponents are not driven
    through the torque curve or the gears at all -- `aiPull` reads the car's
    own `AI ACC0..7` acceleration table from `carp.txt` (112 floats, one per
    m/s), which already bakes those in. Top speed IS respected: the table
    falls to 0 at the car's own maximum velocity (the Chevrolet's at 77 m/s,
    its maximum 76.4), and scaling a force that is 0 there leaves it 0, so the
    pace multiplier cannot lift the ceiling. Acceleration is NOT: every value
    of the table is times `NFS_AI_PACE` (1.06) times the driver's pull
    (0.98 to 1.05), times `NFS_AI_BEGINNER` (1.23) at Beginner -- up to about
    +4% to +11% on Expert and +28% to +37% at Beginner at every speed, the
    curve's shape and gear dips kept. The aim speed `+0x7b0` is also times
    the driver's corners and half the pace, which only matters in corners
    (the table stops them at the top speed). Making acceleration stock would
    need `aiPull`'s scale dropped to 1, leaving the aim and the drivers'
    behaviour to carry the difficulty.
- [ ] Opponent characters, next: ramming the player and braking styles need the steering/throttle
  code (`sub_4076b0`) decompiled first.
- [ ] Instead of the classical opponents like Mulligan, Wild One, etc, have a
  large number of opponent names and each name has its own AI personality
  (uniform distr of personalities) and in each race we chose randomly one of
  those names to race with.

## Police
- [ ] Roadblock trap for cops: cops can spawn cement roadblocks (you will need
  to design the model for them) that are 200kg heavy, 1m tall, 3m wide, and break upon conctact if
  hit hard enough but: slow down/completely stop car hitting them or derail it,
  according to momentum physics. You will need a key for it and an icon for it
  (they replenish every 15 sec like emp does but no need to aim someone to use
  them). They take 1 sec to settle their spawning (flashing on position, then
  spawning) and spawn behind player in direction perpendicular to player's car,
  e.g. if driving straight along the road, they'll be spawned across road
  instead of along road.
- [ ] Better police AI; based on chased player's style, how far he is, whether
  he is in their vision or not, adjust number of vehicles, strategy (e.g. rush
  to catch up, ram from side, trap from sides like a block, brake/drift in front
  of player to block him, smarter road blocks, spike strip -> not sure if we
  have a spike strip graphic, etc). Also in general, cops should be twice as
  likely to throw spike strips. Road blocks by cops should consist of 2-3 cars,
  not one.
- [ ] Hot Pursuit: cops ahead of the player for a while drop a spike strip
  (the game never deploys them). Not too fast to drop, never right onto a
  car: far enough ahead to be seen and dodged. A cop car waits idle at one
  side of the strip and rejoins the chase if the target misses it or after a
  while. A hit cuts the target's acceleration and top speed for a time, by how
  many tyres went over it (1-4).
- [ ] More persistent cops: currently they just chase you for a relatively short
  amount of time, disappear, rinse and repeat. Each cop car should: chase their target for much
  longer, disappear from maps if it has lost target, wait (cool down) for some
  period (e.g. 10-15 sec) and respawn in a position pretty close to target to
  chaseagain.
- [ ] Should be easier for cops to arrest you; currently I understand that to
  arrent you cops should slow you down to almost being still for some time and be close
  to you at the same time; halve this required duration for arrest/fine
  condition.
  - Looked for (2026-11-19), not found yet: the arrest is in cop code the
    port has not decompiled. Leads: a racer's end state at [0x725278 + ...]
    (1 = arrested, read by sub_48a660 for the results, text 0x14a
    kTextHudArrested); the player's reset bit at [0x79c4ab] goes to
    sub_405220 instead of sub_429100 for a cop. Next: find what writes 1
    there, and the timer before it.
- [ ] More means/more effective stratgies of police to chase you; e.g. at higher heat levels; helicopter
- [ ] Cops' EMP, next: a sound for the shot and the hit.

## Driving and gameplay
- [ ] Nitro and nitro UI. However if you add nitro, opponents also need to know
  how to use it (e.g. to prevent them from staying inside the turn or blast it
  when they see enough straight road ahead, however they need to take crashes
  into account too). Note that if you draw the nitro ui, it should be seamlessly integrated 
  in the HUD; it should be right of the speed
  meter as a vertical  bottle-shaped bar if gauge is selected to be on the top part of screen,
  else as an outer circle around it.
  - The way in (decided 2026-11-23): the gauge gets a movable element of its own
    rather than hanging off the speedometer; the bottle is earned from
    slipstreaming, air time and drifting first; the player has nitro before the
    opponents do.  Six steps, each a commit of its own and each playable on its
    own, in this order -- the resources each needs are named where it uses them.
    - **1. Its state and its push** (S).  `src/nfs3hp/native_nitro.cpp`, ticked
      from `surfaceFrame` (native_surface.cpp:662) beside `slipstream(app, ticks)`
      and on the race's clock, so a pause neither burns nor refills it: each car
      slot's charge 0 to 1, whether it is burning and since when, a key (an ini
      key code like `NFS_NEXT_SONG_KEY`, native_frontend_controls.cpp) and a pad
      button.  The force is the slipstream's own way of moving a car -- a push
      along forward (`car+0xd8`) added to the velocity (`car+0xa4`, `+0xa8`,
      `+0xac`), as `slipstream()` does it (native_surface.cpp:493): a = kPush x
      (1 - v / vBoost), 4 to 6 m/s2 and about a tenth more top speed, so no
      engine, gearbox or drag code is touched and no generated code changes.
      Switches `NFS_NITRO`, `NFS_NITRO_PUSH`, `NFS_NITRO_SECONDS` and
      `NFS_NITRO_TEST` (a bottle that never empties), and a `[NITRO]` trace a
      second.  Balance per car can come from its `carp.txt` -- its maximum
      velocity and its acceleration against speed, which tools/car_perf.py
      already reads.
      - Done (2026-11-23), to be tested: the bottle, the push and the key are in
        (`native_nitro.cpp`, `NFS_NITRO`, `NFS_NITRO_PUSH`, `NFS_NITRO_SECONDS`,
        `NFS_NITRO_KEY`), with left shift as the key it ships with and a Nitro
        row in Controls (`native_frontend_controls.cpp`, now two rows of the
        port's own).  Left shift reached the game as scan code 0 -- the port's
        scan-code table stopped at the hundredth, so no modifier had one
        (`src/lib/window.cpp`, 256 now).  Nothing burns in split screen or while
        the start's countdown shows, and a bottle starts a race full: how it is
        earned back is step 3, and the gauge is step 2.
    - **2. The gauge** (M).  A movable element of its own, so HUD -> Positions
      frames, drags and measures the bottle itself: the replay bar's rectangle,
      element 8 of the 23 a player (elements 1, 3, 6 and 8 are the analog
      speedometer and tachometer, the tutorial icon and the replay bar,
      nfs3hp_main.cpp:624), which draws nothing in a race; the tutorial icon (6)
      and the spike belt indicator (21) are the fallbacks if it ever does.  The
      element's rectangle is written from the layout every race frame as the
      opponents' list writes its own (native_standings.cpp's `writeRect`), and
      the bottle drawn into it as a layer of the overlay (lib/overlay.h): the
      picture, then the fill through an interior mask baked at load the way the
      slipstream's halo is (native_slipstream.cpp), its gradient from the
      overlay's per-vertex colours -- one quad, one colour at the top and another
      at the bottom.  The widescreen path has to be told the element is the
      port's (widescreenHudScale, nfs3hp_main.cpp:597): those elements are
      narrowed on a wide screen, and the editor's frame would drift from the
      bottle drawn.  Art: `assets/nitro/bottle.png`, copied beside the executable
      and bundled in the APK as the slipstream's icon is (CMakeLists.txt,
      android/app/build.gradle).  Furnishing and text, if any, from the minimap's
      code (`panelFurniture`, `minimapSprites`) and the HUD's font
      (native_hud_font.cpp).
      - Partly done (2026-11-23): the bottle is drawn from the player's own SVG
        (`assets/nitro/nos_bottle.svg`, baked by tools/generate_nitro_art.py into
        assets/nitro/nitro-atlas.png -- the silhouette as the liquid's mask, the
        bottle's own art over it), rising bottom-up by `nitroCharge()` with a
        gradient across it from #b8523b to #47e000, as tall as the slipstream's
        icon and to its right (`native_nitro_gauge.cpp`, `NFS_NITRO_UI`).  What
        is left here is its own element, so HUD -> Positions can move it: done
        -- it is element 8's, the replay bar's, with the element's rectangle
        written from the bottle's bounds each frame, and it is not narrowed on a
        wide screen (widescreenHudScale, nfs3hp_main.cpp).  The editor frames
        only elements the game says are shown, so element 8 is always shown
        there (hudEditorShown), the game's replay bar is not drawn in it
        (hudEditorDraws), and the bottle is drawn in the editor while the race
        stands (hudEditorUp) -- all three in nfs3hp_main.cpp, patched by
        tools/apply_hud_editor.py.
    - **3. Earning it back** (M).  Three sources first, each a rate in the ini,
      all of them data the port already computes: the slipstream
      (`slipstreamOf()`, native_surface.cpp:478 -- the strongest, and the one
      that ties nitro to the game's own drafting), air time (`car+0x164`, ticks
      in the air, credited on landing as the crash shake reads it,
      native_crash.cpp:51), and drift (the sideways speed against the car's right
      axis that the tyre smoke already works out, native_particles.cpp:1395,
      with the throttle held).  A small trickle when none of them is happening, so
      an empty bottle never dead-ends.  Later, if it wants more: near misses (a
      car close by without `car+0x170` set, positions at `car+0x98`), and a
      trickle at the car's own top speed (`car+0xb8`).
      - Done (2026-11-23), to be tested: all three are in `native_nitro.cpp` --
        `slipstreamOf` at 8 s of slipstream to a bottle, the smoke's own
        sideways scrub (1.2 to 4.2 m/s, over 6 m/s of speed) at 15 s of drift,
        and `car+0x164` past 8 ticks at 3.5 s off the ground --
        `NFS_NITRO_FILL` scaling all three, and `NFS_NITRO_TRACE` now printing
        `slip`, `sideways`, `air` and what the second earned.  Near misses and
        the top-speed trickle are not in.
    - **4. Immersion** (S to M).  Stronger motion blur while it burns (the
      renderer's `u_blur`, thrashrenderer.cpp:3119, fed through the same
      `setMotion` the speed uses); a brief FOV kick on the press and back over a
      tenth of a second (`s_speedFov`, native_effects.cpp:177); sound -- a whoosh
      as it lights and a hiss while it burns, made by the mixer's own add as the
      wind is (native_mixer.cpp) or played from the game's banks through
      `sub_4182b0` as the port's crash is (native_crash.cpp:211); **exhaust
      flames 2.5 times their size while the key is held** (`throwFlame`'s
      `scale`, native_particles.cpp:850 -- its size and the light it throws both
      take it, the overrun's own pop is 0.5); optionally a light camera kick from
      the crash shake's machinery (cameraToView, native_effects.cpp).
      - Done (2026-11-23), to be tested: the blur takes `(1 + burning)`
        (thrashrenderer.cpp's composite, the burn carried through
        `glide2x::motion` and `setMotion`), `nitroPull` kicks the projection to
        1.3 and eases it to 1.1 (1.3 again on a fresh press) on top of
        `s_speedFov`, and `engineFlames` throws a jet every 0.12 s out of every
        exhaust while it burns (the player's car) -- 2.25 times a flame's length
        and 1.3 times its radius, strung back along the pipe as `throwJet`'s two
        beads. Held a fifth of a second out and a quarter back rather than for a
        frame. Sound is in as a placeholder the port makes from noise, as the
        wind is (`native_mixer.cpp`): a whoosh as it lights, a hiss while it
        burns. The camera kick is still out.
    - **5. The opponents** (M, done 2026-11-24).  They never seek to
      refill: a slow trickle plus whatever slipstreams and jumps they happen to
      get.  When to fire: the aim speed it already holds at `car+0x7b0` against
      its own speed at `car+0x4f4` (the game's aim already carries the corner's
      speed, so the difference is the straight ahead of it), the line it keeps to
      at `car+0x7b8` steady, nothing within a dozen metres ahead (the "held up"
      test, native_ai.cpp:521), not crooked and not in the air.  Who uses it
      early and who saves it is `kDrivers`' business (native_ai.cpp:104).
      - Done: `aiNitro` in `native_ai.cpp` -- a bottle that fills at a steady
        rate (`NFS_NITRO_AI_FILL`, 30 s) and is spent a fifth at a time, at most
        every 6 s, only out of a corner (under 25 m/s and 3/5 of its aim, with
        25 m of straight) or on a straight (70 m of it, under 20 degrees of bend
        -- 11 once it is doing over 35 m/s); never with a car 18 m ahead,
        crooked, in the air, reversing or touching something, and a bend within
        40 m puts it out again.  Nothing until 3 s after the countdown, then a
        slot at a time, so the field does not all light one at once.  The bends
        are the track's own nodes (`bendAhead`).  Their exhausts throw the same
        jets as the player's (`aiNitroBurn`, native_particles.cpp).
        `NFS_NITRO_AI` turns it off; `NFS_AI_TRACE` says each light and put-out.
        Differing per-driver appetites (a bully spending sooner than a cautious
        driver) are not in.
    - **6. Switches, docs and the TODO** (S).  The six switches in the ini's
      defaults (native_settings.cpp), a "Nitro" section in TECHNICAL.md with the
      numbers the port settled on, and this entry ticked with what is left.
- [ ] Think about nitro thrust (high depretion rate, bigger acceleration )vs duration
  (low depletion, smaller acceleration) trade of confugrable via a NFS_ switch.
  Follow up: be able to configure it from a slider in the peformance tuning of
  each car.
- [ ] Better weight distribution consideration in collision: most cars have the
  engine on the front so most of the weight (consider 3/4?) is distributed on the
  front. Some higher-class cars like ferraris and lambos and the A-class jaguar,
  the clk gtr etc have the engine on theback so it's the opposite. Traffic cars
  also have engine on the front. Question: should this only apply to cops? Would
  it cause too much cause on regular players (opponents ramming each other like
  crazy). Maybe we need a NFS_ switch for each?
- [ ] Rack of achievements: collect all kinds of achievements; e.g. reach
  250/300/350 in each car (a long as it's below its top speed), do a lap of less than
  XX:XX  in track Y, end up first after being behind last driver for n seconds,
  n seconds of air time, not caught after XX:XX minutes of total hot pursuit
  gameplay, 1st in track X with car Y, each A-class opponents with C class car
  on normal/aggressive difficulty, not crash with walls/drivers for n seconds
  while going over 100 kph, etc. Each can have a badge and classification. 
  Other achievements you can think of too.
- [ ] More classes as sub-classes. To do this; create more classes which can better group
  together cars with similar performance; apart from existing classes create
  AAA, AA, BB, CC. Then, be able to compete either with each class (e.g. AA) or
  group of AAA classes: 'A class - all' which includes AAA, AA, A, or 'B class -
  all', or 'C class - all' (includes C, CC). The sub-classes with more letters
  corrspond to better peformance. For
  opponent car > class A, AA, AAA, etc, eat sub-class art (banner thing) will
  get the existing art of its super class, e.g. AA will get of A, BB of B, etc.
  For start, we will need a tool which goes through each car's peformance and
  assigns a class on each car based on statistical grouping; constraint: each
  sub-class must have at least 4 cars.  For grouping, you will mainly take the
  entire (including top speed) acceleration curve into account. Then in opponent
  car selection, you will need to additionally hook up in list selections: Class
  AAA, Class AA, Class BB, Class CC.
  - Done (2026-11-28, to be tested): `tools/car_classes.py` -- groups each class's cars by their whole
    acceleration curve (min 4 per sub-class) and writes `gamedata/subclasses.txt` (TECHNICAL.md, "Sub-classes").
  - Done (untested in game): the opponent list is None, "Class A - all" etc. and Class AAA, AA, A, BB, B, CC, C (no single cars), drawing opponents by sub-class, the class art, and the sub-class after a car's name in the lists (TECHNICAL.md, "Sub-classes").

## Music and sound
- [ ] Doppler Effect: Passing rival cars, tunnel walls, and roadside barriers 
creates rapid whooshing sounds that rise and fall in pitch as you fly past them. 
Obviously this effect depends on speed.
- [ ] A smaller first Doppler: the cops' sirens only, pitched by how fast they
  close or open on the player.
- [ ] Blow-off valve / shift crack on an upshift, timed with the exhaust flame
  and pitched like the crash sounds.
- [ ] Voice lines for cops to yell from their vehicle when near (loudness based on distance and
  stero). For this you just need to figure out how to extract cop voice and how
  you'd play it in race - I'll generate the lines with elevenlabs.

## Career mode
- [ ] Add one more game mode other than single player, hot pursuit, etc called
  Career. There we race, unlock cars, earn money, get body damage on car, fix
  car, etc.

## Bugs and crashes
- [ ] BUG: at high FOV, when turning sharply, sometimes parts of the sky are not
  rendered. Instead, they just have a solid color. Maybe this has to do with one
  solid frame at beginning of race (before 3,2,1 go) bug.
  - Done (2026-11-26), to be tested: not the sky but the horizon. Its
    mountains and clouds are a flat strip of 8 segments in front of the camera,
    which reaches only ~50 degrees to one side when it slides to keep up with
    the camera's turning; 16:9 (~53), the speed and the nitro see past it. Now
    bent round the camera, 22.5 degrees a segment, at least 67.5 each side
    (`NFS_HORIZON_WRAP`, `horizonStrip`; TECHNICAL.md, "The horizon wrapped
    round the camera"). The one-colour frame before the countdown is likely
    another thing: a frame with no sky at all.
- [ ] BUG: before race begins, right before counting down 3,2,1 before 3, one
  entire frame gets filled with a single color.
- [ ] Sometimes when i select a car and before starting a race it crashes with:
[CRASH] signal 6 (SIGABRT) at 0x3e800002695
[CRASH] 25 native frames (offsets from the binary):
[CRASH]   ./build/nfs3hp(+0x198fa1) [0x5cea3c128fa1]
[CRASH]   /usr/lib/x86_64-linux-gnu/libc.so.6(+0x45cb0) [0x7f10a0a45cb0]
[CRASH]   /usr/lib/x86_64-linux-gnu/libc.so.6(pthread_kill+0x11c) [0x7f10a0aa616c]
[CRASH]   /usr/lib/x86_64-linux-gnu/libc.so.6(gsignal+0x1e) [0x7f10a0a45b7e]
[CRASH]   /usr/lib/x86_64-linux-gnu/libc.so.6(abort+0x27) [0x7f10a0a288ec]
[CRASH]   /usr/lib/x86_64-linux-gnu/libstdc++.so.6(+0xac275) [0x7f10a0eac275]
[CRASH]   /usr/lib/x86_64-linux-gnu/libstdc++.so.6(+0xc364a) [0x7f10a0ec364a]
[CRASH]   /usr/lib/x86_64-linux-gnu/libstdc++.so.6(_ZSt10unexpectedv+0) [0x7f10a0eabc6c]
[CRASH]   /usr/lib/x86_64-linux-gnu/libstdc++.so.6(+0xc3901) [0x7f10a0ec3901]
[CRASH]   ./build/nfs3hp(+0xb8d47d) [0x5cea3cb1d47d]
[CRASH]   ./build/nfs3hp(+0xb926f5) [0x5cea3cb226f5]
[CRASH]   ./build/nfs3hp(+0xbc0893) [0x5cea3cb50893]
[CRASH]   ./build/nfs3hp(+0x137fe3) [0x5cea3c0c7fe3]

## Career
- [ ] The pictures of the story (`assets/career/art/README.md` lists them;
  placeholders until then) and the opening as a film.
- [ ] A long straight neon track for the drags (inspired by Atlantica, Las
  Vegas at night); the drags use 400 m of Atlantica and Empire City now.
- [ ] Best of three in a drag; a lower camera there.
- [ ] A driven playthrough: prices, `skill` per chapter and limits by feel.

## Tools and testing
- [ ] Timing the opponents against a target: `NFS_PLAYER_COLLISIONS` to turn
  the player's car's collisions with other cars off; `NFS_AUTORACE`, a race
  the game sets up and runs with no one driving (the player's car parked,
  collisions off), ended with each opponent's time and car written out;
  `tools/tune_difficulty.py`, which runs them headless against a target time
  kept per track, laps, weather and time of day, and grid-searches the
  `NFS_AI_*` settings for the winner closest to it (2026-12-02).
  - Done, to be tested (TECHNICAL.md, "Timing the opponents against a
    target").
- [ ] Screenshot sweep: an `NFS_TOUCH_SCRIPT` run that drives every track in
  each weather, by day and night, and saves frames (`NFS_FRAME_DUMP`), so a
  visual regression shows at a glance (the boxes, rectangles and broken
  shadows of 2026-11-17 would have).
