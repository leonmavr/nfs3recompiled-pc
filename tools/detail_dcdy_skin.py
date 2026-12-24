"""dcdy: its texture drawn again at 2048 x 2048, for tools/detail_dcdy.py, and the outlines of its details.

Every px is of the game's 256 x 256 picture times six (0 to 1536, y down).  The game's charts stay where they are,
as the far models look at them, but what is on them is not measured on the picture: `places` finds the car's point
under each texel, and the paint, the band and the gaps are drawn from metres, so a line that leaves one chart goes on
in the next at the same point.  Metres here: x from the car's middle, outwards; y up; z ahead."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import rounded, spline, oval, grey, tga_of as _tga
from detail_diab_skin import box
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255; PAINT_GREY=118
BANDS={'white':(222,222,220),'red':(196,16,20),'black':(18,18,19),'paint':None}
# ---- the details in metres
PANEL=[(-.05,.022),(.655,.014),(.703,.003),(.735,-.022),(.764,-.150),(.758,-.180),(.728,-.194),(-.05,-.194)]; PANEL_DEPTH=.024
LAMP=[(.106,-.062),(.112,-.050),(.135,-.044),(.40,-.035),(.700,-.031),(.717,-.038),(.737,-.134),(.727,-.144),(.36,-.144),(.305,-.139),(.245,-.125),(.19,-.119),(.113,-.119),(.106,-.112)]; LAMP_DEPTH=.030
REVERSE=(.36,-.394,.029)
BUMPER_Y=-.27; BUMPER_X=(0,.12,.22,.28,.34,.40,.55,.70,.79); BUMPER_Z=(-2.44,-2.39,-2.33); BUMPER_STEP=(.225,.405); BUMPER_MID=(-.196,-.282); BUMPER_END=(-.214,-.326)       # height of its top and bottom
BUMPER_SECTION=((0,-.014),(.04,.017),(.17,.034),(.74,.036),(.93,.021),(1,-.014))
GUARD_X=.235; PLATE=(.150,-.428,-.304); PIPE=(.36,-.508,-2.55,.052,.026)
GRILLE_FRAME=[(-.05,-.398),(.286,-.390),(.301,-.378),(.298,-.320),(.284,-.307),(-.05,-.301)]
GRILLE=[(-.05,-.387),(.277,-.380),(.288,-.372),(.286,-.325),(.276,-.317),(-.05,-.312)]
CHIN=[(0,2.425,-.655),(.22,2.418,-.655),(.42,2.385,-.650),(.57,2.32,-.640),(.665,2.23,-.625)]                          # its edge: x, z, y
SCALLOP=[(.072,1.700),(.085,1.722),(.415,1.722),(.432,1.700),(.395,1.150),(.098,1.150)]; SCALLOP_Z=(1.165,1.715); SCALLOP_DEPTH=.033
SLIT=[(.15,1.672),(.35,1.672),(.355,1.700),(.145,1.700)]; COWL=[(-.05,.930),(.36,.898),(.36,.858),(-.05,.892)]
SPEAR=((2.075,0,.005),(2.04,.012,.018),(1.80,.014,.026),(1.40,.012,.031),(1.02,.006,.037),(.955,0,.040))               # z, height, half width
PIN=(.575,1.985); SCOOP=(.725,.885,1.255,1.625); SCOOP_HEIGHT=.046
DOOR_UP=[(.40,-.075),(.615,-.060),(.648,-.078),(.660,-.112),(.662,-.185),(.655,-.232),(.632,-.262),(.40,-.262)]
DOOR_LOW=[(.40,-.305),(.622,-.305),(.648,-.325),(.655,-.360),(.655,-.430),(.645,-.468),(.620,-.488),(.40,-.488)]; DOOR_Z=(.405,.655); DOOR_DEPTH=.024
MARK_F=(1.895,-.502,1.985,-.468); MARK_R=(-2.250,-.318,-2.160,-.286); TEXT=(-2.338,-.158,-1.988,-.048)
HANDLE=(-.365,-.235,.012); MIRROR=(.985,.178,.545); MIRROR_R=.060; MIRROR_FOOT=(.882,.098,.600)
FILLER=(.785,-1.80); WIPERS=(((-.36,.140),(.05,.190)),((.15,.140),(.56,.186)))
WING_X=(.762,.655); WING_Y0,WING_Y1=.060,.845; WING_FOOT=(-2.035,-2.330); WING_HEAD=(-2.245,-2.400); WING_FIN=.020; WING_BAR=.030
LID=[(.402,2.262),(.418,2.246),(.712,2.246),(.728,2.262),(.732,2.462),(.720,2.474),(.412,2.474),(.400,2.462)]; LID_RISE=.142; LID_CLEAR=.004; HEAD_R=.064
CARD=(.80,-2.44,2.20); DISH=(.045,.080)
MM=lambda p:[(x*1000,y*1000) for x,y in p]
# the gaps: the hood's and the covers' from above (x, z), the doors' from the side (z, y)
HOOD=[(-.05,2.185),(.25,2.180),(.50,2.160),(.640,2.130),(.652,2.110),(.672,1.70),(.692,1.25),(.700,.965),(.690,.90)]
DOOR=[(.690,.100),(.704,-.05),(.708,-.25),(.703,-.43),(.692,-.545),(.665,-.592),(.60,-.602),(-.40,-.606),(-.452,-.592),(-.474,-.54),(-.487,-.30),(-.482,-.05),(-.470,.135)]
GAP=((.017,.13),(.0052,.62)); GAP_GREY=34          # width in metres, how strong: soft edge, then core
def band_edges(y): d=np.clip(.05-y,0,None); return -2.0+.25*np.clip(d,0,.5),-2.432+.35*d         # the tail's band: its front and rear edge at a height
# ---- the pictures' places
WHEEL=(1300,640,190); OLD_WHEEL=(1320,213,132); OLD_TYRE=192; LENS=(892,1030,1530,1140); TEXT_AT=(892,862,1212,962); PLATE_AT=(1228,862,1432,957); NET=(650,18,1010,108); LOUVRE=(650,124,900,164)
HEAD=(706,232,54); CLEAR=(806,216,34); CAP=(890,220,38); AMBER=(940,190,1016,216); RED=(940,228,1016,254); BRAKE=(990,320,33); TREAD=(650,300,826,358); WALL=(840,300,946,340); SHINE=(1452,862,1500,1000); WING=(678,366,948,510); PILLAR=(194,515,275,718)
SWATCH={n:(1110+24*i,423) for i,n in enumerate(('dark','rubber','chrome','steel','black','glass','band'))}; SW=16; SWATCH.update(body=(1300,423),shade=(1324,423))
HOLE=[(52,-14),(52,14),(80,23),(112,27),(124,20),(124,-20),(112,-27),(80,-23)]     # an opening between two spokes: radius in px of the picture, degrees
def opening(k): return [(r*math.cos(math.radians(90+72*k+a)),r*math.sin(math.radians(90+72*k+a))) for r,a in HOLE]
ZONES=((0,216,282,1176),(282,546,1074,846),(282,846,882,1176),(0,1176,1536,1536))
def places(M,tris):
    """the car's point under each texel (nan where there is none), its way out, and where the bright pillars are"""
    P0=np.full((SIDE,SIDE,3),np.nan,'f4'); N0=np.zeros((SIDE,SIDE,3),'f4'); br=np.zeros((SIDE,SIDE),'u1'); part=M.parts[0]; cx=part.origin[0]; L=[]
    for P,N,U,_,f in tris(M,part):
        P=np.array(P)-[cx,0,0]; q=np.array(U)*[SIDE,-SIDE]+[0,SIDE]
        if f&3 or P[:,0].min()<-.003 or P[:,1].max()>.62: continue
        c=q.mean(0)/K
        if PILLAR[0]<c[0]<PILLAR[2] and PILLAR[1]<c[1]<PILLAR[3] and P[:,2].min()>.2 and P[:,1].max()<.56 and P[:,2].max()<.75: cv2.fillPoly(br,[np.round(q).astype(np.int32)],1); cv2.polylines(br,[np.round(q).astype(np.int32)],True,1,5); continue
        L.append((P,np.array(N),q))
    for margin in(4.,1.5,0.):                      # what is a few texels outside is there too, so nothing bleeds in at an edge
        for P,N,q in L:
            A=np.array([q[1]-q[0],q[2]-q[0]]).T; d=np.linalg.det(A)
            if abs(d)<2: continue
            Ai=np.linalg.inv(A); lo=np.maximum(np.floor(q.min(0)-margin).astype(int),0); hi=np.minimum(np.ceil(q.max(0)+margin).astype(int)+1,SIDE); X,Y=np.meshgrid(np.arange(lo[0],hi[0])+.5,np.arange(lo[1],hi[1])+.5); s=Ai[0,0]*(X-q[0,0])+Ai[0,1]*(Y-q[0,1]); t=Ai[1,0]*(X-q[0,0])+Ai[1,1]*(Y-q[0,1]); w=1-s-t
            hs=[abs(d)/max(np.linalg.norm(e),1e-6) for e in(q[2]-q[1],q[0]-q[2],q[1]-q[0])]; ok=(w*hs[0]>=-margin-.01)&(s*hs[1]>=-margin-.01)&(t*hs[2]>=-margin-.01); b=slice(lo[1],hi[1]),slice(lo[0],hi[0])
            P0[b][ok]=(w[...,None]*P[0]+s[...,None]*P[1]+t[...,None]*P[2])[ok]; N0[b][ok]=(w[...,None]*N[0]+s[...,None]*N[1]+t[...,None]*N[2])[ok]
    return P0,N0,br
