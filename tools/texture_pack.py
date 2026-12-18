#!/usr/bin/env python3
"""Make a texture pack for the game: its pictures, sharper, in place of its own.

    python3 tools/texture_pack.py all [--tracks 0,2,...] [--side 512] [--out DIR]
    python3 tools/texture_pack.py asphalt|grass [...]     # one material only
    python3 tools/texture_pack.py list [--tracks ...]     # what each material takes, and nothing written

The game puts a picture of the pack in place of one of its own when the pack
has one by the right name (NFS_TEXTURE_PACK, by default gamedata/texturepack;
src/lib/thrashrenderer.cpp, texturepack): <side>_<hash>.png, the side of the
game's own and an FNV-1a hash of its full-size texels as the game uploads them
-- for a track's pictures (gamedata/tracks/trkNNN/trNN0.qfs and trNN1.qfs, 16-bit
1555) the bytes the .fsh holds, so a pack is made from the game's files alone,
without running it.  NFS_TEXTURE_PACK_DUMP=DIR has the game write every picture
it uploads under that name, to check against.

**asphalt.** The road's asphalt, a photograph of the real thing: Poly Haven's
asphalt_pit_lane (CC0, in assets/textures/; another of theirs, set in
MATERIALS, is downloaded once into import/textures/), whose 2K scan tiles seamlessly.  Which of a track's
pictures are asphalt is read from the track itself: the pictures of its road --
the polygons of each block's high-detail set (the FRD's chunk 4) that lie flat
(their normal within 32 degrees of upright), lanes left out (the texture blocks'
flag) -- that cover 1000 square units or more, are mostly asphalt-coloured (35%
of their texels or more grey, saturation under 0.16, brightness 0.10 to 0.62)
and are even along the road (their rows' means within 0.01 of each other, and
little fine contrast: no planks, cobbles or grates) -- or, with leaves on them
(8% of their texels or more brown, orange, red or yellow), the same test on
their asphalt texels alone, 25% of them or more.  Each polygon of the road
spans its whole picture, so how much road a picture covers is the polygons'
own size (their median edges, in metres: 5 x 6 on Atlantica's road, 3 x 6 at
its edges).  Each picture is then made again at --side (1024):

  - the photograph laid on it as on a real road: a whole number of its tiles
    each way, each 2.5 m of road (MATERIALS), stretched a little to come out whole,
    so the picture still tiles without a seam;
  - its colour made the game's road's, place by place: the photograph times
    the game's colour (its own grain blurred away, wrapping round) over the
    photograph's mean -- so a road keeps its shade and its edges' gradients,
    and the photograph its own stones, patches and contrast;
  - only on the game's picture's own asphalt, texel by texel (asphalt_texels:
    near the colour of the asphalt it is surest of, in hue and, against the
    asphalt round it, in brightness; read through a texel-wide blur, lone
    texels following their neighbours; edges a third of a texel soft), and
    coloured from that asphalt alone: everything else -- lane lines and arrows
    painted on it, grass and dirt at its edges, leaves and their shadows -- the
    game's, made bigger (Lanczos, wrapping round as the game tiles it), lying
    on the photograph's asphalt, not the game's;
  - on Hometown (LEAF_TRACKS), the fallen leaves too: Poly Haven's
    forest_leaves_03 (CC0) where the picture is not asphalt and not paint,
    in whole 2 m tiles (seamless), in the game's leaves' colour, its outline
    the game's shaped by the photograph's own leaves (leaves_on_road).

**grass.** The ground's grass, kept as the game drew it but sharp: the game's
pictures on the ground (chunk 4, 500 square units or more, 30% of it or more
lying flat) with 25% or more of their texels grass-coloured (green over red
and blue, saturation over 0.18) and little fine contrast (hedges and ivy have
more), and the grass-coloured parts of every other picture made (the road's
grass edges).  No photograph of a lawn as green as the game's is CC0, so its
grass keeps the game's colours and clumps -- its picture made bigger, only
its blocky texels blurred away -- and takes the fine light and shade (blades,
leaves) of Poly Haven's leafy_grass, laid at 1.5 m a tile the same way: its
brightness over its own brightness blurred, times 1.8 (DETAIL_GAIN).  A texel
is one material at most (asphalt first).

**dirt.** The desert tracks' sand, soil and dirt roads (Redrock Ridge, Lost
Canyons) and Hometown's fields and paths, the same way as grass: pictures of
300 square units or more with 35% or more of their texels dirt-coloured (red
over blue by 12 or more, red over green over blue) and half or more of their
area lying flat, either bright on the whole (the mean's brightest channel 150
or more) or a darker field or path (95 or more, green over blue by 20, no
planks' seams across, no leaves' fine contrast -- the other darker warm
pictures are planks, cobbles, leaves and flower beds).  The whole picture is
dirt but for grass-coloured bushes and painted marks (35 over its median
brightness).  The game's picture with its speckle blurred away (1.2 texels; a
darker field keeps its rows, 0.6 as grass), and the fine shade of Poly Haven's
dry_ground_rocks (3 m a tile, its shade up to side/128 wide, times 1.5).  On a dirt picture, only the truly grey
texels (red over blue by 20 or less) take the asphalt -- a road's asphalt strip,
not the pale dirt road.

**rock** and **greyrock.** The cliffs of the desert tracks (Redrock Ridge,
Lost Canyons: rock, Poly Haven's rock_06) and of Rocky Pass (greyrock,
rock_boulder_dry), each only on its own tracks (ROCK_TRACKS): pictures of 300
square units or more, 45% of their area or less lying flat, opaque, rough
(fine contrast 0.02 or more), without long straight lines (no row's or
column's mean steps 0.15 or more: planks, bricks, buildings) or a black
tunnel's mouth, and the colour of their kind on the whole (red over blue by 50
or more and saturation 0.5 or more; or by 8 to 40, saturation 0.15 to 0.35 --
Rocky Pass's rivers are not warm).  The photograph laid as the asphalt's (5 m a
tile), its light and shade (times 1.0; grey 1.6) in the game's colour blurred
by a texel -- the game's shapes and bands kept, its blocks and drawn cracks
not -- taken from the rock's texels alone.  Trees and bushes keep the grass
layer; grey rock takes no asphalt (it is asphalt-coloured).  The canyons'
white bones (a texel's smallest channel 150 or more on the picture, white
being high in all three and tan rock not) are drawn again sharp: the smallest
channel made bigger smoothly and cut 60 over its median or 35% of the way up
to its whitest, whichever is higher, an edge 1.5 pixels wide; in their own
colour with a little of the photograph's shade, the rock round them darker.

**mossrock.** Rocky Pass's streaked, mossy grey faces, as rock: red over blue
by -5 to 7, saturation 0.06 to 0.22, no step across of 0.08 or more (its
concrete walls are near in colour); rock_boulder_dry's light and shade only
(times 1.4, ROCK_LUM_ONLY), on the game's colour blurred by 0.7 texels -- its
water streaks kept.

**Grass as a photograph.** On GRASS_PHOTO's tracks -- Atlantica and Aquatica
(sparse_grass, 2 m a tile, the game's colour blurred by 2 texels), Rocky Pass
(leafy_grass, 2 m, 0.7: its leafy clumps kept) -- the grass layer ("lawn")
is the photograph in the colour of the game's grass-coloured texels alone,
not the game's picture with a fine shade: the photograph's shade up to
side/16 wide only (FINE_REACH; its blots would repeat), times 1.6.

**plaster.** Atlantica's buildings' walls (ROCK_TRACKS): standing pictures
whose plain wall (plaster_texels: near the median of the pale, quiet texels in
hue and brightness, through a texel's blur) is 30% of them or more, its own
colour quiet (saturation 0.25 or less) and pale (150 or more), few other
coloured texels (signs), no one step across of over 0.45 (glass), no smooth
dark gradient.  The wall: Poly Haven's white_plaster_02 (6 m a tile, its grain
only, up to side/32), in the wall's one colour times the game's brightness
there (blurred by 1.5 texels) -- the game's pastel speckle gone, its columns
and shadows kept.  The rest -- windows, frames, doors -- the game's made
bigger sharp (each texel a block, edges 0.3 texel soft).  No lawn and no
asphalt on a wall.

**Atlantica, more** (ROCK_TRACKS): a ridged or columned wall (a step across
of 0.15 or more) keeps its ridges -- its light and shade blurred along them
only (5 texels), made bigger sharp (edges 0.15 texel), a soft shadow in its
grooves (up to 20% darker).  Hanging plants over a wall (10% or more of it
leaves; the wall's share counted over what is not leaves): the game's leaves
made bigger crisp (no photograph's grain on any plant: it read as sprinkles).
**windows**: standing, a step across of 0.3 or more, not a wall -- the game's
picture, its speckle smoothed away (each texel the mean of its 3 x 3 weighted
by colour nearness, 12), made bigger sharp; no photograph.  **flowers**: half
or more of its texels pink, purple or orange (red over green by 25%,
saturated), rough (fine contrast 0.06: not the wooden decks) -- the game's
flowers and leaves made bigger crisp (no CC0 flower bed exists).
**palms**: palms, bushes and other green cut-outs (5-85% see-through, 40% of
the solid texels leaf-green), on the road's polygons or off them: made again
with their see-through kept (RGBA; remake_palm) -- a smooth sharp outline,
the game's fronds crisp, a soft shadow in a thick crown's heart.
Every other picture of Atlantica (not on the road's polygons) is tried for
windows too, by is_glass alone (blue glass towers further off).  Windows and
walls are made bigger crisp (crisp_bigger: speckle smoothed, bicubic, edges
pushed sharp).  The windows' names go into the pack's glass.txt: the game
makes their blue panes shine by the angle they are seen at (u_glass).
**stonewall**: purple-brown (red over green by 15%, blue at least green,
saturation 0.2 to 0.35), rough -- Poly Haven's stone_wall, 9 m a tile, its
light and shade (times 1.6) on the game's colour blurred by 3 texels.

**snow.** Country Woods' and The Summit's snow (ROCK_TRACKS): pictures of 300
square units or more with 10% or more of their texels snow-coloured (bright,
130 to 155 of 255 and over; near grey, saturation under 0.18 to 0.26, a bluish
texel 0.2 more; never warm), no step across of over 0.26 (buildings, siding),
and that snow bluish on the whole (blue over red by 3 or more) -- or, lying
flat on the road, grey slush by the asphalt (-2 or more): the ground's snow,
its drifts, the road's snowy edges and the snow at the cliffs' feet.  The
snow: Poly Haven's snow_02, smooth powder, its footprints' dark marks smoothed
away (clean_snow: filled from the photograph moved round, so it still tiles), 3 m a tile, its light and shade (times 2.0) on the colour
of the game's snow texels alone, blurred by 0.8 texels.  Where snow meets
asphalt each is masked out of the other first: the asphalt only on texels
that are not snow, the snow's colour only from snow texels, the slush between
the game's made bigger -- so no grey runs into the snow and no white into the
road.  No asphalt on a standing snow picture (a cliff's grey rock); the rock
and dirt beside the snow are the game's made bigger.  Every snow picture takes
the same photograph at the same size, so neighbours read as one snowfield.
Most snow pictures are strips that the game does not repeat (rock over snow,
snow beside asphalt: a step across an edge 3 times its steps inside, or
more), so at those edges the colour is put right afterwards
(unwrapped_edges): within 2 texels of such an edge, the broad colour is
pulled to the game's own there (all of it at the edge), the grain kept -- the
far edge's colour the wrapping blurs carried in is gone, and each edge meets
its neighbour as the game's did.

**Hometown's rock, leaf litter and tunnel planks** (LEAF_TRACKS).  The
slopes beside the road -- pale grey rock with moss and fallen leaves
(leafrock: standing or steep, 30% or less flat, brightest channel 100 to 135,
saturation 0.18 to 0.3, no more grain one way than the other, few leaves) --
are rock as mossrock is: rock_boulder_dry's light and shade only (times 1.4),
4 m a tile, on the game's colour blurred by 0.7 texels; the moss keeps the
grass layer, the leaves on them Poly Haven's forest_leaves_03 as on the road
(leaves_on_road, on their leaf-coloured texels).  Every such picture takes the
same photographs at the same size, so neighbours read as one slope.  The leaf
litter (leaflitter: 90% or more of its texels leaves, not dark, even) is
forest_leaves_03 all over, in the game's leaves' colour.  The tunnel's wood
(planks: warm, its steps across the planks 1.7 times or more those along them,
very dark -- brightest channel 60 or less -- or coloured -- saturation 0.4,
red over blue 22 --, 2000 square units or less; a window's frame keeps its
window see-through) keeps the game's planks and seams,
its colour blurred along the planks only (3 texels) and made bigger sharp, a
soft shadow in the seams, with the grain of Poly Haven's wood_planks (2 m a
tile, turned to run along the planks, each row's mean taken out and smoothed
along the planks: its own seams, planks' shades and planks' ends gone, the
grain kept; times 2).

**ground.txt** (python3 tools/texture_pack.py ground): for the game,
assets/leaves/ground.txt -- on LEAF_TRACKS, each picture of the road and its
slopes with fallen leaves on it and the share of it that is leaves (the cars
throw leaves up off it, native_particles.cpp); and the pack's leaves.txt, the
road's pictures with leaves, whose leaves the renderer draws over the lines
(thrashrenderer.cpp, NFS_LANES_UNDER_LEAVES).  `all` and `asphalt` write both.

(A first try took only the photograph's grain, squeezed into a quarter of the
size, over the game's flat colour: it came out as noise, 2026-12-15.)

The pack goes to gamedata/texturepack/ unless --out says another folder; what
is there by the same name is replaced, nothing else touched.
"""
import argparse
import io
import os
import struct
import sys
import urllib.request
from pathlib import Path

import numpy as np
from PIL import Image, ImageFilter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import port_track                       # noqa: E402  (the FRD reader)
from export_textures import fsh         # noqa: E402  (the .fsh/.qfs reader)

ROOT = Path(__file__).resolve().parent.parent
TRACKS = ROOT / "gamedata" / "tracks"
PACK = ROOT / "gamedata" / "texturepack"
PHOTOS = ROOT / "import" / "textures"   # photographs downloaded (--photo), not shipped
ASSETS = ROOT / "assets" / "textures"   # the photographs shipped with the port (assets/textures/README.md)
PHOTO_URL = "https://dl.polyhaven.org/file/ph-assets/Textures/jpg/2k/{0}/{0}_diff_2k.jpg"

