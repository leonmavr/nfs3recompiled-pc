# TODOs

Features to implement in the future. Generally try to implement them with
low-cost solutions. We want the game to be playable on low-end CPUs too.

### Graphics/immersion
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
- [x] More realistic snow/mud/ground and finer particles that react to speed
  (density/height/profile reaction) and fall with gravity. I tihnk currently the
  game uses static images for it. If you find a cheap procudural approach that
  makes them look organic (e.g. not just round blobs), use this. More realistic and
  dust particles. 
  - Done (`NFS_PARTICLES`): the dirt thrown off the road is the port's own --
    small ragged grains thrown up and falling back under gravity, and soft
    uneven dust clouds -- more of them and higher the faster, coloured like
    the ground they came from (sand, snow, mud).
- [x] Rain on the windscreen/camera: drops and streaks that clear at speed.
  Independent of the game's own particles that landed on the view (cleared
  every frame, see The game's own sprites are not drawn): an effect of its own
  on top of the rendering, in the whole-picture pass, and cheap -- a few
  procedural drops refracting the picture behind them, sliding and streaking
  off with speed, none under a roof (the sky test the weather uses).
  - Done (2026-11-17, `NFS_LENS_RAIN`): two grids of procedural drops in the
    composite, magnifying what is behind them, streaking off at speed, the
    lens wetting and drying with the sky test (Rain on the lens).
- [x] Sun glare by day with no weather: a haze and lens ghosts round the sun,
  dimmed behind what stands in front of it (`NFS_SUN_GLARE`).
- [x] The weather's own flakes and drops drawn as blocky, translucent squares.
  - Done (`NFS_WEATHER_PARTICLES`, on): kinds 7 and 8 are the port's own now --
    a raindrop a short bright streak, a snowflake a small soft speck, falling as
    the game threw them, rain or snow by the track's weather. The game's
    pictures had no alpha and were cut out by nothing, so a flake near the lens
    was a box of dimmed picture over the view. `NFS_SPRITE_TRACE=1` prints what
    every kind of draw is cut out by, for the other squares.
- [x] Wheel spray in the rain: mist behind every car on wet roads.
  - Done (`NFS_WHEEL_SPRAY`, on): a pale mist that billows out behind the
    wheel and hangs a moment, and fine drops thrown up, both more the faster.
    It was off while the game's own sprites still showed as turned squares;
    the game's particle sprites are not drawn any more, so the port's spray is
    what a wet road throws.
- [x] Frost and snow spray off tyres on snow: sharp ice chips and a lot of
  light spray, white/cyan/light grey, lighter and spreading more than dirt.
  - Done (`NFS_SNOW_SPRAY`, on): every wheel on snow over 6 m/s throws small
    faceted ice chips (`EffectParticle::Frost`, three to six flat sides,
    tumbling, gone where they land) and many fine light grains plus now and
    then a soft cloud -- their own white, cyan and light grey, never the
    ground's. The game's own dust on snow is taken over as frost too
    (`throwFrost`, `frostFromWheels`).
  - Denser (2026-11-19): four times the grains a burst and twice the chips and
    clouds, the air's frost kept under 6000 of a pool grown to 9600 so the
    smoke and the weather keep their room.
- [x] The turned squares over the view in the rain and snow (the game's own
  particle sprites).
  - Done (`NFS_GAME_SPRITES`, off): nothing the game draws of its particle set
    is drawn any more -- neither the pool's quads, which its pictures (565,
    no alpha) and the pool's own spin turned into squares of dimmed picture,
    nor the drops that land on the camera, which were turned rectangles of
    blurred view (the dark rectangles in the screenshot of 2026-11-17).
    Everything the port draws itself (dust, grass, spray, smoke, exhaust
    flames, weather) is unaffected; the game's are still drawn where it leaves
    a kind to the game (its particles off, a switch off, split screen), and
    `1`/`on` brings them back everywhere for a comparison.
  - Why it took four tries: `particlesNative` and `dropsNative` asked for the
    race's own single precision (`singlePrecision`), and a race's FPU is
    extended by default, so the generated code did the drawing in every race
    and none of the fixes in the native versions ever ran. They now draw under
    `drawingPrecision` (drawing only, no simulation state) -- worth remembering
    for anything else that only draws.
- [x] Turned boxes round the spray and the snowflakes/drops, moving, in rain
  and snow (2026-11-17, after the fixes above).
  - Found: not a picture at all but a hole. A faint blended square of the
    world's wrote its whole square into the depth buffer (only fragments under
    alpha 0.08 were kept out), nearer than what was behind it, and the port's
    spray and weather -- depth-tested against that buffer -- were cut away in
    its shape. With the particles drawn untested the boxes went; with a higher
    cut for the world's batches alone they went too, and not with it for the
    cars' alone. A world batch now writes depth only where it is at least half
    opaque (`kDepthCutWorld`, `thrashrenderer.cpp`); the cars' keep 0.08.
- [x] A turned black rectangle over the road in some races (2026-11-17).
  - Found: the port's own car-shadow mask, a **rounded square** -- `shad`'s
    picture is opaque to within three texels of its edge, and a squircle of it
    is still a square the size of a car, so a car near the camera cast a turned
    translucent rectangle on the road instead of a shadow. Its alpha is a soft
    ellipse now, and `NFS_CAR_SHADOW=0` leaves the cars with no shadow at all.
    (`NFS_SPRITE_TRACE` + `NFS_TEXTURE_DUMP=/tmp/tex` trace every sprite the
    game draws, with its box and its picture -- the tools that found it.)
- [x] Tyre marks that last the lap, darker and softer than the game's.
  - Done (`NFS_TYRE_MARKS`, `native_skids.cpp`): a minute by default
    (`NFS_TYRE_MARKS_LIFE`, seconds, fading over the last six), a ring of 8192
    blocks where the game had 64 (one shared ring, so the opponents' and cops'
    churn used to fill a small one in seconds), darker (the game's were 28 of
    255) and a little wider the faster the car laying them, uneven along their
    length with a faint gap now and then. The game marked only the player's
    slides, so the port lays a sliding car's marks itself -- every car, the
    opponents' and cops' too (`skidPedals`, on pavement, 30 cm a piece).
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
- [x] Tyre smoke on wheelspin and lock-up, taken over from the game's kind 6
  and made procedural.
  - Done (`NFS_TYRE_SMOKE`, on): dark clouds of its own, ragged by noise. It is
    heavy now -- it hangs low, falls, lies on the road and is gone by six
    seconds (More realistic tire smoke below). On grass the same kind is still
    grass thrown up. It comes whenever a tyre is scrubbed, which is whenever the
    game lays a tyre mark: sliding sideways, a wheel spun up from a standstill,
    a wheel locked under braking.
- [ ] Heat haze over the road on desert tracks by day.
- [x] Brake discs glowing faintly orange after hard braking at night.
  - Done (2026-11-17, `NFS_BRAKE_GLOW`): braking hard above 8 m/s, a pool of
    orange light on the road at each wheel and a glow at its hub, up in 0.35 s
    and out over 1.25 s after; every car, fronts brighter, night only (Brake
    discs glowing at night).
  - Removed (2026-11-19): more complex than it looked and never read well;
    `NFS_BRAKE_GLOW` and `EffectParticle::BrakeGlow` are gone.
- [x] Two broken shadows behind the rear wheels (2026-11-17): the tail lights'
  glow squares marked the road as car in the picture's alpha; light leaves it.
- [x] Wet road dry for frames at a time in the rain (2026-11-17): a flat draw
  of the game's between the sky and the road was taken for the HUD's start, so
  the reflection and the whole-picture pass came before the road. The HUD's
  start now waits for the road.
- [x] Tail lights' red on a wet road at night (2026-11-18): darker solid patches
  round it, and the streak half bright, half dark. The game's 4444 strips were
  counted as a car's (no haze under them) and taken for the HUD's start (the
  whole-picture pass between them); now drawn as light, and never the HUD's.
- [x] Wider, sharper reflections on the cars from the sky already captured.
- [x] Camera shake on big impacts and hard landings, by the hit's speed.
  - Done: `NFS_CRASH_SHAKE` (Crashes you feel).
- [x] Grass particles: off the road on grass, slightly elongated flying blades,
  more with speed, beside the dirt grains.
- [ ] 3D background objects, such as trees. 
- [x] If possible, make sparks organic and procedural too.
  - Partly done (sparks): every burst twice as many (`NFS_SPARKS`, 2), and
    walls throw them on a hit over 5 m/s and when scraped from 6 m/s (the
    game only above 22 m/s), stone and concrete too, bounced off the wall
    instead of into it.
  - Done (`NFS_PARTICLES`): each spark a white-hot streak cooling to red as
    it falls, skipping off the ground.
- [x] Road texture looks too blocky and fake, it shoul be more realistic and a
  bit smoother but still detailed some.
  - Done: mipmaps made for every texture, trilinear + 8x anisotropic
    filtering (`NFS_ANISOTROPY`, `NFS_TEXTURE_FILTER`), and a fine tiling grain
    on the road and ground that fades with distance and stays off the cars
    (`NFS_ROAD_DETAIL`).
- [x] Weather e.g. rain should affect road texture.
  - Done: in the rain (not on snow tracks) the road is darker, puddled and
    reflects the last frame -- mirrored about the horizon, streaked under
    lights, strongest at grazing angles, the HUD kept out (`NFS_WET_ROADS`).
  - [ ] Next: splashes/ripples where rain hits puddles; drier line where cars
    drive; wet look on the cars' paint.
  - [ ] Rain puddles in scattered placed on the road in rainy weather
    (randomlized size and location) - shouldn't have any grip effect, just
    splash more water particles and more dense water particles than normal,
    higher than normal ones (2x higher), depending on speed.
- [ ] Add natural shadows given a light position, both for cars and environment.
  - Partly done: each car's shadow is stretched away from the track's sun,
    turning as the car turns, and its edges are soft (`NFS_SHADOW_STRETCH`,
    `NFS_SOFT_EFFECTS`). Real shadows (shadow maps) are too costly here.
  - Done: shadows fainter in the rain/overcast and at night
    (`NFS_SHADOW_RAIN`, 0.55; `NFS_SHADOW_NIGHT`, 0.4).
  - [x] Next: shadows for trackside objects.
    - Done: cast from the depth buffer towards the sun onto level ground
      (`NFS_OBJECT_SHADOWS`, 0.45); not by cars, which have their own.
