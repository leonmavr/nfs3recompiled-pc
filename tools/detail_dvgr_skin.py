"""dvgr: its texture drawn again at 2048 x 2048, for tools/detail_dvgr.py, and the outlines of its details.

Every px is of the car's 256 x 256 picture times six (0 to 1536, y down).  The charts stay where they are, as the
far models look at them; `places` finds the car's point under each texel and the paint, the stripes and the gaps are
drawn from metres.  Metres here: x from the car's middle, outwards; y up; z ahead.  Pictures of lenses and the
plate come from the folder given with --parts (the supplied 1996 GTS), the badge from --badge; plain or none without."""
import io, math
from pathlib import Path
import cairo, cv2, numpy as np, shapely
from PIL import Image
from detail_corv_skin import rounded, oval, grey, tga_of as _tga
from detail_diab_skin import box
from detail_dcdy_skin import near_line, inside, small_of
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255; PAINT_GREY=114; WHITE=(214,214,211)
MM=lambda p:[(x*1000,y*1000) for x,y in p]
# ---- the details in metres.  Seen from ahead or behind (x, y); from the side (z, y); from above (x, z)
LAMP=[(.424,-.024),(.436,.004),(.470,.026),(.530,.053),(.620,.079),(.700,.095),(.756,.098),(.805,.082),(.843,.052),(.862,.018),(.862,-.016),(.846,-.036),(.800,-.043),(.700,-.040),(.600,-.037),(.500,-.034),(.440,-.032)]
LAMP_DEPTH=.052                                     # the headlamp's housing
BEAMS=((.772,.022,.050,'HEAD1',.056),(.660,.018,.044,'HEAD2',.056),(.560,.006,.026,'TURN',.040))        # its lamps: x, y, radius, picture, how far behind the skin
FOG=(.735,-.272,.063)
NACA=[(-.05,1.600),(.098,1.600),(.114,1.606),(.118,1.622),(.098,1.652),(.066,1.692),(.052,1.725),(-.05,1.725)]; NACA_Z=(1.600,1.725); NACA_DEPTH=.046
def leaf(a,b,w):
    """one louvre: its front edge's inner and outer ends (x, z), and how long it is towards the rear"""
    (x0,z0),(x1,z1)=a,b; return [(x0,z0),(x1,z1),(x1,z1-w),(x0,z0-w)]
