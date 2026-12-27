"""The port's changes to the race's effects, at the top of their generated functions; never patch input EXEs.

src/nfs3hp/native_effects.cpp: sub_42ac40, a car's collision effects every
frame -- sparks, dust, the sounds of a hit -- hooked as the vertex loops are
(tools/apply_native_vertices.py): a call at the top of the generated function,
which stays whole behind it.
"""
import sys
from pathlib import Path

HEADER = "// Port (tools/apply_native_effects.py): defined in native_effects.cpp.\n"

SITES = [
    ("nfs3hp", "sub_42ac40", "collisionEffects"),
    # The camera put into a view, before its matrix is made from it.
    ("nfs3hp", "sub_422850", "cameraToView"),
    # The float projection made for a view: the main view widened at speed
    # (NFS_SPEED_FOV).
    ("nfs3hp", "sub_4bf260", "projectionSet"),
    # A particle made (its kind in eax): the dust, dirt, snow and sparks taken
    # over by the port's own (native_particles.cpp).
    ("nfs3hp", "sub_4ca850", "particleSpawn"),
    # A car's walls tested (the car noted), and the wall's grip on it after a
    # hit: walls a car slides along (NFS_WALL_SLIDE).
    ("nfs3hp", "sub_4304b0", "wallTest"),
    ("nfs3hp", "sub_42e9c0", "wallFriction"),
    # The wall a corner is pushed out of: a slice's step met from the side made
    # the road's side wall, not one across it.
    ("nfs3hp", "sub_42ee10", "wallContact"),
    # Whether the ground under a corner is a wall: by its surface alone on a track that
    # says so (native_ground.cpp).
    ("nfs3hp", "sub_430350", "groundWall"),
    ("nfs3hp", "sub_41f330", "groundLane"),
]


def apply(root):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    from tools.apply_native_vertices import apply as apply_natives
    apply_natives(root, sites=SITES, header=HEADER, marker="tools/apply_native_effects.py")


if __name__ == "__main__":
    apply(Path(__file__).resolve().parents[1])
