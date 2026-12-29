"""a90q: its texture at 2048 x 2048, all of it drawn, for tools/detail_a90q.py.

px of the 2048 sheet, y down.  The body looks at four charts in metres (side, top, front, rear); every other part has a picture or
a swatch of its own.  The body is plain paint: only the doors' and the hood's lines, the latches and the handles are on it."""
import math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import rounded, oval, grey
from detail_rx7r_skin import px, picture, small_of, tga_of, SIDE, PAINT, DETAIL
PAINT_GREY=208
# ---- the charts: px a metre, and where a point of the car is
LONG,WIDE=436.,560.
CHART=dict(side=lambda p:(8+(2.46+p[2])*LONG,8+(.64-p[1])*LONG),top=lambda p:(8+(2.46+p[2])*LONG,540+abs(p[0])*LONG),
           front=lambda p:(8+abs(p[0])*WIDE,1010+(.50-p[1])*WIDE),rear=lambda p:(616+abs(p[0])*WIDE,1010+(.50-p[1])*WIDE))
ROOM=dict(side=(0,0,2047,533),top=(0,534,2047,1002),front=(0,1003,608,1612),rear=(609,1003,1216,1612))
def chart(n): return 'side' if abs(n[0])>.66 else 'front' if n[2]>.62 else 'rear' if n[2]<-.62 else 'top'
# ---- the pictures' places
TAILS=(1224,1012,2024,1212); TAIL_M=(0,.80,-.125,.075)          # half the tail's band from behind: x and y in metres
NET=(1224,1226,2024,1466); NET_M=.64                         # metres across
STRIP=(8,1620,980,1926); STRIP_M=(0,.54,-.193,-.023)         # half the grille's band
BOWL=(996,1620,1628,1888); LENS=(996,1898,1496,2038)          # a headlamp's inside; its clear cover
PLATE=(1644,1620,2040,1822)                                 # half the black panel between the tail lamps, with its two rings
WHEEL=(1290,1542,58); DISC=(1420,1542,58); TREAD=(1500,1484,1640,1604); WALL=(1660,1484,1800,1604); GLASS=(1644,1838,2040,2038)
SWATCH={n:(24+36*i,1984) for i,n in enumerate(('dark','rubber','chrome','steel','black','satin','gloss','glass','body','alloy','alloy2','seat','trim','red','alloy3','bar'))}; SW=30
COLOUR=dict(dark=(7,7,8),rubber=(24,24,25),chrome=(222,224,230),steel=(118,119,124),black=(17,17,18),satin=(34,34,36),gloss=(10,10,12),glass=(19,21,25),alloy=(206,208,213),alloy2=(150,152,158),seat=(40,40,44),trim=(14,14,15),red=(170,12,16),alloy3=(178,180,186),bar=(84,85,90))
LINES=((3.2,42,.52),(9.,42,.07))                             # a panel's line: how wide in the side's px, grey, how strong; thin and soft, as on the other cars
DOOR=[[(.665,.135),(.700,.108),(.735,.072),(.738,-.10),(.736,-.41),(.20,-.41),(-.280,-.41),(-.295,-.25),(-.310,0),(-.322,.150)]]          # from the side: z, y, where the zip has its gaps
HOOD=[(.835,.723),(1.10,.712),(1.40,.690),(1.70,.668),(1.985,.648)]          # from above: z, x
SLOTS=((1.543,1.603,-.225,-.098),(.755,.815,-.232,-.110)); HANDLES=((-1.058,-.900,.052,.106),(-.252,-.098,.024,.078))          # the latches behind and ahead of the front wheel, the handles: z0 z1 y0 y1
LOCKS=dict(front=((.273,-.189),),rear=((.554,-.244),(.650,.117)),top=((.563,-1.852),))          # the panels' turn fasteners
RING=(.0465,.0335,.0560)                                     # the badge: a ring's outer and inner radius, from one ring to the next
def rings(c,x0,y0,k,v,edge=None):
    """the right half of four rings, flat: x0, y0 the middle, k px a metre"""
    c.save(); c.rectangle(x0-5,y0-400,900,800); c.clip()
    for i in(-.5,.5,1.5):
        if edge is not None: oval(c,x0+i*RING[2]*k+1.5,y0+2.5,RING[0]*k+1.5,RING[0]*k+1.5); c.new_sub_path(); c.arc_negative(x0+i*RING[2]*k+1.5,y0+2.5,RING[1]*k-1.5,2*math.pi,0); grey(c,edge); c.fill()
    for i in(-.5,.5,1.5): c.new_path(); c.arc(x0+i*RING[2]*k,y0,RING[0]*k,0,2*math.pi); c.new_sub_path(); c.arc_negative(x0+i*RING[2]*k,y0,RING[1]*k,2*math.pi,0); g=cairo.LinearGradient(0,y0-RING[0]*k,0,y0+RING[0]*k); [g.add_color_stop_rgb(t,q*v/255,q*v/255,min(1,(q*v+2)/255)) for t,q in((0,1.06),(.5,.98),(1,.90))]; c.set_source(g); c.fill()
    c.restore()