OUTER=[leaf((.400,.862+.074*i),(.572-.004*i,.775+.074*i),.040) for i in range(6)]            # beside the stripe, over the wheels
INNER=[leaf((.070,.930+.078*i),(.262-.010*i,.904+.078*i),.040) for i in range(5)]            # in the stripes
LOUVRE_DEPTH=.022
COWL=[(.452,.655),(.500,.690),(.560,.700),(.612,.680),(.632,.640),(.612,.606),(.560,.594),(.500,.610)]; COWL_DEPTH=.018
TAIL_LAMP=[(.462,.074),(.472,.058),(.492,.052),(.62,.052),(.762,.052),(.778,.060),(.782,.078),(.768,.108),(.742,.134),(.710,.148),(.672,.154),(.58,.161),(.500,.164),(.474,.156),(.462,.136)]
TAIL_LOW=[(.462,.001),(.468,.014),(.482,.019),(.62,.017),(.768,.012),(.781,.004),(.784,-.007),(.776,-.018),(.762,-.022),(.62,-.021),(.482,-.018),(.467,-.012)]
OUTLET=[(.505,-.212),(.520,-.224),(.775,-.224),(.792,-.212),(.792,-.186),(.775,-.174),(.520,-.174),(.505,-.186)]; OUTLET_MID=[(-.05,-.224),(.330,-.224),(.345,-.212),(.345,-.186),(.330,-.174),(-.05,-.174)]; OUTLET_DEPTH=.036
PIPE=(-.512,-.392,.088,.043)                        # the side exhaust's opening: z, y, half length, half height
MARK=(1.685,-.100,1.765,-.066); PLATE=(.150,-.012,.138); EMBLEM_WIDTH=.094; EMBLEM_Y=-.068; EMBLEM_RAISED=(.0030,.0062)
FILLER=(.665,-1.595); MIRROR=(.862,.318,.105)
HOOD=[(-.05,2.050),(.20,2.040),(.424,2.045)]; HOOD_SIDE=[(.424,2.000),(.500,1.62),(.590,1.18),(.655,.82),(.712,.48),(.745,.26)]
DOOR=[(-.705,.215),(-.690,.120),(-.650,.000),(-.605,-.130),(-.572,-.240),(-.545,-.296),(-.500,-.312),(.36,-.340),(.450,-.335),(.485,-.300)]; DOOR_TOP=[(.436,.080),(.405,.135)]
GAP=((.016,.10),(.0050,.55)); GAP_GREY=34
STRIPE_IN=.050; STRIPE_Z=(-2.4,-2.05,-1.75,-.87,-.10,.60,1.00,1.60,2.00,2.25); STRIPE_X=(.455,.455,.445,.445,.430,.372,.335,.280,.242,.212)
# ---- the pictures' places
WHEEL=(560,200,170); OLD_WHEEL=(190.5,573,160); NET=(760,10,1332,428); NET_AT=(0.,-.52,.52,-.14); LENS=(760,445,1120,581); LOW=(760,595,1120,640); PLATE_AT=(1140,445,1350,550)
HEAD1=(800,700,42); HEAD2=(900,700,42); FOGP=(1000,700,42); TURN=(1088,700,30); CAP=(1175,700,42); AMBER=(1140,565,1220,599); EMBLEM=(385,400,555,556); BRAKE=(650,692,50); TREAD=(570,400,740,460); WALL=(570,480,700,530)
SWATCH={n:(24+24*i,30) for i,n in enumerate(('dark','rubber','chrome','steel','black','glass','white','body','shade','deep','red','net'))}; SW=16
NOSE=(0,60,360,340); NOSE_AT=(0.,1.5,.9,2.2)       # the front of the hood once more, from above: x, z; where the car's own charts share texels
def nose(p): return NOSE[0]+(p[0]-NOSE_AT[0])*400,NOSE[3]-(p[2]-NOSE_AT[1])*400
def nose_chart():
    """two flat triangles for `places`"""
    a,b,d,e=NOSE_AT; q=[np.array(v,float) for v in((a,0,b),(d,0,b),(d,0,e),(a,0,e))]; return [([q[i] for i in t],[np.array([0,1.,0])]*3,[nose(q[i]) for i in t]) for t in((0,1,2),(0,2,3))]
def less(o,d): return list(shapely.Polygon(o).buffer(-d).exterior.coords)[:-1]     # an outline drawn a little small: under a cut, so nothing of it shows beside the cut
def spokes():
    """the openings of the ten spokes, five pairs: (radius in shares of the rim, degrees); between the two of a pair, then between two pairs"""
    a=[(.905,-9.5),(.905,9.5),(.52,12.),(.40,8.),(.40,-8.),(.52,-12.)]; b=[(.900,-20.5),(.915,-7),(.915,7),(.900,20.5),(.46,9.),(.46,-9.)]
    o=[]
    for k in range(5):
        for q,at in((a,270+72*k),(b,306+72*k)): o.append([(r*math.cos(math.radians(at+t)),r*math.sin(math.radians(at+t))) for r,t in q])
    return o
