"""diab: its texture drawn again at 2048 x 2048, for tools/detail_diab.py.

Every coordinate is a px of the game's 256 x 256 picture times six (0 to 1536, y down as an
image viewer shows it).  The rear's, front's and sides' charts lie upside down there; the top's,
seen from above, is half the car, its middle at y 292 and its nose at the right.  Each side has a
chart of its own.  FX, FY, RX, RY, SL, SR, TX, TY give the px of a point of the car in metres."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
import detail_corv_skin as CS
from detail_corv_skin import rounded, spline, oval, grey, tga_of as _tga
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255
# ---- where a point of the car is on the picture
_i=lambda xs,ys:(lambda v:float(np.interp(v,xs,ys)))
FX=lambda x:844+abs(x)*527; FY=_i((-.469,-.356,-.274,-.16,-.05),(400,455,494,548,600))
RX=lambda x:837-abs(x)/.00125; RY=_i((-.347,-.142,-.110,-.044,-.018,.128,.330,.38),(312,394,408,433,444,503,583,606))
SL=lambda z,y:(441+(1.0-z)/.00294,627+(y+.513)/.00212); SR=lambda z,y:(1370+(z-1.746)*341,1228+(y+.227)*458)
TX=_i((-2.19,-1.172,-1.125,-.388,.334,.535,1.404,2.248),(3,196,205,344,481,519,683,843)); TY=lambda x:292-abs(x)/.00348
ZONES={'top':(0,0,846,300),'rear':(0,300,840,618),'front':(840,395,1332,618),'left':(0,618,1536,1092),'right':(0,1092,1536,1536)}
# ---- new pictures, all where no part of any model looks
WHEEL=(1345,204,186); OLD_WHEEL=(1345,204,141); OLD_TYRE=(1155,14,1535,394); SMALL_WHEEL=(1408,623,1496,711)
TREAD=(925,1462,1095,1532); WALL=(1102,1462,1285,1498); BRAKE=(966,41,33)
SWATCH={n:(1112+22*i,1519) for i,n in enumerate(('dark','rubber','chrome','steel','soot','gold','black','satin'))}; SW=14
SWATCH.update(body=(860,20),shade=(860,42),pod=(860,64),letter=(882,64))      # these four take the paint
LAMP={'orange':(57,1035,50),'red':(163,1035,50)}                          # the tail lamps' own pictures: middle, radius
SCRIPT_AT=(432,1049,398,76); EMBLEM_AT=(599,224,126,144)                  # middle, most width and height
TURN=(703,1493,819,1531); FOG=(827,1493,911,1531); CLEAR=(391,35,475,70); AMBER=(391,77,430,107); RED=(437,77,475,107)
DECK_NET=(523,1504,693,1533); LAMP_FACE=(8,1100,140,1178)                                              # the raised lamp's face (detail_corv.popups)
LID=[(785.6,110),(786,95),(789,88),(796,88),(806,90.5),(815,94.5),(820.5,102),(822.5,120),(824.3,142),(825.5,163),(825.9,177),(826,180.5),(822.5,179.6),(806,175.5),(789.5,170.4),(786,169.5),(785.8,166),(785.4,148),(785.3,128)]      # the pop-up lamps' cover; its inner edge is the hood's line
NET=(.022,.0030)                          # the tail grille's hexagons: metres from flat to flat, thickness of the net
# ---- the game's own details in metres, for this picture and for the cuts
MM=lambda p:[(x*1000,y*1000) for x,y in p]
HOUSING=[(.931,.206),(.926,.177),(.911,.158),(.884,.151),(.520,.151),(.511,.158),(.530,.236),(.561,.325),(.576,.354),(.596,.364),(.657,.364),(.772,.359),(.888,.350),(.907,.339),(.916,.315)]     # its top falls towards the outside
LAMPS=[('orange',.822,.2500,.0745),('red',.645,.2585,.0745)]
PANEL=[(-.468,.175),(.468,.175),(.522,.151),(.557,.301),(-.557,.301),(-.522,.151)]                 # its ends lie under the lamps' housings: one black band from lamp to lamp
GRILLE=[(-.496,.194),(-.486,.187),(.486,.187),(.496,.194),(.522,.283),(.514,.289),(-.514,.289),(-.522,.283)]
VENT=[(.522,.006),(.530,.000),(.905,.000),(.915,.008),(.905,.104),(.897,.110),(.534,.110),(.527,.104)]
PLATE=[(-.408,.004),(.408,.004),(.420,.108),(-.420,.108)]
def box(x0,y0,x1,y1,r=.006,n=2):
    o=[]
    for cx,cy,a in((x1-r,y1-r,0),(x0+r,y1-r,90),(x0+r,y0+r,180),(x1-r,y0+r,270)):
        for i in range(n): t=math.radians(a+90*i/(n-1)); o.append((cx+r*math.cos(t),cy+r*math.sin(t)))
    return o
REVERSE=box(.530,-.131,.655,-.070); REAR_TURN=box(.785,-.124,.868,-.090)
TURN_LAMP=box(.640,-.170,.832,-.098,.010); FOG_LAMP=box(.607,-.322,.752,-.238,.026,4)
SLOT=[(.215,-.300),(.222,-.268),(.236,-.250),(.262,-.241),(.594,-.239),(.594,-.320),(.262,-.318),(.236,-.312)]
LIP=[(-.700,-.438),(.700,-.438),(.760,-.434),(.785,-.414),(.780,-.390),(.755,-.377),(.420,-.373),(.350,-.384),(.250,-.409),(-.250,-.409),(-.350,-.384),(-.420,-.373),(-.755,-.377),(-.780,-.390),(-.785,-.414),(-.760,-.434)]
NACA=[(.650,1.412),(.780,1.388),(.804,1.460),(.796,1.700),(.772,1.708),(.700,1.480)]; NACA_Z=(1.388,1.708)
def louvre(x0,x1,zf,zr):
    """a deck vent: straight behind, round at the car's middle, its front edge curving back to a point at the outer end; (that edge, all of it)"""
    e=[(x0,zf-.022),(x0+.016,zf)]+[(x0+(x1-x0)*u,zf-(zf-zr)*max(0,(u-.52)/.48)**2.1) for u in(.54,.74,.88,.965)]
    return e,[(x0,zr)]+e+[(x1,zr)]