- [x] More details environment (buildings, grass, fences, rocks, etc.) textures,
  better sampled maybe?
  - Done: textures seen larger than they are drawn Catmull-Rom instead of
    bilinear (`NFS_TEXTURE_SHARP`), and a fine grain on the rest of the world's
    opaque surfaces (`NFS_OBJECT_DETAIL`, 0.3).
  - [ ] Next: ground seen at a grazing angle is still the GPU's anisotropic
    blur; real detail there needs higher-resolution track textures.
- [x] More detailed car models/less blocky-looking in races and better paint
  properties. Maybe like this: Car paint: tag car-body triangles in the native car drawing code. Then add an angle-based shine and a sharper highlight curve on top of the game’s existing reflection map.
  - Done (paint): each reflecting vertex's facing, from the reflection's own
    view-space normals, rides with the vertex; the reflection pass is shaped
    by it -- weaker face-on, stronger at the edges, sharper highlights
    (`NFS_CAR_SHINE`).
  - [ ] Next (models): the meshes are the game's own; less blocky needs new
    or subdivided models (smooth-normal subdivision of car.fce at load).
- [x] Bug: at night the headlights' pool on the road had a white noise over
  it. Done: the world's grain (`NFS_OBJECT_DETAIL`) is kept off additive draws.
- [x] Whole-image effects in the final blit: 2–4× anti-aliasing, a light bloom on headlights and sun, and a per-track colour grade. Each is cheap on desktop and can be turned off for weaker machines.
- [x] Haze: fog worked out per pixel with a sky-coloured gradient instead of a flat fog colour gives more depth for almost nothing.
  - Done: `NFS_HAZE`, `NFS_BLOOM`, `NFS_GRADE`, `NFS_AA` (FXAA), each on by
    default, `0` for off. Next: in the game's Graphics menu.
- [x] BUG: a fine diagonal lattice of dark dots over roads, verges and grass
  (even Atlantica's plain white road), crawling with the distance.
  - Done (2026-11-19): the object shadows (`NFS_OBJECT_SHADOWS`) -- the ground
    shadowed itself where the depth buffer's coarse steps far off put the road
    beyond a pixel a step nearer than the ray, in the pattern of the steps'
    per-pixel jitter. A blocker must now stand more than 25 cm above the
    pixel's own level and the gap be more than two depth steps.
- [ ] Texture rework. Inspect the texture assets and rework them so that they
  are of high quality, then bake them in game again. This can include grass,
  buildings, desert, snow, dirt, fences, trees, etc.
- [x] softer emissive light glow from where lights glow (headlights, tail
  lights)
  - Done: the game's star-shaped lamp glow (`glw0`/`glw3`, both its 32- and
    16-bit copies) redrawn as a soft core and falloff, with a halo round each
    lamp from a layer of the lamps alone (`NFS_LIGHT_GLOW`, 1).
- [x] Motion blur (that gets stronger with higher speeds) on the environemtn
  mostly (not as much on cars) or other cheap but effective speed-feel
  enhancement techniques.
  - Done: the world smeared away from the screen's centre by speed over its
    distance (from the depth buffer), from 10 m/s, whole from 35; the cars
    stay sharp (`NFS_MOTION_BLUR`, 2).
  - Reworked (2026-11-19): a sharp band down the middle, the whole width at
    80 km/h, narrowing to the middle half by 250 (held above; none at night); the outer quarters streak
    away from the middle like a star field -- longer the further out, the
    faster and the nearer (up to 6% of the view's height). Cars, lamps and the
    sky (so the sun and its glare) stay sharp. Fixed on the way: the speed was
    sent as 0 on every frame the race's 64 Hz clock had not ticked; and the
    picture's alpha took the whole world for car (any 8888/4444 batch wrote 0
    there), so nothing was blurred -- and the object shadows were never cast.
    `NFS_BLUR_TRACE=1`/`2` to check.
- [x] Exhaust flames; when gearing up transmission, eject exhaust flames behind
  each exhaust of each cars. However before doing that, exhaust positions
  (notice that exhausts are symmetrical in terms of width axis) will need to be
  marked by a human; number and size of each and flame color. We will need a car
  model visualization tool for that. Stored as exhaust data ideally packed 
  within the car folder. If no data, no flames. 
  Then you can work out the flames and light emission.
  Flames can also appear at the beginning of race when revving and torque is at
  the top 20% or 15% highest.
  - Done: the marking tool (`tools/car_model.py exhausts`, or "Mark
    exhausts..." in `car_perf.py edit`) keeps each car's exhausts -- place
    and radius in the model -- as `exhausts.json` in its folder, with an
    optional `flame` colour (else `#f2380a`, lighter to near white in the
    middle). Shifting up throws one flame per tip, out of a ball of noise that
    grows for 0.18 s, holds and trembles for 0.8, and is gone by its one
    second; it stays at the pipe, going with the car (`NFS_EXHAUST_FLAMES`).
    A car with no file throws none. Every car of the race throws them, the
    opponents' too. Revving at a standstill with the engine in the top
    seventh of its revs (the start line) pops one out of an exhaust every
    0.15-0.35 s instead, a limiter's backfire.
    A car with nothing marked gets two default pipes with
    `NFS_EXHAUST_DEFAULTS=1`, so every car can be seen throwing them before it
    is marked.
  - Done: each flame pools a soft disc of its light on the road under the car,
    as wide as the ball is big, coming up, flickering and going out with it
    (`NFS_FLAME_LIGHT`).
  - Done: a hard downshift, and lifting off at the top of the revs, pop half a
    flame out of one exhaust at a time -- a real car's overrun crackle.
- [x] The headlights light up in front of the car well but show some explicit
  narrow beam brighter cones. These narrow cones shouldn't show up. The tail
  lights are also draw as 'wet trailing spots' on the road when they're turned
  off - disable this.
  - Done: the headlights' pool (`glw2`) was the two lamps' hot spots in a glow,
    laid on the road as two brighter beams: blurred now (and its smaller
    levels rebuilt from it), the pool smooth. The shader's own cone on what
    stands by the road is wide and soft, and gives the road next to nothing.
    The lamps' streak on a wet road (`glw4`) is not drawn by day, when the
    lamps are off (`unlitStreak`, `native_thrash.cpp`).
  - Done (2026-11-17): the red and dark smears behind every car in the rain by
    day were the game's other wet-road light (a 4444 strip) and a skipped
    batch's vertices drawn by the next one; both gone by day.
- [x] Tyre marks easier to make (2026-11-17): wheelspin pulling away and a brake
  held over a second lay their own; handbrake marks much darker; marks show on
  a wet road. Car shadows in rain/snow stronger (`NFS_SHADOW_RAIN` 0.8).
- [x] Tail lights dark after the start, no glow or trails (2026-11-17): the
  weather-box depth cut was discarding the softened glows; lamps exempt now.
- [x] Car shadows back (2026-11-17): the ellipse that took the square away left
  them almost unseen -- the car stands over all of it. A rounder rectangle now
  (`kShadowRound`, `kShadowSolid`, `kShadowDarkness`, `thrashrenderer.cpp`).
- [x] Rain falling again, and showers and lulls (2026-11-17,
  `NFS_WEATHER_MAX` 2.5): the port makes the rain and snow round the camera,
  at the game's rate on average.
- [x] No rain or snow in tunnels and under bridges (2026-11-17): the sky's share
  of the top of the picture, from the depth buffer.
- [x] Tyre marks under the brake past half and the handbrake, at once
  (2026-11-17).
- [x] Auto-exposure. Smooth brightness from the frame's average luminance in 
  the final blit, next to gamma. Tunnel mouths and dusk stops being a black flash. 
  - Done (2026-11-17, `NFS_EXPOSURE` 0.7): in the race's whole-picture pass
    rather than the final blit, so the HUD and menus are untouched. Metered on
    the GPU, centre-weighted; the picture follows the scene against the
    track's own usual brightness, so each track keeps its look and only dark
    or bright stretches are evened out.
- [ ] Rain on lens refinements: make particles of rain drops on lens slowly
  slide down to simulate gravity (however keep their shape) - moving by about
  a total of 1/60th of the  screen's height in 1 sec. This can be
  computationally additive (?) (try to make it cheap) therefore make 2/3 of
  current number of rain particles appear on screen to make up for it. Also the
  number of particles on screen should depend on current density of rain - the
  2/3 current number should be the max and at lowest rain density we get 1/2 of
  it.
- [x] Snow particles effect on screen; similar to rain, but pre-baked hexagons/snowflakes
  /other shapes. Please don't make them look cheap. They should have various sizes. 
  and there's no need for refraction on them - only semi-transparency.
  There are mostly transparent - towards the edges they're more transparent but
  their main lines are less transparent. Note that snow particles will be
  pre-rendered assets that just fall onto the windshield at different sizes.
  - Done (2026-11-18): pixel-art clumps of wet snow (nine big with gaps and
    crumbs, nine small), twelve tones from a light middle to a darker wet edge,
    falling down the view in the final composite, each column at its own speed
    within a fifth of the others, with no refraction. Each lives 6 s and melts
    to half its size over its last 2 s through six pre-baked shrink stages that
    keep its outline. No more flicker: the density (from how many flakes are
    alive, and the speed) is eased, and a flake leaving it fades. Their density
    is the weather's by up to 2.5 times at 300 km/h, and under a roof (a
    tunnel) they ease off the glass over a couple of seconds.
- [x] BUG: exhaust flames: they are visible from the front of the car too (e.g. 
  if you look back or change replay camera). The bug here is that exhaust flame
  does not get occluded by driver's car (get occluded by other objects though). 
  This way also side exhaust flames ghost through the rear bumper -> this is
  especially visible on cars with side exhausts.
  - Done: a flame no longer leans on the depth buffer to be hidden by the car
    it burns on. Each car with an `exhausts.json` also has its body read (the
    high-detail parts of its `car.fce`, wheels left out, out of `car.viv` as
    the game reads it), and each frame, in each view, five rays from the camera
    to the flame (its middle and four points round it) are tried against those
    triangles in the car's own space: the share that get through is how much
    of the flame shows, and its pool of light on the road goes with it
    (`exhaustBodyLetsThrough`, `native_exhausts.cpp`). A hit within 12 cm of the
    flame is its own pipe, and a camera inside the body (an in-car view) cuts
    nothing. About 6 us a flame on the heaviest body (the Hellcat's 6900
    triangles). The far-side test tried before (9ecd13f, reverted) took the
    view's translation for the camera's place; the camera is -t M^T.
