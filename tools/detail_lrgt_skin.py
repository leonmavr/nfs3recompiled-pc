"""lrgt: its texture drawn new at 2048 x 2048, for tools/detail_lrgt.py, and the outlines of its details.

Nothing of the car's old 256 picture is left, so nothing of its grain is: the paint is one flat shade, and tools/detail_lrgt.py
gives every triangle, the far models' too, a place on this sheet.  Two charts hold the panel gaps, the car seen from the side
(z, y) and from above (z, x), both in metres; everything else is a picture or a swatch.  Every px is of a sheet 1536 wide.
Metres here: x from the car's middle, outwards; y up; z ahead."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import rounded, oval, grey, tga_of as _tga
from detail_dcdy_skin import small_of
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255; PAINT_GREY=126
MM=lambda p:[(x*1000,y*1000) for x,y in p]
# ---- the details in metres.  Seen from ahead or behind (x, y); from the side (z, y); from above (x, z)
LAMP=[(.449,.004),(.515,.024),(.610,.052),(.710,.077),(.818,.094),(.830,.082),(.778,-.030),(.744,-.082),(.728,-.094),(.552,-.107),(.534,-.099),(.480,-.030)]; LAMP_DEPTH=.072
BEAMS=((.734,.012,.046,'HEAD',0),(.638,-.010,.041,'HEAD',0),(.700,-.052,.015,'TURN',0),(.555,-.036,.021,'TURN',0)); LEAN=.72; LENS_EDGE=[(.461,.001),(.514,.008),(.563,.023),(.706,.064),(.819,.080),(.734,-.074),(.533,-.090),(.483,-.026)]      # its lamps: x, y, radius, picture, how far behind the skin
TAIL_LAMP=[(.520,.100),(.546,.216),(.556,.226),(.800,.191),(.872,.139),(.922,.086),(.912,.080),(.800,.099)]; TAIL_DEPTH=.013
SLOTS=[[(z,-.300),(z+.026,-.300),(z+.014,-.480),(z-.012,-.480)] for z in(.590,.645,.700,.755)]; SLOT_DEPTH=.034          # behind the front wheel, between the ribs
INTAKE=[(-.340,-.276),(-.130,-.281),(-.160,-.340),(-.355,-.470)]; INTAKE_DEPTH=.060                                       # ahead of the rear wheel
HOOD=[(-.05,2.092),(.30,2.058),(.543,1.968)]; HOOD_SIDE=[(.449,1.742),(.436,1.66),(.392,1.34),(.352,1.128)]; HOOD_LAMP=[(.543,1.968),(.449,1.742)]
DOOR=[(.735,.128),(.800,.030),(.815,-.080),(.808,-.150),(.785,-.168),(-.330,-.158),(-.372,-.140),(-.402,-.060),(-.412,.060),(-.392,.160),(-.362,.243)]
GAP=((.015,.10),(.0052,.55)); GAP_GREY=30          # width in metres, how strong: soft edge, then core
PIPE=(.078,-.252,.060); PIPES_AT=(0.,-.321,.214,-.185)                              # x, y, radius
CAP_AT=(-.655,.352,.044); BADGE_Y=-.078; BADGE_WIDTH=.082; SCRIPT_AT=(.128,.270)      # height and width of the lettering on the tail
# ---- the charts: px a metre and where z = 0, y = .56 (side) and x = 0 (above) are
M=333.; ZY=(768,8,.56); ZX=(768,394)
side_=lambda z,y:(ZY[0]+z*M,ZY[1]+(ZY[2]-y)*M)
above_=lambda x,z:(ZX[0]+z*M,ZX[1]+x*M)
# ---- the pictures' places
WHEEL=(238,990,222); NET=(480,756,1000,961); NET_AT=(0.,-.475,.76,-.175); LENS=(480,980,1000,1190); HEAD=(1068,812,48); TURN=(1168,800,32); CAP=(1262,806,44)
FAR_HEAD=(1020,880,1320,1020); SPOKE=(1030,1414,1090,1500); LIP=(1110,1414,1300,1500); PIPES=(1320,1414,1455,1500); RAMP=(1000,1480,1012,1530); RAMP_Y=(-.53,.25); EMBLEM=(1340,756,1522,968); SCRIPT=(1020,1044,1522,1152); SCREEN=(480,1210,1000,1470); PANE=(1020,1176,1522,1400); BRAKE=(80,1296,66); TREAD=(170,1240,440,1300); WALL=(170,1320,440,1390); HUB=(440,1440,28)
SWATCH={n:(24+27*i,1510) for i,n in enumerate(('dark','rubber','chrome','steel','black','glass','body','shade','red','lens','net','head','satin','pane','gold','cap','floor'))}; SW=18
def box_xy(r,x0,y0,x1,y1): a,b,d,e=r; return lambda x,y:(a+(d-a)*(x-x0)/(x1-x0),e-(e-b)*(y-y0)/(y1-y0))
net_px=box_xy(NET,*NET_AT); screen_px=box_xy(SCREEN,0,.10,.82,.56); pane_px=box_xy(PANE,-.92,.12,.92,.52)
def crop(path,script=False):
    """the supplied picture, cropped to what is on it, with its own see-through"""
    a=np.array(Image.open(path).convert('RGBA'))
    if script: a=a[:,495:]
    if a[...,3].min()>250:                         # on white: what white can be reached from the corner is not the badge
        g=a[...,:3].min(2); m=np.zeros((g.shape[0]+2,g.shape[1]+2),'u1'); cv2.floodFill(a[...,:3].copy(),m,(0,0),(0,0,0),(10,)*3,(10,)*3,4|(255<<8)|cv2.FLOODFILL_MASK_ONLY); a[...,3]=np.where(m[1:-1,1:-1]>0,0,255)
        a[...,3]=cv2.GaussianBlur(cv2.erode(a[...,3],np.ones((5,5),'u1')),(0,0),1.2)
    y,x=np.where(a[...,3]>60); return a[y.min():y.max()+1,x.min():x.max()+1]
def make(emblem=None,script=None,baked=None):
    rgb=np.full((SIDE,SIDE,3),float(PAINT_GREY),'f4'); al=np.full((SIDE,SIDE),float(PAINT),'f4'); r=lambda b:(slice(int(b[1]*K),int(b[3]*K)),slice(int(b[0]*K),int(b[2]*K)))
    rgb[r((0,746,1536,1536))]=14; al[r((0,746,1536,1536))]=DETAIL
    def sheet(kind,fn):
        s=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); c=cairo.Context(s); c.scale(K,K); c.set_antialias(cairo.ANTIALIAS_BEST); fn(c); s.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',s.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w); al[:]=kind*w[...,0]+al*(1-w[...,0])
    def ramp(c,a,b,stops): g=cairo.LinearGradient(*a,*b); [g.add_color_stop_rgb(t,*[v/255 for v in (q if hasattr(q,'__len__') else (q,q,q))]) for t,q in stops]; c.set_source(g)
    rnd=np.random.default_rng(3)
    # 1. the panel gaps: the doors' and the hood's, thin and soft
    def gaps(c):
        c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_cap(cairo.LINE_CAP_ROUND)
        for w,a in GAP:
            c.push_group()
            for f,line in((lambda p:above_(*p),HOOD),(lambda p:above_(*p),HOOD_SIDE),(lambda p:side_(*p),DOOR)):
                q=smooth_line(line) if line is DOOR else line; c.new_path(); [c.line_to(*f(p)) for p in q]; c.set_line_width(w*M); grey(c,GAP_GREY); c.stroke()
            c.pop_group_to_source(); c.paint_with_alpha(a)
    if baked:                                      # the car's own soft shading, clean, under the gaps
        for (x0,y0),g in baked['charts']: h,w=[int(round(v*K)) for v in g.shape]; q=cv2.resize(g,(w,h),interpolation=cv2.INTER_CUBIC); X,Y=int(round(x0*K)),int(round(y0*K)); rgb[Y:Y+h,X:X+w]=q[...,None]
    k=al.copy(); sheet(PAINT,gaps); al[:]=k
    def flank(c):                                  # the skirt's hollow: the intake with its wedge ahead of the rear wheel, the slots behind the front one
        def poly(o): c.new_path(); [c.line_to(*side_(*p)) for p in o]; c.close_path()
        poly([(-.352,-.262),(-.105,-.266),(-.175,-.350),(-.392,-.500),(-.415,-.500)]); grey(c,5); c.fill()
        for o in SLOTS: poly(o); grey(c,4); c.fill()
    sheet(DETAIL,flank)
    def wedge(c):
        def line(a,b,w,v,q): c.move_to(*side_(*a)); c.line_to(*side_(*b)); c.set_line_width(w); grey(c,v,q); c.stroke()
        c.new_path(); [c.line_to(*side_(*p)) for p in((-.378,-.292),(-.120,-.500),(-.418,-.503))]; c.close_path(); g=cairo.LinearGradient(*side_(-.40,-.30),*side_(-.25,-.50)); g.add_color_stop_rgb(0,.60,.60,.60); g.add_color_stop_rgb(1,.36,.36,.36); c.set_source(g); c.fill(); line((-.378,-.292),(-.120,-.500),1.6,196,.9)
        for o in SLOTS: line(o[1],o[2],1.1,170,.7); line(o[3],o[2],1.1,120,.6)
    sheet(PAINT,wedge)
    # 2. nets, lamps
    def net(c):
        x0,y0,x1,y1=NET; mx=(x1-x0)/(NET_AT[2]-NET_AT[0]); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); grey(c,7); c.fill(); c.save(); c.rectangle(x0-3,y0-3,x1-x0+6,y1-y0+6); c.clip(); c.translate(x0,y1); c.scale(mx,-mx); w=.022; e=w/math.sqrt(3); c.set_line_join(cairo.LINE_JOIN_ROUND)
        for wide,v in((.0062,30),(.0032,112)):
            for j in range(-1,18):
                for i in range(-1,37): x,y=(i+(j%2)*.5)*w,j*1.5*e; c.new_path(); [c.line_to(x+e*math.sin(math.pi/3*k),y+e*math.cos(math.pi/3*k)) for k in range(6)]; c.close_path(); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore(); c.new_path()
    sheet(DETAIL,net)
    def lens(c):                                   # a tail lamp, from the middle outwards: red, clear, amber, red; leaning bands of prisms behind dark glass
        x0,y0,x1,y1=LENS; W,H=x1-x0,y1-y0; c.save(); c.rectangle(x0-4,y0-4,W+8,H+8); c.clip(); c.set_source_rgb(.10,0,.01); c.paint(); lean=H*.24
        bands=((-.2,.27,(196,14,18),(255,96,70)),(.27,.43,(168,172,178),(255,255,255)),(.43,.70,(220,96,10),(255,196,90)),(.70,1.3,(178,10,16),(255,80,62)))
        for a,b,col,hot in bands:
            xa,xb=x0+W*a,x0+W*b; c.save(); c.new_path(); [c.line_to(*p) for p in((xa+lean,y0-5),(xb+lean,y0-5),(xb-lean*.0,y1+5),(xa-lean*.0,y1+5))]; c.close_path(); c.clip()
            ramp(c,(0,y0),(0,y1),((0,[v*.42 for v in col]),(.35,[v*.95 for v in col]),(.62,col),(1,[v*.45 for v in col]))); c.paint(); xm=(max(xa,x0)+min(xb,x1))/2+lean*.45; ym=y0+H*.52; c.save(); c.translate(xm,ym); c.scale(max(.5,min(xb,x1)-max(xa,x0))/H*1.1,1); g=cairo.RadialGradient(0,0,0,0,0,H*.55); g.add_color_stop_rgba(0,*[v/255 for v in hot],.95); g.add_color_stop_rgba(.30,*[v/255 for v in hot],.45); g.add_color_stop_rgba(1,*[v/255 for v in hot],0); c.set_source(g); c.paint(); c.restore()
            s=6.5
            for i in range(int((xb-xa+2*lean)/s)+2):
                for j in range(int(H/s)+2):
                    x,y=xa-lean+i*s,y0-3+j*s; e=math.exp(-(((x-xm)/(H*.55))**2+((y-ym)/(H*.42))**2)); v=rnd.random()
                    if x>x1+8 or x<x0-8: continue
                    c.move_to(x,y); c.line_to(x+s,y); c.line_to(x+s/2,y+s/2); c.close_path(); c.set_source_rgba(*[min(1,v_/255*1.1) for v_ in hot],.10+.45*e+.20*v*v); c.fill(); c.move_to(x,y+s); c.line_to(x+s,y+s); c.line_to(x+s/2,y+s/2); c.close_path(); c.set_source_rgba(.05,0,.01,.42*(1-.6*e)); c.fill()
                    if v>.993-.04*e: [(oval(c,x+s/2,y+s/2,p,q),c.set_source_rgba(1,.96,.92,.9),c.fill()) for p,q in((3.2,.55),(.55,2.8),(1.1,1.1))]
            c.restore()
        for a,*_ in bands[1:]: xa=x0+W*a; c.move_to(xa+lean,y0-5); c.line_to(xa,y1+5); c.set_line_width(4.5); c.set_source_rgba(.05,.01,.01,.92); c.stroke(); c.move_to(xa+lean+3,y0-5); c.line_to(xa+3,y1+5); c.set_line_width(1); c.set_source_rgba(1,.8,.75,.35); c.stroke()
        ramp_=cairo.LinearGradient(0,y0,0,y1); [ramp_.add_color_stop_rgba(t,.02,0,.01,a) for t,a in((0,.62),(.22,0),(.88,0),(1,.45))]; c.set_source(ramp_); c.paint(); c.restore(); c.new_path()
    sheet(DETAIL,lens)
    def beam(c,X,Y,R,amber=False):
        oval(c,X,Y,R+4,R+4); grey(c,30); c.fill(); oval(c,X,Y,R,R); c.save(); c.clip()
        g=cairo.RadialGradient(X-R*.12,Y-R*.18,R*.03,X,Y,R); [g.add_color_stop_rgb(t,*[v/255 for v in q]) for t,q in (((0,(255,255,255)),(.20,(226,234,242)),(.46,(112,124,140)),(.62,(58,66,78)),(.80,(168,178,190)),(1,(92,98,108))) if not amber else ((0,(255,240,205)),(.3,(255,176,70)),(.7,(206,104,18)),(1,(110,50,8))))]; c.set_source(g); c.paint()
        for q,a in((.62,.55),(.80,.35)): oval(c,X,Y,R*q,R*q); c.set_line_width(R*.03); c.set_source_rgba(1,1,1,a); c.stroke()
        c.save(); c.translate(X-R*.26,Y-R*.36); c.rotate(-.6); oval(c,0,0,R*.30,R*.13); c.set_source_rgba(1,1,1,.85); c.fill(); c.restore(); c.save(); c.translate(X+R*.34,Y+R*.42); c.rotate(-.7); oval(c,0,0,R*.20,R*.06); c.set_source_rgba(1,1,1,.45); c.fill(); c.restore(); c.restore(); c.new_path()
    sheet(DETAIL,lambda c:(beam(c,*HEAD),beam(c,*TURN,True)))
    def head(c):                                   # the whole headlamp, flat on the car's own lens: a dark housing, a bright bracket, two big lamps and the small ones under smoked glass
        x0,y0,x1,y1=FAR_HEAD; W,H=x1-x0,y1-y0; c.save(); c.rectangle(x0-4,y0-4,W+8,H+8); c.clip(); ramp(c,(0,y0),(0,y1),((0,(26,28,31)),(.4,(74,78,84)),(1,(44,47,52)))); c.paint(); f=box_xy(FAR_HEAD,.44,-.11,.84,.10); k=W/.40; edge=[f(*p) for p in LENS_EDGE]
        c.new_path(); [c.line_to(*p) for p in edge]; c.close_path(); c.set_line_width(16); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_source_rgba(.02,.02,.03,.85); c.stroke()
        q=[(*f(x,y),r_*k) for x,y,r_,n,_ in BEAMS if n=='HEAD']
        for d,v in((11,(196,200,206)),(6,(34,36,40))): c.set_line_cap(cairo.LINE_CAP_ROUND); c.save(); c.scale(1,LEAN); c.move_to(q[0][0],q[0][1]/LEAN); c.line_to(q[1][0],q[1][1]/LEAN); c.set_line_width(2*q[0][2]+d); c.set_source_rgb(*[u/255 for u in v]); c.stroke(); c.restore();
        for x,y,q_,n,_ in BEAMS: X,Y=f(x,y); c.save(); c.translate(X,Y); c.scale(1,LEAN); beam(c,0,0,q_*k,n=='TURN'); c.restore()
        g=cairo.LinearGradient(x0,y0,x0+W*.5,y1); [g.add_color_stop_rgba(t,.85,.92,1,a_) for t,a_ in((0,.22),(.35,.05),(.5,.14),(.52,0),(1,0))]; c.set_source(g); c.paint(); c.restore(); c.new_path()
    sheet(DETAIL,head)
    def metal(c):                                  # a spoke, hub at the top, and the rim's section, outer edge at the left; the painted exhaust
        x0,y0,x1,y1=SPOKE; ramp(c,(x0,0),(x1,0),((0,(112,115,120)),(.12,(236,238,242)),(.32,(196,199,204)),(.5,(222,224,228)),(.68,(196,199,204)),(.88,(236,238,242)),(1,(112,115,120)))); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.fill()
        g=cairo.LinearGradient(0,y0,0,y1); [g.add_color_stop_rgba(t,.05,.06,.07,q) for t,q in((0,.50),(.25,.10),(.8,0),(1,.30))]; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.set_source(g); c.fill()
        x0,y0,x1,y1=LIP; ramp(c,(x0,0),(x1,0),((0,(150,153,158)),(.10,(246,247,250)),(.22,(214,216,220)),(.34,(150,153,158)),(.42,(228,230,234)),(.62,(168,171,176)),(.80,(96,98,103)),(1,(34,35,37)))); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.fill()
        x0,y0,x1,y1=PIPES; c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); grey(c,8); c.fill(); f=box_xy(PIPES,*PIPES_AT); k=(x1-x0)/(PIPES_AT[2]-PIPES_AT[0])
        X,Y=f(PIPE[0],PIPE[1]); R=PIPE[2]*k; oval(c,X,Y,R*1.1,R*1.1); grey(c,2); c.fill(); g=cairo.LinearGradient(X-R*.7,Y-R*.8,X+R*.7,Y+R*.8); [g.add_color_stop_rgb(t,v/255,v/255,(v+4)/255) for t,v in((0,238),(.3,150),(.5,214),(.7,96),(1,176))]; oval(c,X,Y,R,R); c.set_source(g); c.fill(); g=cairo.RadialGradient(X,Y-R*.15,R*.1,X,Y,R*.82); g.add_color_stop_rgb(0,.01,.01,.012); g.add_color_stop_rgb(.75,.05,.05,.055); g.add_color_stop_rgb(1,.22,.22,.24); oval(c,X,Y,R*.82,R*.82); c.set_source(g); c.fill()
    sheet(DETAIL,metal)
    def cap(c):
        X,Y,R=CAP
        for q,v in((1.08,20),(1.,150),(.93,206),(.80,120),(.76,64),(.50,170),(.46,46),(.20,120)): oval(c,X,Y,R*q,R*q); grey(c,v); c.fill()
        for k in range(8): t=k*math.pi/4; oval(c,X+R*.86*math.cos(t),Y+R*.86*math.sin(t),2.1,2.1); grey(c,40); c.fill()
        for k in range(3): t=k*math.pi/3; c.move_to(X-R*.42*math.cos(t),Y-R*.42*math.sin(t)); c.line_to(X+R*.42*math.cos(t),Y+R*.42*math.sin(t)); c.set_line_width(3); grey(c,128); c.stroke()
    sheet(DETAIL,cap)
    # 3. the glass: dark, with the seats and their red belts just to be seen
    def screen(c):
        x0,y0,x1,y1=SCREEN; c.save(); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.clip(); ramp(c,(0,y0),(0,y1),((0,(40,46,54)),(.35,(26,30,36)),(.8,(15,17,20)),(1,(10,11,12)))); c.paint(); f=lambda x,y:screen_px(x,y)
        for w,v in((.34,.20),(.27,.30)): X,Y=f(.36,.30); rounded(c,X-w*.5*634,Y-40,X+w*.5*634,Y+190,42); c.set_source_rgba(.23,.25,.28,v); c.fill()
        for s in(-1,1): X,Y=f(.36+s*.052,.31); c.move_to(X,Y); c.line_to(X+s*7,Y+70); c.set_line_width(15); c.set_source_rgba(.55,.05,.05,.32); c.stroke()
        c.restore(); c.new_path()
    sheet(DETAIL,screen)
    def pane(c):
        x0,y0,x1,y1=PANE; c.save(); c.rectangle(x0-4,y0-4,x1-x0+8,y1-y0+8); c.clip(); ramp(c,(0,y0),(0,y1),((0,(44,50,58)),(.4,(27,31,37)),(1,(13,14,17)))); c.paint(); X,Y=pane_px(-.12,.33); rounded(c,X-34,Y-34,X+34,Y+150,26); c.set_source_rgba(.24,.26,.29,.35); c.fill(); c.restore(); c.new_path()
    sheet(DETAIL,pane); a=slice(int((SCREEN[1]-4)*K),int((SCREEN[3]+4)*K)),slice(int((SCREEN[0]-4)*K),int((SCREEN[2]+4)*K)); rgb[a]=cv2.GaussianBlur(rgb[a],(0,0),3.); a=slice(int((PANE[1]-4)*K),int((PANE[3]+4)*K)),slice(int((PANE[0]-4)*K),int((PANE[2]+4)*K)); rgb[a]=cv2.GaussianBlur(rgb[a],(0,0),3.)
    # 4. the wheel: fifteen spokes, light silver
    def wheel(c):
        X,Y,R=WHEEL; c.save(); c.translate(X,Y); c.scale(R,-R); oval(c,0,0,1.06,1.06); grey(c,24); c.fill()
        for q,v in((1.02,96),(1.0,232),(.972,176),(.960,212),(.938,120),(.930,186)): oval(c,0,0,q,q); grey(c,v); c.fill()
        g=cairo.LinearGradient(-.7,.8,.7,-.8); [g.add_color_stop_rgba(t,1,1,1,a) for t,a in((0,.0),(.2,.5),(.38,0),(.65,0),(.8,.35),(1,0))]; oval(c,0,0,1.,1.); c.set_source(g); c.fill(); oval(c,0,0,.93,.93); g=cairo.RadialGradient(0,0,.2,0,0,.93); [g.add_color_stop_rgb(t,v/255,v/255,v/255) for t,v in((0,150),(.35,196),(1,214))]; c.set_source(g); c.fill()
        c.set_line_join(cairo.LINE_JOIN_ROUND)
        for h in spokes():
            c.new_path(); [c.line_to(*p) for p in h]; c.close_path(); c.set_line_width(.036); grey(c,140); c.stroke_preserve(); c.set_line_width(.016); grey(c,244); c.stroke_preserve(); grey(c,8); c.fill()
        for q,v in((.315,110),(.305,206),(.262,150),(.250,58),(.236,42)): oval(c,0,0,q,q); grey(c,v); c.fill()
        for k in range(10): t=k*math.pi/5; oval(c,.278*math.cos(t),.278*math.sin(t),.013,.013); grey(c,52); c.fill()
        for k in range(5): t=k*2*math.pi/5+.3; oval(c,.180*math.cos(t),.180*math.sin(t),.030,.030); grey(c,150); c.fill(); oval(c,.180*math.cos(t),.180*math.sin(t),.013,.013); grey(c,40); c.fill()
        for q,v in((.125,186),(.108,96),(.098,212),(.050,120),(.040,60)): oval(c,0,0,q,q); grey(c,v); c.fill()
        c.restore()
    sheet(DETAIL,wheel)
    def extra(c):
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-3,x1-x0+8,y1-y0+6); grey(c,36); c.fill()
        for v,g,w in((.06,54,1.4),(.12,12,1.4),(.50,44,1.2),(.57,14,1.),(.86,62,1.8),(.94,10,1.6)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-2,x1-x0+8,y1-y0+4); grey(c,30); c.fill()
        for i in range(-2,46):
            q=x0+(x1-x0)*i/44
            for a,b,d in((0,.27,6),(.31,.49,-5),(.51,.69,5),(.73,1,-6)): c.move_to(q,y0+(y1-y0)*a); c.line_to(q+d,y0+(y1-y0)*b); c.set_line_width(1.5); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        X,Y,q=BRAKE; oval(c,X,Y,q+6,q+6); grey(c,9); c.fill(); oval(c,X,Y,q*.90,q*.90); grey(c,112); c.fill()
        for i in range(10): oval(c,X,Y,q*(.46+.42*i/10),q*(.46+.42*i/10)); c.set_line_width(.9); grey(c,144 if i%2 else 92); c.stroke()
        for i in range(24):
            for j in range(3): t=i*math.pi/12+j*.09; oval(c,X+q*(.54+.12*j)*math.cos(t),Y+q*(.54+.12*j)*math.sin(t),1.3,1.3); grey(c,34); c.fill()
        oval(c,X,Y,q*.42,q*.42); grey(c,40); c.fill()
        col=dict(dark=(6,6,7),rubber=(23,23,24),chrome=(206,208,214),steel=(128,129,133),black=(20,20,21),glass=(20,23,27),red=(196,14,18),lens=(150,16,16),net=(26,26,27),head=(66,69,74),satin=(34,34,36),pane=(22,25,30),gold=(196,146,40),cap=(140,140,144),floor=(10,10,11))
        for n,v in col.items(): X,Y=SWATCH[n]; c.rectangle(X-SW/2-4,Y-SW/2-2,SW+8,SW+4); c.set_source_rgb(*[u/255 for u in v]); c.fill()
    sheet(DETAIL,extra)
    for n,v in(('body',PAINT_GREY),('shade',PAINT_GREY*.55)): X,Y=SWATCH[n]; sheet(PAINT,lambda c:(c.rectangle(X-SW/2-4,Y-SW/2-2,SW+8,SW+4),grey(c,v),c.fill()))
    if baked:                                      # what looks ahead or back: the same shading by height alone
        x0,y0,x1,y1=[int(round(v*K)) for v in RAMP]; rgb[y0-3:y1+3,x0-3:x1+3]=np.interp(np.arange(y0-3,y1+3),[y0,(y0+y1)/2,y1],baked['ramp'])[:,None,None]; al[y0-3:y1+3,x0-3:x1+3]=PAINT
    # 5. the supplied badge and lettering; between lettering and paint the alpha is a mix, so its edge is clean on any colour
    for path,box,back,kind in((emblem,EMBLEM,(20,20,20),DETAIL),(script,SCRIPT,(34,34,36),DETAIL)):
        x0,y0,x1,y1=[int(round(v*K)) for v in box]; rgb[y0-5:y1+5,x0-5:x1+5]=back; al[y0-5:y1+5,x0-5:x1+5]=kind
        if not path: continue
        a=crop(path,path==script).astype('f4'); w=a[...,3:]/255; k=min((x1-x0)/a.shape[1],(y1-y0)/a.shape[0]); s=(int(a.shape[1]*k),int(a.shape[0]*k)); p=cv2.resize(a[...,:3]*w,s,interpolation=cv2.INTER_AREA); w=cv2.resize(w,s,interpolation=cv2.INTER_AREA)[...,None]; X,Y=(x0+x1-s[0])//2,(y0+y1-s[1])//2; q=slice(Y,Y+s[1]),slice(X,X+s[0]); rgb[q]=p+rgb[q]*(1-w); al[q]=DETAIL*w[...,0]+al[q]*(1-w[...,0])
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
def smooth_line(p,cut=.045):
    """a line with its corners rounded, each no further than cut metres from it"""
    p=[np.array(v,float) for v in p]
    for k in range(3):
        o=[p[0]]
        for a,b,c in zip(p,p[1:],p[2:]): d,e=np.linalg.norm(a-b),np.linalg.norm(c-b); o+=[b+(a-b)*min(.3,cut/d),b+(c-b)*min(.3,cut/e)]
        p=o+[p[-1]]; cut/=2
    return p
SPOKES=15
def spokes():
    """the openings between the spokes, in shares of the rim's radius"""
    o=[]; h=180/SPOKES
    for k in range(SPOKES): at=90+2*h*(k+.5); o.append([(q*math.cos(math.radians(at+t)),q*math.sin(math.radians(at+t))) for q,t in((.905,-h+1.9),(.918,0),(.905,h-1.9),(.355,h-6.6),(.355,-h+6.6))])
    return o
def tga_of(hd,like): return _tga(small_of(hd),like)
