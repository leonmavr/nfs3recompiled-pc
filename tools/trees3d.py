"""The port's 3D trees: which of the game's flat trees, grown how (assets/trees/).

Read by tools/make_tree_pictures.py (each tree's picture: its leaves or needles
and bark, in the game's tree's own colours) and tools/make_tree3d.py (its mesh,
grown in Blender by Sapling Tree Gen).  Each entry:

  track, picture     the game's flat tree: trkNNN's trNN0.qfs, the picture's number
  preset, changes    Sapling's species preset and what is changed of it: kept low
                     (three levels of branches at most, few leaf cards a twig,
                     each card a whole cluster of leaves; the branches decimated
                     by tools/make_tree3d.py) -- 2 000 to 5 000 triangles, where
                     the preset grows hundreds of thousands
  foliage            "leaves" (broadleaf clusters) or "needles" (conifer sprays)
  height, reach      metres: the cards' median on the track, for the shape's own
                     proportions (the game's card decides the size it is drawn at)
"""

# Changes kept to every broadleaf and every conifer, over the preset's own.
BROADLEAF = dict(levels=3, branches=(0, 16, 8, 0), leaves=9, ratio=0.028, curveRes=(4, 3, 2, 1),
                 bevelRes=0, resU=1, makeMesh=False, showLeaves=True, leafShape="rect", leafScaleX=1.0)
CONIFER = dict(levels=3, branches=(0, 42, 6, 0), leaves=11, ratio=0.02, curveRes=(6, 2, 1, 1),
               bevelRes=0, resU=1, makeMesh=False, showLeaves=True, leafShape="rect", leafScaleX=1.0)
PALM = dict(levels=2, branches=(0, 18, 0, 0), leaves=14, curveRes=(8, 6, 1, 1),
            bevelRes=0, resU=1, makeMesh=False, showLeaves=True, leafShape="rect", leafScaleX=0.55)
FAN_PALM = dict(levels=2, branches=(0, 22, 0, 0), leaves=10, curveRes=(4, 5, 1, 1),
                bevelRes=0, resU=1, makeMesh=False, showLeaves=True, leafShape="rect", leafScaleX=0.75)
LEAF_CARD = 0.16     # of the tree's height: a leaf cluster's card (fewer, bigger: the crown as full)
NEEDLE_CARD = 0.13   # and a conifer's spray of needles
PALM_CARD = 0.14     # and a palm's frond leaflet spray

# Whole-card / crossed-card trees whose trunk is at the picture's middle (s=128).
CENTRED = {
    (1, 185), (1, 191),
    (2, 159), (2, 65), (2, 66),
    (5, 219),
    (6, 73), (6, 63), (6, 64), (6, 69),
    (12, 19),
}

# Secondary card textures that share a primary tree's mesh and picture (so multi-texture
# 3-card objects merge into one 3D object in modelfin::Trees).
ALIASES = {
    (1, 187): (1, 186),   # Redrock Ridge's saguaro arm card
    (5, 221): (5, 220),   # Lost Canyons' saguaro arm card
}