GAME_TRACKS = 9
ROAD_CHUNK = 4               # a block's high-detail polygons
FLAT = 0.85                  # the normal's upward share: within 32 degrees of upright
FLAT_SHARE = 0.8             # of a picture's area on the road that lies flat
LEAST_AREA = 1000.0          # square units of road a picture covers, at least
ASPHALT_SHARE = 0.25         # of its texels asphalt-coloured
GREY = 0.16                  # saturation under this
DARKEST, LIGHTEST = 0.10, 0.62
EVEN_ROWS = 0.01             # its rows' means' spread: even along the road
LEAVES_LEAST = 0.08          # leaves on asphalt: of its texels leaves, at least
FINE_MOST = 0.04             # its fine contrast at most (planks, cobbles, grates have more)
LEAVES_HEAVY = 0.25          # leaves on asphalt, a road edge deep in leaves: of its texels leaves, at least --
LEAVES_HEAVY_ROWS = 0.035    # then its few asphalt texels' rows may spread this much (they are few),
LEAVES_HEAVY_FINE = 0.03     # its fine contrast at most this (a leafy dirt path has more)
LEAF_PHOTO = "forest_leaves_03"   # the leaves on the road: Poly Haven's (CC0) photograph of fallen leaves,
LEAF_METRES = 2.0            # a tile of it this many metres across, as the asphalt's (whole tiles: no seam)
LEAF_SHAPE = 0.32            # the leaves' outline: the photograph's own leaves shape it this strongly
LEAF_HUE = 0.4               # the photograph's own hue kept this much (the rest its brightness only)
LEAF_SHADOW = 0.3            # the asphalt beside the leaves this much darker at most (their soft shadow)
LEAF_TRACKS = {0}            # leaves on the road only on these tracks (Hometown): elsewhere brown-orange is sand
TRACK = [None]               # the track being made (main), for LEAF_TRACKS
LEAFROCK_BRIGHT = (100.0, 135.0)   # leafrock: its mean's brightest channel (0-255), from and to
LEAFROCK_SAT = (0.18, 0.3)   # leafrock: its texels' mean saturation, from and to
LEAFROCK_FLAT_MOST = 0.3     # leafrock: of its area lying flat, at most (slopes, not the road's edge)
LEAFROCK_LEAVES_MOST = 0.3   # leafrock: of its texels leaves, at most
EVEN_MOST = 1.3              # leafrock, leaflitter: its steps one way over the other's, at most (no planks, rows)
LITTER_LEAVES = 0.9          # leaflitter: of its texels leaves, at least
LITTER_BRIGHT = 80.0         # leaflitter: its mean's brightest channel, at least (the planks are darker)
PLANK_LEAST_AREA = 50.0      # planks: square units covered, at least (the tunnel's posts and frames are small)
PLANK_DARK_MOST = 110.0      # planks: their mean's brightest channel, at most
PLANK_WARM = 10.0            # planks: red over blue (0-255), at least
PLANK_GRAIN = 1.7            # planks: steps across the planks over steps along them, at least --
PLANK_VERY_DARK = 60.0       # planks: very dark (brightest channel this or less), or else coloured:
PLANK_SAT = 0.4              # saturation this or more (a brick wall 0.32, the grey buildings 0.21)
PLANK_RICH = 22.0            # and red over blue this or more
PLANK_MOST_AREA = 2000.0     # planks: square units covered, at most (Hometown's fields' rows step one way too)
AREA = [0.0]                 # the picture being tested's area (main), for PLANK_MOST_AREA
PLANK_JOINT = 96             # planks: the grain smoothed along them side/this wide (the photograph's planks' ends gone)
PLANK_SEAM_SHADOW = 0.25     # planks: the seams this much darker at most (a soft baked shadow)
PLANK_GRAIN_MOST = (0.55, 1.6)   # planks: the photograph's grain, its light and shade kept within this
GROUND_TXT = Path(__file__).resolve().parent.parent / "assets" / "leaves" / "ground.txt"
ASPHALT_HUE_NEAR, ASPHALT_HUE_FAR = 8.0, 13.0    # asphalt: hue off the picture's asphalt's (% of brightness)
ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR = 30.0, 55.0   # asphalt: brightness off it (0-255)
GRASS_SHARE = 0.25           # of its texels grass-coloured
GRASS_SAT = 0.18             # grass: saturation over this
GRASS_FINE_MOST = 0.05       # grass: fine contrast at most (bushes, hedges and ivy have more)
GRASS_FLAT = 0.3             # grass: of its area lying flat (the ground; hedges and walls stand up)
GRASS_LEAST_AREA = 500.0     # grass: square units covered, at least
DETAIL_REACH = {"grass": 64, "dirt": 128, "flowers": 96}   # "detail": the fine shade's widest, side over this
DIRT_WARM = 12.0             # dirt: red over blue by this (0-255), at least
DIRT_SHARE = 0.35            # dirt: of its texels dirt-coloured (Lost Canyons' pale road is less warm)
DIRT_FLAT = 0.5              # dirt: of its area lying flat (the ground and the road; cliffs stand up)
DIRT_GREY_MOST = 20.0        # dirt's pictures: asphalt there only this warm (red over blue, 0-255), at most
DIRT_FIELD_BRIGHT, DIRT_FIELD_YELLOW = 95.0, 20.0   # dirt: a darker field's brightest channel, green over blue
DIRT_FIELD_LINES, DIRT_FIELD_FINE = 0.025, 0.045     # dirt: a darker field's seams across and fine contrast, at most
DIRT_PAINT_OVER = 35.0       # dirt: painted marks, brighter than the picture's median by this (0-255)
DIRT_LEAST_AREA = 300.0      # dirt: square units covered, at least (the desert's small corners too)
DIRT_BRIGHT = 150.0          # dirt: its mean's brightest channel (0-255), at least
ROCK_FLAT_MOST = 0.45        # rock: of its area lying flat, at most (cliffs stand up)
ROCK_LEAST_AREA = 300.0      # rock: square units covered, at least
GREYROCK_LEAST_AREA = 50.0   # greyrock: Rocky Pass's small faces too (#17, #22: their neighbours are greyrock)
ROCK_LINES_MOST = 0.15       # rock: its rows' or columns' sharpest step (0-1), at most (planks, bricks, buildings have more)
ROCK_FINE_LEAST = 0.02       # rock: fine contrast, at least (smooth ground and concrete have less)
ROCK_BLACK_MOST = 0.1        # rock: of its texels near black (a tunnel's mouth), at most
ROCK_COLOUR = {              # rock: (red over blue, 0-255) and saturation, from and to
    "mossrock": ((-5, 7), (0.06, 0.22)),      # Rocky Pass's streaked, mossy grey faces
    "rock": ((50, 255), (0.5, 1.0)),          # the desert's red and orange canyons
    "greyrock": ((8, 40), (0.15, 0.35)),      # Rocky Pass's grey-olive cliffs (its rivers are not warm)
}
ROCK_LINES = {"mossrock": 0.08}   # rock: ROCK_LINES_MOST for a kind (Rocky Pass's concrete walls are near the moss's colour)
ROCK_TRACKS = {"rock": {1, 5}, "greyrock": {3}, "mossrock": {3},   # Redrock Ridge, Lost Canyons; Rocky Pass
               "plaster": {2}, "windows": {2}, "flowers": {2},      # Atlantica's buildings, windows, flower beds
               "stonewall": {2}, "palms": {2}, "foliage": {2}, "palmtree": {2},
               "snow": {4, 7},
               "leafrock": {0}, "leaflitter": {0}, "planks": {0}}   # Hometown's slopes, leaf litter, tunnel                                      # Country Woods, The Summit                      # and its brown stone walls, palms
SNOW_LUM = (130.0, 155.0)    # snow: a texel's brightness (0-255), from (none) to (all snow) -- below it slush, asphalt, rock
SNOW_SAT = (0.18, 0.26)      # snow: its saturation, from and to (a bluish texel, blue over red, may have 0.2 more:
SNOW_BLUE_SAT = 0.2          # the blue shadows in Country Woods' drifts)
SNOW_WARM_MOST = (-22.0, -12.0)   # snow: blue over red (0-255), from (none) to (all): never warm (cream walls, sand)
SNOW_SHARE = 0.1             # snow: of a picture's texels snow, at least (a cliff's foot of snow too)
SNOW_LEAST_AREA = 300.0      # snow: square units covered, at least
SNOW_LINES_MOST = 0.26       # snow: its rows' or columns' sharpest step, at most (siding, buildings, windows have more)
SNOW_BLUE_LEAST = 3.0        # snow: on a standing picture, its snow's mean blue over red, at least (grey hedges and
SNOW_ROAD_BLUE_LEAST = -2.0  # concrete are not bluish); on the road (lying flat) at least this (grey slush by the asphalt)
SNOW_MARK_REACH = 40         # snow's photograph (clean_snow): a footprint is its brightness at mid scale (against this
SNOW_MARK_STEP = 4.0         # round it, pixels at 2048) this far off (0-255), either way, or its rim stepping
SNOW_RIM_STEP = 14.0         # this or more against 20 pixels round it;
SNOW_SHIFTS = ((0.5, 0), (0, 0.5), (0.5, 0.5), (0.25, 0.75), (0.75, 0.25), (1 / 3, 1 / 6), (1 / 6, 2 / 3))   # filled from
                             # the photograph moved by these parts of its side (wrapping round: it still tiles)
SNOW_SPECK_PERCENT = 1.5     # and its darkest fine specks (this percent) lifted
EDGE_WRAP_MOST = 3.0         # snow: a picture whose own step across an edge (to the far edge) is this many times its
                             # steps inside does not repeat that way (a strip: rock over snow, snow beside asphalt):
EDGE_BLUR = 0.2              # there its broad colour (blurred by this, in the game's texels) made the game's,
EDGE_BAND = 2.0              # all of it at the edge and none this many texels in (unwrapped_edges)
GRASS_PHOTO = {   # grass as a photograph in the game's colour, on these tracks: (photograph, metres a tile,
                  # the game's colour's blur in its texels -- Rocky Pass keeps its leafy clumps)
    2: ("sparse_grass", 2.0, 2.0), 6: ("sparse_grass", 2.0, 2.0), 3: ("leafy_grass", 2.0, 0.7)}
LAWN_GAIN = 1.6              # grass as a photograph: its shade's strength
ROCK_LUM_ONLY = {"mossrock", "stonewall", "leafrock"}   # rock: only the photograph's light and shade, the game's hue (its streaks' grey)
FINE_REACH = 16              # lawn, plaster: the photograph's shade only up to side/FINE_REACH wide (its blots would repeat)
PLASTER_PALE = 0.5           # plaster: the wall's brightness (0-1), at least
PLASTER_SAT_MOST = 0.3       # plaster: the wall's saturation, at most
PLASTER_SHARE = 0.3          # plaster: of a picture's texels wall, at least
PLASTER_LOUD_MOST = 0.15     # plaster: of its texels coloured (saturation over 0.25, bright) and not wall, at most (signs)
PLASTER_WALL_SAT = 0.32      # plaster: the wall's own colour's saturation, at most (not water, glass)
PLASTER_WALL_LUM = 150.0     # plaster: the wall's own brightness (0-255), at least (not a metal gate) --
PLASTER_TAN = (0.15, 100.0)  # or, a tan or sandy wall, its saturation and brightness this or more
FOLIAGE_LEAST = 0.1          # plaster: leaves on a wall only when this share of it is leaves (no dots from a greenish speckle)
RIDGES_LINES = 0.15          # plaster: a ridged or columned wall (its sharpest step across this or more): its light and
RIDGES_EDGE = 0.15           # shade blurred along the ridges only, its edges this soft (texels), and
RIDGES_SHADOW = 0.2          # its grooves this much darker at most (a soft baked shadow)
WINDOWS_LINES = 0.3          # windows: its sharpest step across, at least (mullions, frames)
GLASS_BLUE = 0.5             # windows off the road's polygons (buildings further off): of its texels blue (blue over
GLASS_LINES = 0.2            # red by 25, at least green), its sharpest step across, at least;
GLASS_WHITE_MOST = 0.12      # of its texels white (brightness over 0.75), at most (the road signs' letters),
GLASS_CYAN_MOST = 0.08       # and cyan (green over red by 25), at most (water, awnings)
AXIS_REACH = 2               # windows: smoothed along their edges this many texels each way
AXIS_EDGE = 16.0             # windows: a brightness step (0-255, both ways summed) this or more is an edge, not flat glass
PALM_SEE_THROUGH = (0.15, 0.5)    # palms (now bushes only): of its texels see-through, from and to -- the palm
                                  # trees (0.76) and fan-palm fronds (0.06-0.12) made this way looked worse than the
                                  # game's (2026-12-16): left the game's until a palm asset is drawn for them
PALM_GREEN = 0.4             # palms: of its solid texels leaf-green, at least
PALM_SHADOW = 0.28           # palms: the crown's inside this much darker at most (a soft baked shadow)
FOLIAGE_CLUMPS = 0.04        # foliage: a hedge's leaf clumps, its mid-scale contrast this or more (a lawn's is under 0.025)
FOLIAGE_GREEN = 0.7          # foliage: of its solid texels leaf-green, at least
LEAF_CRISP_LEAST = 12.0      # plants: a step this or more between a leaf and what is round it made sharp
WINDOWS_CRISP_LEAST = 8.0    # windows (their noise smoothed already): a step this or more made sharp
CRISP_LEAST = 18.0           # windows: a step in brightness (0-255) this or more is an edge made sharp
CRISP_DENOISE = 2            # windows: rounds of smoothing the speckle away first
DENOISE_COLOUR = 12.0        # windows, plaster: the speckle blurred away within this colour distance (0-255)
FLOWER_FINE = 0.06           # flowers: fine contrast, at least (smooth wooden decks are warm too)
FLOWER_SHARE = 0.5           # flowers: of its texels red over green by 25% and saturated (pink, purple, orange)
STONE_SAT = (0.2, 0.35)      # stonewall: its saturation, from and to; red over green, blue at least green (purple-brown)
PLASTER_LINES_MOST = 0.45    # plaster: its sharpest step across, at most (glass's reflections step more)
PLASTER_GRADIENT = 0.25      # plaster: with this share of dark texels or more, a window's sharp edges needed (not a smooth shadow)
PLASTER_HUE_NEAR, PLASTER_HUE_FAR = 10.0, 18.0   # plaster: a texel's hue off the wall's (% of brightness)
PLASTER_LUM_NEAR, PLASTER_LUM_FAR = 50.0, 80.0   # plaster: its brightness off the wall's (0-255)
ROCK_SOFTEN = 1.0            # rock: the game's colour blurred this wide (its texels): its cracks soft, its shapes kept
BONE_LEAST = 150.0           # rock: bones (the canyons' white bones) only on a picture whose whitest texel's
                             # smallest channel is this or more (0-255; pale rock is tan: its blue stays under 140)
BONE_OVER = 60.0             # rock: a bone's smallest channel over the picture's median by this, at least; its
BONE_UP = 0.35               # edge there or this far up to the whitest texel, whichever is higher
BONE_EDGE = 1.5              # rock: a bone's edge this soft, in the new picture's pixels at 1024
BONE_SHADE = 0.35            # rock: the photograph's light and shade on a bone, this strong
BONE_SHADOW = 0.45           # rock: the rock round a bone this much darker, at the bone's edge


def fnv(data):
    h = 0x811c9dc5
    for b in data:
        h = ((h ^ b) * 0x01000193) & 0xffffffff
    return h


def decode1555(data, off, w, h):
    px = np.frombuffer(data, dtype="<u2", count=w * h, offset=off + 16).reshape(h, w).astype(np.uint32)
    rgba = np.empty((h, w, 4), np.uint8)
    rgba[..., 0] = ((px >> 10) & 31) * 255 // 31
    rgba[..., 1] = ((px >> 5) & 31) * 255 // 31
    rgba[..., 2] = (px & 31) * 255 // 31
    rgba[..., 3] = np.where(px & 0x8000, 255, 0)
    return rgba


