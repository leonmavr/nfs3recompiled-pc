# NFS III: Hot Pursuit — Android: technical details

An Android port of the static recompilation of **Need for Speed III: Hot Pursuit**.
The original 1998 Win32 x86 executable is translated into portable C++ that runs
on a virtual x86 CPU, with the Win32, DirectDraw, DirectSound and Glide 2x
calls it makes reimplemented on top of SDL3 and OpenGL ES. DirectInput is not
reimplemented: the game's controls are native, and ask the port's own pads,
mouse and keyboard directly.

Based on [motor-dev/nfs-recompiled](https://github.com/motor-dev/nfs-recompiled),
which does the recompilation itself and targets desktop. This project adds the
Android target: a launcher, touch controls, gamepad handling, widescreen races,
and a number of fixes in the Glide layer that only showed up once the game ran
on a phone.

NOTE: the Android implementation is not meant to be modified. In this repo, the
PC port only is maintained. Android serves only as a reference for
recompilation. Features are exclusively implemented in the PC version.

## Game data you supply

The executables are in the repository, as upstream, so a clone builds and runs
as-is. The game content is not: bring `FEDATA` and `GAMEDATA` from a retail disc
of the 1998 release — the Europe "Sold Out Software" disc is known to match, and
a CD image works. Copy both folders somewhere writable and clear the read-only
attribute, or the game cannot write its settings and saves. That folder is what
you import in the launcher.

`install.win`, the table of data paths the game reads before anything else,
comes from the installer rather than the disc. The Android build packages the
copy at `android/app/src/main/assets/gamefiles/install.win`; for a desktop run
put it next to the game data. `tools/make_install_win.py` regenerates it and
documents the format, reverse-engineered from the executable. So a complete
desktop game folder is `fedata/`, `gamedata/`, `install.win` and the four
executables from `nfs3hp/`.

## Playing on a phone

The game's data is imported once, from a folder holding `FEDATA` and
`GAMEDATA`, a ZIP of them, or an image of the disc: an `.iso`, or the `.bin`
(`.img`) of a BIN/CUE pair, read in place (`DiscImage.java`: ISO 9660 in
2048-byte sectors or whole 2352-byte MODE1/MODE2 ones; the CUE sheet is not
needed).

Android 8.0 or newer on a 64-bit ARM device (ARMv8, arm64-v8a) with OpenGL ES
3.0. Testing happens on Android 13, and
Android 10 was confirmed by a tester; 8 and 9 install but have not been played
on yet.

1. Put the game data folder on the device, e.g. `/sdcard/nfs3-og`.
2. Launch the app, import that folder, make it the active data set.
3. Play.

An import leaves the game ready for a phone: the gamepad control set (see
Controls), View Distance at Full, races at 1280x720 and a HUD arranged for a
phone — the standings and the maps in the corners rather than under your thumbs
— are written into its `config.dat` once, as the last step. Data straight off
the disc has no `config.dat` yet — the game makes it the first time it runs —
and gets the same at that first start. From then on the file is the player's,
and the game's own Heads Up Display screen rearranges it.

A race also starts sooner than the original's: the game used to copy the whole
of the track it was about to play, 7 to 14 MB, into a file of its own and play
from the copy. That was for a 1998 CD drive; here the track is played where it
lies.

The launcher holds what the game cannot ask for itself: **Controls → Touch** (the
on-screen controls, their layout editor, the key each one sends),
**Controls → Gamepads** (which pad is which player, Analog or Digital for each,
the key each button sends), **Controls → Force Feedback** (where the game's
effects are felt: off, the phone or the gamepad) and **Display** with **Screen
adjustment** (orientation, frame rate cap, gamma, brightness, contrast).

The menus carry no buttons of the port's at all: a finger works them as a
pointer, and the system's own back is the game's Escape. When the game asks for
a name, a tap on the line being typed in brings up the phone's keyboard and a
tap beside it puts it away; a box opened from a pad brings the keyboard up at
once, and with a real keyboard connected it never comes up. A tap on the
player's name beside its tab opens the same box. A pad's buttons follow the same
two worlds — the racing set while a race is driven, confirm and back everywhere
else.

The first screen's **NFS Web Site** button opens **Options** instead, the way
the race screen's Options button does, so the options are a tap away from the
start. The game reads the port's version of `MENUS/SETUP.MNU` in place of the
imported one (`src/nfs3hp/menu_data.cpp`, as for `MAINSPLT.MNU`): that button
takes the race screen's text and `nextmenu=options`, and loses its codelink, by
which the screen's code (`sub_452f80`) would otherwise make it open the web
site again. The imported data is left as it is.

### Controls

The game always sees two joysticks, `NFS Gamepad 1` and
`NFS Gamepad 2`, each with two axes: X steers, Y carries both pedals — the right
trigger pulls it up to accelerate, the left one down to brake. Gamepad 1 is
where the touch controls steer and accelerate too. Every other button arrives as
a keyboard key, chosen per button under Controls → Gamepads → Buttons: player
1's from the first pad, player 2's from the second.

*Gamepad ON* writes a matching control set into the game's
`fedata/config/config.dat`, backing the file up first, and the description of
both devices with it — the game regenerates every binding whenever the saved
device list differs from what it finds. *Default in game* writes the game's own
keyboard defaults instead. Those put split screen's second player on keys the
first pad's buttons send, so while a split-screen race runs on them the pads
send nothing but Escape.

Each pad is set to *Analog* or *Digital* under Controls → Gamepads. Analog is the
above: the stick steers, the triggers work the pedals' axis. Digital drives a
race as a keyboard does, and only a race — the menus are the same either way:
the D-pad steers left and right, D-pad up and the right trigger accelerate,
D-pad down and the left trigger brake (a trigger counts as held from a third of
its travel), and the stick does not steer. Each of those sends the player's own
key, and the control set binds it: player one's are the keys the touch
controls send, so a digital first pad is written as the set the on-screen
controls drive with when there is no pad; player two's are End, Page Down, Home
and Page Up — the keypad's 1, 3, 7 and 9 to the game, which hands those out in
its own split-screen defaults — bound for split screen's second player while
Gamepad 2 is digital. The game sees keys steering and steers them its own way,
easing to full lock and back, in a single race, split screen, a network race
and a replay alike. The launcher rewrites the set as the game starts whenever a
pad's setting changed. The two players never share a key: the second pad never
sends one of the first player's, so its D-pad's arrows, which steer player one
whenever player one drives on keys, stay quiet in a race.

On screen, the game decides which controls are up. In a race: two steering
buttons, the pedals and the rest, and the steering buttons turn the wheel the
way the game's keyboard steering does, easing to full lock and back, while a
pad's stick stays analog. In the menus a finger is the game's own pointer: a tap
clicks where it lands, resting still for a quarter of a second presses and
drags, and a swipe clicks nothing; no controls stay on screen. The layout
editor shows the controls exactly where the game puts them.

The phone's back button or gesture is Escape, in the menus and in a race; with
the on-screen keyboard open it closes the keyboard. A real mouse moves the
game's cursor to its own pointer and clicks with its buttons, races included.

### Vibration

The game's own force-feedback effects are implemented
(`src/lib/forcefeedback.cpp`) and translated to rumble. Only
the first force-feedback device gets them — Gamepad 1 or the phone — so Gamepad
2 never vibrates. Where they are felt is one choice under Controls → Force
Feedback: *Off*, *Phone* or *Gamepad*, never the phone and a pad at once. A pad
plays the game's jolts, road and engine; the phone plays jolts, the engine by
its revs, and how hard the car corners. How strong a pad plays is set in the
game's own Force Feedback menu. The choice takes over from the two switches
0.76 had, one under Controls → Touch and one under Controls → Gamepads: the pad
if its switch was on, otherwise the phone if its switch was. Nothing vibrates on
a button press.

### Widescreen races

Options → Graphics → Screen Size offers 1280x720, 1600x900, 1920x1080 and
Dynamic Fullscreen beside the original 4:3 modes, and the choice survives a
restart. Dynamic Fullscreen fits the race to the screen it runs on, whatever
its shape -- 16:9, 20:9, a tablet's 16:10 -- with no bars: its height is the
screen's up to 1080 and its width the screen's proportion of it, worked out
again as each race opens its mode, so a foldable opened or shut between races
gets its new shape at the next one (during a race the picture keeps its shape
between bars). Its size is in the Voodoo2 driver's mode table's last entry
under a resolution id of the port's own; the settings keep a marker for it
rather than a width (`src/nfs3hp/dynamic_fullscreen.h`), and a fresh import
starts with it. A race then
opens the view sideways instead of stretching it: the vertical angle stays what
the game draws and the horizontal one widens with the screen, in every view —
chase and in-car, the mirror, both halves of split screen. The menus stay 4:3;
only the race switches mode, and its loading screen is shown at 4:3 in the
middle, between black bars.

The HUD keeps the proportions it was drawn with: frames, text and the points on
the map are sized as on the 4:3 screen that fits, and the gauges drawn as
pictures keep their shape. The layout saved in `config.dat` is never touched, so
a 4:3 mode looks exactly as it did. The HUD editor frames each element by what
it draws, so a line of text can stand next to a gauge or at the edge of the
screen. The in-car cabin fills the width at its own proportions, centred, with a
little of the roof and the dashboard's lower edge cut off.

`NFS_WIDESCREEN=0` takes the wide modes back out wherever an environment
variable can be set — the launcher does not set this one.

View Distance at Full draws the whole track out to the far distance in every
mode, split screen and night included, as the Modern Patch does; the other
settings keep the original distances.

Alpha intensity in Advanced Graphics works here as well. The original applies it
only on its Direct3D driver, so on this one the slider used to move and change
nothing.

### Full colour

The picture is drawn with eight bits a channel, races and menus alike, with no
dithering. Textures that are 32-bit on the disc stay 32-bit: most of the cars'
paint, the HUD, smoke, lights and sky, and the menus' track pictures, car
comparison and logos. The original let only its Direct3D drivers take them and
shrank them to 16 bits for a Voodoo2; here the Voodoo2 driver takes them too
(`tools/apply_full_colour.py`), so Screen Size reads "x 32". Art that is 16-bit
on the disc — the track surfaces and most of the menu backgrounds — stays as it
is. `NFS_TEXTURES32=0` goes back to 16-bit textures.

### Texture filtering and the road's grain

The game hands every texture to the Glide layer as a single level -- the
track, the cars, the sky -- so far-off surfaces were sampled from the
full-size picture: the road's markings broke into blocks towards the horizon
and the road and fences shimmered as the car moved. The levels below are now
made as each texture is uploaded (`ThrashRenderer::upload`): opaque 565 ones
by the GPU, those with alpha on the CPU with each colour weighed by how
opaque it is, since a plain average takes in the black of the see-through
texels and left smoke and cut-outs with dark specks. They are sampled
trilinear with 8x anisotropic filtering (`NFS_ANISOTROPY`, at most what the
GPU offers). Chroma-keyed draws still filter by hand from the game's own
level. `NFS_TEXTURE_FILTER=0` is the Voodoo's sampling again.

**The key colour is per picture, not per frame.** Glide's chroma key is state
the game sets as it changes material, and its pictures do not agree on one
colour: the cut-outs are keyed by black, the weather's drops
(`gamedata/render/pc/weather.fsh`, 565 texels with a blank 0x07e0 green round
them) by green. The port used to key a whole frame by the last value set, so
every picture but that one drew its blank background as a rectangle over the
view. Each batch now carries the key in force as its triangles were queued
(`Batch::chromaKeyColor`, `setChromakeyValue`), and the shader is given it per
batch. A 565 texel's byte is compared both as its 5 or 6 bits shifted up (0 to
248) and scaled to 0 to 255, since the game's keys come in one of the two
(`keyed()`). `NFS_CHROMA_TRACE=1` prints each colour the game keys out, once.

Over that, the road and the ground get a fine grain (`NFS_ROAD_DETAIL`, 0.35):
a tiling 256 x 256 noise made at start, read in each surface's own texture
coordinates at eight to a texture, and lightening or darkening it by up to
that much. Its mipmaps average it to grey, so it fades by itself with
distance. It goes on the solid, wrapped, depth-written surfaces -- the
track's, not the HUD's, the sky's or a cut-out's -- and never on a car: the
cars' vertices are noted as `sub_49da30` lights them each frame
(`native_vertices.cpp`), and THRASH's drawing (`native_thrash.cpp`) marks a
triangle whose first corner is one of them (`ThrashRenderer::setCarSurface`).
`NFS_ROAD_DETAIL=0` leaves it out.

The rest of the world -- walls, buildings, trees, fences, grass, rocks, all
of it depth tested but not a car and not the road's grain -- gets the same
noise, finer and fainter (`NFS_OBJECT_DETAIL`, 0.3), at two to a texture and
on its opaque texels only, so smoke and glass are left alone. The track's
textures are 64 x 64 (1555 on the disc), stretched over a whole wall or
hillside, and where one is seen larger than it is -- a texel bigger than a
pixel -- the GPU's bilinear melted it into a cross-hatched blur. There the
shader draws it Catmull-Rom instead (`sharpTexture`): the sixteen texels
around the point in nine bilinear reads, the overshoot clamped. Where a texel
is a pixel or smaller the GPU's own levels, trilinear and anisotropic, are
the better filter and are kept, with the two blended across the step.
`NFS_TEXTURE_SHARP=0` is bilinear again. Ground seen at a grazing angle is
magnified across and shrunk along at once, so it stays on the GPU's
anisotropic filtering. The grain leaves out what is added onto the picture
(blending off, which is additive here) -- the headlights' pool, the glows: a
grain over light lay on the road at night as a white noise.

### Haze, glow, colour grade and anti-aliasing

Five effects on a race's picture, each on by default and off with its
variable set to `0` (or `off`): `NFS_HAZE`, `NFS_BLOOM`, `NFS_GRADE`,
`NFS_AA`, `NFS_EXPOSURE`. The menus are never touched.

**The menus' edges** (`NFS_MENU_SMOOTH`, on; 2026-12-26). The game draws its menus, their
turning car and track map too, as a picture of 640x480, which was stretched over the window: at
3072x1728 each pixel a block of 3.6, and stairs on every slanted edge. Now they are drawn into a
target of their own (`menuFor`, `thrashrenderer.cpp`), up to the size of the window's picture and
at most 1200 lines, with four samples a pixel, and that is what the present shows
(`Renderer::m_shownTexture`). SMAA is not used there: it smears the lettering. A number is
another most (`960` is cheaper, `4320` the window's own size on any screen); `0`/`off` is the
640x480 picture. On an Intel UHD the car screen took 8 ms of the GPU before, 12 at 1600x1200, 23
at 2304x1728. The flat pictures are bilinear with each texel weighing by its alpha (`u_flat`),
as what is cut out of them is black and left a dark line along the cuts; and a piece reads
nothing outside itself (`markFlat` puts its corners into `carPos`), or a letter's neighbours in
its sheet showed as slivers beside it.

**Haze.** The fog was worked out at each corner and mixed into one flat
colour. Now, for fogged draws blended over the picture, it is worked out at
each pixel from that pixel's own 1/w (linear across the screen, so exact), and
it fades into the sky behind the pixel rather than into the flat colour: the
sky as the frame drew it before the world (`takeSky`, a copy of the
framebuffer at the world's first draw, with its levels), read blurred at the
pixel and brought back from the gamma the picture went out at. Far hills take
the sky's own colour where they meet it. Additive draws keep the old fog: haze
added onto the sky only brightened it. `NFS_HAZE` takes a number for how far
towards the sky, 0.8 by default. The sky is what was drawn flat before the
world; a frame that drew none -- under a ridge or in a tunnel the game leaves
it out -- keeps the last sky taken, where it took the cleared picture before
and the haze round the car went dark blue for as long as it was under (Lost
Canyons, 2026-11-21). `NFS_HAZE_TRACE=1` says when a frame drew none.

**Height fog** (`NFS_HEIGHT_FOG`, 0.7; up to 1, `0`/`off` none). The game's
fog goes by distance alone, as if the air were as thick everywhere; now it is
as thick as the air it looks through, the air thinning by e every
`NFS_HEIGHT_FOG_SCALE` metres up (50; 5 to 1000). A ray from the eye to a
point h above it sees (1 - e^-x) / x of the air at the eye, x = h / scale, so
a valley or the low ground off a pass, below the camera, fogs more and a peak
above it less. The fog is taken as a depth (1 - fog = e^-depth) and that
depth scaled, between half and two and a half times, eased towards the game's
by the setting: what the game fogs whole, the end of the view, stays whole,
so nothing pops in sooner. The pixel's height comes back from its 1/w through
the projection, as the headlights' place does, against the world's up in the
view (`u_level`): which world axis is up, and which way, is found once from
the player's car standing on its wheels (its up within some 18 degrees of
the axis) and kept, as the car's own up leans with every slope
(`noteSun`, `glide2x::level`). The main view's world only, not the mirror's.

**Night.** The game's night tracks are lit by little but the headlights. The
whole-picture pass lifts the darks at night, a gamma of 1 / (1 +
`NFS_NIGHT_LIGHT`) (0.6; up to 2, `0`/`off` none), the part it adds a little
cool, as moonlight, before the lamps' halos and trails. The rear-view mirror
is drawn after that pass and stayed all but black, so the world's shader gives
its world -- what writes depth once the HUD has begun -- the same lift
(`u_nightLift`, 2026-11-22).

**The whole-picture pass.** As the HUD begins -- the same moment the wet
road's reflection is taken -- the picture is copied and drawn back over itself
(`postProcess`), before the HUD and the mirror go on top:

- Anti-aliasing (`NFS_AA`): SMAA by default, FXAA on Android, either by name,
  `0`/`off` for none. SMAA 2.8 at its High preset (Jimenez et al., from its own
  shader source in `third_party/smaa`, MIT): three passes before the
  composite (`runSmaa`) -- the edges found by luma (RG8, cleared first, as the
  pass leaves a pixel with no edge alone), the weights each edge blends its
  pixels by, looked up in its two tables (`AreaTex`, 160 x 560 RG8, filtered;
  `SearchTex`, 64 x 16 R8, not), both uploaded as they are, their first row
  first, as the shader reads them, and the picture blended by those weights,
  which the composite reads in place of FXAA. Its shaders are its own source
  with `SMAA_GLSL_3` behind the preamble, the same under GLSL 4.00 and GLSL ES
  3.00; should one not compile or link, FXAA instead (`[GFX] SMAA could not be
  made`). Textures 11 to 15 are its. FXAA (Lottes's original): five reads a
  pixel, and a blur along the edge where it finds one.
- Sharpening (`NFS_SHARPEN`, 0.5; up to 1, `0`/`off` none), on the way to the
  window rather than in this pass: the blit that scales the picture to the
  window (`renderer.cpp`) runs AMD's contrast-adaptive sharpening (CAS) over
  the race's frames -- the four neighbours a texel of the picture away, each
  weighed down to -0.2 times the setting, less where the neighbourhood already
  spans the range -- so it gives back what the anti-aliasing and the upscale
  soften without ringing or bringing the jaggies back. `ThrashRenderer` sets
  it for each frame that had this pass (`Renderer::m_sharpen`), and the blit
  puts it back to 0 once used, so a menu or a movie is never sharpened.
- A glow (`NFS_BLOOM`, 0.9): what stands brighter than the sky behind it --
  lamps, headlights, tail lights at night, the sun's disc, but not a pale
  horizon by day -- kept at half size, spread down that texture's levels and
  added back from five of them.
- A colour grade (`NFS_GRADE`): a contrast, a saturation and a tint for each
  track (`colourGradeTick`, nfs3hp_main.cpp): Hometown's autumn warmer,
  Redrock Ridge and Lost Canyons warmer still, Atlantica, Aquatica and the
  Summit cooler, Country Woods a touch greener, Empire City flatter and
  harder; bluer and greyer at night, greyer and softer in the weather.
- Auto-exposure (`NFS_EXPOSURE`, 0.7): the picture brightened as it goes dark
  and dimmed as it goes bright, as an eye adapts, so a tunnel's mouth or a
  dark stretch is not a black hole for as long as the car is in it. The
  picture is metered into 64x64 (`g_meterShader`), each texel the log
  brightness of sixteen pixels, weighted towards the middle of the view; its
  levels down to one texel are the scene's geometric mean. One texel kept from
  frame to frame (`g_adaptShader`, two in turn, never read back) holds two
  brightnesses: the eye's, following the scene within a second (0.8 s into the
  dark, 0.3 s into the light), and the track's usual, following it over many
  (60 s into the dark, 8 s out of it, so a long tunnel does not become the
  usual). The picture is brightened or dimmed by the eye's distance from the
  usual in stops, less 0.35 either way left alone, times `NFS_EXPOSURE` -- at
  most a stop brighter and half a stop darker (`exposure::` in
  `thrashrenderer.cpp`). A race's first picture, and the first after half a
  second without one, starts both from the scene. Before the glow and the
  grade, so lamps keep their look; never the HUD or the menus.
  `NFS_EXPOSURE_TRACE=1` prints the scene, the usual and what is made of the
  picture once a second (`[EXPOSURE]`).

### Headlights on what stands by the road

The game lights the road with the headlights (a patch of light it lays on it,
`sub_491bc0`) and the cars with each other's, but a wall, a fence, a tree or a
building stood in the dark however close. The shader lights them now. Each
frame `sub_491bc0` is asked for the player's car's patch with the view it is
drawn in; the lamps -- two metres ahead of the car and half a metre up, along
its forward axis dipped a little -- are turned into that view as `sub_4bf4c0`
turns a point (`noteHeadlight`, native_render.cpp). In the shader a pixel's
place in the view comes back from the screen and its own 1/w through the same
projection, and its facing from how that place changes across the screen. It
gets a cone of light from the lamps, bright on the axis and soft to the edge,
falling off with distance, brighter on what faces them, a quarter as bright on
what lies level (the road has its patch already); its texture's colour lit by
that is added. Only where it is dark (by the fog's colour), only on what is
blended over the picture, not on the cars or after the HUD has begun (the
mirror). `NFS_HEADLIGHT_OBJECTS`, 1.6.

**The road signs shine back** (`NFS_SIGN_REFLECT`, 3; 0 or `off` for none, up
to 10). A real sign's sheeting sends the lamps' light back the way it came, to
the driver; here a sign gets, besides the light above, its texture's colour lit
by `u_retro` times the headlights' strength in the same cone, falling off far
more slowly (to half at 60 m, gone from 110 to 150 m) and nearly however the
sign is turned to the lamps. The yellow blazes; the black of its symbol stays
black. The game has no list of its signs, so they are known by their texels as
they are uploaded (`recogniseSign`, thrashrenderer.cpp): opaque, 16 texels a
side or more, 35% or more of a saturated yellow, 10% or more black and at most
15% orange. That is the warning signs on every track -- the curves' arrows, the
chevrons (Redrock's and Lost Canyons' `0116`, `0117`), SLOW, the clearances --
and the yellow and black hazard stripes, and leaves out the fire (orange too);
measured on every track's pictures exported with `tools/export_textures.py`.
The white signs (the speed limits) cannot be told from the buildings' windows
this way: `NFS_SIGN_TRACE=2` logs each white-and-black picture as it is
uploaded, with its hash, and `NFS_SIGNS_ADD=hash,hash` makes those signs too;
`NFS_SIGNS_NOT` leaves pictures out. `NFS_SIGN_TRACE=1` logs each sign found.
A sign is lit so even where it is cut out by the chroma key, which the rest of
the headlights' light leaves out.

### Shadows of what stands by the road

The cars cast shadows (quads the game lays under them, stretched away from the
sun by the port); nothing else did. Now the whole-picture pass casts them from
everything in the depth buffer, before the HUD. The depth buffer holds 1 - 1/z
(as the game's vertices give THRASH their depth), so each pixel's place in the
view comes back from it and the projection; from there a ray goes towards the
sun ([0x55e6a0], turned into the view as the sky is drawn, `noteSun`), its steps
growing to some fifteen metres, each brought back to the screen; where the
picture there is nearer than the ray by more than a hair and less than a
thing's thickness, the pixel is in shadow -- the darker the nearer. Cast only
onto what lies level (the road, the verges, the ground; a fence's own rails
went grey), not by the cars, which have their own (their pixels leave 0 in the
picture's alpha), and faded at the screen's edges, past which what casts may
lie. Fainter in the rain and at night as the cars' own are.
`NFS_OBJECT_SHADOWS`, 0.45.

### Ambient occlusion (`NFS_SSAO`)

Soft dark where things meet -- the foot of a wall or a fence, under and round
a car, a building's corners, a planter on the road -- from the depth buffer,
by day and by night (`thrashrenderer.cpp`; `NFS_SSAO`, 0.6, up to 1.5, `0`/`off`
none). In the half-size pass the object shadows already have
(`g_shadowMaskShader`, its mask now RGBA8: r the shadows, g the cars' sheen, b
this), each pixel's place in the view comes back from the depth (1 - 1/z) and
the projection, and its normal from the neighbours on the side with the
smaller step, so an edge does not bend it. Twelve points on a spiral out to
1.2 m round it on the screen (90 pixels at most), each in front of the
surface occluding by how squarely it stands over it -- the cosine less 0.1, so
the 16-bit depth's steps on a flat road do not -- and less the further it is;
times 5, held to 1, faded out from 25 to 45 m where the depth's steps grow
coarse. None on the sky or on a car's own pixels (its paint is lit its own
way); a car still darkens the road round it. Each pixel's spiral is turned by
its place in a 4x4 tile (a Bayer order) and a 4x4 box blur at half size
(`g_aoBlurShader`, `m_aoBlurred`) takes in every turn once -- a pixel's own noise
left a grain no small blur hid -- each texel weighed by how like in depth it is,
so the dark does not cross an edge. The composite then takes it up from the
four half-size texels round each pixel, again by depth (`aoUp`), and darkens
the world by `NFS_SSAO` times it, before the object shadows and before the
glow and the grade. Checked on a made-up scene in numpy with the shader's maths
(2026-12-17): nothing on the open road or a wall's face, 0.33 on the road
against a wall's foot falling to nothing 0.9 m out, a box on the road dark
round its foot. `NFS_PERF_TRACE=2` times the frames without it ("ambient
occlusion").

### 3D trees (`NFS_TREES_3D`), and 3D models for the game's flat objects

The game's trees are cards: a few quads standing out from the trunk, each
showing half the tree's picture (the trunk on one upright edge, the foot on
the bottom one), or whole/crossed quads with the trunk at the picture's middle.
Now all nine stock tracks (`trk000`-`trk008`) plus Alpine Circuit (`trk012`)
have their billboard trees, palms, saguaro cacti, bushes, hedges, and forest
strips drawn as 3D models (`assets/trees/`, 74 model lines + 2 hidden top
cards in `models.txt`): Hometown's oaks, pine, autumn treelines, and corn;
Redrock Ridge's and Lost Canyons' desert trees, shrubs, sagebrush, and saguaro
cacti; Atlantica's and Aquatica's straight and bent palms, flowering and
tropical bushes, fan-palm rosettes, roadside hedges, and palm treelines; Rocky
Pass's pines, bush, and forest rows; Country Woods' snowy pines, frosted birch,
frosted treelines, and winter corn; The Summit's snowy pines, bare winter trees,
bush, and tall snowy forest walls; Empire City's city and park trees; and
Alpine Circuit's pine.
`NFS_TREES_3D=0` (or `off`) draws the game's cards again; `NFS_MODEL_TRACE=1`
logs once a second the trees and triangles drawn a frame, the views and
cards seen, and which depth the trees take.

**The models.** Each tree, palm, and shrub is grown in Blender by Sapling Tree Gen (the free
extension, extensions.blender.org, installed in Leo's Blender) from a species
preset -- `cambridge_oak`, `coast_live_oak`, `silver_birch`, `balsam_fir`,
`douglas_fir`, `weeping_willow`, `palm`, `coyote_brush`, `california_sagebrush` --
kept light (`tools/trees3d.py`: three levels of branches for broadleaf/conifer,
two for palms, reduced trunks for desert shrubs, square cards; the presets alone
grow 300 000 to 900 000 triangles, these 600 to 5 200), at
the game's tree's height (`tools/make_tree3d.py`, run in Blender). Saguaro
cacti (`trk001_186`, `trk005_220`, aliased from their secondary arm cards
`#187`/`#221` so each 3-card object merges into one cactus) and Aquatica's
ground-level fan-palm rosette (`trk006_69`) are generated procedurally in
`tools/make_tree3d.py`. Repeating forest strips, palm treelines, and hedges
(`forest_pass.mesh`, `forest_conifer.mesh`, `forest_hometown.mesh`,
`forest_palm.mesh`, `hedge_row.mesh`) and Country Woods' frosted corn texture
(`corn_frost.png`) are generated by `tools/make_forest.py`. The
branches fork and bend as the species does; the leaves grow along the
twigs, each card a cluster of them -- a twig, its leaves, a side twig or two
-- or for a conifer a fir's branch tip, side shoots of needles up a main one,
or for palms pinnate frond leaflets / palmate fan blades, or for flowering
bushes clusters with blossoms.
Not balls of leaves nor crossed cards round the crown: both looked made
(2026-12-18). The pictures (`tools/make_tree_pictures.py`, 512 x 512: three
cluster cards and a strip of bark, or fluted cactus skin) are drawn from the
game's tree's picture alone: leaves, needles, fronds, blossoms, and spines in
colours sampled from its crown (top 55% green-filtered for palms), the bark in
its trunk's (clamped warm tan for palms, brown where a conifer's picture has
needles to the ground). The GPL extension's own leaf pictures are not used: the
repository is not GPL; what Sapling grows is the port's own. Every see-through
texel holds its nearest leaf's colour, and the renderer makes each smaller
level keep as much of the leaves above the alpha test as the whole picture
(coverage), so there is no halo round the leaves and a far tree does not thin
to its twigs. The branches are decimated in Blender (to 0.35, or 0.65 on dense
palms so slender trunks keep their shape); near only (lod 1, drawn for a tree
70 pixels tall on the screen and more, never in the mirror): the twigs and
every other leaf card. Row patches use `kRowFar = 200 m`, `kRowNear = 160 m`,
and a horizontal frustum check in `drawWorldExtras` so off-screen cached
patches are skipped. Post-optimization benchmarks (2026-12-19, dry day,
`NFS_MODEL_TRACE=1`): Hometown 18.1 fps vs 18.3 off (141-183k tris), Atlantica
17.9 fps (17-21k tris), Country Woods 17.6 fps (123-133k tris), The Summit
12.9 fps vs 17.2 off (249k tris, down from 478k / 65 ms game thread before
the row optimizations).

**Drawing them** (`src/lib/thrashmodels.cpp`). The game knows nothing of
it. `assets/trees/models.txt` names a picture of the game's by its
texture-pack name (`<side>_<hash>.png`, Texture packs); such a picture's
triangles reaching the renderer (`finishTriangle`) are never drawn, each one
-- a whole card, or a piece the game subdivided or cut at the near plane or
the screen's edge -- telling the tree instead. Its corners come back into the
view from the screen and 1/w through the view's projection, read when the
renderer meets the view's first tree card (`modelcamera`, `native_render.cpp`,
through `glide2x::modelCameraSource`): the view each view pass (`sub_41b9b0`)
is entered with -- the main one and the mirror's -- its matrix and move, and
the projection the card was just put on the screen through. Read there because
the game draws a view through its own code whenever the FPU is not at single
precision, and a camera handed over from inside the port's view pass never
came (2026-12-18: the trace's views 0, every card drawn flat). With the
corners' s and t the card's plane is P(s, t) = O + sA + tB: 256|B| tall up
-B, reaching 256|A|, its upright edges' feet P(256, 256) and P(0, 256)
(`include/lib/modelfin.h`). Which edge is the trunk: the game lays the
picture the other way round on a third of Hometown's cards (191 of 557: the
polygon's corners in the other order, its flags the same), and Rocky Pass's
thin pine has its trunk on the picture's left; so the trunk is the edge a
card shares with another card of the tree in the same view, or the one a
tree of an earlier frame stands on (within 1.5 m in the world, followed as
it moves); a card that says neither waits for the next of its tree, and the
first that says draws the tree, once a view -- the rest of its cards and
pieces have an edge at it and are left out (`modelfin::Trees`). A tree never
seen before whose one card alone is on the screen waits until another shows,
and a tree whose cards are all off the screen is not drawn: one at the very
edge can show a little late. Each tree is turned by a yaw of its own about
the trunk (from its place in the world), kept from frame to frame.
`tools/model_fin_checks.cpp` (`-DNFS_BUILD_MODEL_TESTS=ON`) holds all of this
to made-up trees in made-up views, in floats as the renderer has them: whole
cards, subdivided, cut at the near plane, upside down, a mirror's projection
(the foot within 0.03 mm); four trees -- two 5.4 m apart, their cards
crossing, as close as Hometown's come -- with cards laid either way, dealt in
six orders, each drawn once at its trunk, and the next frame from one
reversed card alone; the yaw kept over 30 frames of a moving camera.

So the rest comes as it is: a tree knocked down (Trees and lamp posts knocked
down) falls with its cards, and the collisions are the game's own, unchanged
(the cards are never walls: The scenery's walls in the road). The mesh goes
into the picture as the game's triangles do, through the depth buffer --
leaves, branches and trunk in front of and behind each other and everything
else, the shadows of what stands by the road and the ambient occlusion read
from it, the fog, the headlights -- with a state of its own: depth tested and
written, blended, cut out at alpha 0.5, both faces, a batch that casts a
shadow (its RGBA picture would have made it a car's or an effect's, which
cast none), its picture at an address past any of the game's (uploaded again
after the game's are let go). Its colour is the game's light on the card
(its corners' colours: the night, the track's shade) times the mesh's own
shade (the crown lighter outside and to its top). Its depth is Glide's from
1/w as the game's (polygonDepth's offset + scale (1 - 1/w), times voodoo2a's
z to ooz); should most of the cards' own corners say otherwise over the
first 300, each tree takes its card's line, and says so (`[MODEL]`); on
Hometown none was off.

**Doing it for another object** -- a palm, a bush, a lamp post, a sign:

1. Find its picture: `tools/export_textures.py`, or the tracks' FRD (`tools/port_track.py`
   reads it: the objects' and the scenery's polygons, their pictures through
   the texture blocks, whose flag at `+0x28` says cut out (4) or blended
   (2)); its pack name is `<side>_<fnv>.png` of its texels as the `.qfs`
   holds them (`tools/texture_pack.py`, `fnv`). `NFS_MODEL_TRACE=2` logs
   every picture's name as the game uploads it, to check.
2. Its shape on the track: how its cards stand round it. The card frame
   above works for any object made of upright cards with its foot on the
   picture's bottom edge and its axis on one upright edge; one whose axis is
   the picture's middle (a whole tree on one card, crossed) uses `centre` in
   `models.txt` (`cardFrame(..., centred = true)` -> foot `P(128, 256)`, reach
   `128|A|`, and `Trees::centredCard` which draws immediately from the first
   card while deduplicating crossed quads and keeping yaw/tracking). Anything not
   made of cards (a sign's board, a post) needs another way in: its own
   polygons' corners give its frame the same way.
3. A mesh in the file `thrashmodels.cpp` reads (`nfs3-model 1`: `v x y z u v
   shade`, `t a b c lod`; the foot at 0, y 0 to 1 the card's height, x and z
   -1 to 1 its reach) and a square picture of a power of two, both in
   `assets/trees/`, and its line in `models.txt`. Grown, modelled or
   downloaded (CC0 only: the repository is not open source), kept to a few
   thousand triangles, the far ones marked near only.
4. A run of `tools/race_bench.py` on its track: `NFS_AUTORACE_STEER=1` drives
   the player's car along the road and `NFS_AUTORACE_STOP=<node>` stops it at
   a node of the track (`tr<NN>.col`'s road, about 6 m each), with
   `NFS_SCREENSHOT_MS` short, to look at it; `NFS_MODEL_TRACE=1` for what is
   drawn, and the frame times against `NFS_TREES_3D=0`.

**3D fences and guardrails** (`fence <s|t><0|1> <panelLen_m>` in `models.txt`,
2026-12-20). All 32 fence and railing cutout textures across `trk000`-`trk008`
are replaced with 14 Blender-authored 3D archetypes (`tools/fences3d.py`,
`tools/make_fence3d.py`, `tools/make_fence_pictures.py`): white/rustic 2- and
3-rail wooden ranch fences, tall stockade fences, white picket and open desert
corral fences, Hometown's ornate black wrought-iron fence (beveled-curve S/C
scrolls and spear finials), Atlantica/Aquatica brushed silver and red painted
metal railings and vertical-slat fence, corrugated steel W-beam highway
guardrails (plain and yellow/black hazard), heavy 2-rail steel bridge rails,
steel vertical-bar bridge railing, creek bridge railings with hanging
orange/white pennants, hazard wooden barricades, and framed diamond chain-link
security fences. Unlike `row` mode, `drawModelFence` splits each quad's full
`[0, 256]` UV span into `N = max(1, round(totalLen / panelLen))` integer bays
(`modelfin::fenceSlots`) and transforms each bay via `drawModelBasis` using a
slope-following `(X, Y, Z)` basis (`X` along the quad's sloped run edge, `Y`
upright along the quad, `Z` perpendicular scaled only by height so stretched
quads never fatten posts). High-count rail bays are kept at 48-104 triangles
(1,108 for the 22-panel ornate iron fence), with flat 2D fallback past
`kFenceFar = 100 m` and no `rowKnown` caching. Collisions are unchanged
(`assets/collision/cutouts.txt`, `native_objects.cpp`).

### The sun on the cars' paint

`NFS_CAR_SUN` (1; up to 3, `0`/`off` none): a smeared sheen of sunlight on
the cars, by how each part of the body faces the sun, and none where the sun is
blocked. In the shadows' half-size pass (`g_shadowMaskShader`, the layer's
green; `carSheen`), for each pixel of a car (0 in the picture's alpha): its
place in the view from the depth, and the way its surface faces from the depth
two pixels round it -- on each side the nearer, so an edge against what is
behind does not tilt it. Lit by `0.3 n·l + 0.7 (n·h)^10`, times `n·l`: how
squarely it faces the sun, and a broad lobe round where the sun reflects
towards the eye -- smeared, not a point -- and nothing where the shadows' own
rays towards the sun (`shadowMarch`) meet something first; the cars are never
in their way, so a car does not shade itself. The composite adds it on a car's
own pixels only, a warm light half its own colour and half the paint's (a tyre
takes little), `0.35` of a fully lit spot at 1 (`kCarSunScale`), half that in
the rain and a quarter at night; none under a roof, where no sun is sent. At
half size, so a quarter of the pixels and soft; it runs with the object shadows
off too.

**A view with no sky.** The frame's work hangs off the sky's drawing
(`noteSun`, at the top of `sub_47a190`): the port's particles and weather
moved, the crash shake and the cars' lean eased, the sun noted for these
shadows. Under a roof -- a tunnel, a ridge -- `sub_47a880` skips the sky while
`[0x6fbc2c]` is 2, and a frame then did none of it: the last frame's rain was
handed to the renderer again and again, frozen streaks all down Lost Canyons'
tunnel, and the camera's last jolt never died, rocking it left and right until
the sky came back (2026-11-21). So at the swap (`skylessFrameDone`, from
`onSwap`), a race frame whose clock moved and that noted nothing does it then,
in the main view as the game left it -- what it hands the renderer is drawn the
next frame, a frame late while under the roof -- with no sun (no shadows from
it, no glare) and no weather starting. A menu or a pause, the clock standing,
does nothing. `NFS_HAZE_TRACE=1` says so once a second while it happens.

The rays are marched at half size (`NFS_SHADOW_HALF`, on): for a quarter of
the pixels, into a layer of their own (`g_shadowMaskShader`, `m_shadowMask`),
which the whole-picture pass reads back filtered (`sunShadowHalf`); what is
level, the sky and the cars are still tested pixel by pixel there, so the
shadows keep off the walls and the cars as sharply as before. The march -- two
rays of nine steps, three reads each -- was 10 to 15 ms of a 1080p frame on an
Intel UHD (2026-11-21, `NFS_PERF_TRACE=2`), the same at night in the rain,
where the shadows are a seventh as dark. `NFS_SHADOW_HALF=0` marches every
pixel, as before; both ways share the one piece of GLSL
(`NFS_SUN_SHADOW_GLSL`). Each half-size pixel marches from the middle of the
full-size pixel at the top left of its four, and is read back half a pixel
over: from its own middle -- the corner between four full-size pixels, whose
depth is either row's -- every other row's ray started off the ground and
caught it, thin stripes along the flat ground under every shadow
(2026-11-21).

A lamp's glow leaves the picture's alpha as it was: its texture is 8888 or
4444, which counts it as a car's, and the whole square of each glow and of each
point of a tail light's trail had marked the road under it as car -- left out
of the motion blur and these shadows, so a sharp piece of the car's own shadow
stood in each, two broken shadows behind the rear wheels.

### Walls a car glances off

A car's walls are tested by `sub_4304b0`: the first corner of its box found in
a wall goes to `sub_42ee10`, which pushes the car out, takes the corner's speed
into the wall away -- no bounce, the impulse only stops it -- and calls
`sub_42e9c0` with the wall's normal (level: `sub_4304b0` zeroes its height).
Together they held cars to the walls. The impulse at a corner -- the front
one, in a glancing hit -- turns the nose into the wall; then, in the car's own
frame (its matrix at `+0xc0`), `sub_42e9c0` keeps the velocity and the spin
along the normal, and every tick of the 64 a second that the car touches it
multiplies the rest of the spin by 0.958 (`[0x5537b4]`) -- the yaw with it, so
a car on a wall could hardly turn off it -- and every other velocity component
over 22 m/s (`[0x5537b8]`) by the same: a scrape at 40 m/s was down to 22 in
under half a second. (Its other branch, the normal along the car's up over
0.9, is a surface under the car: a landing, a car on its roof.)

Now the wall's step is the port's, worked from the car as it was before the
wall touched it (`wallTest`, at `sub_4304b0`'s top, keeps its velocity and
spin) -- as if a hand set the car a little aside:

- The velocity along the wall is kept, less 0.3% a tick of contact
  (`kScrape`); what went into the wall is gone but for a slight push off it,
  as fast as it went in up to 0.4 m/s (`kPush`). Up and down are the game's.
- The spin is put back as it was before the hit, the corner's impulse undone:
  the wall turns the car neither into itself nor away, and it keeps the way
  it faces. The spin goes where the game keeps it, the world's (`+0xe4`) and
  the car's own (`+0x4f8`, `+0x4fc`, `+0x500`).

- A glancing hit keeps the car's whole level speed, turned along the wall:
  up to 30 degrees into it (`kKeepAngle`) all of it goes on along the wall,
  from 50 (`kLoseAngle`) only what ran along it, as before, and a smoothstep
  between. The walls are straight pieces from one road slice to the next; where
  a curve's pieces meet, more where the wall's distance from the road steps
  between two slices, the next piece stands across the car's way. A car sliding
  along one piece met the next as a hit at that angle and lost much of its
  speed at once -- an abrupt stop in the middle of a slide (2026-12-10).

- A slice's step met from the side is not a wall across the road
  (`wallContact`, at `sub_42ee10`'s top, 2026-12-13). `sub_4304b0` tests each
  corner against the car's road quad (its corners at `+0x30`, `+0x3c`,
  `+0x48`, `+0x54`, 16.16): `sub_41fd60` says which edges the corner is past --
  4 and 8 along the road, 1 and 2 across it, where the next slice starts --
  and an edge is a wall when no quad lies past it (`sub_41f870` 0) or the one
  past it is not drivable (`sub_430350` 1); its normal is the edge's
  (`sub_430210`). Where the walls step in between slices, a car sliding along
  slice A's wall puts its front corner past A's front edge into a quad of B
  outside B's wall: the edge across the road was the wall, its normal straight
  back along the road, and the car was pushed back by the corner's depth and
  lost the speed into that "wall" -- a stop mid-slide, as if a wall stood in
  front. (With no edge counting, the game uses corner-to-middle as the normal:
  from a front corner, also backwards.) Now a normal within 20 degrees of the
  road's direction (`kAcrossCos`, against the node's right vector,
  `[0x5dd948] + 36 * [car+0x1c]`, bytes `+0x18` over 128), from a corner 2 m
  or more off the road's middle (`kSideBand`), with the car going along the
  road (within 40 degrees, over 5 m/s) is made the road's sideways normal,
  back to its middle, and the point on the wall is put 4 cm beyond the corner
  (`kStepPush`): the car is eased out of the step over a few ticks and the
  wall's friction sees a wall along its way -- the speed kept but for the
  scrape. A wall truly across the road (a fork's nose met head on) is as
  before: the car is not going along the road, or its corner is near the
  middle. `NFS_WALL_TRACE` logs each one ("a slice's step").

`NFS_WALL_SLIDE` (0.8; `0`/`off` the game's) scales the push, and turns the
step handling off with it.
Hooks at the top of the three functions (`wallTest`, `wallFriction`, `wallContact` in
`native_effects.cpp`, `tools/apply_native_effects.py`), for that car's wall
only -- ground contacts, track objects and network races are the game's.
`NFS_WALL_TRACE=1` logs each hit: the car's speed, its angle into the wall,
its speed into the wall, off it and along it. Before it (2026-11-25, 2026-11-27): most of `sub_42e9c0`'s damping taken
away and a nudge of at most 1.2 m/s -- the corner's impulse still turned the
car into the wall, sticky; then a bounce of 0.8 to 2.5 m/s and the car turned
parallel to the wall -- far too much bounce, and the car's direction changed.

**The added tracks' walls (2026-12-25).** On Raceway #2 and #3 (`walls surface` in
`ground.txt`) a wall is the driven ground's edge, the line of the nodes' wall
distances. The game runs `sub_4304b0` only while the polygon under the car's
middle has 0x80 in its surface (`0x431230`, `[car+0x188]`), which the snow and
the dirt beside these roads have not: a car sliding there had only the scenery's
faces against it and went up to 2 m into the rock. Now it runs every tick there
(`groundWalled`, `tools/apply_object_shapes.py`), and `groundHold`
(`native_ground.cpp`, from `wallTest`) takes the **deepest** corner of the box
rather than the first found: the car is set back until no corner is more than
2 cm in, up to three corners a tick, and that corner is the hit given to
`sub_42ee10`. Seven slides at 0 to 90 degrees turned: 2 cm at most, 2.13 m
before. Test: `NFS_GROUND_TEST`'s sixth number turns the car's nose from its way;
`NFS_WALL_TRACE=1` logs each corner of the player's box past the wall.

Where the edge steps in or out between two slices, the step's line run on past its end can
cross the road. On Raceway #2 the left edge goes from 66 to 39 m at node 1532 (the lake's
shore ends), and a car in the middle of the road there hit a wall nobody saw. A place whose
nearest point of the edge is a corner is as near to both its pieces: `groundEdge` now takes the
one that faces it more squarely (`kSameCorner`), not the first (2026-12-26).

### Sparks off walls

A car's collision effects come each frame from `sub_42ac40`. What the car
touches is `[car+0x170]`: a wall or barrier is 0x40000 in the high word with
its material in the low byte, and the table at 0x553740 gives each material's
particles -- 3 sparks (1, 2, 4: metal, and the stone walls of Atlantica and
the desert's canyons are 4), 2 dust (3, 5, 7), 0 nothing. The game threw a
burst (`sub_4cac20`, thirty of particle kind 3 at full strength) only while
scraping at over 22 m/s; a hit made one spark. `collisionEffects`
(`src/nfs3hp/native_effects.cpp`, hooked at the top of `sub_42ac40` by
`tools/apply_native_effects.py`) adds a burst as strong as a hit over 5 m/s
(full at 10), and one while scraping from 6 m/s, on spark and dust materials
alike. A burst takes the car's velocity (`+0xa4`), which sent it into the
wall, out of sight; for the added bursts the velocity is bounced off the wall
first (its normal from the car's centre to the contact point) and handed back
after. `NFS_SPARKS` (2) multiplies kind 3's burst size (`[0x560ce4]`) for
every burst, the game's too; 0 leaves the game's sparks alone.

### Dust, grit and sparks of the port's own

The game makes a particle with `sub_4ca850` (its kind in eax; thirteen
arguments, `ret 0x34`: where, three floats; a scale; two directions; how fast,
three) into its pool of 600 at `0x7ddfd0` and draws each as a picture from
`sfx.fsh`. Kind 2 is the dirt and dust thrown up off the road, kind 3 a spark
of a collision; the kinds' table is 128 bytes each at `0x560b64`.
`particleSpawn` (`native_effects.cpp`, hooked at the top of `sub_4ca850`)
hands those two kinds to `native_particles.cpp` and returns with none made
(eax 0), so the game decides when and where, and the port how:

- **Dirt** becomes grains -- small clumps, each outline a few waves round it
  set by its seed, thrown up and out, falling back under gravity, lying a
  moment where they land -- and now and then a puff of fine dust that drifts,
  spreads and fades. For each of the game's, 2 grains and one more for every
  3 m/s it was thrown at (times `NFS_PARTICLES`), thrown higher and wider the
  faster; a puff more often the faster.
- **Their colour is the ground's**: the renderer takes it from the picture
  in a ring round where they were thrown (world pixels only -- a car's are 0 in
  the alpha, and the car that threw them stands over the very spot), a grain
  darker, a puff paler: sand in the desert, snow on snow, mud on grass.
- **A spark** is a streak from where it was a frame ago to where it is, white
  hot at its head, cooling through yellow and orange to red as it falls, and
  skipping off the ground.

Each frame, as the main view's sky is drawn (`noteSun`, its view known), they
are moved by the race's clock -- standing still with it -- turned into the
view as `sub_492370` turns a lamp, sorted back to front, and handed to the
renderer (`glide2x::effectParticles`). `ThrashRenderer::drawParticles` draws
them over the world just before the whole-picture pass, a quad each, their
shapes made in the shader (`g_particleShader`, which tells the shapes apart by
names taken from `EffectParticle::Type` -- `kFlake`, `kDroplet` -- rather than
by its numbers, `particleTypeNames` passing them in as the shader's defines),
hidden behind what stands in front of them by the depth buffer, a puff fading
where it meets what is behind it, the picture's alpha left as it was. Not in
split screen, nor without the native THRASH renderer: the game's own then.
`NFS_PARTICLES` (1; a number up to 3 for more, `0`/`off` for the game's).

**No particle ever shows the edge of its quad.** A cloud's or a flake's ragged
rim is its noise's, scaled by it -- so where the noise came out small the rim
withdrew further than the quad's own side, and the straight side showed as a
turned square of dimmed picture over the view (tyre smoke crossing the camera
was the worst of it). Every shape whose edge is noise's is multiplied by
`inside()`, which is 1 well inside the quad's circle and 0 at its rim, and a
raindrop's dash fades at its ends as well as its sides: whatever a particle's
size and seed, nothing of it reaches its quad's edge. (Checked by rendering one
quad of each type offscreen and reading the alpha back: at a quad's mid-sides
every one of them is 0 but the streaks', whose sides are 1 to 5 of 255 and whose
ends are the dash's own.)

**In the rear-view mirror too.** A single-screen race draws two views: the main
one, then the mirror's (`sub_41d960`). They are moved and made once a frame, for
the main view (`particlesFrame`), and then -- as each later view's sky is drawn,
which is where a view's camera and projection are known -- turned into that
view again (`particlesMirrorFrame`): the mirror's own record carries its camera
and matrix, and the projection the game set for its pass puts the result inside
the mirror's rectangle, so a flame or a puff of smoke behind the car is behind it
in the mirror at the right place and size, the blended ones first and the added
ones after them.

Three things kept them out of the mirror until 2026-12-23:

- Both views fill the **same record** (`0x7a3d14`), so the mirror's is told by
  its first word (0 the main view, 1 the mirror), not by its address.
- The mirror's world is drawn after the whole-picture pass, over whatever that
  pass put there. So the mirror's particles are a list of their own
  (`glide2x::mirrorParticles`), drawn right after the last batch of the mirror's
  world (`placeMirrorParticles`, `drawMirrorParticles`) and under the HUD,
  against a copy of the picture and the depth inside its rectangle only.
- The mirror has its own slice of the **depth**: scale 0.2 from 0, where the main
  view has 0.8 from 0.2. `begin` hands over each view's own (`depthRange`); with
  the main view's, a drop was taken to be behind every wall and showed only
  against the sky.

The weather falls ahead of the car, where the main view looks, so some more is
made behind it for the mirror (`kMirrorShare` of the rate, `kMirrorBack` metres
behind its eye), only while the mirror is shown, and the main view skips it.

### The weather's flakes and drops, the port's own

What falls out of the sky is the game's particle kinds 7 and 8, and its pictures
of them are **squares with nothing cutting them out**: 565 texels, no alpha at
all, and (so far as the port's Glide state says) no colour key either -- so
every flake carried a box of dimmed picture over the view, and one that came
near the lens was a large one. The port now makes those itself
(`throwWeather`, `native_particles.cpp`), as it makes the dust and the spray:
the game still decides where and when, and how fast and how big
(`argument(3)`), and the port draws

- **a raindrop** as a short bright streak from where it was a frame ago
  (`EffectParticle::Droplet`, added to the picture like a spark),
- **a snowflake** as a small soft speck, ragged by its seed, its quad stretched
  the same way as a drop's -- from where it was a frame ago to where it is, soft
  at both ends of it (`EffectParticle::Flake`, blended like a puff). Standing
  still the flake's quad is square and it is the speck it was; at speed the
  flake streaks past the windscreen the faster the view goes, as the drops do
  (2026-11-18),

in a pale colour of its own, falling as the game threw it -- the rain hardly
slowed, the flake drifting. Which it is comes from the track's weather (its
`type` in `3trNNw.hrz`, 1 rain and 2 snow, `trackRains` of `nfs3hp_main.cpp`).
A storm makes a great many of them, so they are kept to 900 at once and never
crowd the dust and the sparks out of the pool. `NFS_WEATHER_PARTICLES`
(`0`/`off` for the game's own squares).

A streak runs from where the view last drew the drop to where it draws it now,
so the view's own motion is part of it: the drops slant and lengthen the faster
the car goes, and at a stop a drop is no longer than its own fall in a frame.
Two things it must not carry. The rear-view mirror projects the same particles
again in its own view -- a drop's place in the mirror is nowhere near its place
in the main picture, and a streak between the two spanned the whole of it
(2026-11-21) -- so each view keeps its own cache of where it last drew each one
(`projectParticles`). And a cut is not
the drops' motion -- the look-back key turning the camera round the car, a
replay's cut, another car's camera -- so the frame after one streaks a drop by
its own motion alone (`s_cut`), which is why pressing it no longer draws the
rain as lines.

**A particle that comes onto the camera is left out**, not splashed: the game's
own particle drawing hands one within 3 of the camera to `sub_4ca500`, which
lays a splash of the kind's picture over the view and kills the particle -- and
that splash is a square of the same uncut picture, the box that showed for a
flake right on the lens. With the port's weather on, `particlesNative`
(`native_vertices.cpp`) drops such a particle instead and never calls
`sub_4ca500` (`ownWeather`), as the port's own are culled within 1.5 m of the
camera. With `NFS_WEATHER_PARTICLES=0` the game's splash is the game's again.

The same suspicion hung over every sprite the game draws with those pictures
(the "turned dark squares" of the port's wheel spray, TODOs.md) -- and it was
so: none of them is cut out. `NFS_SPRITE_TRACE=1` prints each kind of draw
once, with the texture the game gave it, its format, whether it is cut out and
by what colour, and what it is blended by.


**What falls is the port's own, round the camera** (`fallWeather`,
2026-11-17). The drops and flakes the game throws (kinds 7 and 8) are counted,
not drawn, and their rate a second, averaged over three seconds, is the mean:
rain at that rate (its drops took about as long to reach the ground as these
do), snow at 0.3 of it (these drift down for six seconds, its lived under two).
Where the game throws fewer than 20 a second, 700 drops or 120 flakes a second
are the mean -- only until the game has thrown them at a rate this race: after
that, fewer is the game's own doing, and the port's eases off with its rate and
comes back with it. Under a roof -- a frame where the game draws no sky (A view
with no sky) -- none starts at all, whatever the rate, and what is falling runs
out. The rate is not steady: the mean times `lo + (max - lo) n²`, `n`
a smooth noise of the race's clock with a knot every 9 s, `max`
`NFS_WEATHER_MAX` (2.5) and `lo` what makes the mean 1 (0.36 for 2.5) -- lulls
and showers over half a minute or so. Each starts in a cylinder 14 m across
round where the camera will be half a second on, from a metre below it to seven
above, falling at 9 m/s (a flake 1 m/s), and is gone at the ground under the
player's car. Their floor was the world's 0 before: on a track lying below it
every drop was under the ground as it was made, put up there and bounced, and
the rain was gone. `weather::` in `native_particles.cpp`.

**A full pool.** The rain's spray -- every wheel of every car on a wet road --
fills the particle pool (9600). A particle added to a full one takes the place
of one already there, in turn (`add`); until 2026-11-17 the oldest was erased
from the front and every particle after it moved down a place, some 320 KB moved
for each one added, hundreds a frame: the rain's lag. Snow's frost, four times
the grains it first threw, is kept under 6000 at once of its own
(`s_frostCount`), so it cannot fill the pool and leave the smoke, the weather
and the sparks none of it.

**The soft ones at half the size.** The spray's mist and the tyre smoke
(`Puff`, `Smoke`) are drawn into a layer half the picture's size each way, a
quarter of its pixels, cleared to nothing: their colour premultiplied, its
alpha what they cover; the layer is then laid over the picture, filtered
(`drawParticles`, `g_softLayerShader`). Soft clouds lose nothing by it, and
near the lens the rain's spray piles up hundreds of them hundreds of pixels
across, which an integrated GPU at 1080p paid 5 to 18 ms a frame for
(2026-11-18, `NFS_PERF_TRACE`). The sharp ones -- drops, sparks, grit, flames,
glows -- stay full size, after the layer. Their noise is a 256 by 256 table
read once rather than worked out with `sin()` at four corners, and the corners
of every round one are thrown away before anything is read.
`NFS_PARTICLES_HALF=0` draws them all full size, as before, to compare. The
rear-view mirror's too (2026-12-24): it looks straight into the player's own
spray, and drew every puff full size. It has a layer of its own (`m_mirrorSoft`),
half the frame's size and used only round the mirror's rectangle; one shared
with the main view, whose size is the world's (`NFS_RENDER_SCALE`), would be
made again twice a frame.

**Puffs only as far as they show.** A puff grows as it fades, so the biggest
are the faintest. Each one's quad is cut to the radius where the most it can
cover falls under half a step of the picture's 8 bits, and one that is under it
everywhere is left out (`particles::puffReach`, `thrashrenderer.cpp`), in the
main view and the mirror. On a software renderer, spray made up as
`throwSpray` makes it with four cars ahead lost 29 to 48% of its area, and the
picture changed by one step of 255 in 0.004% of its pixels at most
(2026-12-24). `NFS_PUFF_TRIM=0` draws the whole quads, to compare.

**None under a roof.** In a tunnel, or under a bridge, no rain or snow is seen
(`meterSkyOpen`, `thrashrenderer.cpp`): in the whole-picture pass, before the
particles, a grid of 12 by 6 points over the top of the picture (3 to 43% of
its height, before the HUD) is looked up in the depth buffer, and the share of
them that is the sky's or as far (as the glare has it) is kept in one texel,
eased over a quarter of a second, never read back. The particle shader fades
the drops and flakes by it: none under 3% sky, all from 12%. `overhead::` in
`thrashrenderer.cpp`.

**Rain on the lens** (`NFS_LENS_RAIN`, `lensDrops` in the composite): drops
on the view, the port's own and nothing to do with the game's drops on the
view (cleared every frame). Two grids of cells over the picture: clusters, a
cell 1/2.7 of its height -- a main drop and two to five smaller ones broken off
round it -- and a fine mist of single droplets, a cell 1/10 of it. A cell has
its cluster or not by its hash; it lives 3 to 6 s and comes again elsewhere in
its cell. Each drop is a little narrower than it is tall, 0.8 to 1 of it
by its hash. A drop is a little lens: it shows the picture round it upside down,
gathered from 2.6 to 3.8 times its size (the more the bigger the drop), blended
into the picture over its outer quarter so nothing outlines it. A drop runs slowly down the view as it lives -- 0.09 of its cell a second
(`LENS_SLIDE`) times `NFS_LENS_RAIN_SLIDE` (1; up to 2, `0`/`off` none), each
drop 0.7 to 1.3 of that by its hash, half of it at speed -- and fades out once
it has run a quarter of its cell (`LENS_SLIDE_MOST`; a faster slide gets there
sooner), as it still does at the end of its life. A drop that has moved by half
its size leaves a trail: one line of water from where it landed to the drop at
its tip, along the way it came (four straight pieces, `LENS_TRAIL`), widest at
the drop and thinning back to a thread, fainter the older -- a long lens across
its width, pulling the picture in harder than a drop does (its width being
small), dark at its edges and bright along its middle, so it reads on the glass
(`lensTrail`, `g_lensShade`, 2026-12-15; at a drop's own pull and light it all
but vanished into the picture). The turns push the drops across the
view, as a bend throws the water on a windscreen out of it -- turning right
they go left, turning left right, all the while still running down: the
picture's own sideways flow (the camera's motion over the frame, R's third row's
x times the projection's scale, over the frame's eased time, in view heights a
second), times 0.12 cells a second for a flow of one (`lens::kTurnCells`), the
speed's share (none standing still, all of it from 30 m/s) and
`NFS_LENS_RAIN_TURN` (1; up to 2, `0`/`off` none), is added up frame by frame
and kept 16 times a second for the last 8 s (`u_lensDrift`, `LENS_HISTORY`), so
each drop -- and each bead of its trail -- takes only the push since it landed,
0.7 to 1.3 of it by its hash. Its whole travel stops at 0.7 of its cell, where it
has faded out (`LENS_SLIDE_MOST`; a quarter at first, which the sideways slide at
speed reached in the second half of a drop's life, so the drops went at speed);
at speed (from 8 m/s, all of it at 30) it slides out
towards the edge of the view -- living as long, so there are as many drops at
speed as standing still (its life was halved at speed before, 2026-12-14) -- the small ones lagging behind
it. A cluster and its travel keep within a cell of where it landed, so a pixel
looks at its own cell and the eight round it in each grid, passing over at once
a cell whose cluster is out of reach. How many there are is how wet the lens is,
which the sky texel keeps in its other two bytes: wetting over 1.5 s in the
rain under 6% of sky or more, drying over 5 s under a roof or out of the rain;
each drop fades in or out by its own hash. Rain only (the road wet), drawn
under the HUD, and over the motion blur rather than in it: the drops are on
the glass, and smeared with the world they were gone at speed (2026-12-15). `NFS_LENS_RAIN` (1; up to 2 for more, `0`/`off` none); `lens::`
in `thrashrenderer.cpp`, the drops' sizes and lives in the shader's
`lensCell`.

**Snow on the windshield** (`snowOnScreen` in the same composite): while
screen-projected snowflakes are present, a deterministic screen-space field
over the view holds pixel-art clumps of wet snow falling down it -- each column
at the same speed give or take a fifth, so they do not move as one sheet. Each
cell's flake lives 6 s (`snow::kLife`): it lands, and from 4 s
(`kShrinkFrom`) melts down through the atlas's shrink stages to half its size,
the same outline and dark wet edge at every stage, and goes; the cell rests 0.5
to 4 s and a new flake -- its own sprite, size, place and mirroring -- lands
there. Big flakes (with a few gaps and loose crumbs round them) and small ones
(none) are different sprites. They are read texel by texel (`texelFetch`), each
sprite pixel a whole number of screen pixels (1 or 2 at 720 lines, more above),
and never turned, so they stay pixel art. How many cells hold one is the
weather's snow by up to 2.5 times as the view comes on -- `snow::kMost` at
`kMostSpeed` (300 km/h) -- both shares eased over a second
(`kEaseSeconds`): worked out afresh each frame from how many flakes were alive
and from the speed, they wavered, and a flake whose cell sat at the edge of the
share blinked on and off with them; one that drops out of it now fades. Where
the sky is shut out, in a tunnel or under a bridge, the sky texel's `g` (the
share of the weather still on the glass) eases them off over 2.5 s
(`kGoSeconds`), back within 0.2 s (`kComeSeconds`) in the open. All of these
are `namespace snow`, handed to the shader as constants.

The atlas (`assets/snowflakes/snowflake-atlas.png`, written by
`tools/generate_snowflakes.py`) is 768x768 of 32-pixel tiles: a
column a sprite (nine big, then nine small), a row a shrink stage (six, down to
half). Twelve tones each, lightest in the middle and darker and thinner every
step out, never a ring lighter than the one inside it; white, light grey or
pale cyan, edged in a wet blue-grey; a glint. The CMake target copies it beside
the executable.

### Lightning in night rain

`NFS_LIGHTNING` (1; 0 or `off` for none, up to 3) and `NFS_THUNDER` (1, its
loudness; 0 or `off` for none, up to 3). A race at night (`[0x6fd4c8]`) with the
weather on (`[0x6fd4cc]`) on a track whose weather is rain, not snow (`rainsOn`),
has a strike every 8 to 24 s, the first 4 to 10 s in. The time it keeps is the
port's own, run on only while the race's clock (`[0x7d3684]`) ticks, so a pause
or the countdown holds it (`native_lightning.cpp`, ticked from `wetRoadTick`).

A strike is one to four strokes, 50 to 160 ms apart, each a 12 ms rise and an
exponential fall over 70 ms, over a faint afterglow -- the flicker of a real one.
Three things come of it:

- **The flash**, in the whole-picture pass right after the exposure and the
  night lift (`lightningFlash`, `u_lightning.x`): the darks pulled towards their
  square root and a cool light added. A farther bolt flashes less; under a roof
  (no sky drawn that frame) a quarter of it gets in.
- **The bolt** (`lightningSky`, `u_lightning.y`, `u_boltLine`), on the sky's
  pixels alone (the depth at its far plane, as the lens rain's open sky is
  found), so hills, trees and buildings stand in front of it. The sky round it
  is lit too. It belongs to the world: a direction chosen as it strikes, up to
  43 degrees either side of the camera's look, its foot just below the horizon
  and its top 24 to 40 degrees up, leaning a little. Every frame it is turned
  into the view and projected by the same rows and projection as the sun's
  glare (`lightningView`, called from `noteSun`), so it stays where it struck
  as the camera turns. The shape is the shader's own, from a seed: three
  octaves of straight lines between hashed points (each finer and smaller)
  make the zigzag, up to three branches come off its upper part and fade out at
  their ends, and it has a white core in a violet glow.
- **The thunder** (`addThunder`, `native_mixer.cpp`), made from noise as the
  wind is. It comes 0.8 to 3.6 s after the strike, standing for some 270 m to
  1.2 km: the nearer, the sooner, louder and shorter, and the nearest come with
  a crack (noise under 2.6 kHz, gone by e every 0.12 s). The rumble is noise
  through two low passes at 85 Hz plus a band at 190 Hz. It swells in over a
  quarter second, dies away over 4 to 6.5 s, and rolls as its level wanders.
  It is panned to the side of the picture the bolt was on, and sent into the
  race's reverb as wet as the game's own channels, so it booms in a tunnel too.

The timings, angles and levels are the constants at the top of
`native_lightning.cpp` (`bolt::`) and `native_mixer.cpp` (`thunder::`).
`NFS_LIGHTNING_TEST` makes every race stormy, by day too, with a strike every
3 s, to look at it. `NFS_LIGHTNING_TRACE` logs each thunder, and once a second
whether the race is stormy and whether the view had a sky and the bolt a place
on it.

On some tracks and nights the game draws its view with no sky at all
(`sub_47a880` leaves `sub_47a190` out -- the horizon's mode `[0x6fbc2c]` 2,
among others), and every frame looked like one under a roof: the flash a
quarter, no bolt, no rain starting. Lightning showed on Hometown only. A roof
is short, so a run of frames with no sky longer than 6 s (`kSkylessIsOpen`,
`native_render.cpp`'s `skylessFrameDone`) is taken for open sky: the weather
falls, the flash is whole, and the bolt is drawn on the pixels nothing was drawn
on (the depth's far plane, as the sky's). The sun of such a frame, noted at
the swap, takes the main view's projection kept from the last frame whose sky
was drawn: by the swap `[0x56009c]` .. `[0x5600a8]` are the last pass's (the
mirror's, the HUD's), and the object shadows worked out through them were cast
elsewhere on the picture each skyless frame -- jumping (2026-12-10).

### Leaves on the wind

`NFS_LEAVES` (on; a number up to 3 for more, 0 or `off` for none). On the tracks
of trees -- Hometown and Country Woods (`leaves::kTracks`,
`native_particles.cpp`) -- in any weather and at any hour, a gust blows across
the road every 5 to 15 s (the first 3 to 8 s into the race), for 3 to 8 s, at 4
to 12 m/s, from the left or the right of the way the camera looks and a little
slanted. While it blows, leaves start on the side it comes from, 6 to 16 m out,
4 to 30 m (plus the gust's speed) ahead of the camera and 0.2 to 5 m up, some
40 a second at its fullest, 400 in the air at most (`windLeaves`). Each goes
with the air, a little behind it, as much of it as it catches, falls at 0.7
m/s and flutters up, down and sideways; it spins in the picture and tumbles end
over end; on the road it lies 1.2 s and is gone (`moveLeaf`). None start under
a roof. As the drops and the flakes do, they come at the camera as the car
drives into them.

The sprites are `tools/generate_leaves.py`'s: eight leaves (beech, willow,
birch, oak, maple, linden, elm, a curled dry one), each with a bent midrib, a
twisted blade, a thin stem and veins, in a 4 by 2 atlas of 128-texel tiles
(`assets/leaves/leaf-atlas.png`, copied beside the executable by CMake;
`--preview` draws them coloured). The atlas holds no colour: red is the light
on the leaf, green where it browns first (its rim, its tip, a few spots), blue
the stem and the midrib. The shader (`kLeaf`) picks the leaf by its seed, turns
it as it spins, squeezes it across as it tumbles (its back in shade), and
colours it with the leaf's own colour -- green through yellow and orange to
brown -- browned by how dry it is. Darker at night and in the weather. Without
the atlas (Android) no leaves are drawn. `NFS_LEAVES_TEST` blows them on every
track, a gust every 1 to 3 s; `NFS_LEAVES_TRACE` logs each gust and, once a
second, how many are in the air.

### Dust on the wind

`NFS_DUST` (on; a number up to 3 for more, 0 or `off` for none). On the
desert's tracks -- Redrock Ridge and Lost Canyons (`dust::kTracks`,
`native_particles.cpp`) -- and only with the weather off, gusts blow dust
across the road as the leaves blow on Hometown's, more often and thicker: every
3 to 9 s (the first 2 to 6 s into the race), for 3 to 7 s, at 6 to 14 m/s
(`dust::kTimes`). The gust, and where what it carries starts, are worked out as
the leaves' are (`stepGust`, `gustStart`; the two kinds keep their own gusts,
`s_gust` and `s_dustGust`). While it blows, two things start on the side it
comes from, 2 to 14 m out and 2 to 25 m (plus the gust's speed) ahead
(`windDust`):

- specks of sand, 5 to 10 cm across, some 110 a second at its fullest (the
  leaves' 40), 1100 in the air at most, 10 cm to 2.5 m up and most of them low
  (the height's share squared);
- clouds of dust (the wheels' `Puff`), 3 to 5.6 m across and growing, 28 to
  45% thick, some 12 a second, 120 at most, rolling along the ground.

Both go with the air nearly at its speed (75% and more of it) and swirl in it;
a speck falls out of it at 0.35 m/s once it drops and lies on the road 0.3 s
(`moveDust`). They fade in over 0.3 and 0.7 s, so none pops up ahead. The dust
is the track's sand (`dust::kColour`: Redrock's red, the canyons' ochre) a
quarter lighter, lit in the air (`kLighter`), darker at night; none starts
under a roof (Lost Canyons' tunnel). The first try (2026-12-10) showed nothing:
grains 1.6 to 4 cm across were under a pixel from a few metres on, sand on the
sand behind them, and its clouds were 10 to 22% thick. `NFS_DUST_TEST` blows it
on every track, a gust every 1 to 3 s; `NFS_DUST_TRACE` logs each gust and, once
a second, how much is in the air.

### The game's own sprites are not drawn

Every picture in the game's particle set is a 565 texel with no alpha and
nothing cutting it out, and the pool turns each quad to its particle's own spin
(`+0x38`, `+0x3c`), so **each of them was a turned square of picture over the
view**, brighter or dimmer than what stood behind it -- and the drops that land
on the camera (`dropsNative`, `sub_4cb750`) were turned rectangles of blurred
view over the view, in the rain the worst of it. So neither the pool's quads
(`particlesNative`) nor the drops on the view (`dropsNative`) are drawn at all:
`NFS_GAME_SPRITES` (`1`/`on` for them back, for a comparison).

Those two stand-ins draw under `drawingPrecision`, not under the race's own
single precision, and that was the whole bug: a race's FPU is extended by
default (`NFS_FPU_EXTENDED`, `raceControl`), so while they asked for single
precision the generated code drew instead, in **every** race -- and it drew the
game's squares, and splashed the particles that came onto the camera into the
drops on the view, however the port's own drawing was switched off. They build
a picture's polygon list and touch nothing the simulation reads; only with
`NFS_GAME_SPRITES=1` do they still ask for the race's single precision, since
the game's splash (`sub_4ca500`) then kills a particle as the generated code
would.

Nothing the port draws goes through that path, so nothing else is lost: the
dust, the grass, the spray, the smoke, the exhaust flames and the weather are
all made and drawn by `native_particles.cpp`, and with the game's kinds taken
over (`particleTakeOver`) the game makes none of its own for the pool to draw
anyway. The tyre marks, the skid polygons, the car bodies and the tracks are
drawn as they always were.

The game's sprites are still drawn wherever the port leaves a kind to the game
-- `NFS_PARTICLES=0`, or one of the switches that hands a kind back
(`NFS_TYRE_SMOKE=0`, `NFS_WEATHER_PARTICLES=0`, `NFS_WHEEL_SPRAY=0`), or split
screen, where every kind is the game's: something rather than nothing, the
squares and all. `NFS_GAME_SPRITES=1`/`on` draws them everywhere, for a
comparison.

With the squares gone the port's spray is what a wet road throws, so
`NFS_WHEEL_SPRAY` is on by default now.

### Grass, and spray off a wet road

What comes off grass is the game's particle kind 5 and the spray off a wet
road kind 10; both are taken over as dust and sparks are. Off grass the grains
are blades (`EffectParticle::Blade`): long, thin, a little bent, tumbling as
they flutter down (`turn`), a greener shade of the ground -- where the sampled
ground is green; off snow or earth they stay grains. Where fewer than three of
the samples round the spot are the world's pixels (a ground of 32-bit textures
is 0 in the alpha, like a car), all of them are taken. The spray is a pale
mist that billows out behind the wheel and hangs a moment, and fine drops
thrown up and falling back, both more the faster the nearest car goes
(`throwSpray`), in a colour of their own.

The game's kind 5 comes off some grass only: on Atlantica's and Hometown's
(surface 3) a car driving over it throws nothing, and sliding or braking on it
only the game's dark smoke (kind 6). So each frame every wheel on grass
(`groundUnder`, `native_surface.cpp`) of every car faster than 6 m/s throws
up to three blades, more often the faster (`grassFromWheels`), and the game's
smoke off a wheel on grass (the nearest wheel to where it starts,
`groundAt`) is taken over as grass instead.
`NFS_WHEEL_SPRAY` (on; `0`/`off` for none).

### Frost off snow

Snow is surface 15 (`groundUnder` 3), and the game throws nothing for a car
merely driving over it either. So each frame every wheel on snow of every car
faster than 6 m/s throws frost (`frostFromWheels`, `native_particles.cpp`),
and the game's own dust off a wheel on snow (kind 2, or kind 5) is taken over
as frost too (`throwFrost`): sharp chips of ice (`EffectParticle::Frost`) --
small faceted solids, a few sizes, thrown up and out, tumbling as they fall and
gone where they land -- and a lot of fine snow spray after them: light grains
that drift and spread wider than dirt, and now and then a soft cloud of it.
All in a colour of their own -- white, cyan and light grey -- never the
ground's. A burst throws four times as many grains and twice as many chips and
clouds as it first did (2026-11-19), and the frost in the air is held under
6000 of the pool's 9600, so a road full of cars on snow still looks thick
without the smoke and the weather being crowded out. `NFS_SNOW_SPRAY` (on;
`0`/`off` for none).

### Tyre smoke

Smoke comes off a tyre whenever it is being scrubbed -- **whenever the game
lays a tyre mark**: cornering at the limit or sliding, a wheel spun up out of a
standstill, a wheel locked under braking, the handbrake pulled. The port asks
that of the car itself each frame (`tyreSmoke`, `native_particles.cpp`) rather
than waiting for the game's own smoke: how much of the velocity is across the
car (`+0xc0` is its right -- over 1.2 m/s the tyres are being dragged over a
road they no longer roll along, full smoke at 4), and for the player's car the
pedals -- throttle `0x79c339` with the revs over half the redline (or pulling
away in first) and the car under 12 m/s (spun up), brake `0x79c33a` above a
half or the handbrake in the bits of `0x79c33b` over 3 m/s (locked); the
opponents' hard braking is a fall in their speed. And every piece of a tyre
mark, as `sub_4c6cb0` lays it, calls back into the same thickness
(`tyreMarkSmoke`, from `skidLaid` in `native_skids.cpp`): the marks and the
smoke are the same event, so an opponent's slide smokes too and no wheel the
game marks -- or the port's own launch and pedal marks -- is left out. It comes
off one of the wheels that is scrubbing, on **pavement only** (`groundUnder`;
grass, dirt and snow throw their own dust) and at the driven end when it is a
wheel spinning -- the end found by where the contact point lies along the
car's forward axis, not by the wheels' order. The game's own particle kind 6
is taken over as well (`throwSmoke`), for the wheel it names with the speed it
names.

What comes off is `EffectParticle::Smoke`, blended over the picture like a puff
rather than added to it: a dark cloud of its own colour (`noGround`), almost
black at its heart and grey as the sky catches its top, ragged by its own noise.
How thick it looks is the speed it is scrubbed at and the seconds the brake has
been held: the speed bands are 0-50, 50-100, 100-150, 150-200 and 200 km/h and
up, and each thickens fully over 1, 2, 2, 4 and 4 s of braking (a third of the
way at once); the speed's own share goes from a third at rest to all of it at
200. A wheel spun up uses the throttle for its thickness and a slide its
sideways drag, so smoke comes off at a standstill too. More of it and thicker
the denser the scrub: one to three clouds a call, a cloud every three to six
ticks a car (the gap drawn afresh each time). Each cloud's life, size, and its
height over its width are its own within a little, so no two are quite alike.
It is **heavy**: it leaves the tread with almost no upward speed, drags hard,
falls and lies on the road, no longer growing -- and is gone in six and a half
to eight seconds, fading out gradually over its last seconds. A car that holds
its speed -- hardly accelerating either way -- for a second while its tyres
smoke is **drifting**, and its clouds are the big growing ones: they start
smaller, are lighter and billow rather than fall, and keep growing, unevenly,
until they saturate -- fully grown about 1.5 times as wide and twice as tall as
the ordinary cloud. `NFS_TYRE_SMOKE` (on; a number up to 3 for more and
thicker, `0`/`off` for none).

On grass the same kind is grass thrown up instead -- see above -- so a wheel
sliding on grass throws blades and no smoke.

The game's own particle is still made for each kind taken over (the hook
calls `sub_4ca850` itself, then marks the particle free at once): skipping it
left the snow's flakes drawn as dark squares. Two more causes of squares round
particles were in the renderer: a puff's noise alone did not bring its alpha
to 0 at its quad's edge (now faded out from 0.6 of its radius), and the game's
flake and spray sprites write depth over their whole square, so the port's
particles behind one were cut away in its shape. A batch that writes depth now
writes it only where its alpha is at least 0.08 (`u_depthCut`) -- and for the
world's batches (not the cars') at least 0.5 (`kDepthCutWorld`): a faint square
of the world's still left its whole square in the depth buffer at 0.08, and the
spray and the weather behind it showed as turned boxes cut out of them, in
the rain and snow (TODOs.md, 2026-11-17). The cut discards what is under it,
so a lamp's glow (`batch.light`) has none and writes no depth: the softened glow
is 8888, the world's by its format, and all but its bright middle was cut
away -- the tail lights unlit once a race got going, with no halo and no
trails, and the brake lights barely there.

### Exhaust flames when gearing up

A car shifting up under power spits a flame out of each of the exhausts its
folder marks (`tools/car_model.py exhausts`, Marking a car's exhausts): one per
tip, a hand's width out of the pipe. A car with no `exhausts.json` throws
nothing at all, and neither does one that is coasting or is shifted through a
gear the byte at `+0x50b` does not record as one -- `engineFlames`
(`native_particles.cpp`) watches that byte of each of the sixteen cars, 1 being
neutral, 2 the first forward gear and 0x64 "none yet", and fires when it has
gone up. **Every car of the race does it, the opponents' as much as the
player's**: the loop is over the sixteen slots, each car owning a race record,
and a car finds its exhausts by the body name the race gave it (`[car+0x1e4]`,
The car's own structure) before the game's id-to-folder road is tried
(`carExhausts`, `native_exhausts.cpp`). That name is the whole answer the game
itself makes of the car's id -- the folder a racer's model, textures and spec
came out of -- so the lookup is exact, not a guess: a car marked with four
exhausts gets all four (the trace prints every tip: `cout` and `32ac` four each,
`j220` two). Traffic and cops carry a body code instead -- `0005`, `vett` -- so
a body marked once serves both a racer and the traffic built on it.

Standing still at the line with the engine revved, a car pops them instead, one
exhaust at a time, every 0.15 to 0.35 s -- a limiter's backfire rather than a
jet. Any of three things says it is being revved, because a car standing still
does not keep a throttle of its own and what the game does with its revs there
is the game's to decide:

- **the throttle**: the first player's byte at `0x79c339`, 0 to 255, above five
  eighths -- the same byte the camera's pull is off. Asked only of the player's
  car, the one the first view follows (`[[0x5e10b0]+8]`).
- **at the redline**: revs (`+0x590`) in the top seventh of the car's own
  redline, `[car+0x528]+0x1c4` (the rpm the drivetrain drives to, redline less
  200 at full demand, next to the minimum rpm at `+0x1c0`, and the rev counter's
  full scale) -- near enough the peak of its torque.
- **rising**: revs up by 60 in a frame, a blip of the throttle, which no car over
  a walking pace can be doing without the speed to go with it.

Under 3 m/s (off the velocity at `+0xa4`, which every car keeps) is the start
line; the same test catches a launch, wheels still spinning. The timer only runs
while the engine is held there, so the limiter's bounce cannot turn into a
stream of flames. An opponent cannot be at any of the three at a standstill --
its revs are the game's own working out of the speed it is driven to
(`sub_4061b0`), nothing while it waits -- so the flames at the line are the
player's.

The nitro's jet is the same particle with a branch of its own in the shader
(`v_params.w` over 0.5). Some eight of its flames lie on top of each other, so
each gives a small share of its light (`jet::kShare`) and the pile runs from the
car's colour deepened at the rim, through the colour and a lighter one, to near
white at the pipe's heart, rather than clipping to white everywhere but the rim.
They share one noise, scrolled back along the jet (`kJetFlow`,
`native_particles.cpp`), so its licks show. Sizes and numbers of flames are as
they were, and it reads the noise twice a pixel where a plain flame reads it
three times.

They are the port's particles, `EffectParticle::Flame`, drawn in the additive
pass of `drawParticles` and shaped in the shader: a ball of noise, ragged at its
edge, hotter towards its heart, white there -- the file's colour (or `#f2380a`
where it names none) out at the edge, near white in the middle. Each grows out
of nothing over 0.18 s (the square root of its age, so fast at first and then
slowing), holds its size for 0.8 s, trembles all the while on the screen -- a
dozenth of its size either way, from sines of its age and a seed of its own --
and fades and stops by its one second, no more. **They stay at the pipe they
came out of**, on the car: a flame remembers the car and where on it it burns,
in that car's own space, and is turned into the world afresh each frame from the
car's centre and axes, so it goes round corners and down the road with it
instead of hanging over the road behind. **Their own car hides them**, by
its body rather than the depth buffer: the high-detail parts of the car's
`car.fce` (out of `car.viv`, the copy the game reads; wheels left out, since
they turn) are read with its `exhausts.json`, in the same model space, into a
box tree, and each frame, in each view, five rays from the camera -- its place
in the world is -t M^T of the view's record, put into the car's space by its
axes -- to the flame's middle and four points round it are tried against them
(`exhaustBodyLetsThrough`, `native_exhausts.cpp`). The share that get through
is how much of the flame shows, and its pool of light goes with it. A hit
within 12 cm of the flame is its own pipe's mouth and does not count; a camera
inside the body's box (an in-car view, which draws none of it) cuts nothing.
The depth buffer had been left to do this and did not for the car the flame
burns on: from in front of it the flames showed through the car, and a side
pipe's through the rear bumper. Other things in front of a flame still cut it
by the depth buffer. A car on `NFS_EXHAUST_DEFAULTS`' pipes has no body read.
`NFS_EXHAUSTS_TRACE` says how many triangles each body came to.
`NFS_EXHAUST_FLAMES` (`0`/`off`) takes
them away. `NFS_EXHAUST_DEFAULTS` (off; `1`) gives every car with nothing marked
a pair of default pipes instead of none -- at the rear corners, `x` ±0.42 m,
`y` -0.27, `z` -2.05, 0.05 m across, which is where the game's own marked cars
have theirs -- so that every car on the grid can be seen to throw flames before
it has been marked; a car with a file keeps its own, four where it names four.
`NFS_EXHAUSTS_TRACE` (`1`) prints the table of what was read at startup, every
tip's place among it, and then a line the first time each car of a race shifts up
or revs at a standstill -- the folder it was found under, its revs against its
redline, how many flames, and which of the three said it was being revved --
which is how to tell that the opponents' are working, and what to tune the revs
to: a car at rest says what it climbs to, a line every 1000 rpm (`[EXHAUST] slot
0 "cout": at rest, 6820 rpm (redline 7500), 0.02 m/s`), and one the first time a
car pops on a downshift or crackles on the overrun.

**A hard downshift pops them too**, and so does lifting off at the top of the
revs: a real racing car's overrun, the unburnt charge catching in the exhaust
when the engine is dragged up to the lower gear's revs or down by the car.
A downshift from a gear into a lower one at over 4 m/s pops one exhaust or two
at once; lifted throttle at over 12 m/s with the revs in the top third pops one
every 0.1 to 0.35 s for as long as it lasts (`popFlame`). Each is **half a
flame** -- half the size and half the light of a gear change's, a crackle
rather than a jet. Only the player's throttle is a byte the port can read
(`0x79c339`), so only the player's car crackles on the overrun; every car of the
race pops on its downshifts, opponents included.

**They throw light on the road.** Each flame pools a soft disc of its own colour
under the car (`EffectParticle::Glow`, added to the picture as the flame is),
placed where the pipe is but at the height the car's wheels stand at -- a
wheel's contact point is at `+0x304`, 0x78 bytes each, and the lowest of the
four is the ground, worked out once a frame for each car that lights something.
The disc is as wide as the ball is big (a metre or so), squashed lengthwise as a
disc on the ground is seen from behind, and **faint** -- a third of the light the
flame itself is worth, so it reads as a tint spilling onto the road under the car
rather than a puddle of paint. It comes up with the flame, throbs with it and
goes out with it, and a pop throws half as much. `NFS_FLAME_LIGHT` (`0`/`off`)
takes the pools away; a number up to 3 makes them stronger (0.5 for half).

### Sun glare

By day with no weather (`noteSun`, `native_render.cpp`), the sun is where the
light the cars are lit by comes from (`[0x55e6a0]`, turned into the view, as
the shadows of what stands by the road use it). The whole-picture pass
(`glare` in the composite shader) puts it on the screen through the
projection and works out how much of it shows: of sixteen points round it,
those whose depth is the sky's or as far (over 250 m; the sky is drawn with
a depth of its own), so it dims behind trees, hills and buildings and
flickers through gaps. Then a small hot core, a warm haze round it, four faint
ghosts of the lens along the line from it through the middle of the picture,
and the blacks raised a little; faded out as the sun goes off the screen, none
when it is behind. `NFS_SUN_GLARE` (1; up to 3 stronger, `0`/`off` for none).
`NFS_GLARE_TEST=1` puts the sun straight ahead of the view, for testing.

### Grip by terrain

`src/nfs3hp/native_surface.cpp` (`surfaceFrame`, each frame from `noteSun`):
what each of the player's wheels stands on is `sub_429b40`'s -- on the ground
(`[car+0x164]` 0) and with its contact (wheels 0x78 bytes from `car+0x300`;
`[wheel+0x14]`, `[wheel+0x18]`), `[[wheel+0x18]+1] & 0x3f`, else the car's
own `[car+0x18c]`. The game's table of surfaces (16 of 0x24 bytes at
`0x553090`) has the paved ones 1 in their first dword. Seen: 1 the road, 10
and 12 paved verges, 3 Atlantica's grass, 13 Redrock's sand and dirt, 15
Summit's snow (2 grass, 8 and 9 dirt, 5 mud from the table).

The player's car, and with `NFS_GRIP_ON_OPPONENTS` (on) every other car in
the race too -- racers, cops and traffic, the list at `[0x5efc48]`
(`[0x5efda0]` of them), their driving left as it is -- and gently, never
enough to lose it. Each tick of
the race's clock (64 a second), by the share of the four wheels on each
surface, none below 15 km/h and all of it from 32 km/h:

| Surface | Drag (speed lost) | Steering softer | Slip kept | Shake |
|---|---|---|---|---|
| Grass | 0.030 | 0.9 | 0.10 | 0.10 |
| Sand, dirt, gravel | 0.030 | 0.7 | 0.25 | 0.14 |
| Snow | 0.017 | -0.45 (sharper) | 0.45 | 0.06 |
| Mud | 0.045 | 1.0 | 0.15 | 0.08 |
| Other, not paved | 0.015 | 0.4 | 0.10 | 0.08 |

- **Drag**: the speed along the ground less, each second, drag times the
  speed and 10 m/s more (to 40). Tested on Redrock: after 4.5 s of full
  throttle 24.6 m/s on asphalt, 23.2 as if on grass, 22.3 as if on mud, and
  slowing down faster off the throttle.
- **Steering**: the yaw rate (`[car+0xe8]`) less by this fraction a second;
  on snow (below 0) more instead -- a little oversteer, only while turning
  and below 1 rad/s. Tested with every surface as snow on Redrock: the
  same steering gave 0.26 rad/s of yaw against 0.21, twice the sideways
  slide (1.4 m/s against 0.7), and the car straightened as before; about 4%
  slower after 4 s of throttle.
- **Slip**: of the sideways speed (along `[car+0xc0]`) the tyres took away
  since the last tick, this fraction given back -- at most 0.3 m/s a tick,
  and never past 2.5 m/s sideways.
- **Shake**: up and down by up to this many m/s, and a hair of yaw, more
  with speed.

`NFS_SURFACE_GRIP` (1; up to 3 stronger, `0`/`off` for none).
`NFS_SURFACE_TEST=grass|dirt|snow|mud` treats every surface as that one -- its
grip, and the marks, dust and frost it throws -- and
`NFS_SURFACE_TRACE=1` (or a number of ticks between lines) logs the wheels' surfaces (`[SURFACE]`), with the first
four bytes of the polygon each wheel touches and whether the game has that surface paved (`p`), for testing.
Dirt was 0.020 and 0.5 at first, as gentle as snow: on Lost Canyons' dirt verges (surface 13) it was felt
not at all (2026-11-21); now it slows as grass does.

**Dirt thrown from the wheels.** As grass throws its blades (`grassFromWheels`), sand, dirt and gravel
(surfaces 8, 9, 13) throw grains and now and then a puff of dust from each wheel on them, every car going
faster than 6 m/s, more often the faster (`dirtFromWheels`, `native_particles.cpp`). The game throws its own
dust there only while a car slides, and only off some of it.

### Spike strips (in the making)

`src/nfs3hp/native_pursuit.cpp`, off unless `NFS_SPIKE_STRIPS=1`: a cop that
has kept ahead of the player lays a 7 m strip across the road two car lengths
behind it and waits beside one end; each wheel that crosses it counts, and a
car slows (top speed 12% and the speed it gains 15% less a tyre) for 8 seconds
and 4 more a tyre. It works in a test (`NFS_SPIKE_TEST=1`), but neither the
strip nor the waiting cop shows on the screen yet, so it stays off.

### Traffic lighter, cops heavier and faster

A car's mass is at `[car+0xb0]` with 1 over it at `+0xb4`, its three moments of
inertia at `+0xf0..+0xf8` with theirs at `+0xfc..+0x104` (read from a race:
1472 kg the player's car, 1700 and 1800 two traffic vans, 1668-1672 the cops).
The first time a traffic car (`[car+0x200] & 0x10`, set by `sub_428700`) or a
cop (`& 0x20`) is driven, `aiDrive` scales all of them -- traffic by
`NFS_TRAFFIC_WEIGHT` (0.5), cops by `NFS_COP_WEIGHT` (1.25) -- and again
whenever its mass is not the one it set. The game's driving of these cars
(`sub_4071a0`) never reads the mass: they are pushed by their pull, not driven
through their wheels, so only how they hit and are hit changes.

The cops are also faster (`copTune`, `NFS_COP_PACE`). An opponent's pull is
read from its car's table by its speed (`sub_4064f0`: `[car+0x528]+0x2ec`, a
float for each m/s to 111, at `[car+0x7c4]`), and it aims for a speed the game
sets (`[car+0x7b0]`). A cop's pull is the table read at its speed over `top`
-- the curve stretched up the speeds, so it keeps pulling where the stock car
runs out -- times `pull`, and its aim is times `top`: the Pursuit Corvette
(`traffic/pursuit/0005`) 1.20 and 1.12, the Pursuit Diablo (`0001`) 1.15 and
1.15, the rest of the force 1.10 and 1.08. Which car by the folder the race
gave it (`[car+0x1e4]`). On Redrock's Hot Pursuit the patrolling cops' top
speeds went from 34.6-37.3 m/s to 37.4-41.5 m/s.

**A cop's ram is not undone.** The opponents' gyroscope (`gyroTick`,
`NFS_AI_GYRO`) lets go of a racer a cop has hit: while it touches another car
(`[car+0x170]` nonzero, neither a wall's 0x4xxxx nor a track object's 0x6xxxx
-- the game says what kind of thing, not which car) with a cop's centre within
7 m of its own, and for 1 s after (`copContact`, `native_ai.cpp`), so the push
moves it as it should.

### Backup for the player's cop

`src/nfs3hp/native_backup.cpp` (`NFS_COP_BACKUP`, 2; `0`/`off` for none, up to
4). With the player driving a cop, Hot Pursuit has no cops of the game's own
(`sub_474640` sets `[0x6fd524]` to 0: six racers and one car of traffic), so
there is no one to call. `backupGrid`, called where the race's counts come
together (`pursuitGrid`, 0x474b15), adds the backup's cops to the count --
within the sixteen slots and the eight cops the game can drive -- and the game
makes and places them as it does any race's cops. They are the track's own
cop car: the game makes every fourth cop the Pursuit Corvette (`sub_473890`,
from its caller's count), so `backupCopModel` (from `copModel`) gives the
backup's cops the car the track's region would (`[0x6fd4ac]` through the jump
table at 0x473868: 0x1f5, 0x1f6, 0x1f7, else 0x1f4), unless the game's own flag
makes every cop a Diablo.

**Benched.** From the start they wait off the road: put on the road (below) at
the node half the track away from the player, then held 60 m over it
(`kParkLift`), standing, out of every pursuit (`sub_401a80` ends a chase the
game starts for one), their driving step left out. Nothing hits them, the map
does not show them (it shows the cops that chase) and nobody sees them. When
the player comes within 400 m (`kParkClear`), they move on.

**Called.** Pressing H (the siren) on a racer starts the game's chase:
`sub_4018b0` puts the cop in the racer's pursuit (`[racer+0x628]`), sets
`[cop+0x624]` to the racer and the siren's bit (`[cop+0x710]` & 0x10). When the
player's chase turns to a racer, or its siren comes on again, and the backup is
ready, it is called for 20 s (`kActiveSeconds`). Each cop is put on the road
ahead of the racer -- the first 50 m on along the track's nodes, the next 75 m,
100 m at most (`kAheadFirst`, `kAheadStep`, `kAheadMost`) -- as the game puts
a car back on the road (`sub_429100`: `sub_428d60` at the node, lifted by
`[0x5efdd0]`, less where `sub_420bf0` says it is covered, then `sub_428970`),
and joins the racer's pursuit through `sub_4018b0`. Which way a car drives is
the game's driving's (`sub_4076b0`): along the track's nodes, against their
order when bit 0x10 of `[car+0x621]` exclusive-or'd with the race's
`[0x6fd4c0]` is set. A cop keeps the way it was made with, so one put on the
road could set off away from the racer, and one turned round by hand alone
fought its driving and spun on the spot. So each is given the racer's way --
by the racer's velocity against the road from its node to the next (`carWay`,
`setWay`) -- before it is put on the road, turned round about its up (its right
and forward axes negated) if `sub_428d60` left it facing the other way
(`faceWay`), and started at 75% of the racer's speed (`kStartShare`).

Every tick of the call each cop is kept on the target: the racer the player
chases now (switching with H moves the backup too), or the one it was called
after. The game's own cops' logic hands a cop whatever racer it comes across
once its chase ends, so a cop found in another pursuit, or chasing another car,
is taken out of it (`sub_401a80`) and joined to the target's again
(`keepOnTarget`), and its way is kept the racer's. Ahead of the racer a cop
aims at 85% of its speed, to be caught (`kLetBy`); behind it, 10 m/s faster
(`kRamFaster`), and within 40 m it is pushed sideways onto the racer's line at
up to 6 m/s2 (`kRamRange`, `kRamPush`). After 20 s the cops are
benched again, and the backup cannot be called for 15
s more (`kCooldownSeconds`).

The calls into the game are made at the top of a car's driving step
(`aiDrive`), the registers saved and put back round them. Not in a network race
or split screen. `NFS_COP_BACKUP_TRACE` logs the cops added, each call and
each cop put on the road, and each benching.

**On the HUD** (`native_backup_gauge.cpp`, `NFS_BACKUP_UI`, on): right of the
EMP's charger and its lock bar (`empGaugeRight`), on the nitro bottle's line
and as tall as the charger, BACKUP UNITS in the HUD's font over two police light
bars, one over the other, and a thin bar right of them. Charging, the lights are
dark and the bar fills from slate to white; ready, the bar is full and both
lights glow, pulsing gently; called (20 s), each light flashes blue then red, the two
out of step, and the bar drains with the call's time, swinging from blue to red
and back. The light bars are `tools/generate_backup_lights.py`'s: SVGs
(`assets/backup/light-bar-*.svg`) rendered into one atlas of four tiles --
dark, blue lit, red lit, both lit (`assets/backup/backup-atlas.png`, copied
beside the executable by CMake) -- drawn on their own overlay layer,
`OverlayBackup`.

### The cops' EMP

`src/nfs3hp/native_emp.cpp` (`NFS_EMP`, on), each frame after the nitro
(`surfaceFrame`). Every cop (`[car+0x200] & 0x20`) fires greedily, locking as
the player does (`copHunt`): its target is the racer (an opponent, `& 8`, or the
player's own car when it is not a cop -- its kind is 5, without the 8, so until
2026-12-10 no cop ever aimed at the player) it chases (`[cop+0x624]`, the game's pursuit), or failing that the
nearest racer ahead of it (in the half in front of its car) within the lock's
range (200 m, `NFS_EMP_LOCK_RANGE`) that may be fired at; the lock builds while
the target is ahead within that range, full in 2 s (`NFS_EMP_LOCK_SECONDS`),
and drains at half that rate out of it; a target beyond 400 m is let go. The
moment the cop is charged (10 s, from the start and after each shot) and
locked, it fires. A racer under an EMP, or out of one by less than 3 s, is not
fired at. A backup cop waiting off the road (Backup for the player's cop) does
not. None in a network race; `NFS_EMP_AI=off` keeps the cops' to themselves.
(Until 2026-12-10 a cop had to keep 5 to 35 m behind its racer, within 2.5 m
across, both going the same way, for 3 s on end -- seldom met, so the cops all
but never fired.)

**A shot takes 1.5 s** (`NFS_EMP_ACTIVATE_SECONDS`, `takeShots`): fired, the
charge is spent at once, but the EMP lands only if the target stays within the
lock's reach (200 m) of the car that fired it all that while; out of reach, or
out of the race, before then and it fails -- nothing comes of it. The player's
charger says EMP FIRING while its shot takes, and FAILED, red and shaken, for
2 s when one fails.

**What it does**, for 15 s on an opponent and half that, 7.5 s, on the
player's own car (`NFS_EMP_SECONDS`, `kPlayerShare`):

- **Its speed held under half its top speed** (`NFS_EMP_SPEED`, 0.5), the
  player's car as much as an opponent's. Its top speed is its own table's
  (`[car+0x528]`, each car's own copy, loaded each race by `sub_42c700`):
  where its pull by speed (`+0x2ec`, a float a m/s to 111, what the opponents'
  driving reads, `sub_4064f0`) comes to nothing, or failing that its top
  gear's reach at the redline (`+0x1c4` over `+0x94 + gear*4`). Faster than
  that as it is hit, it slows to it at 6 m/s2; there, it cannot go over it
  again. Its velocity is held so each frame; an opponent's own speed too
  (`[car+0x7c4]`: its driving keeps that and puts the velocity back from it),
  and each step of its driving its aim (`[car+0x7b0]`) is cut to the cap
  (`aiDrive`) and its pull is none at or over it (`aiPull`, `native_ai.cpp`,
  through `empSpeedCap`). The gears are not touched (until 2026-12-09 they
  were cut short, by lowering the gear count at `[table+8]` that every
  gearbox reads -- which slowed the player, but not the opponents, whose
  speed is their driving's).
- **The handbrake pulled**, hard, for the first 1.5 s
  (`NFS_EMP_HANDBRAKE_SECONDS`). The player's is its own handbrake bit (`0x04`
  of `0x79c33b`) set as the controls are read each frame, before they are
  queued (`readRaceControls`, `native_controls_pipeline.cpp`), so the game's
  own physics locks the rear. An opponent's driving reads no such bit, so a
  locked rear is made for it: 7 m/s2 off its speed along its way and its turn
  pushed on (2 a second, up to 2 rad/s), the tail stepping out.
- **The steering fought.** 2 s of the yaw rate (`[car+0xe8]`) taken hard (5 a
  second: the car hardly turns), then 1 s of it pushed on (3 a second, up to
  2 rad/s: it turns far more than steered), by turns until it is spent. On the
  ground only, as the surfaces' own feel.

**The player's own.** Driving a cop in Hot Pursuit (one player), the player
has one on a key of its own (`NFS_EMP_KEY`, E; Controls lists it as EMP). Its
charger fills in 10 s (`NFS_EMP_RECHARGE`) from empty. The key picks its
target while it is not ready: the first press the racer the player chases --
the game's own chase, the siren's (H as shipped): `[car+0x624]`, which
`sub_4018b0` sets once the siren's bit (`+0x710` & 0x10) is on and the nearest
speeder (`+0x730`) is near enough (`sub_4053b0`) -- otherwise, and on each
press after, the nearest racer ahead of the player (in the half in front of its
car) within 400 m, the present target left out so a press changes it; with
none ahead, no target.
The lock on it builds while the target is ahead (in the half in front of the
player's car) within 200 m (`NFS_EMP_LOCK_RANGE`), full in 2 s
(`NFS_EMP_LOCK_SECONDS`), and drains at half that rate out of range, so a bend
that hides it costs little. Charged and locked, it fires by itself; the lock
starts again after.

**The two targets boxed.** So the EMP's target and the chase's are not taken
for each other, each has a square round it on the screen with its name over
it: CHASE, white, and EMP in the lock's colour (amber while it comes, cyan
locked, red under an EMP already), the lock's bar under it. One car both: the
EMP's square inside the chase's, CHASE over its left, EMP over its right. The
car's box (2 m across, 4.6 m long, 1.4 m high) is projected into the main view
as the particles are (`markTargets`, `native_particles.cpp`, with the view's
matrix at `+0x44`, its place at `+0x38` and the projection at
`[0x56009c..a8]`), its bounds handed to the HUD in the game's pixels
(`empSetTargetBox`) and made HUD units by the HUD's height (`[0x7cdacc]`); the
square is 1.15 times the larger side, 14 to 240 units. A car with a corner
behind the camera is not boxed.

**On the screen** (`native_emp_gauge.cpp`, `NFS_EMP_UI`). A cell right of the
nitro bottle (`nitroGaugeRight`), as tall as it, its own overlay layer
(`OverlayEmp`): ten bars lit from the bottom as it charges, electric blue to
cyan, a bolt over them; a thin bar right of it fills amber to cyan as the lock
on the target comes (`empLock`). Over it: CHARGING while it fills (first,
whatever the target is doing), then NO TARGET, TOO FAR 340M, TARGET HIT
(under an EMP already), LOCKING, and EMP READY, the cell pulsing white-cyan. A press that cannot
fire turns the words red and shakes them. Which cars are in the race is told
by their race record (`[car+0x220]`, one of `0x6fd52c`'s), as the cops' lights
tell it -- not by the count at `[0x6fd510]`, which is the racers': the cops,
the player's own cop car among them, stand in the slots past it. Whether the
player has an EMP is logged once as it changes (`[EMP] the player drives a
cop`). The player's own car hit shows it in red,
draining, with the seconds left (`EMP 12`). Flat quads and triangles and the
HUD's font: no art of its own. The flash -- the player hit (full) or firing
(about half) -- is the whole-picture pass's (`empFlash` in the composite
shader, `glide2x::empFlash`): a blue vignette, the picture's edges lit blue
and its middle left alone, pulsing twice over 1 s (each pulse a squared sine,
the second a third weaker) -- lit, never darkened. While the player's own car
is under an EMP the same vignette stays on after that, pulsing gently between
0.3 and 0.65 of the flash's strength every 1.6 s, coming in over 0.6 s and
fading over the EMP's last second (`kHitGlow*`).

`NFS_EMP_TEST`: the first cop fires at the player 5 s into the race, wherever
it is. `NFS_EMP_TRACE`: who fires at whom, the gears cut and put back, and
once a second the player's charger.

### Blocks held at less detail

The track is drawn from the list of the block the camera is in (`sub_41cdc0`,
the block record's `+0xb4`: entries of a 16-bit block and a 16-bit level, -1
ending it). A level of -1 leaves it to the distance (`sub_41aa60`: 2, all of
it, nearer than the view's first middle distance `[view+0x40]`; 1 nearer than
the second, `[+0x44]`; 0 beyond), and at View Distance Full both middle
distances are the far one, so all of it is drawn. But some entries name a level
of their own -- across the nine tracks about 100 of them 0 or 1 (and 440 at 2)
-- and from where those lists are used those blocks were drawn at their least
detail whatever the distance: coarse, pale terrain beside whole terrain as far
away. Once a race (`blockDetailTick`, `nfs3hp_main.cpp`) every entry at 0 or 1
is left to the distance like the rest; 2 is already all of it and stays. Below
Full the distances still decide. `NFS_BLOCK_DETAIL` (on; `0`/`off` the track's
own levels); the count raised is logged once a race (`[VIEW]`).

### The horizon wrapped round the camera

The horizon -- the far mountains and their clouds, each layer drawn by
`sub_479680`, `sub_4799d0` and `sub_479b90` -- is a flat strip standing in front
of the camera, square to where it looks. `sub_479500` makes its two rows of nine
points (`sub_4792e0`: two given, the rest a step apart), eight segments of one
picture each, each segment a sixteenth of a turn of the horizon's picture and
R x 2pi/16 wide at R (`[0x55d1c8]`) from the camera; the strip slides by up to
a segment to keep the picture to the world as the camera turns. So one side
reached as little as three segments out, a half angle of atan(3 x 2pi/16),
about 50 degrees. The game's 4:3 view is 45; a 16:9 race opens it to about 53
(`widescreenHalfAngle`), the speed and the nitro wider (`projectionSet`), and
whenever the slide went the wrong way one side of the picture had no horizon:
the clear colour behind, a straight edge leaning with the camera's roll (Rocky
Pass's forks, with or without the port's drawing).

`horizonStrip` (`native_render.cpp`, at the top of `sub_479500`) runs the game's
own and then bends each row round the camera: every point kept at its distance
and height, turned from straight ahead by a sixteenth of a turn for each segment
it stood along the strip. The eight segments then reach round 180 degrees, each
exactly the sixteenth of the horizon its picture shows, so the short side is at
least three segments, 67.5 degrees, out. No point is turned past 80 degrees
(`kTurnMost`), the rest of the strip held there: further round, towards and
behind the camera, a corner projects through it and its quad -- the trees of a
layer and all -- was flung across the sky. The points are the camera's own
(`sub_479370` turns them by the view's rotation alone), so every row is bent
round the origin in every frame -- an earlier try that searched for the camera
left the strip flat in some frames and bent in others, and the horizon's sides
jumped back and forth as it switched; a row that is not level is left flat.
`NFS_HORIZON_WRAP` (on; `0`/`off` the
game's flat strip); `NFS_HORIZON_TRACE=1` says once a second how far the rows stand.

### The world drawn as of the moment it is drawn

The race moves in ticks, 64 a second (`[0x7d3684]`), and a frame shows the
state of the last tick it caught up to. Frames do not hold whole ticks: at 30
to 45 ms a frame, one carries 2 ticks of motion and the next 3, now and then 1
or 4 -- half as much ground again from one frame to the next at the same speed.
A tick at 300 km/h is 1.3 m, so the road surged and held back by about a metre
several times a second, and the motion blur, made of each frame's own motion,
pulsed with it. The fence of `NFS_FRAMES_IN_FLIGHT` evened out how long the
frames take, but not the whole ticks in them (2026-12-10).

`NFS_SMOOTH_MOTION` (off; `1`/`on` to try it) draws each frame as of
the moment it is drawn (`native_effects.cpp`, `smoothFrameBegin`). A steady
clock is kept against the real time: the least lag of the race's clock behind
it seen lately -- the moment just after a tick -- creeping up by 2 ms a second
so a slower timer is followed. The frame is the lag now over that past its last
tick, at most 1.5 ticks, and 0 with the clock standing (a pause). As the frame's
first view is set (`cameraToView`, `sub_422850`), every race car's centre
(`+0x98`), the place its body is drawn at (`+0x910`, worked out from the centre
each tick by `sub_401b50` and read by `sub_4b9bc0` for its body, lights and
shadow) and its wheels' contacts (the suspension records' `+4`, 16.16) are
moved along its velocity (`+0xa4`) by that much, and the player's cameras --
the chase or the cockpit, and the mirror -- with its car; a camera standing off
(a replay's) is not. At the swap (`onSwap`, `smoothFrameDone`) the same amounts
are taken off again, before the race's next tick, so the physics, the AI and
the collisions never see them. The cars' turning is not carried forward, only
their travel. Off by default (2026-12-10): with the rumble at speed off too
(`NFS_SPEED_SHAKE`), the road runs smooth without it. The first try moved `+0x98` alone: the cars were drawn where they
had been and the cameras ran on ahead of them, pulling in and out. `NFS_SMOOTH_TRACE` logs each frame's ticks, how far past its tick
it was drawn and how far the player's car was carried.

### Speed you can feel

**The camera pulled back.** `sub_422850` turns a camera -- its place, then its
axes a row each: right, up, the way it looks -- into a view's matrix.
`cameraToView` (native_effects.cpp, hooked at its top) moves the first
player's main chase camera back along the way it looks, and up a quarter of
that, before the matrix is made, so everything after -- culling, the copy of
the view the game keeps -- agrees. How far eases towards the throttle's share
(`0x79c339`, 0 to 255) of `NFS_CAMERA_PULL` (1.2 m), out over about a second
and in over half of one, by the race's clock. A chase camera is one 3 to 15 m
from the car and looking at it: not the cockpit or bumper views, not the
replay's television cameras.

**Motion blur.** In the whole-picture pass (`motionBlur`), the world streaks out
from the middle at speed, as a star field does. A band down the middle of the
picture is left sharp: the whole width at 80 km/h and under (nothing blurred),
narrowing with the first player's speed (`[car+0xb8]`, sent each frame by
`colourGradeTick`), smoothstepped, to the middle half at 250 km/h and over (none at night, `[0x6fd4c8]`) -- the outer
quarters streaked. A pixel in a side band is averaged with eight samples along
the line back towards the middle, their start jittered per pixel; the streak is
longer the further past the band's edge, the faster (the speed's share times
`NFS_MOTION_BLUR` times 2) and the nearer the pixel (20 m over its distance, 0.3 to
1.6), at most 6% of the view's height. Never blurred nor taken into a blur: the
cars (0 in the picture's alpha), the lamps (the pixel itself, where the light
layer is lit, while it is drawn) and the sky, so the sun and its glare (added
after the blur) stay sharp. An ellipse round the middle came first; the bands
blur half the picture at full speed instead of more than four fifths, which is
most of the pass's cost. `NFS_BLUR_TRACE=1` logs the speed, strength and band
once a second (`[BLUR]`); `NFS_BLUR_TRACE=2` draws what the blur did in
colours (dark: sharp; green: blurred, brighter the longer; red: a car; blue:
the sky; yellow: a lamp; a magenta tint: no blur sent).

**Motion blur by depth** (`NFS_BLUR_MODE`, `depth` by default; `triangles` is
the blur below, as it was). No triangles: every pixel that is not sky, a car or
a lamp is streaked, by how far it is from the middle of the view (nothing at the
middle itself, growing smoothly to the whole at `BLUR_CALM`, 0.6 of the way out,
and then with the square of how far out the pixel is, so the edges
streak longest) and by how near it is (`24 / z`, 0.1 to 2, and none from 120 m
to nothing at 400 m: the near blurs most, the far not at all, the road under the
car and the verges as well as what is to the sides). The direction is the
camera-motion reprojection below, which was already how the streaks ran, so the
streak follows how each pixel really moved (2026-11-28, `u_blurDepth`).
Until 2026-12-24 a round clear patch in the middle was left sharp, shrinking
with the speed; the streaks along the camera's motion began at its edge at more
than half their length, which showed as an ellipse. Now nothing switches: the
streaks lengthen from the middle out, shorten from 120 m to 400 m, and the blur
fades in as a streak goes from 1 pixel to 3 (`BLUR_FADE_PX`; under 1 the eight
samples are saved).

**Motion blur at half size** (`NFS_BLUR_HALF`, on; `0` for the whole size).
The blur is worked out in a draw of its own before the composite, into a
target half the world's width and height (`m_blurHalf`): the composite's own
program with `u_blurPass` 1, each pixel at the corner of four of the world's,
so its one read of the picture is their average. It writes what the blur made
of the pixel times how much it smeared it, and how much (`g_blurTook`: 1 where
the streak is 3 pixels or longer, less for a shorter one, 0 where it was left sharp). The composite reads
it back scaled up (`u_blurred`, unit 9) and adds it over the picture by that
share -- but on a car's own pixels (0 in the picture's alpha), which stay
sharp at full size. Done in the composite, the blur's eight samples a pixel
ran at the frame's size even with `NFS_RENDER_SCALE`, and on an Intel UHD it
cost about a third of the frame (2026-12-11); at half the world's size it is a
quarter of the pixels or less, and what it smears is soft anyway.
`NFS_BLUR_BENCH=1` draws the blur whole whatever the speed, its streaks
straight out from the middle, for `tools/bench_fps.sh`, whose own car stands
on the grid.

The blurred part of the older, `triangles` mode is the left and right of the four triangles the picture's
two diagonals cut it into (2026-11-19, after side bands): each grows with the
speed, a triangle of the same shape whose tip moves in from the middle of its
edge at 80 km/h to the picture's middle at 250 km/h -- the top and bottom
triangles, the sky ahead and the road under the car, never streak.

The streaks follow the camera's own motion where it is known (2026-11-19):
each frame's main view hands the renderer how a point in it was placed in the
last tick's view (`noteSun`, `native_render.cpp`: R = M^T M', T = t' - t R from
the view's matrix at +0x44 and translation at +0x38, kept between ticks, none
on a new race, a cut of more than 8 m a tick or a stopped clock). The shader
puts each pixel back in the view from its depth, moves it by R and T and
projects it: the streak is how far it moved over the tick, times 0.35 of the
strength and the side band's growth, to the band's cap. So the road streaks
along itself, what stands close beside it hard, the distance hardly at all,
and a turn smears the picture sideways; the outward stretch stays radial. Cars
-- moving with the camera -- are left sharp as before.

What the wheels throw off the ground -- grains of dirt and sand, grass blades,
chips of ice (`EffectParticle::Grain`, `Blade`, `Frost`) -- is left sharp too
(2026-12-14): a few centimetres across and flying back past the camera, smeared
at speed they were all but gone. They are drawn in a run of their own after the
other blended particles (`drawParticles`), writing the picture's alpha towards
0.6 (`particles::kSharpAlpha`, through `glBlendColor` and `GL_CONSTANT_ALPHA`)
where the rest leave it alone; the blur leaves anything under 0.9 (`BLUR_SHARP`)
as it is and takes no sample from it, as it does a car's 0, while the passes that
look for a car (the shadows, the sun on the paint, the trails) still test 0.5 and
take a grain for the ground. Dust puffs and smoke are still smeared.

The motion is the same span of time every frame (2026-12-10): as many ticks as
the frames hold on average, eased over about a second (1 to 4 ticks), not the
ticks this frame holds. A frame holds whole ticks -- at 30 to 45 ms one holds 2
and the next 3 -- and the motion handed over was the frame's whole, so the
streaks were half as long again on one frame as on the next: the picture
stretched out and back by the blur several times a second at speed, which read
as the road in front shifting back and forth. A frame of more than four ticks
(a hitch) had no blur at all. Now the frame's motion is cut to one tick's (the
rotation's difference from none and the translation divided by its ticks, the
rotation made orthonormal again) and taken over the span; up to 12 ticks count
as motion. `NFS_BLUR_TRACE` adds the frame's ticks and the span once a second.

The speed sent used to be 0 on any frame where the race's clock (64 ticks a
second) had not moved since the last one -- at a frame rate over 64 most
frames, so the blur was mostly not there. It now keeps the last speed, and goes
to 0 only once the clock has stood a quarter of a second (a pause, the
countdown).

### The lamps' glow, and their trails

**A soft glow.** The game draws a lamp's glow -- head and tail lights, the
street's lamps -- as a sprite added onto the picture: `glw0` (64) and `glw3`
(32) from `gamedata/render/pc/sfx.fsh`, grey with its alpha the same as its
grey, tinted red for the tail lights by the vertex colour. Both are a star of
hard spikes round a white dot. They arrive twice: in 32 bits (8888), and as
the race's own copy in 16 (4444), which is the one the cars' lamps use.
`setTextureData` knows them by their texels (FNV hash: 8888 `0xfe572da0` and
`0xe0a827c2`, 4444 `0x0ddae155` and `0xedcd8669`); a 4444 one is widened to
8888 first, so that the new falloff has the steps it needs. `softenGlow`
redraws each as a hot core in a wide, slow falloff, gone before the circle's
edge, with 12% of the star left in, and builds every smaller level the game
supplied again from the first (the GPU uses those for a lamp drawn small, and
the game's kept the star). As what such a sprite adds is its texel squared,
the texel is the square root of the light wanted.

**The halo.** The glow textures are marked (`Texture::light`), and every batch
drawn with one (`Batch::light`) is drawn a second time onto a layer of the
lamps alone (`m_lightLayer`, full size, with levels; it shares the picture's
depth buffer, so a lamp behind a car stays hidden). In the whole-picture pass
the layer's smaller levels (2, 3.5 and 5) are added back round each lamp, times
`NFS_LIGHT_GLOW` (1) by 0.8, and the layer is emptied for the next frame.

**Tail lights' afterglow and flare** (2026-11-28; before, a line of up to 16
copies of the glow, 12 m long, which read as straight lines laid over each
other and took a third of the frame). `lightGlow` (native_vertices.cpp,
sub_492370's stand-in, which `sub_4b8740` calls for a car's lamps) draws, after
a red glow, up to 6 more of it behind it along the car's way (`[car+0xa4]`), a
third of a glow apart so they run together, their light falling off as
`0.55 exp(-2.2 t)` and their size by a quarter over the length, which is 0.12 m
for every m/s past 80 km/h times `NFS_TAILLIGHT_TRAILS` (1), at most 2.5 m: one
soft smear under the lamp. The car is the one of the 16 at `0x5e1120` within
3.5 m of the light (the cars' lamps are drawn by generated code in a race at
extended precision, so there is no caller to tell). A glow within 1.5 m of the
camera is left out and one within 2.5 m faded, and one nearer than 6 m is no
bigger than at 6 m, so the player's own does not blot out the screen. White
and amber lamps leave none.

With the halo, a short **horizontal lens streak** (`NFS_LIGHT_FLARE`, 1; `0`
off): the lamps' layer at level 2, 8 taps each way 5 pixels apart weighed
`exp(-0.32 i)`, added times 0.16 -- the anamorphic glare of a camera.

**The streak at speed** below is kept short: k is 0.15 (was 0.45) times
`NFS_LIGHT_TRAILS`, and it is not added on a car's pixels.

**The streak at speed.** A light going as fast as the camera -- the player's tail
lights, a car alongside -- leaves its trail on the road behind it, which on the
screen lies further from the view's centre than the lamp, on the same line
from it. So each pixel takes the brightest of 16 samples of the lamps' layer
(level 1.5) along that line towards the centre, at its distance from it over
1 + k t, t from 0 to 1, weighted 1 until t = 0.8 and tapered to 0 at 1 (it faded as 1 - t until
2026-11-28, which left the far end of a streak dark beside the lamp end), times 1.6, and adds what of that is
not a lamp itself. k is 0.15 times `NFS_LIGHT_TRAILS` (1; 0.45 until 2026-11-28), coming in from
10 m/s and whole from 35; the centre is the
projection's (`[0x5600a4]`, `[0x5600a8]`). It costs a pass over the screen and
a second draw of the few lamp sprites.

### The cars' paint

A car is drawn twice: its body with its own texture, then the reflection the
game adds over it (blending off, additive) from a sphere map, whose
coordinates `sub_49db70` works out from each vertex's normal turned into the
view (`envMapCoordsNative`). With those turned normals at hand, the port keeps
how squarely each vertex faces the view -- `|z|`, a byte, 1 edge-on to 255
face-on -- for the frame (`noteCarFacing`, `carFacing`), and THRASH's drawing
passes it with the vertex (`thrashBatchVertex`, the vertex's spare third
combine byte; every other vertex carries 0). In the reflection pass the shader
shapes the reflection by it (`u_carShine`): faint where the paint faces the
eye, strong towards the edges as a lacquer's is (a Schlick-like
`0.3 + 2.2 (1 - facing)^3`), and its dim parts brought down and its bright
ones up (`0.45 r + 1.9 r^2`), so the highlights are spots and streaks along
the fenders and the deck rather than a wash over the whole car. The facing is
interpolated across each triangle, so the shine follows the body's curves and
not its facets. `NFS_CAR_SHINE` scales it, 1 by default; 0 is the game's own
reflection. The models themselves are the game's: their polygon counts are
what they are, but for those of the cars done in detail (The Corvette in detail and
the ones after it).

**Paint types** (`NFS_PAINT`: `gloss`, the above and the default, `chrome`,
`matte`, `iridescent`, `candy`, `pearl`; for every car, the showroom's included, for now). The
shader is told which of a car's two passes it draws (`u_paintPass`: the body,
blended, 1; the reflection, added, 2) and works on each:

- Chrome. The body's texture goes 30% grey, keeping most of its hue, and is
  lifted a little (a power of 0.85), so a dark car still shines. The reflection
  pass cannot see the body under it, so its blend becomes the body *times* a
  factor (`GL_DST_COLOR`, `GL_ONE_MINUS_SRC_ALPHA`: out = body x (rgb + 1 -
  a), any factor from 0 to 2): 0.5 + 0.8 r of the sphere map (r taken a third
  of the way from its grey), and 5.5 (r - 0.6)^2 more for what of it is over
  0.6 (the highlights), a good deal more towards the edges (up to 1.4 times) --
  from some 0.6 to the full 2 times the body, so the dark of the sphere map
  deepens the paint and its highlights burn through it: a mirror's contrast,
  in the paint's own colour. The first factors (0.2 + 2 r^1.5, then 0.62 + 0.8
  r) read as a black-and-white car and as the sphere map over the paint; the
  next (0.85 + 0.3 r, 0.8 to 1.4 times the body) and a body lifted by a power of
  0.6 with half its colour gone were too flat and pale -- ghostly, not shinier
  than the gloss (2026-11-27). What the body's texture has dark -- the tyres,
  the glass, the grille -- stays dark, where light added would have chromed
  them. The factor is worked out after the fog and the gamma and eased towards
  1 as the fog takes the car, so a fogged car is fogged as its body was.
- Matte. The body a shade flatter (12% towards its grey, 4% darker); the
  reflection's lacquer gone, a faint broad sheen in its place, strongest
  towards the edges. The glass loses its shine too: the passes do not tell it
  from the paint.
- Iridescent. The gloss, coloured by a thin film whose hue turns with the angle
  (a cosine spectrum, one hue face-on, round to others by the edges), and a
  little of that colour added at the edges by itself, so a black car shows the
  film as well as a white one -- as much of it as the sphere map is bright there
  (all of it from 0.3, `kFilmLit`): added whatever the light, it glowed pale
  over a car at night (2026-12-11).

- Candy. The body deeper and richer: 40% more saturated about its grey, then
  darkened in its middle tones (a power of 1.25), as the colour under a
  candy's clear coat. Its reflection is chrome's blend, the body times a
  factor -- 0.9 + 0.2 l of the sphere map's brightness, and a sharp rise above
  0.55 (2.2 (l - 0.55)^2 / 0.2) for the highlights, a third more at the edges,
  at most 2 -- the same for each channel, so a highlight is the paint made
  brighter: a red car's burn red, where an added one goes white.
- Pearl. The body milky: 15% towards its grey and 8% towards white, the white
  by as much as the body is lit (all of it from a brightness of 0.35,
  `kPearlLit`): a fixed 8% lifted a dark car at night into a pale ghost
  (2026-12-11). Its
  reflection is chrome's blend, the body times a factor that tints it by
  which way the body there turns from the view: mint (0.5, 1.22, 0.96) where
  it turns to the screen's left, pink (1.28, 0.58, 0.96) where to its right --
  each about as bright as the body, so the hue moves and not the brightness
  -- 30% of that over the flats, where the body faces the eye, rising to all
  of it by the edges (smoothly, whole from 0.8 of the way to edge-on). Times a soft gloss: 0.95 + 0.12 l of the sphere map's
  brightness and a rise above 0.6 for its highlights, a little more at the
  edges. Which way comes from the reflection's own texture coordinate: the
  sphere map's u is the normal's x in the view times a positive scale, about
  its centre (`envMapLoop`), so the side is (u - 0.5) x 8, clamped, read per
  pixel. The tints were added at first, pale, and only whitened a light car;
  then multiplied, but too faint (0.72/1.14) and strongest on the flats
  (2026-11-26). A factor shows best on a light
  car; on a dark one there is little for it to tint.

A car is told by its vertices (`isCarVertex`): those `sub_49da30` lit in the
frame, and since 2026-11-26 those `sub_49db70` gave the sphere map's
coordinates as well -- the same array, as `sub_49de20` passes it to both. It
lights a car only while `[0x55e69c]` is 1 (`sub_49d750`, which the race and
the menus each set), so a car drawn unlit -- the car selection's, it may be --
would have been no car's, and left unpainted; by its reflection it is one.
A car whose reflection the game leaves out (its detail options) gets the
body's half only.

A car's triangle that crosses the screen's edge or the near plane is drawn from
the clipper's fan (`0x7cdbb0`), in none of those ranges. The clipper says so
while it is drawn (`onClippedCar`) and works out its facing with its colours.
Until 2026-12-24 only a car with decals on it was known there, by their
coordinates: with the camera pushed up to a car by a wall or a tree, the whole
triangles nearest it were taken for the world's and drawn with the road's grain
over the paint, and wet in the rain.

**Choosing it in the menus.** The car screens (`car1`, `car2`) have a row for
it, Effect, under Color: a button that steps through the effects with its
arrows and a list beside it, "Select effect...", as Transmission's two are on
their row. The choice is every car's, as `NFS_PAINT` is, and goes into
`nfs3hp.ini` as `NFS_PAINT` (`settingsSet`), so it stays; the renderer takes
it up at its next frame (`glide2x::paint`, `setPaint`), the turning car in the
showroom included.

**The other cars' paint.** That choice is the players' cars' ([0x5efa48], one
a player). Every other race car of the 16 -- the opponents, and the traffic and
the police with them -- draws its own as each race starts (`raceRunning`
going on): gloss half the time, and one of the other five, each as likely, the
other half (`paint::forPart`, `native_body.cpp`). The car is known as the
body's motion knows it, at the top of `sub_49de20`, which draws a car's model
part by part: the part's matrix is the car's axes (`+0xc0`). Its paint goes to
the renderer before the part is drawn (`glide2x::carPaint`, `setCarPaint`),
which ends the batch where it changes and gives each batch its car's paint
(`Batch::paint`: `u_paint` and the reflection's blend by it, -1 the chosen
one); a part of no race car, the car screens' turning car's, has the one
chosen.

The menus' named lists -- what a button's `listname` steps through and a
`[cascade]` pops up -- are a table of 20-byte entries at `0x5563e8`: the
list's name, its lines (int16 numbers of the language's text, 0 after the
last), two more such for some lists, and the dword the choice is kept in,
ended by an entry with no name; `sub_442b90` to `sub_442c80` find one by its
name, and the last stops the game for a name not there. Transmission's is
`trans` (Automatic, Manual) into `0x6fd2d4`. The effects' list, `paint`, is
put after the table's last entry as the menus first load
(`fe::installPaintList`, `native_frontend_cars.cpp`): the 20 bytes from
`0x556d34` were the end's, and the next 20 nothing refers to, their first word,
0, ending the table now. Only where the table is as the game left it; where it
is not, the screens are not given the row. Its lines are the text numbers
`0x900` to `0x905`, past the language's, whose names `specialText`
(`native_frontend_text.cpp`) hands back -- the language has no words for
these -- and the names, the lines and the choice are a block of the game's
heap, for good. The row itself is read as if the `.MNU` had it right after the
colour's `[carclrselect]` (`loadMenus`, `native_frontend_menus.cpp`,
`kPaintRow`) -- the keys walk a screen's items in their order -- on row 4,
and the buttons from row 4 down are moved a row (Car Tuning to row 7, of the
eight the row table has). The player's menu files stay as they are. The
screens' every pass (`onCarFrame`) puts a new choice on the cars.

Every vertex THRASH batches is asked for its facing, and every batch's first
whether it is a car's (`isCarVertex`, which keeps the road's grain off the
cars). The world's vertices, most of them, are in none of the frame's car
ranges -- up to 256 of them, the mirror's view of the cars again among them --
and each went through all of them to be told so: some milliseconds a frame
with a full grid. So the pages of guest memory the ranges lie on (4 KB, a bit
each, `s_carPages`) are marked as they are noted and cleared with them at the
swap: a vertex on no marked page is no car's at once, and one on a marked page
is looked up as before, so the answers are the same (2026-11-21).

**The vinyl editor** (`NFS_VINYLS`, `native_vinyl_menu.cpp`; the decals
themselves are `native_vinyls.cpp`). The car screens' Vinyl row opens it. While
it is open `drawItems` leaves out the screen's buttons, lists and car name
(`vinylMenuHidesItem`), the title reads Vinyls, and the car slides left
(`slideCar`, the `obj3d` item's place), clear of the panel on the right. It is
drawn with the game's own widgets: a drop-down list's box, three `[button]`
items in the places of RACE, Options and Exit Game, and the triangle and hue
bar of the `[colorwheel]` window for the colour of a strip or a mono decal. The
decals' pictures are an overlay drawn within the frame
(`glide2x::overlayInFrame`), under the pointer. The game makes an Up or Down
key of each notch of the wheel, which scrolled the list while the wheel scaled
a decal over the car: those keys are let go (`kWheelKeyMs`). Save writes the
car's decals to `vinyls/<name>.vinyl` beside `nfs3hp.ini`, as text: each by its
catalog id, placed in shares of the car's size, so Load puts the set on any
car.

### Longer headlights

The headlights' patch on the road (`sub_491bc0`, `roadLightNative`) lit at
most 30 units ahead, a few car lengths, so at night the road went dark just
past the bonnet. Its length and that ceiling are doubled
(`NFS_HEADLIGHT_REACH`, 2) and it is 1.4 times as wide
(`NFS_HEADLIGHT_WIDTH`); 1 and 1 are the original. `NFS_NATIVE_CHECK` reports
the patch as differing from the generated code unless both are 1.

The edge of that patch, the pool the projected headlights lay on the road
(`glw2` in `gamedata/render/pc/sfx.fsh`) and the lights' streaks on a wet road
(`glw4`) were bright to within a few texels of their square, so the lit road
ended in a box. They are recognised by their texels as they are uploaded and
faded to nothing towards their sides and far end (`soften`,
`src/lib/thrashrenderer.cpp`); their reach is unchanged.

The game also hangs a cone of quads, 6 units long, in the air before each lit
headlight (`sub_492980`, `headlightBeam` in `native_vertices.cpp`), dry or wet:
from behind the car, two pale solid shapes over the bonnet. They are not drawn
since 2026-12-27; `NFS_HEADLIGHT_BEAMS=1` brings them back. The light on the
road and on objects does not come from them.

### Car shadows

A car's shadow (`shad`, same file) was one hard-edged dark square under every
car whatever the light. Its alpha is now a soft ellipse inscribed in that square
-- gone before the picture's edge, so that no angle the quad takes can show a
corner or a side of it: it was a rounded *square* until 2026-11-17, and a turned,
dark, translucent square the size of a car on a bright road reads as a rectangle
of paint, which is what it was reported as (`NFS_CAR_SHADOW=0` leaves the cars
with no shadow at all). The quad is stretched away from the sun: the sun the game
lights the cars with (`0x55e6a0`) is turned into each car's own axes as
`sub_49da30` lights it (`native_vertices.cpp`), and when THRASH draws the
shadow quad (`stretchShadow`, `native_thrash.cpp`) the corners on the side away
from the sun are pushed out along the quad's own screen edges, so the shadow
follows the road's perspective and turns as the car does. 1/w and depth are
taken from the quad's plane, the corners keep their texture coordinates.
`NFS_SHADOW_STRETCH` (0.7) sets how far; `0` the original shape.
`NFS_SOFT_EFFECTS=0` leaves all three pictures as the game has them.

Where the sun is not shining the shadow is fainter (`dimShadow`): in the rain,
under its overcast sky (Weather, `0x6fd4cc`), its corners' alpha is scaled by
`NFS_SHADOW_RAIN` (0.8), and at night (`0x6fd4c8`) by `NFS_SHADOW_NIGHT`
(0.4) -- both together when both hold; 1 keeps the daylight shadow.

### Wet roads

The game lays its own lights on a wet road: `glw4`, and a 64x64 4444 picture
(texel hash `0xc4bb8dc1`, `kWetLightHash`) in long strips from every car down
to the bottom of the view, added red under the tail lights -- lit or not. Both
are flagged `wetStreak` and, by day (`0x6fd4c8` clear,
`glide2x::wetLightsLit`), not drawn. A batch left undrawn
(`skipDraw`) passes over its vertices too: before, the next batch drew them as
its own -- the dark strips that stayed, and a skipped shadow
(`NFS_CAR_SHADOW=0`) drawn with whatever texture followed it.

At night they are drawn as light (`Batch::wetLight`, as a lamp's glow): no
depth written, nothing cut, and the picture's alpha left as it was. The 4444
strips are added with depth on, and by their format counted as a car's, so
each wrote 0 into the picture's alpha -- the road under it marked as car, left
out of the haze and the shadows -- and stood as darker, solid patches round the
red in the snow and the rain at night (2026-11-18, `NFS_SPRITE_TRACE`: the
strips `fmt 3 blend 0 depth 1/1 car 1`).

Nor do those lights mark the HUD's start (`Batch::wetLight`): the game draws
the red strips after the road unfogged and writing no depth, as the HUD's
first draw is told by, so the whole-picture pass -- exposure, glow, grade --
ran between a car's strips, and the one drawn after it was the darker half of
the streak.

The road stays wet through up to 30 frames of the weather reading dry
(`kDryAfterFrames`, `wetRoadTick`): a single dry frame made the whole road dry
for that frame. `NFS_WET_TRACE=1` logs each time the weather reads dry or wet
again (`[WET] swap N`), a wet frame drawn dry and why, and a race frame whose
HUD was never seen, its reflection taken at the end -- with how many draws the
frame took and what came after the scene, a letter a run (`F` a draw taken for
the HUD's start, `e` a flat draw before the road, `f` fogged with no depth test
or write, `t` depth-tested with no write, `W` the world). `NFS_FRAME_DUMP=<folder>`
saves `NFS_FRAME_DUMP_COUNT` race frames in a row (90) from the
`NFS_FRAME_DUMP_AT`'th (600) at half size as `frame-NNNNN.bmp`, with a
`[FRAME]` line each of how it was drawn.

The HUD's start is the first draw, once some of the road has been drawn
(`batch.detail`), that is unfogged and writes no depth, or neither tests nor
writes depth. In the rain the game draws something flat after the sky and
before the road, for frames on end; taken for the HUD's start, the wet road's
reflection was the sky alone and the whole-picture pass ran before the road,
which was then drawn over the rain's spray and glow -- the road dry for those
frames, found with the frame dump (2026-11-17).

With Weather on, on a track whose weather is rain (the `type` in its
`3trNNw.hrz`; 2, snow, is left dry), the road is wet (`wetRoadTick`,
`src/nfs3hp/nfs3hp_main.cpp`; `NFS_WET_ROADS`, 1, how wet, `0` never). On the
surfaces the grain goes on: darker, with puddles from a second, coarser read of
the grain texture, and a reflection of the last frame. That frame is copied
once on the GPU as the HUD starts (its first unfogged draw that writes no
depth), so the HUD is never reflected. 1/w is linear down the screen over a
level surface and is 0 at the horizon, so each pixel finds the horizon from
its own 1/w and its rate down the screen, and reads the copy at five points
from itself up to its mirror image about the horizon: far things mirror
exactly, near ones blur upward, and lights draw the streaks a wet road shows.
It is strongest at a grazing angle and faint looking down; surfaces whose 1/w
changes across the screen (walls) are left out, as is the top band where the
mirror and the HUD's bar stand.

### Projected headlights

With projected headlights the game draws the lit road a second time over
itself, and that pass hands the Glide layer texture coordinates up to thirty
repeats of the road texture away from the origin. On Mali GPUs that was enough
to lose the fraction of a texel per pixel, and the lit area broke into moving
blocks — the same artefact the Modern Patch shows under dgVoodoo. A triangle
whose wrapped coordinates lie that far out is moved back by a whole number of
repeats before it is drawn (worked out in double, so nothing it samples
changes), and the lit road draws clean. `NFS_TEXCOORD_REBASE=0` turns this off.

The headlights' light pool, a car's shadow and the glow of its lights in the
rain are laid on the road with a less-or-equal depth test. The Voodoo kept 16
bits of depth, and a decal came out equal to the road under it; the finer depth
a phone's GPU keeps differs in the last bits from pixel to pixel, and the decals
flickered against the road and each other. The fragment shader rounds depth to
the Voodoo's 16-bit steps, but only where the driver gave a depth buffer of more
than the 16 bits asked for (Mali gives 24); a real 16-bit buffer already holds
those steps. Never on an Adreno 5xx: there the shader's depth write broke the
depth test, and the wheels showed through the body. `NFS_DEPTH16=0` or `1`
overrides the choice.

### Rear-view mirror

In a single race the mirror is drawn as the main view is: the same draw
distance, the near track model, cars at full size, the sky with its clouds and
lightning, the cars' lights and the headlights' light. The original cut all of
that down for the mirror (a reach of 100 against 500, the far track model, cars
at 0.6 of their size, a flat sky). There is no menu option;
`NFS_MIRROR_FULL=0` brings the original's mirror back (`tools/apply_mirror_detail.py`).

### The start's countdown on a panel of lamps

The 3, 2, 1, GO at the start is on one wide panel of lamps, after NFS High
Stakes' three (`native_countdown.cpp`; `NFS_LED_COUNTDOWN`, on), in place of the
game's solid letters turning in the middle of the picture (`sub_482620`, which
stays behind it: `off` draws it again).

The times are the game's. Its race clock (`[0x7d3684]`, 64 a second) puts 3, 2,
1 and 0 for GO in `[0x552858]` at `0x140`, `0x180`, `0x1c0` and `0x200` and
says each aloud (`0x4c48f5`, not touched); GO ends at `0x220`, as the cars are
let go. The panel adds only its fade in, dark, over the half second before the
3 and its fade out in the quarter of a second after GO. What it shows follows
from the clock and that number alone, so a pause and a restart need nothing.

The light follows High Stakes', measured off frames of it: full at once on the
number's tick, the glare then down in a straight line over 0.6 s to steady white
lamps with a dark spot under their middle, until the next. The lamps of the
number before cool off over a tenth of a second.

The panel (`led_panel.cpp`) has no asset: a plate of 17 by 7 lamps, a lit lamp
and a halo are worked out into one atlas, on a thread as the first race starts
(about 0.15 s), and drawn as a layer of the port's overlay (`OverlayCountdown`).
A halo's alpha is 0, so the overlay's premultiplied blend adds it. The unlit
lamps' glass is thinner than the plate, so the road shows a little through.
`led::drawPanel` takes any text of A to Z, 0 to 9, `!` and `-`; two characters
fit. Sizes, greys and light are constants at the top of that file; the times and
the place on the picture are at the top of `native_countdown.cpp`.

### The song now playing

A second into every race, a 1998 Single-DIN car stereo faceplate slides in at the
bottom left: matte-black anodized chassis, brushed-silver outer bezel, rotary
volume knob, and a dark recessed Vacuum Fluorescent Display (VFD) showing the
song title in cyan-white on the upper row and the artist in amber-gold on the
lower row in a glowing 5×7 dot-matrix font. It stays five seconds and slides
back out; again if the race is restarted; a pause hides it where it is. Which
song is the file the race streams (`gamedata/audio/pc/<track><rock|tech>.mus`,
named by the game itself as it opens it, `musicStreamFile`): the ten files are
the game's ten race songs, their titles the game's own (`text.eng`), their
artists the soundtrack's. The last song named is kept from race to race: a race
on the track just raced may not open its file again, and it still shows its
song.

**Faceplate and glass reflection (`assets/radio/deck-atlas.png`).** Built by
`tools/generate_radio_art.py` (`528×312` RGBA, two vertically stacked `512×144`
tiles separated by an 8 px gutter). Tile 0 is the clean faceplate cut out of the
concept render with an anti-aliased rounded-rectangle signed-distance mask and a
soft outer drop shadow; the inner VFD screen recess (`x = 180..758`, `y = 41..212`
in the `944×252` crop) is replaced with a spotless dark glass gradient and subtle
bezel inner shadow, removing all baked text, spectrum bars, status labels, and
amber glow. Tile 1 is a separate translucent diagonal glass-reflection overlay
masked strictly to the rounded VFD screen rectangle (fading from `alpha ≈ 48` at
the top edge down to `14` at the bottom, with a thin top rim glint).

**Dot-matrix VFD font (`assets/radio/vfd-font.png`).** Generated by the same
script (`768×336` RGBA): a `16×6` grid of `48×56` cells covering printable ASCII
`0x20–0x7E` (lowercase mapped to uppercase, slashed `0`). Each character is a
`5×7` bitmap of `4×4` rounded-square white dots at a `6 px` pitch, backed by a
two-stage white Gaussian phosphor bloom (`radius 1.5` at `0.65×` and `radius 3.6`
at `0.36×`). Because the overlay fragment shader (`g_overlayShader` in
`src/lib/thrashrenderer.cpp`) multiplies `u_font` by the quad tint for
`OverlayQuad::Glyph`, one white atlas renders both rows in color: the upper
title row in cyan-white (`{0.76, 0.96, 1.00}`, `kTitleCellH = 13.0`) and the
lower artist row in amber-gold (`{1.00, 0.76, 0.28}`, `kArtistCellH = 10.6`).

**Drawing and scrolling (`src/nfs3hp/native_now_playing.cpp`).** Both PNGs are
read once via `SDL_LoadPNG` and premultiplied by alpha into `OverlayArt::icon`
and `OverlayArt::font` (copied beside `nfs3hp` by `CMakeLists.txt` from
`assets/radio/`; bundled automatically on Android via `assets.srcDirs` as
`radio/deck-atlas.png` and `radio/vfd-font.png`). The renderer lays the deck
over the finished frame (`ThrashRenderer::drawOverlays`, `include/lib/overlay.h`,
`kDeckHeight = 46.0` HUD units, `kOpacity = 0.96`) in four ordered layers with
no new shader:
1. Base stereo faceplate (`OverlayQuad::Icon`, Tile 0).
2. Upper song title row (`OverlayQuad::Glyph`, cyan-white).
3. Lower artist row (`OverlayQuad::Glyph`, amber-gold).
4. Diagonal glass reflection (`OverlayQuad::Icon`, Tile 1) drawn *over* the
   glowing text so both rows pass realistically underneath the glare.

Each row (`addVfdRow`) is clipped horizontally to the inner VFD bounds
(`[kScreenX0, kScreenX1]` = `[0.2095, 0.7842]`, vertically `[0.2243, 0.7794]`).
Strings that fit are centered; longer strings hold for `kScrollPause` (1.0 s)
after the slide-in completes, then loop seamlessly as a horizontal marquee at
`kScrollSpeed` (28.0 HUD units/s) with a `kScrollGap` (28.0) wrap gap, drawing a
second copy when wrapping and proportionally trimming `(gx0, u0)` / `(gx1, u1)`
for any glyph straddling the clip edges. `NFS_NOW_PLAYING` (on, five seconds; a
number for how many, up to 30; `0`/`off` never).

**The next song.** In a race, `]` stops the music and starts the next of the
ten songs from its beginning (in the order homerock, hometech, lostrock, ...,
emprtech, round again), and the panel shows it at once. The key is bound under
Options -> Controls, a row of its own at the foot of the list, **Next song**,
bound as any other: Enter, then the key. The game's list already filled the
screen with its thirteen rows, so it scrolls now: thirteen show, up or down
past either end moves it a row, and a small yellow triangle of the menus' own
(`yup1`, `ydn1`) just right of the first or last row says there is more that
way (`src/nfs3hp/native_frontend_controls.cpp`: the list's drawing,
`sub_43c900`, and its keys, `sub_43cf80`, decompiled with the extra row; with
two players' columns, split screen, the game's own list as it was). The
binding is kept in `nfs3hp.ini` as the game writes one -- the key's
character, its scan code, 4 for the keyboard: `NFS_NEXT_SONG_KEY =
0x5d001b04` is `]` -- and the key is read from the game's own table of keys
held (`[0x564818 + scan code]`). Starting a song is the game's own, as its
audio screen does when the music is turned back up: `sub_4109d0` stops the
music, `sub_4107c0` starts the track's with the race music's volume, and the
name it builds -- folder, track, rock or tech, then the index's extension and
the stream's -- carries the next song's instead (`musicIndexOpened`). Calling
the game needs the guest's own stack, so it is done right after a frame's
swap, from the swap's call (`glide2x::setSwapGuestObserver`), every register
put back after. The game's stop fades the music out and then waits for the fade
(SNDstreamautovol to nothing, the sound's timers run until its level is 0),
which held the game a second; so the fade is started on the key, left to run
over the frames that follow, and the stop and the start come once it is out
(at most 3 s) -- the old song fading, the game never held. Pressed again
meanwhile, it goes a song further. Not while paused, nor with the music off.

### The radio

A race's music can be the player's own: MP3s dropped in `USER/MUSIC`, beside
the game's `FEDATA` and `GAMEDATA` (on a phone, the app's data folder, where
the import put them; a desktop run's is looked for there first, then in the
folder the game was started from, which is where `FEDATA` and `GAMEDATA`
usually are). The folder is read at every race -- `*.mp3` in any case,
shuffled -- and what plays is the race's music: a song after another, the
order shuffled again whenever it comes round, and a fresh one every race, the
song that played last never opening the next round. The game's ten songs are
not heard while one of these is. Removing every MP3 brings them back, and
`NFS_RADIO=0` does the same without moving anything.

**Where it plays.** The port's frames go into the game's music channel, the
one whose decoder is the stereo XA streamed from a file (`sub_52a3a0`, and its
chunk-fed twin `sub_52a1a0`): the mixer fills that channel's decoded buffer
with them instead of calling the game's decoder (`native_mixer.cpp`,
`decodeChannel`), so the channel's own volume and pan -- the race music's
volume, from the Audio screen -- its resampler, its place in the race's reverb
and its stopping, which is what a pause and the music being off both do, are
still the game's. The game's stream is never asked for a chunk: it stands
where it stands, so its song never ends, and the radio's do. `NFS_SND_TRACE=1`
prints the decoder each channel mixes through, the music's among them.

**Decoding.** Nothing in the game reads an MP3: its music and movies are EA's
XA ADPCM, and the MAD the movies are played with (`decomp/mad`) is a video
codec, not MPEG audio. So the port brings a decoder of its own, minimp3
(`third_party/minimp3/`, CC0), and decodes on the sound thread -- a
256-frame block at a time, into the buffer the channel would have had -- while
the folder is searched, the file read whole and its names read on the main
thread, once a frame (`radio::tick`, from the swap's call, next to the
panel's). A track is decoded at the rate the channel's resampler expects: its
step is how many source frames an output frame takes, in 16.16 (`sourceRate`),
and the port resamples its own decoder's output to it -- the game's resampler
then passes it as it is.

A track that plays out says so, and the next one is loaded in its place; one
that gives nothing at all -- an interrupted download, a file that is not an
MP3 -- is passed over, and a folder of those leaves the game's own music to
play, as if the radio were never there.

**What it is called.** The ID3v2 tag at the file's start where it has one --
`TPE1` and `TIT2`, or v2.2's `TP1` and `TT2`, in whatever encoding its frames
say, turned into UTF-8 -- else ID3v1's 128 bytes at its end, else the file's
name, a leading track number dropped and the rest split about its first " - "
(`src/nfs3hp/native_radio_tags.cpp`; `tools/radio_checks.cpp` holds the
reading against the tags and the names). The panel that names the song
(`NFS_NOW_PLAYING`) shows the radio's: the song title in cyan-white and the
artist in amber-gold on the Single-DIN VFD deck, as it shows the game's ten, and again whenever another of the folder's
starts -- a second into the race the first time, then whenever one is asked
for or plays out. A name with no artist of its own is the song alone. The key that skips a song
(`NFS_NEXT_SONG_KEY`, `]`) moves on to the next of the folder's: nothing of
the game's is stopped or faded, so it starts at once.

### The desktop mixer's remembered volume

A desktop's sound server remembers each stream's volume from run to run, and
WirePlumber -- PipeWire's session manager -- keys what it remembers on the
first of `media.role`, `application.id` and `application.name` the stream
carries (`node/state-stream.lua`, `formKey`). SDL sets `media.role` on every
stream it opens, `Game` unless told otherwise, so before the port named itself
every SDL game on a machine shared one `media.role:Game` entry: a volume set
for one of them came back for all, and a stale 13% found in that entry is what
made the port play some 17 dB quieter than everything else on the machine
while its own mix was already peaking at full scale. The port names itself
now, `SDL_SetAppMetadata` (the mixer lists it as *NFS III: Hot Pursuit*), and
gives its stream a role of its own, `Game.nfs3hp`
(`SDL_HINT_AUDIO_DEVICE_STREAM_ROLE`), so its volume is remembered for it
alone: a first run is at 100%, and GNOME's Sound panel, or
`wpctl set-volume <stream> 0.8`, sets this port's and no other application's
(`src/nfs3hp/nfs3hp_main.cpp`, before `SDL_Init`). Nothing in the port turns
the game's sound down: `NFS_VOLUME` (`1.8`) lifts the finished mix, which peaks
just under 0 dBFS before it is lifted, and a mixer entry below 100% is the
sound server's doing, not the port's.

### The minimap

The game's map in the HUD is replaced by the port's own (`native_minimap.cpp`):
a panel of the HUD's navy with lighter grid lines every 50 m of the world, the
road over it and the cars on the road. The player is always in the middle.
The panel and the grid fade out toward the edges (2026-12-20): their alpha
goes from its centre value -- the panel 40%, the grid 90% (10% transparent) --
to its edge value -- the panel 0%, the grid 5% (95% transparent) -- by a
rounded-square distance from the middle (`Fade`, `kFadeInner`,
`kFadeRoundness`), eased with a smoothstep. Only the alpha changes: the panel
is cut into 12x12 cells and each grid line into 24 pieces (`fadedRect`,
`fadedLine`), so the GPU blends the alpha smoothly between their corners. The
road, its outline, the finish line and the cars do not fade: 90% everywhere
(`kMarkAlpha`). The outlines are two thin strips beside the road, not one
wide strip under it, so no pixel of the road is drawn twice and it really is
10% transparent. A cheap perspective: each node's width is scaled by its
height on the map, 1 at the middle (the player), linearly to 0.5 at the top
edge (`kFarWidth`) and 1.25 at the bottom edge (`kNearWidth`) -- one multiply
a node; the outlines and the finish line scale with it. At night (`[0x6fd4c8]`
nonzero, as the nitro gauge reads it) the road is green (`kNightRoad`,
lightened by the slope as the grey is), its outlines darker green
(`kNightOutline`), with a soft green halo outside them (`kNightGlow`,
`kGlowWidth`, `kGlowAlpha` fading to 0). The map has no frame: no corner pieces (the atlas's corner
tile is used only by `panelFurniture`, for other panels), and the game's own
frame and fill of the map's HUD element -- the bevelled metal border from
`hud98.fsh` and the navy inside it, which `sub_481aa0` (`hudPanelNative`) lays
out -- are collapsed to a point while the port's map is drawn
(`hideMapPanel`, with `minimapHidesPanel`: the same tests as `minimapDraw`).
The layout is made at the HUD's setup, often by the game's own `sub_481aa0`
(the port's runs only in single precision), so the map step hides them again
every frame it draws the port's map; `hudPanelNative` does too. With `NFS_MINIMAP=off`,
in split screen, or without the sprites, the game's map keeps its frame.
The game's own HUD options drive it, as they did the game's map: **Map
display** Off, Stationary or Rotating, and **Map Scale** 1x to 4x (Options ->
Heads Up Display), and the keys that toggle and size the map. They live in the
player's HUD layout, `0x6fbc60 + view x 0x348 + cop x 0x1a4`: the display at
`+0x10` (0 off -- the HUD has no map step then -- 1 rotating, else stationary;
`sub_48d4c0` turns its map only for 1) and the scale, a float, at `+0`.
Stationary keeps the map still -- the world's +z up, +x right -- scrolling
under the player's prism, which turns with the car; rotating turns the map
under the player so the way the car faces is always up (the heading eased over
about a tenth of a second, the prism pointing straight up; the game's own
turned to the road ahead instead). At 1x it shows 400 m from the middle to the
top edge, at 2x 200 m, and so on; `NFS_MINIMAP_SCALE` zooms on top of that (2
twice as close, 0.1 to 5). `NFS_MINIMAP=off` keeps the game's own map.

- **Where.** Drawn into the rectangle the game lays its own map out in each
  frame: HUD element 17, or 22 when the player drives a cop, of the layout's
  table of pixel rectangles (`0x749758`, 23 of four ints a player, filled by
  `sub_480910`; `sub_48d110` reads the same one for the game's map). So the
  HUD's layout and size options move and scale it as they did the game's.
  The rectangle is in the screen mode's pixels (`[0x7cdae4]` high), turned
  into the overlay's HUD units.
- **The road** is the track's nodes (`[0x5dd948]`, `[0x5dd940]` of them, 0x24
  bytes each, x y z as 16.16 from +0), the ones within reach of the view --
  found through an index of 64 m cells made once per track, each placed on the
  map once a frame, the buffers kept from frame to frame -- as a
  strip a twelfth of the map's side wide with a mitre at each node, between two
  thin darker outlines. Its colour goes by the road's slope: once, when the
  track's nodes are first seen (the countdown), each node's slope is worked out
  from the height gained between the node before it and the node after over the
  ground between them, the way the track runs, and its colour runs linearly from
  #646464 at 30 degrees downhill or steeper to #cccaca at 30 degrees uphill or
  steeper (`kSlopeMostDeg`). The colours are set at the strip's corners and
  blended between them by the GPU, so a frame does no more than before.
  `kRoadBySlope = false` shades by height instead, the same two colours at
  the track's lowest node and its highest. A track whose ends meet is a circuit
  and its strip closes. (The game's own map does not read the nodes' places:
  it adds up two step bytes a node, `+0x14` and `+0x16`, each << 9.)
- **The cars** are the ones the game's map shows, from its own lists
  (`sub_48d4c0`): the cops of `0x5efa88` (`[0x5efd88]` of them) while they
  chase (`[+0x624]`), the racers of `0x5efc48` (`[0x5efda0]`) less the player
  and those the game leaves off (a car of the id at `[0x6fdc30]`; bit 0 of
  `+0x200` with `[+0x2c4]` 4), and the player's (`0x5efac8` by `[0x6fd4f4]`).
  Each is a prism pointing the way it faces (`+0xd8`), in its driver's colour --
  the colour the game gives its dot, `[0x793098 + 4 x car[+0x1f0]]`,
  0x..RRGGBB -- the cops red and blue by turns, every half second of the race's
  clock and by their number, as the game's dots flash. The player's is 1.25
  times the others' and drawn over them.
- **The sprites** are baked by `tools/generate_minimap_art.py` into
  `assets/minimap/minimap-atlas.png` (256 x 128: two 128-pixel tiles, copied
  beside the executable as the snow sprites are). The prism is a low
  three-sided pyramid seen from above, in greys: its apex the joint of an
  inverted Y whose tail runs to the tip, the Y its ridges, each facet lit by its
  own slope from the upper left with a glint, the outer edges bevelled, the
  ridges and outline dark, a soft shadow below and right. The overlay tints it
  (its Map kind): mid grey is the colour itself, darker greys go to black,
  lighter ones to white. The corner is a thin chamfered L of silver, darker at
  its outlines with a shine over its inner part, 82% opaque, turned for each
  corner by its uv and drawn untinted. `--preview sheet.png` writes them tinted
  and enlarged.
- **Drawn** as a layer of the overlay set for one frame at a time
  (`glide2x::overlayFrame`, `OverlayMinimap`), from the top of the game's map
  itself, `sub_48d4c0` (`minimap` in `native_render.cpp`, entered as the other
  native stand-ins are, `tools/apply_native_render.py`): whichever way the HUD
  is drawn -- `hudNative` or the generated `sub_482b00` -- it comes there.
  When the port's map is drawn the game's returns at once, only its count of
  the frame's dots at `[0x55e2b4]` cleared, as it would. A frame whose HUD has
  no map step shows none. The overlay's layers each keep
  their own pictures; its free-form triangles (`Overlay::vertices`) come in
  batches, each cut to a rectangle (the road and cars to the map's), and its
  Flat kind smooths a strip's two edges over a pixel. All the layers are drawn
  in one pass (`drawOverlays`): the GL state saved and put back once, the
  uniforms' places and the vertex layout set up once, the corners' buffer
  kept.
- The finish line: a chequered band across the road at the track's first node
  (its last, point to point), #303030 and #ffffff squares, 4 deep along the
  road and 6 across it, as wide as the road and square to it there, so it
  scales with the map as the road does (`kFinishRows`, `kFinishColumns`).
- Split screen, and a build without the sprites (Android, for now), keep the
  game's own map. `NFS_MINIMAP=off` keeps it too. `NFS_MINIMAP_TRACE=1` says
  once a second where the map is and how the nodes lie against the player's
  car, and once per track the nodes' extents.

### The nearest opponent and the opponents' markers

The game's standings table is not drawn in a race (`native_standings.cpp`,
`NFS_OPPONENT_LIST`, on; 2026-12-20, in place of the port's earlier list):
hudTable's dispatcher and `standingsRows` leave its panel (`sub_481c50`) and
rows (`sub_48ae70`) out, as they did for the list -- the table in any
precision (leaving it out does no arithmetic; the game's own `sub_481c50` would
lay its metal frame and navy fill out round the line each frame), and the
frame's and fill's quads (`[0x791b18]` + 0x400 a player, `[0x791ad4]` + 0x80)
are collapsed to a point each frame (`hideTablePanel`), as the map's are. In its place, in the HUD's
NFS Velocity font (below):

- **The line**, where the HUD's layout puts the table's element (13): its left
  edge, and its top or bottom, whichever the table keeps to (its flags' bit
  `0x10`), as the earlier list was placed (`lineBox`), so the HUD menu's
  positions move it; the element's rectangle is made the line's (`writeRect`),
  which the editor frames and drags. One opponent only -- the one behind when the player is first, else the
  one ahead -- as `2ND/8 <prism> WILD ONE - 124 M`: the player's place and the
  racers' count, the minimap's prism in the opponent's colour (`kLinePrism`)
  pointing towards it -- the player's car facing up, its right to the right, as
  the minimap's rotating view (`towards`); turned about the middle of the
  sprite's drawn texels as two free triangles (`addTurnedPrism`) in a square
  slot twice its tip's reach (`kPrismReach`), so no turn meets the letters --
  the opponent's name or car, and the distance between the two cars along the
  road (`roadBetween`), not straight across a bend: the metres of the nodes
  from the first to each car's (`+0x1c`), and the car's own place past it. How
  many whole laps go with that comes from the game's own progress, `[car+0x224]`:
  (laps done `+0x234`, less those started behind the line `+0x208`) times the
  nodes, and the node, numbered the race's way (`sub_4ce280`) -- what it ranks
  the racers by (`sub_4cdd30`). The markers' sizes go by the straight distance.
- **The markers**: over each opponent the main view shows, a small prism
  pointing down at it in its colour, and over that its place only (`3RD`). `markOpponents`
  (`native_particles.cpp`) projects a point 1.4 m over each racer along its up,
  as `markTargets` projects the EMP's boxes (the view's matrix at `+0x44`, its
  place at `+0x38`, the projection at `[0x56009c..a8]`), and hands the ones
  that fall on the picture in front of the camera to `standingsSetMarker`, in
  the game's pixels. None past `kMarkerMostMetres` (400 m); nearer than
  `kMarkerShrinkFrom` (60 m) full size, smaller beyond, down to `kMarkerLeast`.
- **The pulse** (`kPulseSeconds`, 1.8 s, on the race's clock): both bright in
  the middle of a pulse and dim (`kPulseLeast`) at its ends, where the name
  and the car change places.
- **The colours**: white by day; by night (`[0x6fd4c8]`) light green over a
  green glow (`kNightText`, `kNightGlow`).
- **Units**: as the speedometer -- the layout's kind at `+0x6fbc68` 3 or 4 is
  Kph (`sub_4703a0` takes the metric figures for those), 1 or 2 Mph: metres,
  kilometres from 1000 m; or feet, miles from 1000 ft.
- **Who**: the game's table (`0x7254f8` rows from `0x7254fc`, 24 bytes each, by
  place): the driver's name, its colour (a dark one lifted to `kTintLeast`) and
  the car's id, its place among the loaded cars (`+0x14`, the car's own at
  `+0x1f0`), which gives the car, its place (`+0x98`) and its folder
  (`+0x1e4`), whose `fedata.eng` names it: four letters of the make and the
  model, as much as `kCarNameMost` holds ("JAG XK8").

The HUD menu's **Opponent List Size** slider (`NFS_OPPONENT_LIST_SIZE`, 0.5 to
2) sizes the line and the markers. The table's element (13) is given the
line's rectangle, so the HUD editor frames it there. Split screen and a cop's
speeders keep the game's own table.

**The NFS Velocity font.** The font of the AIR TIME, SLIPSTREAMING, etc.
labels (those are finished pictures, `assets/actions/`), from
`assets/fonts/NFSVelocity.ttf` (Leo's dots repo). It has only capitals (its
lower case are capitals too), the digits, the space and `! % ' + , - . / :`;
anything else is drawn as a space. `tools/make_velocity_font.py` bakes it
(64 px) into `assets/fonts/velocity-atlas.png` and `velocity-atlas.txt`: each
letter white over a soft dark edge, and at its code plus 128 a blurred white
copy, the night glow (`--preview PATH` writes a sample by day and by night).
`native_velocity_font.cpp` reads them into the same `HudFont` as the game's
own font (`readVelocityFont`), so `hudTextAdvance` and `addHudText` draw it;
`velocityGlowText` draws a text's glows. `CMakeLists.txt` copies
`assets/fonts` beside the executable.

### Texture packs: the road's asphalt

`ThrashRenderer::uploadTexture` puts a picture of a pack in place of one the
game uploads (`texturepack` in `thrashrenderer.cpp`, 2026-12-15). Each of the
game's pictures is known by its size and an FNV-1a hash of its full-size texels
as the game hands them over (`texelHash`), as a file name: `64_1a2b3c4d.png`.
`NFS_TEXTURE_PACK` is the pack's folder -- `gamedata/texturepack/` by default,
where the tool writes, `off` for none -- read once (`SDL_GlobDirectory`); a picture there by
that name, a square PNG of a power of two up to 4096, is uploaded as it is, RGBA
with every level made by the GPU, in its own GL texture: the shader's texture
coordinates run over the whole picture whatever its size (the game's over 256),
so a 64 x 64 road can be 1024 x 1024 and nothing else changes. Each picture is
read once and kept. The port's recognisers (signs, shadows, lamps, tyre marks)
still look at the game's own. `NFS_TEXTURE_PACK_DUMP=DIR` writes every picture
the game uploads there under its name, once, as RGBA PNG. Not through
`NFS_THRASH_GL=0`, whose atlas keeps each picture at the game's size.

A track's pictures (`trNN0.qfs`, `trNN1.qfs`, 16-bit 1555) are uploaded as the
`.fsh` holds them -- all 168 of Atlantica's dumped matched their files' hashes --
so `tools/texture_pack.py` makes a pack from the game's files alone. Its
`asphalt` (`list` to see what it would take) does the road:

- **Which pictures.** The FRD's polygons name a texture block (the 47-byte
  records after the objects, which `port_track.py` reads as `lights`: the
  picture's size, its corners' coordinates, a lane flag at +44 and the
  `.qfs` picture at +45). The road's are each block's high-detail set (chunk 4)
  lying flat (normal within 32 degrees of upright), lanes left out (the lane
  markings are polygons of their own, chunk 6, so they stay as they are); of
  those, the pictures covering 1000 square units or more that are mostly
  asphalt-coloured (35% of texels grey -- saturation under 0.16, brightness 0.10
  to 0.62), even along the road (rows' means within 0.01) and without fine
  contrast (no planks, cobbles or grates). 37 over the nine tracks; Lost
  Canyons has none (its road is dirt).
- **The asphalt.** A photograph: Poly Haven's `asphalt_pit_lane` (CC0, 2K,
  tileable; shipped in `assets/textures/`). Each road polygon spans its
  whole picture, so the picture's size on the road is the polygons' median
  edges -- 5 x 6 m on Atlantica's road -- and the photograph is laid on it at a
  whole number of 2.5 m tiles each way (`--metres`), stretched a little to come
  out whole, built at the photograph's own size and resized wrapping round, so
  the picture tiles without a seam. Its colour is made the game's road's place
  by place (the photograph times the game's picture blurred, over the
  photograph's mean): the road keeps its shade and its edges' gradients, the
  photograph its stones, patches and contrast.
- **What stays the game's.** Only the asphalt-coloured parts are the photograph
  (the colour test texel by texel, softened); painted lines and arrows (white,
  yellow), grass and dirt at the edges, leaves are the game's picture made bigger
  (Lanczos, wrapping round) and smooth.
- 1024 x 1024 (`--side`), about 72 MB for the 37, in `gamedata/texturepack/`.
  The pack is made from the player's own game data, so it is not in the repository
  (gamedata is not either): `just texturepack` makes it, once. On by default
  wherever it is there; `NFS_TEXTURE_PACK=off` turns it off.

A first try took only the photograph's grain, squeezed into each picture at a
quarter of its scale, over the game's flat colour, and came out as noise.

**Leaves, sand and paint on the asphalt** (2026-12-15). At first the asphalt
went in by the colour test alone, read on the picture blurred, and its colour
was the game's blurred whole: under and between Hometown's leaves the game's
old asphalt stayed (blurred with the leaves, and tinted by them), and the
leaf piles' pictures (#137: half leaves) were not taken at all. Now
`asphalt_texels` finds the asphalt texel by texel: the picture through a blur
of 0.6 texel (16-bit colour is coarse), the asphalt colour the median of the
texels `asphalt_share` is surest of, and a texel is asphalt where its hue --
each channel less the brightness, over the brightness plus 16, so that greys
of any brightness are one hue -- is within 8 to 13 (soft) of that, and its
brightness within 30 to 55 of the asphalt's round it (an eighth of the
picture, so a road darker at one side stays asphalt); a texel whose 3 x 3 is
mostly one thing follows it. Leaves, their shadows, Redrock's sand, grass and
paint come out cleanly. The photograph's colour is taken from that asphalt
alone (its mean over an eighth of the picture, the whole's where little is
asphalt). The rest -- leaves and all -- is the game's picture made bigger,
lying on the photograph's asphalt, the mask's edges a third of a texel soft.
A picture with 8% or more leaves (brown, orange, red or yellow, saturation
over 0.3) is also taken when the test holds on its asphalt alone (25% of it
or more, its rows even, little fine contrast there); the first test still
takes the rest, so dark decks, kerbs and snow banks stay the game's. Four more
pictures: Hometown's #137 and three of Redrock Ridge's sandy road. 53 in all
with the grass.

**Fallen leaves on Hometown's road** (`leaves_on_road`, 2026-12-18). The
leaves were still the game's 64 x 64 texels made bigger: a blurred, blocky
band along the road's edges and blots on the asphalt. Now, on the tracks of
`LEAF_TRACKS` (Hometown only: on Redrock Ridge the same brown-orange is sand),
a road picture with leaves takes a photograph of fallen leaves where its
texels are not asphalt (`asphalt_texels`) and not paint (bright and grey):
Poly Haven's `forest_leaves_03` (CC0, shipped in `assets/textures/`).

- **Seamless.** The photograph is laid as the asphalt's is: whole tiles of
  2 m (`LEAF_METRES`) each way, wrapping round. Each picture's edges are then
  the edges of tiles, so a picture meets itself where it repeats and meets the
  next picture along the edge (#131, #136, #137 side by side) without a seam.
- **The outline.** The game's leaf texels, made bigger smoothly, then moved in
  and out by the photograph's own leaves (its brightness against round it, an
  eighth of a 2 m tile, times `LEAF_SHAPE`) and made sharp. The edge of a pile
  and each scattered blot is a line of whole leaves, not a blur.
- **The colour.** The game's leaf texels' colour (warm ones; grey asphalt
  between them left out), a texel and a half wide: the red and orange patches
  stay where the game put them. On it, the photograph's light and shade, with
  `LEAF_HUE` (0.4) of its own hue.
- **The asphalt under them** is the pack's asphalt, as on every road picture
  (the asphalt layer first, then the leaves over it), with a soft shadow
  (`LEAF_SHADOW`, 0.3 at most) round the leaves.
- **Which pictures.** As before, and also a picture deep in leaves (25% or more
  of its texels, `LEAVES_HEAVY`) whose few asphalt texels' rows spread up to
  0.035 and whose fine contrast is 0.03 or less (a leafy dirt path has more):
  Hometown's #131 and #136, the leaf piles at the road's edges, which the
  25%-asphalt rule left as the game's. Hometown has 6 road pictures with
  leaves made this way: the piles #131, #136 and #137, and #132, #133 and #134
  (a thin band at the kerbs and scattered blots).

**Hometown's slopes, leaf litter and tunnel planks** (2026-12-18). Before this
the slopes beside the road were the game's own pictures, each blurred its own
way, so where two met there was a seam. Now each kind takes the same
photographs at the same size in metres, so neighbours read as one surface:

 - **leafrock** (#71, #72, #75, #76, #81): pale grey rock with moss and leaves,
   standing or steep (30% or less flat), brightest channel 100 to 135,
   saturation 0.18 to 0.3, as rough across as down (`EVEN_MOST`), few leaves.
   Rock as mossrock: `rock_boulder_dry`'s light and shade only, 4 m a tile,
   times 1.4, on the game's colour blurred by 0.7 texels. The moss keeps the
   grass layer; the leaves on the rock (`leaf_texels`: warm and coloured) take
   `forest_leaves_03` as on the road (`leaves_on_road` with its `texels`).
 - **leaflitter** (#82): 90% or more of its texels leaves, not dark, even --
   `forest_leaves_03` all over, in the game's leaves' colour.
 - **planks** (#36, #39, #122, #123, the tunnel): dark (brightest channel 75 or
   less), warm, its steps across the planks 1.7 times those along them or more.
   The game's planks and seams kept (its colour blurred along the planks only,
   3 texels, made bigger sharp, a soft shadow in the seams) with the grain of
   Poly Haven's `wood_planks` (CC0): 2 m a tile, turned to run along the
   planks, each row's mean taken out and smoothed along the planks (its own
   seams, shades and planks' ends gone), times 2.

**The road's leaves in the game** (`python3 tools/texture_pack.py ground`,
`assets/leaves/ground.txt`, `native_leaf_ground.cpp`). The file lists, for
Hometown, each picture of the road and its slopes with leaves (its .qfs index
and the leaves' share in 8 bands across it, along the polygon's first edge) and
each lane polygon (the FRD's chunk 6) that lies on half leaves or more. Then:

 - **The lines under the leaves** (`NFS_LANES_UNDER_LEAVES`, on; a number:
   the leaves' thickness in metres, 0.05; 0 or off). The lines are their own
   polygons (the FRD's chunk 6), 2.5 cm over the road and drawn after it, so
   they lay over the leaf piles (white and yellow alike). The pack's
   `leaves.txt` (written by `ground`, and by `all` and `asphalt`) names the
   road's pictures with leaves; each batch of one is drawn again at once into
   an offscreen `GL_RG8` mask (`m_leafMask`, `g_leafFragmentShader`) against the
   road's depth buffer read-only, encoding on its leaf texels only (red over
   green by 15%, saturation 0.33 or more: the pack's asphalt is under both) the
   16-bit depth of the plane 5 cm over the road along the pixel's own ray (the
   world's up in the view and the projection give the ray's slope; the depth
   buffer's from 1/w by how the two change across the screen), shifted by 1
   (`1..65535`; `0` means no leaf, written on asphalt texels and wherever the
   lifted depth is not nearer than `z` so nearer asphalt clears any farther leaf
   behind it). Only non-light, non-decal, non-car alpha-blended world geometry
   (the lane lines) tests against `m_leafMask` in `g_fragmentShader`, failing
   where the leaves are and showing on the asphalt. Because the shared depth
   buffer keeps the true road depth, projected headlights (`glw2`), wet-road
   light streaks, car shadows, tyre marks, road glow pools and SSAO all
   illuminate and shade leaves identically to the surrounding road. (Writing
   the lifted depth directly into the shared depth buffer previously occluded
   the night headlight pool on every leaf texel, turning them black; a first
   try left out whole lane polygons on leaves, 2026-12-18.)
 - **Leaves thrown up by the wheels** (`NFS_LEAVES_KICKED`, on; up to 3 for
   more; 0 or off). As grass throws blades: each wheel on the ground of each
   car over 3 m/s within 90 m of the camera throws 0.9 leaves a second for each
   m/s, times the leaves' share under it (the road polygon of the car's block or
   the next ones under the wheel, nearest in height; the band the wheel is in).
   They are the wind's leaves (the atlas's sprites, `moveLeaf`), dry colours,
   thrown up and out faster and higher the faster the car, at most 500 at once.
   The renderer draws them with the grains and blades (`kSharpAlpha`), so the
   motion blur never smears them (their dryness is sent 2 over, the mark).

**The tunnel's posts and frames** (planks, the same day): the way the wood runs
is read texel by texel (which way it steps more, 1.5 texels round it), so a
post or a frame across the planks keeps its own grain instead of being blurred
flat across (#38, #39); posts and frames of 50 square units or more
(`PLANK_LEAST_AREA`; #38, #40, #121 too), a brick wall (#63) left out by its
grain both ways.

**Hometown's corn in 3D** (`tools/make_corn.py`, "row" in
`assets/trees/models.txt`). The corn field is two cards one over the other: a
wall of stalks (tr000.qfs #73, 5.5 m up from the ground) and the tops over it
(#74, 4 m, the plants on its last 38%). The wall's cards are drawn as rows of
plants (`drawModelRow`), the tops' as nothing ("hide"). The patch: 2 m of
field, three rows 0.33 m apart front to back (about the card's plane), six
plants a row, staggered; each plant a stalk and seven leaves (486 triangles the
patch), near only two more leaves, the tassel and an ear (972); made for
plants 1.9 m tall and grown every way with them (at most 3 m: the wall's 5.5 m
would be a giant's corn). Picture and mesh are made by the script.

**Rows along a card** (`drawModelRow`, thrashmodels.cpp). From each triangle
of a card, its plane (`modelfin::cardAxes`); the picture's axis nearer the
world's up is the plants' way up, its lower end their ground (models.txt's
axis where the world's up is not known); the run along the card across that;
a patch every rowLength (grown with the plants) along the run the triangle
reaches (`modelfin::rowSlots`), each drawn once a view by where it stands in
the world, half turned end for end. A card wholly farther than 300 m
(`kRowFar`) is drawn as the game's, and so is a hidden one.

**The corn, steadier and deeper** (later the same day). A card seen from
behind, off the screen or cut by its edge is not sent, so its patches came and
went with the angle. Now every patch a card tells is kept by where it stands
in the world (`rowKnown`) and drawn in each view, sent or not, while the
camera is within 220 m (forgotten past 450 m): the view's known patches are
drawn at its first triangle of the world (`drawWorldExtras`, from
`finishTriangle`). And the wall's cards are drawn too ("keep" in models.txt),
behind the rows (stood out 0.45 of a patch's half length in front of the card,
on the side the camera sees): their picture is Hometown's grass
(`tools/make_corn_wall.py`: the pack's #83, turned as the card's picture lies),
so no sky shows where the game's wall stood and no flat picture of corn either
(a first try drew the field seen deep, rendered from the corn's rows: it read
as a cheap flat picture).

**The world's own animated objects** (`NFS_WORLD_OBJECTS`, on).
`assets/objects/objects.txt` names their models (`<name> <mesh> <picture>`), a
mesh with an animation: `anim N seconds`, then `frame k` and a `p x y z` for
each vertex, drawn between the two frames either side. `placements.txt` places
them: track, road node, metres across, along and up, yaw from the road's right,
scale, name. `native_world_objects.cpp` sends them with the race's seconds each
view (`glide2x::worldObjects`); the renderer draws them at the view's first
triangle of the world, with the trees' camera (`drawWorldExtras`). The first:
"Low Poly Cow" by xTerryx (OpenGameArt, CC0), `tools/make_cow.py` in Blender:
its original 585-vertex / 1,175-triangle mesh preserved, unwrapped with
`lightmap_pack` (`PREF_BOX_DIV=48`, `PREF_MARGIN_DIV=0.40`) for zero UV overlaps
and baked onto a 512×512 RGBA texture (`assets/objects/cow.png`) with
domain-warped multi-octave 3D fBM organic Holstein patches, smooth pink muzzle,
and 16-pass gutter dilation. In `src/lib/thrashmodels.cpp::readPicture`, the
mipmap alpha-coverage rescaling loop is now guarded with `if (wanted < 1.0)` so
opaque model textures (`cow.png`, `corn.png`) keep `alpha = 255` across all mip
levels instead of dropping to `128` on mip ≥ 1 (which previously caused border
triangles to skip `u_surface` grain and show a bright white halo around the
spots). Its animation (`anim 48 6.000`, 6.0 s over 48 frames) turns the neck
(`Bone.003`) from looking left, down to graze for about 75% of the cycle with a
gentle nod, right, and back to left, while the tail chain (`Bone.005`..`Bone.013`)
swishes left and right in a traveling-wave cycle four times per loop. Each object
starts its cycle at its own place in it
(a ninth column, 0 to 1, or else drawn from where it stands, the same every
race), so a herd is not in step. `tools/place_objects.py --track N` writes a
page with a map of the track from above (its polygons, its nodes numbered,
the start and finish, the objects placed): a click places an object (Shift and
drag: its nose pointed), standing on the ground under it, and gives the
placements.txt line. The toolbar's dropdown lists every object from
`assets/objects/objects.txt`, and `haystack` markers are drawn in gold at their
true `1.2 m * scale` radius. An interactive **Objects** picker panel in the
right sidebar syncs with the dropdown (click or press `1`–`9`), shows live
per-object placement counts, and **`Pin preview`** (`Alt+click` or toolbar
toggle) drops a cyan pin and fetches a live software-rendered preview (`GET
/preview`) of the real FRD geometry and QFS textures at that location — both
a **Top-down** view (with optional **Peel roof** ceiling/overpass removal and
click-to-move precision) and an orbitable **3D** perspective view with a height
pole (`+0 m` to `+6 m`).

**Breakable haystacks** (`tools/make_haystack.py`, `assets/objects/haystack.mesh`
and `haystack.png`). A procedural low-poly cylindrical round bale (`1.20 m`
radius, `1.75 m` tall, 296 triangles) built from interlocking chunks (4 lower
wedges, 4 upper wedges with a beveled domed top, 2 base mat halves, and 6 hidden
interior burst clumps) textured with a 512×512 opaque procedural straw-and-twine
atlas (horizontal barrel fibres with two dark sisal twine bands, coiled spiral
end cap, and loose fibrous interior). Its 36-frame, `1.4 s` animation launches
the chunks ballistically along `+X` with tumbling rotation, gravity, damped
bounce, ground clamping (`y >= 0`), and final settling. In
`thrashmodels.cpp::drawWorldExtras`, a negative `WorldObject::phase` encodes a
clamped one-shot animation progress `-(1.0 + t)` with `t ∈ [0, 1]`. In
`native_world_objects.cpp`, once per race tick, every car's oriented footprint
is tested against intact `haystack` circles (`kHayRadius = 1.2 m * scale`); on
impact, the car's horizontal momentum is reduced (`keep = kCarMass / (kCarMass +
kHayMass * scale)`, `kHayMass = 505 kg`, about 26.5% speed loss at scale 1),
`throwHayBurst` emits golden straw blades and dust puffs
(`native_particles.cpp`), player hits trigger a toned-down camera jolt
(`crashSoftJolt`, 35% of a wall hit) and a brief force-feedback/haptic pulse
(`forcefeedback::pulse`, 0.20–0.40 for 160 ms), and the bale plays its one-shot
break-apart aligned with the car's travel direction. After `10 s` it smoothly
reassembles over `0.8 s` and becomes hittable again.

**Rocky Pass's pines knocked down**: a tree is now up to 45 m from foot to top
(`treeHigh`; on its slopes a pine's card reaches 41 m), so the tall pines fall
as the others do.

**Rocky Pass's trees** (2026-12-18). The bush (tr030.qfs #107) is grown as the
other trees (`coast_live_oak`, 2.6 m). The pine #151 grown again: Decimate's
collapse had joined a branch's tip to the trunk's foot and top in one sheet of
bark (`BRANCH_MOST` in make_tree3d.py now leaves such faces out). The forest
strips (#153, cards 16 to 19 m tall, 2125 of them) and the row of thin pines
(#154) are rows of firs (`tools/make_forest.py`, `forest_pass.mesh`): an 8 m
patch, two rows, three firs a row, 65% to 100% of 17 m, each a trunk and
eleven tiers of five sprays of needles from the small pine's picture (720
triangles the patch; 1380 near). Rocky Pass's small rock faces (#22) are
greyrock too (`GREYROCK_LEAST_AREA`, 50 square units).

### Texture packs: grass

`tools/texture_pack.py grass` (and `all`, what `just texturepack` runs: asphalt
and grass in one pass) does the ground's grass the same way, with its own tests
(`MATERIALS`):

- **Which pictures.** The high-detail set's pictures (chunk 4) covering 500
  square units or more, 30% of their area or more lying flat, with 25% of their
  texels or more grass-coloured -- green over red (by 4%) and blue (by 10%),
  saturation over 0.18 -- and little fine contrast (0.05: hedges and ivy that
  stand up have more). 13 over the nine tracks: the lawns of Atlantica (#74)
  and Aquatica (#65), Rocky Pass's ground cover and its edges with the road (8),
  Hometown's two (grass with leaves), Empire City's one. Every picture the pack makes -- the
  road's too -- also gets grass wherever it is grass-coloured, so the road's
  grass edges match the grass beside them; a texel is one material at most,
  asphalt first.
- **The grass.** None of Poly Haven's CC0 grass is a lawn as green and even as
  the game's (they are forest floor, grass with leaves, sparse grass on dirt),
  and laid recoloured as the asphalt is they lose the game's clumps (Rocky
  Pass's ivy-like cover came out a flat smear). So grass keeps the game's
  picture -- made bigger, only its blocky texels blurred away (0.6 of a texel)
  -- and takes from the photograph (`leafy_grass`, shipped in
  `assets/textures/`, 1.5 m a tile, whole tiles as for asphalt) only its fine
  light and shade: its brightness over its brightness blurred (side/64), times
  1.8 (`DETAIL_GAIN`), clamped 0.2 to 2.2. The colour is the game's everywhere;
  the blades are real.
- 49 pictures with the asphalt (53 with the leaves' roads, below), about 100 MB at 1024. Checked for seams by
  comparing each picture's opposite edges against its neighbouring rows: none.

### Texture packs: dirt

`tools/texture_pack.py dirt` (and `all`) does the desert tracks' sand, soil and
dirt roads as grass is done -- the game's picture kept, with a photograph's
fine shade (2026-12-16):

- **Which pictures.** Ground and road pictures (chunk 4, 300 square units or
  more: the desert's small corners too) with 35% or more of their texels
  dirt-coloured (red over blue by 12 or more, red over green over blue; Lost
  Canyons' pale road is less warm than its sand), half or more of their area
  lying flat (cliffs stand up), and either bright on the whole (the mean's
  brightest channel 150 or more) or a darker field or path -- Hometown's -- (95
  or more, green over blue by 20 or more, rows' high-passed means within 0.025:
  no planks' seams across, fine contrast within 0.045: no leaves). The other
  darker warm pictures -- planks, cobbles, leaves, a flower bed -- stay the
  game's. A picture taken for asphalt is not taken for dirt. 48: Redrock
  Ridge's sand and road edges, Lost Canyons' ground and pale dirt road,
  Hometown's fields and gravel paths (2026-12-16: the first 34 left Hometown's
  fields and Lost Canyons' pale road out).
- **The dirt.** The whole picture but its grass-coloured bushes and painted
  marks (35 over its median brightness, kept as the game's) -- the game's
  picture made bigger, its speckle blurred away (1.2 texels: the desert's
  texels carry no clumps worth keeping; a darker field 0.6, as grass, to keep
  its rows), times the fine shade of
  Poly Haven's `dry_ground_rocks` (CC0, in `assets/textures/`): 3 m a tile (at 2
  m its cracks showed the tiles' grid), its brightness over its brightness
  blurred by side/128 (`DETAIL_REACH`), times 1.5. Bushes keep the grass layer;
  on a dirt picture only the truly grey texels (red over blue by 20 or less)
  take the asphalt photograph -- Redrock's asphalt strip beside the sand -- not
  the pale dirt road, which is near it in colour.
- 101 pictures with the asphalt and grass, none of the 53 asphalt and grass ones changed. No
  seams (each picture's opposite edges against its neighbouring rows).

### Texture packs: rock

`tools/texture_pack.py rock` and `greyrock` (and `all`) replace the cliffs of
the desert tracks and of Rocky Pass with photographs, the asphalt's way: the
photograph's rock in the game's colour (2026-12-16).

- **Which pictures.** Each material only on its own tracks (`ROCK_TRACKS`):
  `rock` on Redrock Ridge (trk001) and Lost Canyons (trk005), `greyrock` on
  Rocky Pass (trk003). Pictures of 300 square units or more, 45% of their
  area or less lying flat (cliffs stand up), opaque, rough (fine contrast 0.02
  or more: not smooth ground or concrete), without long straight lines (no
  row's or column's mean steps 0.15 or more: planks, bricks, the canyons'
  buildings and mine props), at most 10% near black (a tunnel's mouth), and
  the colour of their kind on the whole: red over blue by 50 or more and
  saturation 0.5 or more (the desert's red and orange rock), or red over blue
  by 8 to 40 and saturation 0.15 to 0.35 (Rocky Pass's grey-olive rock; its
  rivers have no red over blue, its walls lines or no colour). 24 on Redrock
  Ridge, 23 on Lost Canyons, 19 on Rocky Pass.
- **The rock.** Poly Haven's `rock_06` (cracked orange rock) for the desert,
  `rock_boulder_dry` (pale grey rock with dark fractures) for Rocky Pass (CC0,
  in `assets/textures/`), laid in whole tiles of 5 m (as the asphalt, so the
  picture still tiles without a seam). Its light and shade -- each channel
  over its mean, times 1.0 (grey 1.6: `rock_boulder_dry` is soft) -- times the
  game's colour blurred by a texel (`ROCK_SOFTEN`): the game's shapes and the
  canyons' bands stay, its blocks and drawn cracks go, the photograph's cracks
  come. The colour from the rock's texels alone (not the bones'). Trees and
  bushes over a cliff's edge keep the grass layer. Grey rock takes no asphalt
  photograph: it is asphalt-coloured (the first try laid the asphalt on
  Rocky Pass's cliffs). `rock_face_04` (darker, slabs) was too dark for
  Rocky Pass; at a 1.5-texel blur and gain 1.0 `rock_boulder_dry` came out as
  mush.
- **The bones.** The white bones on the canyons' rock (Redrock Ridge #50, #51;
  Lost Canyons #46, #47) are drawn again, sharp: only on a picture whose
  whitest texel's smallest channel is 150 or more (white is high in all three
  channels; the pale tan rock's blue stays under 140), that channel made bigger
  smoothly (bicubic, wrapping round) and cut 60 over its median or 35% of the
  way up to the whitest, whichever is higher, with an edge 1.5 pixels wide (at
  1024) -- the game's shapes, not its blocks and not a blur. In the bones'
  colour (the 75th percentile of their texels) with 35% of the photograph's
  shade, the rock round them 45% darker at their edge, fading over side/256.
- 167 pictures with the asphalt, grass and dirt (363 MB at 1024); the others
  of the three tracks made again the same. No seams (each picture tiled 2 x 2).

### Texture packs: grass as a photograph, mossy rock, Atlantica's walls

The same way as the rock -- a photograph in the game's colour -- for three
more things (2026-12-16):

- **Grass as a photograph** (`GRASS_PHOTO`). On Atlantica and Aquatica (their
  lawn is the same picture, Atlantica #74 / Aquatica #65) Poly Haven's
  `sparse_grass` at 2 m a tile, on the game's grass colour blurred by 2 texels
  (its speckle away, its mowing stripes kept); on Rocky Pass (its forest
  ground #108-#115 and the trees over its cliffs' edges) `leafy_grass` at 2 m,
  the game's colour blurred by only 0.7 texels -- its leafy clumps are the
  look, at 2 texels it was mush, and `forrest_ground_01` made it flat mud. The
  colour from the grass-coloured texels alone. Only the photograph's shade up
  to side/16 wide (`FINE_REACH`): wider, its blots repeated in a grid. Times
  1.6. The other tracks keep the hybrid grass.
- **Mossy rock** (`mossrock`, Rocky Pass #92-#101: streaked grey faces with
  moss at their edges). The rock test with red over blue -5 to 7, saturation
  0.06 to 0.22 and no step across of 0.08 or more (its concrete walls,
  -6 to -9 and steps over 0.1, stay the game's). `rock_boulder_dry`'s light
  and shade only (`ROCK_LUM_ONLY`), times 1.4, on the game's colour blurred by
  0.7 texels: the water streaks stay. `mossy_rock` turned them purple and its
  black cracks repeated.
- **Atlantica's walls** (`plaster`, Atlantica only). The plain wall texels:
  near the median colour of the pale (brightness 0.5 or more), quiet
  (saturation 0.3 or less) texels, within 10-18% in hue and 50-80 in
  brightness, read through a texel's blur. A picture is taken when it stands
  up, its wall is 30% of it or more, the wall's own colour has saturation 0.25
  or less and brightness 150 or more (not the cyan glass, planks or the metal
  gate), at most 15% of it is other bright colour (not the chevron signs), no
  step across is over 0.45 (not the glass's reflections) and it is not a
  smooth dark gradient. 8: the white, blue-white and tan stucco walls and the
  tan wall with arched windows (#24, #26, #34, #41, #46, #54, #56, #87). The
  wall: `white_plaster_02`, one tile a wall (6 m), its grain only (up to
  side/32), in the wall's one colour times the game's brightness there --
  the game's pastel speckle (pink, green, blue blots of the 16-bit colour) is
  gone, its columns and shadows stay. Windows, frames and doors are the
  game's made bigger sharp: each texel a block, its edges 0.3 of a texel soft.
  No lawn on a wall (its greenish speckle took it) and no asphalt.
- 183 pictures (393 MB at 1024).

### Texture packs: Atlantica's buildings, windows, flowers, stone walls

More of Atlantica (`ROCK_TRACKS`: Atlantica only; a picture Aquatica shares,
the same file, changes there too) (2026-12-16):

- **Ridged and columned walls.** A plaster wall with a step across of 0.15 or
  more (#27, the beige wall with horizontal ridges; #54, #87 with columns)
  keeps its ridges: its light and shade blurred along the ridges only (5
  texels), not across them, made bigger sharp (edges 0.15 of a texel), and a
  soft shadow baked into its grooves (where it is darker than round it, up
  to 20% darker). A first try blurred them both ways (1.5 texels): the ridges
  went; at 0.5 texel both ways they stayed soft.
- **Hanging plants over a wall** (#75, #76, 128 px). The wall's share counted
  over what is not leaves (they are 63% leaves). The wall as plaster; the
  leaves, where 10% or more of a picture is leaves, the game's made bigger
  crisp (`crisp_bigger`, no smoothing first, a step of 12 made sharp). No leaves on a wall whose greenish speckle only
  looks like grass (#27 got green dots).
- **Windows** (`windows`: #9, #10, #11, #25, the metal gate #57, the glass
  #142). Standing, a step across of 0.3 or more, not taken as a wall. The
  game's picture, its speckle smoothed away -- each texel the mean of its 3 x 3
  weighted by colour nearness (12 of 255; at 22 the thin dark bars of #24's
  and #11's windows went too) -- made bigger sharp. No photograph.
- **Flowers** (#69 purple, #70 orange). Half or more of the texels red over
  green by 25% and saturated, fine contrast 0.06 or more (the warm wooden
  decks #129, #130 are smooth). Poly Haven has no CC0 flower bed: the game's
  flowers made bigger crisp, nothing laid on them. A photograph's grain on
  leaves (`forest_leaves_03`, first on the flowers, the ivy and the palms)
  read in the game as sprinkles, not leaves (2026-12-16): no plant has one.
- **Brown stone walls** (`stonewall`, #131). Purple-brown, rough. Poly Haven's
  `stone_wall` (irregular stones, dark mortar) at 9 m a tile -- at 4 m its
  stones were far smaller than the game's -- its light and shade times 1.6 on
  the game's colour blurred by 3 texels.
- `photo_tile` now makes a tile smaller than 1024 when there are more than 6
  across (the lot at most 6144 a side): the leaves at 1 m a tile ran the
  process out of memory. No picture made before changes.
- **Windows further off.** The pack takes only pictures on the road's
  polygons (chunk 4); Atlantica's blue glass towers further off (#12, #145)
  are on none. On Atlantica every other picture is also tried, for the glass
  test only (`is_glass`): half or more of it blue (blue over red by 25, at
  least green), a step across of 0.2 or more, at most 12% white (the road
  signs' letters) and 8% cyan (water, awnings).
- **Windows made bigger crisp.** The windows' noise first smoothed along
  their edges, never across (`axis_smooth`: sideways on a horizontal edge, up
  and down on a vertical one, both ways on flat glass; a step against each
  neighbour on its own, averaged 5 texels along the line, so a bar a texel
  wide is kept and the noise's lone steps are not), then `crisp_bigger` with
  steps of 8 made sharp. `crisp_bigger` (all windows and walls): the
  speckle smoothed away first (twice, each texel the mean of its 3 x 3
  weighted by colour nearness, 12), then made bigger smoothly (bicubic), then
  each pixel pushed towards the darker or the lighter side of the edge it is
  on -- the least and most brightness within half a texel each way, a
  smoothstep twice between them -- where that step is 18 or more: frames and
  bars come out as clean lines along their true shape. A first try made each
  texel a block (nearest, edges 0.15-0.3 texel soft): in the game it looked
  pixelated and the speckle showed as noise; a reflection baked into the
  picture (a diagonal sheen, cloud-like light) looked wrong and is gone.
- **Glass that shines by its angle** (`u_glass`, `NFS_GLASS`, 1 by default, 0
  off, up to 2). The pack writes `glass.txt` beside its pictures, the windows'
  names (added to, a track at a time); the renderer reads it
  (`texturepack::pack`), marks those textures (`Texture::glass`), and the
  shader mixes the panes -- texels bluer than red by 0.02-0.10 and not pale --
  towards the sky's colour at the horizon (the fog's, times 1.15) by
  Schlick's curve: 5% plus 95% of (1 - facing)^5, times 0.88, plus 0.12, at
  most 85%. The facing as the headlights' (the pixel's place from the screen
  and 1/w through `u_projScale`/`u_projCentre`, the normal from its
  derivatives); those are now set for the main view's world whenever glass
  is on, from the height fog's projection. Not in the mirror. Seen square on
  a window keeps its own picture; along a street the glass turns to sky.
- **Bushes** (`palms`, Atlantica: #65 with orange flowers, #66). A cut-out
  15-50% see-through whose solid texels are 40% or more leaf-green. Made by
  `remake_palm`, the see-through kept -- the pack's first RGBA pictures; the
  renderer uploads a pack picture's alpha as it is. The see-through texels
  take their solid neighbours' colour (no dark rim as the GPU filters and
  shrinks it); the outline the alpha made bigger (bilinear, blurred 0.45
  texel) and cut softly at half -- smooth and sharp (a smooth upscale cut at
  half rang into dotted lines); the leaves the game's made bigger crisp; a
  soft baked shadow, at most 28% darker, where the crown is thicker than on
  the whole, and a lighter one at its fringe. The palm trees (#158, #159,
  76% see-through) and the fan-palm fronds (#77-#80, 6-12%) were made the
  same way first and looked worse than the game's in it. The fronds are the
  game's again.
- **Palm trees** (`palmtree`, Atlantica #158 and #159, on the road's polygons
  or off them: 60% or more see-through, its solid part green over a trunk
  that runs to the bottom). Drawn again from a CC0 model: "Free palm treeZ v3"
  by Nobiax / Yughues (opengameart.org/node/6731, downloaded into
  `import/palms/`), rendered in Blender (`assets/palms/palm_render.blend`:
  Cycles, orthographic from the side, transparent, the pack's diffuse with
  its alpha and its normal map) to `assets/palms/palm_straight.png` and
  `palm_bend.png`. `remake_palm_tree` lays the render over the game's sprite:
  the crown's rows onto the game's crown's rows (the crown's bottom: its
  lowest row 3 times the trunk's width or more -- its frond tips at the top
  are as narrow as the trunk), its span across onto the game's; below it the
  trunk, each row's centre and width the game's trunk's own there, so it
  bends as the game's does -- each trunk followed from its base up, in each
  row only the run of texels nearest the row below's (frond tips beside it
  made a ledge), and below the base the base's values (0 there, smoothed in,
  had moved its last rows hundreds of pixels); in those rows only the
  render's trunk is kept, and the last rows read a little above its base, so
  it reaches the ground. #158 is half a tree, its trunk the right edge (the
  game mirrors it): the straight palm's left half. #159 a whole bent one: the
  bent palm, turned to lean as the game's. Fronds and trunk each take the
  game's colours (mean and spread per channel). The clear texels take the
  solid's colour round them.
- **Hedges** (`foliage`, Atlantica: #71, #72 with the sky at their edge, #73
  their top). Green leaf clumps (70% or more of the solid texels leaf-green,
  mid-scale contrast 0.04 or more -- a lawn's is under 0.025), at most 5%
  see-through: made as the bushes, never a lawn (#73 had taken the lawn's
  photograph).
- 204 pictures in all (410M at 1024).

### Texture packs: snow

`tools/texture_pack.py snow` (and `all`) replaces the snow of Country Woods
(trk004) and The Summit (trk007) with a photograph of powder snow, in the
game's colour (2026-12-17).

- **Which pictures.** Only on those two tracks (`ROCK_TRACKS["snow"]`).
  Pictures of 300 square units or more, opaque, with 10% or more of their
  texels snow-coloured (`snow_share`: brightness 130 to 155 of 255 and over,
  saturation under 0.18 to 0.26 -- a bluish texel 0.2 more, for the blue
  shadows in Country Woods' drifts -- and never warm), no step across of over
  0.26 (buildings, siding, windows), and that snow bluish on the whole (blue
  over red by 3 or more); on the road (lying flat), grey slush by the asphalt
  is allowed (-2 or more). This takes the ground's snow and drifts, the road's
  snowy edges and the snow at the feet of cliffs and dirt banks: 6 on Country
  Woods, 21 on The Summit. It leaves out the grey hedge (#82), the concrete
  blocks (#148), the cream walls and the white siding.
- **The snow.** Poly Haven's `snow_02` (smooth powder; CC0, in
  `assets/textures/`). Its footprints would repeat on every tile, so
  `clean_snow` takes them out first: a footprint is where the mid-scale
  brightness is 4 or more off what is round it (either way), or its rim steps
  14 or more; it is filled from the photograph moved by part of its side
  (wrapping round, so the photograph still tiles), its broad blotches made
  even and its darkest specks lifted. Laid in whole tiles of 3 m, its light
  and shade times 2.0 on the colour of the game's snow texels alone, blurred
  by 0.8 texels: the game's drifts, blue shadows and fades stay, its blocks
  go. Every snow picture takes the same photograph at the same size, so
  neighbours read as one snowfield.
- **Where snow meets asphalt.** Each is masked out of the other first. The
  asphalt photograph only on texels that are not snow (`asphalt_texels` times
  1 - `snow_share`), and its colour from asphalt texels only; the snow's
  colour only from snow texels; the grey slush between is the game's made
  bigger. So no grey runs into the snow and no white into the road. A
  standing snow picture (a cliff's grey rock) takes no asphalt.
- **Edges that do not repeat.** Most snow pictures are strips (rock over
  snow, snow beside asphalt) that the game does not repeat across an edge,
  but the pack's blurs wrap round: the first build carried the snow onto the
  rock's top row (#34: 210 for the game's 93). `unwrapped_edges` puts this
  right on any edge whose step to the far edge is 3 times the picture's steps
  inside, or more: within 2 texels of it, the colour (blurred by 0.2 texels)
  is pulled to the game's as the GPU draws it (bilinear, the last texel's
  colour at the edge), the grain kept. The edges now come within about 15 of
  the game's (#34: 109); the snow-only pictures repeat without a seam (their
  step at the edge the same as inside).
- The rock and dirt beside the snow are the game's made bigger (The Summit
  has no rock material yet).

### Reading the game's UI art

What the port draws in the game's own style it takes from the game's files,
read as follows (all little-endian).

- **Fonts, `.ffn`** (`gamedata/dashhud/*.ffn` for the race's HUD,
  `fedata/text/*.ffn` for the menus'): `"FNTF"`, the file's size (+4), how
  many characters (+8, u16), the line's height (+0x12, u16), the picture's
  offset (+0x1c, u32). From +0x20 a record of 11 bytes per character: its code
  (u16), width and height (u8 each), where it is in the picture (x, y: u16
  each), its advance, its offset from the pen and its offset from the line's
  top (s8 each). The picture: a 16-byte header -- 0x7a, width at +4, height at
  +6 -- then 4 bits a texel, the first texel in the high half of the byte. A
  texel is how bright, 0 drawn not at all: the characters are white with their
  low values round the edge, so drawn in a colour they keep the dark outline
  the HUD's names have. `cp16bi.ffn` is the HUD's bold italic at 16 points,
  `cp1bi.ffn` the same at half the size, `small6.ffn` the smallest.
- **Pictures, `.fsh`** (`"SHPI"`): the file's size, how many pictures (+8),
  then from +16 a name of four letters and an offset each, 8 bytes. A
  picture's 16-byte header: its format (the low 7 bits of +0 -- 0x7d 32-bit
  BGRA, 0x7e 1555, 0x78 565, 0x6d 4444, 0x7f 24-bit, 0x7b 8-bit with its
  palette attached after it), width at +4, height at +6; its pixels follow.
  The name says nothing of the format: `hud98.fsh`'s `4444` is 32-bit.
- **`.qfs`**: an `.fsh` packed with EA's RefPack (`refpackNative`,
  `native_loading.cpp`, does it for the game).

`tools/export_textures.py` writes every picture of the game out as a PNG, a
folder per file, to look for one. Found that way:

| What | Where |
|---|---|
| The NFS emblem, the ring and the letters, on a blue swoosh | `gamedata/dashhud/hud98.fsh`, picture `4444` at (130, 65), 64 square -- the race's own HUD art; also `fedata/art/mmnu.qfs`, `popu` (198x70, the menus' pop-up's) |
| Small triangles, 12 square: yellow up and down, blue up and down | `fedata/art/mmnu.qfs`: `yup1`, `ydn1`, `bup1`, `bdn1` |
| The menus' glowing yellow outlines (a square, triangles each way) | `mmnu.qfs`: `int2`..`int9`, `inta`.. |
| The HUD's bars (navy, a grey bevel) | `hud98.fsh`, `4444` from y 128 |
| The Controls list's row bar, and its blink while a key is waited for | `mmnu.qfs`: `con2`, `con1` |

**The Controls list.** A menu file's sections are typed by name (`button`,
`slider`, `cascade`, ... `controls`); the table at `0x557b6c` gives each type
its number, name and handlers -- `controls` is 0x14, its handlers
`sub_43d310` (made: the layout's globals -- row height `[0x555608]`, 25 or
22 in a race, the key column `[0x5f3d9c]` -- and the bars' images), `sub_43c900`
(drawn), `sub_43cf80` (a key) and `sub_43d2b0` (its box: 13 rows high). Its
thirteen rows are each player's control set (`sub_4904d0`: 13 dwords a
player, the second player's 0x34 on), named by lines 0x46 to 0x51 and 0x1bc of
the language's text in an order of their own, each row indented by the curve
at `[0x55560c]`; the selection is the row under the menus' pointer
(`sub_49c1c0`), and up and down move the pointer. A binding as the game keeps
it: a key's character << 24, its scan code << 8, 4 for the keyboard
(`sub_43cda0` makes one of a key; `sub_43c110` draws its name). The port draws
and keys the list itself, a row more and scrolling
(`native_frontend_controls.cpp`; The next song, above).

### Network races

The game's Connection screen offers IPX and TCP/IP; RaceNet, Modem and Serial
are hidden, as nothing carries them any more.

- **IPX** finds races on the local network, phone with phone. It is carried on
  UDP: an IPX socket is the UDP port of the same number (the game's 0x452 is
  UDP 1106), a node is the phone's IPv4 address, and a broadcast goes to every
  network's broadcast address. Only the port speaks it; a PC would need an IPX
  wrapper.
- **TCP/IP** connects to an address: phone with phone, or phone with a PC
  running the Modern Patch (tested both ways with 1.6.1). The port is 9803, as
  the Modern Patch has it; the launcher's Network screen shows the phone's
  address and switches to the original's 1030 (`NFS_NET_PORT`).

A race is lockstep: every machine simulates every car from the players'
inputs, so the port works the x87 as a PC does in a race (every player needs
the same precision, see below), and the game's
version is checked when a machine joins. The port reports nfs3.exe's own,
"27, 2.0" — the version resource the phone has no copy of, and the string the
Modern Patch keeps in its data. Winsock 1.1 is in `src/lib/winapi/wsock32.cpp`
over the phone's sockets (`src/lib/socket.cpp`); `NFS_NET_TRACE=1` writes a
join into the log in a debug build.

### The x87's precision

A PC of 1998 raced in single precision: before every race the game takes the
x87's precision control down to 24 bits (fldcw at 0x4a3e8d and 0x4a3ed3), and
every sum, product and quotient of the physics and of the opponents' driving
keeps a float's significand. Four functions that step out to the system mid-race
come back the same way (0x495179, 0x4955e9, 0x4b6239, 0x4bc811). The Modern
Patch drops that fldcw and races at the 64 bits fninit leaves. The port does as
the Modern Patch does at all six (`tools/apply_race_precision.py`);
`NFS_FPU_EXTENDED=0` brings back the original's single precision. Every machine
of a network race needs the same.

How wide "extended" is depends on the build. The default keeps the x87's
values in doubles: 53 bits. `WITH_PEDANTIC_FPU` (`./gradlew -Px87Exact
assembleDebug`) keeps them in 80 bits and does the x87's arithmetic in portable
C++ (`src/lib/x87soft.cpp`): addition, subtraction, multiplication, division,
square root, comparisons, frndint, fscale, fprem and every conversion come out
as an x87's to the bit, at every precision control and in every rounding mode
(`tools/x87soft_checks.cpp` compares a million random operands of each with a
real x87), and fsin, fcos, fptan, fpatan, fyl2x and f2xm1 within a last bit of
it — an arm64 long double has 113 bits, and the sine and cosine reduce their
argument by the x87's own 66-bit pi. It costs speed: every x87 operation of
the generated code is a call.

In an extended race the natives that only draw stay on; the ones the physics
and the opponents can reach — the vector helpers, the nearest block, the
ground's height, the particles — step aside for the generated code.

## Native code

The game runs on a virtual x86 CPU, and the parts that cost the most no longer
go through it:

- voodoo2a, the THRASH driver behind the game's renderer, is native whole and
  has no generated code: `disassemble_nfs3hp.py` binds its 34 exports to the
  port's functions of the same names (`src/nfs3hp/native_thrash.cpp`, its heap
  -- Watcom's, the game's too -- in `native_watcom_heap.cpp`) and writes only
  its data. It draws every way voodoo2a does -- Glide's own triangles and
  lines, antialiased, two passes for trilinear mipmapping -- through its own
  renderer (`src/lib/thrashrenderer.cpp`): an OpenGL texture for each of the
  game's, the texture formats as they are, hardware filtering.
  `tools/thrash_checks/run.sh` compares every export with voodoo2a's generated
  code, made afresh from the DLL, on random states, to the byte.
- softtria, the software renderer, is not built at all -- no code, no data,
  no library. The game loads one renderer, the one the registry's "Thrash
  Driver" names (`sub_4b5720`) unless a command-line option names another;
  the port sets voodoo2 and passes no options. The file itself stays among
  the bundled ones, which the game's integrity check looks for.
- About fifty of the game's own functions are native
  (`src/nfs3hp/native_vertices.cpp`): turning and projecting vertices,
  clipping, the track's and objects' polygons and their depth sorting,
  particles, the cars' lights and detail, and the small vector helpers called
  from everywhere. `tools/apply_native_vertices.py` hooks each at the top of its
  generated function, which stays behind it as the fallback.
- The rest of the drawing goes native function by function
  (`src/nfs3hp/native_render.cpp`, hooked by `tools/apply_native_render.py`):
  so far the clipping of a triangle whose corners carry z (`sub_4bf790`), a
  quad of them (`sub_4c20e0`), the triangles and quads of a polygon list
  (`sub_434120`, `sub_4332b0`, `sub_433e30`), a triangle of one past the near
  plane (`sub_4c3ad0`), the subdivision of a large quad (`sub_433060`,
  `sub_432720`), the sky (`sub_47a880`, `sub_47a190`, `sub_47a1f0`,
  `sub_47b850`, the lightning `sub_4946e0`), the solid lettering and the
  countdown (`sub_475b50`, `sub_482620`), the cars' lights (`sub_4b9bc0`,
  `sub_4bae00`, `sub_4bb200`, the colour at night `sub_4b97b0`), a view's
  pass (`sub_41b9b0`), the choice of polygon drawers (`sub_434870`), colours
  under the sun's glare (`sub_49d800`), the detail settings (`sub_472d10`),
  the sparks (`sub_4ddb40`), a light's glow (`sub_491190`), vertices under the
  glare (`sub_47b7d0`), the 2D buffers cleared (`sub_4cb670`), a 2D screen's
  bouncing pictures (`sub_4a4410`), a headlight's patch on the road
  (`sub_491bc0`), the race's views and their records (`sub_41d960`,
  `sub_41df10`), a view's smoke and spray streaks (`sub_4de070`,
  `sub_4de700`), the views' distances for View Distance (`sub_41d620`), the
  transform buffer (`sub_4b56e0`), a screen mode (`sub_4bef50`), a driver
  started (`sub_4b59c0`), and in the HUD an element's frame (`sub_47f650`),
  its rectangle in pixels (`sub_480910`), the elements laid out inside a frame
  (`sub_480fc0`, `sub_4812e0`, `sub_481aa0`), the standings' and speeders'
  tables (`sub_481c50`), a frame's inset (`sub_487210`), the start lights
  (`sub_48c7c0`), the cockpit's needles, bar gauges and overlay (`sub_4880b0`,
  `sub_488470`, `sub_489240`), a clipped 3D line (`sub_4c0b20`), the segment
  meter (`sub_48c0e0`), the band behind the HUD in split screen
  (`sub_4800a0`) and the HUD's own sequence (`sub_482b00`), with the HUD's and
  the cabin's ports kept; and, while a race loads, a car's textures
  (`sub_4b7d30`), the 2D pictures made textures (`sub_4d0a10`, `sub_4d3f50`,
  `sub_4d41a0`), the cabin's pieces and bars (`sub_4d4580`, `sub_4d4ae0`), the
  loading screen (`sub_494cb0`), with the car detail and the loading screen
  at 4:3 kept. The movie player (`sub_495bc0`) stays the port's own MAD
  player (`src/nfs3hp/native_movie.cpp`), not this one.
- eacsnd, the sound driver, is native whole and has no generated code:
  `disassemble_nfs3hp.py` binds its sixteen exports to the port's functions of
  the same names and writes only its data. The driver proper
  (`src/nfs3hp/native_sound.cpp`) puts what the game mixes straight onto an SDL
  audio stream, with no DirectSound and no ring buffer in between; the other
  twelve exports -- the version, the game's functions, recording and the 3D
  buffers -- are in `src/nfs3hp/native_isnd.cpp`, which
  `tools/sound_checks/run.sh` compares with eacsnd's generated code, made afresh
  from the DLL, on random states, to the byte.
- The game's side of the two drivers, and the logger they report through, is
  native and has no generated code: `disassemble_nfs3hp.py` binds the
  twenty functions of its `GAME_NATIVES` to the port's functions of the
  same names (`src/nfs3hp/native_game.cpp`), and the generated code calls
  them by name. They are `THRASH_opendll`, which loads the renderer and looks
  up its 34 functions; `iSNDloaddll`, `SNDcaps` and the focus and
  serve handlers, which load and drive eacsnd; `Error` and `Message` -- and the
  rest of what `iSNDloaddll` hands eacsnd, among it the sample converter --
  and the game's own fill at its three entries, which its code clears and
  fills memory with in hundreds of places.
  `tools/game_checks/run.sh` compares each with the game's code for it, made
  afresh from nfs3.exe, on random states, to the byte.
- The C runtime the game was linked with, Watcom's, goes native family by
  family (`src/nfs3hp/native_watcom.cpp`, in `nfs3hp::watcom`, bound as the
  game's own are, `WATCOM_NATIVES`). `src/nfs3hp/watcom.md` maps all of it in
  nfs3.exe -- 275 functions among EA's libraries, by Open Watcom's names --
  and says which are native: all of it now -- the string and character functions,
  `atoi`, `rand`, `memset`, `__CHP`, the step before every `fistp` of the
  game, `qsort` and `bsearch`, `errno` and the functions on paths --
  `unlink`, `mkdir`, `chmod`, `access`, `getcwd` and the like -- and on
  handles -- `lseek`, `__qread`, `__qwrite`, `isatty` -- time -- `time`,
  `localtime`, `mktime` and daylight saving's rules -- the x87's `floor`,
  `ceil`, `modf`, `exp`, `acos` and `atan2`, the streams -- `fopen` and
  `fclose`, `fgetc`, `fgets`, `fread`, `fputc`, `fputs`, `fwrite`, `fseek`,
  `ftell`, `fflush`, the buffer under them and the handles under that --
  the formatted output -- `sprintf`, `vsprintf`, `fprintf`, `vfprintf` and
  `__prtf` under them, all of it but a float's conversion, which goes to the
  x87's formatter -- the environment, the time zone and the way out --
  `getenv` and the multibyte functions it compares with, `__tzset`, `exit`,
  `atexit`, the finalizers, `__GRO`, `sleep`, temporary files' names,
  `setenv` with the wide environment -- the formatted input -- `sscanf`,
  `__scnf`, `strtod` -- the console's `getch`, `getche` and `kbhit`, the
  structured exception handling, the start-up from `_cstart_` to the game's
  main, the Pentium FDIV bug's atan2 and divisions, `__reporterror` -- and
  the heap, `_nrealloc` and `_nexpand` with it --
  `malloc`, `free` and what grows and shrinks it, in `native_watcom_heap.cpp`,
  which voodoo2a's heap is too.
  `tools/game_checks` holds them against their generated code as well.
- All of the game's code that uses MMX is native
  (`src/nfs3hp/native_mmx.cpp`, in `nfs3hp::mmx`, bound as the game's own
  are, `MMX_NATIVES`): the SND library's MMX routines -- a block added into
  the mixer's accumulator at its volume, the accumulator out to 8 or 16 bits,
  the interpolators, the XA decoders -- and the memmove the game's file reads
  copy with. They work on the CPU's MMX registers as their code does, leaving
  them as it leaves them, with `include/mmx.h`'s MMX in plain C++;
  `tools/game_checks` holds them against their generated code, the MMX
  registers too, and `tools/mmx_checks` holds `mmx.h`'s MMX against the
  x86's own. The disassembler writes MMX with it as well
  (`disasm/codegen/mmx.py`): there is no SSE anywhere, and on ARM nothing to
  translate.
- The game's controls are native whole, in `nfs3hp::controls`, bound as the
  game's own are (`CONTROLS_INPUT_NATIVES`, `CONTROLS_DEVICES_NATIVES`,
  `CONTROLS_RACE_NATIVES`, `CONTROLS_PIPELINE_NATIVES`): its side of DirectInput -- DirectInput started and
  stopped, the mouse opened and read, the joysticks found, described, read and
  acquired, their dead zones and saturation, force feedback's gain, actuators
  and its 30 effects created, changed, started and stopped
  (`src/nfs3hp/native_controls_input.cpp`); the control sets the game makes
  for each player's device, by its kind or for the seven it knows by name
  (`native_controls_devices.cpp`); the controllers kept in `config.dat`
  matched with the ones found, and the race's force feedback -- the car whose
  player has the force controller, its jolts, the engine's and the road's
  rumble, the steering spring, every frame (`native_controls_race.cpp`, with
  the port's change of `tools/apply_force_feedback_car.py` in it); and a
  race's controls every frame -- the players' sets laid out by action as the
  race starts, the joysticks read, each control held or how far, and each
  player's four bytes made of them (steering, throttle, brake and a bit for
  each of 8 more actions, at 0x79c338 and 0x79c33c) and handed to the race's
  queue of inputs that feeds the cars (`native_controls_pipeline.cpp`). Each is
  written as its code is, and `tools/game_checks` holds them against their
  generated code, with DirectInput's objects, methods and results stood in.
  There is no DirectInput under them: each call the game made of it --
  DirectInputCreateA, each method of its objects -- is
  `controls::directInput`, which the port answers itself
  (`src/nfs3hp/native_controls_host.cpp`) from its pads, mouse and keyboard
  (`lib/gamepad.h`) and its force feedback (`lib/forcefeedback.h`), the
  objects only handles the game keeps where it kept them; `tools/game_checks`
  answers it as the game's code did, through the objects' tables
  (`controls_host.cpp`).
- The game's sound mixer (`src/nfs3hp/native_mixer.cpp`): all of a sample's
  way through EA's SND library -- PCM and XA ADPCM decoding, pitch, volume and
  pan, the race's reverb, the 16 channels added up -- done as the x86 does it,
  to the bit. Starting and stopping sounds and reading streams stay the
  game's. `NFS_SND_MIX=0` goes back to the generated mixer; `NFS_SND_CHECK=1`
  mixes every block both ways and compares them.
- The loading of the game's data (`src/nfs3hp/native_loading.cpp`, hooked by
  `tools/apply_native_loading.py`): EA's RefPack decoder behind every `.qfs`,
  the alpha scan each FSH texture gets in each of its pixel formats, an FCE
  model turned into the game's polygon records, and a track's FRD read into
  its blocks. The formats are the ones OpenNFS reads; the structures they go
  into are the game's own, filled as the generated code fills them.
  `tools/loading_checks/run.sh` builds them on the desktop with the generated
  functions they stand in for and compares the two on made-up data, without
  the game.
- The movies (`src/nfs3hp/native_movie.cpp`): EA's MAD player, decoder and
  display, decompiled to C in `decomp/mad`. The player calls the rest of the
  game -- streams, sound, memory, clock, keyboard -- as the original did; each
  frame goes to the screen in full colour, scaled on the GPU, instead of
  through the 16-bit surface.
- Two functions of the opponents' driving are decompiled into C++ to be read
  and changed (`src/nfs3hp/native_ai.h`): sub_4064f0, the pull of an
  opponent's engine at its speed, and sub_4070c0, how far the way it wants to
  go is from the way it points. They come out as the generated code to the
  bit in every precision and both builds (`tools/native_ai_checks.py`);
  `NFS_NATIVE_AI=0` runs the generated code instead.

Each was compared with the generated code bit for bit before it was switched
on — memory, registers, flags, the FPU and the triangles drawn
(`NFS_NATIVE_CHECK`) — and keeps the x87's single-precision rounding. In a race
this is about three quarters of the game thread's time. `NFS_NATIVES=0` goes
back to the generated code, `NFS_THRASH_GL=0` to the old renderer.

### The car's own structure

The race's cars are sixteen structures of 0x9ac bytes from `0x5e1120`, in the
order the race made them (`car = 0x5e1120 + slot * 0x9ac`, slot 0 the first
player's). Everything about one -- where it is, what it is doing, how it is
dressed -- is in there, and most of the port's hooks read it directly. The
fields it reads, and what each is:

| at | what | how it is known |
| --- | --- | --- |
| `+0x98` | its centre, three floats: x, y (up), z | every world-to-screen of a car's own features starts here (`noteSun`, `native_particles.cpp`) |
| `+0xa4` | its velocity, three floats, m/s | Slipstreaming's, and the dust the wheels throw |
| `+0xb0`, `+0xb4` | its mass, and 1 over it | Traffic lighter, cops heavier and faster |
| `+0xb8` | its speed, m/s (kept up for the player's car alone) | Motion blur |
| `+0xc0`, `+0xcc`, `+0xd8` | its axes, three floats each: right, up, forward | a place in its own space is `centre + right*x + up*y + forward*z` (the exhaust flames are placed that way) |
| `+0xf0..+0xf8`, `+0xfc..+0x104` | its three moments of inertia, and 1 over each | Traffic lighter, cops heavier and faster |
| `+0x15c` | how far it is sliding, m/s | Collisions' effects |
| `+0x164` | held (a word, nonzero when it is not on its wheels) | `steeringAmount`, and lead-footed cornering |
| `+0x168` | the speed it lost into what it hit, m/s | A crash's note, its sparks |
| `+0x1e4` | **its body name**, a C string | `strcpy` of `sub_4392b0(id)` at `0x42876d`, once, when the car is set up -- see below |
| `+0x200` | flags: bit 3 (`8`) a racer, `0x10` traffic, `0x20` a cop | `sub_428700`, read by the AI and the cops' pace |
| `+0x220` | its race record (`0x6fd52c` + `0x6c` a car), or 0 when it is not in the race | The grid |
| `+0x4f4` | its speed as the game shows it, m/s, signed (set from `+0x7c0` when a race is made) | `carSpeedMph` (`0x472110`) makes it positive and times it by 2.24, mph |
| `+0x50b` | its gear, a byte: 1 neutral, 2 first forward, 0x64 "none yet" | The gearbox's kick, and the exhaust flames |
| `+0x528` | **its data table**, the car's spec as loaded: the redline in rpm at `+0x1c4`, the engine's minimum rpm at `+0x1c0`, its pull by speed from `+0x2ec` | the drivetrain (`sub_4061b0`) and the AI's pull (`sub_4064f0`) |
| `+0x590` | its engine's revs, rpm | The rev counter, the gearbox's jolt, its rumble, and the exhaust flames at a standstill |
| `+0x5c4` | something worked out of `+0x4f4`, per tick | not identified |
| `+0x7b0` | the speed it is driven to, m/s (an opponent's aim) | The cops' pace |
| `+0x7c4` | its own speed, m/s, as the drivetrain uses it | the AI's pull table's index |
| `+0x300` | **four suspension records**, 0x78 bytes each | `sub_429b40` (`wheelSurface`), the grass the wheels throw and the light the exhaust flames pool on the road |
| `+0x920` | its wheel's steering | `steeringAmount` |

**A wheel's record** (`car+0x300`, 0x78 bytes each, `car+0x300+n*0x78`) keeps
where that wheel touches the road at `+4`: **three 16.16 fixed-point ints**, x, y
(up), z -- whole units of 1/65536, which the game itself `fild`s and multiplies
by 1/65536 (`sub_4ca160`, the dust its own wheels throw, at `0x540380`). Read as
floats they are denormals, and anything placed by them lands at the world's
origin, so the port converts them (`wheelContact`, `native_particles.cpp`). The
surface the wheel stands on is a word at `+0x14` (nonzero when it has one) and a
pointer at `+0x18` whose byte at `+1` holds the surface's number, `& 0x3f`
(`sub_429b40`). The grass the wheels throw, the smoke's test for whether a wheel
is on grass, and the pool of light under an exhaust flame are all placed
off them.

**Its body name.** A car does not know its own folder: `sub_4392b0(id)` answers
that for whatever its race record's id (`[record+0x14]`) is, and what it
answers is the name the game builds the car's file names from (`%s\car.fce` and
the rest, `0x43b2e0`). A car whose id has a record in the game's own table
(`sub_439a50`, `car_slots.h`) gets that record's name at `+0x110` -- for a racer
its folder, `diab`; one with no record of its own, traffic and the cops, gets a
body code out of the game's tables instead (`0x55cfb0` for traffic, `0x55c92c`
for the pursuit cars: `0005`, `vett`, `cagli` -- the same bodies the racers are
made of). The car keeps a copy of that answer at `+0x1e4`, so it is there for
the asking without the id being looked up again, and every car of the race has
one. The exhaust flames find a car's exhausts by it (Exhaust flames when
gearing up); the AI's trace prints it; the cops' pace is tuned by it.

### The opponents' driving, tuned

Read from the generated code: every frame `sub_4088f0` sends an opponent to
`sub_408600`, which picks how it drives -- `sub_4076b0` at speed, `sub_407c30`
slowly or in reverse (while `[car+0x7d4]` is 1), `sub_407fa0` off its line or
sliding -- and `sub_4071a0` turns the force and torque they leave into velocity
(`+0xa4`) and spin (`+0xe4`): an opponent is pushed, not driven through its
wheels. It reverses (`sub_405fd0`) only when a collision says so, and a
collision while it reverses with no time set turns it forward again, so two
cars touching flipped each other back and forth and never parted -- the clumps
that sat in a pile. Nose to a wall with nothing at its side, it pushed on. The
game puts a car back on the road (`sub_429100`) only after nine reverses, or
off the road after 1000 frames under 3 m/s -- half a minute.

`aiDrive` (`src/nfs3hp/native_ai.cpp`, entered at the top of `sub_408600`)
watches each opponent's progress along the track (its node, `+0x1c`). One that
has stopped getting anywhere -- slow at the same node, or turned well away from
the road -- first steers for another line across the road (the lane the game
gives it, `+0x7b4`, held for four seconds): away from the car ahead of it if
there is one (from the cars' positions, `+0x98`, against its own axes), or a
few metres aside, to the roomier side first, if there is only road ahead -- a
post, a wall, the island between the two ways of a fork. It gets two chances
at that before it reverses, on the game's own reverse with a time to stop at,
which collisions do not cancel, each driver for its own time so a clump comes
apart; reversing straight away, in a crowd or in the wet, only backed into the
next car. Still stuck after three tries, the game's own counters are run up so
that it is put back on the road at once.

Stepping aside and reversing do nothing for a car turned across the road and
crawling -- a nose pushed at a wall, or backed into what is behind it, at 90 or
180 degrees to the way it wants to go -- and its three tries run out slowly
while it sits there. So one that is more than 65 degrees off that way (0.18 of
a turn: the heading error `aiHeading` works out, `[0x56ec60]`) and under 22
km/h (`kCrookedTurns`, `kCrookedSpeed`) for three seconds (`kCrookedSeconds`)
is put back on the road at once, whatever its driver's patience. The seconds
are counted through the reverses, a reverse being that slow too, and the count
is cleared only once the car is driving again (over 29 km/h) and pointing
along the road (inside 36 degrees) -- or the race is new. Nothing that is
still racing is caught by it: a racer's heading error stays inside 0.16 turns
(at `NFS_AI_TRACE`, a race's own trace never passed it) because it is measured
against the way the car wants to go, which turns with the road. Both resets
are `putBack`, the game's own two counters run up.

Going at speed and stopped dead, nose into a wall or a track object, an
opponent is put back on the road at once too, without the step aside or the
reverse first: from 43 km/h or more to under 5 km/h inside half a second
(`kSuddenFrom`, `kSuddenStop`, `kSuddenWithin`) -- over 2 g, which no brakes
do, only a hit -- with what it touched (`[car+0x170]`, the game's own: a wall
or barrier, 0x4xxxx, or a track object, 0x6xxxx; not another car) ahead of
its middle along its forward axis (where, `[+0x178..+0x180]`), and no car
nose to tail in front of it (`around`). Not while it reverses, and not a cop
(`[+0x200]` & 0x20). A car stopped by another car is left to the step aside
and the reverse, as before.

**An opponent that has done its laps** goes on round the track (`[car+0x2c4]` 3),
and until 2026-12-27 nothing put it back on the road: `sub_409c00` keeps it in its
state 4, where the game's own six seconds without progress never run out, and
`sub_408600` drives it without `sub_4070c0`, which ends a reverse and reads the
request for a reset. One that the player ran into stayed in the reverse the
crash had put it in, aim 0, for good. `aiRescueStep` (`native_ai.cpp`, each step
of the race, from `autoRaceStep`) now watches every racing opponent's place from
outside its driving: 10 s within 8 m and it is put on the road at a node with no
car by it, four nodes further on each time it needs it again. For one that has
done its laps it also ends the reverse, at the time that was given or after 1.5 s,
and answers a request to be put back within a second; mostly it then drives off
by itself. Not cops or traffic, a car out of a
career race, one stopped by the cops, or a network race.

Knocked off line by a wall or a car, an opponent turns back
(`realign`, `NFS_AI_REALIGN`: 1; up to 2, `0`/`off` none). Pushed rather than
driven through its wheels, and turned by a gentle torque, it went on the way
the knock left it pointing -- into the wall again, or across the road -- as if
it had not noticed. So for 1.5 s after it last touched anything
(`[car+0x170]` nonzero), a racer still going (4 m/s or more forwards, on its
wheels, not reversing) and turned 5 to 90 degrees off the way it wants to go
(the heading error `aiHeading` works out) has its spin about its up eased, in
a fifth of a second, towards turning it back: three times the angle a second,
at most 1.5 rad/s, times the setting. Which way: the way it wants to go
(`[0x56ec5c]`) against its right (`+0xc0`), a positive spin about up turning
the car towards its right (as `airSteer` has it); whether a turn's angle is
atan2 of x over z or of z over x is read off the car's own heading
(`[0x56ec64]`, the same reckoning) -- whichever gives its forward axis -- and
neither, nothing is done. A car already turning back faster is left alone.
The spin goes where the game keeps it, the world's (`+0xe4`) and the car's
own (`+0x4fc`). More than 90 degrees off is the crooked reset's (above).
`NFS_AI_TRACE` logs each push.

Splits ahead are seen before they are hit. Each track node (`[0x5dd948]`, 36
bytes) has at `+0xc` a word that is the road across it in slices, a bit each,
set where there is road: the lowest set bit at the right-hand edge (`+0x20`),
the highest at the left-hand one (`+0x1c`), evenly between. Most nodes are one
run of set bits; a fork, an island or a pillar is a gap in it (the game's
camera looks for exactly that, `sub_423fe0`; its opponents never did). Each
opponent looks about two and a half seconds down the road (`forkAhead`), and
when the line it aims for would cover a gap it keeps to the nearer way round,
as close to its line as that leaves room for, until it is past.

Held up right behind the player -- 3 to 16 m behind, in the same lane, facing
the same way, wanting to go faster than it is, with no other car in between --
for two seconds, an opponent flashes its lights (`signal`): its headlights,
`[car+0x660]` (0 off, 1 dipped, 2 full beam; set at the start of the race by
`sub_42bcb0` and left alone after for an opponent), flick to full beam and
back four times, about a tenth of a second each, then go back as they were.
Three seconds on and still held up, it does it again.

A notch harder: every opponent's engine pull (`aiPull`) is times
`NFS_AI_PACE` (1.06), and the speed it aims for at each point of the track
(`+0x7b0`, from `sub_409330`) times half that again. And each driver -- the
racer in its slot (`+0x1f0`), one driver to a slot whatever car it drives --
has a character of its own (`kDrivers`): its pull, how fast it takes the
corners, how soon it gives up on a position it is stuck in and how long it
backs off -- a hothead, a smooth one, a late braker, a steady one, a bully, a
cautious one and an opportunist. The aim is written once for each value the
game writes, so it never builds up.

**Sliding in the wet at Beginner.** `sub_407fa0`, which drives an opponent off
its line or sliding, gives a racer a push back onto it every half second of the
race's clock (bits `0x20`/`0x60` of `[0x7d3684]`, by a state `sub_404610`
answers): its force times 10 and its turning times 50 -- unless the Skill Level
(`[0x6fd4f0]`) is Beginner (1), when both are times 1.1, next to nothing
(`0x408459`). In the dry a Beginner opponent seldom slides; in the rain or snow
(`[0x6fd4cc]`) it did, could not come back, turned 90 or 180 degrees, all but
stopped and lost the race getting going again -- only at Beginner, only with
weather on. That comparison now reads the skill level from `aiSlideSkill`
(`tools/apply_ai_wet_recovery.py` patches the read), which says Expert at
Beginner in any weather: Beginner opponents get Expert's push back from a
slide.

**Beginner quicker.** Beginner opponents were far too easy, so they are
`NFS_AI_BEGINNER` (1.23, by play-testing) quicker: their engines' pull times that, and the speed
they aim for at each point of the track (`+0x7b0`) times it too, so they take
the corners quicker as well as pulling away harder -- in the wet only 60% of
it through the corners (`kBeginnerWetCorners`), since a quicker wet corner is
more slides. Being quicker they slide in the dry too, which is why the push
back from a slide above is Expert's in any weather. Expert is left as it was.
The skill level, the weather, the push and the pace are logged once each race
(`[AI] skill level ...`).

Network races are left as the game drives them (every machine has to drive the
opponents alike), and everything runs off the race's own clock
(`[0x7d3684]`, 64 ticks a second). `NFS_AI_TUNE=0` turns all of it off;
`NFS_AI_TRACE=1` logs each opponent once a second and every step it takes to
get unstuck (`[AI]`).

Tested on Hometown in the rain, seven opponents over two and a half minutes:
without it opponents sat stuck for six seconds and more at nodes 527, 561 and
the pile-ups behind them; with it none was held more than about two seconds,
and the field ran on average about 4% further (the leaders some 6%).

The game drives its traffic and its cops through `sub_408600` too. The tuning
-- backing off, looking for forks, flashing, the pace -- is for the racers
alone, whose flag in `[car+0x200]` is 8 (`sub_428700` sets it from the
car's kind); before, a traffic car stuck behind something was made to reverse
like an opponent. The cars looked at around one (another car ahead, in
between) are all the race's (`[0x6fd510]`), traffic and cops too, not only the
first eight.

### The grid: traffic with a full grid, Hot Pursuit's opponents

A race's cars are counted, then made one after the other into 0x6c-byte
records from `0x6fd52c`, sixteen at most (the end of the array is
`0x6fdbec`; the cars' own array, 16 of 0x9ac bytes at `0x5e1120`): the
players (`[0x6fd518]`), the opponents (`[0x6fd520]`), the cops
(`[0x6fd524]`) and the traffic (`[0x6fd528]`), the total in `[0x6fd510]`.
The opponent screen's Number is `[0x6fd4d0]` (0 none, 1 one, 2 a full grid)
and its Traffic `[0x6fd4e8]` (0 on, 1 off).

**The opponents' cars, added ones too.** With the opponents set to a class
(or to any car, `[0x6fd4d4]` 0 to 3), `sub_4734d0` draws each opponent's car
from that class's list (`kCarGroupTable`, its count at `0x5555f8`), the least
used of it from a random place (`sub_473360`; the uses at `0x678c00`'s second
row, cleared each race by `sub_473340`). The lists are built each race by
`sub_43a580`, a car going in when `sub_43a4f0` says so: not a cop's (`+0x380`
bit 0x10, or 0x20 in Hot Pursuit), one an opponent may drive (0x40, the word at
0x14 of the car's text), not barred (1 or 4) -- and a retail car
(`sub_439610`: its ID under 50, which no added car has), or else the player's
own. So the opponents were always the retail cars and a copy of the player's.
`NFS_OPPONENT_CARS` (on; `0`/`off` the game's) drops the retail test
(`opponentCarListed`, `native_ai.cpp`), so every car the game would let an
opponent drive goes in, in its own class. And with a longer list the player's
car need not be drawn at all, so the first opponent drawn in a race is the
player's own (`opponentCarDrawn`); the rest are the game's draw, least used
first, so it is not drawn twice before every other car of the class has been.
Network races are the game's. A car whose text says no opponent may drive it
(0 at 0x14, as with `35z1`, `911t`, `clio`, `gt90`, `peug`, `attc`), or barred
(`clkg`, `ftes`, `tf40`), or a cop's (`pmf1`) stays out as before.
`NFS_AI_TRACE` says when the player's car is given.

**Traffic with a full grid.** In a single race `sub_473bf0` makes the
opponents eight less the players for a full grid, else one or none, and with
traffic on as much traffic as makes eight cars in all -- none for a full grid,
which is why the menu greys Traffic out for it (`onOpponentFrame`).
`NFS_GRID_TRAFFIC` (on) lets it be chosen, and `gridTraffic`
(`src/nfs3hp/native_ai.cpp`, called where the count is settled, 0x473e3e,
`tools/apply_race_grid.py`) gives a full grid a third of what one opponent
would have had: two cars for one player, ten in the race. The traffic is the
game's as it always is -- parked at the start, sent out along the road after
the first thirty seconds -- and the opponents drive round it as they do with
one opponent.

**Hot Pursuit's opponents.** `sub_474640` gives a racer one opponent, up to
six cops and some traffic, and the menu forces Number to a full grid and greys
it out (`fitRaceSettings`, `onOpponentFrame`). The cops chase every car that
is not one of theirs -- with the player as the cop there are six racers -- so
`NFS_PURSUIT_GRID` (on) lets Number be chosen, and `pursuitGrid` (called where
every branch's counts come together, 0x474b15) makes a full grid seven racers:
the player and six opponents, the cops as the game picked them, the traffic
what is left of the sixteen (three). Not eight: every car that is not a cop
gets a bank of the cops' radio calls about it (`sub_40a010`, banks 0xf to
0x16), and the eighth stops the game ("VERYBIGERROR: TOO MANY RACER BANKS").
One or none keeps the game's own Hot Pursuit, and the player as a cop is left
as the game has it. Neither change is made in a network race, whose machines
must set up alike.

### The career

[CAREER.md](CAREER.md) says how it plays and what its data files hold. In the
game it is a layer over what is there:

- **Its screens** (`native_career_menu.cpp`) are drawn over the first
  screen as the vinyl editor's are over the car screen's: while they are up
  `drawItems` draws none of the game's and `menuLoop` gives them the keys.
  The menus are a 640x480 picture stretched over the window, which blurs small
  letters, so their layer (`OverlayCareer`) is drawn on the window itself after
  it (`Renderer::m_overWindow`), with its own font (`assets/career/font.png`,
  made at five sizes by `tools/make_career_font.py`). One
  Player's "Select race type" opens them: `openQuestion` puts Career before
  its Cancel (`careerRaceTypes`, `native_frontend_dialogs.cpp`). The shop and
  the garage go to the game's `car1` screen for its turning car
  (`kMenuCareerCar`); after a race the menus are left from `postgame` for the
  main ones, with the career still up.
- **Its races** (`native_career_race.cpp`) are single races or Hot Pursuits.
  `prepareRace` keeps the race settings it changes and writes the event's;
  `raceDone`, back in the menus, puts them back. The game saves `config.dat`
  on its way out of a race, before that: that one goes to `career/` instead
  (`careerFile`). The grid's counts, the rivals' cars and
  the cops' come from hooks in `native_ai.cpp`.
- **A start from a point**: each car is put on the road through the game's own
  reset (`backupPutOnRoad`) in the race's first step, moved to its place from
  the road's middle, and held until the go (0x220 of the race's clock): the
  game's hold is on its own grid. The reset leaves a car a metre up, to fall:
  each is set down at the ride height it had on the game's grid.
- **Lost cars**: `sub_409b70` puts an opponent back on the road every six
  seconds if its progress ([car+8]) has not grown since the clock kept at
  `[car+0x704]`. That count stands still when a race from a point is driven
  backward, so `careerRaceStep` writes the clock there while the car moves.
- **The police of a run** (`runPolice`) stand behind the grid and give chase
  at the go (`backupChase`); one left more than 260 m behind is put back 90 m
  behind. Tickets allowed (`0x6fd4bc`, the laps + 1) are set to 1.
- **Who is where** is metres along the nodes from each car's node (+0x1c), not
  the game's laps, which count from the start line. A race from a point is
  given two laps, so that the game never ends it itself.
- **The end**: `0x4ce750` with eax 1, `[0x7d36b4]` 0 and `[0x7d369c]` 1, as the
  race's own end leaves the loop; the results screen under the career's is the
  game's `postgame`. An arrest is a cop having stopped the car,
  `[car+0x9a4]`, when "ARRESTED" comes up: the ticket (`+0x2c8`) is written
  seconds later and `[car+0x2c4]` = 4 is taken back at once.
- **Nitro and EMP shields** are bought for one car (`career_core.h`:
  `kNitroPrice`, `kShieldPrice`). `careerNitro` false leaves the bottle empty
  and off the HUD (`native_nitro.cpp`). A press of the shield's key
  (`NFS_EMP_SHIELD_KEY`, E) calls `careerUseShield`; `native_emp.cpp` then ends
  the player's EMP and drops the shots that would take for
  `NFS_EMP_SHIELD_SECONDS` (15). The icon is made by `tools/make_shield_icon.py`.
- **The tuned car** is a copy of `car.viv` given to the game in place of its own
  (`careerFile`, called from `menuData`). No rival drives the player's model:
  it would have the upgrades too.
- **Undrawn frames**: `NFS_DRAW_EVERY` (ms), for tests with no GPU, lets the
  frames between go undrawn, as a loading race's are.

#### The career's pictures: `tools/comic_style.py`

The story's pictures come from Gemini; this gives them all one look, noir ink.
No AI: the same picture and settings always give the same result. Put the
pictures in a folder such as `raw/` (they are never changed), then:

```
python3 tools/comic_style.py raw/ assets/career/art/ --compare
```

- Name each picture after its page ([the list](assets/career/art/README.md)).
  It gives `name.png` (night, blue) and `name_lit.png` (the same lines under a
  sodium lamp, orange). The game shows only the first so far; the second is
  for a lamp that moves over a page of several panels, not built yet.
- `--compare` also saves before | night | lit, side by side, in `raw/compare/`.
- `--outline 5` for thicker lines (4), `--dark 0.4` for more shadow (0.3),
  `--size keep` for the picture's own shape (1200x720). `--help` has the rest.
- Other settings for one picture: `raw/comic_style.ini`, a `[name]` section
  with lines such as `dark = 0.2`.
- Ask Gemini for clear ink lines, simple shapes, strong light and dark.
  Colour is ignored, so no orange light. It needs numpy and Pillow.

### Decompiled menus

The menus are being decompiled too, a screen at a time — not for speed, but to
be read and changed in C++. The menu engine finds a screen's handlers by its
name in a table at `0x555c48` (57 screens, one per `MENUS/*.MNU`): one as the
screen opens, one as it closes, one on every pass of the menu loop. A screen's
handlers and the functions only it calls go to `src/nfs3hp/native_frontend_*.cpp`,
hooked at the top of their generated functions by
`tools/apply_native_frontend.py`, the generated code kept behind them.

The menus' state stays in guest memory, where the rest of the game reads it,
and what the engine does for a screen — find an item by its codelink, a line of
the language's text, a dialog box — is a call into the game's own function at
its address (`src/nfs3hp/native_frontend.h`, which also lays out a screen and
an item: the fields the `.MNU` keywords fill are in the parser's table at
`0x557c10`). A decompiled function leaves memory and registers as the generated
one does, and calls the game in a frame of the same size, so even the stack
addresses the game's functions see are the same; each was compared with the
generated one byte for byte over all of guest memory, in every branch, before
it went in.

Done so far: the main menu in its three forms (`native_frontend_main.cpp`) —
`MAIN.MNU` for one player, `MAINSPLT.MNU` for split screen, `MAINMULT.MNU` for
a network race: the items fitted to the kind of race, the players' name
dialogs, the attract-mode movie, the network screen's race list and its
question before leaving. It is the first screen native whole: its 17
handlers are bound to their addresses with no generated code behind them
(`MENU_NATIVES` in `disassemble_nfs3hp.py`), and `tools/frontend_checks`
compares them with the game's code made afresh from `nfs3.exe`, keeping the
port's change among them — mainsplt's rows stand higher while it is up. The
menus' text it asks for — a line of the language's by its number, the names
of display modes, cars and controllers past them, and the check of a
player's name — is native whole too (`native_frontend_text.cpp`,
`FRONTEND_NATIVES`), compared by `tools/game_checks`. So is all the rest of
what the main menu calls of the menus' own: of the menu loop, a screen's
items shown and the shown screen's name (`native_frontend_loop.cpp`); of the
dialogs, a question, a message and a line to type in as it opens them, their
boxes and buttons laid out and the pointer put on the button highlighted
(`native_frontend_dialogs.cpp`) — these in `MENU_NATIVES`, compared by
`tools/frontend_checks` — and under them, in `FRONTEND_NATIVES`, compared by
`tools/game_checks`: the checks of a line typed in, the font a text is
measured and drawn in, a character at a time as a quad of its texture
(`native_frontend_text.cpp`), the pointer moved and the screens' art loaded
(`native_frontend_screen.cpp`). What is left under the main menu is the
game's: its sound, its art and files, its drawing, the attract-mode movie
and the network.

Then the options screens (`native_frontend_options.cpp`): `OPTIONS.MNU` and
the screens it leads to, most of them a race's pause screens too — the sound
(its five volumes, which play as their slider is held), the audio feed's
keys for the time, the position and the speed in a race (`audfeed`), the
function keys,
the controllers (their reset to the defaults, the dead zones of each axis, force
feedback) and the graphics. A screen keeps its settings as it opens and its
Cancel puts them back. Their 54 functions — the screens' handlers, the
handlers they give their items (a key, drawing, a slider's moves) and the few
only they call — were compared with the generated ones by
`tools/frontend_checks/run.sh`, the same way as the loop below, and keep the
port's one change among them: the effects' intensity slider is never greyed
out (`tools/apply_menu_unlock.py`). The controls' screens among them — the
function keys, the fixed ones, the controllers, their dead zones and force
feedback, 28 functions — are native whole now (`MENU_NATIVES`).

Then the screens a race is chosen on. The cars' (`native_frontend_cars.cpp`):
each player's car (`CAR1.MNU`, `CAR2.MNU` -- its colour, its showcase, the
way to its tuning), the opponents (`OPPONENT.MNU` -- how many, which car,
traffic) and a car's tuning (`CEDBASIC.MNU` -- its seven sliders, their
defaults and the advanced tuning they may differ from, from a player's car or
a race's pause screens). The track's (`native_frontend_tracks.cpp`): the
track and its laps, direction, mirror image, night and weather
(`LOCATION.MNU`, greyed in a series) and its picture, its map with its places
named and its spoken description (`TRKINFO.MNU`). With them, the developer's
recorder the car and track screens keep, which saves the turning car or the
track frame by frame as `.tga` files. Their 55 functions were compared by the
same `tools/frontend_checks/run.sh`, and keep the port's changes among them:
Download Car stays hidden (`tools/apply_hide_download.py`), the phone's
keyboard comes up while the game waits for a typed name
(`tools/apply_text_entry.py`), and the colour on `CAR1`/`CAR2` stands on the
Color row (`placeColourOnItsRow`). The rows' buttons and Transmission's list
are placed by their `ypos` from the row table at `0x559c94`, but the colour's
item keeps the fixed y of 220 its `.MNU` gives it — the Color row only in the
table with the rows 23 pixels higher. With the original table it sat between
Transmission and Color, over the bottom of Transmission's list: its name
printed under "Automatic", a click on it opened the transmission list, and Down
went from Color to the colour, whose box put the pointer on that list, and back
up — the screen could not be walked past Color.

The engine goes the same way, a layer at a time. First
(`native_frontend_menus.cpp`), what reads `FeData\Menus\*.mnu` into the table
of screens (`0x6040d0`) and the table of items (`0x604ee0`): opening a screen
reads its file and, by its buttons' `nextmenu`, every screen reachable from
it; a section (`[button]`) starts an item from its widget's template, a key
fills the item's field the parser's table names, by its kind (a number, a
pooled string, a line of the language's text, a float); names are matched
case and all. The original's quirks are kept: a number with any character
other than a digit in it, a minus included, reads as 0, and a line that is
neither a section nor a key with a value stops the game. With the loader came
the item lookup the screens use (an item by a name in its codelink) and the
screen's handlers found by its name.

Then the menu loop (`native_frontend_loop.cpp`), from the first screen until
the player leaves the menus. Each screen is opened (the art, the items' states
from their widgets', its onEnter) and passed over and over — its onFrame, the
items drawn layer by layer and given their own pass, the help box, the item
under the pointer selected, a key handed to the selected item or, when that
does not take it, Escape pressing the screen's Escape button and the arrows
moving the selection — until something leaves it: back through the 20
screens the history keeps, on to a button's `nextmenu` (asking for the
players' names first when they have none), into the race, or out (asked
first). The race settings are kept consistent on every pass.

Then the dialogs over the screens (`native_frontend_dialogs.cpp`): a question
and its buttons, a message that goes away by itself after its time, a line to
type a name in, a list of entries to tick. One is up at a time; the menu loop
hands it each pass and each key, and an answer — Enter, Escape, the message's
time run out — goes to the dialog's callback, which can keep it up. Its box is
laid out as it opens, in floats, in the x87's own arithmetic
(`fe::X87`): in a race's pause screens that rounds to a float's precision and
the box lands where the game puts it, to the pixel. The NFS emblem on the box
keeps the wide-screen fix (`tools/apply_widescreen.py`). The widgets come next.

The loop was compared in a world of stand-ins: the generated functions that
draw, wait for the next frame, read the keys, play music or talk to the
network replaced by ones that record every call and answer from a script, the
screens' and the items' handlers too. Besides memory and registers, the
decompiled loop had to make the same calls, with the same arguments, in the
same order. The dialogs were compared the same way, besides the x87's status
and control words, in each of its precisions and rounding modes; and as a
whole, the decompiled dialogs calling one another against the generated ones.

`NFS_FE_NATIVE=0` goes back to the generated code for every decompiled
function that still has it behind it, `NFS_FE_NATIVE_OFF=sub_437e00,...` for
the ones named; the log says which ran which way (`[FE]`). The screens that
are native whole have none to go back to.

### The custom colour previews as it moves

The car screens' colour list ends in a custom colour, which opens a colour wheel
(the `[colorwheel]` item, `COLOR_EDIT`, widget 0x13: hue, saturation and
brightness at `+0x40`, `+0x44`, `+0x48`, 0 to 255). The game gave it Accept and
Preview, and the car took the colour only on one of them (`sub_43dc90`: the
colour made RGB and put on the player's car, its model told to repaint). Now
the car follows the wheel as it moves, by key or mouse: each frame the wheel is
shown (`sub_43ebc0`), `colourWheelMoved` compares its colour with the one last
put on the car, and on a change the frame calls `sub_43dc90` itself. The colour
the wheel opened with (`sub_43dd50`, after `sub_43dbe0` has read the car's into
it) counts as put on already (`colourWheelOpened`), so opening it repaints
nothing.

Preview is Cancel in its place: a click on it or Enter on it calls `sub_43ddd0`,
Esc's, which puts back the colour the wheel opened with (`+0x50` on). Its text
is the language's `kTextCancel`, whatever `prevtxt` the `.mnu` names
(`setField`, `native_frontend_menus.cpp`, for keyword row `0x558530`); the
button is as wide as its text, measured as the wheel is made (`sub_43f030`).
The hooks are `tools/apply_colour_wheel.py`'s, in `native_frontend_cars.cpp`.

### Droplists scroll at their edge and jump to a letter

The car screens' car list, the opponents' and the other droplists (widget
0x1d) get two conveniences (`native_droplist.cpp`, `tools/apply_droplist.py`).

**Scrolling at the edge.** An open droplist's frame (`sub_4634d0`) asks which
row the pointer is on (`sub_49c1c0`: -1 above the rows, past the last below
them). Off the rows it scrolls a row every 16 of the game's ticks; on one it
picks it. `dropListRow`, after that call, makes the rows' top and bottom 4
pixels (`kEdge`) count as off them, so the list scrolls with the pointer still
on it, while there are rows that way; at the list's end the edge row is picked
as before.

**The wheel.** The desktop's mouse wheel (`SDL_EVENT_MOUSE_WHEEL`, seen by
`desktopMouseWatch` in `nfs3hp_main.cpp`, `dropListWheel`) scrolls an open
droplist 3 rows a notch (`kWheelRows`), in its frame (`dropListRow`); the row
under the pointer is then picked as ever. A trackpad's parts of a notch add up.
Notches turned with no list open are let go after 250 ms (`kWheelStale`).

**Jumping to a letter.** `dropListKey`, at the top of the key handler
(`sub_463ff0`), takes a letter or a digit: the next offered row whose text
starts with it, case aside, from the row chosen now and round past the end.
So L goes to the first car whose name starts with L, and L again to the next.
Open, the row is highlighted, scrolled into sight and pointed at, as the arrows
do; shut, it is chosen, as left and right choose. The rows' texts are the list's
(`sub_442c80`), offered or not by `sub_442bf0`, the language's text by
`sub_4d1850`.

### The car screens' camera

On `car1` and `car2` the held car turned about its upright only (`sub_4667d0`).
Now (`native_car_view.cpp`, 2026-12-29) the same drag, up and down, also moves
the camera: down goes over the car (up to 80 degrees), up goes down to the
floor's level and no lower (`kLowest`), 1000 pixels a turn. The wheel over the
car, or over nothing in its part of the picture, brings the camera nearer or
further, a tenth a notch: the item's place (`+0x5c`) is scaled, so the car stays
put in the picture. The nearest is what keeps the car's nearest corner clear of
the view's near side (`nearest`), so from above it is nearer than from the
floor. Opening the screen puts both back. In the vinyl editor the drag tilts
too and the wheel stays the decal's; the career's shop and garage are left out.

The game makes an Up or Down key of each notch as well; over the car those are
dropped (`carViewWheelKey`, in the menu loop). An open list has the wheel to
itself, and over the rows the wheel does what it did.

The reflection was drawn two half heights lower in the picture whatever the
camera's height, so from high up it cut through the car. `carViewReflection`
(`tools/apply_car_view.py`, in `sub_466cf0`) puts it down the car's own upright.

`NFS_TOUCH_SCRIPT` can test it: `ms@drag:x,y,x2,y2` and `ms@wheel:x,y,n`.

### Adding an item to a menu screen

How the Effect row came onto the car screens (2026-11-26), as a recipe for the
next one. The menus are the player's own `FeData\Menus\*.mnu`, which the port
never writes, so an item is added as the screen is read, and what it shows
and keeps lives in guest memory the port sets up.

1. **Where the screen is read.** `loadMenus` (`native_frontend_menus.cpp`,
   `sub_449510`) reads a `.MNU` an entry at a time (`readEntry`: a `[section]`
   starts an item from its widget's template, `key=value` fills the last
   item's field by the parser's table at `0x557c10`). An entry is handled by
   the `entry` lambda; to add items, put their key and value into
   `keyBuffer`/`valueBuffer` and call it, as `addPaintRow` does for
   `kPaintRow`, then put back what was read. Look at the screen's file in
   `fedata/menus` for the widgets and keys a like item uses, and copy them.
2. **Where in the screen.** The keys (Up, Down) walk a screen's items in their
   order in the item table, not by where they stand, so add the item where it
   would be in the file: `addPaintRow` runs as the section after the colour's
   `[carclrselect]` starts. Match on a section, not on a line number.
3. **Which row.** A button and a cascade stand in a row by their `ypos`, from
   the row table at `0x559c94` (x at `0x559c6c`): 8 rows, 35 pixels apart from
   y 138 (`setRows`, `native_frontend_main.cpp`; split screen's 23 higher). A
   new row moves the buttons from it down one (the button's ypos is the int16
   at `+0x4a`); there is no ninth. Other widgets keep the fixed x and y their
   file gives (the colour's needed `placeColourOnItsRow`).
4. **Text.** A `text` value naming a line of the language (`kText...`,
   `kMenu...`) is that line; anything else is shown as it is ("Effect",
   "Select effect..."). Lines a list shows are numbers of the language's text:
   past the language's own (`0x7a7`) they are `specialText`'s
   (`native_frontend_text.cpp`) -- car names, display modes, controllers, and
   from `0x900` the port's (`paintEffectText`).
5. **A list.** A button's `listname` steps through a list with its arrows; a
   `[cascade]`'s pops it up. Lists are found by name in the table at
   `0x5563e8`, 20 bytes an entry -- the name, its lines (int16 text numbers, 0
   after the last), two more such for some lists, the dword the choice is kept
   in -- ended by an entry with no name. A name not there stops the game
   (`sub_442c80`), so add the list before the screen that names it is read,
   and add the item only if the list went in (`installPaintList` returns
   whether). The table is full but for one entry's room after its end
   (`0x556d34`; the next 20 bytes, from `0x556d48`, are referred to by nothing
   and end it); a second new list needs another home -- an existing list's
   entry pointed at a new block, or the table moved the way the car arrays
   were (`car_arrays.h`). Guest memory for the names, lines and choice: the
   game's heap, `_nmalloc` at `0x4f7900` (eax bytes), once.
6. **Acting on the choice.** The screen's every pass (`onCarFrame` here, its
   `kOnFrame` handler) reads the list's dword; on a change, hand it on (here
   `glide2x::paint`) and keep it in `nfs3hp.ini` (`settingsSet`,
   `settingsSave`), and read it from there as the list is made, so it stays.
7. **The checks.** `tools/frontend_checks` builds the screens' files without
   the renderer or the switches' file, and `tools/game_checks` the text's
   without the screens': a new call out of them needs a stand-in there
   (`frontend_checks.cpp`, `game_checks.cpp`).

### Binding letters to controls, and the brake on X

The Controllers screen never took a letter: choosing Brake and pressing X left
it waiting. The game reads the menus' keys from its own queue, and its
`WM_KEYDOWN` handler (`sub_4cd020`, through `sub_4ccaa0`) queues only the
arrows, the function keys and the keypad -- letters, digits and the rest it
takes as `WM_CHAR`, which Windows' `TranslateMessage` makes and the port only
made for control characters. A printable key now brings its `WM_CHAR` too
(`src/lib/window.cpp`), except while typed text is on (a name being entered,
where SDL's own text events bring it), so the capture (`sub_43cda0`: the
character, and the scan code `sub_451960` left at `[0x66465c]`) takes letters
as it did on Windows. And the keyboard brakes on X by default: the game's own
default set (data in the code at `0x490430`, the brake its fourth dword) is
patched from the down arrow (`0x5004`) to X (`0x58002d04`) at start; "Reset to
Defaults" and a new settings file take it from there, a settings file already
written keeps its own. `NFS_CONTROLS_TRACE=1` logs player one's race controls,
the actions they made and the keys held, twice a second.

### Nitro

The first player's bottle (`native_nitro.cpp`, `NFS_NITRO`, 4): lit by a key of
its own -- `NFS_NITRO_KEY`, left shift by default, and Controls lists it as
Nitro among its rows (`native_frontend_controls.cpp`, the second of the port's
own rows after the game's thirteen). Held down it burns for `NFS_NITRO_SECONDS`
(3) and pushes the car along its own way, the way the slipstream pushes one: a
share of the velocity (`+0xa4`, `+0xa8`, `+0xac`) added each tick, the vertical
one left alone. `NFS_NITRO_PUSH` (5 m/s2, times `NFS_NITRO`'s 4: 20 m/s2 -- the
default is what `NFS_NITRO=4` first gave, a car can hardly feel 5) is what it adds
at a standstill, and
less the faster the car goes -- nothing at 90 m/s (324 km/h) -- so the engine,
the gears and the air are untouched and the car keeps its own top speed at the
top while the push is felt low down. Ticked from `surfaceFrame`
(`native_surface.cpp`) on the race's clock: a pause neither burns it nor fills
it.

Earned back, three ways, each at its own rate -- seconds of it to fill an empty
bottle -- all of them scaled by `NFS_NITRO_FILL` (1; up to 5, `0`/`off` for
none):

| Way | Rate | What it reads |
|---|---|---|
| Slipstream | 8 s tucked in | `slipstreamOf` (`native_surface.cpp`), the number that pushes the car too |
| Drift | 15 s at full scrub | the sideways speed the tyre smoke and marks come of: 1.2 m/s up to 4.2 (`native_particles.cpp`'s scrub), which is the slide of a turn, brakes or no brakes, over 6 m/s of speed |
| Jump | 3.5 s off the ground | `[car+0x164]`, the ticks the car has been off the ground, once past 8 of them -- the air the crash shake calls a landing |

Earning and burning at once nets out: a bottle burns in 3 s, quicker than any of
the three fills it -- the slipstream is the quickest (a quarter of a second of it
to a second of burn), the drift the slowest (a fifth). On the race's clock with
the rest, so a pause earns nothing.

Nothing burns in split screen, nor while the start's countdown shows -- the
game draws it while the race's clock is up to 0x220 (`sub_482620`), which is
where the cars are let go -- so a car held on the line is not pushed out from
under it. The bottle starts a race full.
`NFS_NITRO_TEST` keeps it full and skips the key, so a run with no hands can
watch the push, and `NFS_NITRO_TRACE` says what it is doing once a second, and
as it lights and goes out.

**Presets, classes, near misses** (2026-11-27). What is described above is the
Endurance preset, and a bottle holds 7% more than it did: it burns
`NFS_NITRO_SECONDS` times 1.07 (3.21 s), for the opponents' sips too. Power is
the other end of a slider (`NFS_NITRO_PRESET`, 0 to 1, 0 as shipped): the
player's bottle empties 30% faster and pushes 40% harder at 1, and anywhere
between is that share of both (`nitroPreset`, `nitroFrame`). Only the player's
bottle has a preset; the opponents burn as Endurance does. A car's class scales
the push of every bottle, the player's and the opponents': class A as it is, B
85% of it, C 70% (`nitroClassScale`: the class is the game's, `[record + 0x388]`
of the car's record -- 0, 1, 2 for A, B, C, as `sub_439730` hands it to the
opponents' class lists -- found through the race record at `car+0x220` and its
car id at `+0x14`; a car whose record is not at hand is A).

Earned back, the player's slipstream, drift and jump are 90% of what they were,
and a fourth is added, the near miss (`nearMisses`): a traffic car (`car+0x200`
& 0x10) passed within 5 m along the player's line and 4.5 m across it
(`NFS_NEAR_MISS_LATERAL`), centre to centre -- a car in the next lane counts --
at 48 km/h or more of velocity difference (`NFS_NEAR_MISS_SPEED`) (the vector's length, taken where the two were nearest), with
neither car touching anything (`car+0x170`) while it was in that box, puts 15%
of a bottle back as it leaves the box, once a pass. `NFS_NITRO_FILL` scales it
with the rest, and `NFS_NITRO_TRACE` logs each (`near miss`).

The slider is on the Car Tuning screen (`cedbasic`), after Tires, from
Endurance to Power (the recipe of *Adding an item to a menu screen*:
`kNitroRow`, `native_frontend_menus.cpp`). That screen has no room for an
eighth row -- Set Defaults stands on the table's last row over the bottom bar
-- so its seven sliders and their stripes are moved up one row (35 pixels, the
table's row 0, free above them) as the screen is read, and Nitro takes the row
Tires had. The stripes (`sbut`) behind the labels are 23 pixels above their
row in the file, which left each a label's height above its text, so they are
put level with the row (`kStripeDown`). The slider is found by its codelink (`CE_NITRO_PRESET`), set to the
preset as the screen opens (`onTuningEnter`), put back to Endurance by Set
Defaults, and kept in `nfs3hp.ini` when the screen is left by Done or any
button but Cancel (`onLeaveTuningKey`, `keepNitroSlider`). It is one setting
for the player, not one for each car.

The bottle on the screen (`native_nitro_gauge.cpp`, `NFS_NITRO_UI`, on) is
drawn from `assets/nitro/nos-bottle-day.png` and `-night.png`, generated by
`tools/make_nitro_bottle.py` (Blender EEVEE 512×512 orthographic metallic 3D
bottle with a boolean 50%-wide cutaway sight-glass window, brushed steel and
cobalt-blue day finish, dark obsidian gunmetal with neon-green rim lighting for
night; Pillow post-pass for crisp tick-only pressure dial markings, slanted `NOS`
arrow badge above the window, subtle translucent glass sheen capped at
`alpha <= 62`, and exterior-masked neon-green night bloom, downsampled to
256×256) and baked by `tools/generate_hud_icon_art.py` into
`assets/nitro/nitro-atlas.png`: three tiles of `132×254` texels -- the
sight-glass window mask (automatically extracted by flooding outside
`SOLID = 128`), the day sprite, and the night sprite (`[0x6fd4c8]` picks). The
first masks the liquid: nothing outside the cutaway window is painted, and the
bottle goes over it. The liquid rises by the level (`nitroCharge`, 0 to 1) from
the bottom of the sight glass to its top (`kInsideBottom = 0.8780`,
`kInsideTop = 0.4803`, printed by the script), a straight surface across the
window: both the quad and the texels it reads are cut, so the shape is never
squashed and the top band is cut by the surface. Its colour runs up the window,
fixed to the bottle and not to the liquid -- `#b8523b` at its bottom, `#47e000`
at its top -- so the level reads twice over: how high the surface stands and
what colour it shows, a nearly empty bottle being the red of its own bottom.
`kBands` bands make the gradient without a new shader: one tinted quad of the
mask each, at `kFillAlpha = 0.85`, with `kSegments = 10` dark cell dividers
(`kSegmentGap = 1.2`). A live, continuous tapered pressure-gauge needle and
center pivot cap are drawn over the tick-only dial face via `Overlay::vertices`
(`OverlayQuad::Flat` with `fwidth` edge smoothing) at `kDialX = 0.7078`,
`kDialY = 0.1652`, `kDialR = 0.0381`, sweeping smoothly from `140°` (0% empty)
through `270°` (50%) to `400°` (100% full) with no extra sprite tiles (crimson
needle by day, dark needle on the glowing green dial by night). As tall as the
slipstream's icon (84 HUD units), as a layer of the port's own overlay
(`OverlayNitro`).

It is an element of the HUD's own layout, so HUD -> Positions frames, drags and
measures the bottle itself -- the recipe for any element of the port's own, and
the one to follow for the next: element 8, the replay bar's, which a race never
draws, standing on that box's bottom-left corner, with the element's pixel
rectangle written from the bottle's bounds every race frame (as the opponents'
list writes its own rectangle), so what the editor frames is the bottle. On a
wide screen element 8 is drawn as laid out, not narrowed as the gauges are: a
bottle has its own shape. It is the racer's layout that is read even with the
player in a cop's car, the cop's layout numbering its elements differently (its
table is the 20th, its map the 22nd). Three patches make the editor able to use
it: the editor frames only the elements the game says are shown, and element 8
is always answered as shown (`hudEditorShown`); the game's own drawing of it --
a replay bar's -- is left out there (`hudEditorDraws`), so nothing is measured
and the frame is the bottle's rectangle; and the bottle is drawn while the
editor is up (`hudEditorUp`), though the race stands, so what is being moved is
in sight.

It keeps out of a pause, as the slipstream's icon
does (the race's clock stands then), and every race fills the bottle: the one
the nitro is first lit in, a race restarted from the pause menu, and a new car
alike. `NFS_NITRO_CHARGE` pins the level for a look at it full, half and
empty.

It is felt as well as used (`native_nitro.cpp`'s `nitroPull`, `nitroBurning`):

- The motion blur doubles while it burns, and only where the blur is drawn at
  all: `glide2x::motion` carries the burn along with the speed, `setMotion` gives
  it to the renderer, and the composite's strength -- twice `NFS_MOTION_BLUR`
  times the speed's share -- takes `(1 + nitro)`. A stop, or a night race, has no
  share for it to double.
- The view is pulled back with it: `nitroPull` multiplies the projection's
  tangents on top of the speed's own widening (`projectionSet`,
  `native_effects.cpp`). Out to 1.3 over a fifth of a second as it lights, back
  to 1.1 over a quarter, which it holds while it burns, and home to 1 when it
  goes out -- both halves eased in and out (a smoothstepped hump on the race's
  clock), rather than the one frame the kick first was.
- The camera rumbles while it burns (`native_effects.cpp`'s `cameraRumble`,
  `NFS_NITRO_SHAKE` 1.5, `NFS_NITRO_SHAKE_RATE` 9 a second): a steady up and
  down, one sine a turn, 1.15 times what it first was (`kNitroBoost`,
  2026-12-10), growing by half again from 150 to 300 km/h, eased in and out
  with the burn, by the race's clock so a pause holds it. The rumble at speed
  (`NFS_SPEED_SHAKE`, off by default since 2026-12-10 -- the road read as shaking
  with it; on or 1 for its size, up to 5) is the same sine at half
  the nitro's first size (`kSpeedShare`), easing in over 30 km/h above 150
  km/h: its two sines at 8 and 12 a second, unrelated, beat into the road
  shifting back and forth (2026-12-10; `NFS_SPEED_SHAKE_RATE` is gone). The two
  share the one sine, the larger of them showing, not their sum.
  `NFS_NITRO_SHAKE_TRACE` says how far it swings each second.
- A jet out of every exhaust while it burns (`native_particles.cpp`,
  `throwJet`, from `engineFlames`): one every 0.12 s, drawn out along the pipe
  rather than balled up at its mouth -- two and a quarter times an ordinary
  flame's length at full burn and 1.3 times its radius. A flame is a round glow,
  so a long one is `kNitroBeads` of them strung back along the exhaust's way,
  the one at the mouth alone throwing light on the road (a whole jet of them
  laid over the tarmac is a sun, not a glow). Each lives a second, growing,
  trembling and fading, so the ones in the air overlap into a moving stream.
  A jet is a jet's size whatever the burn is doing -- the burn only says how
  much light it throws: drawn smaller by the last ember of a burn, a bead was a
  pixel at the pipe's mouth and nothing more.  And the burn itself is only
  thrown above `kJetLeast` (0.2), because easing out is exponential and never
  quite reaches nought: below it the bottle *is* out (`nitroBurning` is snapped
  to nought), and a jet's flames are put out with it rather than hanging about
  the pipes for the rest of their second.  Nothing is thrown while the race's
  clock stands either -- a pause, the HUD editor over the frozen picture -- and
  what was burning then goes with it: a flame lit on a still clock would never
  age (`move` is not called), so every frame of it would leave one more speck
  at the pipe's mouth for good.  `NFS_EXHAUSTS_TRACE` says when a car starts
  burning, `NFS_FLAME_TRACE` how many flames are in the air each second and how
  many of them are the nitro's.  `NFS_NITRO_TEST_SECONDS` burns a test bottle
  for that many seconds and no more, so letting go can be watched with no hands
  on the keys.

It is heard as well as seen (`native_mixer.cpp`, `NFS_NITRO_SOUND`, 2 by ear):
`assets/nitro/nitro_ignition.wav` plays once as it lights and
`assets/nitro/nitro_loop.wav` loops for as long as it burns, its level eased
with the burn (`kLoopEase`). They are read once, from the game thread, the first
time the nitro is heard from (`loadNitroSamples`: beside the executable, or from
an Android build's assets, as the art is), turned to stereo floats, normalised
to a peak of 1 and resampled linearly to the game's sound rate as they are
mixed (`addNitroSamples`; `kIgnitionLevel`, `kLoopLevel`). The ignition plays
through whatever happens to the burn, the loop fades with it. If either file is
missing the port's own noise stays, as before: a whoosh as it lights -- noise
through a band swept down from 900 Hz to 260 over `kWhooshSeconds` (0.55 s) as
it fades -- and a hiss while it burns, what a low pass at 1.2 kHz leaves above
it, eased with the burn. The game thread
hands the mixer how hard it burns and how many times it has lit
(`nitroSound`, from `colourGradeTick` as the wind's speed is); the count going up
is the edge the whoosh starts on. `NFS_NITRO_SOUND_TRACE` says when one starts.

The opponents have a bottle of their own (`native_ai.cpp`'s `aiNitro`), and they
never go looking for a refill: theirs fills at a steady rate -- a full one every
`NFS_NITRO_AI_FILL` (30) seconds on the race's clock, so a pause fills nothing --
and each use is a sip of a fifth of it, no more often than every 6 s. They push
with the player's own switches (`nitroPush`, `nitroTaper`, `nitroSeconds` from
this file), so the bottle is worth most low down.

Where they spend a sip, and never anywhere else:

- Out of a corner: under 25 m/s and under 3/5 of the speed they aim for
  (`+0x7b0`) -- a hairpin's exit, and not a car three seconds off the line --
  where the road runs 25 m straight (the worst turn within it under 11 degrees).
- On a straight, at any speed: where the road runs 70 m straight -- the worst
  turn within it under 20 degrees, and under 11 once the car is over 35 m/s
  (a car at racing speed has further to hit something).
- Never into a corner, a car or a wall: the bends come from the track's own
  nodes (`bendAhead` on `[0x5dd948]`), the other cars are looked for 18 m ahead,
  and the car must be pointing along the road (its heading error under 0.08
  turns, `[0x56ec60]`), off the ground, out of reverse and touching nothing.
  A bend within 40 m (over 32 degrees) puts a bottle already burning out again,
  so a sip taken on a straight does not go into the corner with it.

And three moments besides (`boostWhy`, 2026-11-27), each a sip, at most one
every 2 s, and each only with the car lined up with the road (inside 13
degrees), on its wheels, out of reverse, touching nothing, no car within 18 m
in front and no bend over 11 degrees within 25 m -- so never into a wall:

- Back on the road after a reset, within 4 s of it: its place jumping 6 m or
  more from one frame to the next (`+0x98`), so the game's own resets count as
  well as the port's (`putBack`). Once it is moving off (over 1 m/s).
- Off the line: from 0.15 s a slot after the cars are let go (`0x220`) to 3 s,
  the slots one after another -- only the cars with the road clear in front.
- After a sudden loss of speed: 30% of its recent speed gone and 6 m/s at least
  (that speed falling back at most 4 m/s a second, so a long braking does not
  count, nor a corner: it must still be under 4/5 of the speed it aims for),
  with the road straight for 70 m (under 20 degrees) as for a straight.

Otherwise not off the line: nothing more is spent until three seconds after the
countdown, and then half a second later for each slot, so the whole field does
not dump one on the same frame at the start. Racers only, never a player's own car, and never in a network
race. How hard an opponent's burns is `aiNitroBurn` (its ease out to the
flames', `native_particles.cpp`, as the player's own is). `NFS_AI_TRACE` says
each time one lights it or puts it out, with its speed, its aim, the road's bend
and what is left in the bottle.

The key is read where the game keeps its keyboard: a byte a scan code at
`0x564818`, as the next song's key is. A key message's scan code comes from
SDL's scancode through `s_scancodeTable` (`src/lib/window.cpp`), which covered
only the first hundred scancodes -- the letters, digits, arrows and function
keys -- so the modifiers all came out as scan code 0 and were lost to the game.
It holds 256 now, the left and right ctrl, shift and alt among them, so a
binding can name one.

### Slipstreaming

A car close behind another meets less air (`slipstream`, `native_surface.cpp`).
Each tick, for every car of the race over 80 km/h, the nearest car ahead of
it -- 3 to 37.5 m along its way, within 1.6 m to either side, heading the same
way (forward axes within 25 degrees) and itself over 80 km/h -- gives it a push
forward: 0.5 m/s2 at 200 km/h when right behind, growing as the square of the
speed, less the further back and the further aside -- about 5% more top speed
tucked in. Eased in and out over a quarter of a second. Every car, the
opponents, cops and traffic too; the AI is not told to look for one. The
speed is the velocity's (`+0xa4`): `+0xb8` is kept up only for the player's
car. `NFS_SLIPSTREAM` (1; up to 3 for more, `0`/`off` for none).

Round the player's car, while it slipstreams, air lines like a cartoon's
(`noteTrail`, `native_particles.cpp`; `NFS_SLIPSTREAM_TRAILS`, on): nine thin
white strands, three a side just outside its body and three behind it, wider.
Each has its own place (`kSlots`: metres right, up and forward of the car's
centre, and a width), so they do not overlap; where it was each frame is
joined up as streaks (`EffectParticle::Streak`, drawn added like the sparks)
that follow the way the car went, narrow at the newest end and up to 4-5
times wider at the oldest, fading within 0.36 s. Each strand lives
0.6 to 1.3 s, fades in over its first sixth and out over its last quarter;
once its last point has gone a new one starts at its place, a little off it
(up to 18 cm aside, 10 cm up or down, 35 cm along) and 25% wider or narrower.
At most three quarters opaque, times the slipstream. `NFS_SLIP_TEST=1` puts the player's car
in a slipstream all the time from 10 km/h, and `NFS_SLIP_TRACE=1` logs it.

The HUD's action slot, at the bottom left (`slipstreamTick`,
`native_slipstream.cpp`; `NFS_SLIP_ICON`, on): one icon at a time, the action
that started last (`actionTick`, `native_actions.cpp`) -- a slipstream (while its
air lines show), a drift (a bending line with the brake on or the tyres
slipping), air (0.31 s or more off the ground), a near miss or a perfect start
(full throttle and the revs at 85 to 99% of the redline as the countdown lets
the cars go; `NFS_ACTION_TRACE=1` logs each launch). The pictures are
`assets/actions/<name>-day.png` and `-night.png` (white; green with its glow
drawn in, [0x6fd4c8] picks), baked by `tools/generate_hud_icon_art.py` into
`assets/actions/action-atlas.png`, a column each, and drawn untinted: a square
12 and 14 HUD units from the picture's left and bottom edges, as big as the room
left of the nitro bottle allows (48 to 84), pulsing gently (0.75 to 1 over 1.3 s)
and faded in and out over 0.2 and 0.3 s. A slipstream, a drift and air have
their time over it, "12.3 SEC" in the HUD's font (`native_hud_font.cpp`), white
at 0.95, on the race's clock -- a pause does not count it, every spell starts it
again. A menu, a pause or a race's end shows none (a layer of the port's
overlay, set for one frame at a time, `OverlaySlip`, under the song panel's).

### Trees and lamp posts knocked down

How the game knocks a sign down: a car touching one of the track's objects
(`sub_430da0`) asks `sub_41d350(car, index)` what to do. The index is the
object's REFXOBJ record in its block (`[[car+0xc]+0x5a4]`, 20 bytes each: its
global number at `+0xe`, its kind at `+0x13`), and each global number has
three bytes at `0x5dd230`: `0xff` standing, `0xfe` lying (the way it fell, its
yaw), anything else the slot of the animation it is flying through (24 bytes
from `0x56f234`: the animation, its start on the race clock, flags). Kind 2
is a sign: standing and hit at 11 m/s (|vx| + |vz|; a cop at any speed) it is
given a keyframed fall -- the slow one below 25 m/s, the fast one above -- and
the answer is -1, nothing to bounce off. Kind 1, everything else solid, trees
and lamp posts among it, answers 1: the car bounces off. A sign stands again
only at the next race (`sub_41de40`).

Now (`native_objects.cpp`, called round that call at `0x430f02` by
`tools/apply_object_knock.py`; `NFS_KNOCK_TREES`, on) a kind-1 object whose
model -- its XOBJ, type 4, crossno = index, in one of its block's lists at
`+0x564` -- is a lamp post (4 m or taller, within 0.6 m of its foot) or a tree
(2.5 to 25 m, within 10 m, at most 8 vertices: one billboard or two crossed --
Redrock's and Hometown's trees, Atlantica's palms (17-20 m), Country Woods'
pines (18 m, 8-9 m across); nearly every kind-1 object is one) is a sign for that one
question, so it is knocked down at the same speeds -- and, once down, driven
over as a fallen sign is (the answer 0: nothing to bounce off). Then it always takes the
slow fall, played at half the clock for a tree and 0.65 for a lamp post (the
animation's start pushed on each frame), so it spins and flies more lazily
than a sign; the car keeps v * 1400 / (1400 + mass) of its speed on the
ground (an inelastic hit; a tree 150 kg times `NFS_TREE_MASS`, a lamp post 70
kg times `NFS_LAMP_MASS`: about 90% and 95%); and after `NFS_KNOCK_RESPAWN`
seconds (10) it stands again, once no car is within 5 m. A lamp post's light
is the track's own glow (`sub_491190`), not part of the post: while the post
is down, no glow is drawn within 4.5 m of its foot across the ground and 2 to
15 m above it (`lampDownNear`), where it hung on in the air at night before
(2026-11-22). The sizes, masses
and timings are named constants at the top of the file. `NFS_KNOCK_TRACE=1`
logs every touch; `NFS_KNOCK_TEST=1` (or `lamp`, `sign`) puts the player's
car 12 m short of one, 4 s in, at 30 m/s.

### Objects hit by their own walls

The game's touch of a track object (`sub_430da0`, from `sub_4311d0` each tick
for each car) takes each object of the car's block as a circle round the point
it stands on -- the REFXOBJ record's `+0xc` word, halved for kind 1, is its
radius: an eighth of how far the model reaches, on every track (0.5 m for one
of Atlantica's pillars 6 m across, 3.9 m for a wall 58 m long elsewhere) --
and asks `sub_430ce0` whether the car's box (`+0x114` half its width along
`+0xc0`, `+0x11c` half its length along `+0xd8`) reaches the circle. Then
`sub_41d350` says what to do (above), and for a bounce the normal is the car's
centre less the circle's middle, the point the circle's edge along it, and
`sub_42efe0` pushes the car's deepest corner back to the plane through that
point and takes the speed into it. Only the car's own block is looked at. So a
car drove through all but a small round patch of a boulder in the lane, a
pillar where the road splits, or a wall standing out from the side -- a T into
one most of all -- and through anything of the next block.

Now (`objectTouch`, `native_objects.cpp`, at `0x430eaf` by
`tools/apply_object_shapes.py`; `NFS_OBJECT_SHAPES`, on) a kind-1 object that
is neither a tree nor a lamp post (above) is hit by its own model: each of its
polygons that stands up -- the normal within 0.75 of level (steeper than about
41 degrees), 0.3 m tall at least, read once (`readWalls`) -- is cut to the
car's height (1 m under its centre to 1.2 m over it) and seen from above, and
the car's box is tried against each piece by the separating axes
(`native_object_shapes.h`, checked by `tools/object_shape_checks.cpp`,
`-DNFS_BUILD_OBJECT_TESTS=ON`). The piece it is deepest in is handed to the
game as a circle: its middle behind the car on the shortest way out of the
piece, its edge on the piece's face (a radius of 1 m, or more for a car deep
in), so the rest of `sub_430da0` -- the jolt, `sub_41d350`, `sub_42efe0`'s push
back and the hit's speed -- runs as for any object. A floor, a slope, a
ribbon of ground and a beam overhead are not walls, and an object without a
wall keeps the game's circle. And after `sub_430da0`, `objectNeighbours`
lends the car the blocks either side of its own, one at a time, and calls it
again for their walls alone. `NFS_OBJECT_TRACE=1` logs every hit.

An object's hit goes through the same `sub_42ee10` and `sub_42e9c0` as a
wall's, and the wall's port (`wallContact`, `wallFriction`, below) knew its
car only by `wallTest` at `sub_4304b0`'s top -- kept after it when the car
touched no wall, so the next tick's object hits were taken for a slice's
step: met head on (a T) off the road's middle, the object's normal was made
the road's sideways and the speed kept along it, and the car went through.
Now every object's and scenery wall's hit (`objectHitBefore`, `sceneryTouch`)
forgets it first (`wallForget`, `native_effects.cpp`).

And `sub_4311d0` called `sub_430da0` for a car only on a slice of road
flagged for objects -- bit 0x40 of `[car+0x188]`, `sub_4207e0`'s word for the
slice the car is on -- with `objectNeighbours` (below) after it: the scenery
in the road has no such flag, nor has a slice beside an object met across the
road, and the car went through. Now both run every tick (`objectsEveryTick`,
at `0x431223`), the reset's time without collisions (`[car+0x174]`) still kept.

### The scenery's walls in the road

Most of what stands in the road is not a track object at all: Atlantica's
planters and kerbs down the middle of a split road, its pillars and the
boards across a lane are polygons of the blocks' scenery -- the last four of
a block's eleven polygon levels (counts at `block+0x1c..+0x28`, lists at
`+0x48..+0x54`, 14 bytes each, the first four words vertex numbers into the
block's vertices at `[+0x70]`), the FRD's "polyobj" chunks -- and the game has
no collision for them: the road's walls (`sub_4304b0`, the nodes' wall
distances) stand at the road's edges, past a median or an island, and the
objects' test (above) reads only the REFXOBJ list. A car drove through them.

Now (`sceneryTouch`, `native_objects.cpp`, from `objectNeighbours` after
`sub_430da0`; `NFS_SCENERY_WALLS`, on) a block's scenery polygon that stands up
(as an object's wall: within 0.75 of level, 0.3 m tall), whose middle is inside
the road's walls by 0.5 m at the nearest node (`[0x5dd948]`, 0x24 bytes each:
the middle, the right at `+0x18`, the walls' distances at `+0x1c` and `+0x20`) --
none caught while scraping a wall -- and that reaches from 0.5 m under the road
to 2 m over it is a wall, worked out once a race (`sceneryOf`). Never one whose
picture is see-through or the ground's (`notWalls`, once a race): the track's
picture records (`[0x552df4]`, 47 bytes each, the FRD's texture blocks) mark at
`+0x28` a picture cut out by its key (4: trees', bushes' and hedges' cards,
railings) or blended (2: the shade and fade planes the game sorts and draws
last), and a picture of which most of the area of the blocks' most detailed
level lies flat (its normal within 32 degrees of upright) is the ground's --
grass and rock, whose steep bank is only a slope's side. Without them (to
2026-12-18) the walls' distances, 25 to 35 m out across Hometown's fields and
verges, took in every tree's three cards out to 5.5 m from its trunk, the
hedges, a dark fade plane standing in the road (blocks 21 to 27) and the grass
banks: walls standing where nothing is seen, all over what is driven on. Hometown
keeps 41 of its 288 (buildings, a wooden wall, a grate, a pole, a rocky
bank), the rock tracks about half, the rest nearly all. But that left out
the fences and railings too (cut out by their key as the trees' cards are): a
fence in the middle of a lane, or a railed wall met square on, was driven
through again (2026-12-19). So a cut-out picture is a wall where it is solid:
`tools/collision_cutouts.py` writes each track's cut-out pictures' solid texels
(alpha 128 or more), 16 x 16 cells, a cell solid when 30% of its texels are
(`assets/collision/cutouts.txt`); a cut-out polygon in the road (its corners
being its record's corners, s and t at `+8`, its .qfs index at `+45`) is
sampled 24 x 24 within 1.6 m of its foot, and kept a wall only across the span
of its solid samples along its level way (the other way whole) -- none, no
wall: a fence or a railing whole, a tree's card its trunk, its empty sides
driven through. Blended pictures and the ground's are never walls, as before;
a cut-out picture with no shape in the file is never one either. Hometown has
38 cut-out pictures in the file; of its mesh's polygons in the road, its two
fences' (#145, #140, 33 polygons) are walls again. Each tick the
car's box is tried against those of its own block and the two either side,
cut to the car's height, by the same separating axes; the one it is deepest
in is hit as `sub_430da0` hits an object it bounces off: the jolt (`0x471440`),
`sub_42efe0` with the wall's face and its normal (the push back, the speed into
it gone), `[car+0x170]` 0x6000a with the place and half the hit kept for the
sparks and the sound, and `sub_406120` for a car with `[+0x200]` bit 2. Every
track has some: 554 such polygons on Atlantica, 30 to 540 on the others.
The track's own mesh at its two most detailed levels (4, and 5 where a track
has it -- fences and railings) is taken the same way, 0.6 m tall at least so a
kerb or a step is still driven over: a building's wall or a fence that stands
out ahead of the road's own wall -- the road's walls are the nodes' distances,
straight from slice to slice, and often a metre or more behind what is seen --
was driven into, most of all met square on (203 such polygons on Atlantica,
11 to 330 on the others). Their
feet -- 0.5 m under the road to 1.5 m over it, put together where they are
within 1 m of one another, at most 24 m long so a divider follows the road --
go to the opponents with the objects (`hardObjects`), so they steer round
them as they do a boulder. `NFS_OBJECT_TRACE=1` logs each block's count and
every hit.

### Tyre marks

The game lays a tyre mark as quads (`sub_4c6cb0`, from `sub_4db750` splitting
a wheel's step) into a ring of blocks at `[0x560110]` -- 0x340 bytes each,
`[0x7d5758]` in use, `[0x7d5754]` being filled; sixteen pieces a block, +0xc
how many, their four corners from +0x10, which of `skd0`-`skd3` from +0x310,
the alpha at each piece's start and end from +0x320 -- and draws them in
`sub_4c6f00`. Nothing fades: a piece lasts until its block is taken again, and
there were 64 blocks -- a few seconds of a whole field sliding, since one ring
is shared by every car and is written over first-in-first-out, so the
opponents' and the cops' churn filled it at once. `native_skids.cpp`
(`tools/apply_tyre_marks.py`) makes the ring 8192 blocks (the allocation at
0x4c70f5, the bounds at 0x4c6dfc and 0x4c6e16) -- about 6.5 MB of the guest's
memory, freed with the race, two minutes of four cars sliding at racing speed,
so what ends a mark is its life and no longer the ring being taken -- and, at
`sub_4c6cb0`'s end (`skidLaid`), reshades the piece just
laid by the nearest car's speed: 0.9 to 1.15 of its width about its middle,
1.6 to 3.4 times its alpha (the game's was 28 of 255), full at 40 m/s; each
piece a little lighter at random, one in twelve all but a gap, starting at the
darkness the same wheel's last piece ended at. `skidFrame` fades a piece out
over its last six seconds of `NFS_TYRE_MARKS_LIFE` (60). `NFS_TYRE_MARKS`
(on; `0`/`off` the game's ring and shading). `NFS_TYRE_MARKS_TRACE=1` logs
each piece.

The game lays marks only for the player's slide. `skidPedals` (from
`collisionEffects`, once for every car each frame) lays the port's own through
`sub_4c6cb0` too (`guest::call`; the two pairs in scratch below the stack, 48
of 255 before `skidLaid`'s shading), on any ground the table below gives a mark
to, 30 cm a piece. For the
first player's car: under the rear wheels while they spin -- full throttle
pulling away in first below 8 m/s, or revved past half the redline below
12 m/s -- under all four once the brake is past 0.5 above 3 m/s, and under the
rear two with the handbrake on, both from a sixteenth of a second of it (a
second of the brake past 0.55 until 2026-11-17: they were hardly ever laid).
And for **every car**, the opponents' and the cops' too: its velocity across it
over 1.2 m/s -- sliding -- marks the road under each wheel on any ground with a
mark of its own, since the game left the AI's slides with no mark at all. The handbrake (bit 0x04 of
`0x79c33b`) makes a piece 1.7 times darker, and a wet road (`0x6fd4cc`) every
piece 1.6 times: the wet road darkens the road, and its reflection is not
added over what lies on the road half seen (alpha under 0.98), so the marks
show in the rain. The game's first block of a race is filled twice over, so a
race's first sixteen pieces are not kept.

**A mark in the ground's own colour** (2026-11-19). `skidLaid` reads what is
under the piece (`groundAt`, `native_particles.cpp`), and `kSurfaceMarks`
gives each kind of ground (0 to 5) whether it marks and the mark's tint, alpha,
width and life against the asphalt's: pavement black and as it was; grass
`#223d18` at 0.3 of the alpha, 0.8 of the width and a third of the life; sand,
dirt and gravel `#6a3d1c` at 0.5, half the life; snow `#b9c6cf` at 0.2 for a
tenth of the life; mud `#2e2114` at 0.7; other ground `#4a3a2a` at 0.4. The
colour must be a colour: the four `skd` pictures are black, and black blended
over the ground only darkens it. `sub_4c6f00` builds each piece's polygon
colour as `alpha << 24 | 0xffffff`, a per-piece RGB that is always white, so
the port patches that one build (0x4c7068 and 0x4c708a) to OR in `markTint` --
the palette's RGB for the piece's ground -- and the renderer leaves the
picture's black RGB out of the colour combine for those four pictures, so the
tint is what shows while the alpha still shapes the mark. The surface rides in
the piece's +0x310 byte, whose low two bits are which picture and whose six
above are the ground's kind: `skidLaid` writes it and the texture lookup
(0x4c704a) masks the low two before indexing the four-picture table.

Which four pictures they are is recognised by their alpha, not by pointer or
name: the game uploads every texture through one shared staging buffer, so
`sub_4c6f00`'s record pointers and `GrTexInfo.data` all describe the same
buffer. A 32x32 picture is hashed (FNV-1a over its alpha, `skidPicture` in
`gliderenderer.h`) and matched against the four `skd` shapes at upload
(`ThrashRenderer::uploadTexture`, `GlideRenderer::setTextureData`), and those
addresses alone have the RGB combine left out (the direct renderer's
`Texture::skid`, the atlas's `m_skidAddresses`). `NFS_SURFACE_TEST` now also
makes `groundUnder` return the ground it names, so every surface's mark, dust
and frost can be tried on any track. `NFS_TYRE_MARKS_TRACE=1` logs each
piece's ground and tint with the rest.

### Steering in the air

`airSteer` (`native_surface.cpp`): while the player's car has been off its
wheels for four ticks or more (`+0x164`), its spin about its own up axis
(`+0xcc`; the world's spin at `+0xe4` and the car's own second component at
`+0x4fc`, as `airRoll` keeps them) eases towards the steering byte
(`0x79c338`, -127 to 127) times 0.9 rad/s, with a third of a second to get
there -- right is positive, as on the ground. `NFS_AIR_STEER` (0.2 -- 1 was far
too much; up to 3, `0`/`off` none).

`airPitch`, the same way: the pedals tip the car about its own right axis
(`+0xc0`; the world's spin at `+0xe4`, the car's own first component at
`+0x4f8`) -- the brake (`0x79c33a`, the down arrow) the nose up and the tail
down, the throttle (`0x79c339`, up) the nose down -- easing towards their
difference times 0.9 rad/s, with the same third of a second. `NFS_AIR_PITCH`
(0.2; up to 3, `0`/`off` none).

`airRollControl`, the brake with a turn key: the car rolls about its own
forward axis (`+0xd8`; the world's spin at `+0xe4`, the car's own third
component at `+0x500`) towards the steering times 2 rad/s times the setting -- brake + right
rolls it right, brake + left left. While it is held the roll's damping
(`airRoll`) lets the player's car go and the air steering and pitching stand
aside, and so does the self-righting gyroscope (for the player's car only, only while he holds it). How much and how fast depends on the car's mass (`[car+0xb0]`): a
1472 kg car (the player's) gets the rate above and a third of a second to get
there, a heavier one less and slower, a lighter one more and faster (the mass
ratio held within 0.5 to 2). `NFS_AIR_ROLL_CTRL` (0.35; up to 3, `0`/`off` none).

### Crashes you feel

How hard a car was hit is the game's own number: `sub_42ac40`, each car's
collision effects, finds it at `[car+0x168]` (m/s) and what it hit at
`[car+0x170]` (0x4xxxx a wall, its material in the low byte; 0x6xxxx a track
object; the rest another car). `collisionEffects` hands every car's to
`crashHit` (`native_crash.cpp`).

**The shake.** For the first player's car a hit over 3 m/s knocks the camera
aside and up -- swinging back once or twice and dying in a few tenths of a
second -- with a fast, small vibration under it, both as strong as the hit
(full at 20 m/s): a wall's whole, another car's 0.7 of it, a sign's or a
tree's 0.45, knocked away from where it was hit (the touch, `[car+0x178]`,
against the car's right). Hit again within 12 ticks of the last jolt, and no
half as hard again, is the same contact going on -- a car rubbing a wall is hit
frame after frame -- and neither jolts nor crashes again. Scraping along a wall keeps a light buzz going by the speed; a
landing after 8 ticks in the air, falling at 4 m/s or more, jolts it down.
`cameraToView` moves the camera by it in any of the player's own views
(chase, bumper, cockpit; not the replay's television cameras), after the
throttle's pull. By the race's clock, so a pause holds it still.
`NFS_CRASH_SHAKE` (2; up to 3; `0`/`off`).

**The sound.** The game's sounds are started by `sub_4182b0`: the bank's
handle in eax, the patch in edx, the volume (0-127, times the effects
volume) in ecx, the direction in ebx and one more byte as its argument; it
fills SND's play block (`sub_4e9b20`'s defaults: +5 the note, 60; +8 the
volume) and plays it. A crash is bank 2's patch 46 and a wall scrape its
patch 41, and the game starts its crash at a volume of 0, the 3D sound's to
set -- quiet for all but the biggest hits. So each hit of the player's car
over 3 m/s also plays that crash itself, in front, as loud as the hit (35 to
127, by its share as above, at most one every 8 ticks); and every crash, the
game's and the port's, is pitched by the latest hit -- up to 4 semitones lower
for a big one, 3 higher for a tap -- and a scrape up to 5 higher the faster it
scrapes (`crashNote`, in `sub_4182b0` at 0x4182dd, `tools/apply_crash_feel.py`).
`NFS_CRASH_SOUND` (on; `0`/`off` leaves the game's). The port's crash was
heard in a recording of the mix (`SDL_AUDIO_DRIVER=disk`); that the note is
the pitch is SND's default of 60 and not yet heard. `NFS_CRASH_TRACE=1` logs
it all. A pad already rumbles on every hit with the game's own jolts.

### Cars roll less in the air

**Which cars.** The speed kept in the air (`airSpeed`), the roll damped
(`airRoll`) and the self-righting (`gyroscope`) are for every car of the race
but the traffic (`airCars`, `native_surface.cpp`: a race record of the race's,
`slipInRace`, and not `[car+0x200]` & 0x10) -- the racers, the cops, and the
player's car whichever it is. Until 2026-12-09 they walked the racers' list
(`0x5efc48`), which has no cops in it: a cop, and a player driving one, had
none of it and tumbled in the air where a racer stayed level, the player's
steering, pitching and rolling by hand (which act on `[0x5efa48]` whatever it
drives) fighting a car with no damping under it.

Off a ramp the game keeps whatever spin a car took off with until it lands:
the word at `+0x164` counts its ticks in the air, and the spin (`+0xe4`, in
the world's axes, and `+0x4f8` in the car's own) is left alone. A car that
left a ramp a little crooked rolled on through the jump and often landed on
its roof. While a car is in the air its roll -- the spin about its forward
axis (`+0xd8`), and the third of `+0x4f8` -- now dies away (`airRoll`,
`native_surface.cpp`): three quarters of it in a quarter of a second. The
jump's height, the pitch and the turning stay the game's; every car in the
race. Tested with a throw (`NFS_AIR_TEST=1`: 5 s on the clock the player's
car goes up 3 m, rolling): the game's own rolled it past its roof and round;
damped it tips about 40 degrees and lands on its wheels.
`NFS_AIR_ROLL_DAMP` (1; up to 3 for more, `0`/`off` for the game's).

### Cars right themselves

With the air steering and the damped roll, a car toppled onto its side could
drive on slowly on two wheels and never come back down. Every car of the race
now has a soft gyroscope (`gyroscope`, `native_surface.cpp`): each tick, on
the ground or in the air, its spin is pushed towards upright by a spring and
held by a damper -- no thresholds, no resets.

- The axis is the one that turns the car's up (`+0xcc`) towards the world's,
  its parts about the car's forward (`+0xd8`, the roll) and right (`+0xc0`,
  the pitch); right on its roof, where that axis vanishes, it rolls the way the
  car already leans.
- How hard: with h = (1 - cos tilt) / 2, its share is min(1, 4 h^2) of
  `kGyroSpring` (14 rad/s^2) -- about 2% on a 30-degree hill or bank, so the
  road's slopes and a car's lean on its springs feel next to nothing, a quarter
  at 60 degrees, all of it from on its side to on its roof.
- The damper takes the spin along that axis down by `kGyroDamp` (4/s) times
  the same share, so the car settles rather than slams over, and the spin it
  is given stays under `kGyroMostRate` (3 rad/s).
- The spin goes where the game keeps it, as `airRoll` puts it: the world's
  (`+0xe4`) and the car's own (`+0x500` about forward, `+0x4f8` about right).

It replaced the first try at this (2026-11-19): a car 65 to 120 degrees over
turned back at a set rate, and the player's on its roof reset as the R key
does -- both gone, and the hook on the controls (`sub_431430`) with them.
`NFS_SELF_RIGHT` (1; its strength, up to 3, `0`/`off` for none).

### Bodies on their springs

Each car's body moves a little as it is drawn (`NFS_BODY_MOTION`,
`native_body.cpp`) -- discreet and indicative only: it leans a little out of a
corner, tilts a little back going uphill and forward going downhill, and
settles a few centimetres onto its springs when it lands. Nothing from the
throttle or the brakes, and nothing the game works out sees it: the car's
record is never written.

A car's model is drawn part by part by `sub_49de20` (from `sub_49d5c0`'s loop
over the parts, and from the lights' stand-ins), handed the car's matrix
(`[esp+4]`, its axes `+0xc0` right, `+0xcc` up, `+0xd8` forward) and position
(`[esp+8]`). `bodyMotionPart`, at that function's top
(`tools/apply_body_motion.py`), finds the race car whose axes the matrix is
and draws the part through the original with a leaned matrix and a moved
position put in for that call alone, then puts back what was there. (The first
try wrote the lean into the cars' records for the frame; the game's physics
runs in between and read it, and the cars drove on two wheels.)

The lean is worked out once a frame as its drawing begins (`bodyMotionFrame`,
the main view's sky), three springs with dampers in 1/120 s steps: roll,
0.018 rad a g of sideways acceleration (the velocity's change along the car's
right, eased over a quarter of a second), at most 1.5 degrees, to the outside
of the corner; pitch, 0.06 of the road's slope, at most 1 degree, nose up
going uphill; sink, on landing 6 mm for each m/s it came down at, at most
4 cm. The angles' springs barely overshoot (1.4 Hz, damping 0.7). In the air
it settles. The body turns about the ground under its centre (the lowest wheel
contact). On the road the body also sinks 12 mm for
each g it is pushed up at (at most 15 mm), squatting into dips and rising over
crests. The wheels (the model's parts 1 to 4) are left out of it: leaned with
the body, as they were until 2026-12-24, they lifted off the road on one side
and sank into it on the other, up to 2 cm, and 4 cm on a landing. All of it
times `NFS_BODY_MOTION` (1; up to 3; `0`/`off` none); the tunables are `body::`
in `native_body.cpp`.

### Cars that stand on the road

The game rests a car's box on the road (its centre at the ground's height and
half its own, `+0x118`: `sub_4a2630`, `sub_4a0580`), then draws its model
14.5 cm higher (`[0x540124]` in `sub_4bae00`, `[0x54012c]` in `sub_4bb200`) and
its shadow 12.5 cm over the road (`[0x53ffc0]`, `sub_4b81a0`): the shadow sat
right under tyres that touched nothing, and every car floated. The wheels only
shook at random on rough ground (`+0x93c`, `+0x940`), never by the road.

`native_suspension.cpp` (`tools/apply_suspension.py`) works out, once a tick,
the gap under each tyre: its lowest point off the car's own model against the
road under it, from the four road points of `sub_4299a0` (`+0x300`; the box's
lower corners, 1/32 s ahead) and their slope. A car moved simply (`+0x88`) has
those stale; its box's bottom is its road.

- The whole car is moved by the four gaps' mean, eased over half a second
  (`carRide`, in place of the 14.5 cm); its lamps' glows go with it.
- Each wheel goes up or down for what is left on a spring of its own, 6 cm at
  most, and hangs 4.5 cm in the air (`wheelTravel`, by `bodyMotionPart`).
- The shadow lies 5 cm over the road near the camera, the game's 12.5 cm from
  60 m on, where depth is coarser (`carShadowRaise`).
- Under each tyre lies a small dark patch, the shadow's own picture drawn
  small with it (`noteCarShadow`, `tyrePatch` in `native_thrash.cpp`), gone
  when the tyre is 12 cm off the road and beyond 60 m. A shadow cut by the
  picture's edge has none.

Only the picture: no car's record is written, and no camera is touched. The
tunables are `ride::`. `NFS_SUSPENSION` (1; up to 3: the wheels' travel; `0`
for the game's floating cars), `NFS_TYRE_PATCH` (1; up to 2: how dark; `0` for
none). `NFS_WHEEL_TRACE=1` logs the first player's gaps once a second
(`[WHEEL]`): as the game draws them, how far the car was moved, and what is
left.

### Wheels that turn as fast as they roll

The game turns the wheels (`sub_4b9140` the front, `sub_4b9280` the rear, their
angles in turns at `+0x938` and `+0x934`) by a quarter of a turn a tick times
the speed over 30 m/s, held to a half: 8 turns a second from 54 km/h up, where
200 km/h needs 25. `carWheelTurn` (`native_wheels.cpp`,
`tools/apply_wheel_spin.py`) turns them by the speed (`+0x4f4`) over the way
round the wheel, its radius measured off the car's own model. Spun up under
power (`+0x594` rear, `+0x598` front) the tread runs at 20 m/s or 6 over the
road, whichever is more; locked by the brakes (`+0x59c`) or the handbrake
(`+0x50d`, rear) it stops; each eased. The tunables are `wheels::`.
`NFS_WHEEL_SPIN` (on; `0`/`off` for the game's own).

### Cars keep their speed in the air

The game drags a car down off its wheels as well: a jump costs speed the ramp
never took, and a long one lands well short of what it left at. Each tick, for
every car whose word at `+0x164` says it is in the air, the port holds the speed
it took off with (`airSpeed`, `native_surface.cpp`): its sideways and forward
velocity scaled back up to that speed, the fall left to gravity. A sudden loss
is left alone and becomes the speed held from then on -- a wall in the air is a
hit, and a hit is meant -- and a car back on its wheels holds nothing.
`NFS_AIR_SPEED` (`0`/`off` for the game's).

### What the effects cost, and keeping frames even

Measured on the weakest GPU at hand -- Intel UHD (Comet Lake GT2), Mesa, 1080p,
a race in the rain -- with `NFS_PERF_TRACE=2`, which leaves each costly effect
out in turn for two seconds and logs the frame's GPU time without it
(2026-11-18). Roughly, each effect's share of a frame:

| Effect | ms | Switch |
|---|---|---|
| Bicubic (Catmull-Rom) magnification of the game's textures | 3 to 4 (5 to 6 before the 5-tap form) | `NFS_TEXTURE_SHARP` |
| The lamps' light trails | ~3 | `NFS_LIGHT_TRAILS` |
| Grain on the road, the ground and the world | 1.5 to 2 | `NFS_ROAD_DETAIL`, `NFS_OBJECT_DETAIL` |
| Rain on the lens | 1.5 to 2 | `NFS_LENS_RAIN` |
| Haze | 1 to 2 | `NFS_HAZE` |
| The wet road's reflection | ~1 | `NFS_WET_ROADS` |
| The port's particles, with the soft ones at half size | ~2 (5 to 18 full size, near the lens in the rain) | `NFS_PARTICLES_HALF` |
| Shadows of what stands by the road, full size (measured 2026-11-21, night and rain) | 10 to 15 | `NFS_OBJECT_SHADOWS`, `NFS_SHADOW_HALF` |

What was done about the slow frames:

- **The particle pool** moved a third of a megabyte for each particle added to
  a full one (see A full pool, above); now one is replaced where it stands.
- **The soft particles at half size** (above): the spray's mist and the smoke,
  a quarter of the pixels.
- **The object shadows at half size** (Shadows of what stands by the road):
  their rays marched for a quarter of the pixels, 10 to 15 ms a frame before.
- **Bicubic in 5 taps.** The Catmull-Rom magnification (`sharpTexture`) took
  9 bilinear taps a pixel, the 16 texels' weights folded into the filter's
  own; it takes 5 now -- the middle and the four sides, the corners' weights,
  the smallest, left out -- for a picture the eye cannot tell apart; and
  the GPU's own filtered read (the dearest, at 16x anisotropic) is made only
  where it is blended in, not under every magnified pixel: about 1.5 ms less.
- **Adaptive vsync.** What looked like 40 to 50 ms spikes were frames a little
  over 33 ms: with plain vsync a frame that misses a refresh waits for the
  next, and a 35 ms frame is shown at 50. The swap interval is -1 now
  (`Renderer`, `SDL_GL_SetSwapInterval(-1)`): a late frame goes out at once,
  torn for that frame, rather than held; where the driver has no adaptive
  vsync it falls back to 1. `NFS_VSYNC=strict` keeps plain vsync.
- **What the game uploads** is timed too: `NFS_PERF_TRACE=1` logs any frame
  over 35 ms on the game thread with the textures uploaded in it, their size
  and the time they took (`uploadTexture`, split out of `setTextureData` for
  it), to tell a GPU spike from a loading one.

### Drawing the world smaller (`NFS_RENDER_SCALE`)

For a weak GPU: the race's world drawn at a share of the frame's width and
height and scaled up, the rest at the frame's own size. The whole size by
default (`1`; 0.7 for a day, 2026-12-11, see the switch's table); `0.5` to
`0.99` for a share, `1`, `0` or `off` for the whole size.

- **What is smaller**: the track, the cars, the sky, the port's particles and
  rain, and the whole-picture pass over them -- glow, shadows, motion blur,
  haze, lens rain, anti-aliasing, exposure, lamps' halo and trails -- so every
  one of them costs that much less. Measured with everything on, night rain,
  1080p, Intel UHD (2026-12-09): about 80 ms a frame on the GPU, most of it in
  those (the world ~26 ms, particles ~8, the pass ~46).
- **The whole-picture pass too** (`NFS_POST_SMALL`, on; `0` for the frame's
  size): its composite is drawn at the world's own size into a target of its
  own (`m_postSmall`) and blitted up to the frame, filtered. Everything it
  reads is at the world's size, so working it out once a screen pixel only
  spread the same values over more pixels -- and it was the frame's dearest
  part on an Intel UHD, 40 to 50 ms at 1080p (2026-12-11, `NFS_PERF_TRACE=2`).
  The sharpening at the present (`NFS_SHARPEN`) is still at the frame's size.
- **One copy less on a wet road** (`NFS_POST_DIRECT`, on; 2026-12-24): the pass
  reads the world's target itself instead of a copy of it -- nothing draws into
  it after the particles -- and the particles, which cannot read what they are
  drawn into, read the copy just taken for the road's reflection. On a dry road
  there is no such copy, so it is made as before; at the whole size too.
- **Up by FSR** (`NFS_FSR`, on; `0`/`off` for the bilinear blit): the
  picture is taken up to the frame by AMD FidelityFX Super Resolution 1's
  upscaling (EASU, MIT licence; `g_easuShader`), one pass from `m_postSmall`
  into the frame, instead of a bilinear blit -- and the whole-picture pass is
  then at the world's size whatever `NFS_POST_SMALL` says. For each of the
  frame's pixels the twelve texels round it, their luma's slope at the four
  nearest giving the edge's direction and how sharp it is, weighed by a lobe
  stretched along the edge and held within the four nearest's range (no
  ringing). FSR's other half, its sharpening (RCAS), is the window's CAS
  (`NFS_SHARPEN`) after it. A race frame at 1536x864 taken to 70% and back up
  (2026-12-17, the shader's maths in numpy): 38.5 dB against the original,
  the bilinear 37.3, edges crisper. It does nothing at the whole size.
- **What is not**: the HUD (the game's own gauges and words), the rear-view
  mirror, the port's overlay (minimap, standings, nitro, EMP, boxes, the
  song's panel) and every menu. Those stay sharp.
- **How**: `thrashrenderer.cpp`. Until the HUD begins -- the moment the
  whole-picture pass runs, which is already the line between the world and the
  HUD -- `drawPending` draws into a target of its own (`sceneFor`: an RGBA8
  colour texture and a 16-bit depth buffer, the frame's formats) with a viewport
  that size. The vertices stay in the frame's pixels and the frame's
  projection; the viewport puts them in the smaller target. What the shaders
  read in pixels of where they draw is put in the target's: `u_screen` (the wet
  road's reflection, the haze's sky), the headlights' and height fog's
  projection (`projection`, `projCentre`), the clip rectangles (scissors), and
  in `postProcess` the sun's projection (`sun[4..7]`: shadows, glare, the
  blur's and trails' centre) and the bolt's line. The particles keep their
  places in the frame's pixels (`u_size`) and read the smaller depth through
  `u_fragScale`. The pass reads the smaller picture and draws its composite
  over the whole frame: that is the scaling up, bilinear, and `NFS_SHARPEN`
  sharpens it on the way to the window. The HUD then draws at full size into
  the frame. The sky, the wet road's reflection and the lamps' layer are kept
  at the world's size.
- **Never black**: a race frame that never reached its pass has its world
  blitted up at the end (`sceneUp`, in `swap`). Menus are never scaled (they
  have no pass). If the target cannot be made the scale is let go for the run,
  said once (`[GFX]`).
- The log says `[GFX] the race's world drawn at 1440x810` (at 0.75, 1080p) when
  the target is made.

### Timing the opponents against a target

`tools/tune_difficulty.py` runs races with no one driving and times the
opponents against a target time you give once per track, laps, weather and time
of day (kept in `build/game/autorace/targets.json`):

```bash
tools/tune_difficulty.py atlantica --target 2:31.5        # remembered from now on
tools/tune_difficulty.py atlantica --once --class AA       # 3 races as things are, car by car
tools/tune_difficulty.py atlantica --laps 4 --weather wet --time night --class AA
tools/tune_difficulty.py atlantica --only PACE,GRIP,GYRO --repeat 2
tools/tune_difficulty.py atlantica --grid "PACE=1:1.12:0.06 GRIP=2,3"
```

What it tunes is read from `tools/difficulty_params.ini`, one section per
switch. A section gives the values to try (`values = on, off`, or
`range = from : to : step`), the switch's `default`, optionally `when` it
applies (`wet`, `dry`, `expert`, `beginner`), and `enabled = no` to leave it
out. `--params` points at another file, and `--only PACE,GRIP` tunes just those
switches. The first races always use the settings as they are now. This
baseline also reports the skill level the races run at, so only the right one
of `EXPERT`/`BEGINNER` is tuned, and `RAIN` only in a wet race.

The search goes one switch at a time by default (`--search sweep`). Starting
from the defaults, it races each value of one switch with the rest held, keeps
the best, and moves on to the next switch. It repeats the whole pass (at most
`--passes`, 2) until nothing changes. That costs a few races per switch however
many switches there are, and it shows how much each switch moved the winner on
that track. `--search grid` (the default with `--grid`) races every
combination instead, and asks before a grid of more than 100. The goal is the
fastest opponent finishing within `--gap` (1 s) of the target. At the end it
prints:

- the ten closest settings;
- each switch's effect;
- the best settings' cars one by one, with their sub-classes from
  `subclasses.txt`;
- the best settings as `nfs3hp.ini` lines.

Without a target (`--survey`, or none given or remembered) nothing is tuned
towards anything. The survey races the settings as they are now, then each
switch at each of its values with the rest as they are, and keeps every time.
`--class` and `--weather` (and `--time`) take a list or `all`, so a single
command covers every sub-class in both weathers:

```bash
tools/tune_difficulty.py hometown --survey --class all --weather all \
    --params tools/difficulty_params_quick.ini
```

`difficulty_params_quick.ini` has the strongest switches at their two ends,
which comes to about ten races for each class and weather. Every race is
appended to `build/game/autorace/results.jsonl` as it ends: the race, the
settings, and each opponent's driver, car folder, full car name (from its
`fedata.eng`), sub-class, laps and times. A race already in that file is not
raced again, so the same command run again carries on where it stopped. The
games run at a lower priority (`--nice`, 10).

Races run `--jobs` at a time (a quarter of the CPUs, at most 4), `--repeat` each
(averaged), and in real time unless `--speed` says faster. Each race's log, its
result and the whole run as CSV and JSON stay under `build/game/autorace/`.

Each race is the game started with `NFS_AUTORACE=1` (`native_autorace.cpp`). The
films end at once, and the menu loop (`menuLoop`) goes straight into a single
race of one player: your last settings, overridden by `NFS_AUTORACE_TRACK`,
`_LAPS` (any number from 1 to 99), `_WEATHER`, `_TIME`, `_CLASS` and `_SKILL`, with
no traffic and a full grid. Your own car is given nothing at every step: where
`sub_4c67a0` has handed the cars that step's inputs (the race queue's ring at
`0x7d3714` copied to `0x7d36f0 + 4 * player`), `autoRaceStep` zeroes the
player's (`tools/apply_autorace.py`, at 0x4c52f6 in `sub_4c4e40`). So the car
stays parked on the grid, with its collisions off, and the opponents race on
their own -- unless `NFS_AUTORACE_THROTTLE` is on: then it is given full
throttle (the second of the four bytes, 0xff) from the start, straight ahead,
and "[AUTORACE] go" is logged as the race's clock starts. That is the opening of
a race as a player drives it, for timing the frames: `tools/race_bench.py` runs
it (Atlantica at night, 10 s, `NFS_AUTORACE_LIMIT`) once per set of switches and
writes the medians of `NFS_FRAME_TRACE`, `NFS_GPU_TIMERS` and
`NFS_CAR_DETAIL_TRACE` over the driving to `build/game/bench/race-bench.json`.
Once every opponent has done its laps (`[car+0x234]`), or
`NFS_AUTORACE_LIMIT` seconds of the race have gone by, the result goes to
`NFS_AUTORACE_RESULT` as JSON: each opponent's driver (the standings table), its
car (`+0x1e4`), its laps and their times (`+0x240`, 1/64 s each). The game then
ends at once. Nothing the game writes reaches its own files during such a run:
any file it opens for writing is a copy in the temporary folder
(`lib/sdl-backend/file.cpp`), so your settings stay as they were and several
runs can go at once. `NFS_HEADLESS` hides the window, swaps without vsync and
ignores focus. `NFS_TIME_SCALE` (up to 16) makes the game's timers fire that
much sooner, the race's clock among them (`lib/timer.cpp`), and raises
`NFS_FPS_CAP` by as much, so each frame covers the same ticks as in real time.
The port's per-frame work on the opponents still sees a sped-up clock, so real
time is the faithful setting.

A caveat to keep in mind: with your car parked, the opponents race with no one
near them. The port's rubber band (`NFS_AI_RUBBER`) helps only racers far behind
the player, which none are. If the game itself holds back cars far ahead of the
player, they would be slower here than in a real race.

**The player's collisions** (`NFS_PLAYER_COLLISIONS`, on; `0`/`off` for none,
and always none in an automatic race). `sub_4310c0` puts each car on the
frame's list. For every car already on the list within the two cars' reach
(`+0x120`), it calls `sub_430c80(car, other)`, which pushes the two apart (up to
32 steps of `sub_42fee0`) and then knocks them (`sub_42f280`, both cars'
velocities and spins). `carsCollide`, hooked at its top, leaves out any pair
with a player's car in it (`[0x5efa48]`), so you drive through opponents,
traffic and cops alike.

### A race loads in a moment

Most of a race's loading time was waiting: the game flips its loading picture
again and again as it reads the track and the cars, and each flip waited for
its turn at the frame rate (`Renderer::paceFrame`) and for the screen's
refresh. Measured here on Atlantica: 13.5 s, of which the game's own work was
about a second. Now, from the loading picture to the race
(`loadingScreenFit`, `glide2x::unpacedFrames`), the flips are not paced and
at most one frame in 50 ms is drawn and shown (`ThrashRenderer::swap`), the
rest let go -- but never the frame with the picture itself, or the screen stays
black behind the bar: the same race loads in about 0.3 s. One catch came with it: the
race's clock (the timer `sub_42dcb0` sets going; `[0x5efdf8]` a tick every
two of its calls) must have ticked once by the time the race begins, or
`sub_4c4e40` takes the race for dead and quits the game -- and with no flips
waiting, the timer's thread hardly ever got the guest. So the end of the load
waits for that first tick, the guest let go meanwhile (at most a second).
`NFS_FAST_LOAD` (on; `0`/`off` for the paced loading). The log says
`[LOAD] the race loaded in ... s`.

## Building

### Android

Requires Android SDK with **NDK 28.2.13676358**, build-tools 36.0.0, compileSdk
36, and a JDK (Android Studio's bundled JBR works). The app is arm64-v8a only,
minSdk 26, so it installs on Android 8.0 and later. The floor is `java.nio.file`,
which the launcher reads and writes the game's files with; every platform call
above 26 is behind a version check with a fallback.

SDL3 is built from source on Android and is not vendored here — clone it first:

```bash
git clone --depth 1 --branch release-3.4.2 https://github.com/libsdl-org/SDL third_party/SDL
```

Then build:

```bash
cd android
./gradlew assembleDebug
```

The APK lands in `android/app/build/outputs/apk/debug/`. `assembleRelease`
builds unsigned, so align and sign it yourself with `zipalign` and `apksigner`.

### Desktop (Linux)

CMake ≥ 3.15, a C++17 compiler, and SDL3 3.4 development files. On Debian and
Ubuntu that is `libsdl3-dev` (universe); everything else — OpenGL — is normally
already installed:

```bash
sudo apt install build-essential cmake ninja-build libsdl3-dev libgl-dev
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build -j"$(nproc)"
```

The binary is `build/nfs3hp`. It wants a display: there is no headless mode.
If SDL3 is installed somewhere CMake does not search, point it there with
`-DCMAKE_PREFIX_PATH=/path/to/sdl3`.

**Quick rebuilds.** Configure once; after that only build:

```bash
sudo apt install ccache
cmake -B build -DCMAKE_BUILD_TYPE=Release \
      -DCMAKE_CXX_COMPILER_LAUNCHER=ccache -DCMAKE_C_COMPILER_LAUNCHER=ccache
cmake --build build -j"$(nproc)"    # every time after
```

- `cmake -B` again only when `CMakeLists.txt` changes or a source file is
  added; Ninja recompiles just what changed.
- **Notes typed in a race** (`native_feedback.cpp`), in an optimised build:

  ```bash
  cmake -B build -DNFS_DEBUG_TOOLS=ON
  cmake --build build -j"$(nproc)"
  ```

  CMake keeps the option in `build/` until `-DNFS_DEBUG_TOOLS=OFF`. A Debug
  build has the notes anyway, any other none of it. The backtick (the key left
  of 1) stops the race with no menu and opens a bar at the bottom to type in;
  the same key, or Escape, saves and closes it, and Return starts a new line.
  The track, the nearest node and the car's place from it (as
  `assets/objects/placements.txt` counts), which way it faces against the
  track's direction (the way the nodes count), its slope and lean, and what was
  typed are added to
  `nfs3_feedback.log` in the project's folder (the one the build was configured
  from), or the file `NFS_FEEDBACK_LOG` names. `tools/feedback_notes.py` lists
  the notes not dealt with yet and marks them (`nfs3_feedback_handled.log`; both
  are local); the game's file is only ever added to.
- Do not run `disassemble_nfs3hp.py` or the `tools/apply_*.py` scripts unless
  `disasm/` or the patch itself changed: they rewrite every file of
  `src/nfs3hp/disassembly` and `nfs3hp.h`, which nearly every source includes
  -- the same contents, but new dates, so some 75 of the biggest files and most
  of the port's are compiled again.
- ccache knows a file by its contents, not its date: a rewrite like that, or
  going back and forth between branches, comes out of its cache in seconds.
- A header costs what includes it: `include/lib/thrashrenderer.h` is in
  `gliderenderer.h`, some eight files; `nfs3hp.h`, `winapp.h`, `cpu.h` and
  `fpu.h` are in nearly everything.

A game folder is `fedata/`, `gamedata/`, `install.win` and the four executables
from `nfs3hp/` (`nfs3.exe`, `eacsnd.dll`, `softtria.dll`, `voodoo2a.dll`). The
executables and `install.win` are in the repository — `install.win` is the copy
under `android/app/src/main/assets/gamefiles/` — so only the game's own data has
to come from your disc:

```bash
mkdir -p build/game
cp nfs3hp/* build/game/
cp android/app/src/main/assets/gamefiles/install.win build/game/
cp -r /path/to/disc/FEDATA /path/to/disc/GAMEDATA build/game/   # case-insensitive
python3 tools/extract_viv.py build/game                          # unpack the cars
./build/nfs3hp build/game
```

The disc keeps some of its data packed, and the game only asks for it unpacked:
every car is a `BIGF` archive, `gamedata/carmodel/<car>/car.viv`, holding that
car's model (`car.fce`), texture, text and sounds, and `fedata/art` packs its
showcase pictures the same way. The retail installer unpacks them; a folder
copied off the disc has only the `.viv`. Without that step the game has no car
models — `tools/extract_viv.py` does what the installer did, in place, leaving
the archives alone and never overwriting a file that is already there (`--force`
overwrites).

**Moving your game data to another clone.** `gamedata/` and `fedata/` are not
in git, and they hold more than the disc: the added cars, tracks, texture pack
and car stats. `tools/game_assets.sh pack` (in the repo you play from) writes
them, the backdrops and what the detailed cars are made from (`build/car-backups`: `*-orig-model`,
`*-hd`) to one archive beside the repo (`--with-music` adds `USER/`,
`--with-settings` your settings and saves, the career among them); `tools/game_assets.sh install
ARCHIVE` (in the new clone) unpacks it, makes `build/game` and checks every file
against the archive's list. `tools/game_assets.sh check` says what is missing.
The archive is EA's data: keep it private.

`unable to open file .../car.fec` lines are not a sign of that: `car.fec` is the
20-byte record the game keeps of one car's own colour and tuning, written beside
`car.viv` when a car is chosen, so a data set has one only for the cars it has
been played with. A missing one is expected — the row is created the first time
that car is picked.

With two arguments the second is the CD path, for data split between an install
directory and the disc.

A game starts on the whole screen: borderless, no title bar or frame, and the
picture keeps its own shape with the rest of the screen padded in black rather
than stretched -- the renderer picks the largest rectangle of the game's aspect
and blits into it (`present` in `src/lib/renderer.cpp`), so a 16:10 or 21:9
monitor gets bars. `NFS_FULLSCREEN=0` opens a window instead, at 1280x720,
centred and resizable (a display too small for that gets a smaller one of the
same shape, `NFS_WINDOW=1600x900` picks another). **Alt+Enter** toggles between
the two.

Losing focus — another window in front — stops the game's clock, and a race
being driven comes back paused, as a phone's background does: the game's own
pause menu, opened by its own key. A network race is not paused; no one player
may stop it.

**Escape, Return or Space** ends a movie. The intro's films come before the
first menu and a desktop had no way past them — the skip was the Android UI
thread's to ask for. `NFS_SKIP_MOVIES=1` ends every movie as it starts.

If the folder is not a game folder, the log says which part is missing before
the game starts; the game itself only enumerates an empty directory and exits.

A settings file written by another build of the port can bind player one's
steering and pedals to the first pad's **axes**. On a desktop with no pad
attached that is a stick which is always centred and a pedal that is never
pressed, so the car does not move however many keys are pressed. When no pad is
attached and those entries name an axis, the port puts the arrows back in both
tables player one uses, before the front end reads them, and says so in the log
(`[SETTINGS] no pad attached: the arrows steer and work the pedals`). A file
that already binds keys, and a machine with a pad plugged in, are left alone.

A new game — no `fedata/config/config.dat` of its own, which is what data
straight off the disc looks like — gets the port's screen settings instead of
the ones the game picks for itself: Screen Size **Dynamic Fullscreen**, which
is the window's own size, so a race fills it at whatever size it was opened or
resized to, and View Distance **Full**. The HUD is left as the game arranged
it: the phone's corner layout is laid out for a touch screen, and a monitor
shows the game's own 640x480 arrangement, scaled. The game saves the file at
the first front end, and from then on it is the player's — delete it to get
these back.

Keys are the game's own 1998 defaults: the arrows steer and work the pedals,
Escape is back, Enter confirms; the mouse is the game's pointer, races included.
While a box asks for a name the window takes typed text (`SDL_StartTextInput`,
in `textEntryTick`): SDL 3 only sends it while that is on, so until it was,
Backspace deleted and the letters did nothing.
The game's cursor is put where the system pointer is on the picture, as a
phone's mouse is (`desktopMouseWatch`, `src/nfs3hp/nfs3hp_main.cpp`), not moved
by how far the mouse went: that distance counts in pixels of the window, up to
three times the 640 a menu spans, so the two parted at once and the system
pointer stopped at the screen's edge with the game's cursor short of it. The
wheel still reaches the game as DirectInput's.
The window's own pointer is hidden while the game's mouse is open — the game
draws the pointer itself, and SDL's arrow stayed on screen beside it, two
pointers a few pixels apart (`ShowCursor`, `src/lib/winapi/user32.cpp`).
A pad is `NFS Gamepad 1` / `2` with X steering and Y as both pedals, its buttons
sending keys chosen with `NFS_GAMEPAD<n>_<BUTTON>` (see Environment variables).

### Adding a car

`tools/import_car.py` does all of what follows for a downloaded car — a zip, a
`.viv` or the folder it was unpacked to, however the add-on packed it:

    python3 tools/import_car.py build/game ~/Downloads/some_car.zip [more.zip ...]

Each car in it becomes a new folder; a folder name, an ID or a four-letter
code another car already has is changed for the new one (in its archive, every
language), its showcase art and slide go in under its new name and ID where
nothing is there yet, and files every car shares — the add-ons' own copy of
`compare.fsh` — are never written. `--dry-run` says what it would do. Fake
downloads (a `.viv` that is not an archive) and archives that are not cars (an
NFS4 traffic body) are named and skipped.

**Taking a car out, and finding one that is there twice.** The same tool lists
what is installed and takes cars out:

    python3 tools/import_car.py build/game --list
    python3 tools/import_car.py build/game --remove clk2 clk3 --backup /tmp
    python3 tools/import_car.py build/game --dedupe --backup /tmp --dry-run

`--list` prints every folder with its four-letter code, its ID and its make and
model, and marks the folders that are another's duplicate — two imports of the
same car, which the menus show as two identical entries.
`--remove` zips each folder whole into `--backup` (the system's temporary
folder by default) before deleting it, and takes its line out of
`gamedata/carorder.txt` with it, so nothing is lost and the order of the rest is
kept.

`--dedupe` does that for every duplicate at once: the folders whose texts name
the same make and model are one car — the importer gives each copy a code and an
ID of its own, and those are all that tell them apart — and **the copy installed
first is kept, the lowest car ID**, which is the game's own car where one of the
pair is one (`ff50` the F50, `merc` the CLK-GTR) and otherwise the earlier
download. It prints the pair before acting, and takes the rest out exactly as
`--remove` does, so `--backup` and `--dry-run` mean the same. It was used on
`cc5r`/`chev` (the Corvette C5R), `clio`/`rena` (the Clio V6), `clkg`/`merc`
(the CLK-GTR), `ff50`/`nfs3` (the F50), `suba`/`impw` (the Impreza WRC) and
`peug`/`p206` (the 206 WRC): 54 folders to 48 cars, none a duplicate.
The cars `--remove` was used on by hand: `clk2` and `clk3` (two more CLK-GTRs),
`chev` (the Camaro, `cama` kept), `d24z` (the Datsun, `dats` kept) and `lstm`
(the Lister Storm, `lst2` kept).

**Where a new car goes in the list.** The game numbers its cars by the order
it finds their folders, and that number is what the settings keep: the
player's car, the opponents'. Windows lists folders by name, so a new one slid
in among the others; Linux and Android list them in the directory's own order,
so it could land anywhere — and every car after it moved up a place, which
looked like the new car taking an old one's place. The port keeps the order in
`gamedata/carorder.txt` (`carFolderOrder`, `src/nfs3hp/nfs3hp_main.cpp`), one
folder a line: the cars named there keep their places, and a folder not named
yet is added after them, so nothing already chosen changes. The first run
writes it from the order already in use. Editing it reorders the list.

**The cars chosen, kept when cars come and go.** `config.dat` keeps each
player's car (`0x6fd2bc`, `0x6fd328`, at 0x177c and 0x17e8 of the file) and the
opponents' when they are set to one car (`0x6fd4d4`, 4 and up, at 0x1994) as a
number: the car's place in this order, the `traffic` folder left out (the scan,
`sub_439d90`, skips it by name). Taking a car out moved every later one down a
place, so a saved number named another car, or one past the end of the list.
Before the game reads the file (`keepSavedCars`, `nfs3hp_main.cpp`), each is
looked up by the folder it named in `carorder.txt` as the last run left it and
set to where that folder is now, the new order worked out by `carFolderOrder`
itself; a car that is gone, or a number naming nothing, becomes the first of
`kFallbackCars` installed (`diab`, `f355`, `cout`, `corv`) and the opponents'
any car of their class (0). Each change is logged (`[CARS]`). Desktop builds,
where the order is kept.

One car is always last: Knockout (`knoc`, ID 33), the stand-in the knockout
races use. The Player Car list is built in place order and stops at it
(`0x43a435`), so whatever came after it was loaded but could not be chosen —
on a Linux disk that was usually a few retail cars and any car just added.
The retail install had it last only because its installer wrote the folders
onto FAT in that order.

By hand, three things make a folder a car.

- **`car.viv`**, the car's archive, and it is the one file that matters: the
  model (`car.fce`), the texture (`fedata.fsh`), the text (`fedata.eng` and the
  other languages), the sounds and the dashboard are all read from inside it.
  The loose copies `tools/extract_viv.py` unpacks are for the game's later
  lookups, not for loading. A folder without a `car.viv` is not loaded, and the
  log says so before the game starts.
- **The ID in `fedata.eng`**, one byte at offset `0x18` of the archive's
  `fedata.eng` — the retail cars use 2 to 49, all distinct. The game compares
  this byte across every car as it starts and refuses to run on a repeat:

      Duplicate cars found in carmodel folder!

  A copied car repeats it. Change this byte, and the copy becomes a car of its
  own. `carp.txt`'s `Serial Number` is a different field and is not the one
  checked. The value is compared as a byte and must be distinct — 256 cars is
  the whole of the range — but it may be anywhere in `0` to `255`; the retail
  cars only happen to use 2 to 49.
- **A name.** The display name is in the same `fedata.eng`; two cars may share
  one, as the game's own (Bonus) cars do, but the car list is sorted by it.

Then the car is in the list, selectable and drivable — verified by adding a
copy of the Corvette under a new folder with its ID changed to 20 and its name
to `ZZZ TESTER`, and finding it in the Player Car screen. Showcase art
(`fedata/art/showcase/h<car>.qfs`) and the compare picture
(`fedata/art/compare.fsh`) are cosmetic: a car without them still appears, with
whatever the game draws in their place.

A folder that is not a car — a half-made one, or a stray copy — is skipped
rather than crashing the game: `tools/apply_car_archive_guard.py` stops the
lookup that would read through the null the missing archive left behind, and
the port's C runtime answers a null `FILE*` with an error instead of a
segfault (`src/nfs3hp/native_watcom.cpp`).

An archive that is there but incomplete is the same kind of thing. With an
entry taken out of `car.viv` the game hands the model builder a pointer that is
not a model — FM50 without its `fedata.fsh` arrives with a header a byte along
(0x45000 triangles instead of its 1104), the heap is asked for 37 MB, the heap
answers nothing, and the records are written through the null. `modelWalkable`
in `src/nfs3hp/native_loading.cpp` checks the header against the block it came
from and the part ranges against its own counts before anything is read, and a
model that fails is a car with no body instead of a crash:

    [FCE] a car's model is not an FCE at 04aa3a90: no body for it (is its car.viv complete?)

An archive with no `car.fce` in it at all is named before the game starts
(`checkCarArchives`, `src/nfs3hp/nfs3hp_main.cpp`), the way a folder with no
archive is:

    [DATA] 1 car archive without a model (car.fce), and so drawn with no body:
    [DATA]   gamedata/carmodel/<car>/car.viv

**Up to 256 cars, and it used to be fifty.** Four separate limits stood in
the way, all of them "fifty because the retail game has 23":

- **The table `sub_439a50` memoises cars into** — 50 pointers at `0x5f3c00`,
  with the car count in the dword straight after it, so it could not be made
  longer where it lies. It is now the port's: 512 entries in host memory
  (`src/nfs3hp/native_car_slots.cpp`, `tools/apply_car_slots.py`), which is
  what `sub_439a50` reads and writes instead of the table. The table is a
  cache: `sub_4399f0` empties it each time the scan rebuilds or re-sorts the
  list of loaded cars (`sub_439d90`, `sub_438eb0`), so that every place is
  looked up again. It still cleared the 200 bytes at `0x5f3c00`, so the port's
  table kept each place's record from the order before: an opponent picked
  from a class (found by walking the list, `sub_439990`) was raced as whatever
  car had stood at its place -- police cars among them. `sub_4399f0` now
  empties the port's table too (`clearCarSlotRecords`). Its bound was also
  still `cmp eax, 0x31` — the first attempt at this only changed the comment
  beside that compare, which is why raising the table did nothing on its own.
- **Six per-car arrays** the scan fills, at `0x554fa8`, `0x55500a`, `0x555138`
  and `0x5551a2` (16-bit) and `0x55506c` and `0x555214` (32-bit): 49 entries
  and a terminator each, packed against the next, so the fifty-first car wrote
  into the array after its own. They are now in a section of memory the port
  adds to the machine's map, `kCarArrayA`-`kCarArrayF` in
  `src/nfs3hp/car_arrays.h` (`tools/apply_car_arrays.py`), with room for every
  car the list can hold. Every access is `base + index * element` with the
  index already scaled, so only the base had to change.
- **The four lists the car menus sort** (`sub_43a580`), at `0x5552d8`,
  `0x5553a0`, `0x555468` and `0x555530`: fifty records each, 200 bytes apart,
  with a group's address worked out as `group * 200`. Moved and enlarged the
  same way (`kCarGroupTable`, `tools/apply_car_groups.py`), and the two places
  that multiply by 200 now multiply by `kCarGroupStride`. This was the one
  that crashed: past the fourth group ran the counters at `0x5555f8` and then
  live globals, so the sort compared a pointer that was never a car.
- **The five car lists' records**, twenty bytes each from `0x5564ac`: the
  choice the list drives, its name, and the three per-car tables it shows
  (`cars`, `car2`, `carShowcase`, `carCompare1`, `carCompare2`). Those three
  are pointers held in the game's *data*, so moving the arrays left every car
  menu reading the addresses the tables used to have: the Player Car row showed
  line 0 of the language's text — the game's own `BAD TEXT INDEX 0` — and the
  car lists scrolled through nothing. `patchCarListDescriptors`
  (`src/nfs3hp/nfs3hp_main.cpp`) repoints them at `kCarArrayA`, `B` and `E` as
  the game starts, since no code patch can reach a pointer in data.

- **A car's name in the lists**, the fourth and last of them: the scan gives
  each car a language-text number, `place + 0x7bd`, in tables A and C, and the
  car lists show the name that number stands for. `specialText`
  (`native_frontend_text.cpp`) answered 0x7bd to 0x7ee only -- fifty numbers --
  so the fifty-first car and every one after it had a blank row in the lists
  (they looked cut off at fifty, with the ones past it empty and still
  selectable). The numbers after 0x7ee are other text's (the controllers' from
  0x855, the paint effects' from 0x900), the first fifty cars keep 0x7bd + place and the rest get
  `kCarTextFar` (0x940) + place - 50 (`carTextId`, `car_slots.h`), set in the
  scan's two loops (`tools/apply_car_text.py`); `specialText` answers both.
  The name is read from the car's record (`sub_439a50`, +0x10) and not through
  `sub_439250`, which answers a number from 50 to 0x1f3 with a traffic body's
  fixed text.

A car's ID is one byte, so 256 distinct cars is the ceiling, and that has been
run: 256 folders load, the car screens list and drive them, and a race starts
and runs. Two things are worth knowing about how it got there.

The tables are sized **512**, twice the id range, because the game asks
`sub_439a50` with two different numbers: a car's place in the list, and — in
the traffic code — a traffic body's id, which runs to `0x1f3`. Sized for the
first only — 260 entries — a 256-car race crashed mid-race; 512 holds both.

A race car's texture had the same limit: `sub_4b7d30` paints a car's
`car00.tga` in its race colour only for a number up to 49, and gave any other
the shared, uncoloured one -- so every car past the fiftieth (the Eleanor,
`gt5e`, at place 60, and many opponents) raced in its texture's own grey,
whatever colour was chosen, while its dot on the minimap had the colour. A
number up to 0x1f3 with a car loaded at that place is painted now, a traffic
record excepted: in the port's native `sub_4b7d30`, the one that runs
(`carTexturesNative`, `paintedPastFifty`, `native_render.cpp`), and in the
generated one for when the native is off (`tools/apply_car_paint.py`) -- the
first fix went into the generated one alone and changed nothing.
`NFS_PAINT_TRACE=1` logs each car past 0x31: its number, record, the path
and its colour.

**What is left**: the traffic bodies. Their ids are 50 to 66, their names are
in the game's own table at `0x55cfb0` ("0008", "0009", … the folders under
`carmodel/traffic`), and they are not loaded cars, so the game names them by
falling back to that table when `sub_439a50` has nothing at that index. Below
fifty cars there is never anything there; past it there is, so the race asks
for `carmodel/traffic/<a player car>/car.viv`, which does not exist. The open
fails, the log says so, and the race carries on without that body — it is not
a crash -- except where the game opens the body itself, sub_42c960's
`openhandlea`, which stops it with "OPEN FAILED ON
gamedata\carmodel\traffic\pmf1\car.viv" (Hot Pursuit with the Blitz R348,
52 cars). That one call (0x42ca40) now names an id from 50 to 0x1f3 straight
from `0x55cfb0` (`nfs3hp.7.cpp`, marked PORT). A player car past the fiftieth
place went down the traffic folder's path too (a traffic body came up in its
place); `sub_42c950`, which builds a race car's model path, now takes the car's
own folder for a number of 50 or more that has a car loaded at that place
(`tools/apply_car_model_path.py`) -- for a racer or a cop only: a traffic
record (the last `[0x6fd528]` of the race's records) keeps the traffic path,
since its ids, 50 to 66, are places that hold a car too, and traffic came up
as player cars (a Zonda) before. Its name in the race summary was blank for the same
reason: `sub_439250` answers a number from 50 to 0x1f3 with a traffic body's
blank text; it takes the record's name where a car is loaded there
(`tools/apply_car_name.py`). The whole fix means letting `sub_439a50` answer by id — the record's own
id byte at `+0x31c` — instead of by place, so a place and an id stop meaning
the same number, and that is the next piece of work here.

### The Carrera GT (`pcgt`)

An added car, its body converted from a mesh Leo supplied (`Porsche Carrera GT (980).zip`, 48 OBJ parts;
no licence file in the zip, so neither it nor what is made of it goes into git before that is settled).
The folder is a clone of `911t` with its own ID (108), text, `carp.txt` and sound preset. The near model has
6998 triangles; the medium, small and tiny ones are made from the same mesh and share its 2048 sheet. The
car's right half is reduced and mirrored; the badge is a separate plate. The model name on the tail is left out.
Dark floors lie behind the deck grilles and the rear vent, a band behind each wheel arch and a disc on each
wheel's inner side, and all but the lamps are drawn on both sides (flag 4): with back faces culled the road showed
through. `scripts/holes.py` finds such holes. The converter and the files installed are in
`build/car-backups/pcgt-hd-v2`; `pcgt-hd` has the first version and `add_pcgt.py`.

**A car's lamps** are named points in the header of its `car.fce`, and `sub_4b8740` draws their glow and the head
lamps' light on the road: how many points (not pairs) at `0x34`, the points at `0x38`, 12 bytes each, and a name
each at `0xa04`, 64 bytes. `HFLO` and `HFRE` are the head lamps, `TRLN` and `TRRN` the tail lamps; a fifth letter
`N` leaves out the light on the road. A lamp without a name is never drawn: the `pcgt`'s first header had none, and
counted pairs. `blank_header` (`tools/car_model.py`) now takes a name and a point for each lamp.

### The Mustang Mach-2 (`mac2`)

An added car of our own: an imaginary hot rod on the Mustang Mach 1, ID 110, from Leo's pictures in `new_mustang/`.
`tools/make_mac2.py` makes all of it from code, on the Eleanor's (`gt5e`) measured sections (1.12 times as wide, 0.92 as
high); `tools/make_mac2_skin.py` draws the 2048 picture and holds the outlines of the details, in metres:

    python3 tools/make_mac2.py OUT [--badge emblem.png]        # car.fce, car00.tga (512), car00-hd.png, exhausts.json; needs bpy

- The skins are functions of two coordinates (`side`, `top`, `roof`, `pillar`, `nose`, `tail`), triangulated by `patch`,
  which cuts outlines in them and pushes them in or out (`Cut`): grille, lamps, vents, tail panel, hood opening.
- The charts are plain views (flank, top, nose, tail), a half each; `contact` works out their soft shade with rays.
- `cut` takes 22 cm out of the hood: the tables are of the longer first version. `MID` centres the car on its length.
- `under` is the floor, round the wheel wells, with the exhaust, sump, gearbox and rear axle: without it the car was
  hollow from below.
- 10,524 triangles, near model only, as the Eleanor has. An FCE wants 0x84 bytes a triangle behind its header; `pack` pads it.
- The archive is a clone of the Eleanor's with its entries at their exact sizes: `replace_archive_entry` leaves a smaller
  file in the old one's slot, and then the picture in the archive is not the loose one the HD texture is matched by.
- Performance ("Blower"): 1,000 hp, 1,200 Nm, 1,600 kg, 3.20 s to 100 km/h, 380 km/h, class A, sub-class AAA, six gears. The
  first three gears' efficiencies stand in for wheelspin; at first the high gears had 0.66 to 0.70 as well, a third of
  the power gone, and it pulled less than the Eleanor from 250 km/h (2026-12-24). Fifth's redline was at 332 km/h too:
  check that the top gear reaches the top speed. At 342 km/h with six gears it still had only 1.9 m/s2 left at 300, by
  the game's own drag ("The player's pull and drag"); now 3.8. Sound: preset `mac2`, a loud blower.
- Seven tips in its `exhausts.json`: the four pipes, and the blower's three intakes with an `aim` up and ahead, which
  spit the same flames on a gear change, a downshift, the overrun and the nitro.
- `--badge emblem.png` puts the emblem Leo gave on the tail's cap (`badge`): the snake stands 5.5 mm off it and the word
  8.5, both cut out of the picture, with polished sides. The picture is `build/car-backups/mac2-hd/emblem.png`, not in
  git; without it the cap is plain.
- No stripe and no other lettering yet, and no horse badge.

The installed files are kept in `build/car-backups/mac2-hd`. Not in git: the game's data.

### Engine sounds

`tools/engine_sound.py` makes a car's engine sound from sliders and puts it in
the game; no recordings. With no arguments it serves an editor on this machine
and opens the browser: pick a car, start the engine, move the sliders, *Save
preset* and *Install in game*. From the command line:

    python3 tools/engine_sound.py list                   # each car, its engine, what its bank holds
    python3 tools/engine_sound.py install fogt zonf      # or --added: every car but the game's own
    python3 tools/engine_sound.py restore fogt
    python3 tools/engine_sound.py render fogt --out DIR  # WAVs: five speeds, on and off the throttle

`tools/engine_sounds/presets.json` has a family of settings per kind of engine
and one line a car on top of it. The game's own cars have presets too but are
not touched without `--stock`. The first install keeps the car's banks in
`gamedata/carsounds_original/<car>/`, which `game_assets.sh pack` packs with
the rest of `gamedata/`. `import_car.py --remove` takes that folder and the
car's preset out with the car, and puts both in its zip.

**What the game plays.** `car.bnk`, in the car's `car.viv`: patch 0 the engine
on the throttle and 1 off it (loops), 2 a gear change, 3 the horn, which the
tool keeps. A car without patch 1 falls silent as the throttle closes -- 24 of
the added cars were like that. `sub_4117a0` and `sub_417390` play both loops
all the time: the smoothed throttle (`[car+0x508]`) crossfades them through the
table at `0x552a38`, and the revs bend both (`sub_4e97e4`) by

    p     = revs * 127 / (redline + 2000), 0 to 100      (+1000 for an automatic)
    pitch = 2 ^ (((60 - root) + (p - 64) * range / 64) / 12)

`root` and `range` being the patch's tags 7 and 10 (`sub_502cb0`). So a bank has
one loop a state, not one a speed band. The tool fits root, range and the revs
the loop is made at to the engine's real pitch, between the two gearboxes:
within about 3 semitones from a third of the redline up. An idle still sounds
about an octave high; the retail cars are the same (the Diablo SV's pitch goes
3.4 to 1 from idle to redline, its revs 7.1 to 1). A loop per speed band would need the port to play the
engine itself (`native_mixer.cpp`); `render` writes the loops for one, each
with its revs in `states.json`.

**The gear change in every view.** The game plays patch 2 only in the cockpit:
`sub_416d90` stops unless the view's mode (`sub_423b00`) is 1. `shiftSound`
(`src/nfs3hp/native_shift_sound.cpp`, `tools/apply_shift_sound.py`) lets it on
in the other views for the player's own car, at the volume steps and the fade
by distance that `sub_417390` gives the engine. Not in split screen.
`NFS_SHIFT_SOUND` (1; `0`/`off` for the cockpit only).

**The rev on the car list.** A car picked on a car screen's list (a click or
Enter on its row, the car it already was included; the arrows and a letter too)
revs once (`src/nfs3hp/native_car_rev.cpp`): one blip of the throttle through
patches 0 and 1 of its own `car.bnk`, bent and crossfaded as above, from idle
to near the redline and back in 2.3 s. It is made as the car is picked and
added by `native_mixer.cpp`; each car's is brought to the same peak, under the
Audio screen's Engine volume. `dropListChosen` (`tools/apply_droplist.py`)
tells of the row picked. `NFS_CAR_REV` (1, up to 2; `0`/`off` for none).

An opponent's bend is 10 lower, and it has one loop (`ocar.bnk`, or
`ocard.bnk` for 3D sound); `scar.bnk` is the split-screen bank. All four are
written.

### Porting a track from High Stakes

Need For Speed: High Stakes (NFS4) is this game's engine a version on, and its
`data/TRACKS` folders hold the same tracks. `tools/port_track.py` turns one
into a track folder of `gamedata/tracks`:

    python3 tools/port_track.py --list
    python3 tools/port_track.py HOMETOWN --slot 0 --out /tmp/try --dry-run
    python3 tools/port_track.py AQUATICA --slot 6 --force

and undone with, no copying of folders either way:

    python3 tools/port_track.py --status          # each slot against the snapshot
    python3 tools/port_track.py --reset Aquatica   # or --reset 6, trk006, or all
    python3 tools/port_track.py --reset --dry-run

The first write into `gamedata/tracks` takes `gamedata/tracks-default.tar.gz`,
the tracks as they shipped, and `--reset` puts every file of every slot back
from it byte for byte and takes away any track that is not the game's (slot 9
onward). `--snapshot` takes it by hand, `--force` replacing it.

Nine of its nineteen tracks are this game's own: the slot a track belongs in is
the art name at `0x559620` — home, redr, atla, rock, coun, lost, aqua, summ,
empi — so `trk000` is Hometown, `trk005` Lost Canyons and `trk006` Aquatica,
and each of the nine has exactly the same number of road vectors in the two
games (`simhts.dat` holds one four-byte entry each, which is how the tool pairs
them). `--slot` with `--force` puts High Stakes' version in that slot and the
menus find it as before. The other ten — Coastal, Snowy, Hills, Park, France,
Germany, UK, GT1, GT2, GT3 — go in a slot past the ninth, which the game never
asks for: its location menu lists nine, and its per-track art, place names and
place counts are the nine-entry tables at `0x559620`, `0x5596d4` and
`0x5597f4` (the three are `dword[track * 4]` lookups, and slots 9 to 13 are
empty in them — room, but nothing lists a track there yet).

What is the same format and is copied: the road's objects (`TR00.CAN` …
`TR05.CAN` → `tr0000.can` …, byte for byte), the heights (`HEIGHTS.SIM` →
`simhts.dat`), the road's textures (`TR0.QFS` → `tr000.qfs` and its three
siblings, one FSH container for this game's four), the sky (`SKY.QFS` →
`sky.fsh`). `TR.INI`, `TRN.INI`, `TRW.INI` and `TRNW.INI` are this game's four
`.hrz` files under other names — the same horizon, clouds, fog regions, weather
and ambient light, key by key — and are translated, in the order this game's
own `3tr00.hrz` writes them. Hometown's comes out with the same horizon values
as the file this game ships (its fog regions are High Stakes' own, and more of
them: nine to this game's two).

The file's first two words matter: every track this game ships opens `0x0135`
then `0xbeef`, every High Stakes one `0x0058` then `0xbeef`, and with High
Stakes' word kept the game loads nothing at all — the race comes up with no
blocks (`[VIEW] 1 blocks`), empty at the default fog, and drops back to the
menu. A ported file therefore carries `0x0135` whatever its High Stakes source
said (2026-11-18).

**The two worlds are a scale apart.** High Stakes' version of a shared track is
this game's divided by 1.3 — the same road vectors in the same order, the same
block centres, every coordinate and every ground height 1/1.3 of this game's
(High Stakes' `HEIGHTS.SIM` × 1.3 is this game's `simhts.dat` digit for digit;
its block centres × 1.3 are the retail ones to within the integer rounding of
High Stakes' own). Everything converted is scaled back up by that, without
which a ported track sits 23% small under this game's cars.

`TR.FRD` is the same data laid out differently and is converted. High Stakes
writes a list of road vectors, then every block's header, then every block's
data; this game interleaves each block's header with its data
(`native_loading.cpp`, `sub_419c20`). The header is the same fields in another
order plus a few (the eleven chunks' polygon counts, the block's min/max
corners); a polygon is 13 bytes there to 14 here; and a polygon carries its own
road vector instead of an index into its block's, so the tool collects a
block's vectors, deduplicated, and writes the indices. High Stakes' four
polygon chunks past the seven a block holds here — its extra scenery ones — and
its special objects (the ones a car drives into) have no counterpart and are
dropped. Each conversion is read back with this game's own layout and checked
for polygon vertices and road-vector indices in range, and for the whole file
fitting the arena the game reads a track into (`0x310000` bytes: the retail
tracks take 34 to 65% of it), before it is written.

**Three things had to be true of a ported file, each found by a crash
(2026-11-18).** The sky: High Stakes' `SKY.QFS` stops the whole track's setup
before the road is read — this game's horizon loader (`sub_478340`, on the way
to `sub_41d960`) sets the loading screens' flag `[0x55e88c]`, the road is
skipped, and the race starts on an empty track and faults on the way back to
the menu. So `sky.fsh` stays the game's own unless `--sky` asks otherwise, and
a port puts it back if an earlier one left High Stakes' there. The arena: it is
3 211 264 bytes and the loader never gives any of it back, so past its end an
allocation returns 0 and the read that follows copies into address 0 — the
track loads a stub and the race dies later. High Stakes carries about ten times
this game's road polygons (Park's *medium* set is 800 a block against Rocky
Pass's 107), so `fit_arena` sheds detail until the file fits 85% of it: the
levels this game's own tracks never use (1, 3, 5 and 7 to 10), then the high
road set (4), then the coarsest (0), then the lanes (6), then the scenery, and
it refuses a track that still does not fit. Park lands at 85%. The objects: the
loader reads each one as three words, twelve more, then the *length* of a block
of extra bytes and that block (an animated object's keyframes), then its
vertices, colours and polygons — so a keyframe block written inline makes one
object read as 196608 vertices. `loader_reads()` walks a ported file in exactly
that order and refuses a file the game would not read whole; it reads all nine
retail files to their last byte, which is what makes it trustworthy.

    python3 tools/port_track.py --self-test

runs both halves of that in memory — this game's nine tracks written back as
they came, every High Stakes track converted and read back — and names what
failed, writing nothing.

**What is missing is collision.** High Stakes' tracks ship no `.col`; this game
loads one (and a `.ccm`) beside the road. `--borrow N` takes both (and
`speedsf.bin`/`speedsr.bin`, whose High Stakes layout differs) from the
snapshot — the game's own files, not whatever the slot holds now — which for
the nine shared tracks is right by construction: at the 1.3
scale their road vectors agree to within the quantisation of the `.col`'s own
fixed-point coordinates (100% of them within 1%), so the retail collision fits
the ported road. The borrow is the default for those.

For the ten tracks this game never had it can be **generated**: `trNN.col` is
`COLL` version 11 — a texture table (8 bytes a texture id), a struct3D of
collidable meshes, one or two object tables, and then a road-vector table of
36-byte records, one per slice — 959 of them for Hometown, the same count and
order as High Stakes' own road vectors, at 1.3× their coordinates. So the road
half of it is a re-encoding of data the converter already reads:

- `refPt` is 16.16 fixed (High Stakes' floats × 1.3, × 65536),
- `normal`, `forward` and `right` are four signed bytes each, three of them the
  vector × 128, the fourth unused (this game's own files have junk in it),
- `leftWall`/`rightWall` are 16.16 too, but not High Stakes' walls × a factor:
  measured over the nine shared tracks this game's is High Stakes' plus about
  3.4 (± 0.7), so a generated track's walls want calibrating against the road's
  own width rather than a constant,
- the texture table names a texture id (the same numbers the road's polygons
  carry) and the surface behind it, so it needs the same High Stakes-to-this
  game's texture numbering the polygons do,
- the struct3D meshes are the collidable scenery, which High Stakes' objects
  could be built from — they are in its FRD, already read here.

`OBJECT_KINDS` differ between the two games too: Hometown's first block asks
for object kind 7 in High Stakes and 9 here, though the `.can` catalogues are
byte for byte the same file, so a ported track's roadside objects may come out
as the wrong ones.

**What has been seen.** Aquatica was driven in this game's engine by hand
(2026-11-18, at the 0x0135 header), so a shared track ported this way is a
track one can race on: its road, its heights, its textures, its horizon. A race
can also be driven without hands, from the port's own touch script — which is
how the three crashes above were found and cleared:

    SDL_VIDEODRIVER=offscreen NFS_SKIP_MOVIES=1 \
    NFS_TOUCH_SCRIPT="8000@key:Return;11000@key:Return;15000@350,448" \
    ./build/nfs3hp ./build/game

(the intro film skipped, One Player, then a tap on the setup screen's RACE
button — `NFS_TOUCH_SCRIPT` takes `<ms>@key:Name` and `<ms>@x,y` in the
640x480 screen's own coordinates, and a `[TRACK] track N: …` line per step of
the load says where it is).

Park gets further than any other High Stakes-only track: its own 118 blocks
load and the setup completes at 85% of the arena, and the race then faults in
the collision code, because the `.col` in its slot is Rocky Pass's. Until a
`.col` can be generated (below), only the nine shared tracks are drivable.

### Tracks past the nine: imported add-on tracks

An NFS3 add-on track is made to replace one of the game's nine: its files carry
that slot's number (`tr00.frd` for Hometown, `tr07.frd` for The Summit) and its
readme says to put them over `gamedata/tracks/trk00N`. `tools/import_track.py`
puts each one in a folder of its own instead, and the game's nine are not
touched:

    python3 tools/import_track.py                 # every .zip in import/tracks
    python3 tools/import_track.py X.zip --name "Some Track" [--base 7]
    python3 tools/import_track.py --list
    python3 tools/import_track.py --remove trk009

The folders are `trk009` on (at most 32), each with a `track.ini` (`name`,
`base` -- the slot the add-on was made for, from its `trNN.frd` -- `source`, and
`road`, the FRD's SHA-1, so an archive already imported is skipped). The files
are flattened out of the archive's folders, in lower case, readmes left out;
nothing is borrowed from the base, so a file the add-on lacks is missing for the
game as it was with the readme's install (no `speedsf.bin`: the opponents aim
for 64 m/s; no `trNN.ccm`: `sub_41e180` goes on without it). The road is read
the way the loader reads it and checked against the track arena
(`port_track.py`'s `loader_reads` and `arena`) before anything is written. No
add-on track is in the game now: the first three were removed on 2026-12-27, so
`trk009` to `trk011` are free, and the added tracks are Raceway #1 to #5
(`trk012` to `trk016`). A gap in the numbers does no harm.

**Raced as its base** (`native_track_imports.cpp`). `[0x6fd4ac]` indexes
nine-entry tables all over the game -- art, places, the cops' regions, music,
records -- so it is never set past 8. An imported track is raced with
`[0x6fd4ac]` its base, and every file the game opens from the base's folder
(`gamedata\tracks\TRK00N\...`) is opened from the imported folder instead
(`win32::File::setReadSubstitute`, through `menu_data.cpp`'s), as is the
loading slide `fedata\art\slides\T<base>_NN.qfs` when the folder has one.
That holds from the menus' leaving for a race (`menuLoop`'s race actions,
`tracks::intoRace`) until the menus start again (`tracks::backInMenus`), and
only for a single race, Hot Pursuit included, on this machine: not a
tournament or knockout, which choose their own tracks, nor a network race. The
port's own reads of a track's files go the same way (`rainsOn` through
`tracks::raceFolder`). Its records are its own: `fedata\stats\records.dat`
is read and written (`File::setWriteSubstitute`, new) as the folder's
`records.dat`, made as the game makes a missing one (0x4197c bytes, version
0x10) before the race -- the game's loader reads what it is handed without
asking whether the open worked.

**The list.** The menus' list "tracks" (entry 0x5563fc of the table at
0x5563e8: Location's droplist, the main screen's Location cascade, Track Info)
gets a block of the game's heap for its lines, its shown flags and its choice
(`tracks::installTrackList`, from `loadMenus` beside the paint list): the nine
copied from 0x55636e/0x556382 every frame (a won track turns on there,
`sub_442b60`), then the imported ones, text numbers 0x920 on (`specialText`
answers them with their names; 0x940 is the far cars'), shown as their base
is. "rectrk", the records screen's list, keeps the game's arrays. The choice
and `[0x6fd4ac]` are kept in step each frame of the menus and before each
screen (`tracks::syncTrackChoice`): a choice made on a list goes into
`[0x6fd4ac]` (an imported track's base), and a track the game sets itself
(a series, the saved settings) shows on the list. The imported track chosen is
remembered as `NFS_IMPORTED_TRACK` (its folder) in `nfs3hp.ini`, and chosen
again when `[0x6fd4ac]` is its base. Track Info shows the base's picture but no
map places and no spoken description for an imported track. What else is the
base's: the track's name in the race and its results, the difficulty label, the
the leaves/dust and colour grade, the weather's kind
(from the imported `3trNNw.hrz`). A saved replay of a race on one plays on
whatever the list holds when it is loaded.

`NFS_AUTORACE_TRACK` takes an imported track's name or folder
(`"Raceway #2"`, `trk013`, `13`). `port_track.py --reset` leaves folders with a
`track.ini` alone and `port_track.py` will not write into one.

**The added tracks' maps.** The 3D map on Location is a model, `go0N.fce` with
its picture `go0N00.tga` in `fedata/art/track/trkgo.viv`: a ribbon of road over
a floor whose picture has the ribbon's shadow painted in. The game loads it by
the track's number (`sub_468670` sees that another is wanted, `sub_467c40`
begins the loading), so an added track showed its base's. It now has a number
of its own there (`trackMapNumber`, `loadingTrackMap` in
`native_track_imports.cpp`; `tools/apply_added_track_map.py`) and a map made
from its files as it is loaded (`native_track_map.cpp`): the road from the
`.col`'s nodes (block 15; a map is the world turned half round), 24 to 640
pieces, smoothed, heights 1.5 times the ground's scale but at most 0.55 of the
model; yellow where the road passes over itself or over a `bridge` object of
`props.txt`; an orange arch where the ceiling is lower than 9 m (`simhts.dat`, a
tunnel) or `buildings.txt` says `covered`; light blue blocks for buildings; a
chequered banner over the finish line. Buildings are the boxes of `ground.txt`
and the things of `props.txt` that break, when of a house's size, and the
`building` lines of `buildings.txt`; drawn larger than they are, moved off the
road, and where there is no room for all, some of them. `buildings.txt` is for
tracks whose other files do not say: `tools/build_track.py` writes Raceway #1's,
`tools/map_buildings.py` an imported track's (run it after importing one; its
`WALLS` lists each track's pictures of walls). The
floor's picture is the game's, freed of the old shadows (each pixel the second
lightest of six maps laid out alike), with the new road's shadow. The result is
`trackmap-trk0NN.viv` in the port's cache folder, read in place of `trkgo.viv`,
and made again in every run and when the `.col`, `simhts.dat` or one of these
text files changes: nothing to do after a track's rebuild. The second road of a split is
not on it (it is not in the nodes). `[MAP]` lines in the log say what was made;
without the files it needs, the base's map is shown. The game's nine tracks
read `trkgo.viv` as before.

### Making a track

A new track is a drawing turned into one JSON file; `tools/build_canyon_track.py` does the rest.
`tools/tracks/raceway_2.json` is the example, and each of its lists has a `_name` line that
says what goes in it. Needs: Python with `numpy` and `Pillow`, a C compiler (`cc`), the base
track's own files in `gamedata/tracks/`.

1. **Trace the drawing.** `path` is the road's middle in the picture's pixels (y down), the
   first point the start line, driven in the order given; 60 to 90 points, closer in bends.
   Give a third number, the height in metres, where it matters (start, feet of climbs,
   peaks); the rest is joined smoothly. `length_m` sets the scale (Rocky Pass is 8.9 km),
   `road.least_radius` opens bends that are too tight, `blocks` is the length over 48 m.
2. **Say what stands beside it.** `stretches`, a side at a time, from a path point to a path
   point (each end goes to the *nearest* one, so use the points themselves): `cliff`, `grey`,
   `slope`, `bank`, `ledge` (a drop), `meadow`, `lake`, `village`, `verge` (26 m of open snow
   outside a bend). `cover` a tunnel or a gallery. A later stretch goes over an earlier one.
   Then `jumps`, `snowed_in`, `lakes`, `village`.
3. **Build and look at the map.**

       python3 tools/build_canyon_track.py tools/tracks/NAME.json --slot trk0NN --preview /tmp/map.png

   4 to 5 minutes, most of it looking at what can be seen from where. `--out DIR
   --no-texturepack` tries a thing without touching the game. The map has the kinds in colour,
   the driven ground's edge in red, tunnels orange, jump lips in rings, slice numbers.
4. **Read what it says.** Popping (the `[LOOK]` lines): under 0.2% of the view at worst. The
   lap's length, least radius and steepest climb (the game's own tracks go to 32%). Track
   memory: it stops over 98.5%. Texture blocks: 2047 at most. Things to hit: 500 at most.
5. **Look from above**: `tools/height_map.cpp` (below) draws the relief and its height lines.
6. **Drive it.** It is in the Location list at the next start; a new *kind* of thing in
   `ground.txt` needs nothing more, new C++ needs a build. To try one spot over and over:

       NFS_AUTORACE=1 NFS_AUTORACE_TRACK=trk0NN NFS_GROUND_TEST="node across x z speed;..." ./nfs3hp ...

   puts the player's car that many metres to the right of the node, towards world (x, z), every
   3 s of the race from its 9th, each place in turn, and logs where it is, its speed and what
   it touches (`[GROUND]`); `NFS_WALL_TRACE=1` logs each wall it meets. A slide along a wall
   should lose no speed at once and the car's height should follow the road's.
7. **Make its loading screen**, last, and again whenever the track is built again:

       python3 tools/make_loading_screen.py trk0NN

   Half a minute; `--all` does every added track. See "Loading screens of the added tracks", below.

**A track in another landscape** (how Raceway #3 was made). Subclass, do not copy:
`tools/build_desert_track.py` has its own `Road`, `Land` and `Canyon`, and keeps the looking, the
memory check and the writers.

- *Pictures*: a `make_*_textures.py` with one function a picture, from CC0 photographs (Poly Haven),
  each with a size in metres and wrapping round. Write them out and look at them before a build.
- *Trees and other models*: `tools/model_mesh.py`, `make_pines.py`, `make_arch_bridge.py` make a
  `.mesh` and its picture; the track holds a card, and a line in `assets/trees/models.txt` puts the
  model there. A thing that repeats along the road is `row ... set`.
- *A jump*: the columns between two slices go down to the canyon's floor, the `.col`'s nodes stay at
  the lips' height, and `pit` in `ground.txt` has the speed for the opponents. Keep it straight and
  level for 170 m each side, and test it at speeds just under and over the one that clears it.
- *A split*: both roads in the same slices, the nodes' split mask, and `island` for the rock between.
- *A stream*: a dip of the road, a level sheet with a picture the renderer knows as a stream, `stream`.
- *One surface into another*: never one picture next to the other. Several steps, each with all that
  the last one showed and a little more (Raceway #1's cobbles: `tools/make_cobble_steps.py`).
- *Haze*: the fog line of the `.hrz` files (`set_haze`); each weather and the night has its own file.
- *Test a slide*: `NFS_GROUND_TEST`'s optional sixth number turns the nose from the way the car goes;
  `NFS_GROUND_TEST_SECONDS` is the time between places, `NFS_JUMP_TRACE=1` logs the flights. It
  needs a `lake`, `pit` or `stream` line in the track's `ground.txt`. Then run whole races
  (`NFS_AUTORACE=1`) in a slow and a fast class: every opponent must finish.

**What goes wrong, and why** (each cost a build of Raceway #2):

- *A bank that rises slowly is a ramp, a wall nobody sees is a polygon.* The game's walls are
  not the `.col`'s: see `ground.txt`, next. Level ground ends at something that stands up
  (1.5 m in a metre or steeper), and never moves by more than 1.5 m a slice.
- *Something seen from 500 m off pops.* Raise a ridge or bend the road; do not list more blocks.
- *The race stops as it loads*: the track's memory. Fewer boulders and trees first.
- *A picture stretched*: a texture block for each picture with each set of corners; keep u and
  v to eighths.
- *A thing floats*: put it on the lowest ground under its whole foot (`ground_at`).
- *"Too many texture blocks"*: each picture times each set of corners counts, mirrored and turned
  round too. Fewer sizes for the rock's quads first (`SPANS`, `faces`), then fewer steps.
- *Cars stop at a lip or in an opening*: scenery polygons that stand up are walls (`groundKeeps`).
- *The sky goes black at some nodes*: the game has the base track's node numbers built in.
- *A picture changed but the track did not*: the pack knows pictures by their hash; build again.
- Every texture is the base track's own, a CC0 photograph's or made here; note where it is from.

### Loading screens of the added tracks

`tools/make_loading_screen.py` makes `tB_00.qfs` (B the base) in the track's folder: the view from
behind the start line, over it the height map with nothing but the land beside the road and the road
itself -- see-through elsewhere, no heights, no node numbers -- in the frame of the game's own
screens, with the name from `track.ini`. 640 x 480, 16 bits, as theirs.

- *The view* is the game's own: an automatic race by day with no window, the camera put at
  `NFS_VIEW_FROM="x y z tx ty tz"` (`cameraToView`; no car is drawn then), and the 40th race frame
  kept before its HUD (`NFS_WORLD_DUMP=<folder>`, half size, `drawPending`). So the game must be built;
  `--game` and `--gamedir` choose another build than `build/`.
- *Where from*: 14 m behind node 0, in the middle, 2.2 m up. `--back`, `--side`, `--up` try another
  place; one to keep goes in the tool's `VIEWS`, by the track's name (for a track whose node 0 is
  not in the road's middle, or whose line is elsewhere).
- *Its look*: tinted blue and darker towards its edges (`BLUE`, `HUE`, `VIGNETTE`); the map over it is not.
- *The map* is `tools/height_map.cpp --clear`, the land's edges faded (`FADE`), the road whole.
  The land is the `.frd`'s and, with `--props`, the lands that stand in `props.txt` as models (Raceway
  #3's valleys, all of #5's hills), up to `WITHIN` (200 m) from the road. Bridges are yellow decks,
  tunnels a grey roof with the road dashed under it (`draw_marks`), found by the menu map's rules
  (`bridges_tunnels`). A bridge that is no `bridge` object and crosses no road (Raceway #5's) is not found.
- `--preview DIR` keeps a `.png`; `--out DIR` leaves the tracks alone. A screen that an imported
  track brought is kept unless `--force`; those made here end in a mark.

The game shows the *car's* picture while it loads (`fedata/art/slides/NN_NN.qfs`), and the track's only
for a car that has none. On an added track with a screen in its folder that screen is shown whatever
the car (`substitute` in `native_track_imports.cpp`); the nine are as they were.

### ground.txt: what the game's files cannot say

A track's folder may have a `ground.txt` (`src/nfs3hp/native_ground.cpp`; the builder writes
it, by hand it is one line a thing). A track without one is as it was.

| Line | What it does |
|---|---|
| `walls surface` | The walls are the edges of the ground whose surface is 14 or 0, and nothing else. |
| `node <n> <x>` | The n-th node's x as made: a mirrored race has it negated. |
| `lake <level> <x> <z> ...` | Open water: its height and its shore. |
| `box <x y z> <ax az> <bx bz> <half a> <half b> <high>` | Stops a car as a box: a house, a tower's foot. |
| `case <the same ten numbers>` | A box in the road's own way (Raceway #5's warehouse): it stops a car too, and the opponents steer round it. |
| `smash <object> board` (or `sign`) | The sign with this global number breaks to pieces. |
| `island <x> <z> ...` | The rock between two roads of a split: a closed line, its walls. |
| `pit <level> <a> <b> <half> <deep> <speed>` | A canyon jumped from node a to node b, either way: the lips' height, how far to each side, how deep, and the speed an opponent is given for it, m/s. |
| `leap <level> <x0> <z0> <x1> <z1> <half> <deep> <speed> <rise> <node> <node>` | A pit away from the road's nodes (Raceway #5's bridge): its lips' places, how steep the ramps are, and the nodes a car that fell is put back at, by its way. The opponents do not know of it. |
| `stream <level> <x> <z> ...` | Shallow water over the road: slippery. |

**Walls.** `sub_4304b0` takes each corner of a car, finds the polygon under it, and
`sub_430350` calls that a wall when its surface is 14 or 0, or *when any corner of it is higher
than the car's corner less 0.6 m*. On ground that climbs, that makes a wall across the way of
one polygon and not of the next. `groundWall`, at its top, asks the surface alone. (A tunnel's
ceiling lies over its road and was sometimes the polygon found: a lid 2.5 m over the car is no
wall.) The way out of a wall was wrong too. The game takes the edge of the polygon the car's
*middle* is over, if nothing past it can be driven on; with a strip narrower than half a car
between, no edge counts, and it pushes from the corner to the car's middle: backwards. A car
sliding along was stopped and spun. `groundEdge` gives `wallContact` the line through the
nodes' wall distances (the `.col`'s), which the builder puts where the driven ground ends.
And, on every track: `wallContact` took the road under a car that lands on a slope for a slice's
step, and threw it sideways. A normal that is mostly up is the ground's now (`kUnderCar`).

**Into a lake** (`lakeStep`; `NFS_LAKES`). A car whose middle is under the level inside the
shore throws up a splash (`throwSplash`, `splashSound`), loses its speed to the water, settles
at 1.1 m/s, and after 2.6 s is put back on the road by the game's own reset (`sub_429100`).
The camera is kept 2.6 m over the water meanwhile (`lakeCamera`): nearer, and the near plane
cuts the water away.

**A jump that fails** (`pitStep`). A car whose underside is under the lips' level when its nose
meets the far face hits the rock: thrown back at a fifth of its speed, it falls, and 2 s later
stands on the road 235 m before the jump, facing the way it came. Between the faces it is held
off both of them, as the ground there is all but upright and would lift it out. For the same reason
a car's flight is the port's own from 4 m before the first lip to 4 m past the other: the speed it
came with, up as steep as the ramp's last slice, and gravity; else the wheels' springs took hold of
the canyon's wall beside the lip and cost it a third of its speed. The scenery makes no walls there
(`groundKeeps`). The chase camera stays where it was from the car over the drop (`pitCamera`; the
game's keeps its height over the ground below, and dived), and after a fall watches from the lip.
`NFS_JUMP_TRACE=1` logs each tick of a flight. On the run up
every car but the player's is helped to `speed` (7 m/s2, from up to 120 m before the lip);
the opponents' driving wants it as well (`groundJumpSpeed` in `computeTargetSpeed`), and
`speedsf.bin`/`speedsr.bin` have it.

**A stream over the road** (`streamSlide`, `native_surface.cpp`): the slipperiest ground there
is. What the tyres and the engine did to a car's velocity and its turning since the last tick is
let through at a tenth (the others' cars: 0.45, their driving does not know of it), and the grip
is back 0.8 s after the water. `streamStep` throws the water up:
low sheets of drops off both lines of tyres (`throwWash`). It also keeps the ways cars went through (`wakeStep`,
eight straight stretches at most, 3 s each), which the water's shader draws (`u_wakes`): the water cut open
along each line of tyres, two foaming edges running apart, and ripples going out to both sides, from
nothing but the distance to a stretch and the seconds since the car was there. No picture, no pass, no
mesh; a pixel outside `u_wakeBox` does none of it.

**Signs that break** (`smashSign`, `native_objects.cpp`). At 4 m/s or more a sign's model is
drawn with no polygons and flat pieces fly from where it was (`throwShards`, the particle
`Shard`); it stands again after `NFS_KNOCK_RESPAWN` seconds (10), once no car is near.

### Raceway #2: a canyon that hides its own distance

`tools/build_canyon_track.py` builds `trk013` from `tools/tracks/raceway_2.json`, a
route drawn as points (a doodle's pixels, some with a height) and stretches (`cliff`,
`grey`, `slope`, `bank`, `ledge`, `meadow`, `lake`, `village`, `verge` a side, a later stretch over an
earlier one; `cover` a `tunnel` or a `gallery`), `lakes` and a `village`:

    python3 tools/build_canyon_track.py tools/tracks/raceway_2.json --slot trk013 --preview /tmp/map.png

9.9 km (Rocky Pass is 8.9), 206 blocks, 10 to 280 m high (the first peak, after the hairpins,
is 261), 8 hairpins. Its numbers are in
the tool's `Tuning`. The base is The Summit (7), whose pictures are Rocky Pass's under
snow: its `tr070.qfs` is copied texel for texel, so the texture pack, the 3D trees and
rails and the horizon know them by their hash. The rock, the ice, snow's edges and the
road under snow are the port's own (below).

**Why Raceway #1 pops, and the game's tracks do not.** `sub_41cdc0` drops a block whole
once its *centre* is past the view's far distance (500 m at Full). `build_track.py` lists
every block within 560 m, a median of 45, the furthest about 1000 m off, over land that
ends 56 m from the road: whatever stands at 500 m does so in plain view. The game's nine
list a median of 13 to 21 blocks, 330 to 420 m of them, and the land hides the rest. So
here:

- Each side of each slice runs out to a ridge. Where two legs of the road lie near each
  other both sides climb to one ridge half way between, 8.5 m over the higher road.
- What a block sees is looked at, not guessed: the land is drawn (a small depth buffer in
  C, compiled as the tool runs: it needs `cc`) from two eyes every other slice, all round,
  with every block in it; a block's list is what showed within `sight` (462 m). Land 462
  to 552 m off that still shows has the ridges before it raised, and it is looked at again.
- The strip's quads have one face, so a ridge's back is not drawn: it hides what is past
  it in the looking, and a block that shows more back than face is not listed (its trees
  would hang in the sky).
- The result: 15.3 blocks a list, 24 at most; from one block's list to the next's, land that
  comes or goes is 0.17% of the view all round at worst (across a lake; 0.1% or less but in
  three places).

**A polygon's flags are its thirteenth byte** (`+0xc`; 0x10 both faces: `sub_41ae90`,
`sub_41b640`). `build_track.py` packs `<4HHBBH`, which puts 0x10 at `+0xb`, where nothing
reads it: Raceway #1's cards, houses and fences are drawn from one side only and come and
go as they are passed. `polygon()` here packs `<4HHHBB`.

**Its own pictures** (`tools/make_canyon_textures.py`, 30 of them, 512 to 2048 in the
pack; `python3 tools/make_canyon_textures.py DIR` writes them out to look at). From Poly
Haven's CC0 `marble_cliff_*` photographs: two rocks (snow on what their height maps say
faces up) and the ice (hanging columns over veins, bent by broad noise). A rock or ice
picture is 12 m each way and runs on unbroken along a cliff (two slices) and up it (each
corner's v is how far up the face it is, in eighths: finer runs past the 2047 texture
blocks an 11-bit number can name).

- **Borders** are cut-out quads a hand's breadth off the land (`dress`, drawn with the
  rails, level 5): ice over rock with ragged ends, one rock over the other, drifts at a
  cliff's foot, snow over its top and its ends. Falls stand 0.3 to 0.9 m out of the rock and
  sink into it at their ends. A start has its own picture: the end's turned round showed
  as a mirror.
- **Snow on the road** is 0 to 5 deep on each half (`Tuning.snow_from` by height, noise,
  `snowed_in` in the JSON; 4 all but the wheels' ruts, 5 all of it), a step at a time every
  two slices, a picture for each depth and each step (`road_ab`). From 4 on the ground is
  snow (surface 15: its grip, spray and frost), and lines under snow are left out.
- **Jumps** (`jumps`): a ramp 54 m long to a lip, the landing sloping away under it.
  `simhts.dat`'s ceiling is 65 in the open (10 holds a car down). At 165 km/h one is
  0.9 s of air. What a car sees from the air is looked at too.

A tunnel starts and ends at a block's edge (each block has its own copy of the row it
shares), its section The Summit's; the rock face over its mouth and the snow shed are
objects. Lane lines are The Summit's own texture blocks (level 6). `.col`, speeds and
`.hrz` are `build_track.py`'s writers.

**The track's memory is 98% full at most** (`arena_share`). `port_track.arena` leaves out
the polygons' ground (8 bytes each) and the texture blocks (47): 10% here. A road of 100.4%
stopped the game as it loaded (`NFS_FRD_TRACE=1`: "the arena is full").

**Open snow is driven on** (`Tuning.strip`). Each side starts with a level strip, as wide as its
kind has it: 0.9 m at the foot of a rock, 12 in a meadow, 26 on a `verge` (made for this, outside
the right-hand bends), 32 in the village, so a car goes between the houses and round them. It
ends at something seen to stand up, and there the ground's surface turns to 14: one wall, the
one the `.col` has too ("ground.txt", above). Its edge moves by 1.5 m a slice at most. The
opponents keep to the paved width (`.col` `+0x17`, `+0x1b`). What stands within it is solid: a
tree has the eight corners the port knows a tree by and a REFXOBJ record of kind 1 (knocked
down at speed), a chevron, a sign or a name board kind 2, which break. No tree stands within
1.8 m of the edge, to catch a car sliding along it. The game keeps 512 such things.

**Fences** (`fences` in the JSON: a side, from slice to slice). By the lake at slices 1479 to 1499
the driven snow ends at a bank 0.7 to 1.3 m high that looks as if it could be climbed. Lost
Canyons' wooden fence, two rails on posts (`RANCH_FENCE`, 1.3 m, `edge_fences`), stands 0.12 m
before that edge and follows it, steps and all; its feet are on the ground's own mesh. Its picture
comes after the track's own and has no shape in `cutouts.txt`, so it stops nothing: the wall is
as it was.

**The lakes** (`Lake`). A basin is pressed into the land by a place's distance to the shore
alone, so the land of two legs of the road agrees there. The water is quads on one 16 m grid
at one height that go on under the shore: the land cuts the shoreline. Shore ice is a ring of
cut-out quads from under the snow out to a broken edge, 0.15 m over the water, and floes off
it. Where a side looks onto open water its nodes are laid for a car (`into_lakes`): down to the
shore, over the ice to its brink, and 1.9 m down. The renderer does the rest ("Water", below).

**Glacier Village** (`village`, `tools/make_snow_lodges.py`). Its houses are OpenGameArt's CC0
medieval houses 75519, 75861, 75862 and 75864, the ones `import_german_houses.py` uses, put
under snow in Blender (`pip install bpy` will do). A blanket of snow is laid on whatever a
sheet of rays from above hits, rounded at its edges and slid off in places, with icicles where
an edge hangs free. Faces nobody outside can see are left out. All is baked into one 2048
picture with an overcast sky's light. The track holds a card of each house, and `models.txt`
puts the model there (`row ... set`: `set` is a thing with a front, never turned end for end
as a field's patches are). A lit pane's corners have a shade of 2: over 1.5 it is not a shade
but a light (`v_lamp`), the picture's own colour whatever the hour. The houses stand on the
lowest ground under them. The name boards' and the gantry's letters are Germania One (OFL,
`assets/fonts/`).

### Raceway #3: a desert in two climates

`tools/build_desert_track.py` builds it from `tools/tracks/raceway_3.json` (a doodle's points, in its
pixels) into `trk014`, as Lost Canyons (base 5). It is `Canyon` (above) with its own road, land and
scenery: 9.4 km, 196 blocks, 21 to 94 m high. A deep canyon splits it: the road jumps it twice, and
the climate changes there, dry (red strata, cacti) to the east, Mediterranean (ochre rock, pines) to
the west. What is new in it:

- **The jumps.** Five slices' columns go down to the canyon's floor; the `.col`'s nodes stay up at the
  lips' height. Each lip is a ramp whichever way it is driven, on a straight level at both ends.
  30 m over: 106 km/h at the lip clears it, and the opponents are given 131 at least.
- **Splits** (three). The second road is in the first one's slices: its offset grows from nothing to
  44 m over 32 slices, an island of rock stands up between, and both go through the cliff in tunnels
  of bare rock (one block's columns hold two tubes; the quad between them is left out). The nodes'
  split mask (u16 at +0xc, a bit a sixteenth of the way over, 15 the left edge) tells the
  opponents of both. A slice may have any number of quads: `position_data` has each one's.
- **The bridge.** No ground past the deck's edge down to the floor, 43 m under it. Its arches are a
  model a block long (`tools/make_arch_bridge.py`), placed by `props.txt` (below).
- **Streams and falls.** A dip of the road under a level sheet of Lost Canyons' river (the renderer
  knows the picture), from a fall over a cove in the cliff, one step or two. The fall's picture
  (`fall_texels`) is only what the mirror shows; `kWaterPictures` knows it by its hash.
- **The sky.** The game draws none at Lost Canyons' nodes 906 to 1064, its long tunnel, by those
  numbers in `sub_47a4c0`; on an added track it does (`skylessTrack`, `tools/apply_added_track_sky.py`).
- **Haze.** The day's two `.hrz` files get a sandy fog, denser than Lost Canyons' (`Own.haze`), so the
  far land fades into the sky; the nights keep the game's own.
- **Asphalt to pebbles** (`Road.pebble_steps`, `make_desert_textures.py`'s `stones`, `strewn`, `pebbled`):
  over some 80 m to each stream the road goes over to pebbles in `PEBBLES` (6) steps, one picture each
  12 m. Every stone has its turn to appear, so from step to step stones are only added. The way out is
  the same picture turned round. From step 3 the paint is gone, from 4 the ground is loose (surface 13).
- **The land past the road's** (`tools/desert_backdrop.py`, the spec's `backdrops`). The game keeps no
  more track than fits its memory and draws none past 500 m. What is seen over a side's edge (the two
  valleys the bridge is seen across, the tall rock, the gorges the streams run off through) is a height
  every 4 m, equal to the road's land where that is and a little under it, run on from its edge. Where
  no eye on the road sees it (`seen`), it is left out. The renderer draws it (`props.txt`), rock and
  sand by its slope, from pictures laid by place, so no seam shows where the two lands meet.
- **What stands beside the road** (`tools/desert_props.py`, the spec's `props`): the rock arch, the ghost
  town, the temple's ruins, torches and skulls, all made there. The spec's `places` gives the ground they
  need, by slices: `vista`, `runoff`, `terrace`, `town`.
- **Texture blocks** are what runs out first: a quad's share of a rock's picture is one of eight
  sizes and holds along the road as long as it can (`SPANS`, `faces`).

### Raceway #4: a red desert and a spiral

`tools/build_mexican_track.py` builds it from `tools/tracks/raceway_4.json` into `trk015`, as Lost Canyons
(base 5). It is Raceway #3's builder with its own road, land and scenery: 10.9 km, 201 blocks, 19 to 545 m
high. `python3 tools/build_mexican_track.py tools/tracks/raceway_4.json --slot trk015`, then
`tools/make_loading_screen.py trk015`. What is new in it:

- **The spiral** goes over the road twice, on bridges (`overpasses`), 105 and 312 m over it. `steady` makes
  the climb even, 12.4 %, and never lets it fall. A leg of the road 38 m or more over or under another
  is no neighbour of it when the land is laid out (`Land.elsewhere`).
- **The mountain** past the strip of land by the road is the renderer's (`tools/mexican_land.py`): one height
  for every place, on a 5 m grid near the road and a 34 m one to the horizon.
- **The models** are `tools/mexican_props.py`'s: adobe houses (solid by a `box` in ground.txt), cacti and
  shrubs, the bridges, and the road itself a little under the game's, for where the game no longer draws it.
  A house on ground that falls more than 2.6 m under it is left out; the build says which.
- **The first jump** (`brows`) is a blind crest: the road climbs straight to it and falls straight from it, so a
  car hops 0.4 m at 50 m/s and 1.4 m at 75, into a gentle bend.
- **Water** has two pictures of its own, the river's with a bit changed (`WATERS`; `kWaterPictures` knows their
  hashes): `SandStream`, a bed of red sand laid by its place in the world, and `ClearStream`, blended over what is
  there, so the asphalt goes on under it. The shader has them as a stream with `u_waterFloor` 1 and 2.
- **The village** is open ground: the land between a split's two roads is no island where `between` is `houses`
  (`islands_stop`), and each house is a box. `creep` runs sand out over the asphalt from every edge there.
- **The first lake** (between the two roads of the short cut, `pools`) is no island either: its sand slopes from both
  roads' edges down to a bed 1 m under them, the water 0.45 m under (`shore`), and `creep` with `between` runs the sand
  over the asphalt from that side alone. `shallows` in ground.txt is where a car is in it: held back, with less than
  half its grip. One rock stands at its near corner (`rocks`).
- **Lit windows** (`lit_windows`): of each two neighbouring houses one, some of its windows, as five models of light
  alone (`glow` in props.txt, 3,300 triangles): the panes, a glow on the wall, a pool on the ground's own corners.
  The renderer adds them once the world is drawn (`runGlows`), at night and at 06:00.
- **The ground of a lower loop** is in the mountain too past 50 m (`games`): the game leaves out blocks that are near
  but not in its list.
- **The canyon jump** (slices 1152 to 1157) has a rock past it, 2.5 times as long down the road
  as it was (`long`, some 16 m): 25 m/s at the lip falls in, 43 hits the rock, about 50 flies over it (worked out,
  not driven). The opponents are given 52 at least (`clears`), and know of the rock by the nodes' masks.
- **The lake** lies clear of the road and open to it after the short cut's right angle (`lake`, its `shift` in
  metres east and north), and is a `lake` in ground.txt as Raceway #3's. The painted lines lie 4 cm over the
  asphalt (`line_lift`), which twists where the road splits.

### Raceway #5: a port city

`python3 tools/build_port_city_track.py tools/tracks/raceway_5.json --slot trk016` (base 2), then
`python3 tools/make_loading_screen.py trk016`. 12.7 km, 240 blocks, 5 to 309 m, 437 m of climbing.
`tools/port_city_land.py` is its coast, `tools/port_city_props.py` everything that stands in it,
`tools/make_port_city_textures.py` its pictures. `tools/port_city_details.py` has the fences, the barriers, the edges
between two roads, the warehouse's cases, the yards, the fountain's square and the villas.

- **Numbers to tune**, at the top of `port_city_details.py`: the barriers' length, height and gaps (`BLOCK...`), the
  arrow boards (`BOARD`, `BLINK`), the warehouse's rows and the ways through them (`ROWS_EVERY`, `WAYS`). In
  `build_port_city_track.py`: the pavements' height (`KERB`), how wide a separator must be to stop a car (`NOSE`).
- **raceway_5.json**: a split's `edge` is what stands on its two edges (`fence`, `wall` or `blocks`), a jump's `steep`
  the slope of its ramps, `open` the slices where the ground round a roundabout is driven on; `aprons` are strips
  beside the road to cut a corner over. `climbs` raises the road over something, gradually steeper up to a level top
  (`power`), `narrow` puts a fence at the asphalt's edge, with the pavement behind it out of reach. A split's
  `straight` is the slice from which its second road goes straight on and then gently into the first (`straight_on`).
- **Lanes** (`tools/port_city_lanes.py`, needs `shapely`; `raceway_5.json`, `lanes`): short cuts of concrete, .8 as wide as
  the road, that do not go beside it, so no split can hold them. A lane is a line in the world; it is cut into quads of its
  own, each given to one slice of the road (`nodes`: which, along the lane). The game looks for the ground in the slices
  round the nearest node and does not find those. `ground.txt` names each (`cell`), and `groundLane` (native_ground.cpp, at
  sub_41f330's top) finds it by its place and runs the game's own search from there. That search takes no hint of a
  slice's **last** quad, so each slice with a lane has its last one twice. Quads overlap what they meet by 12 cm (`LAP`):
  a seam of a centimetre was a wall for one tick. Their forward vector is made square to their normal, else a car's height
  is wrong by up to a metre where the lane goes another way than the road.
- **Ground that leans is a wall**: `sub_4a1610` looks at the quad a car comes to a moment later, and one whose *told* normal is
  under .87 upright (0x5efdd8) stops the car like an object (touch 0x3xxxx). A 13 cm kerb on 22 cm is .86, and splinters where two
  roads meet lean anyhow. So a lane's quads are told as leaning as the lane does (`ln.lean`), and `City.lean` does the same for
  the other kerbs and for strips of no width. `NFS_WALL_TRACE=1` logs each such touch with its normal (`[TOUCH]`).
- **A lane's walls**: where it leaves the road the road's wall is off (`open`), the nodes' own walls are put 130 m out in the
  .col (the game keeps a car within them), and `island`s stop a car. The opponents get the road's real edge from
  `width` (`groundRoadWall`); they do not use the lanes.
- **`led_round`** leads the road another way between two slices with the same number of slices, so nothing else moves; the
  slices there are up to 10 m long. **`widths`** makes the road narrower by slices, its pavements and houses with it.
- **The coast, nodes 1338 to 1425** (2026-12-29). `led_round` leads the road round corners (`corners`: x, z, radius), `heights`
  gives its height by places. The road goes past a park, down a cut, over the open channel's floor and through a sewer under the
  city (`sewer`, `tools/port_city_sewer.py`): the floor 1.25 of the asphalt's width, a sloped side to drive on to its left and
  right, three lines of water (`stream`), the ceiling in `simhts.dat`. The cut and the channel are holes in the land (`road.holes`;
  `Coast.shore`), so the walls round them come from `quays`; the land's height is worked out as if they were not there. The
  sewer's lamps are `burn` lines: a `glow` that is on by day too.
- **The unfinished bridge** (`tools/port_city_bridge.py`) is a lane with a `deck`: its height is its own, its two ends lie on the land,
  its gap's cells are the sea's bed (`void`). It is a `Group` of lanes of its own, so the slices between its ends keep small
  tables. `kick` is the low ramp at each lip (how high, how long), `again` the nodes a car that fell is put back at. The two
  boards break (`solid` 3, four panels each); they need `more_eyes` on the deck, or the game drops them. The game's own
  road is not drawn from afar, so a second one lies 7 cm under it.
- **The houses are kept** in `tools/tracks/raceway_5_houses.json`. The plan is random, so any change moved them all; now only
  what stands by `fresh`'s slices, or in the way of something new, is planned again.
- **Districts** (`DISTRICTS`, port_city_props.py): five, each with one family of five wall colours and one lamp colour. The
  colour is in a corner's shade (`tinted`: under 0, 5 bits each of red, green, blue, then half the shade), read by the
  models' vertex shader, so it costs no picture and no draw call. Glass keeps its own colour. 45 % of the houses
  have another style's ground floor.
- **Landmarks** (`tools/port_city_landmarks.py`): the casino, its square, small fountain and turning sign; the church; the
  lighthouse on its headland (`landmarks` in raceway_5.json). The models in `assets/objects/` stay as exported. The casino's
  picture is halved to 2048 and lifted, its windows' light is made from its curtains' triangles. The sign's model reads
  mirrored in the game, so its x is turned.
- **The pier's bridge** (`pier_bridge`, slices 45 to 55): 4.8 m over the pier, 9.8 m over the sea. The land under it is cut
  away (`channels`), so boats pass between its pillars. A car at 200 km/h leaves the ground by about 0.2 m at its ends.
- **The quay's cranes turn** (`CRANE_TURNS`, `crane_clip`): 30 degrees right and the jib 10 down, a stop, 15 left and 5 up,
  a stop, back, a stop; 24 s. Only four small `.move` files: a crane is five models (foot, turret, jib, cables, hook) and
  the renderer places them, so there is no work per vertex. The hook hangs straight down at every angle.
- **Signs that looked rusty**: the renderer lays its fine grain over what is solid (alpha over 0.99). `neon.png` stays at
  250 of 255, which leaves it clean.
- **What is not level with the first road** is told to the game with its own slope (`Itself`,
  `City.as_road`). With the first road's, a car sank into the dock's ramps by 0.5 m and hopped down the roundabout's
  hill by 0.9 m.
- **The land under the roads** (`Coast.under`) is pulled below all that is driven on. The grid is 8 m wide, and on
  banked bends it came up through the shoulder.
- **A jump on a split's second road**: `pitStep` takes the climb from the car itself, as the nodes are the first
  road's. Both jumps are cleared from about 90 km/h to 250 km/h, in both directions.
- **The opponents in the warehouse** (`native_ai_brain.cpp`): with no lane free of all that is ahead, they steer by what
  is nearest; between two things passed on different sides they slow to what the swerve allows (pass 8). Only on a track with `case` lines. They go
  through at 55 to 65 km/h. The second road over the dock is not theirs (`City.split_masks`).
- **One model over four squares**: `one_model` once kept only the first of a model's parts, so the lamps had no arm.
- **The houses** are the faces in `assets/textures/port_city_facades`, 1024 each, four to a 2048 sheet per
  kind; `PAINTED` makes more kinds from the same faces. About half the windows light up at night (`*_lit.png`).
- **ground.txt** has two things more: `sea <level>`, open deep water at that height outside the land, and a
  `pit` line's 7th number, `aside`, for a pit beside the middle of the road.
- **Falling water** (the fountain): a model of kind 3 in an `.nfm` (`land=3` in `write_model`), whose picture
  runs down it once in `seconds`, seen through, drawn with the glows (`u_flow`).
- **Glows of an earlier part.** The renderer may send a view's world in several parts; the glows of the parts
  before the last are kept (`m_glowsLeft`) and drawn before the HUD. Without it all lights went out for some frames.
- **Loading**: a track's pictures are each decoded in a thread of its own (`readTrackModels`), and an object's
  model is looked up by its name only when the name changes (`ModelSet::objectModel`).
- **Speed** (Intel UHD, 2026-12-26): the GPU takes about 40 ms a frame, half of it the effects. Leaving out all
  houses and trees saves about 1 ms; `NFS_RENDER_SCALE=0.7` gives about a quarter more frames.

**Small places** (`tools/port_city_extras.py`, "extras" in the JSON). `parks`: a piece of grass with a kerb, a little over
the pavement, from an outline; its plants, rocks (`stone_*`, grey; the hill's are `boulder_*`), lanterns, benches, and a `pond` of its own
shape, with a bank of rocks or a rim of stone and a jet. `views`: ground no house may stand on; `groves`: woods there instead. `yacht`: a
closed way over the water at an even speed, one model and one `.move`. `searchlights`: two beams, two `.move`s that mirror each other.
`road_signs`: a lattice over the road with a sign each way (`assets/textures/port_city_signs`); `city` says on which side the city lies.
`tower`: the clock tower on its square. Its models, and the Portvale sign's, are turned over in x as they are copied (`other_way`): the
game's x goes the other way than the exporters'.

**A block of the grid beside a bend** ("block"): between two slices no houses are lined up along the street on that side; in `rect` stand
the ones listed, in `low` the grid's are cut down. **Neon signs and bars** only between two slices ("neon"), by the water: elsewhere a bar is a
house. **Aprons** have a width for each slice (`at`, `wide`); on the inside of a bend the road's wall and the apron together must stay well under the
bend's radius, or the slices run into each other. **Steep ground in the city** is drawn as the hill's rock (`Coast.write`).

**The ground's pictures** (2026-12-27, `make_port_city_textures.py`): `even` takes a photograph's broad light and dark out of it. With it in, asphalt, concrete
and grass all had the same blotches. The asphalt is Hometown's kind (its pictures 127 and 128), a little lighter. `cracked` cuts cracks with a shadow and a lit edge. `roadside`
is one picture of 8 m, shoulder and verge together, so the grass creeps in without a seam.

**`crossings`**: a crossing's paint over the road on a slice, square to its own road (`second`: a split's second one). **West side lamps** (`OLD_TOWN`, port_city_props.py):
in that district, slices 423 to 677 and their lanes, `street_lamp` stands on both sides. **`radio_tower`** in `landmarks`; its villa is a `null` in `villas`.

**The factory** (`landmarks.factory`, port_city_landmarks.py): `yard` is the ground kept free of houses. Its chimney is a `torch` with a fifth number in props.txt, the seconds
between two bursts of about 2 s (native_particles.cpp); each comes up to 0.6 of that time late, from the race's clock alone. The flame is `Smoke` particles in fire's colours with a
little light over them: light alone, added to a bright blue sky, is white. The ground under `groves` is grass.

**A quad's way along the road must be square to its normal** (`square_ways`, build_canyon_track.py; on for Raceway #5). The game takes a height from the quad's
normal and its way crossed. The lower road under the bridge had the first road's way, which climbs there while it goes down itself, so its ground was a saw of up to 1 m and a
car hopped. **A gap's `beside`** is how far past the wall its `pit` reaches: it must take in the second road's outer pavement, or the canyon's own face stops a car at the lip.

**A test build needs a props folder of its own.** `--out` writes the track elsewhere, but its models go to `assets/objects/<folder>`, and the next build of the game copies them into
`build/assets`. The installed track's positions then hold other models: pillars on the road, villas in pieces. Build tests from a copy of the JSON with another `folder`, or install the track right after.

**Where lanes go off the road, the road's own quads are cells too** (2026-12-27). The game looks for the ground under each of a car's corners from
slice to slice. From a lane's quad, which is some other slice's, it did not get to the road's beside it; and a corner with no ground found is in a
wall. So there were walls nobody saw at every mouth, there one way and not the other, and the camera was pulled in to the car's roof. Now
`ground.txt` names every driven quad of those slices by its place, and `groundWall` takes no failed search for a wall on such a track: the edges
(`groundEdge`: islands, nodes' walls) stop a car, and a fence stands on all of them.

### Things of a track's own: props.txt

A line each in an added track's `props.txt` (`native_world_objects.cpp` reads it as the race loads), its
models `assets/objects/<folder>/*.nfm` (`tools/track_model.py` writes them: corners with their light,
up to two pictures, and frames for what moves). Metres and degrees, in the track's own places; a
mirrored race turns them over.

- `made <b> <g> <r>`: the baked light the models were made for. The hour's own is measured off the
  road's corners and the models are lit by the ratio, so dusk and night fit.
- `object <name> <x> <y> <z> <yaw> <scale> <far> <fog>`: drawn out to `far`, its haze never over `fog`.
- `break <name> ... <half x> <half z> <high> <keep>`: a box; a car that hits it plays `<name>_fall.nfm`
  and keeps `keep` of its speed. It stands again after 40 s, with the player 260 m away.
- `glow <name> <x> <y> <z> <yaw> <scale> <far> <fog>`: a model of light alone, from dusk to dawn.
- `object` and `glow` may end with `<clip> <start>`: the thing moves as `assets/objects/<clip>.move` says, over and over, from
  `start` (0 to 1) on. The file: `seconds <n>`, then a line per keyframe, 12 numbers: where its x, y and z axes go, how
  far it is moved. What stops a car does not move with it.
- `glow <name> ... <far> <fog>`: light alone (a model of kind 2), added over the drawn world at night and at 06:00.
  Raceway #3's tunnels (`tunnel_lamps` in `tools/desert_props.py`): the lamps (`lamp_shape`, round black
  projectors on a stem from the rock, an `object`) with their glass lit, and the tunnel's own corners
  again 5 cm nearer, with the rock's and the road's own pictures in the lamps' colour, as strong as the lamps make them.
  Cut each quad along the diagonal the game cuts it (`polygon`'s first to third corner): along the other one the light
  goes behind the rock in the middle of a quad and leaves a dark patch. A model's picture must be square.
- Rock art on Raceway #3's tunnel walls: `tools/rock_art.py` draws the figures and cuts them into the rock's own picture (the
  shadows of the cut are in it); `art_sheets` and `art_panel` in `desert_props.py` put a 12 m panel on a wall every 72 m, as an
  `object` 3 cm off the rock with only the figures opaque, and a `glow` of the same picture for the lamps' light. It costs no
  texture blocks of the track. `python3 tools/rock_art.py DIR` writes the panels to look at.
- `torch <x> <y> <z> <size>`: a flame.
- `mist <x> <z> <long> <wide> <yaw> <y> <thick> <thin>`: fog on a valley's floor, four at most. On a
  track with any, the haze stops at `FAR_FOG` (`NFS_MIST_GLSL`), or no valley would show through it.
- `air <metres> <most> <metres wet> <most wet>`: the track's own fog for the game's (`trackAir`, which fills the 64 bytes of Glide's
  fog table, so the shaders are as they were): none within 50 m, then towards `most` by e every so many metres. The game's closes within a few
  hundred metres, to hide where its tracks end, and lay on Raceway #5's city as a grey blanket. A thing drawn out to 600 to
  1200 m grows out of the ground over the last 18% of that, as no fog hides where it begins. `NFS_AIR="800 .62"` tries another; 0 is the game's.

**The horizon from a hill.** The sky is painted at a height of the world (`[0x55d164]`), so from 250 m up its pale horizon lay nine degrees under the
true one, behind the sea, and the sea's haze ended in a line against the blue. On an added track with a sea the sky goes up with
the eye (`skyLift`), the sea is wholly the horizon's colour where it meets the sky, and its haze goes on above, thinning by e every 3 degrees
(`kSeaFragment`; the game's own sea tracks have backdrops there and are left without). At Raceway #5's node 1155, 1600 x 900, the fog, the sky and
the haze cost 0.4 ms of 35 together (2026-12-27).

What must stop a car is a `box` in `ground.txt` as before. To look at a place: `NFS_VIEW_FROM` for the
eye, `NFS_GROUND_TEST` to put the player's car near it (the game draws the road round the car).

**A clock** (props.txt's `clock`): an object of twelve frames, the hours from 12 on; `propsOf` shows the race's hour's
(`activeRaceHour`), still.

### What of a track's things is drawn

Raceway #5 sent 1.2 to 2.3 million triangles a frame (2026-12-27): all it has, in the main view's width out to 900 to 2600 m and
again for the mirror, whose view was taken 3.3 times as wide as it is. A place in its streets sees next to nothing of that. Now, for a
track's own things (`drawWorldExtras`, `src/lib/modelview.h`):

- **The view's own rectangle** (its clip) says what is outside it, above and below too.
- **What is hidden** is not sent. `occluders.bin` in the track's folder has the houses' walls and roofs, 0.3 m inside of what is drawn, and
  the ground's lowest over each 24 m (`port_city_props.occluders`). Each view draws the near ones into a 256 x 144 depth buffer on the
  CPU, about 0.6 ms, and asks for each thing whether its whole box, a pixel wider all round, lies behind; 0.2 ms for all of them.
  It asks the camera there is, so any view is right (a replay's, a shortcut's). A track without the file hides nothing.
- **What is small** is drawn from fewer triangles: a tree under 60 pixels tall from a third of its leaf cards, under 24 from an eighth,
  each card as much larger (`thinTree`); a building of 1500 triangles or more with its corners on a grid finer than a pixel (`thinSolid`).
  Under 0.8 pixel nothing is drawn.
- **Opaque things nearest first** (`drawModelGroup`), so that a wall behind a wall is not shaded. A `.bc7` says whether its picture is opaque.

**The shaders' savings** (`NFS_LEAN`, on): a picture without holes is drawn by a program of its own with no `discard` and no blending, so
the GPU's early depth test holds; what is one for the whole picture (the exposure's gain, how much of the sun is seen) is worked out at the
composite's corners, not at each pixel; the ambient occlusion is taken up only where there is some; a short motion streak takes 3 to 8
samples by its length; and FSR's upscaling mixes the four nearest pixels where they are the same but for two steps of 255.
`NFS_GPU_TIMERS` has "the track's things", "mirror's things", "lamps' halos" and "upscale" apart from "world", "HUD" and "composite".

Triangles now: 30 to 130 thousand in the streets, 200 to 400 thousand on the hill. `NFS_MODELS_CULL=0` and `NFS_MODELS_THIN=0` turn it off;
`NFS_MODEL_TRACE=1` counts. `tools/race_bench.py --preset city` times six places of it, with and without. The
benchmark waits while another copy of the game runs, and says so if one ran beside it: they share the GPU, and its first run here gave 5
frames a second beside three of them and 21 alone.

### The models' pictures packed

A 2048 picture with its smaller levels is 21 MB on the card as RGBA; Raceway #5's came to 550 MB. `tools/compress_textures.cpp`
(built and run by CMake after `assets/objects` is copied) writes a `.bc7` beside each picture of 512 to 2048 pixels in the build's own folder:
BC7 (`third_party/bc7enc`), every level, a quarter of the memory, and read in a fraction of the time as nothing has to be
unpacked or averaged. `readPacked` (`thrashmodels.cpp`) takes it where the card has `GL_ARB_texture_compression_bptc` and the file holds the
hash of the `.png` beside it; anywhere else the `.png` is read as before, so nothing depends on it and none are in git. Left whole: `neon`, `neon_lit`,
`lights`, `blink` (thin bright lines and soft light, which blocks show in). Measured on Raceway #5's: 39 to 48 dB off the picture, 35 to 37 for
port_terminal_lit and the pines' needles. `NFS_TEXTURE_BC7=0` reads the pictures whole, to compare.

### Water

The game's open water is a picture of waves, four of them flipped through. `NFS_WATER` (on;
0 or off for the game's) draws the same quads with what makes water look like water, in the
world's own shader (`u_water`, `g_fragmentShader`), with no pass of its own:

- six sines make a height, of which only the slope is used. Each goes a whole number of times
  across the picture, so one quad's water runs on into the next's. A wave smaller than a pixel
  is let go, or the far shore would sparkle;
- the reflection is the last frame (`m_reflection`, the wet road's), read where the ray off
  the wave is 14, 55 and 260 m on, and averaged: the tall smear ripples make of a shore. The
  haze's colour stands in for what is outside the picture;
- Fresnel's curve weighs it against the water's own colour, the picture's average: a mirror
  far off, dark and clear below;
- the sun's glitter, by day with a clear sky.

It costs the shader those pixels, and one copy of the frame while water is in view (and for 30
frames after). The rear-view mirror keeps the pictures.

What is under the surface, and how it moves, goes by the kind of water (`water::Kind`,
`u_waterKind`). `kWaterPictures` (`thrashrenderer.cpp`) says which of the game's pictures is
which:

- **a lake** (1): as above, dark. The texture pack's `water.txt`, where `build_canyon_track.py`
  writes Raceway #2's. Nothing below changes it: the shader before and after the other kinds came
  gives the same pixels, to the last bit;
- **a stream** (2): Hometown's and Country Woods' creek, Redrock Ridge's, Rocky Pass's and Lost
  Canyons' rivers. The tracks have no bed under them, so the shader makes one: the look is bent at
  the wave (`refract`), goes on down 0.35 to 1.25 m, shallows and pools by a slow noise, and finds
  the stones there in the picture's own coordinates. The water takes the red first and the more
  the deeper, and a net of light plays on the stones by day. Where the quad is steep
  it is a rapid (`fallingWater`);
- **a waterfall** (3; 4 Redrock Ridge's 58 m one; 6 Raceway #3's, `WholeFall`): `fallingWater`. The
  water is found by where a pixel is in the world, not by the picture's corners, so any number of
  quads make one sheet (until 2026-12-25 each quad had its own threads, and the seams showed). Threads
  run down it at two paces, wander, thin out and close up, whiter where they are thick, into foam at
  the foot. Kind 6 is see-through where the water is thin, so the rock behind shows, and its
  sides fray. The game's own falls have nothing but sky behind them, so a wet wall is drawn there;
- **a wall under the sea** (5): below.

The bed and the threads are two 256-square pictures made at the start (`thrashwater.cpp`,
`bedTexels`, `flowTexels`). All of it moves in the shader: the CPU does nothing for a stream or a
fall but set a few uniforms.

**The sea** (`native_water.cpp`, `thrashwater.cpp`). Atlantica and Aquatica have no water
polygons at all. What showed past the shore was the lower half of the horizon's gradient, its
"earth", which the time of day (`applyTimeOfDayOnTrackLoad`) then painted the olive of dry ground.
Now the earth's colours are the sea's there, and each view's sky is followed by one pass
(`drawSea`): the pixels whose ray goes down meet a plane at the waterline, with seven waves in the
world's metres, the last frame's reflection, the hour's sky where that has nothing, and the sun's
or the moon's glitter. The waterline differs along the track (`kAtlanticaShores`,
`kAquaticaShores`, from the tops of the cards below) and is blended by distance. A waterfall's foot
near by leaves foam on it (`kSharedFeet`, `kAtlanticaFeet`). The walls that go down into the
sea are cards the game adds to it, black where they end; they are laid over it instead, tinted, and
fade with depth and at a grazing look, where the surface mirrors. The pass is queued from both
copies of the view's sky: the native one and the generated one (`nfs3hp.19.cpp`), which is the one
that runs.

### The height map

`src/nfs3hp/native_height_map.cpp` draws a track from above as a sculpted greyscale relief
with iso-height lines: triangles and the road in, a picture out, with no call into the game or
SDL. **A draft: nothing in the game calls it yet.** `tools/height_map.cpp` makes one of any
track's files (its head has the two commands; `--nodes 25` writes the road's node numbers along it, `--clear` leaves
the empty places see-through and the heights out, for a loading screen), and lists where a race keeps the same data in
memory. The steps: the ground seen from straight above into a grid of heights; gaps closed and
the edge carried on, so that smoothing draws no false lines there; a low light from the upper
left and two weaker ones over a tint by height; a line wherever a cell's height is within a
line's width of a multiple of 10 m, measured in pixels by the slope; the road by its distance.
0.2 s at 1024 wide. `toPicture` puts a place of the world on it, for a car's dot, and `labels`
gives the thick lines' heights for the game's own font.

### The opponents' speed tables

`speedsf.bin` (the track raced forwards) and `speedsr.bin` (backwards), in each
track folder, are where the opponents aim to be going. N is the track's road
vectors, the `.col`'s block 15 (36 bytes each, the centre in 16.16, y up, about
6 m apart: 959 for Hometown). A file is ceil(N/2) bytes of speed, one for every
two slices, then N bytes of which only the top four bits are used:

- the speed is metres a second: `sub_40e080` reads byte `[slice / 2]` as a
  float (64 when the file could not be read, `[0x56f22c]`), so km/h is the
  byte × 3.6;
- `sub_40e0c0` reads the second part's byte `[slice] >> 4` (7 without the
  file); what it steers is not known yet;
- `sub_409330` puts the speed at `car + 0x7b0`: over 67.0545 m/s (150 mph) it
  is pulled towards that by the car's factor at `+0x700` when that is under 1,
  then held to the car's top speed (its data table's `+0x1cc`, times a factor),
  then multiplied by the difficulty's factors (at most 1). The tracks' long runs
  of 88, 112 or 128 are flat out.

`tools/ai_speeds.py show TRACK` is an editor for them: the road from above
coloured by the speed, numbered every 50 slices, and both directions as a graph;
a stretch is picked by dragging across the graph or clicking the map at its two
ends, and changed with the window's buttons (a speed typed in, +-5 and +-10
km/h, x0.9 and x1.1, undo), both files written on Save. From the command line it
also changes a stretch (`set TRACK FIRST LAST --kmh/--scale/--add`, `--reverse` for the backwards
file, round past the start when LAST < FIRST), keeping the shipped file as
`.orig` for `restore`. A byte covers two slices, so a change moves in steps of
3.6 km/h and whole pairs of slices.

### Seeing and tuning a car's performance

`carp.txt` is the whole physics of a car: 80 labelled fields, plain text, and
the labels are what the game's parser looks for (they are in `nfs3.exe` at
`0x53e0xx`-`0x53f0xx`), so editing a value is the whole job — nothing is
compiled or re-derived.  It lives **inside the car's `car.viv`**, beside
`car.fce` and `fedata.fsh`: that is the copy the game parses, and the loose
`carp.txt` in the folder is only what `tools/extract_viv.py` unpacked (delete
it and the car still drives).  The tool therefore reads the archive and writes
both, and a file that grows past its old size has the archive rebuilt around
it.

`tools/car_perf.py` reads them, draws them, and writes them back
(`report` is `tools/car_report.py`'s, below):

    python3 tools/car_perf.py list                     # every car, side by side
    python3 tools/car_perf.py list --fields            # the fields you can set
    python3 tools/car_perf.py show hgts                # a window
    python3 tools/car_perf.py show hgts --out hgts.png # a picture instead
    python3 tools/car_perf.py compare hgts diab ffal
    python3 tools/car_perf.py set hgts mass=1500 "final=4.10"
    python3 tools/car_perf.py class [hgts [A|B|C|bonus]]  # the classes, or a car's, or change it
    python3 tools/car_perf.py clone hgts mycar --id 60 --name "ZZZ 001" mass=1500
    python3 tools/car_perf.py report [diab f355 ...] [--out car_reports]

`show` puts four panels on one page: the headline figures as bars against the
rest of the field (power, power per tonne, top speed, 0-100, grip, braking,
turning circle), the engine's torque curve with the power worked out from it,
the gear chart (engine rpm against road speed, one line per gear, with the
redline and the drops at a shift), and the acceleration the game gives the car.
`set` and `clone` take `field=value` in the same words the labels use, or a
`--preset` JSON object, and `--dry-run` says what would change without writing;
`clone` copies the whole folder and gives the copy its own id and display name,
in `fedata.eng` and inside `car.viv`, so it is a car the game will load (the id
must be unused, and the name cannot be wider than the one it replaces — the
archive's offsets are fixed).

`report` (`tools/car_report.py`, which also runs on its own) writes a sheet
per car -- `car_reports/<folder>.png` -- of six panels: torque and power
against rpm with the redline; the gearbox, engine rpm against road speed in
each gear with the drop at each shift; the push at the wheels in each gear
against road speed (torque times the gear, the final drive and the gear's
efficiency, over the wheel's radius, worked out of the game's own rpm per m/s)
with the best gear drawn over all, so the speeds where each gear hands over to
the next show; the game's acceleration table by speed with 0-100, 0-160 and
0-200 km/h worked out of it; and the specs (mass, power to weight, ratios,
final drive, top speed, drive, brakes, grip, tyres). With several cars it
adds `compare.png` (top speed, 0-100, 0-200 and power to weight, every car
ranked) and `summary.csv`.

A car's class, as the game races it, is the word at 0x0a of its `fedata.*`
text (0 A, 1 B, 2 C): `sub_439d90` copies it into the car's record
(`[record+0x388]`), and the class lists, the opponents' draw, the menus' "Class
A" and the nitro go by that. carp.txt's field 1 ("Car Classification", 3 the
bonus car) is read by nothing that decides a race; 26 cars had the two
disagree, so a sub-class worked out from field 1 (`car_classes.py`) could
name cars the game had in another class -- "Class CC" opponents drew from
the game's class C, where only the Supra was CC, and raced it and the
player's own car (2026-12-06). `class` lists and shows the game's class
(`class_of`) and changes it (`class hgts B`, or `set hgts class=B`, which
`clone` takes too), writing both: field 1 and the word in every `fedata.*`,
loose and in `car.viv` (`set_game_class`). `edit`'s Class box (0-2) at the
top of the specs writes field 1 only. The class decides who may race whom
and scales the nitro (A full, B 85%, C 70%). More classes than these three
(AAA, AA, BB in the TODOs) are not possible by this field alone: the game's
class lists and menus know three.

`handling` (`tools/car_handling.py`) is the same for how a car turns, brakes
and slides:

    python3 tools/car_perf.py handling list [hgts]     # the fields, ranges, what they do
    python3 tools/car_perf.py handling show f355 --speed 120 --radius 60 --angle 90
    python3 tools/car_perf.py handling compare f355 diab clkg --speed 140 [--margin 1.12]
    python3 tools/car_perf.py handling set f355 grip=3.9 "turn in=12" [--dry-run] [--out DIR]

`set` is `set` limited to the handling fields (grip, downforce, brakes, turning
circle, turn in/out ramps, low/high turn factors, front grip, g transfer, slide
and spin caps, slide assist, push factor, the AI turn cutoffs); any other field
is refused. `show`/`compare` draw the fields against the other cars and drive a
corner (a straight, an arc, a straight): the path from above, speed, lateral g,
grip against speed, steering lock against speed. The driver brakes to the
corner's speed, steers the line and powers out; `--margin` is the share of the
grip he aims at (0.9 default; above 1 he overcooks it, goes past the limit and
runs wide -- the red dots). **It is a model, not the game's physics**: the
handling code is not decompiled, so the field meanings come from their names
and how they sit across the cars, and every guess is a constant at the top of
`car_handling.py`. Only grip, downforce, brake decel, turning circle, turn
in/out, low/high turn and the car's top speed and acceleration table move the
path; the rest are charted and editable but marked "not modelled". Compare
cars with it rather than reading its numbers as the game's.

`edit_handling` (`python3 tools/car_perf.py edit_handling [car]`) is `edit` for
handling: the same car list and boxes (grip, downforce, brakes and bias, turning
circle, turn in/out, low/high turn, front grip, g transfer, slide and spin caps,
slide assist, push factor), and in the middle the corner driven live -- path,
speed, lateral g, grip and steering lock against speed -- with the car as saved
dashed grey under the car as edited, and sliders for the corner's speed, radius,
angle and the driver's share of the grip. Each box has a note on hover; Save
writes the changed fields (car.viv and the loose carp.txt), Cancel drops them,
and a car with pending changes is marked `*` in the list.

`edit` (`python3 tools/car_perf.py edit [car]`, or `tools/car_report.py
--edit`) opens a window: every car in a list on the left, a page at a time;
its charts in the middle; and on the right its specs as boxes -- mass, the
torque curve scaled, redline, idle, the forward gear ratios, the final drive,
top speed and cap, front drive, brakes and their bias, grip, front grip and
downforce. Change one and press Enter (or click elsewhere) and the charts and
the worked-out figures follow at once; a car with changes is marked `*` in the
list. Pointing at a box brings up a note on what that value does to the car,
over the charts beside it and semi-transparent, so the curves stay readable
under it; a value wider than its box (the gear ratios) is cut at the box and
scrolls with the arrow keys or the wheel. Save writes the car through
`car_perf.py` (car.viv and the loose carp.txt, the gearbox's rpm per m/s kept
in step with the ratios and the final drive, the automatic gearbox's the same
where they were the same); Cancel puts it back as it is on disk. It needs a
window for matplotlib (Tk or Qt).

**The torque curve is dragged, not typed.** Its 41 points (one every 256 rpm)
are marks on the torque chart: the pointer within a few pixels of one picks it
up, moving up and down sets that point -- never below zero -- and letting go
hands the curve on (`CurveDrag`). The "Torque x" box still scales the whole
curve at once, and a factor typed there is folded into the points when the next
drag starts, so the two never bite each other.

**The acceleration chart shows both curves**: the game's own table, and -- for a
car with unsaved edits on it -- dashed over it what the engine as tuned now
makes of the car: the same curve Save writes when it rebuilds the tables,
carried through the same road (the pending changes applied to a copy of the
car, the model's estimate for it, scaled to the car's own level), so the two
meet exactly after a rebuild. A car nobody has touched shows only the game's
table: the model's curve and EA's differ a little even there, and drawing that
as "this tune" made every car in the list look edited -- the dashes came up on
all of them, and stayed up after Cancel. The "Worked out"
column has the times out of each. Both move *while* a point is dragged: a chart
of its own costs tens of milliseconds to draw, so instead of drawing it again
the drag freezes the two charts as they are -- their curves hidden, their pixels
kept -- and every step puts those pixels back and draws the dragged curve and
the new estimate over them (`drag_freeze`, `drag_show`): under five milliseconds
a step, where drawing the charts again was over a hundred. Everything that
follows the curve -- power, the push in each gear, the figures -- is drawn again
once, when the drag ends.

**The game's own acceleration table** -- the curve the AI drives to, carp.txt's
eight AI ACC sections -- is rebuilt on Save when the box below Save says so
("Rebuild AI tables on Save: yes"; `derive_tables`, the same as `car_perf.py
derive`). Nothing else recomputes it, so a car whose engine, gearing or mass
was tuned otherwise keeps the acceleration its donor had. Its *level* stays the
car's own: the untuned car is worked out the same way and its figures are the
anchor, so only the tune's own improvement is kept. Aimless, the model would
have its way -- it has no clutch, tyre or traction loss in it, and on an
add-on's optimistic figures it can be 3.4 times out (`clkg`: 3.4 s of car
against a 1.4 s estimate), which would hand the AI a table it cannot drive to.

An ACC section is written as many numbers as the section holds, not 14 each: an
add-on's file can differ (`clkg`'s first section is a whole 98-sample curve),
and the table is as long as the car's own.

All of these find the cars on their own: `gamedata/carmodel` where they are run,
or else the repository's (the folder above `tools/`), so they run from
anywhere; and the list holds every car's folder under it -- the racers, and
the traffic and police cars further down (`traffic/0001`,
`traffic/pursuit/0005`; `car_perf.car_folders`).

### A car's stats on the car screens

Under the turning car on the car screens (`CAR1.MNU`, `CAR2.MNU`) stand three
bars, ACCELERATION, TOP SPEED and HANDLING, each three pointed segments,
`<====><====><====>`, filled from the left by the stat: a share of the best any
installed car has, so a full bar is that car and an empty one is 0. An
outlier (past Q3 + 1.5 IQR of the field, such as `mack`'s 720 km/h) does not
set the best; its bar is just full.
`tools/car_stats.py --write` measures them from each car's `carp.txt` into
`gamedata/carstats.txt`:

**The car's tuning, and its stats as it is tuned.** The Car Tuning screen's
seven sliders (`cedbasic`) edit seven floats at `0x5e10e0` -- engine 0..2,
brake balance -0.2..0.2, steering 0.8..1.2, gear ratio 0.85..1.15, suspension
0.5..1.5, aero 0..2, tires 0..2 (least `[0x55d05c]`, most `[0x55d040]`,
defaults 1, 0, 1, 1, 1, 1, 1 at `[0x55d024]`), written as each slider moves
(`onSettingMoved`). A race (`sub_4dcbc0`) copies the player's to `0x6fd30c`
(`0x6fd378` the second player's), and `sub_473710` copies those to the car's
race record at `+0x40` -- in a single-player race, not in the race kinds 1 and
2, which take the defaults. `sub_4a78d6` then applies them to the car's
physics (`car+0x528`; through `[ebp-4]`, the record's `+0x40`, which is why a
search for `[car+0x220]` and an offset misses it), each only where it is not
its default:

- engine `e`: each of the 41 torque points `i` (256 rpm apart, `+0x114`) plus
  `(e - 1) x -0.1 x torque x (mid - i) / (top - mid)`, `mid` the point of
  (minimum rpm + redline) / 2 and `top` the redline's (each `>> 8`, `+ 3`):
  for `e` over 1 less at the low end, more at the top; the top speed
  (`+0x1c8`) times `1 + (e - 1) x 0.1` (`[0x53dc68..70]`);
- gear ratio `g`: every gear's ratio (`+0x94`) times `g`, the top speed over
  `g`, and the gears' rpm figures made again from them;
- aero `a`: downforce (`+0x24c`) times `1 + (a + -1) x 0.25`, the top speed
  over `1 + (a - 1) x 0.05` (`[0x53dc5c..64]`);
- steering `s`: `+0x23c` times `s`, `+0x234` times `(s - 1) x 0.625 + 1`
  (clamped 0.46..0.56), `+0x258` plus `(1 - s) x 0.5` of itself;
- brake balance `b`: the front bias (`+0x1dc`) less `b`, plus 0.05 with ABS
  (`[0x6fd490]`), clamped 0.3..0.75;
- suspension `k`: `+0x254` times `k` (clamped 0.3..0.7, less 0.05 with ABS),
  `+0x294` over a function of `k` (`sub_4ea920`).

Tires are read while driving (`sub_4ac...`, `sub_4ae...`), not here. A flag at
`[0x6fd4fc] & 1` multiplies the torque and the top speed by 1.75 -- a cheat's,
left out of everything below.

The screen shows it (`tuningStatsFrame`, each frame of the menus, and
`carStatsTuning`, `native_car_stats.cpp`): the car's three bars at the
screen's top right (`kTuneLeft`, `kTuneTop`), its own stat in yellow and the
tuning's change past it -- green a gain, red a loss -- with the change in per
cent. Top speed is the car's times the three factors above. Acceleration is
the car's times the tuned pull over the untuned, each summed from rest to the
lower of the two top speeds (the best gear's torque x efficiency x rpm per
m/s at each speed, from the car's loose `carp.txt`; a 21-point curve at 500
rpm is made the game's 41), so a higher gear ratio shows more pull and less
top speed, as the game's help says. Handling, which the brakes, steering,
suspension, aero and tires change, stays the car's own: its stat is
`tools/car_handling.py`'s corner model, not worked out in the game.


- **acceleration**: the area under the car's acceleration curve (the game's
  own table, acceleration against speed) from 0 to its top speed, so both
  how hard it pulls and how far up the speed range it keeps pulling count;
- **top speed**: the car's maximum velocity;
- **handling**: 85% cornering, 15% braking, each on the field's own range
  (the worst car 0, the best 1), so an empty handling bar is the worst car,
  not 0 km/h. Cornering is the mean speed inside three corners (30 m and 80 m
  right angles, a 200 m sweep) -- the arc alone, not the braking before it --
  in the corner model of `tools/car_handling.py` (grip, downforce, steering),
  every car given the same engine there so that only the handling fields
  count; braking is the brakes' deceleration (carp.txt's field 18). The model
  has no slide, push or weight transfer (the game's handling code is not
  decompiled), so a car that is hard to turn for those reasons is not marked
  down for them. Measured from 120 m before each corner, as at first, the
  braking zone counted for most of it, and the model planned its braking
  point with the brakes' figure alone while the tyres gave less: a car with
  strong brakes (`coug` 19 m/s2, `69gx` 16) came into the corner twice too
  fast and slid through it, which counted as speed. The model now brakes for
  the lower of the two (`simulate`, `car_handling.py`).

Only the folders right under `gamedata/carmodel` count; run it again after a
car is added or changed. `tools/import_tmp_cars.sh` does, with
`car_classes.py --write`, after it installs the cars in `tmp_cars/`. The game reads the file at start
(`native_car_stats.cpp`, `setCarStatsFolder`); the car screen names its car
each pass (`carStatsShown`, from `onCarFrame`) and the bars are drawn while it
does, as the overlay's menu layer (`OverlayMenu`), the one layer the renderer
shows outside a race. A new car's bars move to its stats over 0.3 s; a car not
in the file shows none.

### Marking a car's exhausts

`python3 tools/car_model.py exhausts [car]` (or `tools/car_exhausts.py`, or the
editor's "Mark exhausts..." button) opens a window: the cars in a list on the
left, the car's body seen from behind (its high level of detail, shaded), and
small on the right from the side and from above with the marks on them. A left
click on the body puts an exhaust there -- on its surface, the nearest point from
whichever view was clicked -- and holding the button grows it; **any of the three
views marks**, since some cars have their exhausts down the side, where the view
from behind cannot reach a point (the depth each view picks along is its own:
from behind the nearest z, from the side the nearest x, from above the nearest y,
`pick`); a left click on a mark
grows it, a right click shrinks it while held; a middle click or `d` takes it
away; `m` mirrors (on by default: a mark made, grown or shrunk on one side is
on the other too); The strip under the views is the colour the flames burn: hue across it,
brightness up, full saturation -- the game's own reader adds the near-white core
itself, so only the outer colour needs picking -- a click on it picks one, the
swatch beside it shows it and its hex, and a click there puts back the game's
own `#f2380a` (the file then naming none, as most do). What the file has is
shown when the car opens and written back untouched unless it is picked again,
so a hand-written `"flame"` -- in any of the forms the game reads -- survives a
visit to the tool. `c` colours the body in the game's own picture of
it -- `car00.tga` out of its `car.viv`, the paint and the details its triangles
are mapped into (`textured_view`, `car_exhausts.py`) -- instead of the grey
shading, and off by default (the grey is quicker to browse cars with); `s` or
Save writes them, `r` or Revert goes back.

Colouring is a small texture-mapper of the tool's own: each triangle's three
corners are its (u, v) into the 256×256 picture, so the face is filled with the
part of the picture they enclose, sampled a pixel at a time, its whole area lit
as one face the way the game lights a body (`lit`, the light turned to suit each
view). Faces turned away are left out, their normals first turned to point out
of the car -- a body's parts are not all wound alike -- and farther faces are
drawn first, so the near ones cover them. The rear view, the big one, is drawn
at 340 pixels a metre, the two small ones beside it at 190; the heaviest car's
4,800 triangles take about a second and a half, the rest a good deal less. A
car with no `car00.tga` (or no PIL to read the TGA) falls back to its paint, out
of `car.fce`'s palette by the page each triangle names (`car_model.page_colours`,
the rule the OBJ export paints its materials by), its wheels black. They are
kept in the car's folder as `exhausts.json`:

    {"flame": "#f2380a",
     "exhausts": [{"x": 0.45, "y": -0.32, "z": -1.98, "radius": 0.056}, ...]}

in the model's own space (car.fce), metres: x to the car's right, y up, z
forward. A car with no file has no exhausts, and so no flames (Exhaust flames
when gearing up). `flame` is the colour they burn, left out of most files: the
game's own `#f2380a` then. The tool does not edit it and writes it back as it
found it, so a car's colour is set by hand.

An exhaust may have an `"aim": [x, y, z]` too, the way it blows, of any length: straight back, `[0, 0, -1]`, where it is
left out. The flame burns 6 cm out of the pipe that way and the nitro's jet runs along it (`placeFlame`,
`native_particles.cpp`). One that blows ahead lights no road: it burns above the hood (`lightsRoad`). `mac2` has three.
`gt5e`'s two in the sills and `slr3`'s two on the right side blow out to the side with it.
The tool keeps it and does not edit it.

Every car but `knoc` (a joke car with no pipe) is marked (2026-12-25), on the pipes its model or picture shows. These show none, so
theirs are where the real car has them, by memory: `63im`, `a166`, `lexu`, `hum3`, `rx7a`, `vol2`, `plem`, `cama`, `jxjr`, `sl60`,
`sr42`. The seven files changed that day are in `build/car-backups/exhausts-before-20261225`, a file a car.

Three things are worth knowing before tuning:

- **Acceleration comes from two different places.** The eight `AI ACC`
  sections are one curve — acceleration in m/s² against speed in 1 m/s steps,
  running out exactly at the car's maximum velocity — and that is what the AI
  drives to; it is what the tool integrates for its 0-100 and 400 m, and for
  the retail cars it reproduces the showroom figures to within about 0.2 s.
  The player's car gets its go from the torque curve, the gearbox and the
  mass, which the tool draws as the dashed estimate. So editing mass, gearing
  or the torque curve moves the dashed curve and not the table: a tuned car
  needs its `AI ACC` sections edited too if the AI is to keep up.
- **Gearing is stored twice.** `gear ratios` and `final gear` are the gearbox,
  but the speed at a given rpm comes from `velocity to rpm ratio`, and the game
  reads that one — `velocity to rpm ratio = ratio × final × 60 ÷ (wheel
  circumference)`, which the retail files satisfy. `set` and `clone` recompute
  it when the gearing changes (`--keep-v2r` leaves it alone), which is why a
  change to the final drive moves the gear chart.
- **The showroom numbers are blurb, not data.** The `220 kW @ 4800 rpm` in
  `fedata.eng` is what the brochure says; the torque curve in `carp.txt` is
  what the car is simulated from, and for some cars the two disagree (the HSV
  curve peaks at 600 where the brochure claims 475 Nm). The tool shows both
  side by side rather than picking one.

#### The player's pull and drag

What the player's car does at speed is the torque curve against a drag the game works out from the car's **top gear**
(read out of `nfs3.exe`, 2026-12-24: `sub_4a78d6` from `0x4a8173` and `0x4a8246`, `sub_4aaed1` from `0x4aaffd` and
`0x4ab424`). With `v` in m/s, `v2r` the gear's rpm per m/s and `T` the torque at the revs:

    pull = T(v * v2r) * v2r * 0.1 * efficiency / mass       at most 10 m/s2 in first, 8 in the others
    drag = 0.98 * T(vmax * v2r_top) * v2r_top * 0.1 / mass * (v / vmax)^3       and 0.01 * (v - vmax)^2 more past vmax

The drag leaves the efficiency out, so at `vmax` a car pulls only as much as its top gear's efficiency is over 0.98:
under that it never gets there (0.68 settled at 311 km/h of 342), and the game's own cars have 1.02 to 1.14. A higher
`vmax` is also less drag everywhere below it. The wheels' grip, slopes and the wind of other cars are not in this.
`car_perf.py`'s dashed estimate fits its drag another way and is more hopeful near the top.

#### The cars with a borrowed engine, put right (2026-12-25)

Many add-on cars came with a stronger car's torque curve: a Beetle with 365 kW, a Golf with 490 Nm. Only the player's car
goes by it (above), and the opponents go by the AI tables, so the same car did 0-100 in 3.2 s for the player and in 7.6 s
for an opponent. These 28 now have an engine, a mass and a top speed near the real car's, and AI tables made again from
them, so that both do the same. 0-100 in s; the player's by the formula above, on the flat, not measured in the game.

| car | player before | opponent before | player | opponent | kW | Nm | kg | redline | top km/h |
|---|---|---|---|---|---|---|---|---|---|
| `vol2` | 3.2 | 7.6 | 8.1 | 8.1 | 110 | 210 | 1270 | 6700 | 216 |
| `txyr` | 3.2 | 7.1 | 7.0 | 7.0 | 134 | 180 | 1140 | 8300 | 225 |
| `dats` | 3.8 | 9.0 | 8.6 | 8.6 | 110 | 198 | 1050 | 7000 | 200 |
| `a110` | 3.4 | 7.1 | 7.1 | 7.0 | 96 | 153 | 720 | 7000 | 210 |
| `l037` | 3.2 | 6.3 | 4.4 | 4.4 | 239 | 314 | 960 | 8500 | 240 |
| `ae86` | 3.3 | 6.3 | 8.4 | 8.4 | 96 | 149 | 940 | 7700 | 190 |
| `rx7a` | 3.2 | 5.8 | 5.4 | 5.4 | 188 | 294 | 1270 | 8000 | 250 |
| `yenk` | 3.0 | 5.1 | 5.5 | 5.4 | 317 | 624 | 1600 | 6500 | 225 |
| `suba` | 3.1 | 5.2 | 5.2 | 5.2 | 206 | 363 | 1270 | 8000 | 234 |
| `cadi` | 3.3 | 5.1 | 5.7 | 5.7 | 302 | 522 | 1769 | 7000 | 250 |
| `fer2` | 3.1 | 4.8 | 5.7 | 5.6 | 221 | 294 | 950 | 8500 | 270 |
| `evo3` | 3.1 | 4.6 | 5.2 | 5.2 | 199 | 309 | 1260 | 7500 | 240 |
| `rx7r` | 3.3 | 4.6 | 5.0 | 5.0 | 206 | 314 | 1260 | 8000 | 255 |
| `mcob` | 4.1 | 5.5 | 5.7 | 5.7 | 239 | 430 | 1555 | 6800 | 243 |
| `attc` | 4.9 | 6.4 | 6.6 | 6.5 | 165 | 280 | 1450 | 6800 | 243 |
| `av6l` | 3.5 | 4.5 | 6.8 | 6.7 | 136 | 288 | 1210 | 6300 | 240 |
| `esv8` | 3.6 | 4.6 | 4.8 | 4.8 | 261 | 400 | 1380 | 7300 | 282 |
| `a166` | 5.2 | 6.5 | 7.9 | 7.8 | 166 | 275 | 1550 | 7000 | 240 |
| `bcsl` | 4.6 | 5.6 | 6.9 | 6.9 | 152 | 287 | 1270 | 6500 | 220 |
| `etyp` | 5.3 | 6.2 | 6.9 | 6.8 | 198 | 384 | 1200 | 6000 | 240 |
| `cl63` | 3.3 | 3.7 | 4.5 | 4.5 | 378 | 630 | 1920 | 7200 | 300 |
| `lexu` | 4.5 | 4.8 | 7.5 | 7.5 | 154 | 216 | 1360 | 8000 | 230 |
| `peug` | 3.2 | 3.7 | 3.9 | 3.9 | 226 | 535 | 1230 | 7500 | 225 |
| `ferr` | 2.8 | 3.4 | 3.4 | 3.4 | 478 | 677 | 940 | 8000 | 370 |
| `fogt` | 2.9 | 3.4 | 3.5 | 3.6 | 410 | 678 | 1535 | 7500 | 312 |
| `70ss` | 3.7 | 4.4 | 5.5 | 5.9 | 265 | 610 | 1760 | 6000 | 215 |
| `79ok` | 4.1 | 3.6 | 9.0 | 9.0 | 85 | 162 | 920 | 6300 | 190 |
| `68bu` | 3.7 | 9.8 | 9.7 | 9.8 | 75 | 150 | 870 | 5600 | 171 |

- The lower three gears' efficiency stands in for clutch and wheelspin and sets the 0-100; the upper gears have 1.05, for
  the drag. Field 9 has to be written with decimals: in a file that has whole numbers there, `car_perf.py set` rounds.
- `68bu` is not a stock 1500 (44 hp, over 20 s): it keeps the level it had as an opponent, 9.8 s.
- `lexu`: its text gives 210 (PS, not kW) at 7600 rpm from a 4-cylinder 1998 cc, which is the Altezza RS200's 3S-GE and not the
  IS200's six. It has that engine and that sound. `yenk`'s L72 has no blower: S/C is for Super Car. Its sound lost it.
- `a110`'s fifth gear had a `velocity to rpm ratio` of 0, so no pull and no drag; both sets are now made from its ratios.
- `79ok`, `bcsl` and `70ss` went from class B to C. The others stayed; the sub-classes, `carstats.txt` and the career's
  prices and limits were made again (`car_classes.py`, `car_stats.py`, `career_data.py`, each `--write`).
- New sound where the redline or the engine changed: `vol2 txyr 68bu a110 rx7a rx7r evo3 mcob attc av6l a166 bcsl 79ok fer2
  lexu yenk`.
- `diab` (2026-12-29): torque up from 5632 to 7168 rpm (391 kW at 7168, was 373 at 6400), first gear's efficiency 0.98 to 1.02
  (automatic 0.96 to 1.00): the player's 0-100 4.1 to 3.9 s. AI tables as they were (3.8 s). Its loose `carp.txt` had other
  values than `car.viv`; now the same. Before: `build/car-backups/diab-before-perf-20261229`.
- Left alone: the game's other own cars and its official add-ons, and cars that are near the real one or their own brochure (`850t`,
  `gt90`, `plem`, `tv12` among them). `63im` still has a top speed of 900 km/h in its file.
- From before: `build/car-backups/<car>-orig-perf` (`car.viv`, with everything in it) and `lists-before-perf-20261225`.

#### Building the performance for a car of your own

Nothing has to be authored from a blank page: take the retail car nearest to
what you want, copy it, then move the numbers.

    # 1. a car of its own: new folder, new id, new name, and a starting point
    python3 tools/car_perf.py clone hgts mycar --id 60 --name "My Car"

    # 2. the numbers, as field=value in the labels' own words, or a JSON preset
    python3 tools/car_perf.py set mycar mass=1250 "final=3.75" grip=3.10 \
            "torque=300,320,350,...,200" --preset tweaks.json

    # 3. the acceleration tables, from the engine, gearing and mass you just set
    python3 tools/car_perf.py derive mycar          # --match 5.2 to aim at a 0-100

`derive` is the piece that makes a tuned car coherent. The eight `AI ACC`
sections are a curve of acceleration against speed that nothing else
recomputes, so without it your car would be quicker for you and stock for the
AI. It rebuilds them by running the car's own torque curve through its own
gearbox and mass, then scaling that estimate until it gives the 0-100 the car
already has -- so the shape is the model's, the level the car's, and the model's
own cheerfulness (it has no clutch, tyre or traction loss in it) is taken out
car by car. The scale is per car rather than one factor for the field, which
matters on an add-on whose engine figures are optimistic (`clkg`'s make it 3.4
times quicker than it is): aimed greedily, it would hand the AI a 1.4 s table to
drive to. `--scale 1` writes the raw estimate, `--match <seconds>` aims the
table at a 0-100 you choose, and `--dry-run` shows what would change. The
editor's "Rebuild AI tables on Save" box does the same on Save, except that it
keeps the tune's own improvement -- anchored on the car's shipped 0-100 -- so
the AI gets quicker when you made the car quicker.

The torque curve is 41 numbers, one every 256 rpm from 0 to 10240 — in the
editor each is a mark on the chart to drag, no typing — and the other arrays
are fixed sizes too — `list --fields` gives every field and its size, and a
wrong count is refused rather than written. An `AI ACC` section is written as
many numbers as that section already holds: the retail cars keep 14 each, an
add-on's file can differ (`clkg`'s first is a whole 98-sample curve), and the
table is as long as the car's own. What is worth setting
first, in the order it changes the car: `mass`, `torque`, the gear `ratios` and
`final` (whose `velocity to rpm ratio` follows automatically), `vmax` and
`speed cap`, then the handling set — `grip`, `brake decel`, `front grip`,
`turn in`/`turn out`, `turning circle` — and `acc` sections only through
`derive`.

### Giving a car a body

The body is a car's `car.fce`: the mesh, its parts and its paint. The format is
EA's NFS3 FCE and it is documented — TheXDS/VivLib keeps the specification
(`docs/FileFormats/FCE-specs.md`) — with a fixed `0x1f04`-byte header full of
table offsets: vertices (12 bytes each, part-local, in metres), normals, then
56-byte triangles of a texture page, three vertex indices, material flags and
three (u, v) pairs; a part table with each part's origin, name, vertex range
and triangle range; and two palettes of 16 colours in hue/saturation/
brightness. The parts are the game's levels of detail — "hi body" with its four
wheels, then "medium", "small" and "tiny" — plus odd extras such as
"high headlights".

`tools/car_model.py` reads them:

    python3 tools/car_model.py info hgts             # parts, size, paint, pages
    python3 tools/car_model.py preview hgts          # draw it, no textures
    python3 tools/car_model.py export hgts --out /tmp --lod high
    python3 tools/car_model.py import hgts mycar.obj # a body of your own

`preview` draws the mesh shaded from two angles; `export` writes an `.obj` with
the parts as groups and a `.mtl` per texture page, Z-up for Blender. Vertices
are stored *per part*, so both move each one by its part's origin — skip that
and the wheels pile up inside the body.

A car can be given a body nobody has modelled for it yet:

    python3 tools/car_model.py swap mycar --from diab --textures

That puts the donor's `car.fce` — and with `--textures` its `fedata.fsh` paint
palette, with `--dashboard` its `dash.qfs`, with `--showcase` its `car00.tga` —
into the car's archive and beside it. Verified by putting the Diablo's body and
paint on the Ferrari 550's slot and starting the game: the car screen shows a
Diablo. The physics stay yours, and so do the names in `fedata.eng` — only the
shell is the donor's. Two things to expect: the wheels sit where the *donor*
had them (their origins are in its mesh, not in `carp.txt`), and the dashboard
and the showcase picture keep their own shapes unless you swap those too.

A mesh of your own is an `.obj` away. `import` builds the `car.fce` and puts
it in the car's archive:

    python3 tools/car_model.py import mycar mycar.obj --base hgts

The format held nothing back: the tables above are everything the game draws
from, and the three reserved areas at header `+0x1c`/`+0x20`/`+0x24` — 32 bytes
a vertex, then 12 and 12 — are scratch. Reserved #1 is the record the renderer
transforms a vertex in: `sub_4bf4c0` writes x, y, z and 1/z over it every frame,
`sub_49cfa0` zeroes its `+0x14`, and a retail file therefore holds the *screen*
coordinates of whatever frame last drew the car (FM50's start 393.3, 237.1 — not
a vertex of its mesh). Zeroing all three in a retail `car.fce`, in the loose file
and in `car.viv`, still renders the car in the showroom and races it unchanged.
`import` leaves them zero; `info --reserved` prints what a retail file puts
there for reference.

What the mesh has to bring is what the game cannot work out:

- **Parts**, one per `o`/`g` group, the first being the body. A group that names
  its wheel and side (`wheel_FL`, `front left wheel`) becomes the name the game
  knows — `high left front wheel` — because those are the parts it steers and
  rolls; any other name is kept. Each part's origin is its bounding box's centre,
  which is the pivot a wheel turns about, and its vertices are stored relative to
  it.
- **Four levels of detail**: the game picks one by distance, and a car carrying
  only the near one is drawn at one distance. `--lods dup` (the default) gives
  the missing levels the near one's geometry again — triangles spent, never the
  wrong thing shown; `--lods single` leaves them out. A mesh that brings its own
  levels (`export` writes all four) keeps them.
- **(u, v) per corner**, into the car's one texture page. That page is the car's
  own `fedata.fsh`, so a new body either paints itself with the retail car's
  layout or ships a new `fedata.fsh`. Corners with no `vt` take `--uv u,v`.

Everything else comes from the model it replaces (`--base` for another car): the
two 16-colour paint palettes, the headlight and brake light positions at header
`+0x34`, the unknown corners of the header, and half the model's size is
computed from the mesh. Axes: the game is Y up with `+Z` forward, which is what
Blender's `.obj` export gives (`--up y`, the default, flips its forward `-Z`);
`--up z` for what `export` itself writes.

Verified both ways round: `export hgts --lod all` then `import` of that file
gives back 821 vertices, 1104 triangles and the same world geometry, triangle
for triangle, and the game renders it identically; a hand-written box body with
four box wheels imports, shows in the Player Car screen and races.

### A car's texture in HD

A car has one texture, `car00.tga` in its `car.viv`, 256 x 256 (a few added cars
bring 512 x 512), and the game makes 256 x 256 texels of 16 bits of it whatever
its size: `sub_49cd00` takes the nearest texel, no more. On the Corvette one
texel is 1 to 2 cm of car: lamps, rims and letters are blocks.

`NFS_CAR_SKINS` (on; `src/nfs3hp/native_car_skins.cpp`, 2026-12-24) draws a bigger
picture in its place: `gamedata/carmodel/<car>/car00-hd.png`, a square PNG, a
power of two up to 4096, laid out as `car00.tga` is (as an image viewer shows
both). Any car takes one; nothing else has to be set.

- **Which car.** `sub_49cd00` has the archive's picture and not the car's name,
  so a skin is known by a hash of the texels of the `car00.tga` *beside* it, read
  once at the first car. That loose file must be the archive's own: change one and
  the other goes with it, or the log has no `[SKIN]` line for it and the car is
  the game's again. `[SKIN] n HD car textures` says how many were found.
- **Its colour.** The game paints the texels whose alpha is under 0x80:
  brightness = the colour's times the texel's blue over (0xff less the colour's
  fourth number), at most 255, and `sub_49ca50` makes RGB of it with the colour's
  hue and saturation. RGB is linear in brightness, so the port works out the
  colour once and multiplies: 25 ms at 2048, as a car loads. Checked against the
  generated `sub_49cd00` on nine colours with the same picture: at most 9 of 255
  apart, which is the game's five bits.
- **Alpha** in the PNG: 117 paint, 255 the picture's own colour, *between* the two
  a mix (so an edge between a lamp and the paint is smooth, which 1 bit cannot
  be), 0 the key round a cut-out. The secondary colour, which the game puts on
  alpha 0x80 to 0xfe, is not done: the game's cars have none in use.
- **Upload.** The painted picture waits under the address of the texels the game
  made (`noteCarSkin`, called where the vinyls' mask is noted) till
  `THRASH_tupdate` uploads them, and goes up in their place as a texture pack's
  picture does, RGBA with the GPU's levels (`setPendingSkin`). The vinyls' mask
  goes with it, still 256. 2048 takes 21 MB of the GPU's memory a painted car
  and 16 MB of ours for the picture (the last three are kept).
- **Not in the archive**: a bigger `car00.tga` in the `car.viv` would be read into
  the game's own heap, 16 MB a car at 2048, to be cut down to 256 again.

### The Corvette in detail

`corv` is the trial of making a car of the game's less blocky without making
another car of it (2026-12-24): 667 triangles in its near model, now some 6900, and a
2048 texture. `tools/detail_corv.py` makes both from the game's own `car.viv`,
`tools/detail_corv_skin.py` its texture; the tunables are at the top of each.

    python3 tools/detail_corv.py build/car-backups/corv-orig-model OUT [--install]

**The rule: the game's surface stays.** Everything is added to the mesh, nothing
modelled afresh, so it cannot turn into another car. In order:

1. *Normals.* Where two texture charts meet, the game has two normals at a point;
   under 65 degrees apart they become one, so a rounded corner shades as one.
2. *Smoothing* (`refine`), three passes. An edge's middle goes to the curve the
   normals at its ends ask for (a PN triangle's edge); only edges that move over
   4.5 mm, or turn over 30 degrees, are split, so flat panels stay as they are.
   An edge's two sides share the mean, so nothing opens. Outlines -- the wheel
   arches, the glass, open edges -- take a curve through their neighbours instead
   of the normals, with corners over 55 degrees kept.
3. *Limits*, which the first try needed: with none, the side glass swelled 10 cm,
   its normals leaning out at the edges. An edge moves 12 mm at most (22 an
   outline), a third of that each pass on, and no point may be over 16 mm from
   the original's surface. Measured: 4 mm on average, 17 at most; the outlines
   from the side, front and top overlap 99.0 to 99.4%.
4. *Recesses* (`Inset`): the tail lamps, front slots and ducts, the cove behind
   the front wheel, the door handles. An outline measured on the *texture* cuts
   the triangles in (u, v), the inside is pushed in along the normals and a wall
   put round it: what was painted gets its depth exactly where it was painted,
   and on both sides at once, the two sharing their picture.
5. *Letters and badge*: the same cut with no depth, given a picture of their own
   in an unused part of the sheet -- the body's two halves mirror one picture, so
   nothing that reads one way can be in it. Flat in the skin, not laid over it:
   16-bit depth would have them flicker.
6. *Wheels and exhausts* are new (`wheel`, `exhausts`): a turned tyre, a face cut
   to the five openings of the wheel's picture, a hub well, a brake disc behind.
   Same centres and names, since the game turns and steers those parts. The tyre's
   radius is that of the circle as big as the old ten-sided wheel, 3% under its
   corners. `exhausts.json` moved to the pipes' ends, 4.5 cm back.
7. *Pop-up lamps* (`popups`), the model's part "high headlights", which the game
   draws with the lights on. The game's is a flat-fronted box, 29 cm wide, that
   the blurred lines of the covers hid and the sharp ones show up. Now it is the
   cover itself: the body's skin inside the drawn line, turned about its rear edge
   till the front is 12.5 cm up, 6 mm clear of the skin (the depth has 16 bits),
   with walls down the same line -- so it cannot disagree with it -- and across
   the front a face with the lamps, a picture of its own. The header's headlight
   positions (`+0x38`), where the glow is, moved to the faces' middles.

Traps, for the next car:

- The game's space is **left-handed** (x right, y up, z ahead). A render that
  takes it for right-handed looks right until there are letters on the car.
- The flat card under the car (4 triangles, page 0, `|x|` about 1.05) is its
  shadow: leave it out of the smoothing.
- A panel gap that runs from one chart into another has to end, in each, at the same
  point of the mesh: find the shared edge and carry the point over by it. The game's
  own miss by 2 to 5 cm, unseen while they were blurred.
- The medium, small and tiny models use the same texture: keep their parts of it.
  The rear's, front's and side's charts lie upside down, the hood's does not.
- `car_model.py`'s `_pack_fce` writes 0 for every triangle's flags; the script
  puts them back (1 matte: wheels and arches, 2 the glass, 130 the mirrors).
- Triangles times 0x84 has to fit in the file after its header (`modelWalkable`):
  a model that shares nearly all its vertices can miss it by little.
- The outlines (lamps, slots, the wheel's openings) are measured by hand on each
  car's texture. Steps 1 to 3 need nothing of the car, and wheels little.

**The texture.** The drawn details are taken off the 256 picture and their place
filled from round them (OpenCV's inpainting), what is left -- the shading -- is
made 8 times bigger and blurred, and the details are drawn again on it with cairo:
panel gaps, lamps with their flutes and prisms, slots, handles, the plate's
recess, wheel, brake disc, tread. Where things go is the game's; what they look
like, photographs of the car. The letters' colour is the paint, darker, as they
are pressed into the real bumper. The game's badge is some 10 x 2 texels:
it is kept as it is, its edges made smooth and no more; `--badge emblem.png` puts
a picture there instead, see-through round it or on white: its outline is found
(`emblem_of`), cut into the nose so it follows it, and raised 3 mm with chrome
sides (`badge`; 18 cm wide, `EMBLEM_WIDTH`). The installed car has one, kept as
`build/car-backups/corv-hd/emblem.png`: a run without `--badge` loses it. The new `car00.tga` is the 2048 one made small.

**Panel gaps: the doors' and the hood's only** (`HOOD`, `DOORS`), thin and half
transparent (`SUBTLE`), on both cars. All of them, sharp, read as lines drawn on the
car. `--lines all` draws those, `--lines none` leaves every one out. `heal` (in
`detail_corv_skin.py`) first blends the paint on each side of an old line right across
it, one chart at a time; arches and glass lend it nothing, or their black shows as
smudges. In the backups, `corv-hd-lines` has them all and `corv-hd-nolines` none.

**Going back.** In `build/car-backups`: `corv-orig-model` is the game's,
`corv-detailed-model` the detailed body with the game's texture, `corv-hd` this
one. Copy one's files over `gamedata/carmodel/corv/`, and for the first two take
`car00-hd.png` away and put `car00.tga` back (out of that `car.viv`).

### The Countach in detail

`cout` (2026-12-24): 1687 triangles in its near model, now 4745, and a 2048 texture.
`tools/detail_cout.py` and `tools/detail_cout_skin.py`, on the Corvette's tools; pixel
coordinates there are of the 512 picture times three.

    python3 tools/detail_cout.py build/car-backups/cout-orig-model OUT \
        --badge build/car-backups/cout-hd/emblem.png [--lines all|none] [--install]

- *Smoothing* is two passes and gentle: the car is angular, so normals merge under 28
  degrees only. Decals (the script, Bertone) are lifted back over the smoothed skin
  (`lift`); the script had gone under it.
- *Vents* (`VENTS`, `slats`): the engine covers, the intakes behind the windows and the
  centre deck are cut 25 to 35 mm deep, with a leaf of 6 triangles for each slat. An
  outline has to stay inside its face: the side intake's has cut corners. Floors have
  flag 1, so nothing shines at the bottom.
- *Tail lamps* (`TAILS`): each its own pocket, 10 to 20 mm deep, walls in the paint and
  no frame; the lens is a grid of prisms each with its own light (`glass`).
- *Wheels* have their picture drawn bigger in the sheet (`WHEEL`), so the wheels of the
  medium model have their coordinates moved to match (`pack`).
- *Panel gaps*: the doors' and the hood's only, as on the Corvette.

**Going back.** In `build/car-backups`: `cout-orig-model` is the game's, whole;
`cout-hd` the one in use, `cout-hd-lines` the same with every panel gap,
`cout-hd-nolines` with none. Copy `car.viv`, `car.fce`, `car00.tga`, `exhausts.json`
and, for all but the first,
`car00-hd.png`; for the game's own, take `car00-hd.png` away.

### The Diablo in detail

`diab` (2026-12-24): 688 triangles in its near model, now 6997, and a 2048 texture.
`tools/detail_diab.py`, `tools/detail_diab_skin.py` (px of the 256 picture times six) and
`tools/detail_diab_script.py` (the outlines of the sides' SV), on the Corvette's tools.

    python3 tools/detail_diab.py build/car-backups/diab-orig-model OUT \
        --badge build/car-backups/diab-hd/emblem.png \
        --script build/car-backups/diab-hd/script.png [--install]

- *Cuts are measured in metres*, on a plane (`TAIL`, `SIDE`, `ABOVE`...), not on the texture:
  `Inset.proj`, `.push` (one way in for all of it) and `.pick` (which triangles), new in
  `detail_corv.py`. One outline does both sides, though each side has a chart of its own here,
  and a picture put in a cut is not mirrored. The Corvette and the Countach do not use them:
  their `car.fce` still comes out byte for byte the same.
- *Flat faces that are openings* (`pocket`): the door and window intakes and the roof scoops'
  mouths are quads in the game's mesh; each becomes a rim, walls and a floor.
- *The tail grille* is a net of true hexagons (`NET`), drawn in metres because a px of that chart
  is twice as high as it is wide. A cut inside another cut inherits its picture: give it its own `uv`.
  Its black panel runs under the lamps' housings (`PANEL`), so the tail is one band from lamp to lamp.
- *Panel gaps*: the doors', the hood's and round the pop-up lamps' covers, thin and soft. The
  cover's inner edge is the hood's line; its drawn line and the raised cover are one curve (`LID`).
- *The deck's vents* (`VENTS`), four a side: a shell is outlined round each, the opening cut in it
  over a net that leans back, then the front edge raised 13 mm (`deck_shells`).
- *The raised headlamps*: one block of pressed glass each, let into a face in the paint
  (`headlamps`). Their covers droop towards the outside (`LID_TILT`, 0 on the other cars).
- *Thinning* (`thin`, last): vertices that the cuts left on a straight edge or in a flat are taken
  away, if place, picture and shading stay as they were (`THIN`). About 800 triangles of skin fewer.
- *The door scoop* keeps its own normals (`COVE`): merged with the skin's, it disappeared.
- *The chrome script* is a plate of its own outline, 10 mm off the grille's floor (`script`).
- *Pictures*: the near model's lamps, badge and script have places no other model looks at.
  The wheel's picture is bigger, so the far models' wheels look at a small one (`far_wheels`).
- *The underside's flat picture* stuck out through the wheels, sills and nose: narrowed (`CARD`).
- *Flags*: the tail had 0x80, which `sub_49cfa0` does not read (it takes 1, 2, 4 and 8): dropped.
- *Alpha*: the game's SV has alpha 200, in the secondary colour's range; this car's model lists
  no secondary colours. Here it is 255, black on every paint.
- Not as in the game, after photographs: no white plate at the back, no plate's outline in front,
  no round fuel cap; clear inner lamps in the rear bumper; side markers; louvres in the deck.

**Going back.** In `build/car-backups`: `diab-orig-model` is the game's, whole; `diab-hd` the one
in use, `diab-hd-first`, `-second`
and `-third` the ones before it. Copy `car.viv`, `car.fce`, `car00.tga` and `exhausts.json` over
`gamedata/carmodel/diab/` and take `car00-hd.png` away.

### The Daytona in detail

`dcdy` (2026-12-24), an added car: 708 triangles in its near model, now 6220, and a 2048 texture.
`tools/detail_dcdy.py` and `tools/detail_dcdy_skin.py` (px of the 256 picture times six), on the
Corvette's tools and the Diablo's metre ones; `tools/detail_diab*.py` have to be there.

    python3 tools/detail_dcdy.py build/car-backups/dcdy-orig-model OUT [--band white|red|black|paint] [--install]

- *Parts* (`levels`): the added car had 6, the near ones and a tiny body. Raised lamps are part 12, and a
  car with fewer than 12 parts goes another way (`sub_4bb4c0`) that never draws them. It has 13 now: the
  game's near model is the medium one and, in one piece, the small one.
- *Half a car* is built, the right, and mirrored; x is from the car's middle, 18 mm off the model's zero.
  The two sides were 1 to 2 cm apart in places. One-sided things (filler cap, wipers, plate) come after.
- *The texture is drawn from metres* (`places`): the car's point under each texel, so a gap or the band goes
  on from one chart to the next. The paint is one flat shade: nothing of the old picture's lines is left.
- *The tail* (`PANEL`, `LAMP`): a black hollow 24 mm deep, each lamp 30 mm deeper in it.
- *The bumper* (`bumper`) is a section swept along the tail's own outline, higher in the middle; its bright
  metal is a ramp of sky, horizon and ground (`SHINE`).
- *The nose's grille* has its floor on one plane, whatever the skin does there; the net's hexagons are drawn
  along that slope.
- *Hood hollows and door scallops* run out to nothing at the rear, where they take the skin's own normals,
  or a crease shows.
- *Pop-up lamps* (`popup`): the skin inside `LID` turned up about its rear edge and evened out, two round
  lamps set back under it. `LID` is also the line on the body.
- *The band and the wing* are white, as the added car's grey-white was; `--band` for others. The band is a cut
  of its own, so its edge is clean; the lettering has a picture of its own, turned round for the left side.
- *Rebuilt, not smoothed*: wing, chin blade, mirrors, wheels. The pit under each wing foot is closed.
- *File size*: triangles times 0x84 did not fit (`modelWalkable`), so the file ends in zeros.
- Not as the added car had it: no white letters on the tyres, a plain plate, round mirrors.

**Going back.** In `build/car-backups`: `dcdy-orig-model` is the car as it was, whole; `dcdy-hd` the one in
use, `dcdy-hd-red` the same with a red band and wing. Copy `dcdy-orig-model`'s files over
`gamedata/carmodel/dcdy/` and take `car00-hd.png` and `exhausts.json` away.

### The Viper GTS-R in detail

`dvgr` (2026-12-24), an added car, the 2000 GTS-R Concept: 3108 triangles in its near model, now 7006, and a 2048
texture. `tools/detail_dvgr.py` and `tools/detail_dvgr_skin.py` (px of the 256 picture times six), on the Corvette's,
the Diablo's and the Daytona's tools. Also needs scipy and bpy (the cabin).

    python3 tools/detail_dvgr.py build/car-backups/dvgr-orig-model OUT \
        --parts FOLDER --badge build/car-backups/dvgr-hd/emblem.png [--install]

FOLDER is the unpacked `1996 Dodge Viper GTS (SR2).zip` Leo supplied: only its lens and plate pictures are used, none of
its mesh. It has no licence file, so neither it nor what is made of it goes into git before that is settled.

- *The body stays the Concept's*; the 1996 GTS only says what lamps, outlets and glass look like.
- *Half a car* is built and mirrored, but smoothed with both halves there (`build`): by itself, the middle counts as
  an open edge and gets a ridge 25 mm high.
- *Tighter smoothing by the glass* (`NEAR_GLASS`): its frames are 2 cm wide and folded over, with paint on the glass.
- *Parts* (`levels`): it had 5, the near ones only. Now 13, as the Daytona's: its old near model is the medium one and,
  in one piece without the cabin, the small and tiny ones.
- *Hood*: 11 louvres a side (`OUTER`, `INNER`), 22 mm deep under the front edge and out to nothing at the rear; the
  duct (`NACA`) the same way round. Their floors have flag 1 and their dark is drawn in the skin, so far models show them.
- *Lamps*: `lamp3d` is a can, a bright ring and a domed glass; `BEAMS` places three in each housing.
- *The badge* (`emblem`) is one flat piece, not a cut: a black shield, its silver traced from the picture and raised 3.2 mm.
- *Stripes* (`striped`): where two charts share texels, or a ledge has none to spare, the picture cannot hold a clean
  edge. Those triangles are cut at the stripe in plain colours, or look at a second picture of the nose from above (`NOSE`).
- *The rear glass*: a round tongue of roof hung into it, on the old model too. `close_glass` ends the roof in one line
  and fills the rest with glass; the far models' tongue is made glass in `levels`.
- *Glass is see-through*, so the road showed in an arc between its edge and the cabin: `lining` is a dark band in from
  each pane's edge. A render with opaque glass does not show this.
- *The wheel wells* are rebuilt from the skin's own edge (`arches`), and the cabin is thinned and made 3% smaller, or it
  came through the skin by the filler caps.
- *Side exhausts* are where the car's flames already were; `exhausts.json` has moved to the pipes' ends.
- Not as the added car had it: three bumper outlets, two mesh intakes by the windshield, a plate, side markers.

**Going back.** In `build/car-backups`: `dvgr-orig-model` is the car as it was, whole; `dvgr-hd` the one in use,
`dvgr-hd-first` the one before the rear glass was closed. Copy `dvgr-orig-model`'s files over `gamedata/carmodel/dvgr/` and take `car00-hd.png` away.

### The Murcielago in detail

`lrgt` (2026-12-24), an added car: 2146 triangles in its near model, now 6956, and a 2048 texture. Only its paint and
wheels are new. `tools/detail_lrgt.py` and `tools/detail_lrgt_skin.py` (px of a sheet 1536 wide), on the Corvette's, the
Diablo's and the Daytona's tools.

    python3 tools/detail_lrgt.py build/car-backups/lrgt-orig-model OUT \
        --badge build/car-backups/lrgt-hd/emblem.png --script build/car-backups/lrgt-hd/script.png [--install]

- *The body is the car's own*: no panel is moved, rounded or cut, as Leo asked. A version with smoothed panels looked like
  a bubble, one with hard creases like Roblox; the car's own normals are what makes it look right. Exceptions: the low spoiler
  under the rear bumper is left out (`SPOILER`), the badge is a thin plate, and over the rear wheel two normals at one
  point are made one (`even`), or the light has a spike there.
- *Every triangle has a new place on the sheet* (`own`), told by its number in the game's model (`GROUPS`). The paint has two
  charts, from the side and from above, in metres; what looks ahead or back takes a strip by its height.
- *The shading is the old picture's* (`bake`): taken off the panels, evened out and lifted, so the grain and the black
  smears are gone and the soft light stays. `BAKE` has how far, how much contrast and the darkest paint.
- *Drawn on the flat*: lamps, nets, side slots, intake with its wedge, exhausts, lettering. The headlamp's circles are drawn
  lower than wide (`LEAN`), as the lens lies back.
- *Wheels*: 1416 triangles each: a turned tyre and rim, fifteen spokes with a ridge, hub, drilled disc.
  The game hides a face seen from behind and Cycles does not: the first ones had the tyre's wall and the rim facing inwards, right
  in every render and gone in the game. `turn` takes its rows from the back over the tread and in to the axle.
- *Only the near parts are there* (5, as it came), so it is drawn whole at any distance, as before.

**Going back.** In `build/car-backups`: `lrgt-orig-model` is the car as it was, whole; `lrgt-hd` the one in use. Copy
`lrgt-orig-model`'s files over `gamedata/carmodel/lrgt/` and take `car00-hd.png` away.

### The Scighera in detail

`scig` (2026-12-25), an added car: 1592 triangles in its near model, now 5404, and a 2048 texture. Only the side vents, the
wheels and the arches' edges are new. `tools/detail_scig.py` and `tools/detail_scig_skin.py` (px of the 2048 sheet), on the
Corvette's tools.

    python3 tools/detail_scig.py build/car-backups/scig-orig-model OUT [--install]

- *Vents* (`vents`): the six panels ahead of the rear wheel and in the door, which were painted lines, are one opening
  (`VENT_DEPTH`, 165 mm) with six vanes. A vane's front edge is at the skin and its rear edge 120 mm in (`VANE_IN`), as on the real
  car: dark gaps with thin bright edges from ahead, the vanes' faces from behind. Its top is level while the arc over it rises
  to the rear, which leaves the dark wedges. The outlines follow the painted lines (`LINES`, `ARC`). The two
  in the door are gaps only on the real car; Leo wanted them open too (`WEDGE`).
- *The medium model* has no opening: the flank's chart shows the vents as a picture (`vents_flat`) under the cut.
- *Wheels*: 880 triangles each: a tyre of 32 segments, a deep rim, eighteen slanted spokes (`SWEEP`, as in the car's own
  picture), a hub, a drilled disc. No caliper: it would turn with the wheel.
- *Arches* (`arches`): a corner more on each edge, or the round tyre looks angular beside them.
- *The texture* is the car's 512 one made four times bigger; the far models' wheel pictures are smaller and moved (`far`) to make
  room for the new ones. In `car00.tga`, what did not change is the same texel for texel.

**Going back.** In `build/car-backups`: `scig-orig-model` is the car as it was (`car.viv`, `car.fce`, `car00.tga`,
`exhausts.json`); `scig-hd` the one in use,
`scig-hd-first` the same with the door's two panels shut. Copy `scig-orig-model`'s files over `gamedata/carmodel/scig/` and take
`car00-hd.png` away.

### The Elise GT1 in detail

`lgt1` (2026-12-25), an added car: 7792 triangles in its near model, and a 2048 texture. `tools/detail_lgt1.py` (parts),
`tools/detail_lgt1_body.py` (body) and `tools/detail_lgt1_skin.py` (px of a sheet 1536 wide), on the Corvette's tools.
Needs `bpy` (Blender as a module), `trimesh` and `mapbox_earcut`.

    python3 tools/detail_lgt1.py build/car-backups/lgt1-orig-model OUT --model "2006 Lotus Elise.zip" \
        --badge build/car-backups/lgt1-hd/emblem.png [--lines doors|none] [--install]

- *The body is not the game's own mesh*, unlike the other cars done in detail: it is the surfaces of the reference model Leo
  supplied, fitted (`warp`) to the game car's length, width, height, wheelbase and wheels. The box around it is within
  8 cm of the old one at each end, 1 cm at the sides and the top. Panel gaps are closed (`close_gaps`, `fold`) and
  one half is reduced by Blender's decimate (`simplify`, `BODY`), then mirrored.
- *The game does not draw a face seen from behind* and Cycles does. `seen` looks at the car from all round: faces seen only from
  behind are turned, those seen from both sides are doubled (the copy 1.2 mm in), those never seen are left out.
- *Real depth*: front and side intakes, hood vents, louvres over the engine, tail lamps in their pockets, the arch in the rear
  bumper over the black panel, nets and pipes. `closers` puts dark strips behind the wheel arches, louvres and rear window.
- *Drawn on the flat*: lamps, nets, the doors' lines, the badge. The slot behind the front wheel is gone, as Leo asked.
- *The name on the tail* (`script`): ELISE in raised metal, 540 mm wide and 5.5 mm high off the skin, 208 triangles. Its outlines
  (`SCRIPT`) are traced from a picture of the emblem, the perspective taken out; `SCRIPT_M` is its size and height on the car.
- *The far models* are the game's, painted again with the new openings; the name is not on them.

**Going back.** In `build/car-backups`: `lgt1-orig-model` is the car as it was, whole; `lgt1-hd` the one in use,
`lgt1-hd-first` the same without the name. Copy
`lgt1-orig-model`'s files over `gamedata/carmodel/lgt1/` and take `car00-hd.png` away.

### The Audi 90 IMSA GTO

`a90q` (2026-12-29), an added car (ID 109): 7,444 triangles in its near model, 1,726 far, a 2048 texture. The body is that of
Leo's `1989 Audi 90 quattro IMSA GTO.zip` (no licence in it, so neither it nor what is made of it goes into git), at the real
wheelbase and track, unscaled; half of it is thinned and mirrored. `tools/detail_a90q.py` (parts), `tools/detail_a90q_skin.py`
(the sheet), on the RX-7's and the Elise's tools:

    python3 tools/detail_a90q.py OUT --model "1989 Audi 90 quattro IMSA GTO.zip"
    python3 tools/add_a90q.py OUT            # makes the car; --again: a new body and figures in the folder that is there
    python3 tools/engine_sound.py install a90q
    # then car_classes.py, car_stats.py, career_data.py with --write

- `mend` lays a piece of skin again, smooth, where the model has a latch, a handle or an opening that is drawn or built anew.
  The bumper's vanes, the hood's slats, the scoop, the lamp's hollow and the plate are pockets with parts in them.
- The bands of the grille and the tail lamps sit 4 mm behind the body's edge, so that a thinned edge does not show them ragged.
- `figures` (`add_a90q.py`) says which figures are the real car's and which are estimates. In hidden races, off the line:
  0-100 km/h in 3.3 s (Enzo 3.7, Murcielago R-GT 3.1). Past 250 km/h its pull is under theirs and, from 270, the Diablo's.
- Field 75, the automatic's number of gears, must match the ratios: a clone that kept 8 with five gears divided by a ratio
  of 0 and the car was nowhere (speed NaN in `NFS_SURFACE_TRACE=2`).
- `put` writes the archive at exact sizes: a padded `car00.tga` has another hash, and its HD picture is not found.

### The RX-7 Bathurst in detail

`rx7r` (2026-12-27; `rx7a` is the A-Spec, another car): 7472 triangles in its near model, 2184 in the medium one, and a 2048
texture. `tools/detail_rx7r.py` (parts), `tools/detail_rx7r_body.py` (body) and `tools/detail_rx7r_skin.py` (px of the sheet), on
the Corvette's and the Elise's tools. Needs what the Elise needs, and `shapely`, `scipy`, `opencv`, `pycairo`.

    python3 tools/detail_rx7r.py build/car-backups/rx7r-orig-model OUT --model "Mazda RX-7 FD.zip" \
        --badge build/car-backups/rx7r-hd/emblem.png [--lines doors-hood|none] [--install]

- *The body* comes from the reference model Leo supplied, warped to the game car's size, wheelbase and wheels, as the Elise's.
- *Real depth*: bumper openings with a hexagonal net, the vent behind the front wheel, headlamps and tail lamps in pockets
  (`pocket`: a clean edge, its walls and floor from the outline's own points, so it costs few triangles).
- *Lamp covers*. `clear` carries the body's own skin on over a headlamp; `smoke` is a dark sheet over the three tail lamps, 4 mm
  off the panel. **The game draws a see-through face (flag 2) at one strength, about 85%, whatever the picture's alpha, but leaves
  out texels of alpha 0**: so `covers` in the skin script leaves out every other texel for smoked plastic, and nearly all for clear.
- *A window is not thinned* (`pane`): it has nothing round it to hold its corners, and the windscreen lost a third of its area
  that way. It is laid out anew from its own edge.
- *Seen from right behind, the bumper hides the wheels*, on the game's own model too.
- *How it drives*, by Leo's choice: grip 3.25 (was 2.85), `brake decel` 10.5 (was 9), `turning circle` 8 (was 13.5); all three
  were behind the cars like it. The engine, gears and weight are as they were: 0-100 in 5.1 to 5.5 s and 257 km/h, measured.

**Going back.** In `build/car-backups`: `rx7r-orig-model` is the car as it was, whole; `rx7r-hd` the one in use,
`rx7r-hd-first` the one without the covers, `rx7r-hd-old-handling` the one with the old grip, brakes and turning circle. Copy `rx7r-orig-model`'s files over `gamedata/carmodel/rx7r/` and take
`car00-hd.png` away.

### Desktop (Windows)

Uses the prebuilt SDL3 in `sdl3/`. CMake ≥ 3.15 and a C++17 compiler:

```bash
cmake -B build -DCMAKE_BUILD_TYPE=Release
cmake --build build
```

Run it with the path to your game folder:

```bash
./build/nfs3hp /path/to/game
```

With two arguments the second is the CD path, for data split between an install
directory and the disc.

### CMake options

| Option | Default | Description |
|---|---|---|
| `WITH_MMX` | `ON` | MMX bit in the emulated CPUID. Leave it on: reported absent, the game picks different copy routines and the movie streamer breaks. |
| `WITH_PEDANTIC_FPU` | `OFF` | Every x87 value in 80 bits and the x87's own arithmetic to the bit (`src/lib/x87soft.cpp`). Any GCC or Clang build, Android included (`-Px87Exact`); not MSVC. |
| `NFS_TRACE_MSG` | `OFF` | Message-pump and Glide state tracing. Very verbose. |
| `NFS2_ASSERT_TRAP` | `OFF` | Unsupported-path asserts break into the debugger instead of logging. |
| `NFS_BUILD_FF_TESTS` | `OFF` | Build `force_feedback_checks`, the force-feedback (`lib/forcefeedback.h`) regression test, against an SDL virtual joystick. |
| `NFS_BUILD_MEMORY_TESTS` | `OFF` | Build the guest memory allocator checks and `glidetmu_checks`, the texture atlas regression test. |

## Environment variables

Read once at startup. On Android the launcher sets `NFS_ORIENTATION`,
`NFS_FPS_CAP`, `NFS_GAMMA`, `NFS_BRIGHTNESS`, `NFS_CONTRAST`, the `NFS_TOUCH_*`
keys and one variable per pad button from its own screens, and `NFS_AUDIO_RATE`
from the phone; the rest matter for a desktop run.

### The switches as a file: `nfs3hp.ini`

Every switch below can also live in `nfs3hp.ini`, beside the game data --
`build/game/` for a desktop run, the app's external files directory on Android.
It is read once, at the very start of `main`, before anything asks the
environment for a switch (`settingsLoad`, `native_settings.cpp`), and each line
it has *uncommented* is put into SDL's environment; a switch that is already
there wins over the file, so a launch script and `adb shell am start --ez ...`
keep the last word.

```ini
# NFS_PARTICLES = 1
NFS_PARTICLES = 2
NFS_FLAME_LIGHT = 1.5
```

The file is written out on the first run with every switch the port reads, in
groups, **commented out at the value the port gives it** -- so the defaults have
one place to look at, and a line is changed by removing its `#`. `[Groups]` and
`#` remarks are carried over untouched. The port's own menus change a switch
with `settingsSet` (which also uncomments its line where it stands) and write
the file back with `settingsSave`, so a setting made in a menu is still there
the next time the game starts.

| Variable | Default | Description |
|---|---|---|
| `NFS_FPS_CAP` | `30` | Frame rate the renderer paces presents to. The game's logic is tuned for 30 Hz. Only a frame early for its time waits: a late one, one that already waited for the GPU in the present, or any while the recent mean frame (about 8 frames) is slower than the cap starts the count afresh (`paceFrame`), so the cap never holds back a machine slower than it. |
| `NFS_VSYNC` | adaptive | Where the driver has it, a frame that misses the screen's refresh goes out at once, torn, instead of waiting a whole refresh more (at 30 frames a second on a 60 Hz screen a 34 ms frame was shown at 50); on time, a frame waits for the refresh as before. `strict`: plain vsync. `off`/`0`: no wait in the swap at all -- the default under Wayland, whose EGL has no adaptive interval (a frame a little late waited a whole refresh more: a race at 25 frames a second unpaced played at 17, 2026-12-11) and whose compositor shows the newest frame without tearing; any other value there keeps vsync. Android's EGL refuses it and keeps plain vsync. |
| `NFS_SMOOTH_MOTION` | off | `1`/`on`: each frame drawn as of the moment it is drawn, the cars and cameras carried past the last tick (The world drawn as of the moment it is drawn). Off by default: the frames looked smoother without it. |
| `NFS_SMOOTH_TRACE` | unset | `1`: log each frame's ticks, how far past its tick it was drawn, and how far the player's car was carried. |
| `NFS_FRAMES_IN_FLIGHT` | `2` | Frames the GPU may have queued past the one being drawn, up to 4; `0`: the driver's own. Two since 2026-12-12: one cost 1.5-2 fps on the UHD 630 (`tools/race_bench.py`). With a GPU slower than the pace the driver queued frames, then caught up all at once -- every eighth frame or so held for ~80 ms and the next carried 7-9 ticks, the road jumping back and forth (2026-12-10). A fence after each swap, waited for at the next, spreads that wait over every frame. |
| `NFS_WINDOW` | unset | Desktop only: the window's size as `WIDTHxHEIGHT`, e.g. `1600x900`. Unset, 1280x720 fitted to the display. |
| `NFS_FULLSCREEN` | on | Desktop only: `0` opens a window instead of the whole screen; `1` or unset starts borderless fullscreen, as Alt+Enter's is. |
| `NFS_GAMMA`, `NFS_BRIGHTNESS`, `NFS_CONTRAST` | `1.0` | Applied to the finished frame in the final blit, so menus and movies are covered as well as a race. |
| `NFS_TEXTURE_FILTER` | on | `0`: textures sampled as the Voodoo did -- the game's one level, no levels made, no anisotropy (Texture filtering and the road's grain). |
| `NFS_ANISOTROPY` | `8` | Anisotropic filtering of the textures, at most what the GPU offers; `1` for none. |
| `NFS_ROAD_DETAIL` | `0.35` | How much the road's and the ground's grain lightens and darkens them, 0 to 1; `0` for none. |
| `NFS_OBJECT_DETAIL` | `0.3` | The same for the rest of the world -- walls, buildings, trees, fences, grass, rocks -- finer, on opaque texels only; `0` for none. |
| `NFS_HAZE` | on (`0.8`) | `0`/`off`: the fog worked out at the corners and mixed into its flat colour, as the game has it. A number: how far the fog fades towards the sky behind (Haze, glow, colour grade and anti-aliasing). |
| `NFS_BLOOM` | on (`0.6`) | `0`/`off`: no glow around lights brighter than the sky. A number: how strong. |
| `NFS_GRADE` | on | `0`/`off`: no colour grade per track and light. |
| `NFS_RENDER_SCALE` | `1` | `0.5` to `1` (`1`, `0` or `off`: the whole size): the race's world (track, cars, particles, the whole-picture pass) drawn at that share of the frame's width and height and scaled up; the HUD, mirror, overlay and menus stay at full size. The whole size by default again since 2026-12-12: the 0.7 default of 2026-12-11 was for an Intel UHD that turned out to be held back by another program's CPU load, not the pixels (Drawing the world smaller). |
| `NFS_RENDER_SCALE_AUTO` | off | With `NFS_RENDER_SCALE` under 1, the world's scale moves between 0.5 and it with how the frames keep their time (`adaptScale`): every half second, 5% down while the frames run late for the cap and wait for the GPU, 5% up while they wait for the clock 15% of the period, not up again for 5 s after a step down. A heavy stretch of track is drawn a little softer rather than slower. `0`/`off`: the scale fixed. |
| `NFS_RENDER_SCALE_TARGET` | `1.0` | With `NFS_RENDER_SCALE_AUTO`, the share of the cap's period the machine's own frame time may take before the scale goes down (0.6 to 1.2). |
| `NFS_RENDER_SCALE_LEAST` | `0.5` | With `NFS_RENDER_SCALE_AUTO`, the least scale (0.3 to 1). |
| `NFS_PACE_EVEN` | on | Frames spaced at the machine's own sustained rate (the mean of their time less the wait for the clock), never faster than `NFS_FPS_CAP`: each frame carries about two of the race's ticks instead of runs of one and then seven or eight. `0`: held to the cap only, unpaced while slower than it -- more frames a second, in bursts. |
| `NFS_HIGH_DPI` | on | The window's buffer in the screen's own pixels under a scaled desktop (`SDL_WINDOW_HIGH_PIXEL_DENSITY`). `0`: in the desktop's scaled units. |
| `NFS_FSR` | on | `0`/`off`: with the world scaled (`NFS_RENDER_SCALE` under 1), its picture blitted up bilinear, as before; on, taken up by FSR 1's upscaling (EASU), the whole-picture pass at the world's size for it. Nothing at the whole size (Drawing the world smaller). |
| `NFS_POST_DIRECT` | on | `0`/`off`: on a wet road with the world scaled (`NFS_RENDER_SCALE`), the whole-picture pass reads a copy of the world's picture, as before, not the picture itself (Drawing the world smaller). |
| `NFS_POST_SMALL` | on | `0`/`off`: with the world scaled (`NFS_RENDER_SCALE`), the whole-picture pass drawn at the frame's size, as before; on, at the world's size and blitted up (Drawing the world smaller). |
| `NFS_TREES_3D` | on | `0`/`off`: the game's flat trees, cards, where a 3D model stands in for them (3D trees: Hometown's autumn tree). |
| `NFS_MODEL_TRACE` | unset | `1`: once a second, the 3D trees and their triangles drawn a frame, and which depth they take. |
| `NFS_SSAO` | on (`0.6`) | `0`/`off`: no ambient occlusion. A number up to 1.5: how dark where things meet (Ambient occlusion). |
| `NFS_SHARPEN` | on (`0.5`) | `0`/`off`: no sharpening of the race's picture on its way to the window. A number up to 1: how much. |
| `NFS_HEIGHT_FOG` | on (`0.7`) | `0`/`off`: the game's fog by distance alone. A number up to 1: how far low ground fogs more and high ground less. `NFS_HEIGHT_FOG_SCALE` (50): metres the air thins by e over. |
| `NFS_AA` | `smaa` (`fxaa` on Android) | Anti-aliasing over the race's picture: `smaa` (three passes, sharper), `fxaa` (one, cheaper), or `0`/`off` for none. |
| `NFS_EXPOSURE` | on (`0.7`) | `0`/`off`: no auto-exposure. A number up to 1: how much of the difference from the track's usual brightness is made up (Haze, glow, colour grade and anti-aliasing). `NFS_EXPOSURE_TRACE=1` prints it once a second. |
| `NFS_PAINT` | `gloss` | The cars' paint, every car's: `gloss` (the game's lacquer, shaped by `NFS_CAR_SHINE`), `chrome`, `matte`, `iridescent`, `candy` or `pearl` (The cars' paint). |
| `NFS_IMPORTED_TRACK` | (none) | The imported track last chosen on the Location list, by its folder (`trk013`); written by the menus (Tracks past the nine: imported add-on tracks). |
| `NFS_CAR_SHINE` | `1` | How much the cars' reflection is shaped by how the body faces the view -- sharper highlights, stronger towards the edges -- 0 to 1; `0` the game's own (The cars' paint). |
| `NFS_MENU_SMOOTH` | on | The menus, their car and track map drawn at the window's size with smoothed edges, at most 1200 lines; a number (480 or more) for another most, `0`/`off` for the game's 640x480 stretched (The menus' edges). |
| `NFS_TEXTURE_SHARP` | on | `0`: textures seen larger than they are drawn bilinear, as the GPU does, instead of Catmull-Rom. |
| `NFS_HEADLIGHT_REACH`, `NFS_HEADLIGHT_WIDTH` | `2`, `1.4` | How far the headlights' patch on the road reaches and how wide it is, against the original's (0.25 to 4; `1` and `1` are the original). |
| `NFS_HEADLIGHT_BEAMS` | off | `1`/`on`: the game's own beams in the air, a pale cone before each lit headlight (see Longer headlights). |
| `NFS_SOFT_EFFECTS` | on | `0`: the headlights' pool, the wet road's light streaks and the cars' shadows as the game draws them, hard-edged. |
| `NFS_SHADOW_STRETCH` | `0.7` | How far a car's shadow is stretched away from the sun, in its own half sizes (0 to 3; `0` the original). |
| `NFS_SHADOW_RAIN`, `NFS_SHADOW_NIGHT` | `0.8`, `0.4` | How strong a car's shadow is in the rain and at night, against daylight (0 to 1; `1` unchanged). |
| `NFS_WET_ROADS` | `1` | How wet the road is in the rain -- darker, puddled, reflecting (0 to 2; `0` never). |
| `NFS_ORIENTATION` | unset | `auto` allows both landscape directions; anything else pins one. Must be set before `SDL_Init`. |
| `NFS_CAR_DETAIL_FULL` | on | With Car Detail at High, every car keeps its detailed model and the player's texture size out to the draw distance, in every view, and the limit on how many are drawn at once is lifted. `0` restores the original. |
| `NFS_CAR_SKINS` | on | A car's `car00-hd.png` in place of the 256 x 256 the game makes of its `car00.tga` (A car's texture in HD). `0` for the game's. |
| `NFS_MIRROR_FULL` | on | The rear-view mirror is drawn as the main view is: its distances, the track's detailed models, cars at full detail, the sky with clouds and lightning, car lights and the headlights' light. `0` restores the original short, coarse mirror. |
| `NFS_WIDESCREEN` | on | `0` takes the 1280x720, 1600x900 and 1920x1080 modes back out of the Screen Size list. |
| `NFS_TEXTURES32` | on | `0` has the Voodoo2 driver refuse 32-bit textures again, so the game shrinks them to 16 bits as it used to. |
| `NFS_TEXCOORD_REBASE` | on | `0` leaves far-out texture coordinates as the game sends them (see Projected headlights), to compare. |
| `NFS_DEPTH16` | auto | On where the depth buffer has more than 16 bits and the GPU is not an Adreno 5xx. `0` keeps the GPU's own depth precision, `1` forces the Voodoo's 16-bit steps (see Projected headlights). `ab` switches between the two every 5 s, so both can be compared in one race; the `[GPU]` lines count the frames of each. |
| `NFS_GPU_FILTER` | on | `0` filters every texel in the shader. By default the GPU's bilinear filter takes a pixel whose 2x2 texels lie inside their atlas tile and have no chroma key. |
| `NFS_TEXCOORD_CUT` | off | `1` cuts triangles with far-out clamped texture coordinates along the texture's edges. An experiment, not needed for the headlights. |
| `NFS_NATIVES` | on | `0` runs the generated code instead of every native stand-in for the hot vertex and polygon loops; `vertices` keeps only the three vertex loops; `no-clip` all but the clipping of off-screen polygons (`sub_4c2cd0` and its callers `sub_4c11b0`, `sub_4c12e0`); `no-render` all but the ones in `src/nfs3hp/native_render.cpp`. For comparing speeds. |
| `NFS_RENDER_OFF` | unset | Addresses of functions in `src/nfs3hp/native_render.cpp` to leave to their generated code, e.g. `4bf790,47a880`. |
| `NFS_NATIVE_LOAD` | on | `0` leaves the loading of the game's data to the generated code: RefPack, the FSH textures' alpha scans, FCE models and FRD tracks (`src/nfs3hp/native_loading.cpp`). `NFS_NATIVE_CHECK=load` checks only these, every call. |
| `NFS_MAD` | on | `0` plays the movies with the generated MAD player, decoder and display instead of `src/nfs3hp/native_movie.cpp`; `NFS_MAD_PLAYER=0` and `NFS_MAD_GL=0` leave just the player or the full-colour output generated. `NFS_MAD_CHECK=1` (debug) runs the generated player and checks the native decoder against the generated one ([MAD]). |
| `NFS_TEXTURE_PACK` | `gamedata/texturepack/` | The folder of pictures put in place of the game's, `<side>_<hash>.png` (tools/texture_pack.py); `off`/`0` none (Texture packs). |
| `NFS_TEXTURE_PACK_DUMP` | off | A folder: every picture the game uploads written there under its pack name, once. |
| `NFS_THRASH_GL` | on | `0` draws through the old renderer, the Voodoo2 emulated over a texture atlas with its filtering done in the shader, instead of `ThrashRenderer`, which gives each of the game's textures an OpenGL texture of its own and lets the GPU filter, wrap and clamp it. |
| *(release)* | | A release build writes nothing to the log and takes none of these flags: the native code is built with `NFS_RELEASE` (log priority critical, SDL's direct Android logging compiled out through `android/app/jni/sdl_quiet.h`), the Java side logs through `AppLog`/`SDLLog` only when `BuildConfig.DEBUG`. Use the debug build (`-Pandroid10`) for diagnostics. |
| `NFS_FPU_EXTENDED` | on | Races at the x87's extended precision, as the Modern Patch runs them; `0` races in single precision, as the original (see The x87's precision). Every player of a network race needs the same. A debug build takes it from a launch: `adb shell am start -n dev.nfs3hp.port/.SplashActivity --ez fpu_single_races true`. |
| `NFS_NATIVE_AI` | on | `0` runs the generated sub_4064f0 and sub_4070c0 instead of their decompiled C++ (`src/nfs3hp/native_ai.h`). A debug build takes it from a launch: `--ez native_ai_off true`. |
| `NFS_AI_REALIGN` | `1` | How hard an opponent knocked off line by a wall or a car turns back to the way it wants to go, for 1.5 s after the knock; up to `2`, `0`/`off` none (The opponents' driving, tuned). |
| `NFS_AI_TUNE` | on | `0`: the opponents drive as the game has them -- no getting unstuck, no looking ahead for splits, no flashing, no characters, no extra pace (The opponents' driving, tuned). |
| `NFS_AI_PACE` | `1.06` | How much harder the opponents pull (their aim for speed times half the difference), 0.5 to 2; `1` the game's difficulty. |
| `NFS_AI_EXPERT` | `1.12` | The Beginner pace (`NFS_AI_BEGINNER`) for Expert opponents: their engines' pull and the speed they aim for, 1 to 1.5; `1`/`off` as the game has it. |
| `NFS_AI_CARS` | `1` | Opponents keep off one another (a soft priority below objects and walls); `0`/`off` none (High-speed driving). |
| `NFS_AI_GYRO` | `1` | A PD controller on each opponent's yaw rate keeps it pointing along the track: slides and spins are caught, only a huge hit turns it far; `0`/`off` none, up to `2` (High-speed driving). |
| `NFS_AI_RUBBER` | `1` | A racer far behind the player (350 m and more) is helped to catch up -- aim speed, pull and grip, up to 1.1 km -- without passing racers on the way or the player; never slows the ones ahead; `0`/`off` none, up to `2` (High-speed driving). |
| `NFS_AI_RAIN` | `0.5` | How much of the rain the opponents feel, `0.1` to `1` (1 the game's whole): the share not felt is given back as pull (the wet's tenth off it), the pace through corners and grip; nothing in the dry (High-speed driving). |
| `NFS_AI_GRIP` | `2.5` | More sideways grip for every opponent racer, up to `3` times: the slide the tyres did not hold is taken away at once, the bend braking counts on it too (High-speed driving). |
| `NFS_AI_FAST` | `1` | Opponents drive the bends at the game's own aim, no braking of their own (as before `bendCap`: quick, now and then into a wall, put back at once after a hard hit); `0`/`off` the careful driving, braking for the bend ahead. `NFS_AI_BEND` set decides the braking by itself. |
| `NFS_AI_BEND` | `1` | Opponents brake for the bend ahead: the aim speed is cut to what the bends within ~4.5 s of drive allow (`bendCap`); up to `2` brakes earlier, `0`/`off` none (High-speed driving). |
| `NFS_AI_MARGIN` | `1` | The pace and corner boosts fade to nothing for aims from 45 to 70 m/s; `0` leaves them whole (High-speed driving). |
| `NFS_AI_DODGE` | `1` | Opponents steer round solid objects in the road (boulders, walls, pillars; not trees/lamps, which they knock down) and ease off if still on one close up; `0`/`off` none (High-speed driving). |
| `NFS_AI_FORK` | `1` | Opponents get past an object in the middle of a split in the road: they keep looking past a split node their line clears, and with no lane free by the full dodge margins squeeze through the widest gap left; `0`/`off` the dodging as it was (Solid objects in the road). |
| `NFS_AI_LINE` | `1` | Opponents cut bends: the lane `[+0x7b4]` is moved to the inside of the bend ahead, up to 85% of the way to the edge for a bend of 0.3 rad or more; up to `1.5`, `0`/`off` the game's lane (High-speed driving). |
| `NFS_OPPONENT_CARS` | on | `0`/`off`: the opponents drawn from the retail cars only, as the game has it. On: any car of their class an opponent may drive, added ones too, the first of them a copy of the player's (The grid). |
| `NFS_BLOCK_DETAIL` | on | `0`/`off`: the track's own detail levels for the blocks it holds at less detail whatever their distance. On: those left to the distance like the rest, all of it at View Distance Full (Blocks held at less detail). |
| `NFS_HORIZON_WRAP` | on | `0`/`off`: the horizon's mountains and clouds as the game's flat strip, which a widescreen view, the speed's widening or the nitro can see past at one side. On: the strip bent round the camera (The horizon wrapped round the camera). |
| `NFS_GRID_TRAFFIC` | on | `0`/`off`: a full grid has no traffic, as the game has it. On, Traffic can be chosen with a full grid, and it is a third of the usual: two cars for one player (The grid). |
| `NFS_PURSUIT_GRID` | on | `0`/`off`: Hot Pursuit always one opponent, as the game has it. On, its Number can be chosen; a full grid is six opponents, as many as the cops' radio has banks for (The grid). |
| `NFS_AI_TRACE` | off | `1` logs which car each opponent is at the start of a race, then each opponent once a second (and where the cops and the traffic are), every step it takes to get unstuck, every split it steers round and every time it flashes the player (`[AI]`). |
| `NFS_PLAYER_COLLISIONS` | on | `0`/`off`: the player's car does not collide with other cars -- opponents, traffic, cops (Timing the opponents against a target). |
| `NFS_AUTORACE` | off | `1`: straight into a race with no one driving, the result written and the game ended once the opponents are done; `NFS_AUTORACE_TRACK`, `_LAPS`, `_WEATHER`, `_TIME`, `_CLASS`, `_SKILL`, `_LIMIT`, `_RESULT` (Timing the opponents against a target). `tools/tune_difficulty.py` sets them. |
| `NFS_HEADLESS` | off | `1`: no window shown, no vsync, focus ignored (for `NFS_AUTORACE`). |
| `NFS_VIEW_FROM`, `NFS_WORLD_DUMP` | unset | `"x y z tx ty tz"`: the race's main view from that place towards the other, no car drawn; a folder: the 40th race frame without its HUD, half size, as `frame-00000.bmp` there. For `tools/make_loading_screen.py`. |
| `NFS_TIME_SCALE` | `1` | The game's timers, the race's clock among them, this many times faster, up to 16; the frame cap raised as much. |
| `NFS_NET_PORT` | `9803` | TCP port of network races, as the Modern Patch has it; the launcher's Network screen offers the original's `1030`. |
| `NFS_NET_TRACE` | off | `1` (extra `net_trace`) writes a network race into the log: EA's comm library events and packet sends (`[COMM]`), up to 400 datagrams per socket instead of 16 (`[NET]`), and each new indirect call target once per thread after the IPX transport opens (`[CALL]`). For finding where two machines stop on the way into a race. |
| `NFS_FE_NATIVE` | on | `0` leaves every hooked decompiled menu function, the screens' and the engine's, to the generated code (see Decompiled menus); the main menu, what it calls of the menu loop and the dialogs, and the controls' screens are native whole and stay native. |
| `NFS_FE_NATIVE_OFF` | unset | A list of generated functions, `sub_437e00,sub_438260`, left to the generated code while the other decompiled ones run. |
| `NFS_NATIVE_CHECK` | off | `1` runs each native stand-in against the generated code and logs any difference (`[NATIVE]`). The polygon and car loops are compared over all of guest memory once a second. Slow, and draws some triangles twice. `clip` checks only the stand-ins of the clipping (both ways to the screen, the car's quad mesh included), the track, the effects, the car lights and detail, the objects and the vector math, every call; the small helpers called from hundreds of places are checked on every 64th call. |
| `NFS_AUDIO_RATE` | unset | The output's own sample rate. The game mixes at 22050 Hz and SDL converts to this; a device opened at any other rate is resampled by Android, off its low-latency path. Unset, the device opens at SDL's default. |
| `NFS_VOLUME` | `1.8` | How far the game's sound is lifted on its way to the device (`include/lib/loudness.h`, applied in `src/nfs3hp/native_sound.cpp`), 0.1 to 8. Above -2.5 dBFS the lifted sound's peaks are rounded off (a soft saturator), and a limiter that looks 3 ms ahead holds what is left under -1 dBFS; `1` leaves the mix as the game made it. Higher is louder but rounds off more of the sound. The Audio screen's own sliders start where the game sets them -- 100 of 127 for the music, 127 for speech (`sub_472520`) -- and raising them to 127 is the other way up. Nothing here turns the sound down; a desktop mixer showing this port below 100% is the sound server's doing (see *The desktop mixer's remembered volume*). |
| `NFS_MINIMAP` | on | The port's minimap, Stationary or Rotating and scaled as the HUD options' Map display and Map Scale say; `off`/`0`: the game's own map (The minimap). |
| `NFS_MINIMAP_SCALE` | `1` | A zoom on top of the menu's Map Scale: 2 twice as close, 0.5 twice as far (0.1 to 5). |
| `NFS_MINIMAP_TRACE` | off | `1`: once a second, where the minimap is and how the track's nodes lie against the player's car. |
| `NFS_AI_BEGINNER` | `1.23` | How much quicker Beginner opponents are: their pull and the speed they aim for (in the wet 60% of it through the corners); `1`/`0`/`off` for the game's Beginner, up to 1.5 (The opponents' driving, tuned). |
| `NFS_LED_COUNTDOWN` | on | `0`/`off`: the start's 3, 2, 1, GO in the game's own solid letters, not on the panel of lamps (The start's countdown on a panel of lamps). |
| `NFS_NOW_PLAYING` | on | `0`/`off`: no panel naming the song as a race starts. `1`/`on`: it stays five seconds; another number up to 30: that many (The song now playing). |
| `NFS_NEXT_SONG_KEY` | `0x5d001b04` (`]`) | The key that starts the next song in a race, as the game writes a binding: its character << 24, its scan code << 8, 4 for the keyboard. Set from Controls (Next song); `0` for none (The song now playing). |
| `NFS_RADIO` | on | `0`/`off`: the game's own music, no radio. On, a race plays the MP3s in `USER/MUSIC` instead (The radio). |
| `NFS_RADIO_TRACE` | off | `1`: which channel the race music's frames go to -- its decoder, the rate and the resampler's step, and the channel's volume and reverb send, the first time one does, whether the radio's or the game's own music's; and how much of each radio track there was as it plays out (`[RADIO]`). |
| `NFS_HEADLIGHT_OBJECTS` | on (`1.6`) | `0`/`off`: the player's headlights light only the road, as the game has them. A number: how bright they are on the walls, fences, trees and buildings (Headlights on what stands by the road). |
| `NFS_SIGN_REFLECT` | on (`3`) | `0`/`off`: the road signs are lit as anything else. A number up to 10: how much they shine back under the headlights (Headlights on what stands by the road). |
| `NFS_SIGN_TRACE` | unset | `1`: log each picture taken for a sign, with its hash; `2`: each white-and-black picture that might be one too. |
| `NFS_SIGNS_ADD`, `NFS_SIGNS_NOT` | unset | Hashes (hexadecimal, comma-separated, as `NFS_SIGN_TRACE` logs them) of pictures to take for signs, or to leave out. |
| `NFS_BLUR_MODE` | `depth` | `triangles`: the motion blur on the left and right triangles of the picture, as before; `depth`: by how near a pixel is and how far from the middle (Motion blur by depth). |
| `NFS_BLUR_HALF` | off | On: the motion blur worked out at half the world's size and read back (Motion blur at half size), cheaper and softer; off (the default again since 2026-12-12), in the composite at the frame's size. |
| `NFS_BLUR_BENCH` | unset | `1`: the motion blur whole whatever the speed, its streaks straight out from the middle -- for `tools/bench_fps.sh`, whose car stands still (Motion blur at half size). |
| `NFS_MOTION_BLUR` | on (`2`) | `0`/`off`: no motion blur. A number up to 2: how strong the streaks are (Speed you can feel). |
| `NFS_LIGHT_GLOW` | on (`1`) | `0`/`off`: the lamps' glow as the game has it, a star of spikes. A number up to 3: how strong the halo round the soft glow (The lamps' glow, and their trails). |
| `NFS_LIGHT_FLARE` | on (`1`) | `0`/`off`: no sideways lens streak on the lamps. A number up to 3: how strong. |
| `NFS_LIGHT_TRAILS` | on (`1`) | `0`/`off`: no streak. A number up to 3: how long the short streak under each lamp at speed, on the screen. |
| `NFS_TAILLIGHT_TRAILS` | on (`1`) | `0`/`off`: no trails behind the cars' tail lights. A number up to 3: how long they grow with speed, from 80 km/h (The lamps' glow, and their trails). |
| `NFS_PARTICLES` | on (`1`) | `0`/`off`: the game's own dust and sparks. A number up to 3: how much dirt is thrown (Dust, grit and sparks of the port's own). |
| `NFS_EXHAUST_FLAMES` | on (`1`) | `0`/`off`: no flames out of the cars' exhausts when they gear up (Exhaust flames when gearing up). |
| `NFS_EXHAUST_DEFAULTS` | off (`0`) | `1`/`on`: a car with no exhausts marked gets two default pipes at its rear corners, and so flames too (Exhaust flames when gearing up). A marked car keeps its own. |
| `NFS_FLAME_LIGHT` | on (`1`) | `0`/`off`: no pool of light on the road under each exhaust flame. A number up to 3: how strong (Exhaust flames when gearing up). |
| `NFS_WEATHER_MIN` | `0.3` | The least rain or snow that falls, of the port's fallback rate (700 drops / 120 flakes a second), however few the game throws: it had eased away to nothing after a while on one track while the lens drops went on. `0` the old behaviour (Weather). |
| `NFS_WEATHER_MAX` | `2.5` | How heavy the rain or snow comes at its heaviest, against the mean, which is as much as the game throws; it comes and goes over the race (The weather's flakes and drops, the port's own). 1 to 10; `1` steady. `NFS_WEATHER_TRACE=1` prints the game's rate and the weather's once a second. |
| `NFS_LENS_RAIN_TURN` | `1` | How far the turns push the raindrops on the view across it (turning right they go left), more the faster; up to `2`, `0`/`off` none (Rain on the lens). |
| `NFS_LENS_RAIN_SLIDE` | `1` | How fast the raindrops on the view run down it; up to `2`, `0`/`off` they stay where they land (Rain on the lens). |
| `NFS_LENS_RAIN` | `1` | How many raindrops on the view in the rain, magnifying what is behind them, streaking off at speed, none under a roof; up to `2`, `0`/`off` none (The weather's flakes and drops, the port's own). |
| `NFS_PUFF_TRIM` | on | `0`/`off`: every puff of spray and dust drawn as its whole quad, not only as far as it shows (Puffs only as far as they show). |
| `NFS_PARTICLES_HALF` | on | `0`/`off`: the spray's mist and the smoke drawn full size rather than in a half-size layer (The weather's flakes and drops, the port's own). |
| `NFS_PERF_TRACE` | unset | `1`: once a second, what the port's particles cost the game thread (and the mirror's), how many there are and how many are added a frame, and where the GL thread's time goes in a race frame -- the world, the particles, the rest of the whole-picture pass -- each ended by a `glFinish`, so slower while it is on (`[PERF]`); and at once, any frame over 35 ms on the game thread, with the textures the game uploaded in it, their size and the time they took (`[PERF] slow frame`). `2`: each costly effect left out in turn, two seconds each -- haze, bicubic textures, grain, the wet road, headlights on objects, object shadows, motion blur, FXAA, glow, the lamps' halo, light trails, lens rain, auto-exposure -- and a line for each of the times without it, to find what each costs on this GPU; the picture changes as it goes. |
| `NFS_FPS_METER` | unset | `1`/`on`: a frame rate meter in the picture's top right corner over a race, over the rest of the overlay -- the frames a second of the last half second (red under 20), and a line of the last 30 s from 0 to 30 (more held at the top), in bins of a quarter second; the game thread's rate, a frame each swap (`native_fps_meter.cpp`). |
| `NFS_GPU_TIMERS` | unset | `1`/`on`: where the GPU's time goes in a frame, without stalling it -- a timestamp query at each mark the GL thread passes (waiting: from the last swap to the frame's first draw; the world; particles; the lamp layer's levels; exposure; glow; the shadows' rays; SMAA; the blur's half-size draw; the composite; the HUD; the overlay; the present; the swap), read back frames later, and once a second each part's average (`[GPU]`, `gputimer.cpp`). Desktop GL only. |
| `NFS_LEAN` | on | `0`/`off`: the shaders without their savings, to compare (What of a track's things is drawn). |
| `NFS_MODELS_CULL` | on | `0`/`off`: a track's own things drawn also where walls or ground hide them, or where they are under a pixel (What of a track's things is drawn). |
| `NFS_MODELS_THIN` | on | `0`/`off`: things small on the screen drawn from all their triangles. |
| `NFS_FRAME_TRACE` | unset | `1`/`on`: once a second, where the game thread's time went a frame (`[FRAME]`, `frametrace.cpp`): its own CPU (the thread's clock), and its waits -- for the GL thread's last frame (`present`), for the clock's pace (`pace`, `NFS_FPS_CAP`), for another of the game's threads to hand the context over (`context`), in the game's own Sleep (`sleep`) and its WaitForSingleObject / WaitForMultipleObjects (`events`); the rest unaccounted for (the system's own: other threads, page faults, a slower clock). |
| `NFS_PROFILE` | unset | `1`/`on` (Linux): the game thread's CPU sampled every 1 ms of it (a timer on the thread's own clock, SIGPROF, `backtrace`), the stacks written every 5 s to `NFS_PROFILE_OUT` (`game/bench/profile.raw` beside the executable); `tools/profile_report.py` lists where the time went, self and inclusive, by the executable's symbols (`profiler.cpp`). |
| `NFS_WEATHER_PARTICLES` | on | `0`/`off`: the game's own flakes and drops, drawn as squares cut out of nothing, instead of the port's (The weather's flakes and drops, the port's own). |
| `NFS_SPRITE_TRACE` | unset | `1`: one line for each kind of draw in the frame -- the texture the game gave it, its format and levels, whether and by what colour it is cut out, what it is blended by, its depth and clip. For finding a sprite that is cut out by nothing. |
| `NFS_CHROMA_TRACE` | unset | `1`: print each colour the game cuts its pictures out by, once each (`[CHROMA] keyed out: 0x0000f800 (0,248,0)`), for telling one picture's key from another's. |
| `NFS_TYRE_SMOKE` | on (`1`) | `0`/`off`: the game's own pictures for the smoke off a wheel spinning or locked. A number up to 3: how much more of the port's, and thicker (Tyre smoke). |
| `NFS_EXHAUSTS_TRACE` | unset | `1`: print each car's exhausts, every tip's place and the flame colour, as the loader read them, before the game starts, and during a race a line for each car the first time it shifts up, pops on a downshift, crackles on the overrun, revs at a standstill, or is given the defaults -- and the revs a car at rest climbs to, every 1000 rpm. |
| `NFS_WHEEL_SPRAY` | on | `0`/`off`: the game's own spray off a wet road instead of the port's (Grass, and spray off a wet road). |
| `NFS_SNOW_SPRAY` | on | `0`/`off`: no frost off a tyre on snow (Frost off snow). |
| `NFS_LEAVES` | on (`1`) | `0`/`off`: no leaves on the wind on Hometown and Country Woods. A number up to 3: more of them (Leaves on the wind). |
| `NFS_LEAVES_TEST` | unset | `1`: leaves on every track, a gust every 1 to 3 s. |
| `NFS_LEAVES_TRACE` | unset | `1`: log each gust and, once a second, how many leaves are in the air. |
| `NFS_DUST` | on (`1`) | `0`/`off`: no dust on the wind on Redrock Ridge and Lost Canyons (weather off only). A number up to 3: more of it (Dust on the wind). |
| `NFS_DUST_TEST` | unset | `1`: dust on every track, a gust every 1 to 3 s. |
| `NFS_DUST_TRACE` | unset | `1`: log each gust and, once a second, how much dust is in the air. |
| `NFS_GAME_SPRITES` | off | `1`/`on`: the game's own particle sprites drawn again -- the pool's turned squares and the drops that land on the camera, none of them cut out by anything. Off, they are drawn only where the port leaves a kind to the game: its particles or one of their switches off, or split screen (The game's own sprites are not drawn). |
| `NFS_SUN_GLARE` | on (`1`) | `0`/`off`: no glare from the sun. A number up to 3: how strong (Sun glare); by day with no weather only. |
| `NFS_GRIP_ON_OPPONENTS` | on (`1`) | `0`/`off`: grip by terrain for the player's car only, not every car (Grip by terrain). |
| `NFS_SLIPSTREAM` | on (`1`) | `0`/`off`: no slipstream. A number up to 3: how strong the push behind another car (Slipstreaming). |
| `NFS_SLINGSHOT` | `1` | The player's push on pulling out of a slipstream (`native_boost.cpp`): its strength, up to 3; `0`/`off` for none. |
| `NFS_SLINGSHOT_PUSH`, `_SECONDS` | `6`, `2.5` | m/s² at its start, and the seconds it wears down to none over. |
| `NFS_SLINGSHOT_FOLLOW`, `_FULL` | `0.75`, `2.5` | Seconds in a slipstream to earn one, and for all of it (less: that share). |
| `NFS_LAUNCH` | `1` | The player's launch at the start: its strength, up to 3; `0`/`off` for none. |
| `NFS_LAUNCH_PUSH`, `_SECONDS` | `3`, `1.5` | A perfect start's push, m/s², worn down over these seconds. |
| `NFS_LAUNCH_REVS_LOW`, `_HIGH`, `_THROTTLE` | `0.85`, `0.99`, `0.9` | A perfect start: the revs as a share of the redline, and the throttle, as the cars are let go. Over `_HIGH`: wheelspin. `NFS_ACTION_TRACE=1` logs each launch. |
| `NFS_LAUNCH_SPIN`, `_SECONDS` | `3`, `0.6` | Wheelspin's hold-back, m/s², and for how long. |
| `NFS_SLIPSTREAM_TRAILS` | on (`1`) | `0`/`off`: no air lines round the player's car in a slipstream (Slipstreaming). |
| `NFS_SLIP_ICON` | on | `0`/`off`: no icon with the slipstream's time at the bottom left (Slipstreaming). |
| `NFS_NITRO` | on (`4`) | `0`/`off`: no nitro. A number up to 8: how hard it pushes -- 4 by default, twice the push it first had (Nitro). |
| `NFS_NITRO_PUSH` | `5` | m/s2 the bottle adds at a standstill, less the faster the car goes; up to 15 (Nitro). |
| `NFS_NITRO_SECONDS` | `3` | How long a full bottle burns, up to 10 (Nitro). |
| `NFS_NEAR_MISS_SPEED` | `48` | km/h of velocity difference a pass of a traffic car needs to be a near miss, up to 300 (Nitro). |
| `NFS_NEAR_MISS_LATERAL` | `4.5` | m across the player's line, centre to centre, a traffic car may pass and still be a near miss, up to 10 (Nitro). |
| `NFS_NITRO_KEY` | `0x00002a04` | The key that lights it: a binding's character, scan code and device. Left shift as shipped; Controls writes it (Nitro). |
| `NFS_NITRO_UI` | on | `0`/`off`: no bottle on the HUD (Nitro). |
| `NFS_NITRO_FILL` | `1` | How quickly the race fills the bottle, a multiplier on the slipstream's, a drift's and a jump's, up to 5; `0`/`off` for a bottle nothing fills (Nitro). |
| `NFS_NITRO_PRESET` | `0` | `0` (Endurance) to `1` (Power): the player's bottle empties up to 30% faster and pushes up to 40% harder; the Car Tuning screen's Nitro slider writes it (Nitro). |
| `NFS_NITRO_CHARGE` | unset | `0` to `1`: pins the bottle's level there, for a look at the gauge (Nitro). |
| `NFS_NITRO_SHAKE` | `1.5` | `0`/`off`: no rumble of the camera while it burns. A number up to 5: how big, against the bumps at speed (Nitro). |
| `NFS_NITRO_SHAKE_RATE` | `9` | How quick the rumble is, a second, from 1 to 30 -- the rumble at speed's too (Nitro). |
| `NFS_SPEED_SHAKE` | `0` | No rumble of the camera at speed. `on`/`1`, or a number up to 5: how much of its size, half the nitro's first (Nitro). |
| `NFS_NITRO_SOUND` | `2` | `0`/`off`: no nitro sound. A number up to 3: how loud the whoosh as it lights and the hiss while it burns (Nitro). |
| `NFS_NITRO_AI` | on | `0`/`off`: the opponents have no nitro of their own (Nitro). |
| `NFS_NITRO_AI_FILL` | `30` | Seconds for a full bottle of an opponent's, from 2 to 300 (Nitro). |
| `NFS_OPPONENT_LIST` | on | `0`/`off`: the game's own standings table instead of the port's list. |
| `NFS_OPPONENT_LIST_SIZE` | `1` | The nearest opponent's line and the markers' size, 0.5 to 2: the race's HUD menu's Opponent List Size slider writes it (Size, under the opponent list). |
| `NFS_LAKES` | on (`1`) | `0`/`off`: a car that drives into a lake stands on its bed, with no splash and no reset (ground.txt). |
| `NFS_AUTORACE_BACKWARD`, `NFS_AUTORACE_MIRROR` | | `1`: the automatic race in reverse, on the mirrored track. |
| `NFS_GROUND_TEST` | | `node across x z speed`, more after `;`: puts the player's car there every 3 s, and logs it (Making a track). |
| `NFS_WATER` | on (`1`) | `0`/`off`: the game's own pictures of water and waterfalls, and no sea pass on Atlantica and Aquatica; up to 1, how much of the port's (Water). |
| `NFS_KNOCK_TREES` | on (`1`) | `0`/`off`: trees and lamp posts stand as the game has them, solid (Trees and lamp posts knocked down). |
| `NFS_TREE_MASS` | `1` | Times 150 kg: how much a tree slows the car that knocks it down; `0` for none. |
| `NFS_LAMP_MASS` | `1` | Times 70 kg: the same for a lamp post. |
| `NFS_KNOCK_RESPAWN` | `10` | Seconds before a knocked-down tree or lamp post stands again. |
| `NFS_CRASH_SHAKE` | `2` | How hard the camera shakes and vibrates on a hit, a scrape or a hard landing; up to `3`, `0`/`off` for none (Crashes you feel). |
| `NFS_TYRE_MARKS` | on | `0`/`off`: the game's tyre marks, faint and kept until 64 blocks of them are used (Tyre marks). |
| `NFS_TYRE_MARKS_LIFE` | `60` | Seconds a tyre mark lasts, fading over its last six. |
| `NFS_BODY_MOTION` | `1` | How much the cars' bodies lean in corners, tilt on slopes and settle on landing, as drawn only (the driving is untouched); up to `3`, `0`/`off` none (Bodies on their springs). |
| `NFS_WHEEL_SPIN` | on | `0`/`off`: the wheels turn as the game has them, no faster past 54 km/h (Wheels that turn as fast as they roll). |
| `NFS_SUSPENSION` | `1` | The cars drawn on the road, each wheel on its own ground (Cars that stand on the road); up to `3`: more travel; `0`/`off`: 14.5 cm over it, as the game has them. |
| `NFS_TYRE_PATCH` | `1` | The dark patch under each tyre; up to `2`: darker; `0`/`off`: none. |
| `NFS_WHEEL_TRACE` | off | `1`: the gaps under the first player's tyres, once a second (`[WHEEL]`). |
| `NFS_AIR_STEER` | `0.2` | How much the steering turns the player's car in the air; up to `3`, `0`/`off` none (Steering in the air). |
| `NFS_AIR_PITCH` | `0.2` | How much the pedals tip the player's car in the air: the brake the nose up, the throttle down; up to `3`, `0`/`off` none (Steering in the air). |
| `NFS_SOUND_TRACE` | off | `1`: every sound the game starts (`sub_4182b0`) as a `[SOUND]` line -- the race clock, the bank's handle, the patch, the note and volume, and whether the weather is rain or snow -- to compare a dry lap with a rainy one when a sound is missing (the brake/handbrake squeal in rain, 2026-11-28). |
| `NFS_CRASH_SOUND` | on | `0`/`off`: the game's crash and scrape sounds as they were, none of the port's crash, no pitch by the hit. |
| `NFS_CAR_REV` | `1` | A car picked on a car screen's list revs its engine once, with the sound it races with (Engine sounds). Up to `2`: louder. `0`/`off`: none. |
| `NFS_SHIFT_SOUND` | `1` | The gear change heard in every view, as loud against the engine as in the cockpit (Engine sounds). Up to `2`: louder outside the cockpit. `0`/`off`: the cockpit view only, as the game had it. |
| `NFS_SELF_RIGHT` | on (`1`) | `0`/`off`: no soft gyroscope; a car toppled on its side may stay there. A number up to 3: how strongly cars are turned back upright (Cars right themselves). |
| `NFS_AIR_ROLL_CTRL` | `0.35` | How much the brake with a turn key rolls the player's car in the air (right rolls it right); it depends on the car's mass; up to `3`, `0`/`off` none (Steering in the air). |
| `NFS_AIR_ROLL_DAMP` | on (`1`) | `0`/`off`: cars keep their roll in the air, as the game has it. A number up to 3: how fast it dies away (Cars roll less in the air). |
| `NFS_AIR_SPEED` | on | `0`/`off`: a car off its wheels is dragged down by the game, as it has it, so a jump costs speed the ramp never took. On, the speed it took off with is put back each tick, its fall left to gravity; a hit in the air still loses what a hit loses (Cars keep their speed in the air). |
| `NFS_FAST_LOAD` | on (`1`) | `0`/`off`: the loading picture's frames paced and all shown, as before (A race loads in a moment). |
| `NFS_SURFACE_GRIP` | on (`1`) | `0`/`off`: every surface as the game has it. A number up to 3: how much the player's car feels grass, dirt, snow and mud (Grip by terrain). |
| `NFS_TRAFFIC_WEIGHT` | `0.5` | How heavy the traffic is against the game's, 0.1 to 2; `0`/`off` for the game's (Traffic lighter). |
| `NFS_COP_WEIGHT` | `1.25` | How heavy the cops are against the game's, 0.1 to 3; `0`/`off` for the game's (Traffic lighter, cops heavier and faster). |
| `NFS_COP_PACE` | on (`1`) | `0`/`off`: the cops' cars as the game has them. A number up to 3: how much of the tuning (Traffic lighter, cops heavier and faster). |
| `NFS_SPIKE_STRIPS` | off | `1`: cops lay spike strips (in the making; Spike strips). |
| `NFS_EMP` | on | `0`/`off`: no EMP at all, the cops' or the player's (The cops' EMP). |
| `NFS_COP_BACKUP` | `2` | Cops added to a Hot Pursuit where the player is a cop, called by H to ram the chased racer for 20 s, then 15 s to be ready again (up to 4); `0`/`off` for none (Backup for the player's cop). |
| `NFS_BACKUP_UI` | on | `0`/`off`: no BACKUP UNITS gauge on the HUD (Backup for the player's cop). |
| `NFS_COP_BACKUP_TRACE` | unset | `1`: log each call for backup and what became of each cop. |
| `NFS_EMP_AI` | on | `0`/`off`: the cops never fire theirs; a player driving a cop still has one. |
| `NFS_EMP_KEY` | `0x65001204` | The key a player driving a cop picks its target with (it fires by itself, charged and locked): a binding's character, scan code and device. E as shipped; Controls writes it (EMP). |
| `NFS_EMP_LOCK_RANGE` | `200` | m: the target ahead within this to lock on, up to 1000. |
| `NFS_EMP_LOCK_SECONDS` | `2` | Seconds to a full lock, up to 30. |
| `NFS_EMP_SPEED` | `0.5` | The share of its top speed a car under an EMP is held under, up to 1. |
| `NFS_EMP_HANDBRAKE_SECONDS` | `1.5` | How long the handbrake is pulled as an EMP hits, up to 5. |
| `NFS_EMP_SECONDS` | `15` | How long an EMP lasts on an opponent, up to 60; on the player's own car half that. |
| `NFS_EMP_ACTIVATE_SECONDS` | `1.5` | s a fired EMP takes to land, its target held within the lock's reach all that while, or it fails; up to 10. |
| `NFS_EMP_RECHARGE` | `10` | Seconds a charger takes from empty to full, the cops' and the player's, up to 120. |
| `NFS_EMP_UI` | on | `0`/`off`: no charger on the HUD (the flash stays). |
| `NFS_EMP_TEST` | off | Set: the first cop fires at the player 5 s into the race. |
| `NFS_EMP_TRACE` | off | Set: logs every shot, the gears cut and put back, and the player's charger once a second (`[EMP]`). |
| `NFS_CAMERA_PULL` | `1.2` | How far back, in metres, the chase camera eases under full throttle; `0`/`off` for none. |
| `NFS_WALL_SLIDE` | `0.8` | A wall a car glances off: the speed along it and the way the car faces kept, a slight push off it (at most 0.4 m/s); how much of the push, 0 to 1; `0`/`off` the game's own (Walls a car glances off). |
| `NFS_SPARKS` | `2` | How many times the sparks of a burst, and whether walls throw them on hits and scrapes; `0`/`off`: the game's own (Sparks off walls). |
| `NFS_CAR_SHADOW` | on | `0`/`off`: no shadow under the cars (Car shadows). |
| `NFS_CAR_SUN` | on (`1`) | `0`/`off`: no sunlight on the cars' paint. A number up to 3: how strong the smeared sheen of the sun on the bodies, by how each part faces it, none where the sun is blocked (The sun on the cars' paint). |
| `NFS_SHADOW_HALF` | on | `0`/`off`: the object shadows' rays marched for every pixel rather than in a half-size layer (Shadows of what stands by the road). |
| `NFS_NIGHT_LIGHT` | on (`0.6`) | `0`/`off`: night as dark as the game has it. A number up to 2: how much the darks are lifted at night, the rear-view mirror's too (Night). |
| `NFS_OBJECT_SHADOWS` | on (`0.45`) | `0`/`off`: no shadows from what stands by the road. A number: how dark (Shadows of what stands by the road); fainter in the rain and at night by `NFS_SHADOW_RAIN` and `NFS_SHADOW_NIGHT`. |
| `NFS_SND_MIX` | on | `0` leaves the game's sound mixer (`sub_500864` and everything under it) to its generated code instead of `src/nfs3hp/native_mixer.cpp`. `NFS_SND_CHECK=1` (debug) mixes each block natively and with the generated code and logs any byte that differs (`[SNDCHK]`); a block that calls the game, to refill a stream or end a sound, is left to the generated code. |
| `NFS_TOUCH_STEER_LEFT` etc. | unset | Keys the touch overlay sends for steering and the pedals, so that endpoint can report them as axes. |
| `NFS_GAMEPAD1_SOUTH` etc. | built-in defaults | What a pad button sends, as `NFS_GAMEPAD<n>_<BUTTON>`: an SDL key name (`Space`, `Return`), `axis:steer_left`, `axis:steer_right`, `axis:accelerate`, `axis:brake`, or empty for nothing. `_UI` after it is the same button in the menus. `LEFT_TRIGGER` and `RIGHT_TRIGGER` are the triggers read as buttons, empty by default; the launcher gives them the pedals' keys for a pad set to Digital. |

## Regenerating the recompilation

The repository ships the generated C++, so this is only needed if you change the
disassembler in `disasm/`:

```bash
pip3 install capstone
python3 disassemble_nfs3hp.py
```

It reads `nfs3hp/nfs3.exe` and the three DLLs and rewrites
`src/nfs3hp/disassembly`.

Between two places where control can arrive or leave — a label, a jump, a
call, a return — the generator keeps the x87 stack in C++ locals rather than in
the emulated FPU's memory, and writes it back where the run ends
(`disasm/codegen/fpu_stack.py`). The arithmetic is the same calls in the same
order, so the results are the same to the bit; on a phone it is about a quarter
more frames in the heaviest split-screen races. `NFS_FPU_LOCALS=0` in the
generator's environment writes every instruction against the emulated FPU as
before, and `NFS_FPU_LOCALS_CHECK=1` plays every run through both ways,
symbolically, and stops on the first one that differs.

## Credits

- [motor-dev/nfs-recompiled](https://github.com/motor-dev/nfs-recompiled) — the
  recompilation this is built on.
- [libsdl-org/SDL](https://github.com/libsdl-org/SDL) — SDL3, zlib licence.
- [americusmaximus/AZHP](https://github.com/americusmaximus/AZHP) — AutoZone Hot
  Pursuit, MIT licence.

Need for Speed III: Hot Pursuit is the property of Electronic Arts. This
repository contains no game content — no tracks, cars, audio or video. Those you
bring from your own disc.

**Cascade rows' colour** (`tools/apply_cascade_colour.py`): `sub_44fc70` draws an open cascade's rows greyed (0x4a96, near black over the popup) when `sub_449df0` calls the screen greyed; the multiplayer class list (None, A, B, C) came up that way though usable. An enabled cascade (item state bit 1 clear) now never gets the greyed rows.

### High-speed driving (opponents)

Why opponents hit walls at speed (read from `native_ai.cpp` and the generated
driving code): the aim speed `[+0x7b0]` comes from the node the car is at
(sub_409330) and the port then multiplied it by the driver's corner factor,
`NFS_AI_PACE` and the Beginner factor -- 6-20% more speed into each bend with
no extra room; opponents are pushed by force/torque (sub_4071a0), so there is no
grip limit and an overshoot goes straight on into the wall; steering is a
proportional controller on the heading error (aiHeading) with the same gain at
any speed; the look-ahead target (sub_406980) is not scaled by speed; braking
reacts to the aim only. Changes: `bendCap` (`NFS_AI_BEND`) walks the nodes
ahead for `clamp(4.5 s * speed, 60, 350)` m, takes each turned angle over the
distance walked as the bend's curvature, the speed it allows (28 m/s^2 sideways)
and a 14 m/s^2 braking ramp from there; the aim is `min(port aim, cap)` each
frame, from the uncut aim (`wantWritten`, `wantCapped`), floored at 14 m/s.
`NFS_AI_MARGIN` fades the pace/corner boost out for aims of 45-70 m/s.
`NFS_AI_TRACE=1` logs `WALL HIT #n car .. at .. km/h` (once per 2 s per car) and
`braking for a bend`, to count hits before and after (`NFS_AI_BEND=0
NFS_AI_MARGIN=0` is the old behaviour). Not done: speed-scaled steering target
and steering damping (see TODOs.md).

Feedback after the first test: the cars followed the middle of the road and
braked too much. So `NFS_AI_BEND` now assumes the cars cut the bends (40 m/s^2
sideways, 16 m/s^2 braking, 3.5 s look, bends under 0.15 rad ignored, floor 18
m/s), and `racingLine` (`NFS_AI_LINE`) moves the game's lane `[+0x7b4]` (the
game rewrites it each frame; `laneBase`/`laneWritten` keep the game's apart from
the port's) towards the inside edge (`[node+0x1c]`/`+0x20`, minus 2.2 car
half-widths) by `min(1, bend / 0.3 rad) * 0.85`, for the worst bend within
3 s of drive. Which way `[+0x7b8]` counts is found out while driving by
comparing it with the car's own right vector (`[+0xc0]`, `[+0xc8]`) against the
centre line. Not used under 20 m/s, with a car within 35 m ahead, nor while the
car is getting out of trouble (`avoidUntil`) or keeping off a fork (`forkPast`).

**Per-car cornering and braking (head-on walls).** The first `bendCap` took the
angle turned since here over the distance walked as the bend's curvature, which
under-reads a tight bend far ahead and braked with a made-up deceleration, so
cars still arrived at walls too fast. Now (`native_car_handling.cpp`) each car's
own `carp.txt` is read out of `gamedata/carmodel/<body>/car.viv` (the body
name is `[car+0x1e4]`; where the game keeps the fields in memory is not known,
so they are read from the file, once per car, logged as `[AI] handling of ..`):
`grip` (field 30), `downforce` (31) and `brake decel` (18), the same model as
`tools/car_handling.py` (`lateralLimit`: grip * 0.30 g * (1 + downforce * v^2 *
0.03)). `bendCap` walks the track ahead as points, takes every 24 m window's
turn over its length as the radius, gets the speed the car's grip allows there
(times 0.95 and the driver's corners), and caps the aim so that the car is down
to it where the window starts: braking at 75% of its own brake decel after a
0.25 s + 5 m reaction, looking as far as the braking needs (up to 450 m). So a
high-grip, strong-braking car carries more speed into a bend than a heavy
one, and all of them brake in the straight before the bend rather than in it
(no braking while turned, so no spin). A car whose carp.txt cannot be read
(Android without the data folder known, a car added without a carp.txt) gets
the old constants (`kBendGrip`, `kBendBrake`). Not used: front grip, turn in/out,
the AI turn cutoffs and speed modifiers (49-54) -- the game's own aim already
uses those.

Expert opponents were still too slow, so they get their own pace, `NFS_AI_EXPERT` (1.12), through the same path as Beginner's (`beginnerPace`: pull, and the aim through the corners, less in the wet); `kBendMargin` is now 1.0.

**Reversing after a reset.** The game's own reset (`sub_429100`, after nine
reversing tries or the port's `putBack`) puts the car back on the road facing
along it but leaves the reverse state it was in (`[+0x7d4]` 1, its time
`[+0x7d0]`, `[+0x620]` bit 0x40, `[+0x658]`, `[+0x7d8]`), so the car sat there
driving backwards until the time ran out. `unstick` now sees a car that moved
more than 12 m in one frame (or whose node jumped by more than 30) while in
reverse and runs `driveForward`, which clears all of them.

**Turtles.** The first per-car `bendCap` made the opponents crawl: at the
model's 1.1 g a 7 degree bend over 24 m (a 200 m radius) allowed 170 km/h, and
cars the game aims at 250 flat out on it were cut to that on every gentle bend
(and on any noise in the nodes). Now the grip is `kBendGripGain` (2.2) times the
model's -- the game pushes its cars, it does not drive them through tyres --
bends under 0.2 rad over a window are ignored, and the aim is never cut below
70% of what it would have been (`kBendSlowest`); the racing line goes 60% of the
way in (`kLineShare`), not 85%. `NFS_AI_BEND=0 NFS_AI_LINE=0` is the way to
tell which of them is slowing a car.

**Solid objects in the road (`NFS_AI_DODGE`, 1; `0`/`off` none).** Boulders (where the
road splits round one), walls and pillars are not in the node data, only in each
block's REFXOBJ list (kind 1), so the opponents steered straight into them.
`dodge` (native_ai.cpp) looks `kDodgeLook` (3) seconds ahead (40-170 m) at the
solid objects of the car's block and the next two, from `hardObjects`
(native_objects.cpp): kind 1, standing, and neither a tree nor a lamp post -- those are
knocked down, so the opponents drive through them as before. Each object is put
across the road (the nearest track node to it gives its lane, by the same
`[+0x7b8]` sign as `racingLine`) as a stretch of lanes to keep out of -- its
reach plus `kDodgeRoom` (2) car half-widths either side. When the lane
the car steers for (the game's, the racing line's, or the fork's) falls in one, it
takes the nearest lane outside it that is on the road, not across a gap of the
node's slice mask and not in another object, and keeps that choice till it is
past (`dodgeChosen`). The lane is eased there at 3-12 m/s by the distance left, never
snapped, so the car is not unsettled; only if it is still on an object when it is
under 2 s from it does it hold 90/75/55% of its aim (`dodgeSlow`, through the same
cut as `bendCap`), and 60% when there is no way round. `NFS_AI_TRACE=1` logs
`object ahead ... lane a -> b`.

**Objects in the middle of a split (`NFS_AI_FORK`, 1; `0`/`off` as before).** Two
fixes for opponents driving into a boulder or pillar where the road forks.
`forkAhead` used to stop at the first split node the car's line was clear of;
it now goes on to the later ones, where the gap widens into the line. And
`dodge` only tried lanes `kDodgeRoom` car half-widths (and 0.8 m) off an object
and `kDodgeEdge` from the road's edge -- more room than the way round a boulder
in a fork often has, and with no lane free it only eased off to 60% and drove into
it. Now it takes the lane through the widest gap between the objects' own
extents, the road's edges and the gaps in its slice mask (`squeeze`): the car's
width and `kSqueezeClear` (0.3 m) to spare, the middle of the gap if it has less
than `kSqueezeCenter` (1 m) of play, the nearest to its lane otherwise; where
nothing fits it goes through the widest gap at 60% (`kSqueezeTight`). While
squeezing only the object itself counts as being on it, so it does not ease off
for its margins. `NFS_AI_TRACE=1` logs `no way round the object ahead` where
the old driving found none.

**Hit head-on, put back at once.** `suddenStop`: going 30 km/h or more
(`kSuddenFrom`), then within 0.6 s the forward speed under a third of it (a
bounce back counts) after a touch of a wall or track object ahead of the car
(`[+0x170]`, remembered 0.6 s: the touch is over before the speed is) -- not a
car, not a cop -- runs `putBack` (the game's own reset) in that frame, in the
air or in reverse too, so the opponent no longer sits there trying to reverse.
`NFS_AI_TRACE=1` logs `stopped dead`.

**Nitro for the start and a reset.** Each opponent burns a share of its bottle
off the line -- 50-60% (`kStartShare` + up to `kStartSpan`, random for each
car) -- and 25% (`kResetShare`) when it is put back on the road; whenever it is
on its wheels, lined up, clear and not about to bend, a moment at a time if
something puts it out (`o.budget`, `aiNitro`), until the share is gone.

**Objects by outline.** `hardObjects` also gives the model's vertices (up to 96,
across the ground), so `dodge` keeps out of what the object really covers across
the road -- a long divider between two ways takes only its own lanes -- not a
circle round it, which covered the whole road.

**More nitro, wisely.** The bottle is the limit (a full one every
`NFS_NITRO_AI_FILL`, now 20 s; a sip is 20%, no wait between), so the new reasons
only decide where the sips go: besides the start/reset shares, the crawl out of
a corner (under 40 m/s and 78% of the aim), the straight, and a loss of speed,
an opponent now lights one **to catch** a racer 60-160 m ahead that is not much
slower than it, and **to pass** one 22-60 m ahead on a straight (`racerAhead`);
both only from a bottle over 30%, so a start, a reset and a corner exit keep
theirs, and never into a bend, a car within 18 m or a wall (the old stops).
While a sip burns on a straight the aim is lifted 12% (`kLiftAim`), or the
game's own driver lifts off at the speed it was going to anyway and the push is
wasted.

**Keeping off one another (`NFS_AI_CARS`, 1; `0`/`off` none).** The racers
ahead -- up to 45 m, and those the car is catching up with (or beside it) --
are lanes to keep out of in `dodge`, like the objects, with the two cars'
width and half a metre between. A soft priority: the lane moves only to a free
lane on the road, and if the cars leave no way round an object or wall the cars
are dropped from the question and the objects keep their priority; a car right
in front is only eased up for (92%), never braked hard.

**More grip for the opponents (`NFS_AI_GRIP`, 2.5 by default; `0`/`off` = as the cars
are; up to 3 times).** Where the game keeps a car's grip is not known, so `gripTick`
works on what grip does: each tick the sideways speed (along `[+0xc0]`) is taken
away by `kGripRate` (3/s) for each multiple over 1 -- at most half a tick's of
it -- so slides are caught, the car stays on its line and can be steered round
what is in the road; the speed scrubbed off is the cost of the slide. The bend
braking (`bendCap`) reckons with the same multiple. Racers only: not in the air,
not in reverse, never a player's car, a cop or traffic.

**Rain and the opponents (`NFS_AI_RAIN`, 0.5; 0.1 to 1).** They were weak in the wet,
so the rain's effect on them is scaled: with `r` the setting, `1 - r` of what it
costs is given back -- the pull (`sub_4064f0` takes a tenth off below 45 m/s;
`rainPull` puts back `(1/0.9)^(1-r)`), the pace through corners (Beginner's 60% share
grows to all of it), and grip (`gripNow`: `NFS_AI_GRIP` times up to 1.4 at `r` 0.1,
capped at 4, and the bend braking counts on it). Nothing changes in the dry.

**The weather never stops (`NFS_WEATHER_MIN`, 0.3).** After a time the game's own
rate of drops fell away, and the port's, which follows it, with it: the drops on the
lens (a sky test) went on, the ones falling stopped (2026-11-28). The rain that falls
is now at least 30% of the fallback rate, and the showers' lulls (`weatherDensity`)
never go under 0.2 of the mean; under a roof none starts, as before.

**Rubber banding (`NFS_AI_RUBBER`, 1; `0`/`off` none, up to 2).** Only for a racer
left far behind the player, and only to catch up: nobody is slowed for being
ahead. The gap is the track's, in metres (`gapToPlayer`: the node difference the
shorter way round, times the track's length over its nodes; against the trailing
player in split screen). From 350 m behind, rising to the whole of it at 1100 m,
the racer's aim speed gets up to 18% more, its engine's pull 25% and its grip 50%
(`kRubberAim`, `kRubberPull`, `kRubberGrip`), eased in and out at 0.6 of the whole a
second, so the extra grip keeps it on the road and its line as it goes quicker.
The order of the racers is kept: the help fades as it comes up behind another racer
(none within 18 m, all of it beyond 60 m) and is gone as the gap closes under 350 m,
so a racer catches up but is never carried past the player. `NFS_AI_TRACE=1` logs
`catching up`.

**The tow (2026-11-28).** Hometown, a class A car against AA: the opponents stayed 12 to
30 s behind -- the aim and the pull were not enough, a car's own top speed and drag
hold it, and the help rose over 350-1100 m, a third of it at 600. Now the help is in
seconds behind the player at his speed (from 4 s, all of it at 9 s, eased in twice as
fast) and a racer that far back is *towed*: pushed along its own forward axis like a
bottle of nitro (`kTowAccel` 60 m/s^2 at the whole help) up to the speed that closes
the gap in 20 s -- the player's speed plus the gap over `kCatchSeconds`, between 4
and 30 m/s more -- never over what the bends allow (`bendCap`, forced), never past a
racer in front (its speed + 3 m/s), and its aim is lifted to it so the game's own
driver does not brake it. `NFS_AI_TRACE=1` logs `catching up ... towed to` with the
player's speed.

**Driven through, not just helped.** From half way up the help (a racer 725 m behind,
`o.flawless`, which the cars ahead do not reduce) the racer is driven through the
track: every bend is braked for as it allows -- `bendCap` forced on whatever
`NFS_AI_FAST` says, never under half the aim, with the rubber band's extra grip in
it -- so it does not run into walls; the gyro steers it by pure pursuit, the track's
heading turned (to 0.35 rad) towards the lane it is to keep, with its dead zone
nearly closed and its pull twice as hard, so it is on rails along the racing line
and round objects and cars (`dodge`); and it lights its nitro to catch up
(`o.rubber` over 0.25). The aim's boost is now up to 22%.

**A gyroscope for the opponents' turning (`NFS_AI_GYRO`, 1; `0`/`off` none, up to 2).**
`gyroTick`: a PD controller on the car's heading against the way the track runs at
its node pulls the yaw rate (angular velocity about the world's up, `[+0xe8]`)
towards the track's own turn (speed times the curvature over 12 m: feed-forward)
plus 3/s of the error, takes out the spin beyond 0.7 rad/s on top of that, at 9/s of
the difference and at most half a frame. It leaves alone what steering does: an
error under 0.12 rad (lane changes, dodging, cutting a bend) is not corrected, only
the excess. It lets go of a car turned a long way (full strength to 1.2 rad, none
at 2 rad), so a really big hit still turns the car and `realign`/the put-back deal
with it as before. Which way `[+0xe8]` turns the heading is learned from the cars
(sum of heading change times yaw rate) -- the controller does nothing till it is
sure, since the wrong sign would spin them (`NFS_AI_TRACE` says what it found).
Together with the extra grip (`NFS_AI_GRIP`, which takes the sideways slide out)
it is what keeps them pointing along the road.

### Sub-classes (AAA, AA, A, BB, B, CC, C)

`tools/car_classes.py` sorts the cars of each class the game races them in (A, B, C: `fedata.eng` at 0x0a, `car_perf.class_of`) into
sub-classes by performance, more letters better: A into A, AA, AAA, B into B,
BB, C into C, CC; `--write` writes `gamedata/subclasses.txt`, a car and its
sub-class a line (a car not in it is its class's base letter). Each car's
evidence is its whole acceleration curve (the game's AI ACC table, 0 to 125
m/s, 0 past its own top speed, so top speed counts); the curves are centred and
the first principal component (74% of the spread on the 73 cars here) is the
score. Within a class the cars sorted by score are cut into the class's
sub-classes by an exact 1-D k-means (dynamic programming) with at least
`--min` (4) cars in each, the scores held to the middle 80% of the field so that a
few extreme cars (a 525 km/h one) do not make a group of their own. How even
the groups are does not count (Leo, 2026-12-27; before that a term pulled them
to equal sizes): AAA 12, AA 9, A 18, BB 12, B 18, CC 12, C 13. The lists from
before: `build/car-backups/lists-before-uneven-groups-20261227`.
`FIXED` in the tool sets a car's sub-class by hand, after the cut. `lgt1` had `jxjr`'s AI table to the last digit over a weaker
engine (269 kW against 359): 0-200 km/h in 9.2 s for an opponent, 12.1 s for the player. Its table is now made from its own engine
(2026-12-27, the formula of "The player's pull and drag", manual gearbox, 1 m/s steps), so both take 12.1 s and it is an A. `FIXED`
keeps it and `dvgr` there, as Leo decided; the cut says the same today. Before: `build/car-backups/lgt1-orig-perf` (`car.viv`, `carp.txt`)
and `lists-before-lgt1-class-20261227`; after going back, run `car_classes.py`, `car_stats.py` and `career_data.py` with `--write`.

**In the game** (`tools/apply_car_subclasses.py`, `native_car_classes.cpp`, the
sub-class part of `native_ai.cpp`; `NFS_CAR_SUBCLASS=0` leaves the names alone).
The opponent list (`opcars`) is a droplist whose choice is `[0x6fd4d4]`. It is a
table of its own now (`kOpponentText/Offered/Colour`, car_arrays.h; the game's
own writes to its first four rows go there, `apply_car_arrays.py`), with no
individual cars: 0 "None", 1 to 3 "Class A - all", "Class B - all", "Class C -
all" (the game's class lists, `sub_43a580`), 4 to 10 Class AAA, AA, A, BB, B, CC,
C. `installOpponentRows` writes it at startup (`patchCarListDescriptors` points
`opcars` at it); the names are text ids from 0xC00 answered by `specialText`
(strings at 0xA9D000), and the game's three class rows are renamed where it
names them (0x43a354..0x43a35e). The game's code that steps the setting through
the list, which counted the cars, is given the list's length (0x43ac45, 0x43ae3c)
and a row's class (0x43ae0d, 0x43ae28). A saved setting past row 10 (an older
single car) becomes 0.

Drawing (`sub_4734d0`, `opponentCarDrawn`): a sub-class row takes the least used
car of its class's list whose sub-class it is, a random one of those used least,
counting as the game does (`0x678c00 + 0x100`); a class with no listed car of it
falls back to the class's list. The showcase and compare find "the opponent's
car" by the setting less 4 (0x45356b, 0x45452c, 0x4545b0): `opponentPlace` gives
them the first car of the sub-class, and the buttons are greyed for a sub-class
row as for a class. The banner art is the class's (`fitOpponentArt`).

**One source of truth.** A car's sub-class is `subclasses.txt` by the car's folder,
and the folder is told from the car's own record: `[record + 0x31c]` is a 16-byte
identity, not a name, and a car's place is not its position in the folder list,
so the car's full name (`[record + 0x10]`) is looked up among the strings of
each folder's `fedata.eng` (a name only one folder has). A car's name in every list
carries it, "Ford Mustang SVT Cobra '99 (BB)" (`subclassLabelled`, from
`specialText`'s car names; a car subclasses.txt does not list is shown as it was;
an " (A)" the name already ends with is dropped). Test log hints: `[CARS] sub-classes:
N cars in gamedata/subclasses.txt`, `[CARS] the opponent list: ...`, and with
`NFS_AI_TRACE=1` one `[GRID] opponent's car: Class AA, <folder> ...` line for
each opponent drawn.

### Learned hazards (2026-11-28)

Some walls and posts exist only in the collision mesh -- not in the node data or the objects' lists -- so `dodge()` cannot see them (the wall at Aquatica node ~601 where cars kept getting stuck). `native_ai.cpp` `learnHazard()`: when any opponent touches a wall/object ahead at 5 m/s or more, the touch point is remembered (16 at most, merged within 3 m, radius 2.5 m growing to 4.5 m with repeat hits, cleared on another track) and `dodge()` treats it like an object for every opponent. Trace: `[AI] hazard N learned at x, z`. Rubber banding also now carries far-behind cars forward directly ("hand", `kHandMost`), since velocity pushes were eaten by the physics.


### Opponent AI tuning reference

Every switch that shapes how the opponents drive, in one place, for fine
tuning. A switch is set in `nfs3hp.ini` (the `[The opponents, the cops and the
traffic]` group) or in the environment, which wins; `0`/`off` turns each one
off, an unset or unreadable value is the default. The constants named are
`constexpr`s in `src/nfs3hp/native_ai.cpp` (change and rebuild); the numbers
are what the code has now. `NFS_AI_TUNE=0` switches the whole lot off, the
opponents driving as the game has them.

| Switch | Default | Range | What it moves | Constants |
|---|---|---|---|---|
| `NFS_AI_TUNE` | on | on/off | Master: getting unstuck, split look-ahead, flashing, characters, extra pace | |
| `NFS_AI_PACE` | 1.06 | 0.5-2 | Engine pull and aim speed, times half the difference to 1 | |
| `NFS_AI_BEGINNER` | 1.23 | 1-1.5 | The pace for Beginner opponents | |
| `NFS_AI_EXPERT` | 1.12 | 1-1.5 | The pace for Expert opponents | |
| `NFS_AI_MARGIN` | 1 | 0-1 | How far the pace and corner boosts fade out at high aims | `kMarginFrom` 45, `kMarginTo` 70 m/s |
| `NFS_AI_GRIP` | 2.5 | 0-3 | Sideways grip for every opponent racer (the slide taken out at once) | |
| `NFS_AI_RAIN` | 0.5 | 0.1-1 | How much of the rain they feel (the rest given back as pull) | `kRainGrip` 0.4 |
| `NFS_AI_FAST` | 1 | on/off | On: bends at the game's own aim (quick, now and then a wall); off: braked for as they allow | |
| `NFS_AI_BEND` | 1 | 0-2 | Braking for the bend ahead; more is earlier | `kBendGripGain` 2.2, `kBendSlowest` 0.7, `kBendBrakeUse` 0.75, `kBendReaction` 0.25 s, `kBendAngle` 0.2 rad, `kBendWindow` 24 m, `kBendLookMin`/`Max` 50/450 m |
| `NFS_AI_LINE` | 1 | 0-1.5 | The racing line: the lane moved to the inside of the bend ahead | `kLineShare` 0.6, `kLineFull` 0.3 rad, `kLineEdge` 2.2, `kLineSeconds` 3 |
| `NFS_AI_REALIGN` | 1 | 0-2 | How hard a knocked car turns back along the track, for 1.5 s | `kRealignSeconds` 1.5, `kRealignRate` 3, `kRealignMost` 1.5 rad/s |
| `NFS_AI_DODGE` | 1 | on/off | Steering round solid objects, learned hazards included, and easing off if still on one | `kDodgeLook` 3 s (`kDodgeMin`/`Max` 40/170 m), `kDodgeRoom` 2 half-widths, `kDodgeEdge` 1.7, `kDodgeSlowest`/`Fastest` 3/12 m/s lane speed, `kDodgeLeastSpeed` 1.5 m/s, `kHazardFrom` 5 m/s, `kHazardMerge` 3 m, `kHazardRadius` 2.5 (most `kHazardMost` 4.5 m) |
| `NFS_AI_CARS` | 1 | on/off | Keeping off one another: cars ahead are lanes to keep out of, below objects and walls | `kCarsLook` 45 m |
| `NFS_AI_FORK` | 1 | on/off | Getting past an object in the middle of a split: looks past clear split nodes, squeezes through the widest gap when `dodge` has no lane | `kSqueezeClear` 0.3 m, `kSqueezeCenter` 1 m, `kSqueezeSpan` 30 m, `kSqueezeTight` 0.6 |
| `NFS_AI_RUBBER` | 1 | 0-2 | Rubber band for racers far behind the player: aim, pull, grip, the tow, driven through bends | `kRubberFrom`/`Full` 350/1100 m, `kRubberFromS`/`FullS` 4/9 s, `kRubberAim` 0.22, `kRubberPull` 0.25, `kRubberGrip` 0.5, `kRubberEase` 0.6, `kCatchSeconds` 20, `kCatchLeast`/`Most` 4/30 m/s, `kTowAccel` 60 m/s^2, `kCatchBehind` 3 m/s, `kDrivenFrom` 0.05, `kRubberSlowest` 0.5, `kSharpShare` 0.5, `kRubberCar` 60 m, `kRubberTouch` 18 m |
| `NFS_AI_GYRO` | 1 | 0-2 | Yaw-rate controller that keeps the car along the track: slides and spins caught | `kGyroKp` 3, `kGyroRate` 9, `kGyroDead` 0.12 rad, `kGyroYawDead` 0.7 rad/s, `kGyroMaxYaw` 1.6, `kGyroFull`/`Gone` 1.2/2 rad, `kGyroLook` 12 m, `kGyroSlowest` 6 m/s |
| `NFS_AI_TRACE` | off | 1 | Logs `[AI]` lines: forks, objects, no way round, catching up, gyro | |

The learned hazards (above) have no switch of their own: they are part of
`NFS_AI_DODGE`. Where one thing slows a car and it is not clear which, turn
them off one at a time, `NFS_AI_RUBBER=0`, `NFS_AI_BEND=0 NFS_AI_LINE=0`,
`NFS_AI_GYRO=0`, `NFS_AI_FORK=0`, with `NFS_AI_TRACE=1` on.
