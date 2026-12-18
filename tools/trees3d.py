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
LEAF_CARD = 0.16     # of the tree's height: a leaf cluster's card (fewer, bigger: the crown as full)
NEEDLE_CARD = 0.13   # and a conifer's spray of needles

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
    # The Summit
    (7, 53, "balsam_fir", {"seed": 7}, "needles", 25.4, 5.1, "The Summit's snowy pine"),
    (7, 54, "balsam_fir", {"seed": 8}, "needles", 25.4, 4.7, "The Summit's pine"),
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