- [x] BUG: when press b to look back in rainy weather, the rain drops appear as
  lines (possibly due to rotation of camera view) - fix it.
  - Done: a drop's streak ran from where the last projection of it put it to
    where this one does, and that cache was shared by every view of the frame
    and kept across a camera's turning -- the rear-view mirror's pass
    overwrote it with the mirror's own pixels, and the look-back key turned the
    camera round a drop whose remembered place was still in the old picture, so
    the streak spanned the screen. Now the cache is the main view's alone
    (`projectParticles`' `cache`), and a view that turned or jumped since the
    last frame (`s_cut`: the way it looks turned more than 20 degrees, its place
    moved more than 8 m) streaks each drop by its own motion for that one frame
    (`native_particles.cpp`). The streak still carries the view's motion
    between frames, which is what slants the rain at speed.
- [ ] After extracting assets, make 3d models such as cops animating (e.g when
  fined/arrested) or be able to add custom model in whatever format the game
  uses (e.g. girls/crowd before race begins)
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
- [ ] Dirty lens behind other cars: close behind a car on a wet road the lens
  rain gets more drops (`NFS_LENS_RAIN`, `NFS_WHEEL_SPRAY`); on dirt or snow, a
  few specks.
- [ ] A puff of dust or snow where a car lands from a jump, sparks on a hard
  landing (the landing of `NFS_BODY_MOTION`, `NFS_PARTICLES`, `NFS_SPARKS`).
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
- [ ] Reversing lights: a white glow and a small pool of light behind a car in
  reverse (`NFS_LIGHT_GLOW`, the light pools).
- [ ] Sparks on car-to-car scrapes, not only on walls (`NFS_SPARKS`).
- [ ] Headlight beams seen in rain and haze: a soft additive cone ahead of each
  lit lamp, only when it rains or the air is hazy.
- [ ] Tracks at night are very dark. Needs higher ambient light or some other
  way to consistence keep tracks brighter at night.
  - Implemented (2026-11-19, `NFS_NIGHT_LIGHT`, 0.6; 0/off for none, up to
    2), not yet seen in a race: at night the whole-picture pass lifts the
    darks by a gamma of 1 / (1 + it) -- 0.1 to 0.24, 0.5 to 0.65, white kept
    -- the added part a little cool, before the lamps' halos and glow so they
    are not lifted with it.
- [x] Some speed feel immersion imrovements: the more the sideways the motion
  blurred area is, the more aggressive streak outwards is applied by blur.At
  higher speeds; camea has some subtle smooth up/down vibrations to enhance the
  level of speed. Not constant sinusoidal ones, but like: no, no, no, no, yes up
  down vibration, no, no, no, no, ec. also at high speed when switching up
  transmission, we feel the same camera vibration but 2x than wha the normal one
  would be. The vibration amplitude and frequency depends on speed; ramps up from 150kph to
  300kph, where it saturates. amplitude doubles from 150 to 300 and frequency
  goes up by 1.5x. These can also be configured in NFS_ variables.
  - The streaks (2026-11-19, not yet seen in a race): across each side band
    the streak's longest grows with the square of how far out the pixel is
    (4% of the view's height at the band's edge to 12% at the picture's), and
    the bands are stretched outwards -- each pixel's samples start up to 3.5%
    of the height further in, by the same square and the speed. Same eight
    samples, no new pass.
  - A lens fringe (2026-11-19, `NFS_BLUR_FRINGE` 0.6, 0/off, up to 1; not
    yet seen): the streak's own samples weighed apart by colour -- red at its
    head, blue at its tail -- more the further out and the faster.
  - The mask (2026-11-19, not yet seen in a race): the left and right
    triangles of the picture's diagonals instead of side bands, each growing
    from the middle of its edge at 80 km/h to the whole triangle at 250.
  - Less uniform (2026-11-19, not yet seen in a race): the streaks follow the
    camera's own motion over the last tick, per pixel from the depth -- the
    road along itself, near scenery hard, the distance hardly, a turn's
    sideways sweep -- within the same side bands and caps.
  - The vibration (2026-11-19, `NFS_SPEED_SHAKE` 2.5, `NFS_SPEED_SHAKE_RATE`
    3.5, by eye): from 150 km/h, now and then (gaps of 0.5 to 1.6 s over the
    rate) one smooth up-and-down bump of the camera, 1.2 cm times the size at
    150 km/h to twice at 300, 1.5 times as quick there; a shift up above 150 km/h throws
    one at once, twice the size (`speedShake`, `native_effects.cpp`).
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
- [ ] Distant terrain patches pale and low in detail beside whole terrain as
  far away (Rocky Pass's cliffs).
  - Done (2026-11-26), to be tested: the tracks' lists of what each block
    draws fix some blocks at their lowest or middle detail (levels 0 and 1,
    ~100 entries over nine tracks) whatever the distance; those are now left to
    the distance like the rest, so all of it at View Distance Full
    (`NFS_BLOCK_DETAIL`, `blockDetailTick`; TECHNICAL.md, "Blocks held at less
    detail").
- [ ] SMAA instead of FXAA, with a switch.
  - Done (2026-11-26), to be tested: `NFS_AA` = `smaa` (default; `fxaa` on
    Android), `fxaa` or `off` (`runSmaa`, `thrashrenderer.cpp`; SMAA 2.8 in
    `third_party/smaa`; TECHNICAL.md, "The whole-picture pass").
- [ ] A light sharpening after the anti-aliasing and the upscale.
  - Done (2026-11-26), to be tested: `NFS_SHARPEN` (0.5), CAS in the window's
    blit, race frames only (`renderer.cpp`; TECHNICAL.md, "The whole-picture
    pass").
- [ ] Height fog: thicker in valleys and low ground than on peaks.
  - Done (2026-11-26), to be tested: `NFS_HEIGHT_FOG` (0.7),
    `NFS_HEIGHT_FOG_SCALE` (50 m), in the world's shader after the haze
    (`u_heightFog`; TECHNICAL.md, "Height fog").
- [ ] Ambient occlusion (SSAO): soft dark contact areas where things meet --
  corners of buildings, the foot of walls and fences, under and round the cars,
  between a planter and the road -- from the depth buffer, at half size with a
  depth-aware blur, in the world's pass before the haze so the fog still covers
  it far away. Off on the HUD and the sky; a switch and a strength.
  - Done (2026-12-17), to be tested: `NFS_SSAO` (0.6), in the object
    shadows' half-size pass, blurred 4x4 by depth, applied in the composite
    (TECHNICAL.md, "Ambient occlusion").
- [ ] Sun rays: light shafts from the sun through trees, gaps between
  buildings and under bridges, on top of the existing glare (TECHNICAL.md,
  "Sun glare"). A radial blur towards the sun's place on the screen of what
  is sky there (the depth at the far plane), at quarter size, only while the
  sun is in or near the view, faded by the same occlusion as the glare; by
  day and with no weather.
- [ ] Water that moves: Atlantica's and Aquatica's water (and any other
  track's) is a flat texture. Animated normals scrolling two ways, the sky
  reflected more at grazing angles (Fresnel), and sun glints by day / the lamps'
  streaks at night. Find the water's polygons by texture per track.
- [ ] Puddles and aquaplaning: puddles that form on the road after a few
  minutes of rain, at fixed places per track (low spots, the road's edges),
  more reflective than the wet road, a big splash through one, and a short
  loss of grip at speed (aquaplaning) -- for the opponents too. They dry
  after the rain stops.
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
- [ ] Alpha-to-coverage for the trees and fences (needs multisampling): the
  picture is copied mid-frame three times (the sky for the haze, the wet road's
  reflection, the post passes) and drawn into from seven places, each of which
  a multisampled buffer changes; to do with test runs.
- [ ] Instead of projecting a fixed spherical map on car for reflections, obtain
  reflections from environment.
- [ ] Better motion blur: instead of having two triangles to blur things, things
  are blurred based on distance or depth map; objects closer get blurred more.
  Also keep the fact that objects close to edges get longer streaks, that
  effectworks well. Bonus: if possible and computationally cheap, blur streaks
  should follow the motion direction (image change direction).
  - Done (2026-11-28), to be tested: `NFS_BLUR_MODE=depth` (default; `triangles`
    for the old one): no triangles, a streak by depth and by distance from the
    middle, along the camera-motion direction the old one already used
    (TECHNICAL.md, "Motion blur by depth"). Tune with `NFS_MOTION_BLUR`.

### Races/locations
- [x] Double the distance that headlights light up when on. Add smoother light,
  more realistic than before light that lights environment more naturally.
  - Done: the headlights' patch reaches twice as far and is 1.4x as wide
    (`NFS_HEADLIGHT_REACH`, `NFS_HEADLIGHT_WIDTH`), and fades softly at its
    sides and far end instead of ending in a box (`NFS_SOFT_EFFECTS`).
  - [x] Next: light on trackside objects (fences, walls) from the headlights.
    - Done: walls, fences, trees, buildings lit by the player's headlights in
      the shader (`NFS_HEADLIGHT_OBJECTS`, 1.6).
- [ ] Emissive light from environmental models that emit light. Note that this
  is partially implementned by the original game but check if it can improved
  (both performance and look).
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
- [ ] Replace the 3,2,1,GO spinning text when race is beginning with a move race-relaced UI,
  such as a LED panel with circular lamps lighting 3,2,1,GO. You can remove it
  and add a native one, however keep the 3,2,1 voice sound and the cadence at
  3,2,1.
- [ ] When race is beginning, instead of directly panning/zooming into player's
  car, camera moves along the opponents car's, reaching player's car and
  adjusting behing it, in the same duration as before.
- [ ] More and moving sky effects. For example  in summit, there are already
  northern lights at night which nicely glow on track. Make them more
  pronounced, higher quality and smoothly and proceduraly slowly move and glow.
  At day time in hometown and rocky pass u can add moving clouds which occlude 
  sun and reduce glare when in front of it.
- [x] In hometown and rocky pass have windy weather. What that means?
  Occasionally and at variable density and speed, we see leaves at different
  distance flying left to right or right to left. Obviously leaves get the same
  'moving towards the camera' effect as snowflakes or rain drops.
  - Done on Hometown and Country Woods (`NFS_LEAVES`; TECHNICAL.md, "Leaves on
    the wind"): eight leaf sprites (`tools/generate_leaves.py`), gusts every 5
    to 15 s that blow them across the road. To be tested.
- [x] Pearl and iridescent paints look ghostly at night (2026-12-11).
  - Done: pearl's whitening and iridescent's glow at the edges
    scaled by the light on the car (TECHNICAL.md, "The cars' paint").
- [x] Low frame rate on an Intel UHD (2026-12-11): no regression -- every build
  since 12-05 benches the same; render scale and the motion blur were the cost.
  - Done: the motion blur at half the world's size
    (`NFS_BLUR_HALF`, TECHNICAL.md "Motion blur at half size"); `NFS_FPS_METER`
    to watch the rate; `NFS_BLUR_BENCH` so `tools/bench_fps.sh` sees the blur.
  - Done, to be tested: the whole-picture pass at the scaled world's size
    (`NFS_POST_SMALL`); `tools/bench_fps.sh` logs the CPU a frame;
    `NFS_GPU_TIMERS` times each stage on the GPU.
- [x] The road in front shifting back and forth at speed came with the motion
  blur (2026-12-10).
  - Done: the blur's motion is the same span every frame, the
    frames' average ticks, not this frame's 2 or 3 (TECHNICAL.md, "Motion
    blur").
- [x] Sliding along a wall in a curve sometimes stops the car abruptly, as if it
  hit a wall (2026-12-10).
  - Done: a glancing hit keeps the whole speed turned along the
    wall, up to 30 degrees in, blended to the old loss by 50 (TECHNICAL.md,
    "Walls a car glances off"). The cause: the next straight piece of the
    curve's wall met as a hit.
- [x] The road still shifts back and forth at high speed, worse with the motion
  blur (2026-12-10).
  - Done: the rumble at speed is off by default (`NFS_SPEED_SHAKE=0`), which
    fixed it. Carrying each frame past its last tick (`NFS_SMOOTH_MOTION`;
    TECHNICAL.md, "The world drawn as of the moment it is drawn") is kept but
    off: it looked worse.
- [x] Dust on the wind on the desert tracks: like Hometown's leaves, a bit more
  often and thicker (2026-12-10).
  - Done on Redrock Ridge and Lost Canyons (`NFS_DUST`; TECHNICAL.md, "Dust on
    the wind"), weather off only: gusts every 3 to 9 s blow sand specks and
    dust clouds across the road. The first try showed nothing (too small, too
    faint); bigger and thicker now. To be tested.
- [x] Road signs very reflective at night under the headlights, the chevrons
  first, ideally every sign (2026-12-10).
  - Done for every yellow warning sign and hazard stripe, found by their texels
    (`NFS_SIGN_REFLECT`; TECHNICAL.md, "Headlights on what stands by the road").
    The white speed-limit signs need their hashes given (`NFS_SIGN_TRACE=2`,
    `NFS_SIGNS_ADD`). To be tested.

### Oppponents and AI
- [x] Opponents crash into walls at high speed. Done (to be tested): braking for
  the bend ahead (`NFS_AI_BEND`), pace/corner boost fading at high speed
  (`NFS_AI_MARGIN`), wall hits logged with `NFS_AI_TRACE=1` (TECHNICAL.md, "High-speed driving").
  Racing line (`NFS_AI_LINE`): cut gentle bends instead of hugging the middle; bend braking loosened. To be tested.
  Per-car cornering/braking from carp.txt (grip, downforce, brake decel) in `bendCap`, braking in the straight before bends. To be tested.
  Expert opponents faster: `NFS_AI_EXPERT` 1.12. To be tested.
  Opponents no longer reverse after a reset (`driveForward`). To be tested.
  Cars were far too slow with the bend cap: grip x2.2, gentle bends ignored, never below 70% of the aim. To be tested.
  Still to try: look-ahead target scaled by speed, steering gain damped above ~150 km/h.
- [x] Bug: a quick race against Class A opponents had police cars (and cars
  of other classes) in it.
  - Done: the port's copy of the game's car cache was never emptied when the
    car list was re-sorted (`sub_4399f0`), so each picked opponent was raced
    as the car that had stood at its place before. Now emptied with it.

- [x] Research how the opponent AI works and what the AI features/decisions are
  and how they're made.
  - Starting points found: the opponents' driving is already decompiled in
    `src/nfs3hp/native_ai.h` -- `aiPull` (`sub_4064f0`, speed/pull, likely
    where the rubber band is) and `aiHeading` (`sub_4070c0`, steering) --
    switched in by `native_ai.cpp` (`NFS_NATIVE_AI=0` for the original) and
    checked bit-exact by `tools/native_ai_checks.py`. Per-opponent fields the
    `[BOTFORCE]` log in `nfs3hp_main.cpp` prints: car `+0x1f0`, `+0x1fc`,
    `+0x7b0`, `+0x7c4`; globals `0x6fd50c`, `0x6fd4f0`, `0x6fd518`,
    `0x6fd508`. Per-car personalities and harder difficulties most likely
    start as per-opponent changes to `aiPull`'s targets.
  - Done (how they drive, what goes wrong and why): see TECHNICAL.md, "The
    opponents' driving, tuned".
- [x] Currently all opponents have the same 'rubberband' AI. Each opponent
  should be given a slightly differnet AI given his vehicle (i.e. finer
  steering, more prone to accelerating if a fast vehicle, some occcasionally try
  to ram player to stay in corner, some drive smoothly and some use brakes more
  - Done: each driver (by racer slot, whatever car it drives) has a character:
    pull, corner speed, patience when stuck, how long it backs off -- hothead,
    smooth, late braker, steady, bully, cautious, opportunist.
  - [ ] Next: ramming the player and braking styles need the steering/throttle
    code (`sub_4076b0`) decompiled first.
- [x] Each difficulty should be a notch harder than what it currently is.
  - Done: opponents pull 6% harder and aim 3% faster (`NFS_AI_PACE`), on top
    of each driver's own character.
- [x] Some blatant AI weaknesses/bugs I noticed: often many opponents crash
  together and clump and get stuck. Sometimes when there's a splitting turn with
  a wall in between they don't know where to turn and crash on the wall. I
  noticed it in rainy locations, idk if it's the case everywhere. Sometimes they
  don't know how to react if they turn by 90 or 180 degrees and don't know how
  to continue it seems.
  - Done: a stuck opponent steers for another line (away from the car ahead,
    or the other half of the road at a fork's wall), then reverses on a timer
    collisions cannot cancel, and after three tries is put back on the road at
    once instead of after half a minute; clumps come apart (`NFS_AI_TUNE`).
  - [x] Next: forks are only handled once a car has hit the wall; choosing the
    branch ahead of time needs the track's fork data read.
    - Done: each track node's word at +0xc is the road across it in slices; a
      gap in it is a split (fork, island, pillar). Opponents look ~2.5 s
      ahead and, if their line runs into a gap, keep to the nearer way round
      until past it. A car that does hit something now steps a few metres
      aside (twice) before reversing, instead of crossing to the far edge.
    - Also fixed: the "car ahead/behind" check read the wrong field (+0x130,
      a direction, not the position, +0x98) and saw nothing real.
- [x] Opponent signaling: opponents currently only hit horn. when an opponent is stuck behind player (not other
  opponents) for some time (like 2 sec) slipstreaming player, he aggressively
  switches headlines between normal and full scale a view times before going
  back to default headlight scale. Then waits a few more sec (3 sec) and if
  still behind player, repeat.
  - Done: 2 s held up right behind the player (3-16 m, same lane, wanting to
    go faster, no other car in between) -> four quick flashes to full beam
    (+0x660) and back; 3 s later, still there, again. Not in network races.
- [x] Traffic with a full grid of opponents (a third of the usual), and the
  number of opponents unlocked in Hot Pursuit.
  - Done: `NFS_GRID_TRAFFIC` (two traffic cars with a full grid for one
    player) and `NFS_PURSUIT_GRID` (Hot Pursuit's full grid: six opponents,
    the most the cops' radio banks allow). The opponents' tuning no longer
    pushes traffic and cops about.
- [x] Cops EMP: cops have an EMP mechanism in their AI - if they stay behind a
  driver and aligned for too long, they can attack with EMP. To the player, this
  is shown as a brief flash post-processing visual affect. EMP effects last for
  15 sec by default. EMP effects on the victim (incl. opponent cars): If car has 6 gears,
  cannot switch past 4th (and if already moving with a speed above emp gear
  limit, just switch to highest gear that emp allows), if car has 5 gears then up to 3rd,
  if 4 up to 2nd, if 3 up to 2nd. Turning becomes much harder (respones is very damped ) 
  for 2 sec, then extremely unerdamped and overly turns for 1 sec, switch form
  one to another until emp effect is over.   this should be able to be implemented if player chooses
  to be a cop too (have a hotkey for it to configurable in options by default E), incl. its visual effect and HUD -
  should be an EMP charger  at the bottom left (next to nitro bottle )that replenishes with time 
  (10 sec) and if we driving behind
  someone (like slip streaming but less strict) for some time we can use EMP ->
  show 'EMP READY' text above charger icon. 
  - Done, to be tested (2026-12-08; `native_emp.cpp`, `native_emp_gauge.cpp`):
    a cop 5-35 m behind a racer, lined up, for 3 s fires (10 s charge); 15 s
    of gears cut (6->3rd, 5->2nd, 4/3->1st since 2026-12-09, a gear lower than first asked, by lowering the car's own gear
    count, `[car+0x528]+8`, which every gearbox reads) and steering damped
    2 s / pushed on 1 s by turns. A player driving a cop has it on E
    (Controls: EMP), a charger right of the nitro bottle, EMP READY when
    charged and 1 s lined up behind a racer (to 50 m). The flash is the
    composite pass's. The player's own car hit shows the cell in red with
    the seconds left. `NFS_EMP_TEST=1` makes the first cop fire at the
    player at 5 s, `NFS_EMP_TRACE=1` logs it.
  - Changed (2026-12-09): the player's lock was too strict (50 m, lined
    up). Now a target is picked with H (Controls: EMP target; the racers
    within 400 m, ahead first, each press the next), marked by a glow over its
    roof, and the lock builds while it is ahead within 200 m: full in 2 s.
  - Added (2026-12-09): the hit pulls the handbrake hard for 1.5 s -- the
    player's own handbrake bit; an opponent's as a locked rear acts.
  - Fixed (2026-12-09): opponents hit kept 250 km/h -- their velocity was
    scaled, but their driving keeps its own speed ([+0x7c4]) and puts the
    velocity back. Now their aim and pull are held under a cap too
    (aiDrive/aiPull): the top gear's reach, at most that gear's share of their
    speed (6->3rd from 250: 125 km/h), at least 54 km/h.
  - Changed (2026-12-09): no separate target key -- E picks the EMP target
    (first the chased racer, then the next), and charged and locked it fires
    by itself. The EMP target and the chase target (the siren's, H, the
    game's [+0x624]) each get a square on screen, EMP / CHASE over it; the
    roof glow is gone.
  - Changed (2026-12-09): no gears cut any more -- a car hit is held under
    half its top speed (its table's pull curve, else its top gear's reach),
    player and opponents alike, and cannot go over it while the EMP lasts.
    The HUD says CHARGING again after a shot (it stayed on TARGET HIT).
  - [ ] Next: a sound for the shot and the hit.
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
- [x] In full grid hot pursuit, number of cop cars should increase 3x of what it
  nomally is -> partly done. Each race has 16 cars slots, full grid hot pursuit
  implies 5 total races, so more available slots for cops.
- [ ] Hot Pursuit: cops ahead of the player for a while drop a spike strip
  (the game never deploys them). Not too fast to drop, never right onto a
  car: far enough ahead to be seen and dodged. A cop car waits idle at one
  side of the strip and rejoins the chase if the target misses it or after a
  while. A hit cuts the target's acceleration and top speed for a time, by how
  many tyres went over it (1-4).
- [x] Hot Pursuit: cop cars 1.25x heavier, their performance and handling
  otherwise unchanged.
  - Done (`NFS_COP_WEIGHT`), and the cops faster: their cars tuned up 10-20%
    in pull and 8-15% in top speed by model (`NFS_COP_PACE`).
- [x] Cops should deploy their high-end cars (depending on location) on high
  heat levels, e.g. pursuit McLaren, Corvette, or Diablo. -> partly done by
  marking each slot with a car. However they never deploy McLaren (it's an added
  cop car).
- [x] SERIOUS BUG: in the rain, opponents often lose control on turnining
  (possibly when braking, not sure?) causing them to turn 90 or even 180
  degrees, slow down dramatically, and then they have to re-align with their trajectory.
  Then they essentially lose the race as they have to spend entire seconds
  restarting from near-zero speed. Opponents should know better how to drive in rain and avoid such blunders.
  - No longer seen (Leo, 2026-11-14), after the AI and cop pace changes.
  - Re-opening this: happens only at beginner difficulty. Happens on weather=on.
  However still needs fixing.
  - Fixed, to be tested (2026-11-20): sub_407fa0 pushes a sliding racer back
    onto its line (force x10, turning x50, every half second) except at
    Beginner, where it is x1.1 -- so in the wet Beginner opponents could not
    recover. They now get Expert's push (aiSlideSkill,
    tools/apply_ai_wet_recovery.py); TECHNICAL.md, "The opponents' driving".
    Seen fixed in the rain (Leo, 2026-11-20). Beginner opponents also made
    23% quicker (NFS_AI_BEGINNER, 1.23 by play-testing), with Expert's push
    in the dry too: done, played spin-free.
- [x] Traffic: for each traffic car, halve its weight. This way they don't
  complely slow you down when crashing.
  - Done: mass and inertia halved (`NFS_TRAFFIC_WEIGHT`, 0.5).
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
- [x] Opponents oblivious to a knock: after a wall or a car turns them, they
  drive on the way they were left pointing. Fix their direction after it.
  - Done (2026-11-27), tested: for 1.5 s after a touch, a racer turned
    5 to 90 degrees off its way has its yaw eased back towards it
    (`NFS_AI_REALIGN`, `realign`, `native_ai.cpp`; TECHNICAL.md, "The
    opponents' driving, tuned").
- [ ] Opponents' nitro at three more moments: back on the road after a reset,
  off the line, and after suddenly losing speed -- each only lined up with the
  road and nothing in front, so not into a wall.
  - Done (2026-11-27), to be tested (`boostWhy` in `aiNitro`, `native_ai.cpp`;
    TECHNICAL.md, "Nitro").
- [x] Reset logic enhancement: when an opponent (not cop) gets suddenly to ~0
  speed and in front of them there's an obstacle (not driver), reset immediately.
  - Done (2026-11-21), to be tested: from 43 km/h or more to under 5 km/h in
    half a second, against a wall or a track object ahead of it ([car+0x170]),
    no car in front, not reversing: put back on the road at once (`unstick`,
    `hitObstacleAhead`, `native_ai.cpp`; TECHNICAL.md, "The opponents'
    driving, tuned").
- [x] Wall collisions; current collisions of any car with the wall make it stick
  to the wall. Make collisions more elastic, preventing exessive sticking.
  Obvious the more normal the direction of the collision to the wall is , the
  bigger the kick from it. It's colission physics with near-elastic collision.
  How close to elastic? You can make a NFS_ switch for it and 0 disables this
  behavior and reverts to old collision mechanics.
  - Done (2026-11-25), tested: the stick was the game's wall friction
    (`sub_42e9c0`) damping the car's spin -- yaw included -- and its speed
    over 22 m/s by 4% every tick it touched. `NFS_WALL_SLIDE` (0.8; `0`/`off`
    the game's) takes most of that away and gives a small nudge off after a
    hit, at most 1.2 m/s, so no hard rebounds (`wallFriction`,
    `native_effects.cpp`; TECHNICAL.md, "Walls a car slides along"). An
    earlier try today (`NFS_WALL_BOUNCE`, turning the velocity) was removed.
  - Still sticky (2026-11-27): the corner's impulse turned the nose into the
    wall. Redone, to be tested: the speed along the wall and the way the car
    faces kept -- the hit's spin undone -- and a slight push off the wall, at
    most 0.4 m/s, as a hand setting it aside (TECHNICAL.md, "Walls a car
    glances off"). A bounce of up to 2.5 m/s and a turn parallel to the wall
    were tried first: far too much. Tested: works well.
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
- [x] Currently in 'Control' menu, setting a key for brake other than arrows
  doesn't work. Bind x key to brake by keyfault ('keyboard x')
- [x] Fix brake key binding.
  - Done: letters (and digits, punctuation) reach the Controllers screen as
    on Windows (WM_CHAR), and X is the keyboard's default brake ("Reset to
    Defaults" to get it in a settings file already written).
- [ ] In performance view/head to head comparison of each car, have an
  'Advanced...' option which shows acceleration curve, top speed and 0-100
  acceleration for each car (like car_perf.py tool does but in game's UI).
- [x] Minimap revamp: the port's own minimap, drawn in its HUD pass, in place
  of the game's (spec 2026-11-20, from Leo's doodle: a grey road bending
  away, a colored (same color as driver's car) prism on it pointing up the road).
  - Done (2026-11-20; native_minimap.cpp, TECHNICAL.md "The minimap"): all of the below, driven by the HUD options' Map display
    (off/stationary/rotating) and Map Scale, NFS_MINIMAP=off for the game's
    and NFS_MINIMAP_SCALE on top; split screen and Android keep the game's map.
  - Road: light grey, with=1/12th of minimap, a darker grey thin outline each side.
    Height shown along it: lighter where the track is higher, darker where
    it is lower (the nodes' heights against the track's lowest and highest).
  - Cars: each a pre-rendered "prism" -- a pointed triangle, its tip the way
    the car faces. Its skeleton is an inverted Y (the tail of the Y at the
    tip) in a darker shade, and the three corners are joined by edges of the
    same dark shade; the areas between are lighter the further from the
    skeleton and the edges, for a pseudo-3D facet look (not a flat
    single-colour triangle). The player's in its colour (green in the doodle)
    and 1.25x the others' size; cops flash red and blue (as the cop lights).
  - View: the player's triangle always in the middle of the map and turning
    with the car; the map itself does not turn -- a fixed-orientation view of
    the track round the player, scrolling under it.
  - Behind: a translucent panel of the HUD's background colour with faint,
    lighter grid lines.
  - Frame: a corner piece at each of the four corners -- a pre-rendered
    asset, semi-translucent, metallic silver, to read as a metal corner frame
    part:
    darker along its outlines, thinner, with a slight shine over its inner
    part.
  - Placement: MUST move with the game's HUD layout as the game's own map
    does -- drawn into the rectangle the game works out for the map element
    each frame (sub_480910, the HUD's layout fractions), so the HUD options
    move it; an ini override (anchor, offset, size) may come later.
  - Scale: MUST be scalable, lke the game's minimap is.
  - Leads: the game's map is drawn by sub_48d4c0 from hudNative's `map` step
    (native_render.cpp; its helpers sub_48cb50, sub_48cc60, its state round
    0x792878-0x79289c, 0x7930fc, 0x79c10c-0x79c120) -- skip that call to
    switch it off. The track: the nodes at [0x5dd948], 0x24 bytes each, with
    their places (and heights). The cars: the race's list, position +0x98,
    forward +0xd8, cop +0x200 & 0x20. Drawn like the Now Playing panel
    (`drawOverlay`, native_now_playing.cpp).
- [ ] Lap delta on the HUD: +/-0.00 against the best lap at each split, green
  or red, in a panel like the Now Playing one (`drawOverlay`, the HUD's font).
- [x] Opponent list overhaul: same kind of background (grids etc) as mini maps
  and same corners as minimap. Opponent list doesn't just list Name, it also
  swtiches between name -> car -> optionally: AI personality, truncated to some
  letters. Opponents who are faster/slower are shown in red/green as before and
  relative times are shown the same way. Also there's a bug in it: whenever i
  try to position it with the HUD menu, it shifts itself up slightly (by 50-100?
  px).
  - Done (2026-11-22), to be tested on a phone: the list is the port's own
    (`native_standings.cpp`), the minimap's panel, grid and corners at its
    opacity, a row a racer with the place, the driver's name in the game's
    colour and the gap to the player in the game's own red, green or white, the
    name cycling with the car's -- its make's first three letters and its model,
    twelve characters in all ("Jag XK8"). The game's panel and rows are not
    drawn meanwhile. It sits in the table's own element and writes its rectangle
    every frame, so the HUD editor frames and drags the panel itself and the
    list cannot be drawn a drag behind it: the shift is gone. No personality
    column for now. `NFS_OPPONENT_LIST=off` keeps the game's (TECHNICAL.md,
    "The opponents' list").
- [ ] Opponent list small fixes: 4 silver cornersare fine. However behind the
  list, another additional metallic-like rectangle appears - remove it. Also
  scale it up by 1.175x and increase letter size by 1.2x. Also shorten card
  brands to 4 letters, not 3.
  - Partly done (2026-11-25), to be tested: the list is 1.175x, its letters
    1.2x, and a car's make four letters (`kListScale`, `kLetterScale`,
    `kMakeLetters` in `native_standings.cpp`). The extra rectangle is NOT
    removed yet: it is not the port's own panel (`draw` queues one navy
    rectangle and four corners), and the game's table and rows are skipped
    while the list is drawn, so it needs a look at a running race to find.
- [x] Rear view mirror: recently we increased ambience at night since night used
  to be too dark. However the rear-view mirror still shows what's behind me very
  dark, as if these changes have not been reflected on the rear-view mirror.
  - Done (2026-11-22), to be tested: the world's shader lifts the mirror's
    world at night as the whole-picture pass lifts the main view
    (`u_nightLift`; TECHNICAL.md, "Night").
- [ ] Digital speed gauge: implement a segment-LED-like gauge instead of current that glows green
  at night. It gets red near top speed.
- [ ] More modern car selection menu: magnifier glass for find with text field
  to filter cars by typing.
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

### Driving/Gameplay
- [x] Tire grip by surface: less on snow, sand and grass than on asphalt. Each
  terrain must have its own grip properties (not just more slippery/less
  slipepry) that have an effect on player - e.g. slow down, unstable driving,
  slippery on turns etc and each terrain will have one main grip propery and 1-2
  secondary properties. These properties should be so that they're easy to
  implement. These properties do NOT affect opponent cars so opponent AI can
  disregard the terrtain - they only affect player.
  - Done (`NFS_SURFACE_GRIP`): gently, for the player only -- drag, softer
    steering, a little slip kept on loose ground, a light shake -- by the
    share of wheels on grass, sand/dirt/gravel, snow or mud.
- [x] By default, make grip properties apply to opponents too (switch:
  NFS_GRIP_ON_OPPONENTS=1 by default)
  - Done: every car in the race feels the ground, their driving unchanged.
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
- [ ] More means/more effective stratgies of police to chase you; e.g. at higher heat levels; helicopter
- [x] Mark exhausts in the side view too (some cars have side exits).
  - Done: `tools/car_exhausts.py` marks in any of its three views -- from
    behind, from the side and from above -- each picking the body's surface along
    the axis it looks down (`pick`), with mirroring and middle-click removal
    working in all of them. (`pick` was also wrong before: it mixed the corners
    up, so a click only landed by luck.)
- [x] Torque drag: the curve under the pointer disappeared; it is a ghost now.
  - Done: while a point is dragged the original curve stays drawn faintly
    (`GHOST_ALPHA`) so what it is changing from is in sight, and the new curve
    is drawn over it.
- [ ] Car visual customization; vinyls (at least some simple ones, like stripes,
  stars, checkflag flags, tribals)
- [ ] Car visual customization; bodykits and spoiler and side vents, rims etc - these
  also change the performance/weight distribution/traction.
- [x] More immersive crashes: small vibration on crash with other drivers, even biger
  vibration on wall. Vibration depends on speed.
- [x] More immersive crashes: different sounds, sound depending on crash speed. 
  - Done: the crash as loud as the hit and pitched by it (`NFS_CRASH_SOUND`).
- [x] Make speeding more immersive, i.e. gently pull camera back on pressing
  acceleration button up to some small distance , pull back in when releasing
  it.
  - Done: the chase camera eases back up to 1.2 m by the throttle, and in
    again when let go (`NFS_CAMERA_PULL`).
- [x] If you tackle tail light and headlight emission, upon speeding if it's
  light, leave a few trailing headlight tracks with speeding.
  - Done: from 80 km/h every car's tail lights leave a trail of fading glow
    behind it, longer the faster (`NFS_TAILLIGHT_TRAILS`, 1); and a short
    streak under each lamp on the screen from 10 m/s (`NFS_LIGHT_TRAILS`, 1).
- [ ] Rack of achievements: collect all kinds of achievements; e.g. reach
  250/300/350 in each car (a long as it's below its top speed), do a lap of less than
  XX:XX  in track Y, end up first after being behind last driver for n seconds,
  n seconds of air time, not caught after XX:XX minutes of total hot pursuit
  gameplay, 1st in track X with car Y, each A-class opponents with C class car
  on normal/aggressive difficulty, not crash with walls/drivers for n seconds
  while going over 100 kph, etc. Each can have a badge and classification. 
  Other achievements you can think of too.
- [x] Flipping after ramps: often when cars drive over ramps of ground, they
  jump high. But they turn two twist soo much sideways in the air, causing them
  to often flip upside down and then having to reset the car. Twisting like that should be
  much harder to happen - possibly set twisting effect via a switch. Jump up is
  high but twisting sideways is annoying.
  - Done (`NFS_AIR_ROLL_DAMP`): in the air a car's roll dies away, every car.
- [x] Slipstreaming: slipstreaming (driving behind another driver) should be
  possible and emulate less air resistance, possibly by increasing acceleration
  (?). While slipstremaing a flickering faded icon bottom left shows up and
  showsthe slipstreaming time like XX.Y sec. Also add subtle visual cues, like
  'air line' trails left and right on player's only car that follow the car's
  path. Opponents can slip stream too and opponent AI knows it but it's not
  their priority. If slipstreaming AI is a lot of effort, just skip it.
  - Done (`NFS_SLIPSTREAM`, `NFS_SLIPSTREAM_TRAILS`, `NFS_SLIP_ICON`): the push
    behind another car, for every car; the air trails beside the player's car;
    and the icon at the bottom left with the time in the slipstream, white by
    day and pulsing green with a faint halo at night.
- [x] More car visual feedback based on actions; e.g. Slight body roll during cornering.
      Front-end compression under hard braking.
      Rear-end compression during acceleration.
      Suspension compression when landing after a jump.
      Small vertical movements when driving over uneven terrain.
      Different suspension responses depending on the vehicle. No need to re-do the
      physics here, just tilt, or vibrate the body kit slightly based on motion.
  - Done (2026-11-17, `NFS_BODY_MOTION`): discreet roll in corners, tilt on
    slopes and a settle on landing, every car, as drawn only (Bodies on their
    springs). Still to do: uneven ground and a response per vehicle.
- [x] Trees and lamp posts shouldn't be immovable; they should be able to be
  destroyed the same way signposts get destroyed and respawn after 10 sec.
  - Done: knocked down like the signs, falling slower, slowing the car by
    their mass, standing again after 10 s (`NFS_KNOCK_TREES`,
    `NFS_TREE_MASS`, `NFS_LAMP_MASS`, `NFS_KNOCK_RESPAWN`). Which objects are
    trees and lamp posts is guessed from their models' size.
- [x] More paint types; iridescent, glossy, chrome, matte. However when
  selecting paint > custom, you will need a UI arrow and list to choose it.
  - Done (2026-11-26): `NFS_PAINT` = `gloss` (default) | `chrome` | `matte` |
    `iridescent` | `candy` | `pearl` (`u_paint`, thrashrenderer.cpp;
    TECHNICAL.md, "The cars' paint").
  - Done (2026-11-26): the car screens' Effect row, under Color -- a button
    and "Select effect...", as Transmission's -- kept in nfs3hp.ini
    (TECHNICAL.md, "Adding an item to a menu screen").
  - Done (2026-11-26): the players' cars have the one chosen, every other race
    car its own each race -- gloss half the time, else one of the other five,
    evenly.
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
- [x] BUG: some cars like CLK-GTR have 3 entries or duplicates, remove
  duplicates. zip them and move them to /tmp first just in case i wanna
  re-import them. also modify the car import script to list /remove model(s)
  (for art files and gamedata). Particularly for CLK-GTR, one is plain (no
  decals etc) and 2 have racing vinyls, i wanna keep only of the vilyn ones and
  remov the plain. Datsun and Camaro are also duplicated and I think Lister too.
  - Done: `tools/import_car.py --list` prints every car with its code, ID and
    make/model and marks duplicates; `--remove` zips each folder to `--backup`
    (the temporary folder by default) and takes it and its `carorder.txt` line
    away. Removed: the plain CLK-GTR (`clk2`) and a second copy of the liveried
    one (`clk3`, `clkg` kept), the Camaro `chev` (`cama` kept), the Datsun
    `d24z` (`dats` kept) and the Lister Storm `lstm` (`lst2` kept) -- 49 cars
    down to 44.
  - Done again (2026-11-17), with the tool doing it: `--dedupe` finds every
    pair and keeps the copy installed first (the lowest car ID -- the game's own
    car where one of the pair is one), zipping the rest to `--backup`; 54 folders
    to 48 cars, 0 duplicates. Out: `cc5r` (C5R, `chev` kept), `rena` (Clio,
    `clio`), `clkg` (CLK-GTR, `merc`), `nfs3` (F50, `ff50`), `impw` (Impreza,
    `suba`) and `p206` (206 WRC, `peug`).
  - Still to do: the removed folders' showcase art and slides are in
    `fedata/art` (and their menus' entries), so a duplicate's picture can still
    be chosen for a slot the car it belonged to no longer fills.
- [x] Lift the limit of 50 cars for usable cars.
- [x] Remove airborne slowdown
  - Done (`NFS_AIR_SPEED`, on): off its wheels a car is dragged down by the
    game -- a jump costs speed the ramp never took. Each tick the speed it left
    the ground at is put back on its velocity (sideways and forward, the fall
    left to gravity), from `airSpeed` in `native_surface.cpp`; a hit in the air
    still loses what a hit loses, and on its wheels nothing is put back.
- [x] Aiborne improvements (`NFS_AIR_ROLL_CTRL`, `airRollControl`): current airborne roll left/right is completely
  disabled on its own. However the player should be able to manually control the
  airborne roll with the brake+turn left/brake+right right keys. The amount/ease
  of roll when doing it depends on car's mass
- [x] Police mod: call police backup when pressing H on a player - other cops
  spawn near u and chase him.
  - Done, to be tested (`NFS_COP_BACKUP`, 2; TECHNICAL.md, "Backup for the
    player's cop"): two cops are added to the race and wait off the road; H
    puts them on the road 50-100 m ahead of the chased racer for 20 s to ram it,
    then they wait again, ready 15 s later.
- [ ] Better weight distribution consideration in collision: most cars have the
  engine on the front so most of the weight (consider 3/4?) is distributed on the
  front. Some higher-class cars like ferraris and lambos and the A-class jaguar,
  the clk gtr etc have the engine on theback so it's the opposite. Traffic cars
  also have engine on the front. Question: should this only apply to cops? Would
  it cause too much cause on regular players (opponents ramming each other like
  crazy). Maybe we need a NFS_ switch for each?
- [x] Better control in the air - at least be able to turn left right slightly
  (not with as much control as the ground, with some damping)
  - Done (`NFS_AIR_STEER`, `airSteer` in `native_surface.cpp`): the player's
    car turns about its up axis by the steering while in the air, easing to
    0.9 rad/s at full lock over a third of a second, back to none when let go.
- [ ] Be able to select any number of laps (1-99), not just 2,4,8.
- [ ] Opponents choose always: one copy of player's car and game's default cars.
  They should also be able to choose from added cars (given that class
  restrivtions are repsected)
  - Done (2026-11-25), to be tested: the game's opponents' lists took only
    retail cars (an ID under 50) and the player's. `NFS_OPPONENT_CARS` (on)
    takes any car of the class the game lets an opponent drive, added ones
    too, and the first opponent is always a copy of the player's car
    (`opponentCarListed`, `opponentCarDrawn` in `native_ai.cpp`; TECHNICAL.md,
    "The grid"). Added cars still out, by their own data: 35z1, 911t, clio,
    gt90, peug, attc (no opponent flag), clkg, ftes, tf40 (barred), pmf1 (cop).
- [ ] misbehavior: since air control got better, now when a car is toppled
  sideways, is still drives but very slow, doesn't reset but keep driving. i
  know it's against physics but when a car is in two sideways wheels, it should
  have some artificial gravity to bring it back to 4 wheels. To be more precise:
  if two or more wheels lose contact with ground and the sideways tilt is close to 90 degrees
  (around 70 to 90) roll it back to the ground smoothy so all 4 wheels make
  contact. If it is moving too slow (<60kph) on two or more wheels of contact and it's toppling ( >
  90 degrees between base of car and horizon) for more than 0.5 sec, auto-reset
  it (like pressing r key).
  - Reworked (2026-11-20, `NFS_SELF_RIGHT`, 1; 0/off, up to 3 stronger), to
    be tested: the rules (65-120 degrees rolled back at a set rate, the roof
    reset) are gone; every car has a soft gyroscope instead -- a spring and a
    damper on its spin towards upright, near nothing on the road's slopes,
    full on its side or roof (TECHNICAL.md, "Cars right themselves").
- [ ] Gimmicky but fun: windshield wiper + graphic that wipes off snow/raindrops
  from screen.
- [x] More realistic tire smoke: tire smoke particles and color area great, but
   tire smoke shouldn't spread as rise as it does now - it's
  supposed to be kind of heavy and fall on the ground pretty quickly. Also it's
  generated either at high RPM when car is still or barely moving (e.g. start line, slamming the 
  acceleration at low speed), whenenever the games plays
  the time squeek sound (it's probably easy to figure out the branch for it), 
  or whenever tire marks are generated. It also takes a while to disappear (if
  it hasn't hit the ground) and gradually disappears by 6 sec after being
  generated. Density look of smoke (not necessarily number of particles - be
  careful since way too many particles could drop perfomance) depends on either
  (whatever is easier to implement): decelleration mangitude + turn sharpness OR speed
  and break duration - we have different scales depending on speed - [0, 50],
  [50, 100], [100, 150], [150, 200], [200, inf] kph and duration of braking [0, 1],
  [1, 2], [1,2], [2,4], [2, inf]. Choose the easier to implement approach.
  - Done: the smoke is heavy now -- it leaves the tread with almost no upward
    speed, drags hard, falls and lies on the road, and is gone in 6.5-8 s from
    being made (fading gradually over its last seconds). Its life, size and
    height-to-width vary a little from cloud to cloud, and the gap between two
    clouds is 3-6 ticks a car. It comes off every piece of tyre mark
    (`tyreMarkSmoke`, from `skidLaid`), a wheel spun up at low speed, the
    player's brake and handbrake, and the game's own kind 6. Holding its speed
    for a second while smoking switches a car to the drifting clouds: they
    start smaller, billow instead of falling, and grow unevenly to saturation,
    about 1.5x as wide and 2x as tall as the ordinary ones. Its look is the
    speed + braking-duration table -- 0-50/1 s, 50-100/2 s, 100-150/2 s,
    150-200/4 s, 200+/4 s, with a third at once -- and the throttle or the
    slide's sideways drag where there is no brake (`throwSmoke`, `tyreSmoke`,
    `native_particles.cpp`; `NFS_TYRE_SMOKE`).
- [ ] BUG: before race begins, right before counting down 3,2,1 before 3, one
  entire frame gets filled with a single color.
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
- [ ] Think about nitro thrust (high depretion rate, bigger acceleration )vs duration
  (low depletion, smaller acceleration) trade of confugrable via a NFS_ switch.
  Follow up: be able to configure it from a slider in the peformance tuning of
  each car.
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
- [ ] Instead of day night , be able to select time of day via a slider. The
  time of day modifies sky's color, sun position, etc. Doesn't have to be too
  complicated but just be impact. You already have day and night so you might be
  able to figure it out.
- [x] Nitro misc: near misc replenishment: near miss = over 60 kph (vectorial)
  velocity difference between driver and trafic => 15% replenishment.
  replenishment rate (for current nitro mechanics for driver only) should be 10%
  slower. Also the current nitro mechanics should correspind to an 'endurance'
  preset. There's also a 'Power' preset which makes depletion 30% faster but
  gives you 40% more acceleration. Nitro acceleration works different for each
  class of cars: class A: unchanged, class B: 85% of current acceleration boost, class C: 70% of current.
  UI: in performance turning menu, add an item (see TECHNICAL.md on how) that
  has a slider which selects anyhwere between Endurance and Power.
  - Done (2026-11-27), to be tested: a pass of a traffic car at 60 km/h or more
    of velocity difference, within 3 m across and 5 m along, touching nothing,
    puts 15% back; the slipstream's, drift's and jump's are 90% of what they
    were; the current nitro is the Endurance preset, Power (0 to 1,
    `NFS_NITRO_PRESET`) empties 30% faster and pushes 40% harder; class B's push
    is 85% of A's and class C's 70%, the opponents' too; a bottle holds 7% more.
    The slider is on the Car Tuning screen after Tires, whose sliders went up a
    row to make room -- the layout is untested by eye
    (`kNitroRow`, `nitroFrame`, `nearMisses`, `nitroClassScale`; TECHNICAL.md,
    "Nitro").
- [ ] Instead of the classical opponents like Mulligan, Wild One, etc, have a
  large number of opponent names and each name has its own AI personality
  (uniform distr of personalities) and in each race we chose randomly one of
  those names to race with.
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

### Music/Sound
- [x] Sound quality is great and sound works well but volume is still too
  low/supressed.
  - Done: the plain limiter gave most of the lift back (a race is wall-to-wall
    peaks); now the peaks are rounded off and a look-ahead limiter catches the
    rest (`NFS_VOLUME`, 1.8 by ear).
- [x] In a brief popup on the bottom left whose visual style is consistent with game, show
  cyrretnly plating song when it starts and then slide the popup away.
  Background same as HUD background, on the let there's the nfs icon attached
  that's found also in main menu when selecting single play, two player, hot
  pursuit, etc, song is like: <artist: yellow letters> - <song: while letters>
  and around the popup there's yellow glowing outline. The popup 'slides in' and
  'slides out'.
  - Done: a second into the race the panel slides in from the left -- the HUD's
    navy, a yellow glow round it, the NFS emblem of the HUD's own art
    (`hud98.fsh`), the artist in yellow and the song in white in the HUD's font
    (`cp16bi.ffn`) -- stays 5 s and slides out (`NFS_NOW_PLAYING`,
    `native_now_playing.cpp`, `ThrashRenderer::drawOverlay`).
- [x] Music control: what tracks play in game, skip current track button.
  - Done: skip to the next song, `]` by default, bound under Controls (Next
    song; the list scrolls now, a triangle at either end), the panel showing
    it (`NFS_NEXT_SONG_KEY`).
- [x] Radio: be able to add your own music tracks in races. Add them in a game folder, e.g.
  USER/MUSIC folder at the root. The user can just drop mp3s and the game can
  parse them (artist, song if tagged , else <artist> <separator like -> <song>)
  and play them during races.
  - Done: `USER/MUSIC` beside the game's data, `*.mp3` in it, read at every
    race and played in the race's music channel -- the game's volume, pause
    and reverb with them -- in a shuffled order, shuffled again every round
    and every race (`NFS_RADIO`, `native_radio.cpp`). minimp3 decodes them on
    the sound thread; the names are ID3v2's, else ID3v1's, else the file's own
    "Artist - Song" (`native_radio_tags.cpp`, `tools/radio_checks.cpp`). The
    panel names the track, `]` skips to the next of them.
- [x] Crash sounds by how hard the hit was; metal scraping rising with speed.
- [x] Wind roar at speed: the air ripping past the car, louder with the speed,
  echoing in tunnels as the game's own sounds do.
  - Done (2026-11-19, `NFS_WIND`, 2; 0/off, up to 3):
    made in the mixer from noise -- no loop, no seam: a deep rumble and a low
    band of rushing air (120 to about 380 Hz with the speed), no hiss, slow
    shallow swells -- from 80 km/h (silent) to 300, the player's speed; added
    before the race's reverb and sent into it as wet as the game's channels
    are at the time (`addWind`, `native_mixer.cpp`).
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
- [ ] Expand track limit/figure out how to add new tracks.
- [ ] Figure out how to copy and modify an existing track (and its .col map) to
  generate a new one


### Career mode
- [ ] Add one more game mode other than single player, hot pursuit, etc called
  Career. There we race, unlock cars, earn money, get body damage on car, fix
  car, etc.

### Performance
- [x] Car vertex lookups: every batched vertex scanned all of the frame's car
  ranges (up to 256) to find it was the world's. Pages of guest memory the
  ranges lie on are marked now and a vertex on none is rejected at once, same
  answers (`s_carPages`, `native_vertices.cpp`; ~7 ms to ~1.4 ms a frame in a
  synthetic 160-range, 40k-vertex test -- to be measured in a race).
- [x] Races take quite long to load by defaul. Find out if you and reduce
  loading times by caching anything etc.
  - Done (`NFS_FAST_LOAD`): the loading picture's flips were each held to the
    frame rate; unpaced and mostly not drawn, Atlantica loads in about 0.3 s
    here instead of 13.5.

### Infrastructure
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
- [ ] Asset extractor (roads, signposts, lamps including emmission, buildings, etc) and re-injecter. Figure
  out a way to export assets and view/edit them in a tool, or add custom assets
  and place them in locations in games. 3D model (such as for cops etc) extractor.
- [ ] Create a track editor tool which can: edit/remove track blocks to design
  the road, add textures, objects, etc with live preview.
- [ ]  Make a way to convert 3d models .obj files into game environment ones OR 
  directly proceduraly make models and insert them.
- [x] Car tool: drag the torque curve, rebuild the AI's acceleration table on Save, see the
  acceleration the tune makes as you drag.
  - Done: on the editor's torque chart each of the curve's 41 points is a mark to
    drag (`CurveDrag`), and the box below Save says whether Save rebuilds the
    game's ACC acceleration table from what was tuned (`derive_tables`), its
    level anchored on the car's own figures so an add-on's optimistic engine data
    cannot hand the AI an impossible table. Fixed with it: `car_perf.py derive`
    refused any car whose ACC section is not 14 numbers long (an add-on's can be
    a whole 98-sample curve -- `clkg`'s is), so `write_accel` now fills each
    section to its own length.
  - The acceleration chart shows the game's table solid and the tune's own curve
    dashed over it -- for a car with unsaved edits only, since the model's curve
    and EA's differ even on an untouched car and drew dashes on every car in the
    list (and left them after Cancel) -- live while a point is dragged (the two charts are frozen and
    the moving curves drawn over them -- under 5 ms a step, where drawing the
    charts again was over 100). Both meet exactly after a rebuild, which is also
    the check that the preview and Save agree.
- [x] Peformance curve and other stuff like transmission visualizer based on the data of each car model
  - Done: `tools/car_perf.py report` (`tools/car_report.py`): a sheet per car
    (torque/power, gearbox, push in each gear, acceleration, specs), every car
    compared, and a CSV.
- [ ] Figure out how a track is made, what its files consist of (partially done)
  and build a tool in python which can design a track, e.g. build a road, the
  texture and objects and sounds around it. 
- [x] Port tracks from Need For Speed: High Stakes (`nfshs/.../data/TRACKS`).
  - Done: `tools/port_track.py NAME [--slot N] [--out DIR] [--borrow N]
    [--force]`. The FRD is converted (High Stakes' layout read, this game's
    written: road vectors, block headers and payloads reordered, 13-byte
    polygons to 14, per-polygon road vectors collected into each block's list);
    the road's objects (`.CAN`), heights (`HEIGHTS.SIM`), textures (`TR0.QFS`)
    and sky (`SKY.QFS`) are the same formats and are copied; the four `TR*.INI`
    become the four `.hrz` files, key for key -- Hometown's horizon comes out
    with this game's own numbers. Nine of High Stakes' nineteen tracks are this
    game's own (`trk000` home, `trk005` Lost Canyons, `trk006` Aquatica, ...;
    the art table at `0x559620` and one-for-one road-vector counts), so
    `--slot N --force` replaces the retail track in place. Every conversion is
    read back with this game's layout and index-checked.
  - Fixed on the way: **High Stakes' world is this game's divided by 1.3**. The
    same road vectors in the same order, the same block centres, heights 1/1.3
    -- `HEIGHTS.SIM` x 1.3 is `simhts.dat` to float noise on all nine shared
    tracks. Everything converted is scaled by `SCALE` now; before that the
    ported tracks sat 23% small under this game's cars.
  - Undone by the tool itself: the first write into `gamedata/tracks` takes
    `gamedata/tracks-default.tar.gz` (the tracks as shipped, verified byte for
    byte against the copy taken before any port) and `--reset [SLOT ...]` puts
    them back -- every file of every slot, and away with any track that is not
    the game's -- with `--status` to see how each slot stands and `--dry-run`
    to look first.
  - Left: **collision**, and it is portable. `trNN.col` is `COLL` v11: a texture
    table, a struct3D of collidable meshes, object tables, and a road-vector
    table -- 36-byte records, one per slice, the same count and order as High
    Stakes' own road vectors at 1.3x (959 for Hometown). The road half is
    therefore a re-encoding: `refPt` as 16.16 fixed, the three vectors as
    signed bytes x128, `leftWall`/`rightWall` as 16.16 but *not* High Stakes'
    walls x a factor (this game's is High Stakes' + about 3.4, +-0.7, so a
    generator wants the road's own width instead). Still to do: calibrate the
    walls, map the texture ids in the texture table (same numbering the
    polygons need), and build struct3D meshes from High Stakes' FRD objects.
    For the nine shared tracks `--borrow` is exact and is the default.
  - Left: the ten tracks this game never had (Coastal, Snowy, Hills, Park,
    France, Germany, UK, GT1-3) have no slot the menus offer: slots 9 to 13 are
    empty in the exe's art/place tables, but `location.mnu`'s `tracks` list is
    filled for nine, so showing a tenth needs the menu and its art.
  - **Fixed (2026-11-18): the FRD's opening word.** Every retail track opens
    `0x0135` then `0xbeef`; every High Stakes one `0x0058` then `0xbeef`. Keeping
    High Stakes' made the game load *no* track at all -- a race that came up
    with `[VIEW] 1 blocks`, default fog, every bot `d0`, then fell back to the
    menu and crashed there on `slides/-1_00.qfs`. The converter now writes
    `0x0135`.
  - **Crashed (2026-11-18)** on the first drive of ported Aquatica, and the
    likely cause is found: High Stakes' repeated objects (its per-block
    `polyobj` list) index the polygon banks that are HS's *extra* chunks 7 to
    10 -- which this game keeps as the four `polyobj` chunks per block, and the
    counts match exactly (HS `[28, 0, 10, 0]` to this game's 28, 10) -- and the
    converter was writing those banks empty while keeping the indices. Left out
    by default now (`--repeated-objects` to put them back); what is still
    missing is how HS splits a bank between its objects.
    `--road-only` / `--skip objects,textures,sky,heights,hrz` bisect a port that
    will not load. Ruled out on the way: texture ids (HS and retail Aquatica
    use the same 93, max 147), the polygon filler byte (retail's is 0xF9
    throughout, which is what is written), the polyobj record stride (20 bytes:
    all 120 block centres of the converted track land on the retail ones).
  - Unverified: no race has been driven on a ported track yet -- whether the
    renderer wants High Stakes' four dropped scenery chunks, whether its texture
    numbers land on the right pictures, and whether its roadside objects come
    out as the right ones: Hometown's first block asks for object kind 7 in High
    Stakes and 9 here, though the `.can` catalogues are the same file byte for
    byte.

- [x] The exhaust marker crawling on a heavy car -- the Chevrolet Corvette C5R
      (`chev`, 5282 faces) of a car that answered quickly (2026-11-18).
  - Done: a car of more than `HEAVY_FACES` (1200) is drawn as **one picture a
    view** instead of a `PolyCollection` of every face, the colours off
    included (`textured_view` takes `texture=None` and fills the body's grey a
    face at a time). The Diablo's 720 faces still go face by face, edges and
    all.
  - `NFS_TOOL_HANG=10 python3 tools/car_exhausts.py chev` dumps a stack every
    ten seconds if it still stops answering, so the next report says where.

- [x] Bug: the car lists were cut off at 50 cars (the rest blank) and a car
  past the 50th place came up as a traffic body (2026-11-28).
  - Done: car names past the fiftieth got text numbers other text owns, so
    their rows were blank (`carTextId`, `car_slots.h`: 0x7bd + place for the
    first fifty, 0x940 + place - 50 after); and the model loader sent every
    number from 50 on down the traffic folder (`sub_42c950`,
    `tools/apply_car_model_path.py`); the race summary's blank car name
    (`sub_439250`, `tools/apply_car_name.py`). Tested.
  - Not done: the same 50-and-up split is in many other places of the game's
    code (78 compares with 0x32/0x31); anything else wrong with a car past
    the 50th (sound, wheels) is one of those. TECHNICAL.md, "Up to 256 cars".
- [x] The multiplayer class list (None, A, B, C) drew its rows black
  (2026-11-28): an enabled cascade is not drawn greyed any more
  (`tools/apply_cascade_colour.py`).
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
- [x] `car_perf.py`: handling parameters (`handling`, `edit_handling`) and a
  car's class (`class`, the Class box in `edit`) (2026-11-28).
