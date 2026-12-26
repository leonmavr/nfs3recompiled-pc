"""Clean continuous cubic-Bezier neon SVGs matching the reference sheet proportions.

Each icon is authored directly in normalized (0..100, 0..100) coordinates corresponding
to its tight reference crop aspect ratio, then mapped cleanly into its target viewBox
with padding so neon glow never clips against cell edges.
"""
import re

_TOK = re.compile(r"[MmLlHhVvCcSsQqZz]|[-+]?(?:\d+\.?\d*|\.\d+)(?:[eE][-+]?\d+)?")


def _fit_svg(d, src_w, src_h, view_w, view_h, pad=0.07):
    """Map a normalized 0..100 SVG path (representing src_w x src_h) uniformly into view_w x view_h."""
    uw = view_w * (1.0 - 2.0 * pad)
    uh = view_h * (1.0 - 2.0 * pad)
    s = min(uw / src_w, uh / src_h)
    ox = (view_w - src_w * s) * 0.5
    oy = (view_h - src_h * s) * 0.5
    sx = (src_w / 100.0) * s
    sy = (src_h / 100.0) * s

    toks = _TOK.findall(d)
    out = []
    coord_i = 0
    for t in toks:
        if t.isalpha():
            out.append(t)
            coord_i = 0
        else:
            v = float(t)
            if coord_i % 2 == 0:
                out.append(f"{v * sx + ox:.2f}")
            else:
                out.append(f"{v * sy + oy:.2f}")
            coord_i += 1
    return " ".join(out)


def _fit_spec(spec, src_w, src_h, view_w, view_h, pad=0.07):
    uw = view_w * (1.0 - 2.0 * pad)
    uh = view_h * (1.0 - 2.0 * pad)
    s = min(uw / src_w, uh / src_h)
    ox = (view_w - src_w * s) * 0.5
    oy = (view_h - src_h * s) * 0.5
    sx = (src_w / 100.0) * s
    sy = (src_h / 100.0) * s

    tag = spec[0]
    if tag == "stroke":
        _, d, w = spec
        return ("stroke", _fit_svg(d, src_w, src_h, view_w, view_h, pad), w)
    if tag == "fill":
        return ("fill", _fit_svg(spec[1], src_w, src_h, view_w, view_h, pad))
    if tag == "circle":
        _, cx, cy, r, sw = spec
        return ("circle", cx * sx + ox, cy * sy + oy, r * (sx + sy) * 0.5, sw)
    if tag == "ellipse":
        _, cx, cy, rx, ry, sw = spec
        return ("ellipse", cx * sx + ox, cy * sy + oy, rx * sx, ry * sy, sw)
    return spec


def _build(src_w, src_h, view_w, view_h, default_sw, items, pad=0.07):
    return (
        view_w,
        view_h,
        default_sw,
        [(col, _fit_spec(spec, src_w, src_h, view_w, view_h, pad)) for col, spec in items],
    )


