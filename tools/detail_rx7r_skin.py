"""rx7r: its texture at 2048 x 2048, all of it drawn anew, for tools/detail_rx7r.py.

px of the 2048 sheet, y down.  The body looks at four charts in metres (side, top, front, rear), drawn from the car itself, so
the panels' lines come from the panels' own edges and go on from chart to chart; every other part has a picture or a swatch of
its own.  The far models use the same charts."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import rounded, oval, grey, tga_of as _tga
SIDE=2048; PAINT,DETAIL=117,255; PAINT_GREY=203
def px(x,y): return np.array([x/SIDE,1-y/SIDE])
# ---- the charts: px a metre, and where a point of the car is
LONG,WIDE=450.,640.
CHART=dict(side=lambda p:(8+(2.25+p[2])*LONG,8+(.52-p[1])*LONG),top=lambda p:(8+(2.25+p[2])*LONG,572+abs(p[0])*LONG),
           front=lambda p:(8+abs(p[0])*WIDE,1042+(.24-p[1])*WIDE),rear=lambda p:(672+abs(p[0])*WIDE,1042+(.24-p[1])*WIDE))
ROOM=dict(side=(0,0,2046,563),top=(0,564,2046,1036),front=(0,1037,664,1652),rear=(665,1037,1332,1652))
def chart(n):
    """the chart for a face that looks this way"""
    return 'side' if abs(n[0])>.66 else 'front' if n[2]>.62 else 'rear' if n[2]<-.62 else 'top'
# ---- the pictures' places
NET=(1345,1050,1965,1340); NET_M=.5                         # metres across
WHEEL=(1500,1500,140); DISC=(1760,1470,98); TREAD=(1884,1364,2036,1484); WALL=(1884,1504,2036,1640)
BADGE=(12,1668,332,1922); STICKER=(348,1668,668,1828); RX7=(348,1844,668,1906); MAZDA=(348,1922,668,1984)
LENSES=dict(TAIL_R=(762,1752,80),TAIL_A=(932,1752,80),HEAD=(1102,1752,80)); BOWL=(1200,1668,1420,1848); POP=(1444,1668,1764,1828); LED=(1444,1844,1764,1892); FOG=(1444,1908,1764,1964); MARK=(1444,1980,1764,2030)
LENS=(8,1938,328,2042); SMOKE=(690,1858,1190,1940)              # the clear cover of a headlamp, the dark one of the tail lamps
SWATCH={n:(706+36*i,1960) for i,n in enumerate(('dark','rubber','chrome','steel','black','satin','gloss','glass','body','alloy','alloy2','seat','trim','red'))}; SW=30
COLOUR=dict(dark=(7,7,8),rubber=(24,24,25),chrome=(206,208,214),steel=(120,121,126),black=(19,19,20),satin=(36,36,38),gloss=(9,9,11),glass=(20,22,26),alloy=(202,204,209),alloy2=(150,152,158),seat=(44,44,48),trim=(14,14,15),red=(170,12,16))
LINES=((3.4,42,.52),(9.,42,.07)); GREY=42                     # a panel's line: how wide in the side's px, grey, how strong; thin and soft, as on the other cars
REPEATER=(.82,-.19,.040,.017)                                 # the fender's small amber lamp: z, y, half its length and height
VENT=[(.863,-.317),(.873,-.320),(.880,-.338),(.881,-.358),(.877,-.385),(.866,-.415),(.850,-.441),(.827,-.463),(.803,-.476),(.787,-.480),(.786,-.473),(.798,-.463),(.816,-.450),(.833,-.432),(.846,-.411),(.855,-.388),(.860,-.365),(.862,-.342)]          # the slot behind the front wheel, from the side: z, y
def emblem_of(path):
    """the badge with nothing where the picture is white, inside its ring as well as round it"""
    a=np.array(Image.open(path).convert('RGB')).astype('f4'); w=(a.min(2)>=251).astype('u1'); n,l,s,_=cv2.connectedComponentsWithStats(w,connectivity=4); keep=np.ones(w.shape,'f4')
    for i in range(1,n):
        x,y,bw,bh,ar=s[i]
        if ar>.012*w.size or (x==0 or y==0 or x+bw==w.shape[1] or y+bh==w.shape[0]) and ar>40: keep[l==i]=0
    keep=cv2.GaussianBlur(cv2.erode(keep,np.ones((3,3))),(0,0),.8); y,x=np.nonzero(keep>.5); b=slice(y.min(),y.max()+1),slice(x.min(),x.max()+1); return a[b],keep[b]
def make(lines,badge=None,which='doors-hood'):
    """lines: chart -> [runs of the car's points] to draw"""
    rgb=np.full((SIDE,SIDE,3),20,'f4'); al=np.full((SIDE,SIDE),float(DETAIL),'f4'); rnd=np.random.default_rng(3)
    for n,(a,b,c,d) in ROOM.items(): rgb[b:d,a:c]=PAINT_GREY; al[b:d,a:c]=PAINT
    Y=np.arange(SIDE,dtype='f4'); shade=lambda y:PAINT_GREY*np.interp(y,(-.62,-.45,-.15),(.84,.94,1.))          # the sills a little darker, as on the game's cars
    for n,s,top,y0 in(('side',LONG,8,.52),('front',WIDE,1042,.24),('rear',WIDE,1042,.24)): a,b,c,d=ROOM[n]; rgb[b:d,a:c]=shade(y0-(Y[b:d]-top)/s)[:,None,None]
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.set_antialias(cairo.ANTIALIAS_BEST); s.c.set_line_join(cairo.LINE_JOIN_ROUND); s.c.set_line_cap(cairo.LINE_CAP_ROUND)
    def sheet(kind,fn):
        L=Layer(); fn(L.c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    def rad(c,X,Y,R,stops,fx=0,fy=0): g=cairo.RadialGradient(X+fx*R,Y+fy*R,0,X,Y,R); [g.add_color_stop_rgb(t,*[v/255 for v in(q if hasattr(q,'__len__') else(q,q,q))]) for t,q in stops]; c.set_source(g)
    def lin(c,x0,y0,x1,y1,stops): g=cairo.LinearGradient(x0,y0,x1,y1); [g.add_color_stop_rgb(t,*[v/255 for v in(q if hasattr(q,'__len__') else(q,q,q))]) for t,q in stops]; c.set_source(g)
    def path(c,pts,close=False): c.new_path(); [c.line_to(*p) for p in pts]; close and c.close_path()
    col=lambda c,v,a=1.:c.set_source_rgba(*[u/255 for u in v],a)
    # 1. the panels' lines
    def panels(c):
        for n,runs in lines.items():
            a,b,q,d=ROOM[n]; c.save(); c.rectangle(a,b,q-a,d-b); c.clip(); k=1. if n in('side','top') else WIDE/LONG
            for w,g,s in LINES:
                for r in runs: path(c,[CHART[n](p) for p in r]); c.set_line_width(w*k); c.set_source_rgba(g/255,g/255,g/255,s); c.stroke()
            c.restore()
    if which!='none': sheet(None,panels)
    # 2. on the flat: the fender's lamp; the vent's slot, which the near model has cut
    def flank(c):
        path(c,[CHART['side']((0,y,z)) for z,y in VENT],True); grey(c,9); c.fill(); z,y,a,b=REPEATER; X,Y_=CHART['side']((0,y,z)); a*=LONG; b*=LONG
        oval(c,X,Y_,a+1.6,b+1.6); grey(c,40); c.fill(); lin(c,X,Y_-b,X,Y_+b,((0,(255,196,84)),(.45,(236,140,22)),(1,(150,74,6)))); oval(c,X,Y_,a,b); c.fill()
        for i in range(-5,6): c.move_to(X+i*3.1,Y_-b*.7); c.line_to(X+i*3.1,Y_+b*.7); c.set_line_width(.9); col(c,(120,60,0),.5); c.stroke()
    sheet(DETAIL,flank)
    # 3. the front's net: black hexagons, close together
    def net(c):
        x0,y0,x1,y1=NET; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); grey(c,5); c.fill(); c.save(); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.clip(); m=(x1-x0)/NET_M; w=.0165*m; e=w/math.sqrt(3)
        for wide,v in((.0052*m,24),(.0030*m,74),(.0010*m,118)):
            for j in range(-1,int((y1-y0)/(1.5*e))+2):
                for i in range(-1,int((x1-x0)/w)+2):
                    x,y=x0+(i+(j%2)*.5)*w,y0+j*1.5*e; path(c,[(x+e*math.sin(math.pi/3*k),y+e*math.cos(math.pi/3*k)) for k in range(6)],True); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore()
    sheet(DETAIL,net)
    # 4. lamps
    def tails(c):                                  # pressed glass: small squares, a dark cross of lines round each, a lit bar in it
        for n,dark,mid,lit,hot in(('TAIL_R',(44,0,2),(150,7,11),(216,24,24),(255,104,84)),('TAIL_A',(92,40,0),(200,112,10),(246,172,40),(255,232,150))):
            X,Y_,R=LENSES[n]; oval(c,X,Y_,R+4,R+4); col(c,dark); c.fill(); c.save(); oval(c,X,Y_,R,R); c.clip(); rad(c,X,Y_,R*1.15,((0,lit),(.35,mid),(.8,mid),(1,dark)),-.18,-.10); c.paint(); s=R/8.
            for i in range(-9,10):
                for j in range(-9,10):
                    x,y=X+i*s,Y_+j*s; v=rnd.random(); c.rectangle(x-s*.36,y-s*.16,s*.72,s*.24); col(c,lit,.35+.5*v); c.fill(); c.rectangle(x-s*.36,y+s*.12,s*.72,s*.2); col(c,dark,.45); c.fill()
                    if v>.90: c.rectangle(x-s*.24,y-s*.13,s*.40,s*.14); col(c,hot,.8); c.fill()
            for i in range(-9,10):
                for a in((X+(i+.5)*s,Y_-R,X+(i+.5)*s,Y_+R),(X-R,Y_+(i+.5)*s,X+R,Y_+(i+.5)*s)): c.move_to(*a[:2]); c.line_to(*a[2:]); c.set_line_width(s*.20); col(c,dark,.85); c.stroke()
            oval(c,X-R*.34,Y_-R*.44,R*.26,R*.10); c.set_source_rgba(1,1,1,.42); c.fill(); c.restore(); oval(c,X,Y_,R*.965,R*.965); c.set_line_width(R*.07); col(c,(58,58,62)); c.stroke(); oval(c,X,Y_,R*.92,R*.92); c.set_line_width(R*.025); col(c,(12,2,2)); c.stroke()
    sheet(DETAIL,tails)
    def head(c):                                   # a projector: bright ring, dark mirror, the lens in it
        X,Y_,R=LENSES['HEAD']; oval(c,X,Y_,R+4,R+4); grey(c,150); c.fill(); rad(c,X,Y_,R,((0,236),(.30,196),(.46,64),(.62,46),(.80,92),(.93,150),(1,96))); oval(c,X,Y_,R,R); c.fill(); c.save(); oval(c,X,Y_,R*.9,R*.9); c.clip()
        for k in range(28): t=2*math.pi*k/28; c.move_to(X+R*.5*math.cos(t),Y_+R*.5*math.sin(t)); c.line_to(X+R*math.cos(t),Y_+R*math.sin(t)); c.set_line_width(R*.03); c.set_source_rgba(1,1,1,.16 if k%2 else .05); c.stroke()
        c.restore(); oval(c,X,Y_,R*.48,R*.48); grey(c,20); c.fill(); rad(c,X,Y_,R*.42,((0,(250,252,255)),(.30,(196,210,226)),(.70,(92,108,130)),(1,(34,42,54))),-.16,-.20); oval(c,X,Y_,R*.42,R*.42); c.fill(); oval(c,X-R*.15,Y_-R*.18,R*.13,R*.08); c.set_source_rgba(1,1,1,.95); c.fill()
        x0,y0,x1,y1=BOWL; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); lin(c,x0,y0,x1,y1,((0,30),(.35,74),(.6,52),(1,24))); c.fill()
        for i in range(15): x=x0+(x1-x0)*i/14; c.move_to(x,y0); c.line_to(x+10,y1); c.set_line_width(1.2); c.set_source_rgba(1,1,1,.055); c.stroke()
    sheet(DETAIL,head)
    def pop(c):                                    # the raised lamp's front: a rounded sealed beam in a dark frame
        x0,y0,x1,y1=POP; w,h=x1-x0,y1-y0; c.rectangle(x0-4,y0-4,w+8,h+8); grey(c,17); c.fill(); a,b,d,e=x0+w*.10,y0+h*.13,x1-w*.10,y1-h*.17
        rounded(c,a-6,b-6,d+6,e+6,30); grey(c,52); c.fill(); rounded(c,a-2,b-2,d+2,e+2,27); grey(c,128); c.fill(); c.save(); rounded(c,a+2,b+2,d-2,e-2,24); c.clip(); X,Y_=(a+d)/2,(b+e)/2; c.save(); c.translate(X,Y_); c.scale(1,.56); rad(c,0,0,w*.45,((0,(255,255,252)),(.20,(238,242,246)),(.50,(178,186,196)),(.8,(128,136,148)),(1,(92,98,110)))); c.paint(); c.restore()
        for i in range(17): x=a+(d-a)*i/16; c.move_to(x,b); c.line_to(x,e); c.set_line_width(2.2); col(c,(80,88,100),.42); c.stroke(); c.move_to(x+3,b); c.line_to(x+3,e); c.set_line_width(1.6); c.set_source_rgba(1,1,1,.42); c.stroke()
        for i in range(1,4): y=b+(e-b)*i/4; c.move_to(a,y); c.line_to(d,y); c.set_line_width(1.8); col(c,(80,88,100),.35); c.stroke()
        oval(c,X,Y_,w*.055,w*.050); c.set_source_rgba(1,1,1,.95); c.fill(); path(c,[(a+20,b),(a+70,b),(a+36,e),(a-14,e)],True); c.set_source_rgba(1,1,1,.20); c.fill(); c.restore()
    sheet(DETAIL,pop)
    def strips(c):
        x0,y0,x1,y1=LED; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); col(c,(30,0,2)); c.fill(); lin(c,x0,y0,x0,y1,((0,(130,6,10)),(.4,(216,20,22)),(1,(96,4,8)))); c.rectangle(x0,y0+3,x1-x0,y1-y0-6); c.fill()          # the third brake light, the same squares
        s=8.
        for i in range(int((x1-x0)/s)+1): c.move_to(x0+i*s,y0); c.line_to(x0+i*s,y1); c.set_line_width(1.5); col(c,(36,0,2),.85); c.stroke()
        for j in range(int((y1-y0)/s)+1): c.move_to(x0,y0+j*s); c.line_to(x1,y0+j*s); c.set_line_width(1.5); col(c,(36,0,2),.85); c.stroke()
        x0,y0,x1,y1=FOG; w,h=x1-x0,y1-y0; c.rectangle(x0-4,y0-4,w+8,h+8); lin(c,x0,y0,x0,y1,((0,(214,34,34)),(.45,(168,12,16)),(1,(84,2,8)))); c.fill()          # the bumper's lamp: red, a white one in it
        for i in range(40): c.move_to(x0+i*8.2,y0); c.line_to(x0+i*8.2,y1); c.set_line_width(1.4); col(c,(60,0,4),.55); c.stroke()
        rounded(c,x0+w*.10,y0+h*.24,x0+w*.56,y0+h*.82,14); col(c,(70,20,20)); c.fill(); lin(c,x0,y0,x0,y1,((.2,(250,250,250)),(.55,(196,198,202)),(.9,(132,134,140)))); rounded(c,x0+w*.11,y0+h*.29,x0+w*.55,y0+h*.77,12); c.fill()
        for i in range(17): x=x0+w*(.125+.026*i); c.move_to(x,y0+h*.3); c.line_to(x,y0+h*.76); c.set_line_width(1.2); col(c,(110,112,120),.55); c.stroke()
        x0,y0,x1,y1=MARK; w,h=x1-x0,y1-y0; c.rectangle(x0-4,y0-4,w+8,h+8); lin(c,x0,y0,x0,y1,((0,(230,44,40)),(.45,(188,16,18)),(1,(96,4,8)))); c.fill()
        for i in range(36): c.move_to(x0+i*9,y0); c.line_to(x0+i*9+9,y1); c.move_to(x0+i*9+9,y0); c.line_to(x0+i*9,y1); c.set_line_width(1.2); col(c,(70,0,4),.5); c.stroke()
    sheet(DETAIL,strips)
    # 5. wheels: the far ones' picture, the disc, the tyre
    def wheels(c):
        X,Y_,R=WHEEL; c.rectangle(X-150,Y_-148,300,296); grey(c,20); c.fill(); c.save(); c.translate(X,Y_); c.scale(R,R); oval(c,0,0,.80,.80); grey(c,205); c.fill(); oval(c,0,0,.745,.745); grey(c,14); c.fill(); oval(c,0,0,.50,.50); grey(c,96); c.fill(); oval(c,0,0,.24,.24); grey(c,20); c.fill()
        for k in range(10):
            t=math.radians(36*k+18)
            for s in(-1,1): u=t+s*math.radians(9.5); c.move_to(.20*math.cos(t),.20*math.sin(t)); c.line_to(.44*math.cos(t),.44*math.sin(t)); c.line_to(.77*math.cos(u),.77*math.sin(u)); c.set_line_width(.050); grey(c,206); c.stroke()
        oval(c,0,0,.22,.22); grey(c,190); c.fill(); oval(c,0,0,.07,.07); grey(c,50); c.fill(); c.restore()
        X,Y_,R=DISC; oval(c,X,Y_,R+3,R+3); grey(c,96); c.fill(); rad(c,X,Y_,R,((0,96),(.5,124),(.8,138),(1,112))); oval(c,X,Y_,R,R); c.fill()          # brushed steel, drilled
        for i in range(22): oval(c,X,Y_,R*(.52+.47*i/22),R*(.52+.47*i/22)); c.set_line_width(1.0); grey(c,150 if i%2 else 102); c.stroke()
        for k in range(24):
            for r,o in((.62,0),(.75,.33),(.88,.66)): t=2*math.pi*(k+o)/24; oval(c,X+R*r*math.cos(t),Y_+R*r*math.sin(t),2.7,2.7); grey(c,26); c.fill()
        oval(c,X,Y_,R*.50,R*.50); grey(c,54); c.fill(); oval(c,X,Y_,R*.46,R*.46); grey(c,78); c.fill()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); grey(c,27); c.fill()
        for i in range(-2,17):
            x=x0+(x1-x0)*i/16
            for a,b,d in((0,.27,7),(.31,.49,-6),(.51,.69,6),(.73,1,-7)): c.move_to(x,y0+(y1-y0)*a); c.line_to(x+d,y0+(y1-y0)*b); c.set_line_width(1.7); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); grey(c,27); c.fill()
        for v,g,w in((.08,52,2),(.15,12,2),(.52,42,2),(.60,14,2),(.88,58,2.6),(.95,12,2)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
    sheet(DETAIL,wheels)
    # 6. names and badge, on paint
    for a,b,c_,d in(BADGE,STICKER,RX7,MAZDA): rgb[b-6:d+6,a-6:c_+6]=PAINT_GREY; al[b-6:d+6,a-6:c_+6]=PAINT
    def text(c,s,x,y,w,h,face,slant,weight,paint):
        """a word drawn to fill a box"""
        c.save(); c.select_font_face(face,slant,weight); c.set_font_size(100); e=c.text_extents(s); c.translate(x,y+h); c.scale(w/e.width,h/e.height); c.move_to(-e.x_bearing,-(e.height+e.y_bearing)); c.text_path(s); c.restore(); paint(c)
    def sticker(c):                                # the car's own: a grey R, BATHURST in red across it
        x0,y0,x1,y1=STICKER; w,h=x1-x0,y1-y0
        def ink(c): grey(c,82); c.fill()
        text(c,'R',x0+w*.26,y0+h*.05,w*.50,h*.90,'DejaVu Serif',cairo.FONT_SLANT_OBLIQUE,cairo.FONT_WEIGHT_NORMAL,ink)
        def red(c): col(c,(236,234,232)); c.set_line_width(4.5); c.stroke_preserve(); col(c,(196,20,24)); c.fill()
        text(c,'BATHURST',x0+w*.04,y0+h*.38,w*.92,h*.20,'DejaVu Serif',cairo.FONT_SLANT_NORMAL,cairo.FONT_WEIGHT_BOLD,red)
    sheet(DETAIL,sticker)
    if badge:
        em,k=emblem_of(badge); a,b,c_,d=BADGE; n=(c_-a,d-b); em=cv2.resize(em*k[...,None],n,interpolation=cv2.INTER_AREA); k=cv2.resize(k,n,interpolation=cv2.INTER_AREA)
        s=cv2.GaussianBlur(np.pad(k,6),(0,0),2.4)[None,...][0]; s=np.roll(s,(2,1),(0,1)); t=np.s_[b-6:d+6,a-6:c_+6]; rgb[t]*=1-.55*s[...,None]          # its shadow on the paint: it lies in the nose, not on it
        t=np.s_[b:d,a:c_]; rgb[t]=em+rgb[t]*(1-k[...,None]); al[t]=DETAIL*k+al[t]*(1-k)
    def swatches(c):
        for n,v in COLOUR.items(): X,Y_=SWATCH[n]; c.rectangle(X-SW/2-2,Y_-SW/2,SW+4,SW); col(c,v); c.fill()
    sheet(DETAIL,swatches); X,Y_=SWATCH['body']; rgb[Y_-15:Y_+15,X-17:X+17]=PAINT_GREY; al[Y_-15:Y_+15,X-17:X+17]=PAINT
    return rgb,al,sheet
def covers(rgb,al,lens,smoke):
    """the lamps' covers.  The game draws a see-through face at one strength, about 85%, whatever the picture's alpha, but leaves out
    texels of alpha 0: so a cover hides nothing, half (every other texel, which is a smooth grey a step away) or all of its strength.
    lens, smoke: their outlines, 0 to 1 across and up"""
    for box,o in((LENS,lens),(SMOKE,smoke)):
        x0,y0,x1,y1=box; w,h=x1-x0,y1-y0; m=np.zeros((h,w),'u1'); cv2.fillPoly(m,[np.array([(u*w,(1-v)*h) for u,v in o]).round().astype('i4')],1); d=cv2.distanceTransform(np.pad(m,1),cv2.DIST_L2,5)[1:-1,1:-1]; Y,X=np.mgrid[0:h,0:w].astype('f4'); half=(X+Y)%2<1
        if box is LENS:                            # clear: a thin dark edge, a bright line along its top, the sky as a faint sheen (one texel in four) over its upper part
            top=(d>5)&(d<11)&(Y<h*.42)&(X>w*.10)&(X<w*.80); sheen=(d>5)&(Y<h*(.30+.34*X/w)); k=(d<3.2)|half&top|sheen&(X%2<1)&(Y%2<1); g=np.where(d<3.2,52,np.where(top,222,176))
        else: top=np.exp(-((d-9)/4.5)**2)*np.clip(1.25-Y/h*2.2,0,1)*np.clip((X-30)/150,0,1)*np.clip((w-60-X)/90,0,1); k=half; g=7+150*top          # smoked plastic, a soft light along its top
        rgb[y0:y1,x0:x1]=g[...,None]; al[y0:y1,x0:x1]=np.where(k,255,0)
def names(rgb,al,sheet,words):
    """the names on the tail, in bright metal; words: name -> its outlines, 0 to 1 across and up, and the box they are for"""
    for n,runs in words.items():
        x0,y0,x1,y1=dict(RX7=RX7,MAZDA=MAZDA)[n]
        def draw(c):
            c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD); c.new_path()
            for r in runs: c.new_sub_path(); [c.line_to(x0+u*(x1-x0),y1-v*(y1-y0)) for u,v in r]; c.close_path()
            c.set_source_rgba(.10,.10,.11,.75); c.set_line_width(3.); c.stroke_preserve(); g=cairo.LinearGradient(0,y0,0,y1); [g.add_color_stop_rgb(t,v/255,v/255,min(1,(v+4)/255)) for t,v in((0,250),(.42,214),(.55,150),(.66,226),(1,188))]; c.set_source(g); c.fill()
        sheet(DETAIL,draw)
def picture(rgb,al): a=rgb+np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]; return Image.fromarray(np.dstack([np.clip(a,0,255),al]).round().astype('u1'),'RGBA')
def small_of(hd):
    a=np.array(hd).astype('f4'); f=SIDE//256; s=a.reshape(256,f,256,f,4).mean((1,3)); v=s[...,3]; s[...,3]=np.where(v<60,0,np.where(v<186,PAINT,DETAIL)); return Image.fromarray(s.round().astype('u1'),'RGBA')
def tga_of(hd,like): return _tga(small_of(hd),like)