TREES = [
    # Hometown
    (0, 165, "cambridge_oak", {}, "leaves", 12.0, 5.6, "Hometown's orange autumn tree"),
    (0, 167, "cambridge_oak", {"seed": 7}, "leaves", 14.0, 5.9, "Hometown's yellow-green tree"),
    (0, 164, "cambridge_oak", {"seed": 3}, "leaves", 13.0, 5.5, "Hometown's red autumn tree"),
    (0, 160, "cambridge_oak", {"seed": 9}, "leaves", 15.0, 5.6, "Hometown's brown-green tree"),
    (0, 161, "coast_live_oak", {}, "leaves", 12.7, 6.0, "Hometown's tall bush"),
    (0, 162, "balsam_fir", {}, "needles", 15.0, 4.8, "Hometown's pine"),
    # Redrock Ridge
    (1, 188, "coast_live_oak", {"seed": 2}, "leaves", 7.0, 3.0, "Redrock Ridge's small desert tree"),
    (1, 189, "coast_live_oak", {"seed": 4}, "leaves", 8.5, 3.9, "Redrock Ridge's desert tree"),
    (1, 190, "coast_live_oak", {"seed": 6}, "leaves", 13.0, 6.0, "Redrock Ridge's big desert tree"),
    (1, 184, "coyote_brush", {"trunks": 3, "branches": (0, 6, 3, 0), "leaves": 6, "segSplits": (0, 0, 0, 0), "baseSize": 0.05, "seed": 15}, "leaves", 1.8, 2.4, "Redrock Ridge's desert bush"),
    (1, 185, "california_sagebrush", {"trunks": 3, "branches": (0, 6, 3, 0), "leaves": 6, "segSplits": (0, 0, 0, 0), "baseSize": 0.02, "seed": 16}, "leaves", 2.0, 1.6, "Redrock Ridge's sagebrush"),
    (1, 186, "saguaro", {"seed": 186}, "cactus", 6.0, 1.0, "Redrock Ridge's saguaro cactus"),
    (1, 191, "coyote_brush", {"trunks": 3, "branches": (0, 5, 3, 0), "leaves": 6, "segSplits": (0, 0, 0, 0), "baseSize": 0.05, "seed": 17}, "leaves", 1.3, 0.8, "Redrock Ridge's small shrub"),
    # Atlantica
    (2, 158, "palm", {"curve": (6.0, 45.0, 0.0, 0.0), "curveV": (4.0, 15.0, 0.0, 0.0), "seed": 1}, "palm", 20.3, 3.7, "Atlantica's straight palm"),
    (2, 159, "palm", {"curve": (28.0, 48.0, 0.0, 0.0), "curveBack": (-12.0, 0.0, 0.0, 0.0), "seed": 3}, "palm", 17.8, 3.6, "Atlantica's bent palm"),
    (2, 65, "coast_live_oak", {"baseSize": 0.05, "seed": 11}, "flowers", 3.1, 2.0, "Atlantica's flowering bush"),
    (2, 66, "coast_live_oak", {"baseSize": 0.05, "seed": 12}, "leaves", 3.1, 2.0, "Atlantica's tropical bush"),
    # Rocky Pass
    (3, 151, "balsam_fir", {"seed": 1}, "needles", 25.4, 4.8, "Rocky Pass's pine"),
    (3, 152, "balsam_fir", {"seed": 2}, "needles", 25.4, 4.7, "Rocky Pass's dark pine"),
    (3, 155, "balsam_fir", {"seed": 3}, "needles", 18.2, 3.0, "Rocky Pass's thin pine"),
    (3, 191, "balsam_fir", {"seed": 4}, "needles", 9.1, 2.3, "Rocky Pass's small pine"),
    (3, 107, "coast_live_oak", {"seed": 5}, "leaves", 2.6, 1.6, "Rocky Pass's bush"),
    # Country Woods
    (4, 142, "balsam_fir", {"seed": 5}, "needles", 13.1, 5.6, "Country Woods' snowy pine"),
    (4, 143, "balsam_fir", {"seed": 6}, "needles", 18.0, 4.7, "Country Woods' pine"),
    (4, 145, "silver_birch", {}, "leaves", 18.0, 6.3, "Country Woods' frosted tree"),
    # Lost Canyons
    (5, 222, "coast_live_oak", {"seed": 2}, "leaves", 6.8, 3.0, "Lost Canyons' small desert tree"),
    (5, 223, "coast_live_oak", {"seed": 4}, "leaves", 6.8, 3.5, "Lost Canyons' desert tree"),
    (5, 224, "coast_live_oak", {"seed": 6}, "leaves", 11.9, 6.0, "Lost Canyons' big desert tree"),
    (5, 219, "california_sagebrush", {"trunks": 3, "branches": (0, 6, 3, 0), "leaves": 6, "segSplits": (0, 0, 0, 0), "baseSize": 0.02, "seed": 18}, "leaves", 2.7, 1.9, "Lost Canyons' sagebrush"),
    (5, 220, "saguaro", {"seed": 220}, "cactus", 6.7, 1.3, "Lost Canyons' saguaro cactus"),
    # Aquatica
    (6, 72, "palm", {"curve": (6.0, 45.0, 0.0, 0.0), "curveV": (4.0, 15.0, 0.0, 0.0), "seed": 2}, "palm", 20.3, 3.7, "Aquatica's straight palm"),
    (6, 73, "palm", {"curve": (28.0, 48.0, 0.0, 0.0), "curveBack": (-12.0, 0.0, 0.0, 0.0), "seed": 5}, "palm", 17.8, 3.6, "Aquatica's bent palm"),
    (6, 63, "coast_live_oak", {"baseSize": 0.05, "seed": 13}, "flowers", 3.1, 2.0, "Aquatica's flowering bush"),
    (6, 64, "coast_live_oak", {"baseSize": 0.05, "seed": 14}, "leaves", 3.1, 2.0, "Aquatica's tropical bush"),
    (6, 69, "fan_palm", {"baseSize": 0.05, "seed": 6}, "fan_palm", 6.2, 3.3, "Aquatica's fan-palm bush"),
    # The Summit
    (7, 53, "balsam_fir", {"seed": 7}, "needles", 25.4, 5.1, "The Summit's snowy pine"),
    (7, 54, "balsam_fir", {"seed": 8}, "needles", 25.4, 4.7, "The Summit's pine"),
    (7, 127, "coast_live_oak", {"baseSize": 0.05, "leaves": 5, "seed": 19}, "leaves", 4.4, 3.1, "The Summit's winter bush"),
    (7, 161, "balsam_fir", {"seed": 11}, "needles", 47.9, 10.1, "The Summit's giant snowy pine"),
    (7, 162, "douglas_fir", {"seed": 12}, "needles", 44.4, 9.5, "The Summit's snowy alpine pine"),
    (7, 163, "silver_birch", {"leaves": 4, "ratio": 0.032, "seed": 13}, "leaves", 8.6, 2.4, "The Summit's bare winter tree"),
    (7, 167, "balsam_fir", {"seed": 14}, "needles", 18.2, 2.2, "The Summit's thin snowy pine"),
    # Empire City
    (8, 174, "cambridge_oak", {"seed": 20}, "leaves", 16.5, 4.4, "Empire City's city tree"),
    (8, 176, "weeping_willow", {"seed": 21}, "leaves", 40.0, 18.7, "Empire City's tall park tree"),
    # Alpine Circuit
    (12, 19, "balsam_fir", {"seed": 22}, "needles", 9.2, 4.6, "Alpine Circuit's pine"),
]

# Each tree's picture (512 x 512): three cluster cards and bark.
SIDE = 512
RECTS = {
    "card0": (0, 0, 256, 256),
    "card1": (256, 0, 512, 256),
    "card2": (0, 256, 256, 512),
    "bark": (256, 256, 384, 512),
}
MARGIN = 4


def name_of(track, picture):
    return "trk%03d_%d" % (track, picture)