VENTS=[(.112,.338,-1.250,-1.322),(.114,.366,-1.367,-1.447),(.116,.394,-1.492,-1.578),(.118,.424,-1.628,-1.726)]     # four a side: x from the middle, x outer end, z front, z rear
LOUVRES=[louvre(*v)[1] for v in VENTS]
ROOF_SLOT=box(-.138,-.665,.138,-.610,.008)
MARK_F=(1.800,-.118,1.930,-.086); MARK_R=(-2.110,-.104,-2.010,-.078)            # side markers: z, y
# ---- panel gaps: the doors' and the hood's, only these are drawn
HOOD=[[(652,132),(700,145),(770,165),(835,183)],[(648,54),(669,97),(683,292)]]; HOOD_FRONT=[[(844,597),(1052,597)]]
DOORS={'left':[[(441,694),(443,780),(436,820),(424,854),(400,892),(372,925),(347,950),(338,964),(334,975)],[(836,752),(846,790),(857,835),(868,885),(872,935),(871,962),(868,980)],[(441,694),(520,716),(600,734),(700,747),(836,752)]],
 'right':[[(1100,1164),(1096,1210),(1103,1268),(1117,1311),(1150,1352),(1176,1384),(1192,1404),(1198,1428)],[(711,1220),(692,1262),(677,1320),(669,1380),(666,1420),(669,1450),(674,1482)],[(1100,1164),(1040,1178),(960,1192),(880,1205),(790,1216),(711,1220)]]}
DOOR_TOPS=[[(366,3),(366,36)],[(660,3),(652,25),(646,54)]]
SUBTLE=((5.2,38,.10),(1.9,34,.55))        # width in px, grey, how strong: soft edge, then core
SEALS=[[(519,292),(510,143),(590,94),(648,52),(669,97),(683,292)],[(478,119),(576,63),(624,34),(583,20),(493,16),(368,35),(379,119),(478,119)],[(356,36),(367,118),(349,116),(300,52)]]
OLD={'left':[[(441,694),(520,716),(600,734),(700,747),(836,752)],[(441,694),(443,780),(436,820),(424,854),(400,892),(372,925),(345,948),(348,962),(400,1002)],[(836,752),(846,790),(857,835),(868,885),(872,935),(871,980),(857,1030)],[(862,804),(960,808),(1030,816),(1120,818)],[(20,836),(214,838)],[(1392,852),(1470,858),(1494,900)],[(990,684),(1012,800)]],
 'right':[[(1104,1164),(1040,1178),(960,1192),(880,1205),(790,1216),(711,1220)],[(1100,1164),(1096,1210),(1103,1268),(1117,1311),(1150,1352),(1176,1384),(1194,1404),(1164,1440)],[(711,1220),(692,1262),(677,1320),(669,1380),(666,1420),(669,1450),(686,1482)],[(414,1278),(520,1276),(600,1270),(690,1268)],[(1330,1298),(1500,1298)],[(20,1370),(44,1314),(150,1312)],[(520,1262),(552,1168)],[(420,1092),(1120,1092)]],
 'top':[[(652,130),(700,145),(770,165),(840,186)],[(785,80),(786,165)],[(786,82),(824,100),(832,184)],[(50,130),(50,298)],[(40,260),(120,255)],[(40,170),(120,170)],[(66,136),(300,134)],[(299,150),(299,300)],[(684,54),(690,82)],[(690,64),(756,76)],[(812,286),(812,299)]]}
def paths(c,p): c.new_path(); [c.line_to(*v) for v in p]; c.close_path()
# the script on the sides, off a photograph of the real car's side, in 1/2000 of its width and height; then set where the game's is
from detail_diab_script import SV
_SVL=(888.36,910.22,760.0,199.0,-1.5,51.2,59.1); _SVR=(709.5,1348,725.,216.,-51.,-316.,62.)
def side_script(side):
    p=_SVL if side=='left' else _SVR; o=[]
    for s in SV:
        q=np.array(s)/2000.; X,Y=q[:,0],q[:,1]; x=p[0]+X*p[2]+Y*p[4]; y=p[1]-Y*p[3]+X*p[5]+p[6]*(X**2-.08)
        if side=='right': a=np.clip((-.12-X)/.38,0,1); b=np.clip((X-.12)/.38,0,1); x=x-70*a**1.3-36*b**1.3; y=y+46*a**1.6+6*b*b      # its ends are drawn out further there
        o.append(np.c_[x,y])
    return o
def smooth(c,p):                                   # a closed outline of many points, its corners kept
    n=len(p); c.new_path(); d=[p[(i+1)%n]-p[i] for i in range(n)]; L=[max(1e-6,np.hypot(*v)) for v in d]
    corner=[float(d[i-1]@d[i])/(L[i-1]*L[i])<.62 for i in range(n)]
    tan=lambda i:np.zeros(2) if corner[i%n] else (d[(i-1)%n]/L[(i-1)%n]+d[i%n]/L[i%n])/2
    c.move_to(*p[0])
    for i in range(n): a,b=p[i],p[(i+1)%n]; c.curve_to(*(a+tan(i)*L[i]/3),*(b-tan(i+1)*L[i]/3),*b)
    c.close_path()
