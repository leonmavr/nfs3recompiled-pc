The 3D trees drawn in place of some of the game's flat ones (src/lib/thrashmodels.cpp,
TECHNICAL.md "3D trees"). Made for the port, no outside asset: CC0 like the rest of
the port's own art.

- models.txt: which of the game's pictures each model stands in for.
- autumn_tree.mesh: Hometown's orange autumn tree (tr000.qfs #165), made by
  tools/make_tree3d.py (in Blender, `blender -b -P tools/make_tree3d.py`, or with plain
  Python for the mesh alone); autumn_tree.blend is that scene, to look at it.
- autumn_tree.png: its leaf clusters and bark, made by tools/generate_tree_atlas.py.