def near_line(q,line,closed=False):
    """how far each point is from a line, metres"""
    d=np.full(len(q),9.,'f4'); p=np.array(line,'f4'); p=np.vstack([p,p[:1]]) if closed else p
    for a,b in zip(p,p[1:]): e=b-a; t=np.clip(((q-a)@e)/max(e@e,1e-12),0,1); d=np.minimum(d,np.hypot(*(q-a-t[:,None]*e).T))
    return d
def inside(q,poly):
    p=np.array(poly,'f4'); r=np.zeros(len(q),bool)
    for a,b in zip(p,np.roll(p,-1,0)): c=(a[1]>q[:,1])!=(b[1]>q[:,1]); r^=c&(q[:,0]<(b[0]-a[0])*(q[:,1]-a[1])/((b[1]-a[1]) or 1e-9)+a[0])
    return r
def make(src,where,band='white'):
    P0,N0,bright=where; o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); rgb=cv2.resize(o[...,:3].astype('f4'),(SIDE,SIDE),interpolation=cv2.INTER_CUBIC).clip(0,255); al=np.full((SIDE,SIDE),float(DETAIL),'f4')
    r=lambda b:(slice(int(b[1]*K),int(b[3]*K)),slice(int(b[0]*K),int(b[2]*K)))
    for z in ZONES: rgb[r(z)]=PAINT_GREY; al[r(z)]=PAINT
    rgb[r((640,0,1536,360))]=8; rgb[r((1080,400,1536,1176))]=8; rgb[r((882,846,1536,1176))]=8; al[r((1412,1180,1536,1536))]=PAINT
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def sheet(kind,fn):
        L=Layer(); fn(L.c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    bc=BANDS[band]; bcol=np.array(bc if bc else (215,)*3,'f4'); bkind=DETAIL if bc else PAINT; rnd=np.random.default_rng(5)
    # 1. the near model's own pictures
    def ramp(c,a,b,stops): g=cairo.LinearGradient(*a,*b); [g.add_color_stop_rgb(t,*[v/255 for v in (q if hasattr(q,'__len__') else (q,q,q))]) for t,q in stops]; c.set_source(g)
    def lens(c):                                   # a tail lamp: three bulbs behind a red glass of prisms, dark between them, sparks where a facet catches the light
        x0,y0,x1,y1=LENS; W,H=x1-x0,y1-y0; c.rectangle(x0-3,y0-3,W+6,H+6); c.set_source_rgb(.12,0,.01); c.fill(); c.save(); c.rectangle(x0-1,y0-1,W+2,H+2); c.clip()
        ramp(c,(0,y0),(0,y1),((0,(74,2,8)),(.30,(168,8,16)),(.62,(206,14,20)),(1,(96,3,9)))); c.paint(); bulbs=[(x0+W*f,y0+H*.52) for f in(.17,.50,.83)]
        for X,Y in bulbs: c.save(); c.translate(X,Y); c.scale(1.9,1); g=cairo.RadialGradient(0,0,0,0,0,H*.62); [g.add_color_stop_rgba(t,*q) for t,q in((0,(1,.62,.48,.95)),(.16,(1,.30,.20,.75)),(.5,(.95,.08,.08,.35)),(1,(.6,0,0,0)))]; c.set_source(g); c.paint(); c.restore()
        s=5.2; nx,ny=int(W/s)+1,int(H/s)+1
        for i in range(nx):
            for j in range(ny):
                x,y=x0+i*s,y0+j*s; e=max(math.exp(-(((x-X)/(H*.95))**2+((y-Y)/(H*.42))**2)) for X,Y in bulbs); v=rnd.random(); lit=.10+.55*e+.22*v*v
                c.move_to(x,y); c.line_to(x+s,y); c.line_to(x+s/2,y+s/2); c.close_path(); c.set_source_rgba(1,.42+.4*e,.36+.35*e,lit); c.fill()
                c.move_to(x,y+s); c.line_to(x+s,y+s); c.line_to(x+s/2,y+s/2); c.close_path(); c.set_source_rgba(.10,0,.02,.50*(1-.55*e)); c.fill()
                c.move_to(x+s,y); c.line_to(x+s,y+s); c.line_to(x+s/2,y+s/2); c.close_path(); c.set_source_rgba(.28,0,.02,.34*(1-.5*e)); c.fill()
                if v>.955-.10*e: q=.9+1.5*rnd.random(); [(oval(c,x+s/2,y+s/2,a,b),c.set_source_rgba(1,.93,.88,.92),c.fill()) for a,b in((q*1.7,.42),(.42,q*1.5),(.95,.95))]
        for f in(.335,.665): c.rectangle(x0+W*f-1.6,y0,3.2,H); c.set_source_rgba(.07,0,.01,.88); c.fill(); c.rectangle(x0+W*f+1.6,y0,1,H); c.set_source_rgba(1,.45,.4,.35); c.fill()
        g=cairo.LinearGradient(0,y0,0,y0+H*.34); g.add_color_stop_rgba(0,.02,0,0,.80); g.add_color_stop_rgba(1,.02,0,0,0); c.set_source(g); c.paint(); c.restore(); c.new_path()        # the socket's shade
    sheet(DETAIL,lens)
    def word(c,text,x,y,w,h):
        c.select_font_face('DejaVu Sans Condensed',cairo.FONT_SLANT_NORMAL,cairo.FONT_WEIGHT_BOLD); c.set_font_size(100); e=c.text_extents(text); c.save(); c.translate(x-w/2,y+h/2); c.scale(w/e.width,h/e.height); c.move_to(-e.x_bearing,-(e.y_bearing+e.height)); c.show_text(text); c.restore()
    dark=max(bcol)<90; ink=205 if dark else 16
    sheet(bkind,lambda c:(c.rectangle(TEXT_AT[0]-4,TEXT_AT[1]-4,TEXT_AT[2]-TEXT_AT[0]+8,TEXT_AT[3]-TEXT_AT[1]+8),c.set_source_rgb(*[v/255 for v in bcol]),c.fill()))
    sheet(DETAIL,lambda c:(grey(c,ink),word(c,'DAYTONA',(TEXT_AT[0]+TEXT_AT[2])/2,(TEXT_AT[1]+TEXT_AT[3])/2,282,68)))
    def plate(c):
        x0,y0,x1,y1=PLATE_AT; W,H=x1-x0,y1-y0; c.rectangle(x0-3,y0-3,W+6,H+6); grey(c,226); c.fill(); rounded(c,x0+5,y0+5,x1-5,y1-5,6); c.set_line_width(1.6); grey(c,128); c.stroke(); grey(c,58); word(c,'DAYTONA',(x0+x1)/2,(y0+y1)/2,W*.68,H*.34)
        for a in(.2,.8): oval(c,x0+W*a,y0+12,3,3); grey(c,120); c.fill()
    sheet(DETAIL,plate)
    def net(c):                                    # the nose's grille, drawn along its slope: amber lamps at the ends, and true hexagons before them
        x0,y0,x1,y1=NET; W,H=x1-x0,y1-y0; c.rectangle(x0-3,y0-3,W+6,H+6); grey(c,8); c.fill(); c.save(); c.rectangle(x0-1,y0-1,W+2,H+2); c.clip(); a,b=x0+W*.775,x0+W*.985
        ramp(c,(0,y0),(0,y1),((0,(120,60,14)),(.4,(226,128,34)),(1,(120,58,12)))); c.rectangle(a,y0+4,b-a,H-8); c.fill(); g=cairo.RadialGradient((a+b)/2,(y0+y1)/2,2,(a+b)/2,(y0+y1)/2,30); g.add_color_stop_rgba(0,1,.92,.70,.95); g.add_color_stop_rgba(1,1,.6,.2,0); c.set_source(g); c.rectangle(a,y0+4,b-a,H-8); c.fill()
        c.translate(x0,y1); mx,my=W/.288,H/.158; c.scale(mx,-my); w=.0190; e=w/math.sqrt(3)
        for wide,v in((.0055,26),(.0030,112)):
            for j in range(-1,12):
                for i in range(-1,17): x,y=(i+(j%2)*.5)*w,j*1.5*e; c.new_path(); [c.line_to(x+e*math.sin(math.pi/3*k),y+e*math.cos(math.pi/3*k)) for k in range(6)]; c.close_path(); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore(); c.new_path()
    sheet(DETAIL,net)
    def louvre(c):
        x0,y0,x1,y1=LOUVRE; c.rectangle(x0-3,y0-3,x1-x0+6,y1-y0+6); grey(c,20); c.fill()
        for i in range(42): x=x0+(x1-x0)*(i+.5)/42; rounded(c,x-1.6,y0+6,x+1.6,y1-5,1.4); grey(c,3); c.fill(); c.rectangle(x+1.7,y0+7,.9,y1-y0-13); grey(c,78); c.fill()
    sheet(DETAIL,louvre)
    def head(c):                                   # a round sealed beam
        X,Y,R=HEAD; oval(c,X,Y,R+4,R+4); grey(c,150); c.fill(); g=cairo.RadialGradient(X,Y-R*.05,R*.05,X,Y,R); [g.add_color_stop_rgb(t,*[v/255 for v in q]) for t,q in((0,(255,255,252)),(.18,(244,246,248)),(.45,(196,202,208)),(.75,(222,226,230)),(1,(128,134,142)))]; c.set_source(g); oval(c,X,Y,R,R); c.fill(); c.save(); oval(c,X,Y,R,R); c.clip()
        for i in range(-15,16):
            x=X+i*3.5; c.rectangle(x-.6,Y-R,1.1,2*R); c.set_source_rgba(1,1,1,.55); c.fill(); c.rectangle(x+.8,Y-R,1.0,2*R); c.set_source_rgba(.22,.25,.30,.30); c.fill()
        for y,h in((-.52,1.2),(-.18,1.6),(.18,1.6),(.52,1.2)): c.rectangle(X-R,Y+R*y,2*R,h); c.set_source_rgba(.2,.22,.27,.45); c.fill()
        c.rectangle(X-R*.42,Y-R*.18,R*.84,R*.36); c.set_source_rgba(1,1,1,.38); c.fill()
        for k in range(46): a=rnd.random()*6.283; d=R*.92*rnd.random()**.5; q=.8+2*rnd.random(); oval(c,X+d*math.cos(a),Y+d*math.sin(a),q*.6,q*1.4); c.set_source_rgba(1,1,1,.75); c.fill()
        c.restore(); oval(c,X,Y,R-1,R-1); c.set_line_width(1.4); grey(c,86); c.stroke()
        X,Y,R=CLEAR; oval(c,X,Y,R+3,R+3); grey(c,60); c.fill(); oval(c,X,Y,R,R); g=cairo.RadialGradient(X,Y,1,X,Y,R); [g.add_color_stop_rgb(t,v/255,v/255,v/255) for t,v in((0,255),(.3,226),(.7,168),(1,110))]; c.set_source(g); c.fill()
        for k in range(1,6): oval(c,X,Y,R*k/6,R*k/6); c.set_line_width(.9); grey(c,96,.55); c.stroke()
        for k in range(24): t=k*math.pi/12; c.move_to(X+R*.3*math.cos(t),Y+R*.3*math.sin(t)); c.line_to(X+R*.95*math.cos(t),Y+R*.95*math.sin(t)); c.set_line_width(.7); grey(c,90,.45); c.stroke()
    sheet(DETAIL,head)
    def small(c):
        for (x0,y0,x1,y1),col in((AMBER,(236,130,24)),(RED,(204,18,24))):
            c.rectangle(x0-2,y0-2,x1-x0+4,y1-y0+4); grey(c,20); c.fill(); ramp(c,(0,y0),(0,y1),((0,[v*.55 for v in col]),(.5,col),(1,[v*.6 for v in col]))); c.rectangle(x0+1.5,y0+1.5,x1-x0-3,y1-y0-3); c.fill()
            for i in range(int((x1-x0)/3.4)): c.rectangle(x0+2+i*3.4,y0+2,1.3,y1-y0-4); c.set_source_rgba(1,.85,.7,.30); c.fill()
            g=cairo.RadialGradient((x0+x1)/2,(y0+y1)/2,1,(x0+x1)/2,(y0+y1)/2,15); g.add_color_stop_rgba(0,1,.95,.85,.7); g.add_color_stop_rgba(1,1,.8,.6,0); c.set_source(g); c.rectangle(x0+2,y0+2,x1-x0-4,y1-y0-4); c.fill()
        X,Y,R=CAP
        for q,v in((1.06,170),(.92,214),(.66,120),(.60,206),(.52,60),(.50,150),(.30,196),(.12,90)): oval(c,X,Y,R*q,R*q); grey(c,v); c.fill()
        for k in range(6): t=k*math.pi/3; oval(c,X+R*.79*math.cos(t),Y+R*.79*math.sin(t),1.9,1.9); grey(c,70); c.fill()
    sheet(DETAIL,small)
    def shine(c): x0,y0,x1,y1=SHINE; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); ramp(c,(0,y0),(0,y1),((0,(188,192,200)),(.18,(236,239,244)),(.36,(206,210,217)),(.50,(150,154,162)),(.56,(96,98,104)),(.68,(150,151,154)),(.86,(204,204,206)),(1,(92,93,96)))); c.fill()        # bright metal: sky, horizon, ground
    sheet(DETAIL,shine)
    # 2. the wheel: a polished lip, a deep barrel, five spokes, the nuts round a plain cap; the far models' the same with its tyre
    def wheel(c,cx,cy,R,tyre=0):
        c.save(); c.translate(cx,cy); c.scale(R/190.,R/190.)
        if tyre: oval(c,0,0,tyre*190/R,tyre*190/R); grey(c,20); c.fill(); oval(c,0,0,tyre*160/R,tyre*160/R); c.set_line_width(2.5); grey(c,46); c.stroke()
        for r_,v in((192,120),(187,236),(181,168),(178,242),(172,206)): oval(c,0,0,r_,r_); grey(c,v); c.fill()
        g=cairo.RadialGradient(0,0,130,0,0,171); [g.add_color_stop_rgb(t,v/255,v/255,(v+4)/255) for t,v in((0,52),(.3,96),(.7,150),(1,196))]; oval(c,0,0,170,170); c.set_source(g); c.fill()
        g=cairo.LinearGradient(-130,-150,130,150); [g.add_color_stop_rgba(t,1,1,1,a) for t,a in((0,0),(.2,.42),(.33,0),(.62,0),(.78,.28),(1,0))]; oval(c,0,0,186,186); c.set_source(g); c.fill()
        oval(c,0,0,134,134); g=cairo.LinearGradient(-90,-110,90,110); g.add_color_stop_rgb(0,.70,.70,.72); g.add_color_stop_rgb(1,.50,.50,.52); c.set_source(g); c.fill()
        for k in range(5):
            t=math.radians(54+72*k); c.save(); c.rotate(-t)
            for w,v,a in((17,232,.40),(9,250,.55),(3,255,.6)): c.move_to(38,-w*.45); c.line_to(126,-w*.62); c.line_to(126,w*.62); c.line_to(38,w*.45); c.close_path(); grey(c,v,a); c.fill()
            c.restore(); h=opening(k); c.new_path(); [c.line_to(x,-y) for x,y in h]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(9); grey(c,96); c.stroke_preserve(); c.set_line_width(5); grey(c,236); c.stroke_preserve(); grey(c,9); c.fill()
        oval(c,0,0,47,47); g=cairo.RadialGradient(-10,-14,4,0,0,50); g.add_color_stop_rgb(0,.82,.82,.84); g.add_color_stop_rgb(1,.44,.44,.46); c.set_source(g); c.fill_preserve(); c.set_line_width(1.6); grey(c,60); c.stroke()
        for k in range(5): t=math.radians(54+72*k); x,y=33*math.cos(t),-33*math.sin(t); oval(c,x,y,8.4,8.4); grey(c,34); c.fill(); c.new_path(); [c.line_to(x+6.4*math.cos(math.pi/3*j+t),y+6.4*math.sin(math.pi/3*j+t)) for j in range(6)]; c.close_path(); grey(c,222); c.fill(); oval(c,x,y,2.8,2.8); grey(c,80); c.fill()
        oval(c,0,0,20,20); grey(c,44); c.fill(); oval(c,0,0,17.5,17.5); g=cairo.LinearGradient(-12,-14,12,14); g.add_color_stop_rgb(0,.95,.95,.96); g.add_color_stop_rgb(1,.52,.52,.54); c.set_source(g); c.fill(); c.restore()
    sheet(DETAIL,lambda c:(c.rectangle(1040,0,496,410),grey(c,20),c.fill(),wheel(c,*OLD_WHEEL,OLD_TYRE),oval(c,WHEEL[0],WHEEL[1],203,203),grey(c,20),c.fill(),wheel(c,*WHEEL)))
    def extra(c):
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-3,x1-x0+8,y1-y0+6); grey(c,27); c.fill()
        for v,g,w in((.08,52,1.2),(.14,12,1.2),(.52,46,1.2),(.60,14,1.0),(.88,60,1.6),(.95,12,1.4)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-2,x1-x0+8,y1-y0+4); grey(c,28); c.fill()
        for i in range(-2,46):
            X=x0+(x1-x0)*i/44
            for a,b,d in((0,.27,5),(.31,.49,-4),(.51,.69,4),(.73,1,-5)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+d,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        x,y,q=BRAKE; oval(c,x,y,q,q); grey(c,104); c.fill()
        for i in range(12): oval(c,x,y,q*(.46+.52*i/12),q*(.46+.52*i/12)); c.set_line_width(.8); grey(c,136 if i%2 else 88); c.stroke()
        oval(c,x,y,q*.44,q*.44); grey(c,40); c.fill()
        col=dict(dark=(7,7,8),rubber=(22,22,23),chrome=(200,202,208),steel=(128,129,133),black=(19,19,20),glass=(20,22,26))
        for k,v in col.items(): X,Y=SWATCH[k]; c.rectangle(X-SW/2-3,Y-SW/2,SW+6,SW); c.set_source_rgb(*[u/255 for u in v]); c.fill()
    sheet(DETAIL,extra)
    def flat(name,v,kind): X,Y=SWATCH[name]; sheet(kind,lambda c:(c.rectangle(X-SW/2-3,Y-SW/2,SW+6,SW),c.set_source_rgb(*[u/255 for u in v]),c.fill()))
    flat('band',bcol,bkind); flat('body',(PAINT_GREY,)*3,PAINT); flat('shade',(PAINT_GREY*.62,)*3,PAINT); q=r(WING); rgb[q]=bcol; al[q]=bkind
    # 3. the car's skin, from where each texel is on it
    ok=np.isfinite(P0[...,0]); P=P0[ok]; N=N0[ok]; N/=np.maximum(np.linalg.norm(N,axis=1,keepdims=True),1e-6); x,y,z=np.abs(P[:,0]),P[:,1],P[:,2]; C=rgb[ok]; A=al[ok]; aa=.0032
    def over(w,col,kind=None):
        nonlocal C,A
        w=np.clip(w,0,1).astype('f4'); C=C*(1-w[:,None])+np.asarray(col,'f4')*w[:,None]
        if kind is not None: A=A*(1-w)+kind*w
    def fill(q,poly,col,kind,m=True): d=near_line(q,poly,True); over(np.where(m,np.clip(np.where(inside(q,poly),d,-d)/aa+.5,0,1),0),col,kind)
    side,top,rear,front=np.abs(N[:,0])>.45,N[:,1]>.30,(z<-2.38)&(N[:,2]<-.35),(z>2.1)
    f,b=band_edges(y); f,b=f-.014,b+.014; rearward=~((z<-2.40)&(N[:,2]<-.55)&(N[:,1]<.6)); over(np.where(rearward,np.clip((f-z)/aa+.5,0,1)*np.clip((z-b)/aa+.5,0,1),0),bcol,bkind)
    zy=np.c_[z,y]; xz=np.c_[x,z]; xy=np.c_[x,y]
    def gap(q,line,m,closed=False):
        d=near_line(q,line,closed)
        for w,a in GAP: over(np.where(m,np.clip((w/2-d)/aa+.5,0,1)*a,0),(GAP_GREY,)*3)
    gap(xz,HOOD,(z>.80)&(N[:,1]>.35)); gap(xz,LID,front&(N[:,1]>.35),True); gap(zy,DOOR,(np.abs(N[:,0])>.40)&(z<.9)&(z>-.7)&(y<.16))
    # what is cut in the near model, flat, for the far ones
    lx0,ly0,lx1,ly1=(lambda a:(*a.min(0),*a.max(0)))(np.array(LAMP)); fill(xy,PANEL,(17,17,18),DETAIL,rear)
    d=near_line(xy,LAMP,True); w=np.where(rear&inside(xy,LAMP),np.clip(d/aa+.5,0,1),0); u=np.clip((LENS[0]+(x-lx0)/(lx1-lx0)*(LENS[2]-LENS[0]))*K,0,SIDE-1).astype(int); v=np.clip((LENS[3]-(y-ly0)/(ly1-ly0)*(LENS[3]-LENS[1]))*K,0,SIDE-1).astype(int); over(w,rgb[v,u],DETAIL)
    k=np.clip((x-BUMPER_STEP[0])/(BUMPER_STEP[1]-BUMPER_STEP[0]),0,1); y1=BUMPER_MID[0]*(1-k)+BUMPER_END[0]*k; y0=BUMPER_MID[1]*(1-k)+BUMPER_END[1]*k; t=(y-y0)/(y1-y0); over(np.where((z<-2.34)&(N[:,1]<.7),np.clip((y1-y)/aa+.5,0,1)*np.clip((y-y0)/aa+.5,0,1),0),np.interp(t,(0,.15,.4,.6,.85,1),(70,96,210,150,236,120))[:,None]*np.ones(3),DETAIL)
    X,Y,_=PLATE; fill(xy,[(-.05,PLATE[1]),(X,PLATE[1]),(X,PLATE[2]),(-.05,PLATE[2])],(222,222,222),DETAIL,rear); over(np.where(rear,np.clip((REVERSE[2]-np.hypot(x-REVERSE[0],y-REVERSE[1]))/aa+.5,0,1),0),(196,198,200),DETAIL)
    fill(xy,GRILLE_FRAME,(20,20,21),DETAIL,front&(N[:,1]>.2)); fill(zy,box(MARK_F[0],MARK_F[1],MARK_F[2],MARK_F[3]),(214,112,22),DETAIL,side&(z>1.8)); fill(zy,box(MARK_R[0],MARK_R[1],MARK_R[2],MARK_R[3]),(184,18,22),DETAIL,side&(z<-2))
    rgb[ok]=C; al[ok]=A; al[bright>0]=DETAIL; rgb[bright>0]=(206,207,212)
    rgb+=np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
def small_of(hd):
    a=np.array(hd).astype('f4'); f=SIDE//256; s=a.reshape(256,f,256,f,4).mean((1,3)); v=s[...,3]; s[...,3]=np.where(v<60,0,np.where(v<186,PAINT,DETAIL)); return Image.fromarray(s.round().astype('u1'),'RGBA')
def tga_of(hd,like): return _tga(small_of(hd),like)