def make(which='doors-hood'):
    rgb=np.full((SIDE,SIDE,3),20,'f4'); al=np.full((SIDE,SIDE),float(DETAIL),'f4'); rnd=np.random.default_rng(5)
    for n,(a,b,c,d) in ROOM.items(): rgb[b:d,a:c]=PAINT_GREY; al[b:d,a:c]=PAINT
    Y=np.arange(SIDE,dtype='f4'); shade=lambda y:PAINT_GREY*np.interp(y,(-.56,-.44,-.12),(.84,.94,1.))          # the sills a little darker, as on the game's cars
    for n,s,top,y0 in(('side',LONG,8,.64),('front',WIDE,1010,.50),('rear',WIDE,1010,.50)): a,b,c,d=ROOM[n]; rgb[b:d,a:c]=shade(y0-(Y[b:d]-top)/s)[:,None,None]
    def sheet(kind,fn):
        S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); c=cairo.Context(S); c.set_antialias(cairo.ANTIALIAS_BEST); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND); fn(c); S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    def ramp(c,g,stops): [g.add_color_stop_rgb(t,*[v/255 for v in(q if hasattr(q,'__len__') else(q,q,q))]) for t,q in stops]; c.set_source(g)
    lin=lambda c,x0,y0,x1,y1,s:ramp(c,cairo.LinearGradient(x0,y0,x1,y1),s); rad=lambda c,X,Y,R,s,fx=0,fy=0:ramp(c,cairo.RadialGradient(X+fx*R,Y+fy*R,0,X,Y,R),s)
    def path(c,pts,close=False): c.new_path(); [c.line_to(*p) for p in pts]; close and c.close_path()
    col=lambda c,v,a=1.:c.set_source_rgba(*[u/255 for u in v],a)
    back=lambda c,b,v,m=5:(c.rectangle(b[0]-m,b[1]-m,b[2]-b[0]+2*m,b[3]-b[1]+2*m),grey(c,v),c.fill())
    # 1. the panels' lines
    def panels(c):
        runs=[('side',[CHART['side']((0,y,z)) for z,y in r]) for r in DOOR]+[('top',[CHART['top']((x,0,z)) for z,x in HOOD]),('top',[CHART['top'](p) for p in((.752,0,-.322),(.86,0,-.318))])]
        for w,g,s in LINES:
            for n,r in runs: a,b,q,d=ROOM[n]; c.save(); c.rectangle(a,b,q-a,d-b); c.clip(); path(c,r); c.set_line_width(w); c.set_source_rgba(g/255,g/255,g/255,s); c.stroke(); c.restore()
    if which!='none': sheet(None,panels)
    # 2. latches, handles, fasteners
    def small(c):
        box=lambda q,m=0:(*CHART['side']((0,q[3]+m,q[0]-m)),*CHART['side']((0,q[2]-m,q[1]+m)))
        for q in SLOTS:
            rounded(c,*box(q,.004),7); grey(c,96); c.fill(); x0,y0,x1,y1=box(q); rounded(c,x0,y0,x1,y1,5); grey(c,9); c.fill(); rounded(c,x0+7,y0+5,x1-7,y1-5,4); lin(c,x0,0,x1,0,((0,58),(.5,120),(1,50))); c.fill()
            for v in(.22,.5,.78): oval(c,(x0+x1)/2,y0+(y1-y0)*v,3.2,3.2); grey(c,24); c.fill()
        for q in HANDLES:
            x0,y0,x1,y1=box(q,.003); rounded(c,x0,y0,x1,y1,6); grey(c,58); c.fill(); x0,y0,x1,y1=box(q); rounded(c,x0,y0,x1,y1,5); lin(c,0,y0,0,y1,((0,48),(.3,34),(1,20))); c.fill(); rounded(c,x0+11,y0+9,x1-11,y1-2,3); lin(c,0,y0,0,y1,((0,26),(1,46))); c.fill(); c.move_to(x0+11,y0+9); c.line_to(x1-11,y0+9); c.set_line_width(1.4); grey(c,84); c.stroke()
        for n,l in LOCKS.items():
            for p in l: X,Y_=CHART[n]((p[0],p[1],0) if n!='top' else (p[0],0,p[1])); k=WIDE if n!='top' else LONG; a,b=.013*k,.020*k; path(c,[(X-a,Y_),(X,Y_-b),(X+a,Y_),(X,Y_+b)],True); c.set_line_width(4); grey(c,40); c.stroke_preserve(); c.fill(); oval(c,X,Y_,a*.62,a*.62); grey(c,104); c.fill(); c.move_to(X-a*.4,Y_+a*.3); c.line_to(X+a*.4,Y_-a*.3); c.set_line_width(2); grey(c,20); c.stroke()
    sheet(DETAIL,small)
    # 3. nets: black hexagons
    def hexes(c,b,m,cell,wide):
        x0,y0,x1,y1=b; c.save(); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.clip(); w=cell*m; e=w/math.sqrt(3)
        for t,v in wide:
            for j in range(-1,int((y1-y0)/(1.5*e))+2):
                for i in range(-1,int((x1-x0)/w)+2): x,y=x0+(i+(j%2)*.5)*w,y0+j*1.5*e; path(c,[(x+e*math.sin(math.pi/3*k),y+e*math.cos(math.pi/3*k)) for k in range(6)],True); grey(c,v); c.set_line_width(t*m); c.stroke()
        c.restore()
    def net(c): back(c,NET,5); hexes(c,NET,(NET[2]-NET[0])/NET_M,.0165,((.0052,24),(.0030,72),(.0010,112)))
    sheet(DETAIL,net)
    # 4. the grille's band: black, a fine net beside the lamp, the rings on the middle
    def strip(c):
        x0,y0,x1,y1=STRIP; k=(x1-x0)/(STRIP_M[1]-STRIP_M[0]); at=lambda x,y:(x0+x*k,y1-(y-STRIP_M[2])*k); back(c,STRIP,15); lin(c,0,y0,0,y1,((0,30),(.25,20),(1,13))); c.rectangle(x0-5,y0-5,x1-x0+10,y1-y0+10); c.fill()
        a,b=at(.398,-.040),at(.528,-.176); rounded(c,a[0]-4,a[1]-4,b[0]+4,b[1]+4,14); grey(c,40); c.fill(); rounded(c,*a,*b,11); grey(c,6); c.fill(); c.save(); rounded(c,*a,*b,11); c.clip(); hexes(c,(*a,*b),k,.0120,((.0036,26),(.0018,78))); c.restore()
        X,Y_=at(0,-.112); rounded(c,X-40,Y_-.052*k,X+.144*k,Y_+.052*k,5); grey(c,7); c.fill(); c.save(); rounded(c,X-40,Y_-.052*k,X+.144*k,Y_+.052*k,5); c.clip(); hexes(c,(X,Y_-.052*k,X+.144*k,Y_+.052*k),k,.0095,((.0024,30),)); c.restore(); rings(c,X,Y_,k,186,3)
    sheet(DETAIL,strip)
    # 5. the headlamp's inside: a mirror with ribs, the bulb's bowl in it
    def bowl(c):
        x0,y0,x1,y1=BOWL; w,h=x1-x0,y1-y0; back(c,BOWL,150); lin(c,x0,y0,x1,y1,((0,196),(.22,236),(.42,150),(.62,222),(.8,168),(1,112))); c.rectangle(x0,y0,w,h); c.fill()
        for i in range(40): x=x0+w*i/40; c.move_to(x,y0); c.line_to(x,y1); c.set_line_width(2.4); grey(c,70); c.set_source_rgba(.25,.27,.31,.20 if i%2 else .34); c.stroke(); c.move_to(x+4,y0); c.line_to(x+4,y1); c.set_line_width(2.2); c.set_source_rgba(1,1,1,.42); c.stroke()
        for a,v in((.05,.26),(.93,.22)): c.rectangle(x0,y0+h*a-6,w,12); c.set_source_rgba(.12,.13,.16,v); c.fill()
        X,Y_,R=LAMP; rad(c,X,Y_,R*1.25,((0,250),(.72,236),(.8,96),(.86,70),(1,190))); oval(c,X,Y_,R*1.25,R*1.25); c.fill(); rad(c,X,Y_,R,((0,(255,255,250)),(.13,(255,252,236)),(.18,60),(.24,84),(.40,232),(.62,150),(.82,236),(1,120)),-.10,-.12); oval(c,X,Y_,R,R); c.fill()
        for k in range(24): t=2*math.pi*k/24; c.move_to(X+R*.30*math.cos(t),Y_+R*.30*math.sin(t)); c.line_to(X+R*.96*math.cos(t),Y_+R*.96*math.sin(t)); c.set_line_width(2.6); c.set_source_rgba(*((1,1,1,.5) if k%2 else (.2,.22,.26,.30))); c.stroke()
        oval(c,X-R*.02,Y_-R*.02,R*.15,R*.15); col(c,(255,255,248)); c.fill()
    sheet(DETAIL,bowl)
    # 6. the tail's band: the outer lamp round the corner, the inner one with its darker window; dark gaps between
    def tails(c):
        x0,y0,x1,y1=TAILS; kx=(x1-x0)/TAIL_M[1]; ky=(y1-y0)/(TAIL_M[3]-TAIL_M[2]); X=lambda x:x0+x*kx; Y_=lambda y:y1-(y-TAIL_M[2])*ky; back(c,TAILS,9)
        def lens(a,b,lo,hi,stops,cell,seed):
            A,B,C_,D_=X(a),Y_(hi),X(b),Y_(lo); c.save(); c.rectangle(A,B,C_-A,D_-B); c.clip(); lin(c,A,0,C_,0,stops); c.paint(); lin(c,0,B,0,D_,((0,(255,120,110)),(.06,(120,6,8)),(1,(60,0,2)))); c.rectangle(A,B,C_-A,(D_-B)*.05); c.fill(); s=cell
            for i in range(int((C_-A)/s)+1):
                for j in range(int((D_-B)/s)+1):
                    x,y=A+i*s,B+j*s; v=rnd.random(); c.rectangle(x+s*.12,y+s*.14,s*.76,s*.30); c.set_source_rgba(1,.36,.30,.16+.30*v); c.fill(); c.rectangle(x+s*.12,y+s*.55,s*.76,s*.32); c.set_source_rgba(.20,0,.01,.40); c.fill()
                    if v>.93: c.rectangle(x+s*.24,y+s*.18,s*.4,s*.2); c.set_source_rgba(1,.74,.68,.75); c.fill()
            for i in range(int((C_-A)/s)+1): c.move_to(A+i*s,B); c.line_to(A+i*s,D_); c.set_line_width(1.5); c.set_source_rgba(.16,0,.01,.75); c.stroke()
            for j in range(int((D_-B)/s)+1): c.move_to(A,B+j*s); c.line_to(C_,B+j*s); c.set_line_width(1.5); c.set_source_rgba(.16,0,.01,.75); c.stroke()
            c.restore(); c.rectangle(A,B,C_-A,D_-B); c.set_line_width(3); col(c,(40,0,2)); c.stroke()
        lo,hi=-.119,.067; d,m,l=(96,2,6),(176,10,14),(232,34,34)
        lens(.318,.592,lo,hi,((0,m),(.16,l),(.34,m),(.52,l),(.60,(255,86,74)),(.70,l),(1,d)),9.,1); lens(.604,.800,lo,hi,((0,m),(.30,l),(.46,(250,70,60)),(.62,m),(1,d)),9.,2)
        for x in(.442,.516,.690): c.rectangle(X(x)-2.5,Y_(hi),5,Y_(lo)-Y_(hi)); c.set_source_rgba(.13,0,.01,.8); c.fill()
        A,B,C_,D_=X(.338),Y_(.050),X(.430),Y_(-.030); rounded(c,A-3,B-3,C_+3,D_+3,4); col(c,(52,2,6)); c.fill(); lin(c,0,B,0,D_,((0,(255,196,190)),(.5,(222,120,116)),(1,(150,58,58)))); rounded(c,A,B,C_,D_,3); c.fill()          # the reversing lamp: paler, with bars
        for i in range(1,8): y=B+(D_-B)*i/8; c.move_to(A,y); c.line_to(C_,y); c.set_line_width(3.2); col(c,(110,14,18),.75); c.stroke()
        for x,y in((.556,-.02),(.648,-.02)): rad(c,X(x),Y_(y),34,((0,(255,214,200)),(.3,(255,120,104)),(1,(220,30,30)))); q=c.get_source(); oval(c,X(x),Y_(y),20,30); c.push_group(); c.set_source(q); c.fill(); c.pop_group_to_source(); c.paint_with_alpha(.55)
    sheet(DETAIL,tails)
    def plate(c):
        x0,y0,x1,y1=PLATE; k=(x1-x0)/.308; back(c,PLATE,9); lin(c,0,y0,0,y1,((0,8),(1,17))); c.rectangle(x0-5,y0-5,x1-x0+10,y1-y0+10); c.fill(); rings(c,x0,(y0+y1)/2,k*1.18,204,2)
    sheet(DETAIL,plate)
    # 7. wheels: the far ones' picture, the brake's disc, the tyre
    def wheels(c):
        X,Y_,R=WHEEL; c.rectangle(X-62,Y_-60,124,122); grey(c,22); c.fill(); c.save(); c.translate(X,Y_); c.scale(R,R); oval(c,0,0,.80,.80); grey(c,206); c.fill(); oval(c,0,0,.74,.74); grey(c,16); c.fill()
        for k in range(15): t=2*math.pi*k/15; c.move_to(.45*math.cos(t),.45*math.sin(t)); c.line_to(.76*math.cos(t),.76*math.sin(t)); c.set_line_width(.075); grey(c,206); c.stroke()
        oval(c,0,0,.54,.54); grey(c,186); c.fill(); oval(c,0,0,.24,.24); grey(c,120); c.fill(); oval(c,0,0,.10,.10); grey(c,34); c.fill(); c.restore()
        X,Y_,R=DISC; c.rectangle(X-62,Y_-60,124,122); grey(c,60); c.fill(); rad(c,X,Y_,R,((0,90),(.5,112),(.8,124),(1,100))); oval(c,X,Y_,R,R); c.fill()
        for k in range(20):
            for r,o in((.66,0),(.86,.5)): t=2*math.pi*(k+o)/20; oval(c,X+R*r*math.cos(t),Y_+R*r*math.sin(t),1.8,1.8); grey(c,24); c.fill()
        b=TREAD; back(c,b,26); [(c.rectangle(b[0]-4,b[1]+(b[3]-b[1])*v,b[2]-b[0]+8,2.4),grey(c,12),c.fill()) for v in(.2,.8)]          # slicks: two shallow lines
        b=WALL; back(c,b,27); [(c.rectangle(b[0]-4,b[1]+(b[3]-b[1])*v,b[2]-b[0]+8,w),grey(c,g),c.fill()) for v,g,w in((.10,50,2),(.17,13,2),(.55,40,2),(.88,56,2.6),(.95,12,2))]
    sheet(DETAIL,wheels)
    def glass(c):                                  # the side's glass: dark, a pillar, the driver's net behind the door's window
        x0,y0,x1,y1=GLASS; back(c,GLASS,20); lin(c,0,y0,0,y1,((0,(34,38,44)),(.35,(22,24,28)),(1,(13,14,17)))); c.rectangle(x0,y0,x1-x0,y1-y0); c.fill(); X=lambda z:x0+(z+1.56)/2.25*(x1-x0)
        for z in(-.115+.075*i for i in range(-2,5)): path(c,[(X(z),y0+12),(X(z),y1)]); c.set_line_width(2.6); grey(c,40); c.stroke()
        for i in range(1,7): y=y0+(y1-y0)*i/6.6; path(c,[(X(-.29),y),(X(.20),y)]); c.set_line_width(2.6); grey(c,40); c.stroke()
        for z in(-.315,.215): path(c,[(X(z)-2,y0),(X(z)+2,y1)]); c.set_line_width(7); grey(c,9); c.stroke()
    sheet(DETAIL,glass)
    def swatches(c):
        for n,v in COLOUR.items(): X,Y_=SWATCH[n]; c.rectangle(X-SW/2-2,Y_-SW/2,SW+4,SW); col(c,v); c.fill()
    sheet(DETAIL,swatches); X,Y_=SWATCH['body']; rgb[Y_-15:Y_+15,X-17:X+17]=PAINT_GREY; al[Y_-15:Y_+15,X-17:X+17]=PAINT
    return rgb,al
LAMP=(1240,1752,92)                                         # the bulb's bowl on BOWL: px
def cover(rgb,al,outline):
    """the clear cover: the game draws a see-through face at one strength but leaves out texels of alpha 0, so most are left out (tools/detail_rx7r_skin.py, `covers`)"""
    x0,y0,x1,y1=LENS; w,h=x1-x0,y1-y0; m=np.zeros((h,w),'u1'); cv2.fillPoly(m,[np.array([(u*w,(1-v)*h) for u,v in outline]).round().astype('i4')],1); d=cv2.distanceTransform(np.pad(m,1),cv2.DIST_L2,5)[1:-1,1:-1]; Y,X=np.mgrid[0:h,0:w].astype('f4')
    top=(d>5)&(d<10)&(Y<h*.42)&(X<w*.90)&((X+Y)%2<1); sheen=(d>5)&(np.abs((X-w*.62)+(Y-h*.5)*.9)<w*.075)&((X+Y)%2<1)|(d>5)&(Y<h*.34)&(X%2<1)&(Y%2<1); rgb[y0:y1,x0:x1]=np.where(d<3.2,60,np.where(top,226,190))[...,None]; al[y0:y1,x0:x1]=np.where((d<3.2)|top|sheen,255,0)
