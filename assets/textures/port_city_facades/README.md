# Port City Building Facades

24 seamless, game-ready coastal port city building facade textures (6 building archetypes × 4 modular textures each: `base`, `mid`, `top`, and a matching solid/windowless `wall`), formatted to match NFS III Recompiled's texture pipeline.

## Format & Game Compatibility

- **Resolution / Mode:** `1024x1024`, 8-bit opaque `RGB` PNG (`compress_level=6`) — square power-of-two PNGs compatible with `src/lib/thrashmodels.cpp` (`readPicture`) and `src/lib/thrashrenderer.cpp` (`texturepack::find`).
- **Glass Shader (`u_glass`):** Window panes on `*_base.png`, `*_mid.png`, and `*_top.png` are kept cool blue-slate (`B > R`, low-to-medium luminance) so they respond cleanly when listed in a texture pack's `glass.txt` (`src/lib/thrashrenderer.cpp`, Fresnel sky sheen). Solid `*_wall.png` textures are completely opaque/windowless and should **not** be added to `glass.txt`.
- **Baked Surface Detail:** Height/depth relief (Sobel normal lighting with strictly X-symmetric overcast top-down sky-dome shading), multi-scale ambient occlusion in recesses/ledges/joints, roughness contrast, subtle coastal salt-grit, rain streaks under drip ledges, and lower splash grime on `*_base.png`.
- **Suggested Real-World UV Scale:** ~`16 m × 16 m` per `1024x1024` tile (~4 structural bays × 4 stories on `*_mid.png` and `*_wall.png`).

## Seamless Tiling Contract

Each archetype ships as four matching tiles sharing identical vertical pier alignment and material tone:

1. `<name>_base.png` — Ground-floor lobby, podium, storefronts, or freight bays. **Seamless horizontally (`X` wrap)**; its top edge (`y=0`) joins `<name>_mid.png`'s bottom edge (`y=1023`).
2. `<name>_mid.png` — Repeating upper windowed stories. **Seamless horizontally (`X` wrap) AND vertically (`Y` wrap)** so buildings can be scaled to any width and height.
3. `<name>_top.png` — Parapet roofline, cornice, or louvered mechanical penthouse. **Seamless horizontally (`X` wrap)**; its bottom edge (`y=1023`) joins `<name>_mid.png`'s top edge (`y=0`).
4. `<name>_wall.png` — Solid windowless side/elevator-core wall of the same building, keeping the exact vertical piers, horizontal floor-band elevations, and cladding tone. **Seamless horizontally (`X` wrap) AND vertically (`Y` wrap)**, designed to meet `<name>_base`, `<name>_mid`, and `<name>_top` cleanly at 90° building corners.

Vertical stacking order on a windowed building face:

```
<name>_top.png
<name>_mid.png   (repeat N times vertically)
<name>_base.png
```

On a blank side/core face, tile `<name>_wall.png` both horizontally and vertically (`X` and `Y` wrap). All tiles wrap around 90° building corners with aligned structural piers and even overcast illumination (no left-vs-right directional shadow seam).

## Building Archetypes (24 PNGs)

| Archetype | Windowed Tiers | Solid Wall | Description |
| --- | --- | --- | --- |
| `glass_tower` | `glass_tower_base.png`, `glass_tower_mid.png`, `glass_tower_top.png` | `glass_tower_wall.png` | Dark blue-slate curtain-wall skyscraper with gunmetal mullions, salt-air weathering, stone-pier glazed lobby, louvered crown; matching dark charcoal-slate opaque cladding side/core wall. |
| `concrete_tower` | `concrete_tower_base.png`, `concrete_tower_mid.png`, `concrete_tower_top.png` | `concrete_tower_wall.png` | Weathered coastal precast concrete high-rise with vertical fins, tie-rod holes, rain-streaked drip ledges, ribbon windows, colonnade lobby, louvered parapet; matching precast concrete fin & panel wall. |
| `steel_port_hq` | `steel_port_hq_base.png`, `steel_port_hq_mid.png`, `steel_port_hq_top.png` | `steel_port_hq_wall.png` | Contemporary port-authority tower with brushed slate-silver and charcoal ACP panels, marine-blue window bands, cantilevered canopy lobby, mechanical louvers; matching windowless ACP side/core wall. |
| `harbor_condo` | `harbor_condo_base.png`, `harbor_condo_mid.png`, `harbor_condo_top.png` | `harbor_condo_wall.png` | Modern waterfront residential high-rise with salt-bleached warm-grey concrete slabs, recessed balconies with dark railings, glass lobby podium, overhang parapet; matching poured concrete pier & slab wall. |
| `dock_loft` | `dock_loft_base.png`, `dock_loft_mid.png`, `dock_loft_top.png` | `dock_loft_wall.png` | Gritty port-district mid-rise with soot-and-salt darkened charcoal-red industrial brick, concrete pilasters/lintels, multi-pane loft windows, storefront/service base; matching running-bond brick & concrete pilaster wall. |
| `port_terminal` | `port_terminal_base.png`, `port_terminal_mid.png`, `port_terminal_top.png` | `port_terminal_wall.png` | Coastal port operations / logistics building with corrugated weathered galvanized steel cladding, poured concrete columns, clerestory vents, roll-up freight doors; matching unbroken corrugated steel & concrete column wall. |