def make(src,badge=None,script=None):
    o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); small=o[...,:3].copy(); sa=o[...,3]; n=len(o); q=S//n; val=small.max(-1).astype('f4')
    P=lambda p:np.round(np.array(p,float)).astype(np.int32); dn=lambda M:M.reshape(n,q,n,q).max((1,3))>0; cut=lambda z:(slice(ZONES[z][1]//q,-(-ZONES[z][3]//q)),slice(ZONES[z][0]//q,-(-ZONES[z][2]//q)))
    f=small.astype('f4'); k3=np.ones((3,3),'u1')
    # 1. the paint without anything drawn on it.  The bumpers': one shade a height, off their clean texels
    for z,(lo,gain) in(('rear',(118,.72)),('front',(118,.72))):
        b=cut(z); v=val[b]; ok=(sa[b]<128)&(v>70); M=np.zeros((S,S),'u1')
        if z=='front': cv2.rectangle(M,(840,400),(1310,520),255,-1); cv2.rectangle(M,(1170,520),(1320,590),255,-1)
        else: cv2.rectangle(M,(70,372),(470,425),255,-1); cv2.rectangle(M,(470,300),(840,425),255,-1); cv2.rectangle(M,(84,436),(424,496),255,-1); cv2.rectangle(M,(60,505),(840,618),255,-1); cv2.rectangle(M,(620,436),(840,503),255,-1); cv2.rectangle(M,(0,500),(80,618),255,-1)
        ok&=~dn(M)[b]; r=np.array([np.median(v[i][ok[i]]) if ok[i].sum()>3 else np.nan for i in range(len(v))]); g=np.isfinite(r); r=np.interp(np.arange(len(r)),np.where(g)[0],r[g])
        if z=='rear': r[34:]=np.interp(np.arange(34,len(r)),(34,40,46,len(r)),(r[33],176,196,212))
        r=lo+(r-lo)*gain+26; f[b]=cv2.GaussianBlur(np.tile(r[:,None],(1,v.shape[1])).astype('f4'),(0,0),1.3)[...,None]
    arch=np.zeros((n,n),bool)
    for z in('left','right','top'):                # the sides' and the top's: the paint beside each old line, blended across it
        b=cut(z); G=np.zeros((S,S),'u1'); [cv2.polylines(G,[P(l)],False,255,30) for l in OLD[z]]
        if z!='top':
            hole=cv2.morphologyEx((val<42).astype('u1'),cv2.MORPH_OPEN,np.ones((9,9),'u1'))>0; arch[b]|=hole[b]
            G[np.kron((sa>127),np.ones((q,q),bool))&(np.kron(hole,np.ones((q,q),bool))==0)]=255; G=cv2.dilate(G,np.ones((19,19),'u1'))
            if z=='left': cv2.rectangle(G,(960,640),(1026,812),255,-1)
            else: cv2.rectangle(G,(506,1130),(574,1290),255,-1); cv2.ellipse(G,(446,1406),(38,40),0,0,360,255,-1)
            rim=cv2.dilate(hole.astype('u1'),np.ones((7,7),'u1'))>0; g=dn(G)|rim; ok=(sa<128)&~g&(val>70)
        else:
            [cv2.fillPoly(G,[P(p)],255) for p in([(160,20),(380,10),(630,20),(600,100),(480,128),(190,128)],[(516,120),(650,70),(690,300),(516,300)],[(676,46),(764,60),(764,90),(676,90)])]
            g=dn(G); ok=(sa<128)&~g&(val>150)
        f[b]=CS.heal(f[b],g[b],ok[b],np.ones(g[b].shape,bool),(2.6,8,24),.6)
        if z!='top': w=np.clip(cv2.GaussianBlur((g&~arch)[b].astype('f4'),(0,0),4)*1.5,0,1)[...,None]; num=cv2.GaussianBlur(f[b]*(~arch[b])[...,None],(0,0),7); f[b]=f[b]*(1-w)+num/np.maximum(cv2.GaussianBlur((~arch[b]).astype('f4'),(0,0),7),1e-3)[...,None]*w
    for z in('left','right'): b=cut(z); v=f[b]; f[b]=np.where((v<158)&~arch[b][...,None],158-(158-v)*.62,v)     # the shade that is painted into the lower side, milder
    up=lambda a,i=cv2.INTER_CUBIC:cv2.resize(a.astype('f4'),(SIDE,SIDE),interpolation=i)
    sharp=np.clip(up(small),0,255); soft=np.zeros_like(sharp); keep=np.zeros((SIDE,SIDE,1),'f4')
    for z,(x0,y0,x1,y1) in ZONES.items():          # nothing of one chart runs on into the next
        t=slice(int(y0*K),int(y1*K)),slice(int(x0*K),int(x1*K)); b=cut(z); g=cv2.resize(f[b],(t[1].stop-t[1].start,t[0].stop-t[0].start),interpolation=cv2.INTER_CUBIC); soft[t]=cv2.GaussianBlur(g,(0,0),5.0 if z in('rear','front') else 9.0,borderType=cv2.BORDER_REPLICATE)
        keep[t]=1
    rgb=soft*keep+sharp*(1-keep); al=np.where(up(sa,cv2.INTER_NEAREST)<8,0,np.where(up(sa,cv2.INTER_NEAREST)<128,PAINT,DETAIL)).astype('f4'); al[keep[...,0]>0]=PAINT
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def sheet(kind,fn,where=None):
        L=Layer(); c=L.c
        if where: x0,y0,x1,y1=ZONES[where]; c.rectangle(x0,y0,x1-x0,y1-y0); c.clip()
        fn(c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    # the wheel arches' black, for the far models: a clean edge, a little inside the near one's
    A=cv2.GaussianBlur(cv2.resize(arch.astype('f4'),(SIDE,SIDE),interpolation=cv2.INTER_LINEAR),(0,0),15); w=np.clip((A-.60)/.05+.5,0,1)[...,None]; rgb=rgb*(1-w)+7*w; 
    # 2. the gaps and the windows' seals
    def line(c,which):
        c.set_line_cap(cairo.LINE_CAP_BUTT); c.set_line_join(cairo.LINE_JOIN_ROUND)
        for w,v,a in SUBTLE: grey(c,v,a); c.set_line_width(w); [(spline(c,l),c.stroke()) for l in which]
    from detail_corv import curve                  # the same curve the raised cover is cut along, less the edge it shares with the hood
    ring=curve(LID,6); cover=ring[15*6:]+ring[:11*6+1]
    sheet(None,lambda c:line(c,HOOD[:1]+DOOR_TOPS+[cover]),'top'); sheet(None,lambda c:line(c,HOOD_FRONT),'front'); [sheet(None,lambda c,z=z:line(c,DOORS[z]),z) for z in('left','right')]
    def seals(c):
        c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(7.4); grey(c,15)
        for l in SEALS: c.new_path(); [c.line_to(*v) for v in l]; c.stroke()
        paths(c,[(368,35),(379,119),(367,118),(356,36)]); grey(c,20); c.fill_preserve(); c.set_line_width(5); c.stroke()
    sheet(DETAIL,seals,'top')
    def scoop(z):                                  # the door scoop: shade under its upper edge, deeper towards the intake, light on its sill
        f=SL if z=='left' else SR
        def fn(c):
            for i in range(26):
                k=i/26; y0,y1=-.146-.085*k,-.146-.085*(k+1/26); a,b=f(.38,y0),f(-.655,y1); g=cairo.LinearGradient(a[0],0,b[0],0)
                for t,w in((0,0),(.35,.30),(1,1)): g.add_color_stop_rgba(t,0,0,0,.50*w*(1-k)**1.6)
                c.set_source(g); c.rectangle(min(a[0],b[0]),min(a[1],b[1]),abs(b[0]-a[0]),abs(b[1]-a[1])+.05); c.fill()
            a,b=f(.75,-.372),f(-.655,-.338); c.move_to(*a); c.line_to(*b); g=cairo.LinearGradient(a[0],0,b[0],0); g.add_color_stop_rgba(0,1,1,1,0); g.add_color_stop_rgba(.4,1,1,1,.30); g.add_color_stop_rgba(1,1,1,1,.42); c.set_source(g); c.set_line_width(4.5); c.stroke()
        return fn
    for z in('left','right'): sheet(None,scoop(z),z)
    # 3. the script on the sides
    for z in('left','right'): sheet(DETAIL,lambda c,z=z:[(smooth(c,s),grey(c,15),c.fill()) for s in side_script(z)],z)
    # 4. what is cut in the near model, as pictures: its floors, and the far models' own
    fr=lambda p:[(FX(x),FY(y)) for x,y in p]; re=lambda p:[(RX(x),RY(y)) for x,y in p]; tp=lambda p:[(TX(z),TY(x)) for x,z in p]; right=lambda p:[(max(0,x),y) for x,y in p]
    def comb(c,p,step=5.0,base=11,hi=46,ratio=1.0):      # a hexagon mesh over a dark floor
        paths(c,p); grey(c,base); c.fill_preserve(); c.save(); c.clip(); xs=[v[0] for v in p]; ys=[v[1] for v in p]; c.set_line_width(.95); grey(c,hi)
        h=step*ratio; j=0; y=min(ys)
        while y<max(ys)+h:
            x=min(xs)+(j%2)*step*.5-step
            while x<max(xs)+step: c.move_to(x,y); c.line_to(x+step*.5,y-h*.30); c.line_to(x+step,y); c.move_to(x,y); c.line_to(x,y+h*.52); x+=step
            c.stroke(); y+=h*.82; j+=1
        c.restore(); c.new_path()
    def net(c,p):                                  # true hexagons in metres, the same both sides of the car's middle
        w,t=NET; a=w/math.sqrt(3); paths(c,p); grey(c,7); c.fill(); c.save(); paths(c,p); c.clip(); c.new_path(); sy=(RY(.30)-RY(.15))/.15; c.translate(837,RY(.238)); c.scale(-1/.00125,sy); c.set_line_join(cairo.LINE_JOIN_ROUND)
        for wide,v in((t*1.7,34),(t,104)):
            for j in range(-4,5):
                for i in range(-1,25): x,y=(i+(j%2)*.5)*w,j*1.5*a; c.new_path(); [c.line_to(x+a*math.sin(math.pi/3*k),y+a*math.cos(math.pi/3*k)) for k in range(6)]; c.close_path(); grey(c,v); c.set_line_width(wide); c.stroke()
        c.restore(); c.new_path()
    def front(c):
        comb(c,fr(right(LIP)),5.4); comb(c,fr(SLOT),5.4)
        lens_turn(c,(FX(.650),FY(-.165),FX(.822),FY(-.103)),False); lens_clear(c,(FX(.615),FY(-.314),FX(.744),FY(-.246)),9)
    def prisms(c,r,col,cell,hot=(.5,.5,.55),dark=.30,flat=1.0):
        x0,y0,x1,y1=r; c.save(); c.rectangle(x0,y0,x1-x0,y1-y0); c.clip(); col=np.array(col)/255.; g=cairo.LinearGradient(0,y0,0,y1)
        for t,k in((0,1.18),(.5,.92),(1,.66)): g.add_color_stop_rgb(t,*np.minimum(1,col*k))
        c.set_source(g); c.paint(); hx,hy,hr=x0+(x1-x0)*hot[0],y0+(y1-y0)*hot[1],max(x1-x0,y1-y0)*hot[2]; x=x0; i=0
        while x<x1:
            y=y0; j=0
            while y<y1:
                e=max(0,1-math.hypot(x+cell/2-hx,y+cell/2-hy)/hr); v=rnd.random(); w=min(1,.55*e*e+(.35 if v>.94 else 0)); a=np.minimum(1,col*1.4)*(1-w)+w
                c.rectangle(x,y,cell*.52,cell); c.set_source_rgba(*a,.16+.5*e+.12*v); c.fill(); c.rectangle(x+cell*.52,y+cell*.5,cell*.48,cell*.5); c.set_source_rgba(*(col*.25),dark*(1-.6*e)); c.fill(); y+=cell; j+=1
            x+=cell; i+=1
        c.restore(); c.new_path()
    rnd=np.random.default_rng(5)
    def lens_turn(c,r,up=True):                    # clear at the car's middle, amber outside (at the right); a bulb behind each
        x0,y0,x1,y1=r; m=x0+(x1-x0)*.34; prisms(c,(x0,y0,m,y1),(196,200,206),3.0,(.55,.5,.7)); prisms(c,(m,y0,x1,y1),(232,96,22),3.0,(.45,.5,.42)); c.rectangle(m-.8,y0,1.6,y1-y0); grey(c,30,.8); c.fill()
        c.rectangle(x0,y0+(y1-y0)*(.12 if up else .76),x1-x0,(y1-y0)*.10); c.set_source_rgba(1,1,1,.30); c.fill()
        c.rectangle(x0+.9,y0+.9,x1-x0-1.8,y1-y0-1.8); c.set_line_width(2.2); grey(c,24); c.stroke()
        for x in(x0+4.2,x1-4.2): oval(c,x,(y0+y1)/2,1.7,1.7); grey(c,190); c.fill(); oval(c,x,(y0+y1)/2,.7,.7); grey(c,40); c.fill()
    def lens_clear(c,r,R=0,cell=2.8):
        x0,y0,x1,y1=r; c.save(); R=R or min(x1-x0,y1-y0)*.18; rounded(c,x0,y0,x1,y1,R); c.clip(); prisms(c,r,(178,182,186),cell,(.5,.5,.55),.36); c.restore(); rounded(c,x0+.9,y0+.9,x1-.9,y1-.9,R); c.set_line_width(2.0); grey(c,58); c.stroke()
    def lens_one(c,r,col): x0,y0,x1,y1=r; prisms(c,r,col,2.6,(.5,.5,.5)); c.rectangle(x0+.8,y0+.8,x1-x0-1.6,y1-y0-1.6); c.set_line_width(1.8); grey(c,26); c.stroke()
    sheet(DETAIL,front,'front')
    RGBL={'orange':(232,104,24),'red':(206,20,26)}
    def lamp(c,X,Y,rx,ry,col,flip=1):              # a tail lamp: rubber ring, bright rim, ribbed glass over its bulb, a screw at each side
        c.save(); c.translate(X,Y); c.scale(rx/50,ry/50*flip); col=np.array(col)/255.
        for r,v in((50,13),(47.2,64),(45.6,26)): c.arc(0,0,r,0,7); grey(c,v); c.fill()
        c.arc(0,0,44.4,0,7); c.save(); c.clip_preserve(); g=cairo.LinearGradient(0,-44,0,44)          # paler above, full colour below, as the real lens is lit
        for t,a,w in((0,.86,.30),(.42,.92,.22),(.60,1.0,.04),(1,1.10,0)): v=np.minimum(1,col*a)*(1-w)+np.array([.86,.72,.70])*w; g.add_color_stop_rgb(t,*v)
        c.set_source(g); c.paint(); c.new_path()
        g=cairo.RadialGradient(0,3,2,0,3,44)
        for t,a in((0,.42),(.20,.30),(.22,.04),(.6,0),(1,.34)): g.add_color_stop_rgba(t,.12,.02,.01,a)
        c.set_source(g); c.paint()
        for i in range(-15,16):                     # flutes
            x=i*2.95; c.rectangle(x-.55,-45,1.0,90); c.set_source_rgba(1,.93,.88,.36); c.fill(); c.rectangle(x+.6,-45,1.1,90); c.set_source_rgba(*(col*.22),.42); c.fill()
        for i in range(-6,7): c.rectangle(-45,i*3.1-.4,90,.85); c.set_source_rgba(*(col*.25),.26); c.fill()
        for x,y,r,a in((-13,-15,17,.42),(15,13,15,.26),(0,3,9,.40)): g=cairo.RadialGradient(x,y,0,x,y,r); g.add_color_stop_rgba(0,1,.95,.88,a); g.add_color_stop_rgba(1,1,.8,.7,0); c.set_source(g); c.arc(x,y,r,0,7); c.fill()
        c.arc(0,-26,56,0,7); c.set_source_rgba(1,1,1,.07); c.fill(); c.restore(); c.new_path(); c.arc(0,0,44.4,0,7); c.set_line_width(1.6); c.set_source_rgba(*(col*.18),.9); c.stroke()
        for x in(-43,43): c.arc(x,1,4.2,0,7); grey(c,24); c.fill(); c.arc(x,1,3.0,0,7); grey(c,172); c.fill(); c.rectangle(x-2.2,.5,4.4,1.0); grey(c,52); c.fill()
        c.restore()
    def rear(c):
        paths(c,re(HOUSING)); grey(c,24); c.fill(); paths(c,re(right(PANEL))); grey(c,24); c.fill()
        for k,x,y,r in LAMPS: lamp(c,RX(x),RY(y),r*.94/.00125,(RY(y+r)-RY(y-r))*.47,RGBL[k],-1)
        g=re(right(GRILLE)); g=[(x+(4 if x>836 else 0),y) for x,y in g]; net(c,g); c.save(); paths(c,g); c.clip()            # behind it the engine's cooler, wider ribs
        c.restore(); v=re(VENT); paths(c,v); grey(c,9); c.fill_preserve(); c.save(); c.clip(); x=v[2][0]-6
        while x<RX(.50): c.rectangle(x,RY(-.01),1.3,RY(.12)-RY(-.01)); grey(c,30); c.fill(); x+=5.2
        c.restore(); c.new_path()
        lens_clear(c,(RX(.645),RY(-.125),RX(.540),RY(-.076))); lens_one(c,(RX(.861),RY(-.120),RX(.792),RY(-.094)),(196,52,20))
        c.rectangle(462,306,384,86); grey(c,12); c.fill(); comb(c,[(560,318),(845,318),(845,380),(560,380)],9,8,40,1.0)
        for x in(.348,.242): X,Y=RX(x),356; oval(c,X,Y,42,22); grey(c,120); c.fill(); oval(c,X,Y,38,19.5); grey(c,196); c.fill(); oval(c,X,Y,32,16); grey(c,7); c.fill()
        for x in(.10,.30): rounded(c,RX(x)-13,RY(.095),RX(x)+13,RY(.108),2); grey(c,150); c.fill()
    sheet(DETAIL,rear,'rear')
    def top(c):
        for l in LOUVRES: paths(c,tp(l)); grey(c,8); c.fill()
        paths(c,tp(right(ROOF_SLOT))); grey(c,8); c.fill()
        paths(c,tp(NACA)); g=cairo.LinearGradient(TX(1.388),0,TX(1.708),0)
        for t,a in((0,1),(.26,.95),(.45,.42),(1,0)): g.add_color_stop_rgba(t,.02,.02,.02,a)
        c.set_source(g); c.fill()
    sheet(DETAIL,top,'top')
    def intake(z):
        def fn(c):
            f=SL if z=='left' else SR; paths(c,[f(-.665,-.165),f(-.735,-.095),f(-.675,-.330),f(-.645,-.302)]); grey(c,9); c.fill()
            for (z0,y0,z1,y1),col in((MARK_F,(232,112,20)),(MARK_R,(176,24,20))): a,b=f(z0+.008,y0+.004),f(z1-.008,y1-.004); lens_one(c,(min(a[0],b[0]),min(a[1],b[1]),max(a[0],b[0]),max(a[1],b[1])),col)
        return fn
    sheet(DETAIL,intake('left'),'left'); sheet(DETAIL,intake('right'),'right')
    # 5. the wheel: a polished lip with its bolts, five broad dark spokes, nuts, the maker's cap; a small one for the far models
    def wheel(c,cx,cy,R,tyre=False):
        c.save(); c.translate(cx,cy); c.scale(R/186.,R/186.)
        if tyre: oval(c,0,0,250,250); grey(c,17); c.fill()
        for r,v in((186,96),(184,226),(178,150),(175,238),(166,196),(163,120)): oval(c,0,0,r,r); grey(c,v); c.fill()
        g=cairo.RadialGradient(0,0,132,0,0,163); [g.add_color_stop_rgb(t,v/255,v/255,(v+3)/255) for t,v in((0,74),(.35,132),(.75,196),(1,176))]; oval(c,0,0,162,162); c.set_source(g); c.fill()
        g=cairo.LinearGradient(-130,-150,130,150); [g.add_color_stop_rgba(t,1,1,1,a) for t,a in((0,.0),(.22,.34),(.34,.02),(.64,.0),(.78,.22),(1,0))]; oval(c,0,0,184,184); c.set_source(g); c.fill()
        oval(c,0,0,140,140); grey(c,128); c.fill()
        for i in range(40): t=2*math.pi*(i+.5)/40; x,y=136*math.cos(t),136*math.sin(t); oval(c,x+.8,y+1,3.6,3.6); grey(c,60); c.fill(); oval(c,x,y,3.0,3.0); grey(c,236); c.fill()
        oval(c,0,0,130.5,130.5); grey(c,54); c.fill(); oval(c,0,0,128,128); g=cairo.LinearGradient(-90,-110,90,110); g.add_color_stop_rgb(0,.215,.215,.225); g.add_color_stop_rgb(1,.140,.140,.150); c.set_source(g); c.fill()
        for k in range(5):
            h=opening(k); c.new_path(); [c.line_to(x,-y) for x,y in h]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(5); grey(c,84); c.stroke_preserve(); c.set_line_width(2.0); grey(c,122); c.stroke_preserve(); grey(c,8); c.fill()
            t=math.radians(54+72*k); c.save(); c.rotate(-t); 
            for y,v in((-5.5,96),(5.5,26)): c.move_to(58,y); c.line_to(121,y*2.4); c.set_line_width(1.5); grey(c,v,.8); c.stroke()
            c.restore()
        oval(c,0,0,52,52); g=cairo.RadialGradient(-12,-16,4,0,0,54); g.add_color_stop_rgb(0,.29,.29,.30); g.add_color_stop_rgb(1,.17,.17,.18); c.set_source(g); c.fill_preserve(); c.set_line_width(1.6); grey(c,96); c.stroke()
        for k in range(5):
            t=math.radians(54+72*k); x,y=36*math.cos(t),-36*math.sin(t); oval(c,x,y,9.5,9.5); grey(c,16); c.fill(); paths(c,[(x+7*math.cos(math.pi/3*j),y+7*math.sin(math.pi/3*j)) for j in range(6)]); grey(c,206); c.fill_preserve(); c.set_line_width(.9); grey(c,88); c.stroke(); oval(c,x,y,3,3); grey(c,72); c.fill()
        oval(c,0,0,21,21); grey(c,98); c.fill(); oval(c,0,0,19,19); grey(c,22); c.fill()
        c.save(); c.translate(92*math.cos(math.radians(-18)),-92*math.sin(math.radians(-18))); c.scale(.031,-.031)     # the orange script on one spoke
        for s in SV: smooth(c,np.array(s,float)*[1,.48]); c.set_source_rgb(.93,.46,.10); c.fill()
        c.restore(); c.restore()
    def wheels(c):
        c.rectangle(1153,0,383,394); grey(c,14); c.fill(); wheel(c,*WHEEL)
        x0,y0,x1,y1=SMALL_WHEEL; r=(x1-x0)/2; c.save(); c.arc((x0+x1)/2,(y0+y1)/2,r,0,7); c.clip(); wheel(c,(x0+x1)/2,(y0+y1)/2,r*141/190,True); c.restore()
    x0,y0,x1,y1=[int(v*K) for v in(1396,618,1510,716)]; al[y0:y1,x0:x1]=0; rgb[y0:y1,x0:x1]=20; sheet(DETAIL,wheels)
    if badge is not None:                          # the maker's cap: the badge again, small
        b,_,(w,h)=badge; k=30*K/h; m=cv2.resize(b,None,fx=k,fy=k,interpolation=cv2.INTER_AREA); poly=np.zeros(b.shape[:2],'u1'); cv2.fillPoly(poly,[P(badge[1].exterior.coords)],255); a=cv2.resize(poly,(m.shape[1],m.shape[0]),interpolation=cv2.INTER_AREA)[...,None]/255.
        Y,X=int(WHEEL[1]*K-m.shape[0]/2),int(WHEEL[0]*K-m.shape[1]/2); t=slice(Y,Y+m.shape[0]),slice(X,X+m.shape[1]); rgb[t]=m*a+rgb[t]*(1-a)
    # 6. the near model's own pictures
    def extra(c):
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-3,x1-x0+8,y1-y0+6); grey(c,26); c.fill()
        for v,g,w in((.08,50,1.2),(.14,12,1.2),(.60,44,1.0),(.88,58,1.6),(.95,12,1.4)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        for x,w in((x0+34,52),(x0+112,30)): rounded(c,x,y0+(y1-y0)*.26,x+w,y0+(y1-y0)*.50,2); c.set_line_width(1.1); grey(c,54); c.stroke()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-2,x1-x0+8,y1-y0+4); grey(c,27); c.fill()
        for i in range(-2,46):
            X=x0+(x1-x0)*i/44
            for a,b,d in((0,.27,5),(.31,.49,-4),(.51,.69,4),(.73,1,-5)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+d,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        c.rectangle(849,3,151,76); grey(c,16); c.fill(); x,y,r=BRAKE; oval(c,x,y,r,r); grey(c,112); c.fill()
        for i in range(14): oval(c,x,y,r*(.46+.52*i/14),r*(.46+.52*i/14)); c.set_line_width(.8); grey(c,146 if i%2 else 96); c.stroke()
        for i in range(36): t=2*math.pi*i/36; e=r*(.58+.32*(i%3)/2); oval(c,x+e*math.cos(t),y+e*math.sin(t),1.0,1.0); grey(c,30); c.fill()
        oval(c,x,y,r*.44,r*.44); grey(c,44); c.fill()
        for k in LAMP: X,Y,R=LAMP[k]; c.rectangle(X-R-2,Y-R-2,2*R+4,2*R+4); grey(c,16); c.fill(); lamp(c,X,Y,R,R,RGBL[k])
        lens_turn(c,TURN); c.rectangle(FOG[0]-2,FOG[1]-2,FOG[2]-FOG[0]+4,FOG[3]-FOG[1]+4); grey(c,30); c.fill(); lens_clear(c,FOG,11,3.0); lens_clear(c,CLEAR); lens_one(c,AMBER,(232,104,22)); lens_one(c,RED,(182,22,20))
        col=dict(dark=(8,8,9),rubber=(21,21,22),chrome=(222,222,226),steel=(96,96,100),soot=(26,25,24),gold=(196,152,58),black=(20,20,21),satin=(30,30,32))
        for k,v in col.items(): X,Y=SWATCH[k]; c.rectangle(X-SW/2-3,Y-SW/2,SW+6,SW); c.set_source_rgb(*[u/255 for u in v]); c.fill()
    sheet(DETAIL,extra)
    sheet(PAINT,lambda c:[(c.rectangle(SWATCH[k][0]-SW/2,SWATCH[k][1]-SW/2,SW,SW),grey(c,v),c.fill()) for k,v in(('body',212),('shade',110),('pod',128),('letter',60))])
    x0,y0,x1,y1=LAMP_FACE; W,H=x1-x0,y1-y0
    def face(c):                                   # a headlamp: one block of pressed glass over a mirror, all of this picture (detail_diab.headlamps cuts it into the cover's face)
        r=np.random.default_rng(23); c.rectangle(x0-4,y0-4,W+8,H+6); grey(c,22); c.fill(); c.save(); c.translate(x0,y0); X,Y=W*.5,H*.50
        rounded(c,0,0,W,H,15); g=cairo.LinearGradient(0,0,0,H); [g.add_color_stop_rgb(t,v/255,v/255,(v+4)/255) for t,v in((0,176),(.12,92),(.8,70),(1,150))]; c.set_source(g); c.fill()
        rounded(c,2.6,2.6,W-2.6,H-2.6,13); grey(c,26); c.fill(); rounded(c,4.4,4.4,W-4.4,H-4.4,11.5); c.clip()
        g=cairo.RadialGradient(X,Y,4,X,Y,W*.62); [g.add_color_stop_rgb(t,*[v/255 for v in q]) for t,q in((0,(150,140,120)),(.25,(222,212,190)),(.55,(188,186,182)),(.85,(142,148,156)),(1,(92,98,108)))]; c.set_source(g); c.paint()
        for k in range(95):                        # what the mirror shows: broken patches of sky, gold and dark, drawn out upright
            a=r.random()*6.283; d=r.random()**.6; x,y=X+W*.50*d*math.cos(a),Y+H*.50*d*math.sin(a); q=[(1,1,.98),(.99,.86,.58),(.78,.58,.30),(.72,.82,.94),(.24,.22,.22)][r.choice(5,p=(.38,.25,.15,.13,.09))]; w,h=3+7*r.random(),5+13*r.random(); g=cairo.RadialGradient(0,0,0,0,0,1)
            g.add_color_stop_rgba(0,*q,.55+.40*r.random()); g.add_color_stop_rgba(.62,*q,.36); g.add_color_stop_rgba(1,*q,0); c.save(); c.translate(x,y); c.rotate(.9*(r.random()-.5)); c.scale(w,h); c.set_source(g); c.arc(0,0,1,0,7); c.fill(); c.restore()
        x=0; cell=3.6                              # the glass: upright flutes, each a little lens: lit on one side, dark on the other, its light broken at a height of its own
        while x<W:
            g=cairo.LinearGradient(x,0,x+cell,0); [g.add_color_stop_rgba(t,v,v,v,a) for t,v,a in((0,1,.0),(.28,1,.34),(.45,1,.05),(.80,.05,.06),(1,.05,.42))]; c.set_source(g); c.rectangle(x,0,cell,H); c.fill()
            y=-8*r.random()
            while y<H:
                h=5+13*r.random(); e=max(0,1-math.hypot((x-X)/(W*.46),(y+h/2-Y)/(H*.52))); v=r.random()
                if v>.52: q=(1,.985,.93) if v>.70 else (1,.88,.62); g=cairo.LinearGradient(0,y,0,y+h); [g.add_color_stop_rgba(t,*q,k*(.22+.62*e)) for t,k in((0,0),(.35,1),(.7,.8),(1,0))]; c.set_source(g); c.rectangle(x+.5,y,cell-1.3,h); c.fill()
                y+=h
            x+=cell
        for y in(H*.27,H*.73): c.rectangle(0,y,W,.8); c.set_source_rgba(.08,.08,.10,.30); c.fill(); c.rectangle(0,y+.8,W,.7); c.set_source_rgba(1,1,1,.30); c.fill()
        g=cairo.RadialGradient(X,Y,3,X,Y,17); [g.add_color_stop_rgba(t,1,.97,.86,a) for t,a in((0,.95),(.4,.55),(1,0))]; c.set_source(g); c.paint()      # the bulb, its cap dark in the middle
        g=cairo.RadialGradient(X,Y,1,X,Y,7.5); [g.add_color_stop_rgba(t,.17,.15,.14,a) for t,a in((0,.85),(.55,.70),(1,0))]; c.set_source(g); c.paint()
        for k in range(13):                        # glints
            a=r.random()*6.283; d=.25+.68*r.random(); x,y=X+W*.44*d*math.cos(a),Y+H*.42*d*math.sin(a); l=2.6+4.2*r.random()
            for p,q in((l,.55),(.55,l*.8)): oval(c,x,y,p,q); c.set_source_rgba(1,1,1,.85); c.fill()
            oval(c,x,y,1.15,1.15); c.set_source_rgb(1,1,1); c.fill()
        g=cairo.LinearGradient(0,0,W*.35,H); [g.add_color_stop_rgba(t,1,1,1,a) for t,a in((0,.34),(.26,.10),(.27,0),(1,0))]; c.set_source(g); c.paint(); c.restore()
    sheet(DETAIL,face)
    def deck_net(c):                               # the same net as the grille's, for the deck's vents
        x0,y0,x1,y1=DECK_NET; c.rectangle(x0-3,y0-2,x1-x0+6,y1-y0+4); c.clip(); grey(c,7); c.paint(); c.translate(x0,y1); c.scale((x1-x0)/.32,-(y1-y0)/.100); w=.0175; a=w/math.sqrt(3)
        for j in range(-1,9):
            for i in range(-1,21): x,y=(i+(j%2)*.5)*w,j*1.5*a; c.new_path(); [c.line_to(x+a*math.sin(math.pi/3*k),y+a*math.cos(math.pi/3*k)) for k in range(6)]; c.close_path(); grey(c,92); c.set_line_width(.0026); c.stroke()
    sheet(DETAIL,deck_net)
    def put(im,at,w,h):
        x,y,W,H=at; q_=min(W/w,H/h)*K; m=cv2.resize(im,None,fx=q_,fy=q_,interpolation=cv2.INTER_AREA if q_<1 else cv2.INTER_CUBIC); X0,Y0=int(round(x*K-m.shape[1]/2)),int(round(y*K-m.shape[0]/2)); t=slice(Y0,Y0+m.shape[0]),slice(X0,X0+m.shape[1]); rgb[t]=np.clip(m,0,255); al[t]=DETAIL
    if badge is not None: put(badge[0],EMBLEM_AT,*badge[2])
    if script is not None: x,y,W,H=SCRIPT_AT; t=slice(int((y-H/2-2)*K),int((y+H/2+2)*K)),slice(int((x-W/2-2)*K),int((x+W/2+2)*K)); rgb[t]=14; al[t]=DETAIL; put(script[0],SCRIPT_AT,*script[2])
    rgb+=np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
HOLE=[(59,-14),(59,14),(76,22.5),(98,25),(114,24),(122,15),(122,-15),(114,-24),(98,-25),(76,-22.5)]     # an opening between two spokes: radius in px of the picture, degrees
def opening(k): return [(r*math.cos(math.radians(90+72*k+a)),r*math.sin(math.radians(90+72*k+a))) for r,a in HOLE]
SCRIPT_FINE=17.0; SCRIPT_BACK=14                    # px of the supplied picture its outline is kept to; the grey behind its letters
def script_of(path):
    """the maker's script, a see-through picture: its colours on the grille's dark, its outline (holes closed), its size"""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    a=np.array(Image.open(path).convert('RGBA')).astype('f4'); w=a[...,3:]/255; solid=(a[...,3]>120).astype('u1'); g=[]
    for c in cv2.findContours(solid,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0]:
        if cv2.contourArea(c)>300: g.append(Polygon(c[:,0]+.5).buffer(0).buffer(1.5).simplify(SCRIPT_FINE).buffer(0))
    g=unary_union(g); x0,y0,x1,y1=[int(v) for v in g.bounds]; x0,y0=max(0,x0-4),max(0,y0-4); x1,y1=min(a.shape[1],x1+5),min(a.shape[0],y1+5)
    rgb=np.clip((a[...,:3]-128)*1.12+150,0,255)*w+SCRIPT_BACK*(1-w)          # a little brighter: it is small on the car
    import shapely
    return rgb[y0:y1,x0:x1],shapely.transform(g,lambda q:q-[x0,y0]),(x1-x0,y1-y0)
def small_of(hd):
    a=np.array(hd).astype('f4'); f=SIDE//256; s=a.reshape(256,f,256,f,4).mean((1,3)); v=s[...,3]; s[...,3]=np.where(v<60,0,np.where(v<186,PAINT,DETAIL)); return Image.fromarray(s.round().astype('u1'),'RGBA')
def tga_of(hd,like): return _tga(small_of(hd),like)
