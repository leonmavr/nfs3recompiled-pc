"""The port's 3D fences and railings across all nine stock tracks (assets/trees/).

Read by tools/make_fence_pictures.py (each fence's 512x512 material atlas and its
`fence` entries in assets/trees/models.txt) and referenced by tools/make_fence3d.py
(the 14 shared 3D fence archetype meshes built in Blender).

Each entry:
    (track, qfs_index, mesh_archetype, tex_name, axis_hint, panel_length_m, material_kind, title)

Where:
    track, qfs_index  the game's cutout picture in gamedata/tracks/trkNNN/trXX0.qfs
    mesh_archetype    shared 3D mesh name in assets/trees/<mesh_archetype>.mesh
    tex_name          512x512 PNG texture in assets/trees/<tex_name>.png
    axis_hint         dominant upright UV axis ("s1", "t1", "t0")
    panel_length_m    nominal bay width in metres (used for N = round(totalLen / panel_length_m))
    material_kind     material/atlas style for make_fence_pictures.py
"""

FENCES = [
    # Hometown (trk000)
    (0, 145, "fence_wood_3rail", "fence_t0_white_3rail", "s1", 3.0, "wood_painted", "Hometown white 3-rail wooden fence"),
    (0, 146, "fence_wood_2rail", "fence_t0_rustic_2rail", "s1", 3.0, "wood_rustic", "Hometown rustic brown wooden fence"),
    (0, 139, "fence_iron_ornate", "fence_t0_iron_ornate", "s1", 6.0, "iron_black", "Hometown ornate black wrought-iron fence"),
    (0, 140, "fence_wood_picket_white", "fence_t0_picket_white", "t1", 3.0, "wood_painted", "Hometown white picket wooden fence"),
    (0, 125, "fence_bridge_pennant", "fence_t0_pennant", "s1", 3.0, "pennant", "Hometown creek bridge railing with pennants"),
    (0, 151, "fence_barricade_hazard", "fence_t0_hazard", "t1", 3.0, "hazard_barricade", "Hometown hazard barricade fence"),
    # Redrock Ridge (trk001)
    (1, 73,  "fence_guardrail_wbeam", "fence_t1_guardrail", "t1", 3.0, "metal_galv", "Redrock galvanized steel guardrail"),
    (1, 74,  "fence_guardrail_wbeam", "fence_t1_guardrail_hazard", "t1", 3.0, "hazard_guardrail", "Redrock hazard highway guardrail"),
    (1, 87,  "fence_chainlink", "fence_t1_chainlink", "t0", 6.0, "chainlink", "Redrock chain-link security fence"),
    (1, 122, "fence_wood_2rail", "fence_t1_ranch", "t1", 3.0, "wood_rustic", "Redrock desert wooden ranch fence"),
    (1, 127, "fence_wood_picket_open", "fence_t1_corral", "t1", 3.0, "wood_rustic", "Redrock brown wooden corral fence"),
    # Atlantica (trk002)
    (2, 89,  "fence_metal_atlantica", "fence_t2_metal_silver", "s1", 3.0, "metal_brushed", "Atlantica silver brushed metal fence"),
    (2, 92,  "fence_metal_atlantica", "fence_t2_metal_red", "s1", 3.0, "metal_painted", "Atlantica red painted metal fence"),
    # Rocky Pass (trk003)
    (3, 48,  "fence_guardrail_wbeam", "fence_t3_guardrail", "t1", 3.0, "metal_galv", "Rocky Pass mountain steel guardrail"),
    (3, 38,  "fence_metal_2rail", "fence_t3_bridge_rail", "t1", 3.0, "metal_galv", "Rocky Pass grey 2-rail bridge fence"),
    (3, 40,  "fence_wood_stockade", "fence_t3_stockade", "t1", 3.0, "wood_rustic", "Rocky Pass tall wooden stockade fence"),
    # Country Woods (trk004)
    (4, 126, "fence_wood_3rail", "fence_t4_white_3rail", "s1", 3.0, "wood_painted", "Country Woods frosted white 3-rail fence"),
    (4, 127, "fence_wood_2rail", "fence_t4_rustic_2rail", "s1", 3.0, "wood_rustic", "Country Woods rustic wooden fence"),
    (4, 109, "fence_iron_bars", "fence_t4_bridge_bars", "t1", 3.0, "metal_galv", "Country Woods steel bar bridge railing"),
    (4, 114, "fence_bridge_pennant", "fence_t4_pennant", "s1", 3.0, "pennant", "Country Woods creek bridge railing with pennants"),
    # Lost Canyons (trk005)
    (5, 78,  "fence_guardrail_wbeam", "fence_t5_guardrail", "t1", 3.0, "metal_galv", "Lost Canyons silver steel guardrail"),
    (5, 79,  "fence_guardrail_wbeam", "fence_t5_guardrail_hazard", "t1", 3.0, "hazard_guardrail", "Lost Canyons hazard highway guardrail"),
    (5, 88,  "fence_chainlink", "fence_t5_chainlink", "t0", 6.0, "chainlink", "Lost Canyons chain-link security fence"),
    (5, 149, "fence_wood_2rail", "fence_t5_ranch", "t1", 3.0, "wood_rustic", "Lost Canyons desert wooden ranch fence"),
    (5, 154, "fence_wood_picket_open", "fence_t5_corral", "t1", 3.0, "wood_rustic", "Lost Canyons brown wooden corral fence"),
    # Aquatica (trk006)
    (6, 84,  "fence_metal_atlantica", "fence_t6_metal_silver", "s1", 3.0, "metal_brushed", "Aquatica silver brushed metal fence"),
    (6, 88,  "fence_metal_atlantica", "fence_t6_metal_red", "s1", 3.0, "metal_painted", "Aquatica red painted metal fence"),
    (6, 87,  "fence_metal_red_slat", "fence_t6_metal_red_slat", "s1", 3.0, "metal_painted_slat", "Aquatica red vertical-slat metal fence"),
    # The Summit (trk007)
    (7, 78,  "fence_guardrail_wbeam", "fence_t7_guardrail", "t1", 3.0, "metal_galv", "The Summit alpine steel guardrail"),
    (7, 58,  "fence_metal_2rail", "fence_t7_bridge_rail", "t1", 3.0, "metal_galv", "The Summit grey 2-rail bridge fence"),
    (7, 61,  "fence_wood_stockade", "fence_t7_stockade", "t1", 3.0, "wood_rustic", "The Summit tall wooden stockade fence"),
    # Empire City (trk008)
    (8, 157, "fence_wood_stockade", "fence_t8_stockade", "t1", 3.0, "wood_rustic", "Empire City tall wooden construction fence"),
]