CHARTS=((942,1065,1506,1530),(426,774,1470,1518),(96,774,372,1529),(534,1154,813,1530))
def places(L):
    """the car's point under each texel of the skin (nan where there is none), and its way out; L: triangles (P, N, px) of the car's right half"""
    P0=np.full((SIDE,SIDE,3),np.nan,'f4'); N0=np.zeros((SIDE,SIDE,3),'f4')
    for margin in(5.,1.5,0.):
        for P,N,q in L:
            q=np.asarray(q)*K; A=np.array([q[1]-q[0],q[2]-q[0]]).T; d=np.linalg.det(A)
            if abs(d)<2: continue
            Ai=np.linalg.inv(A); lo=np.maximum(np.floor(q.min(0)-margin).astype(int),0); hi=np.minimum(np.ceil(q.max(0)+margin).astype(int)+1,SIDE); X,Y=np.meshgrid(np.arange(lo[0],hi[0])+.5,np.arange(lo[1],hi[1])+.5); s=Ai[0,0]*(X-q[0,0])+Ai[0,1]*(Y-q[0,1]); t=Ai[1,0]*(X-q[0,0])+Ai[1,1]*(Y-q[0,1]); w=1-s-t
            hs=[abs(d)/max(np.linalg.norm(e),1e-6) for e in(q[2]-q[1],q[0]-q[2],q[1]-q[0])]; ok=(w*hs[0]>=-margin-.01)&(s*hs[1]>=-margin-.01)&(t*hs[2]>=-margin-.01); b=slice(lo[1],hi[1]),slice(lo[0],hi[0])
            P0[b][ok]=(w[...,None]*P[0]+s[...,None]*P[1]+t[...,None]*P[2])[ok]; N0[b][ok]=(w[...,None]*N[0]+s[...,None]*N[1]+t[...,None]*N[2])[ok]
    return P0,N0
def emblem_mask(path):
    """how silver each px of the badge's picture is, cropped to the shield: the biggest shape; what stands under it (a name) is left out"""
    g=cv2.cvtColor(np.array(Image.open(path).convert('RGB')),cv2.COLOR_RGB2GRAY); n,lab,st,_=cv2.connectedComponentsWithStats((g>85).astype('u1'),connectivity=8); k=1+int(np.argmax(st[1:,2]*st[1:,3])); x,y,w,h=st[k][:4]; keep=np.zeros_like(g)
    for i in range(1,n):
        a,b,c,d=st[i][:4]
        if a>=x-2 and b>=y-2 and a+c<=x+w+2 and b+d<=y+h+2: keep[lab==i]=1
    keep=cv2.dilate(keep,np.ones((3,3),'u1')); return np.clip((g.astype('f4')*keep-40)/90,0,1)[y-1:y+h+1,x-1:x+w+1]