# ---------------------------------------------------------------------------
# Reference-matched icons (normalized 0..100 coords inside measured aspect ratios)
# ---------------------------------------------------------------------------
NEON_SVGS = {
    # Leaping blue marlin (64x58), sleeker fuller body matching attachment
    "marlin": _build(64, 58, 256, 256, 6.4, [
        # Spear bill -> sleek head & jaw
        ("CYAN", ("stroke", "M 95,14 L 70,29", 6.0)),
        ("CYAN", ("stroke", "M 95,14 L 72,24 C 66,22 61,22 57,25", 6.4)),
        # Dramatic sweeping sail dorsal fin curving smoothly up-left over back
        ("CYAN", ("stroke", "M 60,24 C 55,15 47,9 36,9 C 40,18 39,28 31,36 C 24,42 18,48 14,53", 6.6)),
        ("CYAN", ("stroke", "M 51,24 C 48,18 44,14 40,12", 4.8)),
        ("CYAN", ("stroke", "M 45,30 C 42,24 39,20 35,18", 4.8)),
        # Fuller curved body arcing smoothly down to crescent forked tail
        ("CYAN", ("stroke", "M 70,29 C 60,38 46,42 35,51 C 28,58 29,70 38,79 C 44,85 50,89 56,93", 6.8)),
        ("CYAN", ("stroke", "M 64,41 C 53,49 44,57 44,67 C 44,74 49,81 58,86", 6.4)),
        # Swept pectoral fins
        ("CYAN", ("stroke", "M 40,41 C 30,42 22,47 16,54", 5.8)),
        ("CYAN", ("stroke", "M 63,42 C 71,45 78,49 84,52", 5.8)),
        ("CYAN", ("stroke", "M 61,47 C 66,52 72,56 77,58", 4.8)),
        # Crescent forked tail
        ("CYAN", ("stroke", "M 56,93 C 49,95 42,97 35,98 C 43,94 50,91 56,88 C 61,91 65,94 70,98 C 66,92 62,88 58,86", 6.4)),
        ("CYAN", ("stroke", "M 57,30 C 56,36 51,42 44,45", 4.8)),
        ("WHITE", ("circle", 66, 28, 2.2, 0)),
    ], pad=0.07),

    # Anchor Bar inline amber anchor (50x46), bold sculpted outline matching attachment
    "anchor_bar": _build(50, 46, 256, 256, 7.6, [
        ("AMBER", ("circle", 50, 14, 7.5, 7.5)),
        ("AMBER", ("stroke", "M 50,22 L 50,86", 8.5)),
        ("AMBER", ("stroke", "M 32,33 L 68,33", 8.2)),
        ("AMBER", ("stroke", "M 32,29 L 32,37", 7.2)),
        ("AMBER", ("stroke", "M 68,29 L 68,37", 7.2)),
        # Sweeping symmetric curved arms meeting cleanly at pointed crown
        ("AMBER", ("stroke", "M 50,91 C 34,88 21,76 20,58", 8.4)),
        ("AMBER", ("stroke", "M 50,91 C 66,88 79,76 80,58", 8.4)),
        ("AMBER", ("stroke", "M 13,65 L 20,48 L 30,63", 7.8)),
        ("AMBER", ("stroke", "M 87,65 L 80,48 L 70,63", 7.8)),
    ], pad=0.08),

    # Cocktails inline martini glass (48x54)
    "cocktails_glass": _build(48, 54, 256, 256, 7.4, [
        ("CYAN", ("stroke", "M 13,18 L 85,18 L 49,54 Z", 7.8)),
        ("CYAN", ("stroke", "M 49,54 L 49,87", 7.8)),
        ("CYAN", ("stroke", "M 31,90 C 40,86 58,86 67,90 C 58,94 40,94 31,90 Z", 7.2)),
        ("GREEN", ("stroke", "M 43,43 L 84,8", 6.2)),
        ("GREEN", ("circle", 50, 35, 8.0, 6.2)),
    ], pad=0.08),

    # NOODLES 24h inline bowl (52x46), warm cream-amber with chopsticks & 3 steam wisps
    "noodles_bowl": _build(52, 46, 256, 256, 8.0, [
        ("CREAM", ("stroke", "M 10,43 L 94,43 C 92,72 78,86 52,87 C 26,86 12,72 10,43 Z", 8.4)),
        ("CREAM", ("stroke", "M 35,86 L 36,94 L 68,94 L 69,86", 7.8)),
        ("CREAM", ("stroke", "M 57,41 L 91,12", 7.4)),
        ("CREAM", ("stroke", "M 65,41 L 97,22", 7.4)),
        ("CREAM", ("stroke", "M 27,34 C 23,27 31,20 27,12", 6.4)),
        ("CREAM", ("stroke", "M 39,34 C 35,27 43,20 39,12", 6.4)),
        ("CREAM", ("stroke", "M 51,34 C 47,27 55,20 51,12", 6.4)),
    ], pad=0.08),

    # Oyster House inline golden scallop shell (52x42), 7 lobes + crisp hinge base + separated ribs
    "oyster_shell": _build(52, 42, 256, 256, 7.2, [
        ("SHELL", ("stroke",
                   "M 36,78 L 22,64 "
                   "C 14,52 16,37 25,29 "
                   "C 27,19 37,13 44,16 "
                   "C 47,10 53,10 56,16 "
                   "C 63,13 73,19 75,29 "
                   "C 84,37 86,52 78,64 "
                   "L 64,78", 7.6)),
        ("SHELL", ("stroke", "M 34,88 L 66,88 L 64,78 L 36,78 Z", 7.2)),
        # Clean radiating ribs separated well above hinge (no glowing blob)
        ("SHELL", ("stroke", "M 41,70 L 23,44", 5.8)),
        ("SHELL", ("stroke", "M 45,68 L 34,26", 5.8)),
        ("SHELL", ("stroke", "M 50,67 L 50,18", 5.8)),
        ("SHELL", ("stroke", "M 55,68 L 66,26", 5.8)),
        ("SHELL", ("stroke", "M 59,70 L 77,44", 5.8)),
    ], pad=0.08),

    # Standalone martini glass (100x128), sleek hollow double-walled V-bowl, arched foot, amber pick, red olive ring
    "glass": _build(100, 128, 256, 256, 6.4, [
        # Outer rim & sleek sloped walls down into tapered stem & arched oval foot
        ("CYAN", ("ellipse", 50, 17.5, 31.5, 3.8, 5.8)),
        ("CYAN", ("stroke", "M 18.5,18.5 L 46.5,56 L 46.5,85 C 36,86 28,88 27,91 C 34,95 66,95 73,91 C 72,88 64,86 53.5,85 L 53.5,56 L 81.5,18.5", 6.2)),
        # Inner V-glass contour creating the authentic double-tube neon look
        ("CYAN", ("stroke", "M 25,21 L 50,49 L 75,21", 5.2)),
        # Tilted cocktail pick
        ("AMBER", ("stroke", "M 42,46 L 78,6", 5.8)),
        # Hollow olive ring resting inside bowl on pick
        ("RED", ("circle", 49, 34, 7.2, 5.6)),
    ], pad=0.095),

    # Standalone Miami neon palm (118x126), curved ringed trunk, 2 pink coconuts, sunset arc, 7 double-arc fronds
    "palm": _build(118, 126, 256, 256, 5.8, [
        # Curved island mound
        ("AMBER", ("stroke", "M 15,96 C 36,80 64,80 85,96", 6.4)),
        # Pink sunset semicircle behind right mound
        ("PINK", ("stroke", "M 57,84 C 60,64 87,64 90,84", 6.2)),
        # Smooth upright-then-curving-right trunk + horizontal ring segments
        ("AMBER", ("stroke", "M 37,88 C 36,70 38,52 49,36", 6.2)),
        ("AMBER", ("stroke", "M 48,89 C 47,71 48,54 57,37", 6.2)),
        ("AMBER", ("stroke", "M 37,75 C 40,74 44,74 47.5,76", 4.6)),
        ("AMBER", ("stroke", "M 38.5,61 C 42,60 45.5,60 48.5,62", 4.6)),
        ("AMBER", ("stroke", "M 42,48 C 45.5,47 48.5,47.5 51.5,49.5", 4.6)),
        # Two crisp pink coconuts right under crown
        ("PINK", ("circle", 46, 38, 5.0, 4.8)),
        ("PINK", ("circle", 58, 39, 5.0, 4.8)),
        # 7 graceful leaf-shaped double-arc green fronds matching curved crown
        ("GREEN", ("stroke", "M 44,33 C 28,39 16,49 12,65 C 22,53 33,45 45,37", 5.8)),
        ("GREEN", ("stroke", "M 43,29 C 25,27 13,32 7,42 C 19,37 32,35 44,33", 5.8)),
        ("GREEN", ("stroke", "M 45,26 C 31,15 19,13 11,21 C 23,20 35,23 46,29", 5.8)),
        ("GREEN", ("stroke", "M 49,24 C 44,11 37,6 30,7 C 38,12 45,18 50,26", 5.8)),
        ("GREEN", ("stroke", "M 55,24 C 64,11 74,7 82,11 C 72,14 62,20 56,28", 5.8)),
        ("GREEN", ("stroke", "M 58,27 C 74,19 87,21 94,32 C 82,28 70,29 59,32", 5.8)),
        ("GREEN", ("stroke", "M 58,32 C 74,35 84,43 89,57 C 79,46 69,39 58,36", 5.8)),
    ], pad=0.06),

    # Standalone swimming blue neon fish (128x86)
    "fish": _build(128, 86, 256, 256, 6.4, [
        # Streamlined body flowing continuously into crescent forked tail
        ("BLUE", ("stroke",
                  "M 8,51 C 18,31 44,24 68,38 "
                  "C 77,33 85,26 93,20 "
                  "C 89,33 86,43 82,50 "
                  "C 86,57 89,67 93,80 "
                  "C 85,74 77,67 68,62 "
                  "C 44,76 18,69 8,51 Z", 6.8)),
        # Dorsal fin + rays
        ("BLUE", ("stroke", "M 29,29 C 38,14 48,12 58,24", 6.0)),
        ("BLUE", ("stroke", "M 39,26 C 41,19 43,16 45,15", 4.6)),
        ("BLUE", ("stroke", "M 47,25 C 49,19 51,17 53,16", 4.6)),
        # Ventral, anal, and pectoral fins
        ("BLUE", ("stroke", "M 36,71 C 41,82 46,85 50,83 L 48,72", 5.8)),
        ("BLUE", ("stroke", "M 56,67 C 61,76 65,77 68,70", 5.4)),
        ("BLUE", ("stroke", "M 34,53 C 42,46 49,48 45,58 C 40,60 36,57 34,53 Z", 5.2)),
        # Tail rays & tiny mouth
        ("BLUE", ("stroke", "M 77,46 C 82,40 86,34 89,29", 4.6)),
        ("BLUE", ("stroke", "M 77,54 C 82,60 86,66 89,71", 4.6)),
        ("BLUE", ("stroke", "M 10,52 C 14,55 18,55 21,53", 4.8)),
        # Curved gill arc & crisp small round eye
        ("CYAN", ("stroke", "M 27,34 C 33,45 33,57 27,67", 5.6)),
        ("WHITE", ("circle", 20.5, 44, 2.3, 3.6)),
    ], pad=0.08),

    # Standalone hollow sculpted red & white nautical anchor (110x132)
    "anchor": _build(110, 132, 256, 256, 5.4, [
        # Outer red sculpted neon contour: top ring, shank, crossbar, barbed curved arms, crown point
        ("RED", ("circle", 50, 17, 11.2, 5.2)),
        ("RED", ("stroke", "M 44,27 L 44,34 L 30,34 C 25,34 25,42 30,42 L 44,42 L 44,77 C 34,74 26,68 23,60 L 29,63 L 19,47 L 10,67 L 16,64 C 20,78 33,89 50,94 C 67,89 80,78 84,64 L 90,67 L 81,47 L 71,63 L 77,60 C 74,68 66,74 56,77 L 56,42 L 70,42 C 75,42 75,34 70,34 L 56,34 L 56,27", 5.4)),
        # Crisp white inner neon filament tube inside ring, shank, crossbar, and arms
        ("WHITE", ("circle", 50, 17, 6.2, 4.2)),
        ("WHITE", ("stroke", "M 50,24 L 50,86", 4.6)),
        ("WHITE", ("stroke", "M 32,38 L 68,38", 4.6)),
        ("WHITE", ("stroke", "M 50,88 C 35,84 23,74 19,58", 4.2)),
        ("WHITE", ("stroke", "M 50,88 C 65,84 77,74 81,58", 4.2)),
    ], pad=0.095),

    # Standalone iconic curling neon wave + 2 matching cyan swells (124x88)
    "wave": _build(124, 88, 256, 256, 6.8, [
        ("CYAN", ("stroke", "M 9,36 C 24,41 38,14 57,10 C 71,7 77,20 71,32 C 66,41 56,38 56,30 C 56,24 62,21 66,24", 7.0)),
        ("CYAN", ("stroke", "M 73,28 C 79,36 86,40 93,38", 6.6)),
        ("CYAN", ("stroke", "M 9,59 C 28,63 42,41 60,48 C 74,53 82,60 93,57", 6.8)),
        ("CYAN", ("stroke", "M 11,79 C 29,82 43,62 61,68 C 75,73 83,80 91,77", 6.8)),
    ], pad=0.08),

    # Special: sleek neon sushi fish (252x142) — NO goofy smile, open belly for SUSHI
    "sushi_fish": _build(252, 142, 1024, 512, 10.5, [
        # Unified streamlined body & crescent forked tail
        ("CYAN", ("stroke",
                  "M 5,52 C 12,32 28,22 44,20 C 57,20 67,30 74,34 "
                  "C 81,30 88,22 95,15 "
                  "C 92,33 91,43 89,50 "
                  "C 91,57 92,67 95,85 "
                  "C 88,78 81,70 74,66 "
                  "C 62,76 44,82 28,74 C 14,68 7,58 5,52 Z", 11.2)),
        # Swept dorsal fin + curved fin rays
        ("CYAN", ("stroke", "M 32,22 C 38,9 43,7 47,9 C 53,12 58,18 61,24", 10.0)),
        ("CYAN", ("stroke", "M 41,19 C 42,14 43,11 45,10", 7.5)),
        ("CYAN", ("stroke", "M 48,20 C 50,15 51,13 53,12", 7.5)),
        ("CYAN", ("stroke", "M 54,22 C 56,18 57,16 58,15", 7.0)),
        # Pelvic & anal fins
        ("CYAN", ("stroke", "M 30,75 C 34,88 39,93 44,92 L 44,79", 9.6)),
        ("CYAN", ("stroke", "M 54,76 C 59,84 63,84 66,74", 9.2)),
        # Tail divider curve & inner rays
        ("CYAN", ("stroke", "M 74,42 C 80,46 80,54 74,58", 8.5)),
        ("CYAN", ("stroke", "M 79,45 C 85,37 89,30 92,24", 7.5)),
        ("CYAN", ("stroke", "M 79,55 C 85,63 89,70 92,76", 7.5)),
        # Gill arc & subtle mouth line
        ("CYAN", ("stroke", "M 22,32 C 28,44 28,58 22,70", 10.0)),
        ("CYAN", ("stroke", "M 6,53 C 10,56 14,56 17,55", 8.0)),
        # Clean hollow round eye
        ("WHITE", ("circle", 16, 44, 2.5, 6.8)),
        ("CYAN", ("circle", 16, 44, 4.0, 4.5)),
    ], pad=0.05),

    # Special: clean ramen noodle bowl with green chopsticks lifting wavy noodles (128x138)
    "nigiri_noodles": _build(128, 138, 512, 512, 7.2, [
        # Wider perspective elliptical bowl rim
        ("WHITE", ("ellipse", 50, 56, 33.5, 10.6, 7.6)),
        # Rounded bowl body + foot ring + subtle highlight arcs
        ("WHITE", ("stroke", "M 16.5,56 C 17.5,80 30,89 50,90 C 70,89 82.5,80 83.5,56", 8.0)),
        ("WHITE", ("stroke", "M 35,88 L 35,94 C 42,97 58,97 65,94 L 65,88", 7.6)),
        ("WHITE", ("stroke", "M 23,68 C 26,77 34,82 41,84", 5.4)),
        ("WHITE", ("stroke", "M 77,68 C 74,77 66,82 59,84", 5.4)),
        # Left RED naruto/meat toppings inside rim
        ("RED", ("stroke", "M 21,55 C 25,48 33,48 37,54", 6.4)),
        ("RED", ("stroke", "M 24,59 C 28,54 34,54 38,58", 5.8)),
        # Center AMBER noodle mound waves inside rim
        ("AMBER", ("stroke", "M 40,58 C 46,52 54,52 60,58", 6.4)),
        ("AMBER", ("stroke", "M 42,62 C 48,57 54,57 60,61", 5.8)),
        # Right GREEN garnish/scallion arcs inside rim
        ("GREEN", ("stroke", "M 62,55 C 66,49 74,49 78,55", 6.4)),
        ("GREEN", ("stroke", "M 63,59 C 68,54 73,54 77,58", 5.8)),
        # Two sleek angled GREEN chopsticks lifting noodles
        ("GREEN", ("stroke", "M 39,32 L 93,12", 8.2)),
        ("GREEN", ("stroke", "M 41,39 L 95,21", 8.2)),
        # 4 distinct lifted wavy WHITE noodle strands hanging neatly into bowl
        ("WHITE", ("stroke", "M 37,33 C 34,40 40,45 36,52 C 34,55 36,58 37,60", 6.2)),
        ("WHITE", ("stroke", "M 43,30 C 40,38 46,44 42,51 C 40,55 42,58 43,61", 6.2)),
        ("WHITE", ("stroke", "M 49,29 C 46,37 52,43 48,51 C 46,55 48,58 49,61", 6.2)),
        ("WHITE", ("stroke", "M 54,31 C 52,38 57,44 54,51 C 52,55 54,57 55,60", 6.0)),
        # 3 delicate smooth steam wisps rising cleanly above noodles
        ("WHITE", ("stroke", "M 36,24 C 33,18 39,13 36,7", 5.4)),
        ("WHITE", ("stroke", "M 44,21 C 41,15 47,10 44,4", 5.4)),
        ("WHITE", ("stroke", "M 52,23 C 49,17 55,12 52,6", 5.4)),
    ], pad=0.045),

    # Special: single sleek curling amber wave under HOTEL (134x34)
    "hotel_wave": _build(134, 34, 560, 180, 10.5, [
        ("AMBER", ("stroke", "M 5,58 C 20,62 34,26 50,12 C 58,6 64,12 64,20", 11.2)),
        ("AMBER", ("stroke", "M 60,16 C 50,16 47,36 53,52 C 60,70 76,66 95,48", 11.2)),
    ], pad=0.08),
}
