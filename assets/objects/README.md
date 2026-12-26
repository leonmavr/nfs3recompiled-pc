The world's own 3D objects (src/lib/thrashmodels.cpp; placed by placements.txt,
src/nfs3hp/native_world_objects.cpp).

- cow.mesh, cow.png: "Low Poly Cow" by xTerryx, OpenGameArt, CC0
  (https://opengameart.org/content/low-poly-cow): its mesh, looking left, grazing
  with its head down (~75% of the cycle), and looking right while swishing its
  tail in a six-second cycle of forty-eight frames, with an organic UV-baked
  512 x 512 picture (black and white patches, hooves, horns,
  muzzle) by tools/make_cow.py in Blender.

- haystack.mesh, haystack.png: procedural breakable cylindrical hay bale
  (1.20 m radius, 1.75 m tall, 296 triangles) by tools/make_haystack.py in
  Blender, with a 512 x 512 procedural straw-and-twine atlas (horizontal
  barrel fibres with two dark sisal twine bands, coiled spiral end cap, and
  loose fibrous interior) and a 36-frame, 1.4 s directional break-apart
  animation aligned with the hitting car's velocity on impact.

- raceway_3/: Raceway #3's far land, rock arch, bridge, ghost town, temple ruins,
  torches and cow skulls, written by tools/build_desert_track.py
  (tools/desert_backdrop.py, tools/desert_props.py) from the photographs in
  assets/textures (Poly Haven, CC0). Built with the track: do not edit by hand.

- raceway_4/: Raceway #4's mountain, bridges, adobe houses, chapel, well, cacti and
  shrubs, written by tools/build_mexican_track.py (tools/mexican_land.py,
  tools/mexican_props.py); pictures from the photographs in assets/textures (Poly
  Haven, CC0) or drawn. Built with the track: do not edit by hand.