def texture_blocks(track):
    return [(e[44], struct.unpack_from("<H", e, 45)[0]) for e in track["lights"]]


def road_pictures(frd):
    """{qfs index: (area, flat share)} of a track's road polygons."""
    track = port_track.read_nfs3(frd)
    blocks = texture_blocks(track)
    area, flat, sizes = {}, {}, {}
    for b in track["blocks"]:
        chunk = b["chunks"][ROAD_CHUNK]
        if not chunk:
            continue
        v = np.frombuffer(b["vertex_data"], dtype="<f4").reshape(-1, 3)
        for at in range(0, len(chunk["data"]), 14):
            i0, i1, i2, _ = struct.unpack_from("<4H", chunk["data"], at)
            tex = struct.unpack_from("<H", chunk["data"], at + 8)[0] & 0x7ff
            if tex >= len(blocks) or blocks[tex][0]:
                continue   # a lane's
            q = blocks[tex][1]
            n = np.cross(v[i1] - v[i0], v[i2] - v[i0])
            length = float(np.linalg.norm(n))
            if length <= 0:
                continue
            area[q] = area.get(q, 0.0) + length / 2
            # The polygon spans the whole picture: its first edge is the picture's width, its second its height.
            sizes.setdefault(q, []).append((float(np.linalg.norm(v[i1] - v[i0])), float(np.linalg.norm(v[i2] - v[i1]))))
            if abs(n[1]) / length > FLAT:
                flat[q] = flat.get(q, 0.0) + length / 2
    return {q: (a, flat.get(q, 0.0) / a, tuple(np.median(np.array(sizes[q]), axis=0))) for q, a in area.items()}


def asphalt_share(rgb):
    """Per texel, 0 to 1: how asphalt-coloured (soft edges on the three tests)."""
    c = rgb.astype(np.float32) / 255
    mx, mn = c.max(axis=2), c.min(axis=2)
    lum = c @ np.array([0.299, 0.587, 0.114], np.float32)
    sat = (mx - mn) / (mx + 1e-6)

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return (1 - step(sat, GREY - 0.04, GREY + 0.04)) * step(lum, DARKEST - 0.04, DARKEST + 0.04) \
        * (1 - step(lum, LIGHTEST - 0.05, LIGHTEST + 0.05))


