"""mac2: its texture, 2048 x 2048, for tools/make_mac2.py, and the outlines of its details.

The charts are plain views of the car, both halves on one picture: the flank (z, y) and the top
(z, |x|) at 400 px a metre, the nose and the tail (|x|, y) at 800.  Outlines are in metres, y from
the ground.  Below them: the wheel, lamps, chrome, tyre and flat colours (`sw`)."""
import math
import cairo, cv2, numpy as np
from PIL import Image
from detail_corv_skin import rounded, oval, grey
SIDE = 2048; SMALL = 512; PAINT, DETAIL = 117, 255; PAINT_GREY = 150
def UV(x, y): return np.array([x / SIDE, 1 - y / SIDE])
over = lambda p: [(x if x else -.03, z) for x, z in p]             # a half's outline, run past the car's middle
side_px = lambda z, y: (20 + (2.50 - z) * 400, 8 + (1.20 - y) * 400)
top_px = lambda x, z: (20 + (2.50 - z) * 400, 470 + x * 400)
front_px = lambda x, y: (10 + abs(x) * 800, 880 + (.80 - y) * 800)
rear_px = lambda x, y: (830 + abs(x) * 800, 880 + (.82 - y) * 800)
top_uv = lambda x, z: UV(*top_px(abs(x), z))
side_uv, front_uv, rear_uv = [lambda a, b, f=f: UV(*f(a, b)) for f in (side_px, front_px, rear_px)]
def rrect(x0, y0, x1, y1, r, n=3): return [(cx + r * math.cos(t), cy + r * math.sin(t)) for cx, cy, a in ((x1 - r, y1 - r, 0), (x0 + r, y1 - r, 90), (x0 + r, y0 + r, 180), (x1 - r, y0 + r, 270)) for t in np.radians(np.linspace(a, a + 90, n))]
# ---- details in metres. The flank (z, y)
SIDE_GLASS = [[(.60, .796), (.50, .862), (.30, .974), (.17, 1.022), (0, 1.042), (-.35, 1.052), (-.44, 1.051), (-.50, .798)], [(-.475, 1.049), (-.64, 1.038), (-.78, .990), (-.865, .905), (-.80, .836), (-.535, .802)]]
VENT = [(-.70, .738), (-.725, .660), (-.925, .648), (-.965, .690), (-.955, .748)]; VENT_Z = (-.965, -.70)
MARK_FRAME = [(-1.925, .452), (-2.020, .452), (-2.020, .512), (-1.925, .512)]; SIDE_MARK = [(-1.937, .463), (-2.008, .463), (-2.008, .501), (-1.937, .501)]; ROUND = (-.985, .935)
DOOR = [(.735, .755), (.728, .60), (.715, .40), (.690, .30), (.66, .275), (-.60, .275), (-.640, .29), (-.665, .33), (-.678, .50), (-.672, .62), (-.640, .765)]
# the top (x, z)
WINDSCREEN = [(0, .766), (.30, .752), (.55, .712), (.72, .665), (.782, .622), (.758, .50), (.688, .30), (.660, .238), (.33, .256), (0, .262)]
REAR_GLASS = [(0, -1.00), (.56, -1.00), (.612, -1.35), (.640, -1.66), (.615, -1.73), (0, -1.765)]
BAY = [(0, 1.505), (.13, 1.505), (.175, 1.482), (.205, 1.42), (.205, .94), (.188, .905), (0, .905)]; PIN = (.50, 1.815)
BLACK_HOOD = [(0, .835), (.505, .815), (.490, 1.42), (.468, 1.985), (0, 2.03)]
HOOD_SIDE = [(.800, .80), (.795, 1.2), (.780, 1.65), (.752, 2.04), (.742, 2.20)]
# the nose (x, y)
GRILLE = [(0, .662), (.70, .662), (.845, .650), (.862, .625), (.848, .494), (.82, .482), (0, .482)]; SLATS = 8
HOUSING = [(.520, .655), (.700, .655), (.838, .645), (.851, .622), (.840, .500), (.815, .489), (.520, .489)]; HEAD = (.722, .572, .0800); INNER = (.578, .572, .050)      # the lamps' box behind the slats
MOUTH = [(0, .397), (.482, .397), (.503, .380), (.428, .214), (.398, .195), (0, .195)]; NET = [(0, .386), (.448, .386), (.462, .372), (.408, .254), (.388, .242), (0, .242)]      # the recess in the paint, the net in it
DUCT = [(.826, .388), (.604, .388), (.566, .374), (.497, .226), (.590, .232), (.772, .270)]; FOG = [(.816, .380), (.628, .380), (.622, .366), (.640, .258), (.752, .280), (.775, .296)]; FOGL = (.722, .334, .041)
CHIN = [(.838, .242), (.770, .232), (.480, .180), (.455, .158), (.500, .137), (.838, .137)]
GRILLE, HOUSING, MOUTH, NET, DUCT, FOG, CHIN = [[(x * 1.06, y) for x, y in p] for p in (GRILLE, HOUSING, MOUTH, NET, DUCT, FOG, CHIN)]; HEAD, INNER, FOGL = [(p[0] * 1.06, *p[1:]) for p in (HEAD, INNER, FOGL)]      # the nose is nearly as wide as the flares
# the tail (x, y)
PANEL = [(0, .716), (.852, .716), (.884, .696), (.884, .508), (.864, .489), (0, .489)]; PANEL_DEPTH = .060      # sunk, so that the body frames it
BEZELS = [rrect(c - .054, .501, c + .054, .700, .024) for c in (.814, .698, .582)]; LAMPS = [rrect(c - .043, .513, c + .043, .688, .017) for c in (.814, .698, .582)]
PLATE = [(0, .410), (.170, .410), (.182, .398), (.174, .302), (0, .302)]; TUNNEL = [(.425, .19), (.437, .268), (.470, .290), (.668, .290), (.700, .268), (.712, .19)]
REVERSE = (.80, .336, .042); CAP = (0, .600, .086); PIPES = (.500, .638); PIPE_Y = .222; PIPE_R = .057; WING_Y = 1.055
# ---- the pictures' places, px
WHEEL = (1840, 1080, 190); BRAKE = (1760, 1390, 95); FOGP = (725, 1965, 64); PULLEY = (865, 1965, 64); CAPP = (530, 1632, 80); VENTP = (1005, 1965, 64); FLAP = (1138, 1965, 58); HUBP = (1240, 1965, 38)
LENS = (950, 1465, 1110, 1700); AMBER = (1130, 1470, 1240, 1510); TREAD = (1270, 1470, 1610, 1690); WALL = (1270, 1710, 1630, 1830)
UNDER = (1650, 1470, 1880, 1860)      # the floor from below: |x| across, z up
CHROME = {'bright': (20, 1720, 420, 1890), 'dark': (440, 1720, 640, 1890)}; CASE = (660, 1720, 1060, 1890); FACE = (1080, 1720, 1240, 1870); BELT = (20, 1920, 420, 1980); CARB = (440, 1915, 640, 2020)
FLAT = dict(dark=(9, 9, 10), black=(24, 24, 25), deep=(4, 4, 4), rubber=(23, 23, 24), chrome=(166, 170, 178), steel=(88, 90, 95), trim=(158, 160, 164), slat=(58, 59, 62), slattop=(24, 24, 26), carbon=(30, 31, 33), edge=(52, 53, 56), glass=(26, 30, 35), mirror=(120, 128, 140), rim=(34, 35, 38), brass=(156, 122, 62), body=PAINT_GREY, shade=int(PAINT_GREY * .58))
AT = {n: (1300 + 44 * (i % 16), 1880 + 50 * (i // 16)) for i, n in enumerate(FLAT)}
def sw(n): return UV(*AT[n])
def uv_box(poly, b): q = np.array(poly); lo, hi = q.min(0), q.max(0); return lambda x, y: UV(b[0] + (b[2] - b[0]) * (x - lo[0]) / (hi[0] - lo[0]), b[3] - (b[3] - b[1]) * (y - lo[1]) / (hi[1] - lo[1]))
def round_uv(P): return lambda r, u: UV(P[0] + r * P[2], P[1] - u * P[2])
wheel_uv = round_uv(WHEEL); brake_uv = round_uv(BRAKE); plate_uv = lambda r, u: UV((FACE[0] + FACE[2]) / 2 + r * 78, (FACE[1] + FACE[3]) / 2 - u * 73)
_in = lambda b, u, v: UV(b[0] + 3 + (b[2] - b[0] - 6) * u, b[1] + 3 + (b[3] - b[1] - 6) * v)
def chrome_uv(k): return lambda a, s: _in(CHROME[k], np.clip(s, 0, 1), a)
case_uv = lambda k, s: _in(CASE, s, k); belt_uv = lambda a, s: _in(BELT, a, s); tread_uv = lambda a, s: _in(TREAD, a, s); wall_uv = lambda a, s: _in(WALL, a, s)
carb_uv = lambda x, y: _in(CARB, np.clip(x / .156 + .5, 0, 1), np.clip((.990 - y) / .044, 0, 1))

# ---- the badge on the tail's cap, from the picture given: px of that picture, 554 wide, its circle 277 in radius
BADGE = 554.; BADGE_SNAKE = (118, 40, 402, 502); BADGE_WORD = (50, 246, 502, 314); SNAKEP = (20, 1463, 427, 1713); WORDP = (440, 1465, 935, 1539)      # what is cut out of it, and where it lies (the snake on its side)
BADGE_NECK = [(196, 243), (300, 243), (314, 317), (242, 317)]            # the body behind the word
_word = lambda p: [(40 + x / 3, 230 + y / 3) for x, y in p]
WORD = [_word(p) for p in ([(62, 58), (232, 58), (248, 72), (248, 122), (188, 122), (188, 108), (107, 108), (107, 125), (232, 125), (248, 139), (248, 224), (234, 239), (60, 239), (43, 224), (43, 170), (103, 170), (103, 190), (188, 190), (188, 167), (60, 167), (43, 153), (43, 74)],
    [(262, 58), (331, 58), (331, 120), (423, 120), (423, 58), (491, 58), (491, 239), (423, 239), (423, 180), (331, 180), (331, 239), (262, 239)], [(503, 58), (707, 58), (707, 112), (564, 112), (564, 122), (697, 122), (697, 176), (564, 176), (564, 188), (705, 188), (705, 239), (503, 239)],
    [(720, 58), (790, 58), (790, 185), (904, 185), (904, 239), (720, 239)], [(907, 56), (1108, 56), (1126, 72), (1126, 132), (1113, 146), (1129, 162), (1129, 226), (1112, 241), (907, 241)], [(1131, 58), (1198, 58), (1248, 122), (1300, 58), (1376, 58), (1283, 176), (1283, 239), (1213, 239), (1213, 176)])]
def badge_picture(path): i = np.array(Image.open(path).convert('RGB')); return cv2.resize(i, (int(BADGE), int(BADGE)), interpolation=cv2.INTER_AREA) if i.shape[0] != int(BADGE) else i
def badge_snake(path):
    """the snake's outline, without the word over it"""
    import shapely
    g = cv2.cvtColor(badge_picture(path), cv2.COLOR_RGB2GRAY); y, x = np.mgrid[:len(g), :len(g)]; k = ((g > 70) & ((x - 277) ** 2 + (y - 277) ** 2 < 248 ** 2)).astype('u1'); k[246:315] = 0; cv2.fillPoly(k, [np.array(BADGE_NECK)], 1); k = cv2.morphologyEx(k, cv2.MORPH_CLOSE, np.ones((5, 5), 'u1'))
    c = max(cv2.findContours(k, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)[0], key=cv2.contourArea)[:, 0]; return shapely.Polygon(c).buffer(.6).simplify(1.5)
def snake_uv(x, y): a, b, c, d = BADGE_SNAKE; e, f, g, h = SNAKEP; return UV(e + (g - e) * (y - b) / (d - b), h - (h - f) * (x - a) / (c - a))
def word_uv(x, y): a, b, c, d = BADGE_WORD; e, f, g, h = WORDP; return UV(e + (g - e) * (x - a) / (c - a), f + (h - f) * (y - b) / (d - b))
def polished(i):
    """the picture's own metal, more like polished steel: paler lights, a little of its warm and blue left"""
    i = i.astype('f4'); l = i @ np.array([.30, .59, .11], 'f4'); t = np.clip((l - 30) / 175, 0, 1); v = 12 + 243 * t * t * (3 - 2 * t); return np.clip(v[..., None] * (.62 + .38 * i / np.maximum(l, 24)[..., None]), 0, 255)
def make(shade=None, badge=None):
    rgb = np.full((SIDE, SIDE, 3), float(PAINT_GREY), 'f4'); al = np.full((SIDE, SIDE), float(PAINT), 'f4')
    def sheet(kind, fn):
        s = cairo.ImageSurface(cairo.FORMAT_ARGB32, SIDE, SIDE); c = cairo.Context(s); c.set_antialias(cairo.ANTIALIAS_BEST); fn(c); s.flush()
        a = np.ndarray((SIDE, SIDE, 4), 'u1', s.get_data()).astype('f4'); w = a[..., 3:4] / 255; rgb[:] = a[..., 2::-1] + rgb * (1 - w); al[:] = kind * w[..., 0] + al * (1 - w[..., 0])
    def poly(c, p, f, close=True, sm=False):
        q = [f(*v) for v in p]; c.new_path(); [c.line_to(*v) for v in q]
        if close: c.close_path()
    def ramp(c, g, stops):
        for t, v in stops: v = v if hasattr(v, '__len__') else (v,) * 3; g.add_color_stop_rgb(t, *[q / 255 for q in v])
        c.set_source(g)
    def rect(c, b, m=0): c.rectangle(b[0] - m, b[1] - m, b[2] - b[0] + 2 * m, b[3] - b[1] + 2 * m)
    if shade is not None: rgb *= shade[..., None]
    def base(c):                                         # everything below the charts, and the two dark views' floors
        c.rectangle(0, 1450, SIDE, SIDE); c.rectangle(1640, 878, SIDE, SIDE); grey(c, 14); c.fill()
    sheet(DETAIL, base)
    def flat(kind): return lambda c: [(c.rectangle(AT[n][0] - 18, AT[n][1] - 18, 36, 36), c.set_source_rgb(*[q / 255 for q in (v if kind == DETAIL else (v,) * 3)]), c.fill()) for n, v in FLAT.items() if (not hasattr(v, '__len__')) == (kind == PAINT)]
    sheet(DETAIL, flat(DETAIL)); sheet(PAINT, flat(PAINT))
    # ---- the lines Leo wants: the doors and the hood, thin and soft
    def gaps(c):
        c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND)
        for w, a in ((5.5, .09), (1.9, .55)):
            for p, f in ((DOOR, side_px), (HOOD_SIDE, top_px)): poly(c, p, f, False); c.set_line_width(w); grey(c, 38, a); c.stroke()
    sheet(PAINT, gaps)
    # ---- glass: dark, lighter to the top, a pale band where the sky stands in it
    def glass(c):
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        for p, f, a, b in [(g, side_px, side_px(0, 1.05), side_px(0, .79)) for g in SIDE_GLASS] + [(over(WINDSCREEN), top_px, top_px(0, .25), top_px(0, .77)), (over(REAR_GLASS), top_px, top_px(0, -1.0), top_px(0, -1.77))]:
            poly(c, p, f); g = cairo.LinearGradient(*a, *b); ramp(c, g, ((0, (46, 53, 61)), (.45, (27, 31, 37)), (1, (15, 17, 20)))); c.fill_preserve(); c.set_line_width(7); grey(c, 12); c.stroke()
    sheet(DETAIL, glass)
    def trims(c):
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        for p, f in [(g, side_px) for g in SIDE_GLASS] + [(over(WINDSCREEN), top_px), (over(REAR_GLASS), top_px)]:   # a band just outside the glass
            q = cv2.UMat; poly(c, p, f); c.set_line_width(7.5); grey(c, 150); c.stroke()
        for p, f in [(g, side_px) for g in SIDE_GLASS] + [(over(WINDSCREEN), top_px), (over(REAR_GLASS), top_px)]: poly(c, p, f); c.set_line_width(2.2); grey(c, 30); c.stroke()
    sheet(DETAIL, trims)
    # ---- the hood's matt black, and the slots before the screen
    def hood(c):
        poly(c, BLACK_HOOD, top_px); c.line_to(*top_px(-.02, 2.03)); grey(c, 31); c.fill(); c.rectangle(top_px(0, 2.03)[0], 466, 478, 6); grey(c, 31); c.fill()
        for i in range(26):
            for k in range(1):
                x = .05 + i * .0165; a, b = top_px(x, .882 - .01 * (x / .4) ** 2), top_px(x, .830 - .01 * (x / .4) ** 2); c.move_to(*a); c.line_to(*b); c.set_line_width(3.2); grey(c, 6); c.stroke()
    sheet(DETAIL, hood)
    def bay(c): poly(c, BAY, top_px); c.set_line_width(5); grey(c, 10); c.stroke()
    sheet(DETAIL, bay)
    # ---- the nose: the grille's dark back, the net in the mouth
    def nose(c):
        poly(c, GRILLE, front_px); c.set_line_width(9); grey(c, 16); c.stroke_preserve(); grey(c, 7); c.fill()
        for i in range(9): x = .06 * i; c.move_to(*front_px(x, .655)); c.line_to(*front_px(x, .488)); c.set_line_width(3); grey(c, 20); c.stroke()
        c.save(); poly(c, over(NET), lambda x, y: (10 + x * 800, front_px(0, y)[1])); c.set_line_width(5); grey(c, 8); c.stroke_preserve(); grey(c, 7); c.fill_preserve(); c.clip()
        w = .022; s = w / math.sqrt(3)
        for lw, v in ((4.6, 20), (2.4, 104)):
            for j in range(-1, 9):
                for i in range(-1, 21):
                    x, y = (i + (j % 2) * .5) * w, .24 + j * 1.5 * s; poly(c, [(x + s * math.sin(math.pi / 3 * q), y + s * math.cos(math.pi / 3 * q)) for q in range(6)], lambda a, b: (10 + a * 800, 880 + (.80 - b) * 800)); c.set_line_width(lw); grey(c, v); c.stroke()
        c.restore()
    sheet(DETAIL, nose)
    # ---- the head lamps: a warm reflector, the big fluted lens, the smaller one inside it
    def heads(c):
        w = lambda a: (a, a * .90, a * .70); poly(c, HOUSING, front_px); c.set_line_width(4); grey(c, 10); c.stroke_preserve(); g = cairo.LinearGradient(front_px(.55, 0)[0], 0, front_px(.90, 0)[0], 0); ramp(c, g, ((0, w(60)), (.18, w(150)), (.34, w(100)), (.55, w(215)), (1, w(130)))); c.fill()
        c.save(); poly(c, HOUSING, front_px); c.clip()
        for i in range(40): x = front_px(.55 + i * .0090, 0)[0]; c.rectangle(x, front_px(0, .66)[1], 1.6, 145); c.set_source_rgba(.05, .04, .02, .30); c.fill()
        for (x, y, r_), hot in ((INNER, .72), (HEAD, 1.)):
            X, Y = front_px(x, y); R = r_ * 800; oval(c, X, Y, R * 1.10, R * 1.10); c.set_source_rgb(*[v / 255 for v in w(52)]); c.fill(); oval(c, X, Y, R * 1.03, R * 1.03); c.set_source_rgb(*[v / 255 for v in w(150 * hot + 40)]); c.fill()
            g = cairo.RadialGradient(X, Y, 1, X, Y, R); ramp(c, g, [(t, [min(255, v * hot) for v in q]) for t, q in ((0, (255, 255, 246)), (.45, (255, 250, 230)), (.72, (255, 238, 200)), (.90, (232, 200, 150)), (1, (150, 122, 84)))]); oval(c, X, Y, R * .96, R * .96); c.fill(); c.save(); oval(c, X, Y, R * .96, R * .96); c.clip()
            for i in range(-9, 10): c.rectangle(X + i * R / 9, Y - R, R / 26, 2 * R); c.set_source_rgba(.30, .22, .12, .30); c.fill(); c.rectangle(X + i * R / 9 + R / 24, Y - R, R / 30, 2 * R); c.set_source_rgba(1, 1, .94, .45); c.fill()
            for v in (-.5, .5): c.rectangle(X - R, Y + v * R, 2 * R, R / 22); c.set_source_rgba(.30, .22, .12, .40); c.fill()
            c.restore()
        c.restore(); c.new_path(); x = front_px(.5512, 0)[0]; c.rectangle(x - 5, front_px(0, .656)[1], 12, 136); grey(c, 12); c.fill()
    sheet(DETAIL, heads)
    # ---- the tail's black panel, satin
    def panel(c):
        poly(c, PANEL, rear_px); c.set_line_width(4); grey(c, 14); c.stroke_preserve(); g = cairo.LinearGradient(0, rear_px(0, .70)[1], 0, rear_px(0, .49)[1]); ramp(c, g, ((0, 24), (.35, 33), (.62, 60), (.78, 44), (1, 20))); c.fill()
        x0, y0 = rear_px(0, .686); x1, y1 = rear_px(.505, .517); c.rectangle(x0 - 4, y0, x1 - x0 + 4, y1 - y0); grey(c, 9); c.fill()      # a fine mesh behind the slats
        for i in range(int((x1 - x0) / 7) + 1):
            for j in range(int((y1 - y0) / 6) + 1): oval(c, x0 + 7 * i + 3.5 * (j % 2), y0 + 3 + 6 * j, 1.9, 1.7); grey(c, 38); c.fill()
        for k, v in ((9, 60), (6.5, 14)): X, Y = rear_px(0, .7045); oval(c, X, Y, k, k); grey(c, v); c.fill()
    sheet(DETAIL, panel)
    def recess(c): poly(c, over(PLATE), lambda x, y: (830 + x * 800, rear_px(0, y)[1])); c.set_line_width(2.5); grey(c, 40, .5); c.stroke()
    sheet(PAINT, recess)
    # ---- the tail lamp's lens: prisms over three bulbs
    x0, y0, x1, y1 = LENS; W, H = x1 - x0, y1 - y0; X, Y = np.meshgrid((np.arange(W) + .5) / W, (np.arange(H) + .5) / H); e = np.max([np.exp(-(((X - .5) * W / H / .30) ** 2 + ((Y - b) / .17) ** 2)) for b in (.27, .73)], 0); s = 9.
    u, v = (X * W / s) % 1, (Y * H / s) % 1; f = np.where(v < np.minimum(u, 1 - u), 1., np.where(1 - v < np.minimum(u, 1 - u), -.75, np.where(u < .5, .30, -.35))); r = np.random.default_rng(3).random((40, 40))[(Y * H // s).astype(int), (X * W // s).astype(int)]
    g = (.60 + .40 * (1 - Y) + .28 * f * (.5 + .5 * r)) * (1 + .5 * e); I = np.array([122, 7, 11.]) * g[..., None] + np.array([230, 60, 46.]) * (.34 * e ** 1.5 + .12 * (r > .93) * (f > .5))[..., None]; I[np.abs(Y - .5) < .008] *= .35
    rim = np.minimum(np.minimum(X, 1 - X) * W, np.minimum(Y, 1 - Y) * H); I *= np.clip(rim / 9, .35, 1)[..., None]; rgb[y0 - 4:y1 + 4, x0 - 4:x1 + 4] = np.pad(I.clip(0, 255), ((4, 4), (4, 4), (0, 0)), mode='edge')
    # ---- round lamps
    def lamp(c, P, warm):
        x, y, R = P; oval(c, x, y, R + 5, R + 5); grey(c, 26); c.fill(); g = cairo.RadialGradient(x, y - R * .1, 2, x, y, R); col = lambda a: (a, a * (.95 if warm else 1), a * (.80 if warm else 1)); ramp(c, g, ((0, col(255)), (.22, col(250)), (.50, col(196)), (.82, col(142)), (.93, col(210)), (1, col(90)))); oval(c, x, y, R, R); c.fill()
        c.save(); oval(c, x, y, R * .95, R * .95); c.clip()
        for i in range(-12, 13): q = x + i * R / 12; c.rectangle(q, y - R, R / 30, 2 * R); c.set_source_rgba(1, 1, .95, .30); c.fill(); c.rectangle(q + R / 24, y - R, R / 36, 2 * R); c.set_source_rgba(.15, .13, .10, .25); c.fill()
        for i in (-.45, 0, .45): c.rectangle(x - R, y + i * R, 2 * R, R / 40); c.set_source_rgba(.2, .18, .14, .35); c.fill()
        c.restore()
    sheet(DETAIL, lambda c: (lamp(c, FOGP, False)))
    def amber(c): rect(c, AMBER, 3); c.set_source_rgb(.18, .02, .02); c.fill(); g = cairo.LinearGradient(0, AMBER[1], 0, AMBER[3]); ramp(c, g, ((0, (120, 12, 14)), (.4, (205, 36, 30)), (1, (96, 6, 10)))); rect(c, AMBER, -3); c.fill()
    sheet(DETAIL, amber)
    # ---- the floor: dark plates with ribs, bolts and the tunnel's shade
    def floor(c):
        b = UNDER; rect(c, b, 3); grey(c, 30); c.fill(); w, h = b[2] - b[0], b[3] - b[1]
        c.rectangle(b[0] - 3, b[1] - 3, w * .13, h + 6); grey(c, 17); c.fill()
        for k in (.18, .34, .50, .66, .82): c.rectangle(b[0] + w * .13, b[1] + h * k, w, 2); grey(c, 13); c.fill(); c.rectangle(b[0] + w * .13, b[1] + h * k + 2, w, 1.4); grey(c, 52); c.fill()
        for k in (.42, .62): c.rectangle(b[0] + w * k, b[1], 5, h); grey(c, 40); c.fill(); c.rectangle(b[0] + w * k + 5, b[1], 1.6, h); grey(c, 14); c.fill()
        for i in range(10):
            for k in (.20, .56): oval(c, b[0] + w * k, b[1] + h * (.06 + .098 * i), 1.8, 1.8); grey(c, 70); c.fill()
    sheet(DETAIL, floor)
    # ---- the wheel: satin black with a brighter lip; the spokes' edges catch the light
    def wheel(c):
        x, y, R = WHEEL; c.save(); c.translate(x, y); c.scale(R, R); K = 1 / .250
        for r_, v in ((1.05, 20), (1.035, 74), (1.0, 104), (.975, 58), (.955, 40), (.87, 30)): oval(c, 0, 0, r_, r_); grey(c, v); c.fill()
        oval(c, 0, 0, .856, .856); g = cairo.LinearGradient(-.5, -.7, .5, .7); ramp(c, g, ((0, 74), (.5, 56), (1, 44))); c.fill()
        for k in range(20): a = math.pi / 10 * k + .157; oval(c, .912 * math.cos(a), .912 * math.sin(a), .014, .014); grey(c, 120); c.fill()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        for k in range(10):
            t = 2 * math.pi * (k + .5) / 10; c.new_path(); [c.line_to(r * K * math.cos(t + s), -r * K * math.sin(t + s)) for r, s in ((.205, -.225), (.205, .225), (.084, .165), (.084, -.165))]; c.close_path(); c.set_line_width(.050); grey(c, 96); c.stroke_preserve(); c.set_line_width(.018); grey(c, 150); c.stroke_preserve(); grey(c, 14); c.fill()
        oval(c, 0, 0, .30, .30); grey(c, 52); c.fill(); oval(c, 0, 0, .29, .29); c.set_line_width(.012); grey(c, 96); c.stroke()
        for k in range(5): a = 2 * math.pi * k / 5 - math.pi / 2; q = (.215 * math.cos(a), .215 * math.sin(a)); oval(c, *q, .042, .042); grey(c, 20); c.fill(); oval(c, *q, .030, .030); grey(c, 150); c.fill()
        c.restore(); x, y, q = BRAKE; oval(c, x, y, q + 4, q + 4); grey(c, 14); c.fill(); oval(c, x, y, q * .97, q * .97); grey(c, 118); c.fill()
        for i in range(14): r = q * (.45 + .50 * i / 14); oval(c, x, y, r, r); c.set_line_width(1); grey(c, 146 if i % 2 else 100); c.stroke()
        for k in range(24):
            for r_ in (.58, .72, .86): t = 2 * math.pi * k / 24 + r_ * 2; oval(c, x + q * r_ * math.cos(t), y + q * r_ * math.sin(t), 2, 2); grey(c, 34); c.fill()
        oval(c, x, y, q * .42, q * .42); grey(c, 32); c.fill(); c.new_path(); c.arc(x, y, q, math.radians(-36), math.radians(36)); c.arc_negative(x, y, q * .55, math.radians(32), math.radians(-32)); c.close_path(); c.set_source_rgb(.30, .31, .33); c.fill()
        x, y, q = HUBP; oval(c, x, y, q + 3, q + 3); grey(c, 40); c.fill(); oval(c, x, y, q, q); g = cairo.LinearGradient(x - q, y - q, x + q, y + q); ramp(c, g, ((0, 110), (.5, 62), (1, 40))); c.fill(); oval(c, x, y, q * .7, q * .7); c.set_line_width(2); grey(c, 130); c.stroke()
    sheet(DETAIL, wheel)
    # ---- caps, pulley, vent, throttle plate
    def rounds(c):
        x, y, q = PULLEY; oval(c, x, y, q + 4, q + 4); grey(c, 60); c.fill()
        for r_, v in ((1, 170), (.86, 60), (.80, 196), (.40, 90), (.34, 214), (.16, 50)): oval(c, x, y, q * r_, q * r_); grey(c, v); c.fill()
        for k in range(48): a = 2 * math.pi * k / 48; c.move_to(x + q * .9 * math.cos(a), y + q * .9 * math.sin(a)); c.line_to(x + q * math.cos(a), y + q * math.sin(a)); c.set_line_width(2.4); grey(c, 40); c.stroke()
        for k in range(6): a = 2 * math.pi * k / 6; oval(c, x + q * .58 * math.cos(a), y + q * .58 * math.sin(a), q * .11, q * .11); grey(c, 34); c.fill()
        x, y, q = CAPP; oval(c, x, y, q + 4, q + 4); grey(c, 14); c.fill()      # the cap: black, a polished ring in its edge
        for r_, v in ((1, 26), (.965, 206), (.915, 120), (.90, 9)): oval(c, x, y, q * r_, q * r_); grey(c, v); c.fill()
        g = cairo.LinearGradient(x - q * .5, y - q * .6, x + q * .5, y + q * .6); ramp(c, g, ((0, 34), (.45, 13), (1, 9))); oval(c, x, y, q * .88, q * .88); c.fill()
        x, y, q = VENTP; oval(c, x, y, q + 4, q + 4); grey(c, 20); c.fill()
        for r_, v in ((1, 36), (.95, 110), (.86, 24)): oval(c, x, y, q * r_, q * r_); grey(c, v); c.fill()
        c.save(); oval(c, x, y, q * .80, q * .80); c.clip()
        for i in range(-5, 6): c.rectangle(x - q, y + i * q * .17, 2 * q, q * .075); grey(c, 84); c.fill()
        c.restore(); x, y, q = FLAP; oval(c, x, y, q + 4, q + 4); grey(c, 5); c.fill(); g = cairo.LinearGradient(0, y - q, 0, y + q); ramp(c, g, ((0, 6), (.46, 34), (.5, 70), (.54, 20), (1, 10))); oval(c, x, y, q, q); c.fill(); c.rectangle(x - q, y - q * .07, 2 * q, q * .14); grey(c, 146); c.fill(); [(oval(c, x + a * q, y, q * .09, q * .09), c.set_source_rgb(.72, .56, .26), c.fill()) for a in (-.4, .4)]
    sheet(DETAIL, rounds)
    # ---- polished metal: the sky, a dark horizon, the ground (k: 0 the right side, .25 the top)
    def metal(c):
        for n, b in CHROME.items():
            g = cairo.LinearGradient(0, b[1], 0, b[3]); d = .52 if n == 'dark' else 1; ramp(c, g, [(t, v * d) for t, v in ((0, 34), (.04, 92), (.10, 176), (.17, 122), (.25, 226), (.33, 122), (.40, 176), (.46, 92), (.5, 34), (.56, 62), (.66, 118), (.75, 74), (.84, 118), (.94, 62), (1, 34))]); rect(c, b, 3); c.fill()
        b = CASE; g = cairo.LinearGradient(0, b[1], 0, b[3]); ramp(c, g, ((0, 40), (.06, 84), (.13, 62), (.20, 168), (.27, 82), (.34, 196), (.42, 150), (.5, 222), (.58, 150), (.66, 196), (.73, 82), (.80, 168), (.87, 62), (.94, 84), (1, 40))); rect(c, b, 3); c.fill()
        for i in range(5):
            x = b[0] + (b[2] - b[0]) * (.06 + .22 * i); c.rectangle(x - 7, b[1] - 3, 5, b[3] - b[1] + 6); grey(c, 52, .75); c.fill(); c.rectangle(x - 2, b[1] - 3, 8, b[3] - b[1] + 6); grey(c, 255, .6); c.fill(); c.rectangle(x + 6, b[1] - 3, 4, b[3] - b[1] + 6); grey(c, 60, .65); c.fill()
        for i in range(9):
            for v in (.05, .95): x = b[0] + (b[2] - b[0]) * (.06 + .11 * i); y = b[1] + (b[3] - b[1]) * v; oval(c, x, y, 7, 6); grey(c, 40); c.fill(); oval(c, x - 1, y - 1, 4.5, 4); grey(c, 236); c.fill()
        b = FACE; g = cairo.LinearGradient(b[0], b[1], b[2], b[3]); ramp(c, g, ((0, 236), (.45, 170), (.6, 214), (1, 120))); rect(c, b, 3); c.fill(); x, y = (b[0] + b[2]) / 2, (b[1] + b[3]) / 2
        for r_, v in ((44, 80), (40, 210), (30, 120)): oval(c, x, y, r_, r_); grey(c, v); c.fill()
        for k in range(12): a = 2 * math.pi * k / 12; q = (x + 64 * math.cos(a), y + 56 * math.sin(a)); oval(c, *q, 6, 6); grey(c, 44); c.fill(); oval(c, q[0] - 1, q[1] - 1, 3.6, 3.6); grey(c, 240); c.fill()
        b = BELT; rect(c, b, 3); grey(c, 22); c.fill()
        for i in range(80): x = b[0] + 5 * i; c.rectangle(x, b[1] - 3, 2.4, b[3] - b[1] + 6); grey(c, 44); c.fill()
        b = CARB; g = cairo.LinearGradient(0, b[1], 0, b[3]); ramp(c, g, ((0, 170), (.3, 130), (.6, 104), (1, 60))); rect(c, b, 3); c.fill(); r = np.random.default_rng(9)
        for i in range(26): x, y, w, h = b[0] + r.random() * 180, b[1] + 6 + r.random() * 80, 8 + r.random() * 26, 6 + r.random() * 18; rounded(c, x, y, x + w, y + h, 3); grey(c, 34 + 150 * r.random()); c.fill()
        for x, y in ((40, 30), (150, 34), (70, 76), (128, 78)): oval(c, b[0] + x, b[1] + y, 9, 9); c.set_source_rgb(.74, .57, .26); c.fill(); oval(c, b[0] + x, b[1] + y, 4, 4); grey(c, 40); c.fill()
    sheet(DETAIL, metal)
    # ---- the tyre
    def tyre(c):
        b = TREAD; rect(c, b, 4); grey(c, 28); c.fill(); n = 8
        for i in range(n + 1):
            x = b[0] + (b[2] - b[0]) * i / n
            for a, d, s in ((0, .27, 14), (.31, .49, -10), (.51, .69, 10), (.73, 1, -14)): c.move_to(x, b[1] + (b[3] - b[1]) * a); c.line_to(x + s, b[1] + (b[3] - b[1]) * d); c.set_line_width(4); grey(c, 8); c.stroke()
        for v in (.29, .5, .71): c.rectangle(b[0] - 4, b[1] + (b[3] - b[1]) * (v - .016), b[2] - b[0] + 8, (b[3] - b[1]) * .032); grey(c, 6); c.fill()
        b = WALL; rect(c, b, 4); grey(c, 27); c.fill()
        for v, q, w in ((.06, 15, 5), (.12, 46, 2), (.30, 40, 2), (.34, 16, 2), (.72, 42, 2), (.88, 14, 3), (.95, 52, 3)): c.rectangle(b[0] - 4, b[1] + (b[3] - b[1]) * v, b[2] - b[0] + 8, w); grey(c, q); c.fill()
    sheet(DETAIL, tyre)
    if badge:                                            # the badge's own picture: the snake, the word taken out of it; and the word
        i = badge_picture(badge); hole = np.zeros(i.shape[:2], 'u1'); [cv2.fillPoly(hole, [np.array(w).round().astype(int)], 1) for w in WORD]; bare = cv2.inpaint(i, cv2.dilate(hole, np.ones((5, 5), 'u1')), 4, cv2.INPAINT_TELEA)
        a, b, c_, d = BADGE_SNAKE; e, f, g, h = SNAKEP; rgb[f:h, e:g] = cv2.resize(cv2.rotate(polished(bare)[b:d, a:c_], cv2.ROTATE_90_COUNTERCLOCKWISE), (g - e, h - f), interpolation=cv2.INTER_AREA).clip(0, 255); al[f:h, e:g] = DETAIL
        a, b, c_, d = BADGE_WORD; e, f, g, h = WORDP; rgb[f:h, e:g] = (cv2.dilate(cv2.resize(polished(i)[b:d, a:c_], (g - e, h - f), interpolation=cv2.INTER_CUBIC), np.ones((2, 2), 'u1')) * 1.25).clip(0, 255)      # its thin rim a little bolder, to read from the chase camera
        al[f:h, e:g] = DETAIL
    rgb[:] += np.random.default_rng(7).normal(0, .5, rgb.shape[:2])[..., None]
    return Image.fromarray(np.dstack([np.clip(rgb, 0, 255), al]).round().astype('u1'), 'RGBA')
def small_tga(hd):
    """the 512 picture the game reads, as a car00.tga: 32 bits, top row last"""
    a = np.array(hd).astype('f4'); f = SIDE // SMALL; s = a.reshape(SMALL, f, SMALL, f, 4).mean((1, 3)); s[..., 3] = np.where(s[..., 3] < 186, PAINT, DETAIL); s = s.round().astype('u1')
    return bytes([0, 0, 2, 0, 0, 0, 0, 0, 0, 0, 0, 0, SMALL & 255, SMALL >> 8, SMALL & 255, SMALL >> 8, 32, 0]) + s[::-1][..., [2, 1, 0, 3]].tobytes()