def emblem_shapes(path):
    """the shield's outline and its silver, as polygons in px of the picture"""
    m=(emblem_mask(path)>.5).astype('u1'); H,W=m.shape; c,_=cv2.findContours(m,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE); big=max(c,key=cv2.contourArea)[:,0]; shield=shapely.Polygon(big).buffer(1.5).simplify(1.6)
    c,h=cv2.findContours(cv2.resize(m*255,None,fx=2,fy=2,interpolation=cv2.INTER_LINEAR)//128,cv2.RETR_CCOMP,cv2.CHAIN_APPROX_NONE); out=[]
    for i,q in enumerate(c):
        if h[0][i][3]>=0 or cv2.contourArea(q)<240: continue
        holes=[c[j][:,0]/2 for j in range(len(c)) if h[0][j][3]==i and cv2.contourArea(c[j])>700]; out.append(shapely.Polygon(q[:,0]/2,holes).buffer(.5).simplify(EMBLEM_SIMPLE).buffer(0))
    g=shapely.unary_union(out).intersection(shield.buffer(-.2)); return shield,shapely.MultiPolygon([q for q in getattr(g,'geoms',[g]) if q.geom_type=='Polygon' and q.area>60]),(W,H)
EMBLEM_SIMPLE=5.2                                   # px of the picture: how plain the raised shapes' edges are; the picture on them has the fine ones
def make(src,where,parts=None,badge_path=None):
    P0,N0=where; o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); rgb=cv2.resize(o[...,:3].astype('f4'),(SIDE,SIDE),interpolation=cv2.INTER_CUBIC).clip(0,255); al=cv2.resize(np.where(o[...,3]<128,PAINT,DETAIL).astype('u1'),(SIDE,SIDE),interpolation=cv2.INTER_NEAREST).astype('f4')
    pic=lambda name:next((np.array(Image.open(f).convert('RGB')) for f in sorted(Path(parts).glob('*'+name+'*'))),None) if parts else None
    light,plate=pic('LightA_Material1_baseColor'),pic('ManufacturerPlateA')
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def sheet(kind,fn):
        L=Layer(); fn(L.c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w); al[:]=kind*w[...,0]+al*(1-w[...,0])
    def paste(img,b,mask=None):
        """a picture over a px box"""
        x0,y0,x1,y1=[int(round(v*K)) for v in b]; i=cv2.resize(np.asarray(img,'f4'),(x1-x0,y1-y0),interpolation=cv2.INTER_AREA if len(img)>y1-y0 else cv2.INTER_CUBIC).clip(0,255); w=1. if mask is None else cv2.resize(mask.astype('f4'),(x1-x0,y1-y0),interpolation=cv2.INTER_LINEAR)[...,None]; q=slice(y0,y1),slice(x0,x1); rgb[q]=i*w+rgb[q]*(1-w); al[q]=DETAIL
    fillbox=lambda c,b,m,col:(c.rectangle(b[0]-m,b[1]-m,b[2]-b[0]+2*m,b[3]-b[1]+2*m),c.set_source_rgb(*[v/255 for v in col]),c.fill())
    rnd=np.random.default_rng(5)
    def ramp(c,g,stops): [g.add_color_stop_rgba(t,*[v/255 for v in (q if hasattr(q,'__len__') else (q,q,q))][:3],1) for t,q in stops]; c.set_source(g)
    # 1. swatches
    col=dict(dark=(7,7,8),rubber=(23,23,24),chrome=(196,198,204),steel=(118,119,123),black=(20,20,21),glass=(26,29,34),white=WHITE,deep=(3,3,3),red=(120,10,14),net=(58,58,60))
    sheet(DETAIL,lambda c:[fillbox(c,(SWATCH[n][0]-SW/2,SWATCH[n][1]-SW/2,SWATCH[n][0]+SW/2,SWATCH[n][1]+SW/2),3,v) for n,v in col.items()])
    sheet(PAINT,lambda c:[fillbox(c,(SWATCH[n][0]-SW/2,SWATCH[n][1]-SW/2,SWATCH[n][0]+SW/2,SWATCH[n][1]+SW/2),3,(v,)*3) for n,v in(('body',PAINT_GREY),('shade',PAINT_GREY*.5))])
    # 2. the net: true hexagons, 22 mm across, over a dark core with a hint of its bars
    def net(c):
        x0,y0,x1,y1=NET; fillbox(c,NET,4,(7,7,8)); c.save(); c.rectangle(x0-2,y0-2,x1-x0+4,y1-y0+4); c.clip()
        for i in range(24): c.rectangle(x0,y0+i*18,x1-x0,5); grey(c,17); c.fill()
        a,b,d,e=NET_AT; c.translate(x0,y1); k=(x1-x0)/(d-a); c.scale(k,-k); w=.022; s=w/math.sqrt(3)
        for wide,v in((.0064,22),(.0034,106),(.0010,150)):
            for j in range(-1,14):
                for i in range(-1,26):
                    x,y=(i+(j%2)*.5)*w,j*1.5*s; c.new_path(); [c.line_to(x+s*math.sin(math.pi/3*q),y+s*math.cos(math.pi/3*q)) for q in range(6)]; c.close_path(); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore(); c.new_path()
    sheet(DETAIL,net)
    # 3. the lamps: the supplied lens pictures over a reflector
    def lens(b,kind):
        x0,y0,x1,y1=[int(round(v*K)) for v in b]; W,H=x1-x0,y1-y0; X,Y=np.meshgrid((np.arange(W)+.5)/W,(np.arange(H)+.5)/H)
        if kind=='tail': bulbs=((.20,.55),(.55,.52),(.86,.60)); base=np.array([150,9,15.]); hot=np.array([255,96,70.])
        else: bulbs=((.24,.5),(.62,.5),(.86,.5)); base=np.array([150,9,15.]); hot=np.array([255,96,70.])
        e=np.max([np.exp(-(((X-a)*W/H/.62)**2+((Y-d)/.40)**2)) for a,d in bulbs],0); s=7.; u,v=(X*W/s)%1,(Y*H/s)%1; f=np.where(v<np.minimum(u,1-u),1.,np.where(1-v<np.minimum(u,1-u),-.75,np.where(u<.5,.30,-.35)))      # prisms: four faces each
        r=np.random.default_rng(3).random((int(H//s)+2,int(W//s)+2))[(Y*H//s).astype(int),(X*W//s).astype(int)]; g=(.62+.42*(1-Y)+.30*f*(.5+.5*r))*(1+.55*e); I=base*g[...,None]+hot*((.55*e**1.5+.14*(r>.93)*(f>.5))[...,None])
        if kind=='low':                            # amber outside, clear inside
            am=X>.50; I=np.where(am[...,None],np.array([226,112,14.])*g[...,None]+np.array([255,190,90.])*(.40*e**1.5)[...,None],np.array([176,178,180.])*(g*.88)[...,None]+np.array([255,255,250.])*(.35*e**1.5)[...,None]); I[np.abs(X-.50)<2.2/W]=(26,24,22)
        else:
            for a in(.375,.72): I[np.abs(X-a)<1.6/W]*=.35
            I[np.abs(Y-.70)<1.6/H]*=.35
        q=slice(y0-3,y1+3),slice(x0-3,x1+3); rgb[q]=np.pad(I.clip(0,255),((3,3),(3,3),(0,0)),mode='edge'); al[q]=DETAIL
    lens(LENS,'tail'); lens(LOW,'low')
    def disc(at,src,gain=1.,lift=0.,tint=(1,1,1)):
        x,y,r=at; sheet(DETAIL,lambda c:(oval(c,x,y,r+5,r+5),grey(c,24),c.fill()))
        if light is None: return
        X,Y,R=src; k=len(light)/512; a=light[int((Y-R)*k):int((Y+R)*k),int((X-R)*k):int((X+R)*k)].astype('f4')*gain+lift; n=len(a); yy,xx=np.mgrid[:n,:a.shape[1]]; m=np.clip((n/2-np.hypot(xx-n/2+.5,yy-n/2+.5))/1.5,0,1); paste(a*np.array(tint),(x-r,y-r,x+r,y+r),m)
    disc(HEAD1,(100,402,95),1.18,26); disc(HEAD2,(411,298,62),1.05,10); disc(FOGP,(100,402,95),1.05,8); disc(TURN,(407,437,71),1.25,10,(1.12,.62,.14))
    def beams(c):
        X,Y,R=HEAD1; g=cairo.RadialGradient(X,Y,1,X,Y,R*.62); g.add_color_stop_rgba(0,1,1,.98,.75); g.add_color_stop_rgba(.3,1,1,1,.32); g.add_color_stop_rgba(1,1,1,1,0); c.set_source(g); oval(c,X,Y,R,R); c.fill()
        X,Y,R=HEAD2                                # a projector: a chrome bowl round a dark ball of glass
        for r_,v in((1.04,60),(1.,206),(.90,150),(.80,232),(.70,70),(.64,24)): oval(c,X,Y,R*r_,R*r_); grey(c,v); c.fill()
        g=cairo.RadialGradient(X-R*.16,Y-R*.22,1,X,Y,R*.62); ramp(c,g,((0,(236,242,250)),(.16,(150,164,184)),(.45,(58,66,80)),(.8,(20,23,30)),(1,(90,98,112)))); oval(c,X,Y,R*.62,R*.62); c.fill()
        c.save(); oval(c,X,Y,R*.60,R*.60); c.clip(); c.translate(X,Y+R*.34); c.scale(1,.42); g=cairo.RadialGradient(0,0,1,0,0,R*.42); g.add_color_stop_rgba(0,.86,.92,1,.55); g.add_color_stop_rgba(1,.8,.9,1,0); c.set_source(g); c.paint(); c.restore()
    sheet(DETAIL,beams)
    def amber(c):
        x0,y0,x1,y1=AMBER; fillbox(c,AMBER,3,(40,22,8)); ramp(c,cairo.LinearGradient(0,y0,0,y1),((0,(150,72,14)),(.45,(240,140,40)),(1,(150,70,12)))); rounded(c,x0+1,y0+1,x1-1,y1-1,4); c.fill()
        for i in range(24): c.rectangle(x0+3+i*3.2,y0+3,1.1,y1-y0-6); c.set_source_rgba(1,.86,.6,.34); c.fill()
        g=cairo.RadialGradient((x0+x1)/2,(y0+y1)/2,1,(x0+x1)/2,(y0+y1)/2,17); g.add_color_stop_rgba(0,1,.95,.8,.75); g.add_color_stop_rgba(1,1,.8,.5,0); c.set_source(g); c.rectangle(x0+2,y0+2,x1-x0-4,y1-y0-4); c.fill()
    sheet(DETAIL,amber)
    # 4. the plate and the badge
    sheet(DETAIL,lambda c:fillbox(c,PLATE_AT,4,(226,226,226)))
    if plate is not None: paste(plate,PLATE_AT)
    def border(c): x0,y0,x1,y1=PLATE_AT; rounded(c,x0+4,y0+4,x1-4,y1-4,6); c.set_line_width(1.6); grey(c,110); c.stroke(); [(oval(c,x0+(x1-x0)*a,y0+11,2.8,2.8),grey(c,90),c.fill()) for a in(.2,.8)]
    sheet(DETAIL,border); sheet(DETAIL,lambda c:fillbox(c,EMBLEM,4,(9,9,10)))
    if badge_path:                                 # silver, lit from above and bright along its upper edges, on black
        a=cv2.GaussianBlur(cv2.resize(emblem_mask(badge_path),None,fx=4,fy=4,interpolation=cv2.INTER_CUBIC),(0,0),1.6).clip(0,1); h=cv2.GaussianBlur(a,(0,0),5); gy=np.roll(h,4,0)-np.roll(h,-4,0); gx=np.roll(h,4,1)-np.roll(h,-4,1); v=np.linspace(0,1,len(a))[:,None]; brush=cv2.GaussianBlur(np.random.default_rng(4).normal(0,1,a.shape).astype('f4'),(0,0),sigmaX=14,sigmaY=.8); met=(198-34*v-np.clip(gy*150+gx*60,-46,60)+brush*26)[...,None]*np.array([1,1.004,1.02]); paste((met*a[...,None]+np.array([9,9,10.])*(1-a[...,None])).clip(0,255),EMBLEM)
    # 5. the wheel: a polished lip, ten spokes in five pairs, six nuts
    def wheel(c,cx,cy,R):
        c.save(); c.translate(cx,cy); c.scale(R,R)
        for r_,v in((1.03,40),(1.,150),(.985,228),(.955,186),(.940,96),(.930,176)): oval(c,0,0,r_,r_); grey(c,v); c.fill()
        oval(c,0,0,.93,.93); ramp(c,cairo.LinearGradient(-.6,-.75,.6,.75),((0,196),(.35,158),(.62,176),(1,128))); c.fill()
        for h in spokes():
            c.new_path(); [c.line_to(x,-y) for x,y in h]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(.055); grey(c,120); c.stroke_preserve(); c.set_line_width(.030); grey(c,226); c.stroke_preserve(); c.set_line_width(.012); grey(c,70); c.stroke_preserve(); grey(c,11); c.fill()
        oval(c,0,0,.345,.345); c.set_line_width(.012); grey(c,120); c.stroke()
        for k in range(6):
            t=math.radians(30+60*k); x,y=.232*math.cos(t),-.232*math.sin(t); oval(c,x,y,.056,.056); grey(c,38); c.fill(); c.new_path(); [c.line_to(x+.041*math.cos(math.pi/3*j+t),y+.041*math.sin(math.pi/3*j+t)) for j in range(6)]; c.close_path(); grey(c,214); c.fill(); oval(c,x,y,.018,.018); grey(c,70); c.fill()
        oval(c,0,0,.130,.130); grey(c,60); c.fill(); oval(c,0,0,.116,.116); ramp(c,cairo.LinearGradient(-.08,-.1,.08,.1),((0,236),(1,128))); c.fill(); c.restore()
    sheet(DETAIL,lambda c:(oval(c,WHEEL[0],WHEEL[1],WHEEL[2]+16,WHEEL[2]+16),grey(c,20),c.fill(),wheel(c,*WHEEL),oval(c,OLD_WHEEL[0],OLD_WHEEL[1],190,190),grey(c,16),c.fill(),wheel(c,*OLD_WHEEL)))
    def extra(c):
        x0,y0,x1,y1=WALL; fillbox(c,WALL,4,(27,27,28))
        for v,g,w in((.10,52,1.3),(.17,12,1.3),(.55,44,1.3),(.62,14,1.1),(.88,58,1.6),(.95,12,1.4)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        x0,y0,x1,y1=TREAD; fillbox(c,TREAD,4,(28,28,29))
        for i in range(-2,44):
            X=x0+(x1-x0)*i/42
            for a,b,d in((0,.27,5),(.31,.49,-4),(.51,.69,4),(.73,1,-5)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+d,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        x,y,q=BRAKE; oval(c,x,y,q+4,q+4); grey(c,14); c.fill(); oval(c,x,y,q*.90,q*.90); grey(c,112); c.fill()
        for i in range(12): r=q*(.44+.46*i/12); oval(c,x,y,r,r); c.set_line_width(.8); grey(c,142 if i%2 else 92); c.stroke()
        for k in range(24):
            for r_ in(.56,.70,.82): t=2*math.pi*k/24+r_*2; oval(c,x+q*r_*math.cos(t),y+q*r_*math.sin(t),1.1,1.1); grey(c,34); c.fill()
        oval(c,x,y,q*.42,q*.42); grey(c,36); c.fill(); c.new_path(); c.arc(x,y,q*.97,math.radians(-38),math.radians(38)); c.arc_negative(x,y,q*.52,math.radians(34),math.radians(-34)); c.close_path(); c.set_source_rgb(.62,.05,.05); c.fill()
        X,Y,R=CAP                                  # the filler cap: a bright ring of bolts, a flap with its latch
        for r_,v in((1.10,24),(1.,176),(.94,214),(.70,120),(.66,54),(.63,186)): oval(c,X,Y,R*r_,R*r_); grey(c,v); c.fill()
        oval(c,X,Y,R*.63,R*.63); ramp(c,cairo.LinearGradient(X-20,Y-22,X+20,Y+22),((0,226),(.5,168),(1,120))); c.fill()
        for k in range(8): t=k*math.pi/4+.2; oval(c,X+R*.82*math.cos(t),Y+R*.82*math.sin(t),2.3,2.3); grey(c,52); c.fill()
        rounded(c,X-R*.16,Y-R*.52,X+R*.16,Y+R*.52,3); grey(c,86); c.fill(); rounded(c,X-R*.10,Y-R*.46,X+R*.10,Y+R*.46,2); grey(c,204); c.fill()
    sheet(DETAIL,extra)
    # 6. the car's skin, from where each texel is on it
    ok=np.isfinite(P0[...,0]); P=P0[ok]; N=N0[ok]; N/=np.maximum(np.linalg.norm(N,axis=1,keepdims=True),1e-6); x,y,z=np.abs(P[:,0]),P[:,1],P[:,2]; C=np.full((len(P),3),float(PAINT_GREY),'f4'); A=np.full(len(P),float(PAINT),'f4'); aa=.0024
    def over(w,col,kind=None):
        nonlocal C,A
        w=np.clip(w,0,1).astype('f4'); C=C*(1-w[:,None])+np.asarray(col,'f4')*w[:,None]
        if kind is not None: A=A*(1-w)+kind*w
    def cover(q,poly,m=True): d=near_line(q,poly,True); return np.where(m,np.clip(np.where(inside(q,poly),d,-d)/aa+.5,0,1),0)
    zy,xz,xy=np.c_[z,y],np.c_[x,z],np.c_[x,y]; up=N[:,1]>.35; rear=(z<-1.95)&(N[:,2]<-.35); ahead=(z>1.9)&(N[:,2]>.35); flank=np.abs(N[:,0])>.45
    edge=np.interp(z,STRIPE_Z,STRIPE_X); body=(y>-.27)|(z>1.95); w=np.where(body,np.clip((edge-x)/aa+.5,0,1)*np.clip((x-STRIPE_IN)/aa+.5,0,1),0); over(w,WHITE,DETAIL)
    def gap(q,line,m,closed=False):
        d=near_line(q,line,closed)
        for wd,a in GAP: over(np.where(m,np.clip((wd/2-d)/aa+.5,0,1)*a,0),(GAP_GREY,)*3)
    gap(xz,HOOD,(z>1.9)&(N[:,1]>.2)); gap(xz,HOOD_SIDE,up&(z<2.01)); gap(zy,DOOR,flank&(y<.23)); gap(zy,DOOR_TOP,flank&(y<.21))
    # inside the hood's openings: from the dark under the front edge out into the light; the near model's floors and the far ones' only sign of them
    for o_ in OUTER+INNER:
        w=cover(xz,o_,up); (xa,za),(xb,zb),_,(_,zc)=o_; zf=za+(zb-za)*(x-xa)/(xb-xa); t=np.clip((zf-z)/(za-zc),0,1); over(w*np.interp(t,(0,.45,.8,1),(1,.93,.55,.12)),(9,9,10),DETAIL)
    t=np.clip((z-NACA_Z[0])/(NACA_Z[1]-NACA_Z[0]),0,1); over(cover(xz,NACA,up)*np.interp(t,(0,.42,.75,1),(1,.92,.40,.08)),(8,8,9),DETAIL); over(cover(xz,less(COWL,.006),up),(16,16,17),DETAIL)
    for o_ in(OUTLET,OUTLET_MID): over(cover(xy,less(o_,.007),rear),(10,10,11),DETAIL)
    a=np.linspace(0,2*math.pi,24,endpoint=False); over(cover(zy,np.c_[PIPE[0]+PIPE[2]*.88*np.cos(a),PIPE[1]+PIPE[3]*.82*np.sin(a)],flank),(12,12,13),DETAIL); over(cover(zy,box(MARK[0]+.006,MARK[1]+.005,MARK[2]-.006,MARK[3]-.005,.006),flank),(214,120,30),DETAIL)
    over(np.where((z<-.888)&(z>-1.25)&(x<.158)&(y>.48),1,0),(16,18,21),DETAIL)         # the tongue of roof in the rear glass: glass now, and dark on the far models
    over(np.where(y<-.40,np.clip((-.40-y)/.12,0,1)*.30,0),(40,)*3)         # a little shade low down
    rgb[ok]=C; al[ok]=A; rgb+=np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
def tga_of(hd,like): return _tga(small_of(hd),like)