def is_asphalt_whole(rgba):
    """The first test, over the whole picture: mostly asphalt-coloured, even
    along the road, without fine contrast."""
    rgb = rgba[..., :3]
    share = float((asphalt_share(rgb) > 0.5).mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    rows = float(lum.mean(axis=1).std())
    blurred = np.asarray(Image.fromarray(rgb).convert("L").filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    fine = float((lum - blurred).std())
    return share >= 0.35 and rows <= 0.01 and fine <= FINE_MOST


def leaf_share(rgb):
    """Of the picture's texels, the share that are leaves: brown, orange, red
    or yellow, and colourful."""
    c = rgb.astype(np.float32) / 255
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx, mn = c.max(axis=2), c.min(axis=2)
    sat = (mx - mn) / (mx + 1e-6)
    return float(((r > g * 1.08) & (g >= b) & (sat > 0.3) & (mx > 0.15)).mean())


def is_asphalt(rgba):
    """Mostly road: a share of its texels asphalt (asphalt_texels) -- the rest
    may be leaves, paint, dirt or a kerb over it -- and that asphalt even along
    the road and without fine contrast (no planks, cobbles, grates)."""
    rgb = rgba[..., :3]
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    m, ref = asphalt_texels(rgb)
    share = float((m > 0.5).mean())
    if share < 0.05:
        return False, "asphalt %.2f" % share
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    w = (m > 0.5).astype(np.float32)
    rows_w = w.sum(axis=1)
    means = (lum * w).sum(axis=1)[rows_w >= 3] / rows_w[rows_w >= 3]
    rows = float(means.std()) if len(means) >= 4 else 1.0
    # Fine contrast against the asphalt's own neighbourhood, on asphalt only.
    local = wrap_blur(lum * w, 1.5) / np.maximum(wrap_blur(w, 1.5), 1e-3)
    fine = float(np.sqrt(((lum - local) ** 2 * w).sum() / max(w.sum(), 1)))
    leaves = leaf_share(rgb)
    # Asphalt as it was taken first, or a road the leaves lie on (the test on
    # its asphalt alone): not a dark deck, a kerb or a snow bank.
    ok = is_asphalt_whole(rgba) or (leaves >= LEAVES_LEAST and share >= ASPHALT_SHARE
                                    and rows <= EVEN_ROWS and fine <= FINE_MOST) \
        or (TRACK[0] in LEAF_TRACKS and leaves >= LEAVES_HEAVY and rows <= LEAVES_HEAVY_ROWS and fine <= LEAVES_HEAVY_FINE)
    return ok, "asphalt %.2f, rows %.3f, fine %.3f, leaves %.2f" % (share, rows, fine, leaves)


def grass_share(rgb):
    """Per texel, 0 to 1: how grass-coloured -- green over red and blue, and
    colourful enough not to be a grey with a tint (soft edges)."""
    c = rgb.astype(np.float32) / 255
    r, g, b = c[..., 0], c[..., 1], c[..., 2]
    mx, mn = c.max(axis=2), c.min(axis=2)
    sat = (mx - mn) / (mx + 1e-6)

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return step(g / (r + 1e-3), 1.0, 1.08) * step(g / (b + 1e-3), 1.05, 1.15) * step(sat, GRASS_SAT - 0.04, GRASS_SAT + 0.04) \
        * step(mx, 0.04, 0.08)


def is_grass(rgba, flat):
    rgb = rgba[..., :3]
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    share = float((grass_share(rgb) > 0.5).mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    blurred = np.asarray(Image.fromarray(rgb).convert("L").filter(ImageFilter.BoxBlur(3)), np.float32) / 255
    fine = float((lum - blurred).std())
    ok = share >= GRASS_SHARE and fine <= GRASS_FINE_MOST and flat >= GRASS_FLAT
    return ok, "grass %.2f, fine %.3f, flat %.2f" % (share, fine, flat)


def dirt_share(rgb):
    """Per texel, 0 to 1: how dirt-coloured -- sand, soil, a dirt road: warm
    (red over green over blue, red over blue by 12 of 255 or more), not green,
    not dark (soft edges)."""
    c = rgb.astype(np.float32)
    r, g, b = c[..., 0], c[..., 1], c[..., 2]

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    return step(r - b, DIRT_WARM - 6, DIRT_WARM + 6) * step(r / (g + 1), 0.95, 1.0) * step(g / (b + 1), 0.92, 0.98) \
        * step(c.max(axis=2), 25, 40)


def is_dirt(rgba, flat):
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3]
    share = float((dirt_share(rgb) > 0.5).mean())
    mean = rgb.reshape(-1, 3).mean(axis=0)
    bright = float(mean.max())
    yellow = float(mean[1] - mean[2])
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    rows = lum.mean(axis=1)
    lines = float((rows - wrap_blur(rows[:, None], 3)[:, 0]).std())   # planks' seams across
    fine = float((lum - wrap_blur(lum, 1.0)).std())                    # leaves, cobbles
    ok = share >= DIRT_SHARE and flat >= DIRT_FLAT and (
        bright >= DIRT_BRIGHT
        or bright >= DIRT_FIELD_BRIGHT and yellow >= DIRT_FIELD_YELLOW and lines <= DIRT_FIELD_LINES
        and fine <= DIRT_FIELD_FINE)
    return ok, "dirt %.2f, flat %.2f, bright %.0f, yellow %.0f, lines %.3f, fine %.3f" % (
        share, flat, bright, yellow, lines, fine)


def snow_share(rgb):
    """Per texel, 0 to 1: how snow-coloured -- bright, near grey or bluish
    (blue over red), never warm (soft edges)."""
    c = rgb.astype(np.float32)
    r, b = c[..., 0], c[..., 2]
    lum = c @ np.array([0.299, 0.587, 0.114], np.float32)
    mx = c.max(axis=2)
    sat = (mx - c.min(axis=2)) / (mx + 1)

    def step(x, a, b):
        t = np.clip((x - a) / (b - a), 0, 1)
        return t * t * (3 - 2 * t)
    blue = step(b - r, -2, 8) * SNOW_BLUE_SAT
    return step(lum, *SNOW_LUM) * (1 - step(sat, SNOW_SAT[0] + blue, SNOW_SAT[1] + blue)) \
        * step(b - r, *SNOW_WARM_MOST)


def is_snow(rgba, flat):
    """Snow: a share of its texels snow-coloured (snow_share), no long straight
    lines (buildings, siding), and that snow bluish -- or, on the road, grey
    slush by the asphalt (Country Woods, The Summit only: ROCK_TRACKS)."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3]
    m = snow_share(rgb) > 0.5
    share = float(m.mean())
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    lines = max(float(np.abs(np.diff(lum.mean(axis=1))).max()), float(np.abs(np.diff(lum.mean(axis=0))).max()))
    blue = float((rgb[m][:, 2].astype(np.float32) - rgb[m][:, 0]).mean()) if m.any() else -255.0
    ok = share >= SNOW_SHARE and lines <= SNOW_LINES_MOST \
        and blue >= (SNOW_ROAD_BLUE_LEAST if flat >= FLAT_SHARE else SNOW_BLUE_LEAST)
    return ok, "snow %.2f, lines %.3f, blue %.1f, flat %.2f" % (share, lines, blue, flat)


def clean_snow(picture):
    """Snow's photograph with its footprints taken out, so they do not repeat
    on every tile: a footprint is where the brightness at mid scale (a few
    pixels against SNOW_MARK_REACH round it) is SNOW_MARK_STEP darker or
    lighter, or its rim steps SNOW_RIM_STEP or more, grown a little; it is
    filled from the photograph moved by part of its side (SNOW_SHIFTS,
    wrapping round, so the photograph still tiles) where that is clean.
    Then its broad blotches made even (the game's colour shades the snow)
    and the darkest fine specks lifted: only the powder's grain is left."""
    a = np.asarray(picture, np.float32)
    side = a.shape[0]
    s = side / 2048

    def lum(x):
        return x @ np.array([0.299, 0.587, 0.114], np.float32)
    l = lum(a)
    mid = wrap_blur(l, 4 * s) - wrap_blur(l, SNOW_MARK_REACH * s)
    mark = np.clip((np.abs(mid) - SNOW_MARK_STEP) / SNOW_MARK_STEP, 0, 1)
    mark = np.maximum(mark, np.clip((np.abs(l - wrap_blur(l, 20 * s)) - SNOW_RIM_STEP) / 6, 0, 1))
    mark = np.clip(wrap_blur(mark, 10 * s) * 4, 0, 1)
    out = a
    for fy, fx in SNOW_SHIFTS:
        moved = np.roll(out, (int(side * fy), int(side * fx)), (0, 1))
        moved_mark = np.roll(mark, (int(side * fy), int(side * fx)), (0, 1))
        take = mark * (1 - moved_mark)
        out = out * (1 - take[..., None]) + moved * take[..., None]
        mark = mark * (1 - take) + mark * moved_mark * take
    l = lum(out)
    out = out * (l.mean() / wrap_blur(l, 80 * s))[..., None]
    l = lum(out)
    fine = l - wrap_blur(l, 6 * s)
    out = out + (np.maximum(fine, np.percentile(fine, SNOW_SPECK_PERCENT)) - fine)[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def unwrapped_edges(image, rgba):
    """A picture made by remake (which wraps round, as for a picture the game
    repeats) put right at the edges the game's picture does not repeat across
    (its step there EDGE_WRAP_MOST times its steps inside, or more: a strip
    such as rock over snow, or snow beside asphalt): near such an edge its
    broad colour (blurred by EDGE_BLUR texels, the edge held) made the game's
    there as the GPU draws it (bilinear, its last texel's colour at the edge) -- all of it at the
    edge, none EDGE_BAND texels in; the photograph's grain kept.  So each edge
    meets its neighbouring picture as the game's did, and the far edge's
    colour the wrapping blurs carried in is gone."""
    game = rgba[..., :3].astype(np.float32)
    small, side = game.shape[0], image.size[0]
    scale = side / small
    steps = [float(np.abs(np.diff(game, axis=a)).mean()) + 1 for a in (0, 1)]
    edge = [float(np.abs(game.take(0, axis=a) - game.take(-1, axis=a)).mean()) for a in (0, 1)]
    held = [edge[a] / steps[a] >= EDGE_WRAP_MOST for a in (0, 1)]
    if not any(held):
        return image

    def held_blur(a, pad):
        # A blur that holds the edges marked held (padded with the edge) and
        # wraps round the others.
        widths = [(pad, pad) if held[0] else (0, 0), (pad, pad) if held[1] else (0, 0)] + [(0, 0)] * (a.ndim - 2)
        b = wrap_blur(np.pad(a, widths, mode="edge"), EDGE_BLUR * scale)
        return b[pad if held[0] else 0:, pad if held[1] else 0:][:a.shape[0], :a.shape[1]]
    pad = 4
    padded = np.pad(game, [(pad, pad) if held[0] else (0, 0), (pad, pad) if held[1] else (0, 0), (0, 0)], mode="edge")
    im = Image.fromarray(np.clip(padded, 0, 255).astype(np.uint8))
    # As the GPU draws the game's picture: bilinear between texels' centres,
    # its last texel's colour at the edge.
    big = np.asarray(wrapped(im, lambda i: i.resize((round(i.width * scale), round(i.height * scale)), Image.BILINEAR)),
                     np.float32)
    cut = round(pad * scale)
    target = big[cut if held[0] else 0:, cut if held[1] else 0:][:side, :side]
    out = np.asarray(image, np.float32)
    broad = held_blur(out, cut)
    band = np.zeros((side, side), np.float32)
    d = np.minimum(np.arange(side), np.arange(side)[::-1]) + 0.5
    reach = EDGE_BAND * scale
    fade = 1 - np.clip(d / reach, 0, 1)
    fade = fade * fade * (3 - 2 * fade)
    if held[0]:
        band = np.maximum(band, fade[:, None])
    if held[1]:
        band = np.maximum(band, fade[None, :])
    out = out + (target - broad) * band[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def rock_test(kind):
    """The picture test of a rock material: a cliff (standing up), the colour
    of its kind on the whole, rough (fine contrast), without long straight
    lines (planks, bricks, buildings) or a black tunnel's mouth."""
    (warm_lo, warm_hi), (sat_lo, sat_hi) = ROCK_COLOUR[kind]

    def test(rgba, flat):
        if (rgba[..., 3] < 128).any():
            return False, "see-through"
        rgb = rgba[..., :3].astype(np.float32)
        lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32) / 255
        fine = float((lum - wrap_blur(lum, 1.0)).std())
        lines = max(float(np.abs(np.diff(lum.mean(axis=1))).max()), float(np.abs(np.diff(lum.mean(axis=0))).max()))
        mean = rgb.reshape(-1, 3).mean(axis=0)
        warm = float(mean[0] - mean[2])
        mx = rgb.max(axis=2)
        sat = float(((mx - rgb.min(axis=2)) / (mx + 1)).mean())
        black = float((mx < 20).mean())
        ok = flat <= ROCK_FLAT_MOST and warm_lo <= warm <= warm_hi and sat_lo <= sat <= sat_hi \
            and lines <= ROCK_LINES.get(kind, ROCK_LINES_MOST) and fine >= ROCK_FINE_LEAST and black <= ROCK_BLACK_MOST
        return ok, "flat %.2f, warm %.0f, sat %.2f, lines %.3f, fine %.3f, black %.2f" % (
            flat, warm, sat, lines, fine, black)
    return test


def plaster_texels(rgb):
    """Per texel, 0 to 1: a building's plain wall -- near the colour of the
    picture's pale, quiet texels (their median), in hue and brightness, read
    through a texel-wide blur (the game's stucco is a pastel speckle), lone
    texels following their neighbours.  Windows, frames, doors, lamps are not."""
    c = wrap_blur(rgb.astype(np.float32), 1.0)
    weights = np.array([0.299, 0.587, 0.114], np.float32)
    lum = c @ weights
    mx, mn = c.max(axis=2), c.min(axis=2)
    sat = (mx - mn) / (mx + 1)
    pale = (lum >= PLASTER_PALE * 255) & (sat <= PLASTER_SAT_MOST)
    if pale.sum() < 8:
        return np.zeros(lum.shape, np.float32)
    ref = np.median(c[pale], axis=0)
    reflum = float(ref @ weights)
    off = np.linalg.norm(((c - lum[..., None]) / (lum[..., None] + 16) - (ref - reflum) / (reflum + 16)) * 100, axis=-1)
    m = np.clip((PLASTER_HUE_FAR - off) / (PLASTER_HUE_FAR - PLASTER_HUE_NEAR), 0, 1) \
        * np.clip((PLASTER_LUM_FAR - np.abs(lum - reflum)) / (PLASTER_LUM_FAR - PLASTER_LUM_NEAR), 0, 1)
    around = sum(np.roll(np.roll(m, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    m = np.where(around < 0.35, np.minimum(m, around), np.where(around > 0.7, np.maximum(m, around), m))
    return m.astype(np.float32)


def is_plaster(rgba, flat):
    """A building's wall: standing, mostly plain pale wall (plaster_texels),
    little strong colour (not a sign, water or the sky)."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3].astype(np.float32)
    wall = plaster_texels(rgba[..., :3]) > 0.5
    leaves = float((grass_share(rgba[..., :3]) > 0.5).mean())
    share = float(wall.mean()) / max(1 - leaves, 0.25)   # of what is not leaves (hanging plants over a wall)
    if not wall.any():
        return False, "no wall"
    ref = rgb[wall].mean(axis=0)
    ref_sat = float((ref.max() - ref.min()) / (ref.max() + 1))
    ref_lum = float(ref @ np.array([0.299, 0.587, 0.114], np.float32))
    mx = rgb.max(axis=2)
    sat = (mx - rgb.min(axis=2)) / (mx + 1)
    loud = float(((sat > 0.25) & (mx > 100) & ~wall & (grass_share(rgba[..., :3]) < 0.5)).mean())   # leaves are not
    lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    dark = float((lum < 0.25).mean())
    lines = max(float(np.abs(np.diff(lum.mean(axis=1))).max()), float(np.abs(np.diff(lum.mean(axis=0))).max()))
    ok = flat <= ROCK_FLAT_MOST and share >= PLASTER_SHARE and loud <= PLASTER_LOUD_MOST \
        and ref_sat <= PLASTER_WALL_SAT \
        and (ref_lum >= PLASTER_WALL_LUM or ref_sat >= PLASTER_TAN[0] and ref_lum >= PLASTER_TAN[1]) \
        and not (dark >= PLASTER_GRADIENT and lines < ROCK_LINES_MOST) and lines <= PLASTER_LINES_MOST
    return ok, "flat %.2f, wall %.2f, wall's sat %.2f, lum %.0f, loud %.2f, dark %.2f, lines %.3f" % (
        flat, share, ref_sat, ref_lum, loud, dark, lines)


def denoise(rgb, rounds=2):
    """The game's speckle (its 16-bit colour's dither) smoothed away, edges
    kept: each texel the mean of its 3 x 3 neighbours (wrapping round),
    weighted by how near each is to it in colour (DENOISE_COLOUR)."""
    c = rgb.astype(np.float32)
    for _ in range(rounds):
        total = np.zeros_like(c)
        weight = np.zeros(c.shape[:2] + (1,), np.float32)
        for dy in (-1, 0, 1):
            for dx in (-1, 0, 1):
                n = np.roll(np.roll(c, dy, 0), dx, 1)
                w = np.exp(-((n - c) ** 2).sum(axis=2, keepdims=True) / (2 * DENOISE_COLOUR ** 2))
                total += n * w
                weight += w
        c = total / weight
    return np.clip(c, 0, 255).astype(np.uint8)


def sharp_bigger(rgb, side, edge=0.3):
    """A picture made bigger sharp, wrapping round: each texel a block, its
    edges `edge` of a texel soft -- windows, frames, doors, ridges."""
    small = Image.fromarray(rgb)
    scale = side / small.width
    return wrapped(small, lambda im: im.resize((im.width * side // small.width, im.height * side // small.height),
                                                Image.NEAREST).filter(ImageFilter.GaussianBlur(scale * edge)))


def is_windows(rgba, flat):
    """Windows, glass fronts, frames: standing, sharp steps across (mullions)."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    lines = max(float(np.abs(np.diff(lum.mean(axis=1))).max()), float(np.abs(np.diff(lum.mean(axis=0))).max()))
    ok = flat <= ROCK_FLAT_MOST and lines >= WINDOWS_LINES
    return ok, "flat %.2f, lines %.3f" % (flat, lines)


def is_palm(rgba, flat):
    """A palm, a fern, a frond: a cut-out (some of it see-through) whose solid
    texels are mostly leaf-green."""
    clear = rgba[..., 3] < 128
    see = float(clear.mean())
    if not PALM_SEE_THROUGH[0] <= see <= PALM_SEE_THROUGH[1]:
        return False, "see-through %.2f" % see
    green = float((grass_share(rgba[..., :3])[~clear] > 0.5).mean())
    return green >= PALM_GREEN, "see-through %.2f, green %.2f" % (see, green)


PALM_RENDERS = Path(__file__).resolve().parent.parent / "assets" / "palms"


def is_palm_tree(rgba, flat):
    """A palm tree's sprite: mostly see-through (60% or more), its solid part a
    green crown over a narrow brown trunk that runs to the bottom."""
    solid = rgba[..., 3] >= 128
    see = 1 - float(solid.mean())
    if see < 0.6:
        return False, "see-through %.2f" % see
    green = float((grass_share(rgba[..., :3])[solid] > 0.5).mean())
    bottom = solid[-max(2, rgba.shape[0] // 16):].any(axis=1).all()
    return green >= 0.3 and bool(bottom), "see-through %.2f, green %.2f, trunk to the bottom %s" % (see, green, bottom)


def _rows_shape(alpha):
    """Of a palm's alpha (H x W, bool): its top row, its crown's bottom row,
    its base row, and its trunk's width."""
    rows = np.where(alpha.any(axis=1))[0]
    top, base = int(rows[0]), int(rows[-1])
    width = alpha.sum(axis=1)
    trunk = float(np.median(width[base - max(2, (base - top) // 5):base + 1]))
    # The crown's bottom: its lowest row three times the trunk's width or more
    # (its fronds' tips at the top are as narrow as the trunk).
    wide = np.where(width[:base + 1] > 3 * max(trunk, 1))[0]
    crown = int(wide[-1]) if len(wide) else top
    return top, crown, base, trunk


def _sample(img, xs, ys):
    """img (H x W x C, float) at the points xs, ys (H' x W'), bilinear; outside it 0."""
    h, w = img.shape[:2]
    x0 = np.floor(xs).astype(int); y0 = np.floor(ys).astype(int)
    fx = (xs - x0)[..., None]; fy = (ys - y0)[..., None]
    out = 0
    for dy, wy in ((0, 1 - fy), (1, fy)):
        for dx, wx in ((0, 1 - fx), (1, fx)):
            yy, xx = y0 + dy, x0 + dx
            ok = ((yy >= 0) & (yy < h) & (xx >= 0) & (xx < w))[..., None]
            out = out + img[np.clip(yy, 0, h - 1), np.clip(xx, 0, w - 1)] * ok * wy * wx
    return out


def remake_palm_tree(rgba, side):
    """A palm tree's sprite drawn again from a CC0 palm model rendered in Blender
    (assets/palms): the render's crown laid over the game's crown, its trunk
    down the game's trunk (each its own straight stretch up and down; across,
    the crown's span the game's) -- a half tree (#158: its trunk the right
    edge, the game mirrors it) from the straight palm cut at its trunk, a
    whole one (#159) from the bent palm, turned to lean as the game's does.
    The fronds' and the trunk's colours each the game's (mean and spread per
    channel); the see-through as rendered, smooth; its clear texels the
    colour of the solid round them (no dark rim when the GPU filters it)."""
    n = rgba.shape[0]
    solid = rgba[..., 3] >= 128
    half = solid[:, -1].mean() >= 0.4 and solid[:, -2:].any(axis=1)[n // 2:].all()
    render = np.asarray(Image.open(PALM_RENDERS / ("palm_straight.png" if half else "palm_bend.png")).convert("RGBA"),
                        np.float32)
    ra = render[..., 3] > 127
    gtop, gcrown, gbase, _ = _rows_shape(solid)
    rtop, rcrown, rbase, _ = _rows_shape(ra)
    crown_rows = ra[rtop:rcrown + 1]
    cxs = np.where(crown_rows.any(axis=0))[0]
    rx0, rx1 = float(cxs[0]), float(cxs[-1])
    trunk_x = float(np.where(ra[rcrown + 5:rcrown + 25].any(axis=0))[0].mean())
    base_x = float(np.where(ra[rbase - 3:rbase + 1].any(axis=0))[0].mean())
    gcx = np.where(solid[gtop:gcrown + 1].any(axis=0))[0]
    gx0, gx1 = float(gcx[0]), float(gcx[-1]) + 1
    if not half:
        g_base_x = float(np.where(solid[gbase - 1:gbase + 1].any(axis=0))[0].mean())
        if (g_base_x - (gx0 + gx1) / 2) * (base_x - (rx0 + rx1) / 2) < 0:
            render = render[:, ::-1]                      # lean as the game's
            ra = ra[:, ::-1]
            rx0, rx1 = render.shape[1] - 1 - rx1, render.shape[1] - 1 - rx0
    s = side / n
    Y, X = np.mgrid[0:side, 0:side].astype(np.float32) + 0.5
    gy = Y / s
    # Up and down: the crown's rows to the crown's, the trunk's to the trunk's.
    ry = np.where(gy <= gcrown,
                  rtop + (gy - gtop) / max(gcrown - gtop, 1) * (rcrown - rtop),
                  rcrown + (gy - gcrown) / max(gbase + 1 - gcrown, 1) * (rbase + 1 - rcrown))
    ry = np.minimum(ry, rbase - 3)          # the trunk down to the bottom edge (the ground), never short of it
    # Across, in the crown: the crown's span the game's (a half tree: its left
    # half, the trunk at the right edge).
    if half:
        rx = rx0 + (X / s - gx0) / max(n - gx0, 1) * (trunk_x - rx0)
    else:
        rx = rx0 + (X / s - gx0) / max(gx1 - gx0, 1) * (rx1 - rx0)
    # Below it, the trunk: each row's centre and width the game's trunk's own
    # there (so it bends as the game's does), the render's trunk at that row
    # laid over it.
    def trunk_line(a, top_row):
        # Followed from its base up: in each row only the run of solid texels
        # nearest the row below's centre (frond tips beside it are not trunk).
        h = a.shape[0]
        cs, ws = np.zeros(h, np.float32), np.zeros(h, np.float32)
        rows = np.where(a.any(axis=1))[0]
        last = rows[-1]
        prev = float(np.where(a[last])[0].mean())
        prev_w = 1.0
        for y in range(last, -1, -1):
            xs = np.where(a[y])[0]
            if len(xs):
                runs = np.split(xs, np.where(np.diff(xs) > 1)[0] + 1)
                best = min(runs, key=lambda r: abs(r.mean() - prev))
                if abs(best.mean() - prev) <= max(3 * prev_w, 4):
                    prev, prev_w = float(best.mean()), float(len(best))
            cs[y], ws[y] = prev, prev_w
        cs[last + 1:], ws[last + 1:] = cs[last], ws[last]   # below its base: the base's (not 0, which the smoothing would pull in)
        k = max(1, h // 40)
        smooth = np.ones(2 * k + 1, np.float32) / (2 * k + 1)
        cs[top_row:] = np.convolve(np.pad(cs[top_row:], k, mode="edge"), smooth, mode="valid")
        ws[top_row:] = np.convolve(np.pad(ws[top_row:], k, mode="edge"), smooth, mode="valid")
        return cs, ws
    g_c, g_w = trunk_line(np.pad(solid, ((0, 0), (0, n if half else 0)), mode="reflect") if half else solid, gcrown)
    r_c, r_w = trunk_line(ra, rcrown)
    gyi = np.clip(gy.astype(int), 0, n - 1)
    ryi = np.clip(ry.astype(int), 0, render.shape[0] - 1)
    in_trunk = gy > gcrown + 1
    t_rx = r_c[ryi] + (X / s - g_c[gyi]) * r_w[ryi] / np.maximum(g_w[gyi], 1)
    rx = np.where(in_trunk, t_rx, rx)
    out = _sample(render, rx - 0.5, ry - 0.5)
    alpha = np.clip(out[..., 3] / 255, 0, 1)
    # In the trunk's rows, only the render's trunk (not frond tips or its flared
    # foot beside it in the same row), its edge a pixel soft.
    off_trunk = np.abs(rx - r_c[ryi]) - (r_w[ryi] / 2 + 1)
    alpha = np.where(in_trunk, alpha * np.clip(1 - off_trunk, 0, 1), alpha)
    rgb = out[..., :3] / np.maximum(alpha, 1e-4)[..., None]   # the render's colour, not darkened at its edge
    # Colours: fronds and trunk each the game's.
    game = rgba[..., :3].astype(np.float32)
    g_leaf = solid & (grass_share(rgba[..., :3]) > 0.5)
    rows_g = np.arange(n)[:, None] > gcrown
    g_trunk = solid & ~g_leaf & rows_g
    r_solid = alpha > 0.5
    below = (Y / s) > gcrown + 1                                   # the trunk's rows (the crown's midribs are not trunk)
    r_trunk = r_solid & below
    r_leaf = r_solid & ~below
    for rm, gm in ((r_leaf, g_leaf), (r_trunk, g_trunk)):
        if rm.sum() < 16 or gm.sum() < 4:
            continue
        rmean, rstd = rgb[rm].mean(axis=0), rgb[rm].std(axis=0) + 1
        gmean, gstd = game[gm].mean(axis=0), game[gm].std(axis=0) + 1
        k = np.clip(gstd / rstd, 0.6, 1.6)
        sel = rm if rm is r_trunk else (alpha > 0) & ~r_trunk
        rgb[sel] = (rgb[sel] - rmean) * k + gmean
    # Clear texels take the solid's colour round them.
    filled = rgb * alpha[..., None]
    weight = alpha.copy()
    for sigma in (2.0, 8.0, 32.0):
        wb = wrap_blur(alpha, sigma)
        cb = wrap_blur(rgb * alpha[..., None], sigma) / np.maximum(wb, 1e-4)[..., None]
        take = (weight < 0.02) & (wb > 1e-3)
        filled[take] = cb[take]
        weight[take] = 1
    colour = np.where(alpha[..., None] > 0.02, rgb, filled)
    return Image.fromarray(np.dstack([np.clip(colour, 0, 255), alpha * 255]).astype(np.uint8), "RGBA")


def is_foliage(rgba, flat):
    """A hedge: green leaf clumps, solid or all but (at most 5% see-through,
    the palms' least) -- not a lawn, whose blades are fine and even."""
    clear = rgba[..., 3] < 128
    if float(clear.mean()) > 0.05:
        return False, "see-through %.2f" % float(clear.mean())
    green = float((grass_share(rgba[..., :3])[~clear] > 0.5).mean())
    lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    clumps = float((wrap_blur(lum, 1) - wrap_blur(lum, rgba.shape[1] / 8)).std())
    return green >= FOLIAGE_GREEN and clumps >= FOLIAGE_CLUMPS, "green %.2f, clumps %.3f" % (green, clumps)


def remake_palm(rgba, side, span):
    """A palm's cut-out made again at side, its see-through kept (RGBA): its
    outline sharp and smooth (the alpha made bigger smoothly and cut at half,
    an edge a pixel wide), its fronds the game's made bigger crisp with
    forest leaves' fine shade, and a soft shadow baked into the crown's inside
    (where the fronds lie thickest round a pixel), at most PALM_SHADOW.  The
    see-through texels take their solid neighbours' colour, so no dark rim
    shows as the GPU filters and shrinks it."""
    solid = (rgba[..., 3] >= 128).astype(np.float32)
    rgb = rgba[..., :3].astype(np.float32)
    filled = rgb * solid[..., None]
    have = solid.copy()
    for sigma in (0.7, 1.5, 3.0, 6.0, 12.0):
        weight = wrap_blur(solid, sigma)
        spread = wrap_blur(rgb * solid[..., None], sigma) / np.maximum(weight, 1e-4)[..., None]
        take = (have < 0.5) & (weight > 1e-3)
        filled[take] = spread[take]
        have[take] = 1
    filled[have < 0.5] = (rgb * solid[..., None]).sum(axis=(0, 1)) / max(float(solid.sum()), 1)
    base = np.asarray(crisp_bigger(np.clip(filled, 0, 255).astype(np.uint8), side, LEAF_CRISP_LEAST, rounds=0),
                      np.float32)   # its leaflets' stripes kept, each edge sharp
    # The outline: the alpha made bigger smoothly, cut at half.
    small = rgba.shape[1]
    scale = side / small
    big = np.asarray(wrapped(Image.fromarray((solid * 255).astype(np.uint8)),
                             lambda i: i.resize((i.width * side // small, i.height * side // small), Image.BILINEAR)
                             .filter(ImageFilter.GaussianBlur(scale * 0.45))), np.float32) / 255
    t = np.clip((big - 0.42) / 0.16, 0, 1)
    alpha = t * t * (3 - 2 * t)
    # No photograph's grain on leaves (it read as sprinkles, 2026-12-16): the
    # game's own fronds, crisp, and the crown's soft shadow.
    fine = np.ones((side, side), np.float32)
    # Where the crown is thicker than on the whole: a dense palm all leaves is
    # not all in shadow, only its heart.
    thick = wrap_blur(alpha, side / 20)
    mean = float(thick[alpha > 0.5].mean()) if (alpha > 0.5).any() else 1.0
    inside = np.clip((thick - mean) / max(1.0 - mean, 0.08), 0, 1)
    edge_in = np.clip((wrap_blur(alpha, side / 64) - 0.5) * 2, 0, 1)   # and a fringe darker where fronds overlap the clear
    inside = np.maximum(inside, 0.35 * (1 - edge_in) * (alpha > 0.5))
    shade = 1 - PALM_SHADOW * inside * inside * (3 - 2 * inside)
    out = np.dstack([np.clip(base * (fine * shade)[..., None], 0, 255), alpha * 255]).astype(np.uint8)
    return Image.fromarray(out, "RGBA")


def is_glass(rgba, flat):
    """Blue glass windows that are not on the road's polygons: mostly blue,
    sharp bars, little white or cyan (signs, water)."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3].astype(np.float32)
    r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
    lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    blue = float(((b > r + 25) & (b >= g)).mean())
    white = float((lum > 0.75).mean())
    cyan = float(((g > r + 25) & (g > b - 15)).mean())
    lines = max(float(np.abs(np.diff(lum.mean(axis=1))).max()), float(np.abs(np.diff(lum.mean(axis=0))).max()))
    ok = blue >= GLASS_BLUE and lines >= GLASS_LINES and white <= GLASS_WHITE_MOST and cyan <= GLASS_CYAN_MOST
    return ok, "blue %.2f, lines %.3f, white %.2f, cyan %.2f" % (blue, lines, white, cyan)


def axis_smooth(rgb, reach=AXIS_REACH, rounds=2):
    """Windows' noise smoothed away along their edges, never across: the game's
    windows are bars and frames across and up and down, so each texel is
    smoothed sideways where it lies on a horizontal edge, up and down on a
    vertical one, and both ways on the flat glass between (wrapping round)."""
    c = rgb.astype(np.float32)
    taps = [k for k in range(-reach, reach + 1)]
    weights = np.array([np.exp(-k * k / (2 * (reach / 2) ** 2)) for k in taps], np.float32)
    weights /= weights.sum()
    for _ in range(rounds):
        lum = c @ np.array([0.299, 0.587, 0.114], np.float32)
        # Against each neighbour on its own: a bar a texel wide is a step both
        # ways (its two neighbours are alike, a central difference misses it).
        gx = np.maximum(np.abs(np.roll(lum, -1, 1) - lum), np.abs(np.roll(lum, 1, 1) - lum))
        gy = np.maximum(np.abs(np.roll(lum, -1, 0) - lum), np.abs(np.roll(lum, 1, 0) - lum))
        # A line runs on: the step's strength averaged along it, so the noise's
        # lone steps fall and a bar's stay.
        gx = sum(np.roll(gx, k, 0) for k in (-2, -1, 0, 1, 2)) / 5
        gy = sum(np.roll(gy, k, 1) for k in (-2, -1, 0, 1, 2)) / 5
        along_x = sum(w * np.roll(c, k, 1) for k, w in zip(taps, weights))   # sideways
        along_y = sum(w * np.roll(c, k, 0) for k, w in zip(taps, weights))   # up and down
        both = sum(w * np.roll(along_x, k, 0) for k, w in zip(taps, weights))
        total = gx * gx + gy * gy + 1e-3
        horizontal = (gy * gy / total)[..., None]   # an edge across: smooth along it, sideways
        flat = np.clip(1 - (gx + gy) / AXIS_EDGE, 0, 1)[..., None]
        c = flat * both + (1 - flat) * (horizontal * along_x + (1 - horizontal) * along_y)
    return np.clip(c, 0, 255).astype(np.uint8)


def crisp_bigger(rgb, side, least=None, rounds=None):
    """A picture made bigger smooth but with its edges sharp, wrapping round:
    its speckle smoothed away (denoise), made bigger smoothly (bicubic), then
    each pixel pushed towards the darker or the lighter side of the edge it is
    on (the least and most round it, a texel wide) where that edge is a real
    one (a step of CRISP_LEAST or more) -- frames and bars come out as clean
    lines along their true shape, not as the texels' blocks, and flat glass
    stays flat."""
    clean = denoise(rgb, rounds=CRISP_DENOISE if rounds is None else rounds) if rounds != 0 else rgb
    small = Image.fromarray(clean)
    big = np.asarray(wrapped(small, lambda im: im.resize((im.width * side // small.width,
                                                           im.height * side // small.height), Image.BICUBIC)),
                     np.float32)
    reach = max(1, int(round(side / small.width / 2)))
    lum = big @ np.array([0.299, 0.587, 0.114], np.float32)
    lo, hi = lum.copy(), lum.copy()
    for axis in (0, 1):
        a, b = lo.copy(), hi.copy()
        for k in range(1, reach + 1):
            for d in (-k, k):
                a = np.minimum(a, np.roll(lo, d, axis))
                b = np.maximum(b, np.roll(hi, d, axis))
        lo, hi = a, b
    span = hi - lo
    t = np.clip((lum - lo) / np.maximum(span, 1e-3), 0, 1)
    snapped = t * t * (3 - 2 * t)
    snapped = snapped * snapped * (3 - 2 * snapped)              # twice: a crisp edge, a pixel or two wide
    least = CRISP_LEAST if least is None else least
    edge = np.clip((span - least) / least, 0, 1)                  # only where the step is a real one
    target = lo + span * snapped
    out = big + ((target - lum) * edge)[..., None]
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB")


def flower_share(rgb):
    """Per texel, 0 to 1: a flower -- red over green by 25%, saturated."""
    c = rgb.astype(np.float32)
    mx = c.max(axis=2)
    sat = (mx - c.min(axis=2)) / (mx + 1)
    return (np.clip((c[..., 0] / (c[..., 1] + 1) - 1.15) / 0.2, 0, 1) * np.clip((sat - 0.25) / 0.1, 0, 1)).astype(np.float32)


def is_flowers(rgba, flat):
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    share = float((flower_share(rgba[..., :3]) > 0.5).mean())
    lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    fine = float((lum - wrap_blur(lum, 1.0)).std())
    return share >= FLOWER_SHARE and fine >= FLOWER_FINE, "flowers %.2f, fine %.3f" % (share, fine)


def is_stonewall(rgba, flat):
    """Atlantica's brown stone walls: purple-brown (red over green, blue at
    least green), rough, not flowers."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3].astype(np.float32)
    m = rgb.reshape(-1, 3).mean(axis=0)
    mx = rgb.max(axis=2)
    sat = float(((mx - rgb.min(axis=2)) / (mx + 1)).mean())
    lum = rgb @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    fine = float((lum - wrap_blur(lum, 1.0)).std())
    flowers = float((flower_share(rgba[..., :3]) > 0.5).mean())
    ok = m[0] > m[1] * 1.15 and m[2] >= m[1] and STONE_SAT[0] <= sat <= STONE_SAT[1] \
        and fine >= ROCK_FINE_LEAST and flowers < FLOWER_SHARE
    return ok, "mean %s, sat %.2f, fine %.3f, flowers %.2f" % (m.astype(int), sat, fine, flowers)


def steps(rgb):
    """The picture's mean brightness steps from texel to texel across (x)
    and down (y), wrapping round."""
    lum = rgb.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
    return float(np.abs(lum - np.roll(lum, 1, 1)).mean()), float(np.abs(lum - np.roll(lum, 1, 0)).mean())


def is_leafrock(rgba, flat):
    """Hometown's slopes: pale grey rock with moss and a few leaves, standing
    or steep, as rough one way as the other."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    rgb = rgba[..., :3].astype(np.float32)
    m = rgb.reshape(-1, 3).mean(axis=0)
    mx = rgb.max(axis=2)
    sat = float(((mx - rgb.min(axis=2)) / (mx + 1)).mean())
    gx, gy = steps(rgba[..., :3])
    even = max(gx, gy) / max(min(gx, gy), 1e-4)
    leaves = leaf_share(rgba[..., :3])
    ok = flat <= LEAFROCK_FLAT_MOST and LEAFROCK_BRIGHT[0] <= m.max() <= LEAFROCK_BRIGHT[1] and m[0] >= m[1] >= m[2] \
        and LEAFROCK_SAT[0] <= sat <= LEAFROCK_SAT[1] and even <= EVEN_MOST and leaves <= LEAFROCK_LEAVES_MOST
    return ok, "mean %s, sat %.2f, even %.2f, leaves %.2f, flat %.2f" % (m.astype(int), sat, even, leaves, flat)


def is_leaflitter(rgba, flat):
    """Hometown's leaf litter: leaves all over, not dark, as rough one way as
    the other."""
    if (rgba[..., 3] < 128).any():
        return False, "see-through"
    m = rgba[..., :3].astype(np.float32).reshape(-1, 3).mean(axis=0)
    gx, gy = steps(rgba[..., :3])
    even = max(gx, gy) / max(min(gx, gy), 1e-4)
    leaves = leaf_share(rgba[..., :3])
    ok = leaves >= LITTER_LEAVES and m.max() >= LITTER_BRIGHT and even <= EVEN_MOST
    return ok, "leaves %.2f, bright %d, even %.2f" % (leaves, m.max(), even)


def is_planks(rgba, flat):
    """Hometown's tunnel: warm wooden planks, their seams one way -- very
    dark, or coloured (saturation PLANK_SAT and red over blue PLANK_RICH: not
    the brick walls, the grey buildings), and small (PLANK_MOST_AREA: not the
    fields' rows).  A frame round a window (see-through inside) too: its
    window is kept see-through (main)."""
    rgb = rgba[..., :3]
    m = rgb.astype(np.float32).reshape(-1, 3).mean(axis=0)
    mx = rgb.max(axis=2).astype(np.float32)
    sat = float(((mx - rgb.min(axis=2)) / (mx + 1)).mean())
    gx, gy = steps(rgb)
    grain = max(gx, gy) / max(min(gx, gy), 1e-4)
    ok = AREA[0] <= PLANK_MOST_AREA and m[0] - m[2] >= PLANK_WARM and grain >= PLANK_GRAIN \
        and (m.max() <= PLANK_VERY_DARK or (sat >= PLANK_SAT and m[0] - m[2] >= PLANK_RICH and m.max() <= PLANK_DARK_MOST))
    return ok, "bright %d, warm %d, sat %.2f, grain %.2f, area %.0f" % (m.max(), m[0] - m[2], sat, grain, AREA[0])


def leaf_texels(rgb):
    """Per texel, 0 to 1: a fallen leaf's -- warm (red over green), coloured --
    read through a texel's blur (on the slopes, beside rock and moss)."""
    c = wrap_blur(rgb.astype(np.float32), 0.6)
    sat = (c.max(axis=2) - c.min(axis=2)) / (c.max(axis=2) + 1)
    return (np.clip((c[..., 0] - c[..., 1] * 1.04) / 12, 0, 1) * np.clip((sat - 0.22) / 0.1, 0, 1)).astype(np.float32)


def bone_shape(lum, side):
    """The canyons' white bones on a rock picture, sharp at side: lum (each
    texel's smallest channel: white is high in all three, tan rock is not)
    made bigger smoothly (bicubic, wrapping round), and cut at the bones'
    level -- a clean edge BONE_EDGE wide, not the game's blocks and not a
    blur.  0 to 1, and the level."""
    small = lum.shape[1]
    top = float(lum.max())
    level = max(float(np.median(lum)) + BONE_OVER, float(np.median(lum)) + BONE_UP * (top - float(np.median(lum))))
    if top < BONE_LEAST:
        return np.zeros((side, side), np.float32), level
    soft = wrap_blur(lum, 0.5)
    im = Image.fromarray(np.clip(soft, 0, 255).astype(np.uint8))
    big = np.asarray(wrapped(im, lambda i: i.resize((i.width * side // small, i.height * side // lum.shape[0]),
                                                     Image.BICUBIC)), np.float32)
    # The brightness's slope near the edge, in brightness per new pixel: the
    # edge's width in pixels from it.
    edge = BONE_EDGE * side / 1024
    gy, gx = np.gradient(big)
    slope = np.maximum(np.hypot(gx, gy), 0.5)
    return np.clip(0.5 + (big - level) / (slope * edge * 2), 0, 1).astype(np.float32), level


def wrapped(image, op):
    """op on the picture tiled 3 x 3, the middle kept: what wraps round at its edges."""
    w, h = image.size
    big = Image.new(image.mode, (w * 3, h * 3))
    for y in range(3):
        for x in range(3):
            big.paste(image, (x * w, y * h))
    out = op(big)
    W, H = out.size
    return out.crop((W // 3, H // 3, 2 * W // 3, 2 * H // 3))


def wrap_blur(a, sigma):
    """A Gaussian blur of a (H x W or H x W x C, float) that wraps round, as the
    game tiles its pictures (through the FFT)."""
    h, w = a.shape[:2]
    fy, fx = np.fft.fftfreq(h)[:, None], np.fft.fftfreq(w)[None, :]
    g = np.exp(-2 * (np.pi * sigma) ** 2 * (fx * fx + fy * fy))
    if a.ndim == 3:
        g = g[..., None]
    return np.real(np.fft.ifft2(np.fft.fft2(a, axes=(0, 1)) * g, axes=(0, 1)))


def asphalt_texels(rgb):
    """Per texel of the game's picture, 0 to 1: its asphalt -- near the
    picture's own asphalt colour (the median of its texels that asphalt_share
    is surest of), in hue and in brightness, so that leaves, their shadows,
    dirt, grass and paint on it are not.  Read through a blur of a texel's
    width (16-bit colour steps are coarse), lone texels then following their
    neighbours.  With the asphalt's colour."""
    c = wrap_blur(rgb.astype(np.float32), 0.6)
    share = asphalt_share(np.clip(c, 0, 255).astype(np.uint8))
    sure = share > 0.5
    if sure.sum() < 8:
        return np.zeros(share.shape, np.float32), None
    ref = np.median(c[sure], axis=0)
    weights = np.array([0.299, 0.587, 0.114], np.float32)
    lum = c @ weights

    def near(x, a, b):
        return np.clip((b - x) / (b - a), 0, 1)

    reflum = float(ref @ weights)
    # Hue as each channel over the brightness: a dark green is as far from a
    # dark grey as a bright green from a bright grey.
    off = np.linalg.norm(((c - lum[..., None]) / (lum[..., None] + 16) - (ref - reflum) / (reflum + 16)) * 100, axis=-1)
    hue = near(off, ASPHALT_HUE_NEAR, ASPHALT_HUE_FAR)
    m = hue * near(np.abs(lum - reflum), ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR)
    # The brightness then against the asphalt's round each texel (a road
    # darker at one side than the other); the hue against the whole's.
    spread = rgb.shape[1] / 8
    weight = wrap_blur(m, spread)
    local = wrap_blur(lum * m, spread) / np.maximum(weight, 1e-4)
    trust = np.clip(weight / 0.3, 0, 1)
    m = hue * near(np.abs(lum - (local * trust + reflum * (1 - trust))), ASPHALT_LUM_NEAR, ASPHALT_LUM_FAR)
    around = sum(np.roll(np.roll(m, dy, 0), dx, 1) for dy in (-1, 0, 1) for dx in (-1, 0, 1)) / 9
    m = np.where(around < 0.35, np.minimum(m, around), np.where(around > 0.7, np.maximum(m, around), m))
    return m.astype(np.float32), ref


def photo_tile(picture, side, span, metres):
    """The photograph laid over a picture of the road that spans span (its width
    and its height, in the world's units, metres) as it lies on a real road:
    a whole number of the photograph's tiles each way, each `metres` across,
    so the picture still tiles without a seam."""
    across = max(1, round(span[0] / metres))
    along = max(1, round(span[1] / metres))
    # Whole tiles side by side at the photograph's own size, then the lot made
    # the picture's size, wrapping round: no seam where a tile meets the next.
    # Each tile 1024 square, smaller when there are many (the lot at most
    # 6144 a side: its 3 x 3 for wrapping would not fit in memory).
    px = min(1024, 6144 // max(across, along))
    tile = picture.resize((px, px), Image.LANCZOS)
    tiled = Image.new("RGB", (px * across, px * along))
    for y in range(along):
        for x in range(across):
            tiled.paste(tile, (x * px, y * px))
    out = wrapped(tiled, lambda im: im.resize((im.width * side // tiled.width, im.height * side // tiled.height),
                                                Image.LANCZOS))
    return np.asarray(out, np.float32), (across, along)


def remake(rgba, side, layers, span, takes=(), flat=1.0):
    """The picture made again at side: for each material of layers -- (its
    colour test, its photograph, the metres of ground a tile of it covers) --
    the photograph where the game's picture is that colour, the game's own
    (made bigger) everywhere else."""
    small = Image.fromarray(rgba[..., :3])
    scale = side / small.width
    soft_base = wrapped(small, lambda im: im.resize((im.width * side // small.width, im.height * side // small.width),
                                                     Image.LANCZOS))
    if any(MATERIALS[t][4] == "clean" for t in takes):
        # Plants (flowers): the game's own leaves and petals, crisp -- no
        # photograph's grain, no other material laid on them.
        return crisp_bigger(rgba[..., :3], side, LEAF_CRISP_LEAST, rounds=0), []
    if any(MATERIALS[t][4] in ("plaster", "sharp") for t in takes):
        # A building: its windows, frames and doors, their speckle smoothed
        # away (edges kept), made bigger sharp -- not blurred.
        windows = any(MATERIALS[t][4] == "sharp" for t in takes)
        base = crisp_bigger(axis_smooth(rgba[..., :3]) if windows else rgba[..., :3], side,
                            WINDOWS_CRISP_LEAST if windows else None)
    else:
        base = soft_base
    looked = np.asarray(wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / 96))))

    def bigger(a):
        """A per-texel map of the game's picture at side, wrapping round, its
        edges a texel soft."""
        im = Image.fromarray(np.clip(a * 255, 0, 255).astype(np.uint8))
        im = wrapped(im, lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                           Image.BILINEAR).filter(ImageFilter.GaussianBlur(scale * 0.35)))
        return np.asarray(im, np.float32)[..., None] / 255
    out = np.asarray(base, np.float32)
    covered = np.zeros((side, side, 1), np.float32)
    tiles = []
    for name, share, picture, metres, kind, gain, soften in layers:
        if (name in ("dirt", "flowers") or kind in ("rock", "plaster")) and name not in takes:
            continue   # dirt and rock only on their own pictures (not leaves, not kerbs)
        if kind == "palm":
            continue   # palms: made by remake_palm, never laid on another picture
        if kind == "sharp":
            continue   # windows: their picture is the base (crisp_bigger); the game's shader makes the glass shine
        if kind == "leaves":
            continue   # leaf litter: laid last, all over (leaves_on_road)
        if kind == "planks" and name not in takes:
            continue   # the tunnel's planks: only on their own pictures
        if kind == "lawn" and any(MATERIALS[t][4] == "plaster" for t in takes) \
                and float((grass_share(rgba[..., :3]) > 0.5).mean()) < FOLIAGE_LEAST:
            continue   # a wall's greenish speckle is not leaves
        if kind == "lawn" and any(MATERIALS[t][4] == "plaster" for t in takes):
            # Leaves over a wall (Atlantica's hanging plants): the game's leaves
            # made bigger smoothly, with forest leaves' fine shade, their outline
            # the grass colour's (a wall's greenish speckle is not: the wall is
            # laid after).
            mask = np.asarray(wrapped(Image.fromarray((grass_share(np.asarray(soft_base)) * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 512))),
                              np.float32)[..., None] / 255
            mask = np.minimum(mask, 1 - covered)
            # The game's own leaves, crisp (no photograph's grain: it read as sprinkles).
            leaves = np.asarray(crisp_bigger(rgba[..., :3], side, LEAF_CRISP_LEAST, rounds=0), np.float32)
            out = out * (1 - mask) + leaves * mask
            covered += mask
            continue
        if kind == "photo" and name not in takes and any(MATERIALS[t][4] in ("rock", "plaster", "sharp", "leaves", "planks") for t in takes):
            continue   # grey rock is asphalt-coloured: no asphalt on a cliff (nor on leaves, nor on planks)
        if kind == "photo" and name not in takes and "snow" in takes and flat < FLAT_SHARE:
            continue   # a snowy cliff's grey rock: no asphalt (only the road's snow pictures have it)
        if kind == "snow" and not {"snow", "asphalt"} & set(takes):
            continue   # snow: on its own pictures and the road's snowy edges
        if kind == "photo":
            # Asphalt texel by texel of the game's own picture: under leaves,
            # paint or dirt the photograph's asphalt, not the game's.
            texels, ref = asphalt_texels(rgba[..., :3])
            if "dirt" in takes and "asphalt" not in takes:
                # On dirt's pictures only the truly grey (a road's asphalt
                # strip), never the pale dirt road it is near in colour to.
                blurred = wrap_blur(rgba[..., :3].astype(np.float32), 0.6)
                warm = blurred[..., 0] - blurred[..., 2]
                texels = texels * np.clip((DIRT_GREY_MOST + 6 - warm) / 12, 0, 1)
            if any(l[4] == "snow" for l in layers):
                # Where snow meets the road, its snow masked out first: the
                # asphalt's colour and photograph never reach the snow (a pale
                # snow picture's own greyest texels are not asphalt either).
                texels = texels * (1 - snow_share(np.clip(wrap_blur(rgba[..., :3].astype(np.float32), 0.6), 0, 255)))
            mask = bigger(texels)
            # The road's colour, from its asphalt alone (leaves' colour left
            # out), wrapping round; where there is little asphalt, its own.
            sure = texels[..., None]
            spread = small.width / 16
            weight = wrap_blur(sure, spread)
            mean = wrap_blur(rgba[..., :3].astype(np.float32) * sure, spread) / np.maximum(weight, 1e-4)
            trust = np.clip(weight / 0.25, 0, 1)
            mean = mean * trust + (ref if ref is not None else mean.mean(axis=(0, 1))) * (1 - trust)
            colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                        lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                                           Image.BICUBIC)), np.float32)
        elif kind == "rock":
            # A rock picture is rock all over but for painted marks (kept sharp,
            # as on dirt), grass-coloured trees and bushes (the grass's) and
            # near-black shadow.
            lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
            white = rgba[..., :3].min(axis=2).astype(np.float32)
            bones, bone_level = bone_shape(white, side) if name != "leafrock" \
                else (np.zeros((side, side), np.float32), 255.0)   # Hometown's pale rock has no bones
            black = np.clip((30 - rgba[..., :3].max(axis=2).astype(np.float32)) / 15, 0, 1)
            keep = np.maximum(bigger(black)[..., 0], bones)
            mask = np.asarray(wrapped(Image.fromarray(((1 - np.maximum(keep, grass_share(looked))) * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
            # Its colour: the game's, its speckle and cracks blurred away (the
            # shapes and the canyons' bands kept), wrapping round.
            # From the rock's texels alone: no pale haze where the bones were.
            rock_w = (1 - np.clip((white - bone_level + 20) / 20, 0, 1))[..., None] if float(bones.max()) > 0 \
                else np.ones(white.shape + (1,), np.float32)
            mean = wrap_blur(rgba[..., :3].astype(np.float32) * rock_w, soften) \
                / np.maximum(wrap_blur(rock_w, soften), 1e-3)
            far = wrap_blur(rock_w, soften) < 0.05
            if far.any():
                mean[far] = (rgba[..., :3].astype(np.float32) * rock_w).sum(axis=(0, 1)) / max(float(rock_w.sum()), 1)
            colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                        lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                                           Image.BICUBIC)), np.float32)
        elif kind == "snow":
            # Snow: the photograph's powder in the colour of the snow-coloured
            # texels alone (the asphalt, rock and slush beside it masked out,
            # so none of their grey reaches the snow), blurred by soften texels
            # -- the game's drifts, blue shadows and fades kept, its blocks not.
            texels = snow_share(rgba[..., :3])
            mask = np.asarray(wrapped(Image.fromarray((snow_share(looked) * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
            w = texels[..., None]
            game = rgba[..., :3].astype(np.float32)
            weight = wrap_blur(w, soften)
            mean = wrap_blur(game * w, soften) / np.maximum(weight, 1e-3)
            whole = (game * w).sum(axis=(0, 1)) / max(float(w.sum()), 1e-3)
            trust = np.clip(weight / 0.25, 0, 1)
            mean = mean * trust + whole * (1 - trust)
            colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                        lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                                           Image.BICUBIC)), np.float32)
        elif kind in ("lawn", "plaster"):
            # Grass as a photograph (its grass-coloured texels), or a building's
            # plain wall: the photograph there, in the colour of those texels
            # alone, blurred by soften texels (the game's speckle away).
            game = rgba[..., :3]
            texels = grass_share(game) if kind == "lawn" else plaster_texels(game)
            if kind == "lawn":
                mask = np.asarray(wrapped(Image.fromarray((share(looked) * 255).astype(np.uint8)),
                                          lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                                  np.float32)[..., None] / 255
            else:
                mask = bigger(texels)
            w = texels[..., None]
            lum_game = game.astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32) / 255
            ridged = kind == "plaster" and max(float(np.abs(np.diff(lum_game.mean(axis=1))).max()),
                                               float(np.abs(np.diff(lum_game.mean(axis=0))).max())) >= RIDGES_LINES
            weight = wrap_blur(w, max(soften, 0.5))
            mean = wrap_blur(game.astype(np.float32) * w, max(soften, 0.5)) / np.maximum(weight, 1e-3)
            if ridged:
                # Blurred along the ridges only (5 texels), not across them:
                # the speckle goes, the ridges' edges stay.
                axis = 1 if np.abs(np.diff(lum_game.mean(axis=1))).max() >= np.abs(np.diff(lum_game.mean(axis=0))).max() else 0
                g = game.astype(np.float32) * w
                weight = sum(np.roll(w, k, axis) for k in range(-2, 3))
                mean = sum(np.roll(g, k, axis) for k in range(-2, 3)) / np.maximum(weight, 1e-3)
            whole = (game.astype(np.float32) * w).sum(axis=(0, 1)) / max(float(w.sum()), 1e-3)
            trust = np.clip(weight / 0.25, 0, 1)
            mean = mean * trust + whole * (1 - trust)
            if kind == "plaster":
                # One colour, the wall's: its light and shade the game's, its
                # pastel speckle (pink, green, blue blots) not.
                l = mean @ np.array([0.299, 0.587, 0.114], np.float32)
                mean = whole[None, None, :] * (l / max(float(whole @ np.array([0.299, 0.587, 0.114], np.float32)), 1))[..., None]
            colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                        lambda i: i.resize((i.width * side // small.width, i.height * side // small.height),
                                                           Image.BICUBIC)), np.float32)
            if ridged:
                # The ridges crisp: the wall's light and shade made bigger sharp,
                # not smoothly.
                colour = np.asarray(sharp_bigger(np.clip(mean, 0, 255).astype(np.uint8), side, RIDGES_EDGE), np.float32)
                # A soft baked shadow in the grooves: where the wall is darker
                # than round it (two texels), darker still, at most RIDGES_SHADOW.
                l = colour @ np.array([0.299, 0.587, 0.114], np.float32)
                around = wrap_blur(l, 2 * scale)
                groove = np.clip((around - l) / (around * 0.15 + 1), 0, 1)
                colour = colour * (1 - RIDGES_SHADOW * wrap_blur(groove, scale * 0.4))[..., None]
        elif kind == "planks":
            # The tunnel's planks: the game's planks and seams kept -- its colour
            # blurred along the planks only (3 texels), made bigger sharp, a soft
            # shadow in the seams (where darker than round it, two texels).  The
            # way the wood runs is read texel by texel (along_x: 1 along x, 0
            # along y), from which way it steps more round it (1.5 texels): a
            # post or a frame across the planks runs its own way, not smeared
            # flat across.
            game = rgba[..., :3].astype(np.float32)
            lum_g = game @ np.array([0.299, 0.587, 0.114], np.float32)
            step_x = wrap_blur(np.abs(lum_g - np.roll(lum_g, 1, 1)), 1.5)
            step_y = wrap_blur(np.abs(lum_g - np.roll(lum_g, 1, 0)), 1.5)
            gx, gy = steps(rgba[..., :3])
            whole = 1.0 if gy >= gx else 0.0   # the picture's own way, where a texel's is not clear
            lean = (step_y - step_x) / (step_y + step_x + 1.0)
            sure = np.clip((step_x + step_y) / 6.0, 0, 1)
            along_x = np.clip(0.5 + 1.5 * lean, 0, 1) * sure + whole * (1 - sure)
            along_x = wrap_blur(along_x, 0.7).astype(np.float32)
            mean_x = sum(np.roll(game, k, 1) for k in range(-1, 2)) / 3
            mean_y = sum(np.roll(game, k, 0) for k in range(-1, 2)) / 3
            mean = mean_x * along_x[..., None] + mean_y * (1 - along_x[..., None])
            colour = np.asarray(sharp_bigger(np.clip(mean, 0, 255).astype(np.uint8), side, RIDGES_EDGE), np.float32)
            l = colour @ np.array([0.299, 0.587, 0.114], np.float32)
            around = wrap_blur(l, 2 * scale)
            seam = np.clip((around - l) / (around * 0.15 + 1), 0, 1)
            colour = colour * (1 - PLANK_SEAM_SHADOW * wrap_blur(seam, scale * 0.4))[..., None]
            mask = np.ones((side, side, 1), np.float32)
        elif name == "dirt":
            # A dirt picture is dirt all over (its pale and its warm texels),
            # but for painted marks -- texels well over its median brightness,
            # kept sharp as the game's -- and grass-coloured bushes (the grass's).
            lum = rgba[..., :3].astype(np.float32) @ np.array([0.299, 0.587, 0.114], np.float32)
            marks = np.clip((lum - np.median(lum) - DIRT_PAINT_OVER) / 10, 0, 1)
            white = bigger(marks)[..., 0]
            mask = np.asarray(wrapped(Image.fromarray(((1 - np.maximum(white, grass_share(looked))) * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
        else:
            mask = share(looked)
            mask = np.asarray(wrapped(Image.fromarray((mask * 255).astype(np.uint8)),
                                      lambda im: im.filter(ImageFilter.GaussianBlur(side / 128))),
                              np.float32)[..., None] / 255
        mask = np.minimum(mask, 1 - covered)   # a texel is one material at most
        if float(mask.max()) <= 0:
            continue
        real, n = photo_tile(picture, side, span, metres)
        tiles.append(n)
        if kind == "photo":
            # The photograph as it is, its mean colour made the game's, place by place.
            layer = real * (colour / real.reshape(-1, 3).mean(axis=0))
        elif kind == "snow":
            # The powder's light and shade (its brightness over the photograph's
            # mean, times gain) on the snow's colour: the same photograph at the
            # same size on every snow picture, so neighbours read as one field.
            l = real @ np.array([0.299, 0.587, 0.114], np.float32)
            layer = colour * np.clip(1 + gain * (l / l.mean() - 1), 0.6, 1.4)[..., None]
        elif kind in ("lawn", "plaster"):
            # The photograph's fine shade only (blades, the plaster's grain):
            # each texel over the photograph blurred by side/FINE_REACH.
            if kind == "plaster":
                l = real @ np.array([0.299, 0.587, 0.114], np.float32)
                ratio = (l / (wrap_blur(l, side / (2 * FINE_REACH)) + 1))[..., None]
            else:
                ratio = real / (wrap_blur(real, side / FINE_REACH) + 1)
            layer = colour * np.clip(1 + gain * (ratio - 1), 0.15, 2.5)
        elif kind == "planks":
            # The wood's grain: the photograph's brightness over its mean along
            # the planks (each row's, or column's) -- its own seams and planks'
            # shades gone, the grain and knots kept -- times gain; along x and,
            # turned, along y, each where the wood runs that way (along_x).
            f = np.fft.fftfreq(side)
            g = np.exp(-2 * (np.pi * side / PLANK_JOINT) ** 2 * f * f)

            def grain(photo_real, axis):
                l = photo_real @ np.array([0.299, 0.587, 0.114], np.float32)
                ratio = l / (l.mean(axis=axis, keepdims=True) + 1)
                # Smoothed along the planks (side/PLANK_JOINT wide): the grain's long
                # streaks kept, the photograph's planks' ends (short that way) gone.
                return np.real(np.fft.ifft(np.fft.fft(ratio, axis=axis)
                                           * (g[None, :] if axis == 1 else g[:, None]), axis=axis))
            turned, _ = photo_tile(picture.rotate(90, expand=True), side, span, metres)
            way = bigger(along_x)[..., 0]
            ratio = grain(real, 1) * way + grain(turned, 0) * (1 - way)
            layer = colour * np.clip(1 + gain * (ratio - 1), *PLANK_GRAIN_MOST)[..., None]
        elif kind == "rock":
            # The photograph's rock -- its cracks, faces and grain, its light and
            # shade times gain -- in the game's colour, place by place.
            ratio = real / real.reshape(-1, 3).mean(axis=0)
            if name in ROCK_LUM_ONLY:
                ratio = (ratio @ np.array([0.299, 0.587, 0.114], np.float32))[..., None]
            layer = colour * np.clip(1 + gain * (ratio - 1), 0.15, 2.5)
            if float(bones.max()) > 0:
                # The bones, sharp: the rock darker round them (where they lie
                # on it), then the bones in their own colour with a little of
                # the photograph's shade.
                near_bone = np.asarray(wrapped(Image.fromarray((bones * 255).astype(np.uint8)),
                                               lambda im: im.filter(ImageFilter.GaussianBlur(side / 256))),
                                       np.float32) / 255
                ring = np.clip(near_bone * 2, 0, 1) * (1 - bones)
                layer = layer * (1 - BONE_SHADOW * ring[..., None])
                lum_real = real @ np.array([0.299, 0.587, 0.114], np.float32)
                shade = 1 + BONE_SHADE * (lum_real / lum_real.mean() - 1)
                bright = white >= bone_level
                tint = np.percentile(rgba[..., :3][bright].astype(np.float32), 75, axis=0)
                bone_layer = tint[None, None, :] * shade[..., None]
                out = out * (1 - bones[..., None]) + bone_layer * bones[..., None]
                covered = np.maximum(covered, bones[..., None])
        else:
            # The game's own clumps and colours (only its blocky texels blurred
            # away), with the photograph's fine light and shade -- blades, leaves
            # -- over them: it still looks like the game's grass, only sharp.
            # A darker field (Hometown's) keeps its rows as grass keeps its clumps.
            keep = soften if name != "dirt" or rgba[..., :3].reshape(-1, 3).mean(axis=0).max() >= DIRT_BRIGHT \
                else MATERIALS["grass"][6]
            near = np.asarray(wrapped(base, lambda im: im.filter(ImageFilter.GaussianBlur(side / small.width * keep))),
                              np.float32)
            lum = real @ np.array([0.299, 0.587, 0.114], np.float32)
            lit = np.asarray(wrapped(Image.fromarray(np.clip(lum, 0, 255).astype(np.uint8)),
                                     lambda im: im.filter(ImageFilter.GaussianBlur(side / DETAIL_REACH[name]))),
                              np.float32)
            fine = np.clip(1 + gain * (lum / (lit + 4) - 1), 0.2, 2.2)[..., None]
            layer = near * fine
        out = out * (1 - mask) + layer * mask
        covered += mask
    if "asphalt" in takes and TRACK[0] in LEAF_TRACKS and leaf_share(rgba[..., :3]) >= LEAVES_LEAST:
        out = leaves_on_road(out, rgba, side, span, bigger)
    if "leafrock" in takes:
        out = leaves_on_road(out, rgba, side, span, bigger, leaf_texels(rgba[..., :3]))   # the leaves on the slopes
    if "leaflitter" in takes:
        out = leaves_on_road(out, rgba, side, span, bigger, np.ones(rgba.shape[:2], np.float32))   # leaves all over
    return Image.fromarray(np.clip(out, 0, 255).astype(np.uint8), "RGB"), tiles


def leaves_on_road(out, rgba, side, span, bigger, texels=None):
    """Fallen leaves on the road (Hometown's road edges and its scattered
    leaves): where the game's picture is not asphalt (asphalt_texels) and not
    paint, a photograph of fallen leaves (LEAF_PHOTO), at LEAF_METRES a tile
    in whole tiles as the asphalt is -- so the pictures side by side along an
    edge, and each picture repeated, meet without a seam.  Their colour the
    game's leaves' there, place by place; their outline the game's (made
    bigger smoothly) shaped by the photograph's own leaves, so the edge is
    leaves, not a blur; a soft shadow on the asphalt beside them.  texels,
    when given, are where the leaves lie (0 to 1 a texel) instead."""
    if LEAF_PHOTO not in PHOTOS_LOADED:
        PHOTOS_LOADED[LEAF_PHOTO] = photo(LEAF_PHOTO)
    real, _ = photo_tile(PHOTOS_LOADED[LEAF_PHOTO], side, span, LEAF_METRES)
    game = rgba[..., :3].astype(np.float32)
    blurred = wrap_blur(game, 0.6)
    sat = (blurred.max(axis=2) - blurred.min(axis=2)) / (blurred.max(axis=2) + 1)
    if texels is None:
        texels = road_leaf_texels(rgba)
    if float(texels.max()) <= 0:
        return out
    weights = np.array([0.299, 0.587, 0.114], np.float32)
    # The outline: the game's leaves made bigger smoothly, pushed in and out by
    # the photograph's leaves (their brightness against round them), then made
    # sharp.
    soft = bigger(texels)[..., 0]
    lum = real @ weights
    detail = lum - wrap_blur(lum, side / 128)
    detail = detail / (float(detail.std()) + 1e-3)
    shape = np.clip((soft - 0.5) * 2.0 + 0.5 + LEAF_SHAPE * detail, 0, 1)
    mask = np.clip((shape - 0.4) / 0.2, 0, 1)
    mask = mask * mask * (3 - 2 * mask)
    # The colour: the game's leaf texels' (paint and asphalt left out), a
    # texel and a half wide, wrapping round; the photograph's light and shade
    # on it, with a little of its own hue.
    r, g, b = blurred[..., 0], blurred[..., 1], blurred[..., 2]
    warm = np.clip((r - g * 1.04) / 12, 0, 1) * np.clip((sat - 0.15) / 0.1, 0, 1)
    w = (texels * np.maximum(warm, 0.05))[..., None]
    weight = wrap_blur(w, 1.5)
    mean = wrap_blur(game * w, 1.5) / np.maximum(weight, 1e-3)
    whole = (game * w).sum(axis=(0, 1)) / max(float(w.sum()), 1e-3)
    trust = np.clip(weight / 0.15, 0, 1)
    mean = mean * trust + whole * (1 - trust)
    colour = np.asarray(wrapped(Image.fromarray(np.clip(mean, 0, 255).astype(np.uint8)),
                                lambda i: i.resize((i.width * side // rgba.shape[1], i.height * side // rgba.shape[0]),
                                                   Image.BICUBIC)), np.float32)
    ratio_lum = (lum / max(float(lum.mean()), 1))[..., None]
    ratio_rgb = real / np.maximum(real.reshape(-1, 3).mean(axis=0), 1)
    layer = colour * np.clip(ratio_lum * (1 - LEAF_HUE) + ratio_rgb * LEAF_HUE, 0.15, 2.5)
    # A soft shadow round the leaves, on the asphalt only.
    near = wrap_blur(mask, side / 300)
    out = out * (1 - LEAF_SHADOW * np.clip(near - mask, 0, 1) * 2)[..., None].clip(1 - LEAF_SHADOW, 1)
    m = mask[..., None]
    return out * (1 - m) + layer * m


def road_leaf_texels(rgba):
    """Per texel, 0 to 1: the leaves on a picture of the road -- not its
    asphalt (asphalt_texels) and not paint (pale and grey)."""
    road, _ = asphalt_texels(rgba[..., :3])
    blurred = wrap_blur(rgba[..., :3].astype(np.float32), 0.6)
    sat = (blurred.max(axis=2) - blurred.min(axis=2)) / (blurred.max(axis=2) + 1)
    paint = np.clip((blurred.min(axis=2) - 125) / 25, 0, 1) * np.clip((0.25 - sat) / 0.1, 0, 1)
    return np.clip(1 - road - paint, 0, 1).astype(np.float32)


def photo(name):
    shipped = ASSETS / (name + "_diff_2k.jpg")
    if shipped.exists():
        return Image.open(shipped).convert("RGB")
    PHOTOS.mkdir(parents=True, exist_ok=True)
    path = PHOTOS / (name + "_diff_2k.jpg")
    if not path.exists():
        url = PHOTO_URL.format(name)
        print("downloading", url)
        with urllib.request.urlopen(url, timeout=120) as r:
            path.write_bytes(r.read())
    return Image.open(path).convert("RGB")


def track_files(number):
    folder = TRACKS / ("trk%03d" % number)
    frd = folder / ("tr%02x.frd" % number)
    qfs = [folder / ("tr%02x%d.qfs" % (number, k)) for k in (0, 1)]
    return frd, [q for q in qfs if q.exists()]


MATERIALS = {
    # name: (its colour test, its picture test, Poly Haven's photograph, metres of ground
    # a tile covers, "photo" to lay the photograph recoloured or "detail" to keep the
    # game's picture and add the photograph's fine shade, how strongly that shade shows,
    # and for "detail" how much of the game's picture is blurred away, in its texels:
    # grass keeps its clumps, dirt's texels are only speckle)
    "asphalt": (asphalt_share, lambda rgba, flat: is_asphalt(rgba) if flat >= FLAT_SHARE else (False, "not flat"),
                "asphalt_pit_lane", 2.5, "photo", 1.0, 0.0),
    "dirt": (dirt_share, is_dirt, "dry_ground_rocks", 3.0, "detail", 1.5, 1.2),
    "grass": (grass_share, is_grass, "leafy_grass", 1.5, "detail", 1.8, 0.6),
    # rock: "rock" to lay the photograph in the game's colour blurred (ROCK_SOFTEN);
    # each only on its own tracks (ROCK_TRACKS)
    "rock": (None, rock_test("rock"), "rock_06", 5.0, "rock", 1.0, ROCK_SOFTEN),
    "greyrock": (None, rock_test("greyrock"), "rock_boulder_dry", 5.0, "rock", 1.6, ROCK_SOFTEN),
    "mossrock": (None, rock_test("mossrock"), "rock_boulder_dry", 5.0, "rock", 1.4, 0.7),
    # plaster: "plaster" to lay the photograph on a building's plain wall, in its colour
    "plaster": (None, is_plaster, "white_plaster_02", 6.0, "plaster", 1.0, 1.5),
    # windows: "sharp" -- the game's, speckle smoothed away, made bigger sharp (no photograph)
    "windows": (None, is_windows, None, 1.0, "sharp", 0.0, 0.0),
    # flowers: the game's flowers, with forest leaves' fine shade (no CC0 photograph of a flower bed)
    "flowers": (flower_share, is_flowers, None, 1.0, "clean", 0.0, 0.0),
    # stonewall: a photograph of irregular stones and mortar in the game's colour, as rock
    "stonewall": (None, is_stonewall, "stone_wall", 9.0, "rock", 1.6, 3.0),
    # palms: their own remake (remake_palm), the see-through kept
    "palms": (None, is_palm, None, 1.0, "palm", 0.0, 0.0),
    # foliage: hedges, made as the palms are (their leaves crisp), never a lawn
    "foliage": (None, is_foliage, None, 1.0, "palm", 0.0, 0.0),
    # snow: Poly Haven's snow_02 (smooth powder; its footprints' marks smoothed away, clean_snow), 3 m a
    # tile, its shade times 2.0, on the game's snow colour blurred by 0.8 texels (Country Woods, The Summit)
    "snow": (snow_share, is_snow, "snow_02", 3.0, "snow", 2.0, 0.8),
    # palmtree: palm trees' sprites drawn again from a CC0 model rendered in Blender (remake_palm_tree)
    "palmtree": (None, is_palm_tree, None, 1.0, "palm", 0.0, 0.0),
    # Hometown's slopes: rock as mossrock (its light and shade only), 4 m a tile, the leaves on them laid after
    "leafrock": (None, is_leafrock, "rock_boulder_dry", 4.0, "rock", 1.4, 0.7),
    # Hometown's leaf litter: forest_leaves_03 all over (leaves_on_road)
    "leaflitter": (None, is_leaflitter, None, 1.0, "leaves", 0.0, 0.0),
    # Hometown's tunnel: the game's planks, sharp, with wood_planks' grain (2 m a tile, along the planks)
    "planks": (None, is_planks, "wood_planks", 2.0, "planks", 2.0, 0.0),
}



PHOTOS_LOADED = {}


def layers_for(number):
    """Every material's layer for a track's pictures: as MATERIALS, but the
    grass a photograph in the game's colour ("lawn") on GRASS_PHOTO's tracks."""
    layers = []
    for m in sorted(MATERIALS):
        entry = MATERIALS[m]
        if m == "grass" and number in GRASS_PHOTO:
            name, metres, soften = GRASS_PHOTO[number]
            entry = (grass_share, is_grass, name, metres, "lawn", LAWN_GAIN, soften)
        if entry[4] == "snow" and number not in ROCK_TRACKS["snow"]:
            continue   # snow only on its own tracks (white walls and paint elsewhere are not snow)
        if entry[2] is not None and entry[2] not in PHOTOS_LOADED:
            PHOTOS_LOADED[entry[2]] = clean_snow(photo(entry[2])) if entry[4] == "snow" else photo(entry[2])
        layers.append((m, entry[0], PHOTOS_LOADED.get(entry[2])) + entry[3:])
    return layers



GROUND_BANDS = 8             # ground.txt: a picture's leaves in this many bands across it (its x, the polygon's first edge)
GROUND_LEAST = 0.05          # ground.txt: a picture listed with this share of leaves or more


def leaf_columns(rgba, takes):
    """Per column of a picture (its x), 0 to 1: the share of it that is fallen
    leaves -- on the road, what is not asphalt and not paint; on the slopes
    and the road's leafy edges, the leaf-coloured texels; leaf litter, all."""
    if "leaflitter" in takes:
        return np.ones(rgba.shape[1], np.float32)
    texels = road_leaf_texels(rgba) if "asphalt" in takes else leaf_texels(rgba[..., :3])
    return texels.mean(axis=0)


def ground_lines(number):
    """ground.txt's lines for a track: each picture of its road and slopes
    with leaves (its qfs index, then the leaves' share in GROUND_BANDS bands
    across it), and each lane polygon lying on LANE_UNDER_LEAVES of leaves or
    more (its block, its place in the block's chunk 6, its texture block)."""
    frd, qfss = track_files(number)
    if not frd.exists() or not qfss:
        return [], set()
    TRACK[0] = number
    road = road_pictures(frd.read_bytes())
    data, recs = fsh(qfss[0].read_bytes())
    columns = {}
    names = set()   # the road's pictures with leaves, by the pack's names (leaves.txt)
    for q, (area, flat, span) in sorted(road.items()):
        if q >= len(recs):
            continue
        name, code, w, h, off = recs[q]
        if code != 0x7e or w != h or w < 16:
            continue
        rgba = decode1555(data, off, w, h)
        if (rgba[..., 3] < 128).any() or is_planks(rgba, flat)[0]:
            continue
        takes = []
        if area >= LEAST_AREA and flat >= FLAT_SHARE and is_asphalt(rgba)[0]:
            takes.append("asphalt")
        elif area >= ROCK_LEAST_AREA and is_leaflitter(rgba, flat)[0]:
            takes.append("leaflitter")
        elif area >= ROCK_LEAST_AREA and is_leafrock(rgba, flat)[0]:
            takes.append("leafrock")
        elif area >= DIRT_LEAST_AREA and is_dirt(rgba, flat)[0] and float((asphalt_texels(rgba[..., :3])[0] > 0.5).mean()) >= 0.05:
            takes.append("dirt")   # a dirt path or verge beside the road (its leaves at its edge)
        else:
            continue
        col = leaf_columns(rgba, takes)
        if float(col.mean()) >= GROUND_LEAST:
            columns[q] = col
            if "asphalt" in takes:
                names.add("%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2])))
    lines = ["track %d" % number]
    for q, col in sorted(columns.items()):
        bands = col.reshape(GROUND_BANDS, -1).mean(axis=1)
        lines.append("picture %d %s" % (q, " ".join("%.2f" % b for b in bands)))
    print("trk%03d: %d pictures with leaves, %d of the road's" % (number, len(columns), len(names)))
    return lines, names


def write_ground(numbers, out=PACK):
    """assets/leaves/ground.txt, for the game (native_particles.cpp): the
    leaves on the road for the cars to throw up; and the pack's leaves.txt,
    the road's pictures with leaves (the renderer draws the lines under
    them, thrashrenderer.cpp)."""
    lines = ["# Made by python3 tools/texture_pack.py ground: the fallen leaves on the tracks' road (see its docstring).",
             "# track N; picture <qfs index> <leaves' share in %d bands across it>" % GROUND_BANDS]
    names = set()
    for number in numbers:
        more, found = ground_lines(number)
        lines += more
        names |= found
    GROUND_TXT.write_text("\n".join(lines) + "\n")
    print("written", GROUND_TXT)
    out.mkdir(parents=True, exist_ok=True)
    listed = out / "leaves.txt"
    before = set(listed.read_text().split()) if listed.exists() else set()
    listed.write_text("".join(n + "\n" for n in sorted(before | names)))
    print("%d in %s" % (len(before | names), listed))


def main():
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("what", choices=["all", "list", "ground"] + sorted(MATERIALS),
                        help="all the materials, one of them, or list what each would take")
    parser.add_argument("--tracks", default=",".join(str(k) for k in range(GAME_TRACKS)),
                        help="the game's tracks by number, 0 to 8 (default all)")
    parser.add_argument("--side", type=int, default=1024, help="the new pictures' side, a power of two (1024)")
    parser.add_argument("--out", default=str(PACK), help="the pack's folder (gamedata/texturepack)")
    args = parser.parse_args()
    if args.side & (args.side - 1) or not 16 <= args.side <= 4096:
        sys.exit("--side is a power of two, 16 to 4096")
    out = Path(args.out)
    if args.what == "ground":
        given = [int(t) for t in args.tracks.split(",")]
        write_ground([t for t in given if t in LEAF_TRACKS], out)
        return
    names = sorted(MATERIALS) if args.what in ("all", "list") else [args.what]
    # Every material's layer goes on every picture made (the road's grass edges
    # too); which a picture was taken for decides the rest (remake).
    layers = []
    written = 0
    made = set()
    glass_files = set()
    for number in (int(t) for t in args.tracks.split(",")):
        TRACK[0] = number
        frd, qfss = track_files(number)
        if not frd.exists() or not qfss:
            print("trk%03d: no road or pictures, left out" % number)
            continue
        road = road_pictures(frd.read_bytes())
        # Windows further off (buildings not on the road's polygons): every
        # other picture of the track, for the glass test only.
        offroad = set()
        if number in ROCK_TRACKS["windows"] and ({"windows", "palms", "palmtree"} & set(names)):
            count = len(fsh(qfss[0].read_bytes())[1])
            offroad = {q for q in range(count) if q not in road}
            road = dict(road)
            road.update({q: (ROCK_LEAST_AREA, 0.0, (6.0, 6.0)) for q in offroad})
        layers = [] if args.what == "list" else layers_for(number)
        chosen = {m: set() for m in names}
        for qfs in qfss:
            data, recs = fsh(qfs.read_bytes())
            for q, (area, flat, span) in sorted(road.items()):
                if q >= len(recs) or area < min(LEAST_AREA, GRASS_LEAST_AREA, DIRT_LEAST_AREA, ROCK_LEAST_AREA, PLANK_LEAST_AREA, GREYROCK_LEAST_AREA):
                    continue
                name, code, w, h, off = recs[q]
                if code != 0x7e or w != h or w < 16:
                    continue
                rgba = decode1555(data, off, w, h)
                file = "%d_%08x.png" % (w, fnv(data[off + 16:off + 16 + w * h * 2]))
                takes = []
                for m in ([m for m in ("windows", "palms", "palmtree") if m in names] if q in offroad else names):
                    if m in ("palms", "foliage", "palmtree") and number not in ROCK_TRACKS[m]:
                        continue
                    if m == "grass" and "foliage" in takes:
                        continue
                    least = {"asphalt": LEAST_AREA, "dirt": DIRT_LEAST_AREA, "rock": ROCK_LEAST_AREA,
                             "greyrock": GREYROCK_LEAST_AREA, "mossrock": ROCK_LEAST_AREA,
                             "plaster": ROCK_LEAST_AREA, "windows": ROCK_LEAST_AREA, "flowers": ROCK_LEAST_AREA,
                             "stonewall": ROCK_LEAST_AREA, "snow": SNOW_LEAST_AREA, "leafrock": ROCK_LEAST_AREA,
                             "leaflitter": ROCK_LEAST_AREA, "planks": PLANK_LEAST_AREA, "palms": 0.0, "foliage": 0.0, "palmtree": 0.0}.get(m, GRASS_LEAST_AREA)
                    if number not in ROCK_TRACKS.get(m, {number}):
                        continue
                    AREA[0] = area
                    ok, why = MATERIALS[m][1](rgba, flat) if area >= least else (False, "too little")
                    if q in offroad:
                        ok, why = {"windows": is_glass, "palms": is_palm, "palmtree": is_palm_tree}[m](rgba, flat)
                    if ok and m in ("windows", "stonewall", "leafrock", "leaflitter", "planks") and takes:
                        ok, why = False, "%s first" % takes[0]
                    if ok and m == "dirt" and ("asphalt" in takes or "asphalt" not in names and area >= LEAST_AREA
                                               and flat >= FLAT_SHARE and is_asphalt(rgba)[0]):
                        ok, why = False, "asphalt first"
                    if qfs == qfss[0] and (ok or args.what == "list"):
                        print("trk%03d %s #%d %dx%d: %s -- %s" % (number, qfs.name, q, w, h, why, m if ok else "not " + m))
                    if ok:
                        takes.append(m)
                        chosen[m].add(file)
                        if m == "windows":
                            glass_files.add(file)
                if not takes or args.what == "list" or file in made:
                    continue
                made.add(file)
                out.mkdir(parents=True, exist_ok=True)
                if "palmtree" in takes:
                    image = remake_palm_tree(rgba, args.side)
                elif "palms" in takes or "foliage" in takes:
                    image = remake_palm(rgba, args.side, span)
                else:
                    image, tiles = remake(rgba, args.side, layers, span, takes, flat)
                    if "snow" in takes:
                        image = unwrapped_edges(image, rgba)
                    if "planks" in takes and (rgba[..., 3] < 128).any():
                        # A frame round a window: the window kept see-through, its edge sharp.
                        cut = Image.fromarray(rgba[..., 3]).resize((args.side, args.side), Image.NEAREST)
                        image = image.convert("RGBA")
                        image.putalpha(cut)
                image.save(out / file)
                written += 1
        print("trk%03d: %s" % (number, ", ".join("%d %s" % (len(chosen[m]), m) for m in names)))
    if args.what != "list":
        print("%d written to %s" % (written, out))
    leafy = [int(t) for t in args.tracks.split(",") if int(t) in LEAF_TRACKS]
    if args.what in ("all", "asphalt") and leafy:
        write_ground(leafy, out)   # the leaves' lists, for the game
    # glass.txt: the windows' pictures, whose blue panes the game makes shine
    # by the angle they are seen at (thrashrenderer.cpp, u_glass); added to
    # what is there (the pack is made a track or two at a time).
    if args.what != "list" and glass_files:
        listed = out / "glass.txt"
        names_now = set(listed.read_text().split()) if listed.exists() else set()
        listed.write_text("".join(n + "\n" for n in sorted(names_now | glass_files)))
        print("%d in %s" % (len(names_now | glass_files), listed))


if __name__ == "__main__":
    main()
