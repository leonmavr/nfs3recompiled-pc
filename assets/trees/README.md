The 3D trees drawn in place of the game's flat ones (src/lib/thrashmodels.cpp,
TECHNICAL.md "3D trees"), made for the port.

- models.txt: which of the game's pictures each model stands in for (by its texture-pack name).
- trkNNN_P.mesh: the tree for trkNNN's picture P, grown in Blender by Sapling Tree Gen
  (extensions.blender.org) with tools/make_tree3d.py; the trees and their presets are in
  tools/trees3d.py.
- trkNNN_P.png: its leaf (or needle) clusters and bark, drawn from the game's picture's own
  colours by tools/make_tree_pictures.py, which also writes models.txt. No outside picture
  is used.
- corn_row.mesh, corn.png: Hometown's corn field (trk000 #74), a patch of three rows drawn along
  the game's corn cards ("row" in models.txt); made by tools/make_corn.py, no outside picture or model.
