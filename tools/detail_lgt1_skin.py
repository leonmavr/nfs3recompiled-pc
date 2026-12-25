"""lgt1: its texture drawn again at 2048 x 2048, for tools/detail_lgt1.py, and the outlines of its details.

Every px is of the game's 256 x 256 picture times six (0 to 1536, y down).  The game's charts stay where they are, as the far
models look at them; what is on them is drawn from metres (`places` finds the car's point under each texel), so a line goes on
from one chart to the next.  Metres here: x from the car's middle, outwards; y up; z ahead."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import rounded, oval, grey, tga_of as _tga
from detail_dcdy_skin import near_line, inside
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255; PAINT_GREY=203
MM=lambda p:[(x*1000,y*1000) for x,y in p]
# ---- the details in metres, as the near model has them: painted flat for the far models
LAMP=[(.623,1.848),(.601,1.947),(.601,1.976),(.618,1.995),(.672,1.977),(.759,1.914),(.820,1.860),(.872,1.795),(.910,1.737),(.932,1.662),(.932,1.621),(.921,1.581),(.898,1.565),(.880,1.567),(.795,1.607),(.738,1.649),(.672,1.738)]          # from above: x, z
CANS=(((.798,1.770),.050,'HEAD'),((.688,1.880),.060,'HEAD2'))
TURN=[(.486,-.118),(.424,-.123),(.410,-.100),(.420,-.066),(.479,-.030),(.556,-.012),(.562,-.041),(.546,-.075)]          # from ahead: x, y
GRILLE=[(-.05,-.170),(.383,-.174),(.403,-.186),(.405,-.230),(.382,-.255),(.338,-.284),(.276,-.305),(.160,-.325),(-.05,-.329)]
DUCT=[(.556,-.287),(.571,-.224),(.564,-.184),(.625,-.180),(.655,-.192),(.659,-.211),(.644,-.238)]
INTAKE=[(-.586,.118),(-.832,.124),(-.900,.104),(-.930,.080),(-.930,.036),(-.857,-.049),(-.780,-.112),(-.691,-.159),(-.456,-.188),(-.618,-.116),(-.698,-.061),(-.764,.018),(-.768,.039),(-.745,.065),(-.575,.079)]          # from the side: z, y
HOOD=[(.066,1.500),(.138,1.490),(.258,1.460),(.371,1.410),(.453,1.330),(.560,1.219),(.569,1.288),(.550,1.379),(.423,1.567),(.330,1.648),(.278,1.679),(.139,1.721),(.066,1.732)]          # the outlet's crescent, from above
LOUVRES=[(-.98,-1.13),(-1.21,-1.48)]; LOUVRE=(.075,.380,.330)
TAIL=((.490,.172,.062,'TAIL_R'),(.651,.161,.062,'TAIL_A')); FINS=[(.735,.090),(.768,.118),(.785,.159),(.763,.195),(.730,.215),(.752,.160)]
ARCH=[(-.05,-.087),(.406,-.102),(.552,-.117),(.596,-.131),(.636,-.161),(.677,-.230),(.711,-.311),(.720,-.60),(-.05,-.60)]          # the rear bumper's
MARKER=(.925,-.031,.037,.018)
BADGE=(-.055,.038)                                # height on the nose, radius
DOOR=[(-.578,.205),(-.579,.115),(-.557,.029),(-.517,-.070),(-.451,-.185),(-.334,-.218),(-.221,-.239),(.030,-.273),(.373,-.294),(.645,-.296),(.728,-.268),(.780,-.211),(.804,-.131),(.814,-.001),(.808,.057),(.779,.130)]          # its gap, from the side: z, y
GAP=((.014,.13),(.0050,.60)); GAP_GREY=42
# ---- the pictures' places
WHEEL=(1082,567,127); DOOR_AT=(890,258,1278,402); DOOR_M=(-.80,-.45,.95,.24)          # the near door's chart, and its corners (z, y)
NET=(1110,1418,1318,1526); NET_M=(.345,.1791)          # metres it shows
HEAD=(968,1036,46); HEAD2=(1064,1034,42); AMBER=(962,1126,34); FOGLAMP=(1036,1122,32); RED=(1094,1108,20)
TAIL_R=(442,1046,48); TAIL_A=(548,1046,48); BRAKE_LIGHT=(714,924,876,958); EMBLEM=(1186,232,34)
SCRIPT_AT=(716,1468,1092,1508); SCRIPT_M=(.54,.057,.165)          # the car's name on the tail: its place on the sheet; width, height and how high, in metres
SCRIPT=[[(-.2648,.5),(-.4613,.5),(-.4785,.423),(-.4913,.304),(-.4994,.113),(-.4994,-.042),(-.4846,-.327),(-.4544,-.5),(-.2625,-.5),(-.2776,-.299),(-.4497,-.299),(-.4706,-.194),(-.4811,-.013),(-.4741,.194),(-.4529,.31),(-.2799,.31)],
    [(-.4003,.024),(-.3936,-.083),(-.3023,-.083),(-.3177,.094),(-.3927,.094)],
    [(-.229,.5),(-.229,-.29),(-.2169,-.5),(-.0465,-.5),(-.0593,-.292),(-.2144,-.292),(-.2144,.29)],
    [(-.023,.5),(-.023,-.264),(-.0072,-.456),(-.0072,.5)],
    [(.0288,.227),(.0349,.024),(.0541,-.096),(.2012,-.096),(.1924,-.256),(.1738,-.338),(.0314,-.338),(.043,-.5),(.1808,-.5),(.1977,-.434),(.2134,-.286),(.2212,-.105),(.2206,.068),(.0616,.068),(.0517,.113),(.0485,.216),(.0645,.317),(.207,.317),(.225,.5),(.061,.5),(.0381,.397)],
    [(.5,.5),(.2965,.5),(.2669,.293),(.2584,.131),(.2567,-.054),(.261,-.208),(.2712,-.352),(.2965,-.5),(.4927,-.5),(.4797,-.297),(.3032,-.297),(.2828,-.19),(.275,.028),(.2843,.201),(.3064,.318),(.4834,.318)],
    [(.3584,.028),(.3642,-.081),(.457,-.081),(.4422,.094),(.3645,.094)]]          # traced from Leo's picture, its perspective taken out: across and up, as parts of the width and the height
TREAD=(12,1466,196,1526); WALL=(216,1466,326,1526); BRAKE=(376,1496,30)
SWATCH={n:(432+30*i,1496) for i,n in enumerate(('dark','rubber','chrome','steel','black','satin','glass','diffuser','body'))}; SW=18
HOLE=[(45,-19),(45,19),(64,24.5),(83,26.5),(86,14),(86,-14),(83,-26.5),(64,-24.5)]             # an opening between two spokes: radius in px of the picture, degrees
def opening(k): return [(r*math.cos(math.radians(270+72*k+a)),r*math.sin(math.radians(270+72*k+a))) for r,a in HOLE]
LENSES=dict(HEAD=HEAD,HEAD2=HEAD2,AMBER=AMBER,FOG=FOGLAMP,RED=RED,TAIL_R=TAIL_R,TAIL_A=TAIL_A)
def ellipse(x,y,a,b,n=20): return [(x+a*math.cos(2*math.pi*i/n),y+b*math.sin(2*math.pi*i/n)) for i in range(n)]
def crosses(tri,line):
    """whether a line comes near a triangle (within a finger's width)"""
    from shapely.geometry import Polygon, LineString
    return Polygon(tri).distance(LineString(line))<.012
def places(L):
    """the car's point under each texel (nan where there is none) and its way out; L: points, normals, coordinates of the half's skin"""
    P0=np.full((SIDE,SIDE,3),np.nan,'f4'); N0=np.zeros((SIDE,SIDE,3),'f4'); L=[(np.array(P),np.array(N),np.array(U)*[SIDE,-SIDE]+[0,SIDE]) for P,N,U in L]
    for margin in(5.,1.5,0.):                      # what is a few texels outside is there too, so nothing bleeds in at an edge
        for P,N,q in L:
            A=np.array([q[1]-q[0],q[2]-q[0]]).T; d=np.linalg.det(A)
            if abs(d)<2: continue
            Ai=np.linalg.inv(A); lo=np.maximum(np.floor(q.min(0)-margin).astype(int),0); hi=np.minimum(np.ceil(q.max(0)+margin).astype(int)+1,SIDE); X,Y=np.meshgrid(np.arange(lo[0],hi[0])+.5,np.arange(lo[1],hi[1])+.5); s=Ai[0,0]*(X-q[0,0])+Ai[0,1]*(Y-q[0,1]); t=Ai[1,0]*(X-q[0,0])+Ai[1,1]*(Y-q[0,1]); w=1-s-t
            hs=[abs(d)/max(np.linalg.norm(e),1e-6) for e in(q[2]-q[1],q[0]-q[2],q[1]-q[0])]; ok=(w*hs[0]>=-margin-.01)&(s*hs[1]>=-margin-.01)&(t*hs[2]>=-margin-.01); b=slice(lo[1],hi[1]),slice(lo[0],hi[0])
            P0[b][ok]=(w[...,None]*P[0]+s[...,None]*P[1]+t[...,None]*P[2])[ok]; N0[b][ok]=(w[...,None]*N[0]+s[...,None]*N[1]+t[...,None]*N[2])[ok]
    return P0,N0
def emblem_of(path):
    """the badge's relief, dark lines on a light ground, in the badge's colours"""
    a=np.array(Image.open(path).convert('RGB').resize((876,876),3)).astype('f4').mean(2); line=np.clip((130-a)/90,0,1); n=len(a); y,x=np.mgrid[:n,:n]; r=np.hypot(x-n/2,y-n/2)/(n/2)
    free=(line<.4).astype('u1'); _,lab=cv2.connectedComponents(free,connectivity=4); green=np.isin(lab,np.unique(lab[int(n*.60):int(n*.62),int(n*.30):int(n*.7)][free[int(n*.60):int(n*.62),int(n*.30):int(n*.7)]>0])); ring=lab==lab[n//2,int(n*.045)]; low=lab[int(n*.85),n//2]; yellow=lab==low
    c=np.zeros((n,n,3),'f4')+(18,64,44); c[yellow]=(238,190,30); c[r>.86]=(214,216,220); 
    side=cv2.dilate(yellow.astype('u1'),np.ones((9,9)))>0; c[side&(line>.0)&(r<.9)]=(238,190,30); w=line[...,None]; c=c*(1-w)+np.array((222,224,228),'f4')*w; return c,r
def make(src,where,badge=None,lines='doors'):
    P0,N0=where; o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); rgb=cv2.resize(o[...,:3].astype('f4'),(SIDE,SIDE),interpolation=cv2.INTER_CUBIC).clip(0,255); al=cv2.resize(o[...,3],(SIDE,SIDE),interpolation=cv2.INTER_NEAREST).astype('f4')
    r=lambda b:(slice(int(b[1]*K),int(b[3]*K)),slice(int(b[0]*K),int(b[2]*K)))
    for z in((888,182,1278,256),(888,404,1278,768),(0,1456,1300,1536),(888,980,1124,1172),(384,990,612,1100),(708,914,882,970)): rgb[r(z)]=20; al[r(z)]=DETAIL
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def sheet(kind,fn):
        L=Layer(); fn(L.c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    rnd=np.random.default_rng(3)
    def rad(c,X,Y,R,stops,fx=0,fy=0): g=cairo.RadialGradient(X+fx*R,Y+fy*R,0,X,Y,R); [g.add_color_stop_rgb(t,*[v/255 for v in(q if hasattr(q,'__len__') else(q,q,q))]) for t,q in stops]; c.set_source(g)
    # 1. the near model's own pictures
    def heads(c):
        for (X,Y,R),spot in((HEAD,.34),(HEAD2,.30),(FOGLAMP,.30)):               # a projector: bright bowl, dark ring, the bulb's lens
            oval(c,X,Y,R+4,R+4); grey(c,120); c.fill(); rad(c,X,Y,R,((0,250),(.36,214),(.52,150),(.70,196),(.88,238),(1,120))); oval(c,X,Y,R,R); c.fill(); c.save(); oval(c,X,Y,R,R); c.clip()
            for k in range(40): t=2*math.pi*k/40; c.move_to(X+R*.5*math.cos(t),Y+R*.5*math.sin(t)); c.line_to(X+R*math.cos(t),Y+R*math.sin(t)); c.set_line_width(R*.035); c.set_source_rgba(*((1,1,1,.55) if k%2 else(.16,.18,.22,.45))); c.stroke()
            c.restore(); oval(c,X,Y,R*(spot+.13),R*(spot+.13)); grey(c,42); c.fill(); rad(c,X,Y,R*(spot+.04),((0,(255,255,255)),(.35,(226,236,246)),(.75,(140,160,184)),(1,(70,84,104))),-.10,-.12); oval(c,X,Y,R*(spot+.04),R*(spot+.04)); c.fill(); oval(c,X-R*.12,Y-R*.15,R*.10,R*.06); c.set_source_rgba(1,1,1,.95); c.fill(); oval(c,X,Y,R*.97,R*.97); c.set_line_width(R*.05); grey(c,66); c.stroke()
    sheet(DETAIL,heads)
    def coloured(c):                               # round lenses: rings of prisms round a bright bulb
        for (X,Y,R),dark,mid,hot in((TAIL_R,(74,3,8),(188,12,18),(236,232,232)),(TAIL_A,(74,3,8),(188,12,18),(255,176,70)),(AMBER,(128,56,6),(240,136,24),(255,232,170)),(RED,(80,4,8),(204,18,22),(255,160,130))):
            oval(c,X,Y,R+4,R+4); c.set_source_rgb(*[v/300 for v in dark]); c.fill(); rad(c,X,Y,R,((0,hot),(.22,mid),(.70,mid),(1,dark))); oval(c,X,Y,R,R); c.fill(); n=max(5,int(R/5))
            for i in range(1,n+1):
                a=R*i/n; seg=max(8,int(6.28*a/(R/n)))
                for k in range(seg):
                    t=2*math.pi*(k+.5*(i%2))/seg; v=rnd.random(); x,y=X+(a-R/n/2)*math.cos(t),Y+(a-R/n/2)*math.sin(t); s=R/n*.42; c.new_path(); c.move_to(x-s,y); c.line_to(x,y-s); c.line_to(x+s,y); c.close_path(); c.set_source_rgba(*[v_/255 for v_ in hot],.20+.40*v*v); c.fill(); c.move_to(x-s,y); c.line_to(x,y+s); c.line_to(x+s,y); c.close_path(); c.set_source_rgba(*[v_/400 for v_ in dark],.42); c.fill()
            for a in(.34,.62): oval(c,X,Y,R*a,R*a); c.set_line_width(R*.035); c.set_source_rgba(*[v/420 for v in dark],.7); c.stroke()
            rad(c,X,Y,R*.30,((0,(255,250,236)),(.4,hot),(1,mid))); oval(c,X,Y,R*.24,R*.24); c.fill(); oval(c,X-R*.34,Y-R*.42,R*.20,R*.09); c.set_source_rgba(1,1,1,.55); c.fill(); oval(c,X,Y,R*.975,R*.975); c.set_line_width(R*.05); c.set_source_rgb(*[v/500 for v in dark]); c.stroke()
    sheet(DETAIL,coloured)
    def net(c):                                    # true hexagons, 22 mm across
        x0,y0,x1,y1=NET; c.rectangle(x0-3,y0-3,x1-x0+6,y1-y0+6); grey(c,7); c.fill(); c.save(); c.rectangle(x0,y0,x1-x0,y1-y0); c.clip(); c.translate(x0,y1); m=(x1-x0)/NET_M[0]; c.scale(m,-m); w=.022; e=w/math.sqrt(3)
        for wide,v in((.0062,30),(.0034,108)):
            for j in range(-1,12):
                for i in range(-1,25): x,y=(i+(j%2)*.5)*w,j*1.5*e; c.new_path(); [c.line_to(x+e*math.sin(math.pi/3*k),y+e*math.cos(math.pi/3*k)) for k in range(6)]; c.close_path(); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore()
    sheet(DETAIL,net)
    def strip(c):                                  # the third brake light: a row of leds
        x0,y0,x1,y1=BRAKE_LIGHT; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.set_source_rgb(.10,.01,.01); c.fill(); rounded(c,x0+3,y0+5,x1-3,y1-5,8); c.set_source_rgb(.50,.02,.03); c.fill()
        for i in range(14): X=x0+14+i*(x1-x0-28)/13; rad(c,X,(y0+y1)/2,8,((0,(255,190,170)),(.35,(240,40,40)),(1,(120,6,8)))); oval(c,X,(y0+y1)/2,5,9); c.fill()
    sheet(DETAIL,strip)
    def script(c):                                 # brushed metal: light above, dark below, a bright line along the edges
        x0,y0,x1,y1=SCRIPT_AT; c.rectangle(x0-6,y0-6,x1-x0+12,y1-y0+12); grey(c,96); c.fill(); g=cairo.LinearGradient(0,y0,0,y1); [g.add_color_stop_rgb(t,v/255,v/255,min(1,(v+5)/255)) for t,v in((0,250),(.30,214),(.52,168),(.60,226),(1,190))]
        for p in SCRIPT:
            c.new_path(); [c.line_to((x0+x1)/2+u*(x1-x0),(y0+y1)/2-v*(y1-y0)) for u,v in p]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_source(g); c.set_line_width(3); c.stroke_preserve(); c.fill_preserve(); c.save(); c.clip_preserve(); c.set_source_rgba(1,1,1,.75); c.set_line_width(1.6); c.stroke(); c.restore()
    sheet(DETAIL,script)
    def wheel(c):                                  # five double spokes in dark silver, a polished lip
        X,Y,R=WHEEL; c.save(); c.translate(X,Y); c.scale(R/127.,R/127.); c.rectangle(-194,-160,388,360); grey(c,21); c.fill()
        for q,v in((168,24),(150,30),(148,20)): oval(c,0,0,q,q); grey(c,v); c.fill()
        for q,v in((128,92),(125,214),(120,232),(117,120),(114,176)): oval(c,0,0,q,q); grey(c,v); c.fill()
        g=cairo.RadialGradient(0,0,84,0,0,114); [g.add_color_stop_rgb(t,v/255,v/255,(v+4)/255) for t,v in((0,62),(.4,104),(1,168))]; oval(c,0,0,113,113); c.set_source(g); c.fill(); g=cairo.LinearGradient(-90,-100,90,100); [g.add_color_stop_rgba(t,1,1,1,a) for t,a in((0,0),(.2,.38),(.33,0),(.62,0),(.78,.26),(1,0))]; oval(c,0,0,126,126); c.set_source(g); c.fill()
        oval(c,0,0,90,90); g=cairo.LinearGradient(-60,-74,60,74); g.add_color_stop_rgb(0,.68,.69,.72); g.add_color_stop_rgb(1,.46,.47,.50); c.set_source(g); c.fill()
        for k in range(5):
            h=opening(k); c.new_path(); [c.line_to(x,-y) for x,y in h]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(6); grey(c,88); c.stroke_preserve(); c.set_line_width(3); grey(c,226); c.stroke_preserve(); grey(c,9); c.fill()
            t=math.radians(90+72*k); c.save(); c.rotate(-t); rounded(c,36,-2.6,84,2.6,2.4); grey(c,62); c.fill(); rounded(c,37,-1.0,84,2.4,1.4); grey(c,120); c.fill()
            for s in(-1,1): c.move_to(34,s*8); c.line_to(88,s*9); c.set_line_width(2.2); c.set_source_rgba(1,1,1,.50); c.stroke()
            c.restore()
        oval(c,0,0,34,34); g=cairo.RadialGradient(-7,-10,3,0,0,36); g.add_color_stop_rgb(0,.80,.81,.84); g.add_color_stop_rgb(1,.40,.41,.44); c.set_source(g); c.fill_preserve(); c.set_line_width(1.4); grey(c,52); c.stroke(); oval(c,0,0,21,21); grey(c,34); c.fill()
        c.new_path(); [c.line_to(17*math.cos(math.pi/3*j),17*math.sin(math.pi/3*j)) for j in range(6)]; c.close_path(); g=cairo.LinearGradient(-12,-14,12,14); g.add_color_stop_rgb(0,.92,.93,.95); g.add_color_stop_rgb(1,.48,.49,.52); c.set_source(g); c.fill(); oval(c,0,0,8,8); grey(c,50); c.fill(); c.restore()      # one nut in the middle, as a racing wheel has
    sheet(DETAIL,wheel)
    def extra(c):
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-3,x1-x0+8,y1-y0+6); grey(c,27); c.fill()
        for v,g,w in((.08,50,1.2),(.14,12,1.2),(.52,44,1.2),(.60,14,1.),(.88,58,1.6),(.95,12,1.4)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-2,x1-x0+8,y1-y0+4); grey(c,28); c.fill()
        for i in range(-2,46):
            X=x0+(x1-x0)*i/44
            for a,b,d in((0,.27,5),(.31,.49,-4),(.51,.69,4),(.73,1,-5)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+d,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        x,y,q=BRAKE; oval(c,x,y,q,q); grey(c,104); c.fill()
        for i in range(12): oval(c,x,y,q*(.46+.52*i/12),q*(.46+.52*i/12)); c.set_line_width(.8); grey(c,136 if i%2 else 88); c.stroke()
        oval(c,x,y,q*.44,q*.44); grey(c,40); c.fill()
        col=dict(dark=(7,7,8),rubber=(22,22,23),chrome=(200,202,208),steel=(118,119,124),black=(19,19,20),satin=(34,34,36),diffuser=(52,52,55),glass=(20,22,26))
        for k,v in col.items(): X,Y=SWATCH[k]; c.rectangle(X-SW/2-4,Y-SW/2,SW+8,SW); c.set_source_rgb(*[u/255 for u in v]); c.fill()
    sheet(DETAIL,extra)
    for n,v in(('body',PAINT_GREY),): X,Y=SWATCH[n]; sheet(PAINT,lambda c:(c.rectangle(X-SW/2-4,Y-SW/2,SW+8,SW),grey(c,v),c.fill()))
    if badge:
        em,q=emblem_of(badge); X,Y,R=[v*K for v in EMBLEM]; n=int(R*2); s=cv2.resize(em,(n,n),interpolation=cv2.INTER_AREA); a,b=int(X-n/2),int(Y-n/2); rgb[b-4:b+n+4,a-4:a+n+4]=(206,208,212); al[b-4:b+n+4,a-4:a+n+4]=DETAIL; rgb[b:b+n,a:a+n]=s
    # 2. the car's skin, from where each texel is on it
    ok=np.isfinite(P0[...,0]); P=P0[ok]; N=N0[ok]; N/=np.maximum(np.linalg.norm(N,axis=1,keepdims=True),1e-6); x,y,z=np.abs(P[:,0]),P[:,1],P[:,2]; aa=.0032
    C=np.ones((len(P),3),'f4')*(PAINT_GREY*np.interp(y,(-.44,-.30,.0),(.86,.95,1.)))[:,None]; A=np.full(len(P),float(PAINT),'f4')
    def over(w,col,kind=None):
        nonlocal C,A
        w=np.clip(w,0,1).astype('f4'); C=C*(1-w[:,None])+np.asarray(col,'f4')*w[:,None]
        if kind is not None: A=A*(1-w)+kind*w
    def soft(q,poly,m,width): d=near_line(q,poly,True); return np.where(m,np.clip(np.where(inside(q,poly),d,-d)/width+.5,0,1),0)
    fill=lambda q,poly,col,kind,m=True:over(soft(q,poly,m,aa),col,kind)
    side,rear,front,up=np.abs(N[:,0])>.45,(z<-1.93)&(N[:,2]<-.35),(z>1.85)&(N[:,2]>.25),N[:,1]>.35; zy=np.c_[z,y]; xz=np.c_[x,z]; xy=np.c_[x,y]
    def gap(q,line,m):
        d=near_line(q,line)
        for w,a in GAP: over(np.where(m,np.clip((w/2-d)/aa+.5,0,1)*a,0),(GAP_GREY,)*3)
    if lines!='none': gap(zy,DOOR,side&(z<.95)&(z>-.7)&(y<.22)&(x>.6))
    # what is cut in the near model, flat, for the far ones
    D_=(12,12,13); fill(zy,INTAKE,D_,DETAIL,side&(np.abs(z)<1.)); fill(xz,HOOD,D_,DETAIL,up&(z>1.)); fill(xy,GRILLE,D_,DETAIL,front&(z>1.95)); fill(xy,DUCT,D_,DETAIL,front&(N[:,1]<.6)); fill(xy,ARCH,(20,20,21),DETAIL,rear); fill(xy,FINS,D_,DETAIL,rear)
    h0,h1,h2=LOUVRE
    for a,b in LOUVRES: fill(xz,[(h0,a),(h1,a),(h2 if b<-1.3 else h1,b),(h0,b)],D_,DETAIL,up&(z<-.9)&(z>-1.6))
    def disc(X,Y,a,b,name,m,h=y):
        U,V,R=LENSES[name]; q=np.hypot((x-X)/a,(h-Y)/b); u=np.clip((U+(x-X)/a*R)*K,0,SIDE-1).astype(int); v=np.clip((V-(h-Y)/b*R)*K,0,SIDE-1).astype(int); over(np.where(m,np.clip((1-q)*a/aa+.5,0,1),0),rgb[v,u],DETAIL)
    nose=(z>1.5)&(N[:,1]>.12); fill(xz,LAMP,(30,30,32),DETAIL,nose); fill(xy,TURN,(222,120,24),DETAIL,front)
    for(X,Y),R,n in CANS: disc(X,Y,R,R,n,nose,z)
    for X,Y,R,n in TAIL: disc(X,Y,R,R,n,rear)
    X,Y,a,b=MARKER; q=np.hypot((z-X)/a,(y-Y)/b); over(np.where(side&(x>.85)&(z>.8),np.clip((1.-q)*b/aa+.5,0,1),0),(222,120,24),DETAIL)      # the fender's small lamp
    a,b,c,d=DOOR_AT; rgb[r((a-4,b-4,c+4,d+4))]=PAINT_GREY; al[r((a-4,b-4,c+4,d+4))]=PAINT; Y0,X0=np.mgrid[int(b*K):int(d*K),int(a*K):int(c*K)]; z0,y0,z1,y1=DOOR_M; e=near_line(np.c_[((X0+.5)/K-a).ravel()/(c-a)*(z1-z0)+z0,(d-(Y0+.5)/K).ravel()/(d-b)*(y1-y0)+y0],DOOR).reshape(X0.shape)
    if lines!='none':
        for w,g in GAP: t=(np.clip((w/2-e)/aa+.5,0,1)*g)[...,None]; q=rgb[Y0,X0]; rgb[Y0,X0]=q*(1-t)+GAP_GREY*t
    rgb[ok]=C; al[ok]=A; rgb+=np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
def small_of(hd):
    a=np.array(hd).astype('f4'); f=SIDE//256; s=a.reshape(256,f,256,f,4).mean((1,3)); v=s[...,3]; s[...,3]=np.where(v<60,0,np.where(v<186,PAINT,DETAIL)); return Image.fromarray(s.round().astype('u1'),'RGBA')
def tga_of(hd,like): return _tga(small_of(hd),like)
