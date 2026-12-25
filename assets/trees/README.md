The 3D trees, palms, cacti, bushes, hedges, forest rows, and fences drawn in place of the
game's flat billboards (`src/lib/thrashmodels.cpp`, TECHNICAL.md "3D trees"), made for the port.

- `models.txt`: which of the game's pictures each model stands in for (by its texture-pack
  name), across all nine stock tracks (`trk000`-`trk008`) plus Alpine Circuit (`trk012`).
  Supports radial half-tree cards (default), whole-card / crossed-card trees (`centre`,
  trunk at `s=128`), repeating field/hedge/forest strips (`row`), UV-locked slope-following
  fences (`fence <s|t><0|1> <panelLen_m>`), and `hide`.
- `trkNNN_P.mesh`: the tree for `trkNNN`'s picture `P`, grown in Blender by Sapling Tree Gen
  (extensions.blender.org) with `tools/make_tree3d.py` (`cambridge_oak`, `coast_live_oak`,
  `silver_birch`, `balsam_fir`, `douglas_fir`, `weeping_willow`, `palm`, `coyote_brush`,
  `california_sagebrush`), plus procedural ribbed saguaro cacti (`trk001_186`, `trk005_220`,
  shared with their secondary arm-card aliases) and Aquatica's fan-palm rosette (`trk006_69`).
  The list and presets are in `tools/trees3d.py`.
- `trkNNN_P.png`: its leaf, needle, palm-frond, flowering-shrub, or cactus skin texture and
  bark, drawn from the game's picture's own colours by `tools/make_tree_pictures.py`, which
  also writes `models.txt`. No outside picture is used.
- `corn_row.mesh`, `corn.png`, `corn_frost.png`: Hometown's corn field (`trk000` #73/#74) and
  Country Woods' frosted corn (`trk004` #82/#83), drawn along the game's corn cards (`row` in
  `models.txt`); made by `tools/make_corn.py` and `tools/make_forest.py`.
- `forest_pass.mesh`, `forest_conifer.mesh`, `forest_hometown.mesh`, `forest_palm.mesh`,
  `hedge_row.mesh` and their track-tinted PNGs: repeating 3D patches for Rocky Pass, Country
  Woods, The Summit, Hometown, Atlantica, and Aquatica forest strips, palm treelines, and
  roadside hedges (`row` in `models.txt`), made by `tools/make_forest.py`.
- `fence_*.mesh`, `fence_*.png`: 14 Blender-authored 3D fence and guardrail archetypes and
  32 track-matched `512x512` material textures (wood planks tinted from CC0 `wood_planks_diff_2k.jpg`,
  procedural brushed/galvanized/painted steel, forged black wrought iron, yellow/black hazard
  stripes, orange/white pennants, and alpha-cutout diamond chain-link) covering all nine stock
  tracks (`fence` in `models.txt`); catalog in `tools/fences3d.py`, built by `tools/make_fence3d.py`
  and `tools/make_fence_pictures.py`.
- `lodge_*.mesh`, `lodge_*.png`: Glacier Village's houses (Raceway #2), OpenGameArt's CC0 medieval houses 75519, 75861,
  75862 and 75864 under snow, by `tools/make_snow_lodges.py` (`row ... set` in `models.txt`: never turned).
- `pine_umbrella`, `pine_aleppo`, `pine_young` (`.mesh`, `.png`): Raceway #3's Mediterranean pines, grown by
  `tools/make_pines.py` with the needles and bark of Poly Haven's `pine_tree_01` (CC0); some 900 to 1100 triangles, a
  third of them near by only, a flat card past 460 m.
- `arch_bridge.mesh`, `arch_bridge.png`: Raceway #3's arched concrete bridge, one 48 m span (`row ... set`), modelled by
  `tools/make_arch_bridge.py`; its concrete is Poly Haven's `concrete_wall_008` (CC0).
