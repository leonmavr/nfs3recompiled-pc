#!/usr/bin/env python3
"""The Charger Daytona (dcdy) in detail: its own model with its tail, grille, hood and doors cut in, real
bumper, wing, scoops, wheels and pop-up lamps, and its texture at 2048.

    python3 tools/detail_dcdy.py FROM OUT [--band white|red|black|paint] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (256), car00-hd.png (2048, what
NFS_CAR_SKINS draws) and exhausts.json.  The game's car has 6 parts; OUT's has the 13 of the game's own
cars, as raised lamps are part 12 and are drawn for no car with fewer.  tools/detail_corv.py has the tools
(smoothing, cutting), tools/detail_diab.py those that work in metres; tools/detail_dcdy_skin.py draws the
texture and has the outlines.  TECHNICAL.md, "The Daytona in detail".
"""
import argparse, collections, json, math, struct, sys
from pathlib import Path
import numpy as np
import shapely
import trimesh
from shapely.geometry import Polygon
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_diab as I
import detail_dcdy_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, unit, k3
from detail_diab import cut, normal, hit, thin, circle, px, uvpx, V3, TAIL, SIDE, ABOVE, IN_T, IN_F, DOWN

CAR='dcdy'; I.skin=D.skin=skin; SW=lambda n:px(*skin.SWATCH[n])
D.MERGE_DEG=48; SPLIT=(.0055,.0085); D.SHADE_DEG=34; D.SHADE_LEN=.55; D.CORNER_DEG=46; D.LINE_EPS=.0035
D.BULGE=.018; D.LINE_BULGE=.030; D.LIMIT=.026; PASSES=2
I.TYRE_SEG=20
PIT=[V3(*p) for p in((.714,.094,-2.174),(.743,.058,-2.423),(.815,.068,-2.086),(.756,.102,-2.102))]
MIRROR_HOLE=[V3(*p) for p in((.8775,.1430,.6051),(.8990,.0956,.6042),(.8895,.0996,.6484))]
# half a car is built, its right one, and mirrored: x is from the car's middle here
def add(L,P,N,U,f):
    for t in((0,1,2),(0,2,3)) if len(P)==4 else ((0,1,2),):
        p=[P[k] for k in t]
        if np.linalg.norm(np.cross(p[1]-p[0],p[2]-p[0]))>1e-9: L.append(T(p,[N[k] for k in t],[U[k] for k in t],f))
def loft(R,col,f=0,closed=False,flip=None,crease=.35):
    """a skin over rows of points, shaded smooth but over sharp edges; col a swatch or a function (row, column) -> uv"""
    L=[]; n=len(R[0]); c=np.mean([p for r in R for p in r],0); F=[]; acc=collections.defaultdict(lambda:np.zeros(3)); u=col if callable(col) else (lambda i,j:SW(col))
    for i in range(len(R)-1):
        for j in range(n if closed else n-1):
            k=(j+1)%n; P=[R[i][j],R[i+1][j],R[i+1][k],R[i][k]]; q=np.cross(P[2]-P[0],P[3]-P[1])
            if np.linalg.norm(q)<1e-10: continue
            q=unit(q); mid=sum(P)/4; out=(mid-(flip(mid) if flip else c))
            if q@out<0: q=-q
            F.append((P,q,[u(i,j),u(i+1,j),u(i+1,j+1),u(i,j+1)])); 
            for p in P: acc[k3(p)]+=q
    for P,q,U in F: add(L,P,[(lambda s:s if s@q>crease else q)(unit(acc[k3(p)])) for p in P],U,f)
    return L
def fan(P,n,col,f=0): return [T([P[0],P[i],P[i+1]],[n]*3,[SW(col)]*3,f) for i in range(1,len(P)-1)]
def mirrored(L): return [T([p*[-1,1,1] for p in t.P][::-1],[n*[-1,1,1] for n in t.N][::-1],t.U[::-1],t.f) for t in L]
def frame_at(B,proj,q,pick):
    """the skin's point and way out under a point of a plane (metres)"""
    p=hit(B,proj,(q[0]*1e3,q[1]*1e3),pick)
    for t in B:
        if t.f!=0 or not pick(t): continue
        Q=np.array([proj(v) for v in t.P]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
        if abs(np.linalg.det(A))<1e-6: continue
        s,r=np.linalg.solve(A,np.array(q)*1e3-Q[0])
        if min(s,r,1-s-r)>-4e-3: return p,unit(t.N[0]*(1-s-r)+t.N[1]*s+t.N[2]*r)
back=lambda t:max(p[2] for p in t.P)<-2.2 and normal(t)[2]<-.45
nose=lambda t:min(p[2] for p in t.P)>1.7 and normal(t)[1]>.3 and min(p[1] for p in t.P)>-.47
ahead=lambda t:min(p[2] for p in t.P)>2.2 and max(p[0] for p in t.P)<.36 and normal(t)[2]>.05 and min(p[1] for p in t.P)>-.45
flank=lambda t:abs(normal(t)[0])>.55 and min(p[0] for p in t.P)>.6
above=lambda t:normal(t)[1]>.45
under=lambda t:normal(t)[1]<-.45
def picture(r,x0,y0,x1,y1):
    a,b,d,e=r; return lambda p:px(a+(d-a)*(p[0]/1e3-x0)/(x1-x0),e-(e-b)*(p[1]/1e3-y0)/(y1-y0))
def disc(c,x,y,r): X,Y,R=c; return lambda p:px(X+(p[0]/1e3-x)/r*R,Y-(p[1]/1e3-y)/r*R)
def insets(B):
    black=lambda p:SW('black'); band=lambda p:SW('band'); f,b=skin.band_edges(np.array([.05,-.45,-.62])); up=lambda t:max(p[2] for p in t.P)<-1.3 and normal(t)[1]>.62 and min(p[1] for p in t.P)>0; out=lambda t:max(p[2] for p in t.P)<-1. and normal(t)[1]<=.62 and normal(t)[0]>.45
    # the tail's band, over the deck and down the sides
    yield cut('band, deck',[(-.05,f[0]),(1.1,f[0]),(1.1,b[0]),(-.05,b[0])],0,ABOVE,DOWN,up,uv=band,flat=True)
    yield cut('band, side',[(f[0],.30),(f[0],.05),(f[1],-.45),(f[2],-.75),(b[2],-.75),(b[1],-.45),(b[0],.05),(b[0],.30)],0,SIDE,V3(-1,0,0),out,uv=band,flat=True)
    # the tail: one black hollow from side to side, a deep socket for each lamp in it
    yield cut('tail panel',skin.PANEL,skin.PANEL_DEPTH,TAIL,IN_T,back,uv=black,wall=SW('body'))
    x0,y0,x1,y1=I.bounds(skin.LAMP); yield cut('tail lamp',skin.LAMP,skin.LAMP_DEPTH,TAIL,IN_T,back,uv=picture(skin.LENS,x0,y0,x1,y1),wall=SW('steel'))
    x,y,r=skin.REVERSE; yield cut('reverse bezel',circle(x,y,r*1.36,12),-.005,TAIL,IN_T,back,uv=lambda p:SW('steel'),wall=SW('steel'))
    yield cut('reversing lamp',circle(x,y,r,12),.009,TAIL,IN_T,back,uv=disc(skin.CLEAR,x,y,r),wall=SW('black'))
    # the nose: the grille in its frame, the two ducts under it
    at=lambda x,y:hit(B,TAIL,(x*1e3,y*1e3),nose)[2]; (x0,y0,x1,y1)=(.01,*I.bounds(skin.GRILLE)[1:]); x1-=.012; y0+=.008; y1-=.004; a,b,c=at(x0,y0),at(x0,y1),at(x1,y0); flat=lambda x,y:a+(b-a)*(y-y0)/(y1-y0)+(c-a)*(x/x1)**2          # one even face, whatever the skin does there
    sunk=lambda d:lambda p:at(min(p[0]/1e3,.2995),p[1]/1e3)-flat(p[0]/1e3,p[1]/1e3)+d
    yield cut('grille frame',skin.GRILLE_FRAME,sunk(-.007),TAIL,IN_F,nose,uv=black,wall=SW('black'))
    x0,y0,x1,y1=(0,*I.bounds(skin.GRILLE)[1:]); yield cut('grille',skin.GRILLE,.034,TAIL,IN_F,ahead,uv=picture(skin.NET,x0,y0,x1,y1),wall=SW('dark'))
    # the hood: a long hollow each side of its spear, deep ahead and running out to the rear; the cowl's grille
    a,b=skin.SCALLOP_Z; yield cut('hood hollow',skin.SCALLOP,lambda p:skin.SCALLOP_DEPTH*max(0,min(1,(p[1]/1e3-a)/(b-a)))**.9,ABOVE,DOWN,above,wall=SW('shade'))
    x0,z0,x1,z1=I.bounds(skin.SLIT); yield cut('hood slit',skin.SLIT,.016,ABOVE,DOWN,above,uv=lambda p:SW('dark'),wall=SW('dark'))
    x0,z0,x1,z1=I.bounds(skin.COWL); yield cut('cowl',skin.COWL,.010,ABOVE,DOWN,above,uv=picture(skin.LOUVRE,0,z0,x1,z1),wall=SW('black'))
    # the doors' two scallops: sharp at the front, running out to the rear
    a,b=skin.DOOR_Z
    for n,o in(('door scallop',skin.DOOR_UP),('door scallop',skin.DOOR_LOW)): yield cut(n,o,lambda p:skin.DOOR_DEPTH*max(0,min(1,(p[0]/1e3-a)/(b-a)))**1.2,SIDE,V3(-1,0,0),flank,wall=SW('shade'))
    for n,(z0,y0,z1,y1),r in(('front marker',skin.MARK_F,skin.AMBER),('rear marker',skin.MARK_R,skin.RED)):
        yield cut(n+' rim',I.skin.box(z0-.009,y0-.008,z1+.009,y1+.008,.008),-.004,SIDE,V3(-1,0,0),flank,uv=lambda p:SW('steel'),wall=SW('steel'))
        yield cut(n,I.skin.box(z0,y0,z1,y1,.005),.004,SIDE,V3(-1,0,0),flank,uv=picture(r,z0,y0,z1,y1),wall=SW('black'))
    z0,y0,z1,y1=skin.TEXT; yield cut('lettering',[(z0,y0),(z1,y0),(z1,y1),(z0,y1)],0,SIDE,V3(-1,0,0),flank,uv=picture(skin.TEXT_AT,z0,y0,z1,y1),flat=True)

# ---- parts that stand on the body
TRIM=(.004,.0055,.0125,.002)                       # the bright trim round the glass, metres: over the glass, its height there, over the paint, how deep that edge is sunk
def trim(B):
    E=collections.defaultdict(list); L=[]
    for t in B:
        for i in range(3): E[frozenset((k3(t.P[i]),k3(t.P[(i+1)%3])))].append((t,i))
    chrome=SW('chrome'); ed=[]; out=collections.defaultdict(lambda:np.zeros(3)); up=collections.defaultdict(lambda:np.zeros(3))
    lit=lambda t:all((lambda q:skin.PILLAR[0]<q[0]<skin.PILLAR[2] and skin.PILLAR[1]<q[1]<skin.PILLAR[3])(uvpx(u)) for u in t.U)
    for e,l in E.items():
        g=[x for x in l if x[0].f==2]; p=[x for x in l if x[0].f==0]
        if len(g)!=1 or len(p)!=1 or lit(p[0][0]): continue
        t,i=p[0]; a,b,c=t.P[i],t.P[(i+1)%3],t.P[(i+2)%3]; d=unit(b-a); w=unit((c-a)-d*((c-a)@d)); ed.append((a,b,normal(t)))
        for q in(a,b): out[k3(q)]+=w; up[k3(q)]+=normal(t)
    o1,h1,o2,h2=TRIM
    for a,b,n in ed:
        v=[(a,-o1,h1),(b,-o1,h1),(b,o2,-h2),(a,o2,-h2)]; P=[]
        for q,o,h in v: s=unit(out[k3(q)]); u=unit(up[k3(q)]); P.append(q+s*o+u*h)
        add(L,P,[unit(unit(up[k3(q)])*.8-unit(out[k3(q)])*.6*(1 if o<0 else -.4)) for q,o,h in v],[chrome]*4,0)
    return L
def outline_at(B,y):
    """the tail's outline from above at a height, out to its flank: points and ways out"""
    r=[]
    for x in skin.BUMPER_X: p,n=frame_at(B,TAIL,(x,y),back); r.append((p,unit(n*[1,0,1])))
    for z in skin.BUMPER_Z: p,n=frame_at(B,SIDE,(z,y),lambda t:abs(normal(t)[0])>.4 and min(q[0] for q in t.P)>.6); r.append((p,unit(n*[1,0,1])))
    return r
def smoothed(p,k=2):
    p=np.array(p,float)
    for _ in range(k): q=p.copy(); q[1:-1]=(p[:-2]+2*p[1:-1]+p[2:])/4; p=q
    return p
def bumper(B):
    """the rear bumper: one section swept along the tail, higher in the middle, round the corners"""
    o=outline_at(B,skin.BUMPER_Y); P=smoothed([p for p,_ in o]); N=[unit(n) for n in smoothed([n for _,n in o])]; N[0]=V3(0,0,-1); R=[]
    for i,(p,n) in enumerate(zip(P,N)):
        k=np.clip((abs(p[0])-skin.BUMPER_STEP[0])/(skin.BUMPER_STEP[1]-skin.BUMPER_STEP[0]),0,1); k=k*k*(3-2*k); y0=skin.BUMPER_MID[0]*(1-k)+skin.BUMPER_END[0]*k; y1=skin.BUMPER_MID[1]*(1-k)+skin.BUMPER_END[1]*k; e=1 if i<len(P)-1 else .45
        R.append([V3(p[0],y0+(y1-y0)*v,p[2])+n*(d*e if d>0 else d) for v,d in skin.BUMPER_SECTION])
    a_,b_,d_,e_=skin.SHINE; tone=lambda i,j:px((a_+d_)/2,b_+(e_-b_)*skin.BUMPER_SECTION[j][0]); L=loft(R,tone,flip=lambda q:q*[.93,1,.965]); e=R[-1]; c=sum(e)/len(e); n=unit(P[-1]-P[-2])
    for a,b in zip(e,e[1:]): L.append(T([c,a,b],[n]*3,[SW('chrome')]*3,0))
    return L
def tube(P,r,seg,col,ends=True,flat=(1,1),up=V3(1,0,0)):
    """a bar along points; r its half thickness at each"""
    R=[]; P=[np.array(p,float) for p in P]
    for i,p in enumerate(P):
        d=unit(P[min(i+1,len(P)-1)]-P[max(i-1,0)]); a=unit(up-d*(up@d)); b=np.cross(d,a); q=r[i] if hasattr(r,'__len__') else r
        R.append([p+a*q*flat[0]*math.cos(2*math.pi*(j+.5)/seg)+b*q*flat[1]*math.sin(2*math.pi*(j+.5)/seg) for j in range(seg)])
    near=lambda q:P[int(np.argmin([np.linalg.norm(q-p) for p in P]))]; mids=[(a+b)/2 for a,b in zip(P,P[1:])]; L=loft(R,col,closed=True,flip=lambda q:mids[int(np.argmin([np.linalg.norm(q-p) for p in mids]))])
    if ends:
        for e,n in((R[0],unit(P[0]-P[1])),(R[-1],unit(P[-1]-P[-2]))): L+=fan(e,n,col)
    return L
def scoop(B):
    """the bulge on top of a fender, over the wheel: low and round ahead, open to the rear"""
    x0,x1,za,zb=skin.SCOOP; H=skin.SCOOP_HEIGHT; R=[]; prof=((0,0),(.05,.70),(.20,1.),(.80,1.),(.95,.70),(1,0))
    for s,h,w in((0,.25,.80),(.06,.58,.92),(.30,.80,1),(.65,.95,1),(1,1,1)):
        z=zb+(za-zb)*s; r=[]
        for u,v in prof:
            x=(x0+x1)/2+(x1-x0)*(u-.5)*w; y=hit(B,ABOVE,(x*1e3,z*1e3),lambda t:normal(t)[1]>.2)[1]; r.append(V3(x,y-.004+h*H*v,z-.0*v))
        R.append(r)
    top=lambda q:q-V3(0,.2,0); L=loft(R,'body',flip=top); a=R[0]; L+=fan(a,unit(V3(0,.5,1)),'body'); e=R[-1]; c=sum(e)/len(e); i=[c+(p-c)*[.86,.74,1]+V3(0,-.003,0) for p in e]; n=V3(0,0,-1); d=[p+V3(0,0,.05) for p in i]
    for k in range(len(e)-1): add(L,[e[k],e[k+1],i[k+1],i[k]],[n]*4,[SW('body')]*4,0)
    L+=fan(i,n,'dark',1); return L                 # a flat black mouth: seen from above and behind only
def spear(B):
    """the crease down the hood's middle"""
    R=[]
    for z,h,w in skin.SPEAR:
        y=hit(B,ABOVE,(1.,z*1e3),above)[1]; y1=hit(B,ABOVE,(w*1e3,z*1e3),above)[1]; R.append([V3(0,y+h,z),V3(w*.30,y+h*.90,z),V3(w,y1-.003,z)])
    L=loft(R,'body',flip=lambda q:q-V3(0,.3,0),crease=-1)
    for t in L:
        for p,n in zip(t.P,t.N):
            if p[0]<1e-4: n[0]=0; n/=np.linalg.norm(n)
    return L
def pin(B):
    x,z=skin.PIN; p,n=frame_at(B,ABOVE,(x,z),above); a=unit(np.cross(n,V3(0,0,1))); b=np.cross(n,a); ring=lambda r,h,k:[p+n*h+a*r*math.cos(2*math.pi*(j+.5)/k)+b*r*math.sin(2*math.pi*(j+.5)/k) for j in range(k)]
    lo,hi=ring(.030,-.001,8),ring(.024,.006,8); L=loft([lo,hi],'chrome',closed=True,flip=lambda q:p-n*.05); L+=fan(hi,n,'chrome'); L+=tube([p+n*.016-a*.020,p+n*.016+a*.020],.003,4,'chrome',up=n); return L
def mirror(B):
    """round, on a stalk: the shell ahead, its glass to the rear"""
    c=V3(*skin.MIRROR); r=skin.MIRROR_R; R=[]; n=9
    for dz,k in((-.004,1.),(.026,.95),(.052,.66),(.065,.02)): R.append([c+V3(r*k*math.cos(2*math.pi*j/n),r*k*math.sin(2*math.pi*j/n),dz) for j in range(n)])
    a_,b_,d_,e_=skin.SHINE; L=loft(R,lambda i,j:px((a_+d_)/2,b_+(e_-b_)*(.5-.5*math.sin(2*math.pi*j/n))),closed=True,crease=-1); g=[c+V3(r*.86*math.cos(2*math.pi*j/n),r*.86*math.sin(2*math.pi*j/n),-.002) for j in range(n)]; w=V3(0,0,-1); e=[p+V3(0,0,0) for p in R[0]]
    for j in range(n): k=(j+1)%n; add(L,[e[j],e[k],g[k],g[j]],[w]*4,[SW('chrome')]*4,0)
    L+=fan(g,w,'glass'); foot=V3(*skin.MIRROR_FOOT); L+=tube([foot,(foot+c)/2+V3(-.004,-.030,.01),c+V3(-.012,-r*.8,.015)],[.014,.0085,.0085],6,'chrome',up=V3(0,0,1)); return L
def handle(B):
    z0,z1,y=skin.HANDLE; f=lambda t:flank(t); q=lambda z,yy,d:(lambda pn:pn[0]+V3(1,0,0)*d)(frame_at(B,SIDE,(z,yy),f)); L=[]
    R=[[q(z,y+dy,d*k) for dy,d in((.010,-.002),(.008,.014),(-.006,.016),(-.010,-.002))] for z,k in((z0,.35),(z0+.012,1),(z1-.012,1),(z1,.35))]; L=loft(R,'chrome',flip=lambda p:p-V3(.1,0,0)); c=q(z0+.018,y-.036,.004); return L+fan([c+V3(0,.010*math.sin(k*math.pi/4),.010*math.cos(k*math.pi/4)) for k in range(8)],V3(1,0,0),'chrome')
def wing():
    """the game's: a bar on two tall fins, with an aerofoil's section, the fins thin and raked"""
    X,Y0,Y1=skin.WING_X,skin.WING_Y0,skin.WING_Y1; a0,b0=skin.WING_FOOT; a1,b1=skin.WING_HEAD; L=[]; R=[]
    sec=((0,0),(.10,.80),(.32,1.),(.70,.62),(1,0),(.70,-.62),(.32,-1.),(.10,-.80))                  # front to back along the chord, sideways
    for v,t in((0,1.25),(.06,1.),(.5,.85),(.93,.72)):
        x=X[0]+(X[1]-X[0])*v; y=Y0+(Y1-Y0)*v; za=a0+(a1-a0)*v; zb=b0+(b1-b0)*v; R.append([V3(x+s*skin.WING_FIN*t,y,za+(zb-za)*u) for u,s in sec])
    L=loft(R,'band',closed=True,flip=lambda q:V3(X[0]+(X[1]-X[0])*(q[1]-Y0)/(Y1-Y0),q[1],np.clip(q[2],*sorted((a1-.03,b1+.03)))),crease=.2)
    # the bar: from the middle out, then turned down into the fin
    foil=((0,-.30),(.05,.45),(.25,1.),(1,.55),(1,.10),(.45,-.95),(.12,-.90)); R=[]; c=skin.WING_BAR/2
    top=Y1
    for x,y,e in((0,top+.012,1),(X[1]*.55,top+.009,1),(X[1]-.030,top+.004,1),(X[1]-.006,top-.006,1),(X[1]+.0055,top-.030,.9),(X[1]+.010,top-.064,.55)):
        v=np.clip((X[1]+.010-x)/.016,0,1); nx=1-v if x>X[1]-.031 else 0
        out=V3(nx,1-nx*.9,0); out=unit(out); q=min(1,(y-Y0)/(Y1-Y0)); za,zb=a0+(a1-a0)*q+.003,b0+(b1-b0)*q-.003; R.append([V3(x,y,za+(zb-za)*u)+out*s*c*e+V3(0,.012*(u-.4)*(1-nx),0) for u,s in foil])
    L+=loft(R,'band',closed=True,flip=lambda q:V3(min(q[0],X[1]-.004),min(q[1],top+.010) if q[0]<X[1]-.02 else q[1]-.004,q[2]*.5+(a1+b1)/4),crease=.2)
    return L
def chin():
    """the blade under the nose"""
    R=[]
    for x,z,y in skin.CHIN: d=.20*(1-.35*(x/.7)**2); R.append([V3(x,-.560+.012*(x/.7),z-d),V3(x,y+.016,z),V3(x,y,z+.004),V3(x,y-.004,z-.010),V3(x,-.585,z-d)])
    L=loft(R,'body',flip=lambda q:q*[1,1,1]+V3(0,0,-.12) if q[2]>2.3 else q-V3(0,0,.05),crease=.5); return L
def pipes():
    L=[]; x,y,z,w,h=skin.PIPE; n=8; ax=V3(0,0,-1)
    def ring(k,dz): return [V3(x+w*k*np.sign(c)*abs(c)**.55,y+h*k*np.sign(s)*abs(s)**.55,z+dz) for c,s in((math.cos(2*math.pi*(j+.5)/n),math.sin(2*math.pi*(j+.5)/n)) for j in range(n))]
    c=lambda q:V3(x,y,q[2]); a,b,d,e=ring(.9,.22),ring(1,0),ring(.80,0),ring(.78,.07); L+=loft([a,b],'steel',closed=True,flip=c); [add(L,[b[j],b[(j+1)%n],d[(j+1)%n],d[j]],[ax]*4,[SW('chrome')]*4,0) for j in range(n)]
    L+=loft([d,e],'dark',f=1,closed=True,flip=lambda q:q+(q-c(q))); L+=fan(e,ax,'dark',1); return L
def guard(B):
    x=skin.GUARD_X; P=[V3(x,y,frame_at(B,TAIL,(x,y),back)[0][2]-d) for y,d in((-.225,.030),(-.262,.058),(-.345,.054),(-.405,.042),(-.436,.010))]; return tube(P,.0135,6,'chrome',ends=False,flat=(1,1.1))
def plate(B):
    x,y0,y1=skin.PLATE; z=[frame_at(B,TAIL,(.02,y),back)[0][2] for y in(y0,y1)]; k=min(z)-.012; lean=(z[1]-z[0])*.5; P=[V3(-x,y0,k+max(0,-lean)),V3(x,y0,k+max(0,-lean)),V3(x,y1,k),V3(-x,y1,k)]; a,b,d,e=skin.PLATE_AT; n=unit(np.cross(P[1]-P[0],P[3]-P[0])); n=n if n[2]<0 else -n; L=[]
    add(L,P,[n]*4,[px(a,e),px(d,e),px(d,b),px(a,b)],0)
    for i in range(4): q=[P[i],P[(i+1)%4],P[(i+1)%4]+V3(0,0,.02),P[i]+V3(0,0,.02)]; w=unit((q[0]+q[1])/2-sum(P)/4); add(L,q,[w]*4,[SW('steel')]*4,1)
    return L
def filler(B):
    """the filler cap, on the car's left only (this half mirrored)"""
    x,z=skin.FILLER; p,n=frame_at(B,ABOVE,(x,z),lambda t:normal(t)[1]>.2); a=unit(np.cross(n,V3(0,0,1))); b=np.cross(n,a); k=16; ring=lambda r,h:[p+n*h+a*r*math.cos(2*math.pi*j/k)+b*r*math.sin(2*math.pi*j/k) for j in range(k)]
    u=lambda q:(lambda d:px(skin.CAP[0]+d@a/.070*skin.CAP[2],skin.CAP[1]-d@b/.070*skin.CAP[2]))(q-p); R=[ring(.070,-.006),ring(.064,.008),ring(.046,.010),ring(.040,.004)]; L=loft(R,'chrome',closed=True,flip=lambda q:p-n*.1,crease=.6)
    e=ring(.040,.004); L+=[T([e[0],e[i],e[i+1]],[n]*3,[u(e[0]),u(e[i]),u(e[i+1])],0) for i in range(1,k-1)]
    for t in L: t.U=[u(q) for q in t.P]
    return L
def wipers(B):
    L=[]; g=lambda t:normal(t)[1]>.2
    G=[T(t.P,t.N,t.U,0) for t in B if t.f==2 and min(p[2] for p in t.P)>.3 and normal(t)[2]>.3]; G+=mirrored(G)
    for foot,tip in skin.WIPERS:
        P=[]; 
        for k in(0,.12,.55,1): q=np.array(foot)*(1-k)+np.array(tip)*k; p,n=frame_at(G,TAIL,q,lambda t:True); P.append(p+n*(.022 if 0<k<1 else .010))
        L+=tube(P,[.0075,.006,.0055,.004],4,'black',up=V3(0,1,0))
    for t in L: t.f=1
    return L
def popup(B):
    """a lamp cover: the skin inside its line turned up about its rear edge, walls down to the line, a dark face set back under it with two round lamps"""
    near=[t for t in B if nose(t) and t.f==0]; lid=D.inset([T(t.P,t.N,t.U,t.f) for t in near],cut('lamp cover',skin.LID,0.,ABOVE,DOWN,lambda t:True),only=True); out=[]
    P={k3(p):p for t in lid for p in t.P}; zr,zf=min(p[2] for p in P.values()),max(p[2] for p in P.values()); hinge=[p for p in P.values() if p[2]<zr+.004]; a=min(hinge,key=lambda p:p[0]); b=max(hinge,key=lambda p:p[0]); a=(a+b)/2; ax=V3(1,0,0); th=-math.asin(skin.LID_RISE/(zf-zr)); turn=lambda v:v*math.cos(th)+np.cross(ax,v)*math.sin(th)+ax*(ax@v)*(1-math.cos(th)); up_=lambda p:a+turn(p-a)+V3(0,skin.LID_CLEAR,0); Q=np.array([up_(p) for p in P.values()]); g,*_=np.linalg.lstsq(np.c_[Q[:,0],Q[:,2],np.ones(len(Q))],Q[:,1],rcond=None); even=lambda q:g@[q[0],q[2],1]; w_=lambda p:.85*min(1,(p[2]-zr)/.05); lift=lambda p:(lambda q:V3(q[0],q[1]*(1-w_(p))+even(q)*w_(p),q[2]))(up_(p)); top_n=unit(V3(-g[0],1,-g[1])); rot=lambda n:unit(top_n+turn(n)*.15)
    E=collections.Counter(frozenset((k3(t.P[i]),k3(t.P[(i+1)%3]))) for t in lid for i in range(3)); mid=sum(P.values())/len(P)
    for t in lid: out.append(T([lift(p) for p in t.P],[rot(n) for n in t.N],[SW('body')]*3,0))
    walls=[]
    for e,c in E.items():
        if c!=1 or len(e)!=2: continue
        p,q=[P[k] for k in e]; n=np.cross(q-p,V3(0,1,0)); n=unit(n if n@((p+q)/2-mid)>0 else -n); low=lambda v:v-V3(0,.015,0)
        if n[2]>.75: add(out,[lift(p),lift(q),lift(q)-V3(0,.012,0),lift(p)-V3(0,.012,0)],[n]*4,[SW('body')]*4,0); add(out,[lift(p)-V3(0,.012,0),lift(q)-V3(0,.012,0),lift(q)-V3(0,.036,.05),lift(p)-V3(0,.036,.05)],[V3(0,-1,0)]*4,[SW('black')]*4,1)   # the front: only its lip, and the lip's underside
        else: walls.append((p,q)); add(out,[low(p),low(q),lift(q),lift(p)],[n]*4,[SW('body')]*4,0)
    x0,x1=min(p[0] for p in P.values()),max(p[0] for p in P.values()); zz=zf-.034; f=lambda x,y,d=0:V3(x,y,zz+d)
    ylo=lambda x:hit(near,ABOVE,(np.clip(x,x0+.002,x1-.002)*1e3,(zz-.004)*1e3),lambda t:True)[1]-.03; top=[even((x,0,zz))-.011 for x in(x0,x1)]
    ys=[ylo(x0),ylo(x1)]; n=V3(0,0,1); xs=(x0+.003,x1-.003); cy=(sum(ys)/2+.03+sum(top)/2)/2+.004; r=skin.HEAD_R; g=(x1-x0)/2-r*2; cx=[(x0+x1)/2+k*(r+.006) for k in(-1,1)]
    face=Polygon([(xs[0],ys[0]),(xs[1],ys[1]),(xs[1],top[1]),(xs[0],top[0])]); rings=[Polygon(circle(c,cy,r,14)) for c in cx]
    for h in rings: face=face.difference(h)
    for g_ in getattr(face,'geoms',[face]):
        for t in shapely.constrained_delaunay_triangles(g_).geoms: v=list(t.exterior.coords)[:3]; out.append(T([f(*q) for q in v],[n]*3,[SW('black')]*3,1))
    X,Y,Q=skin.HEAD; u=lambda c,q:px(X+(q[0]-c)/r*Q,Y-(q[1]-cy)/r*Q)
    for c in cx:                                   # chrome ring standing out, the glass domed inside it
        o,i,j=[circle(c,cy,r*k,14) for k in(1,.90,.52)]; R=[[f(*q,d) for q in o] for d in(-.0,.016)]+[[f(*q,.017) for q in i]]
        out+=loft(R,'chrome',closed=True,flip=lambda q,c=c:V3(c,cy,zz-.03),crease=.4)
        dome=[[f(*q,.010) for q in i],[f(*q,.022) for q in j]]; m0=f(c,cy,.027)
        for k in range(14): l=(k+1)%14; w=lambda q:unit(V3((q[0]-c)*4,(q[1]-cy)*4,1)); a_,b_,c_,d_=dome[0][k],dome[0][l],dome[1][l],dome[1][k]; add(out,[a_,b_,c_,d_],[w(q) for q in(a_,b_,c_,d_)],[u(c,q) for q in(a_,b_,c_,d_)],0); add(out,[d_,c_,m0],[w(d_),w(c_),n],[u(c,q) for q in(d_,c_,m0)],0)
    print('  pop-up lamp      %d'%len(out)); return out,f(sum(cx)/2,cy,.03)
def build(source,trace=None):
    M=m.parse_fce(D.entries(source)['car.fce']); cx=M.parts[0].origin[0]; c=V3(cx,0,0); part=lambda i:[T(P,N,U,f&15) for P,N,U,pg,f in D.tris(M,M.parts[i])]
    assert len(M.parts)==6 and M.parts[0].triangles==548,'not the game\'s own Daytona'
    A=[T([p-c for p in t.P],t.N,t.U,t.f) for t in part(0)]; card=[t for t in A if t.f==1 and min(p[0] for p in t.P)<-.5<.5<max(p[0] for p in t.P)]; ids=set(map(id,card))
    # the right half; its parts made anew left out: wing, chin, mirror
    H=[t for t in A if id(t) not in ids and min(p[0] for p in t.P)>-.003 and max(p[0] for p in t.P)>.003]; gone=lambda t:t.f&4 or max(p[1] for p in t.P)>.62 or (min(p[1] for p in t.P)>.09 and max(p[0] for p in t.P)>.93)
    B=[t for t in H if not gone(t)]; foot=[t for t in B if min(p[1] for p in t.P)<-.05 and all(.70<p[0]<.83 and -2.43<p[2]<-2.08 for p in t.P) and max(p[1] for p in t.P)<.11 and normal(t) is not None and any(.735<p[0]<.765 and p[1]<-.05 for p in t.P)]; ids=set(map(id,foot)); B=[t for t in B if id(t) not in ids]
    V={}                                           # the pit the wing's foot stood in, closed
    for t in B:
        for p,n,u in zip(t.P,t.N,t.U):
            if uvpx(u)[0]<290: V.setdefault(min(range(4),key=lambda i:np.linalg.norm(p-PIT[i])),(p,n,u)) if min(np.linalg.norm(p-q) for q in PIT)<.004 else None
    assert len(V)==4 and foot; B+=[T(MIRROR_HOLE,[V3(.8,.6,0)]*3,[SW('body')]*3,0)]        # and the hole under the game's mirror
    B+=[T([V[i][0] for i in t],[V3(.3,.95,0)]*3,[V[i][2] for i in t],0) for t in((0,1,2),(0,2,3))]
    for t in B:
        for p in t.P:
            if abs(p[0])<.004: p[0]=0.
    B=[t for t in B if len({k3(p) for p in t.P})==3]; D.merge_normals(B)
    for t in B:
        for p,n in zip(t.P,t.N):
            if p[0]==0: n[0]=0; n/=np.linalg.norm(n)
    old=trimesh.Trimesh(np.array([p for t in B for p in t.P]),np.arange(3*len(B)).reshape(-1,3),process=False); near=lambda q:trimesh.proximity.closest_point(old,q)
    for k in range(PASSES): D.SPLIT_EPS=SPLIT[k]; B=D.refine(B,k,near); print('  pass',k,len(B))
    base=B; lamp,mid=popup(base); X=trim(base); n0=len(X)
    parts=dict(bumper=bumper(base),scoop=scoop(base),spear=spear(base),pin=pin(base),mirror=mirror(base),handle=handle(base),wing=wing(),chin=chin(),pipe=pipes(),guard=guard(base)); print('  half: trim %d, '%n0+', '.join('%s %d'%(k,len(v)) for k,v in parts.items()))
    for v in parts.values(): X+=v
    for J in insets(base):
        soft=J.name in('hood hollow','door scallop'); B0=B; B=D.inset(B,J)
        if soft:                                   # where the hollow has run out, the skin's own shading: no crease
            K={k3(p):n for t in B0 for p,n in zip(t.P,t.N) if t.f==0}; mine=set(map(id,B0))
            for t in B:
                if id(t) in mine or t.f: continue
                for i,p in enumerate(t.P):
                    q=(ABOVE if J.push[1] else SIDE)(p); d=J.d(q)
                    if d<1e-4 and normal(t)@t.N[i]>.7: n=frame_at(base,ABOVE if J.push[1] else SIDE,(q[0]/1e3,q[1]/1e3),J.pick); t.N[i]=np.array(n[1]) if n else t.N[i]
    B=thin(B); flat=[SW(n) for n in('dark','black')]
    for t in B:
        if t.f==0 and (any(all(np.allclose(u,s) for u in t.U) for s in flat) or any(all(r[0]-1<=q[0]<=r[2]+1 and r[1]-1<=q[1]<=r[3]+1 for q in(uvpx(u) for u in t.U)) for r in(skin.NET,skin.LOUVRE))): t.f=1
    left=mirrored(B+X); a,b,d,e=skin.TEXT_AT
    for t in left:                                 # the lettering reads forward on both sides
        q=[uvpx(u) for u in t.U]
        if all(a-1<=v[0]<=d+1 and b-1<=v[1]<=e+1 for v in q): t.U=[px(a+d-v[0],v[1]) for v in q]
    for t in card:
        for p in t.P: p[0]=np.sign(p[0])*min(abs(p[0]),skin.CARD[0]); p[2]=np.clip(p[2],*skin.CARD[1:])
    F=mirrored(filler(base)); one=plate(base)+wipers(base); body=B+X+left+F+one; D.orient(body,-1); body+=card; mids=[V3(-mid[0],*mid[1:]),mid]; lamps=lamp+mirrored(lamp); D.orient(lamps,-1)
    for L in(body,lamps):
        for t in L: t.P=[p+c for p in t.P]
    W=[]
    for i in range(1,5):
        Q=np.concatenate([t.P for t in part(i)]); lo,hi=Q.min(0),Q.max(0); o=(lo+hi)/2; w=I.wheel((hi[2]-lo[2])/2,(hi[0]-lo[0])/2,1 if o[0]>0 else -1,skin.DISH[0] if i<3 else skin.DISH[1])
        for t in w: t.P=[v+[o[0],M.parts[i].origin[1],M.parts[i].origin[2]] for v in t.P]
        D.orient(w,-1); W.append(w)
    print('  body %d (skin %d a side), wheels %s'%(len(body),len(B),[len(w) for w in W])); return M,body,W,(lamps,[p+c for p in mids])
def levels(M):
    """the parts the game's own cars have: near 0-4, medium body and wheels 5-9 (the game's near ones), small 10 (the same, in one), tiny 11, raised lamps 12"""
    P=M.parts; near=P[:5]; tiny=P[5]; new=list(near); q=lambda name,p:m.Part(len(new),name,p.origin,p.first_vertex,p.vertices,p.first_triangle,p.triangles,'medium')
    for t in range(len(M.triangles)): M.triangles[t]=(*M.triangles[t][:4],M.triangles[t][4]&15,*M.triangles[t][5:])
    for n,p in zip(('medium body','medium l front wheel','medium r front wheel','medium l rear wheel','medium r rear wheel'),near): new.append(q(n,p))
    fv,ft=len(M.vertices),len(M.triangles); o=near[0].origin
    for p in near:
        k=len(M.vertices)-fv; M.vertices+=[tuple(np.array(v)+p.origin-o) for v in M.vertices[p.first_vertex:p.first_vertex+p.vertices]]; M.normals+=M.normals[p.first_vertex:p.first_vertex+p.vertices]
        M.triangles+=[(t[0],*[x+k for x in t[1:4]],*t[4:]) for t in M.triangles[p.first_triangle:p.first_triangle+p.triangles]]
    new.append(m.Part(10,'small body',o,fv,len(M.vertices)-fv,ft,len(M.triangles)-ft,'small')); new.append(q('tiny body',tiny)); new.append(m.Part(12,'high headlights',(0.,0.,0.),0,0,0,0,'high')); M.parts[:]=new
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--band',choices=skin.BANDS,default='white',help="the tail's band and the wing"); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=D.entries(a.source)['car00.tga']; M,B,W,H=build(a.source); where=skin.places(M,D.tris); levels(M); fce=D.pack(M,B,W,a.source,H); fce+=bytes(max(0,struct.unpack_from('<I',fce,4)[0]*0x84+0x1f04-len(fce))); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,where,a.band); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small); x,y,z,w,h=skin.PIPE; o=M.parts[0].origin[0]
    (out/'exhausts.json').write_text(json.dumps(dict(exhausts=[dict(x=round(x*s+o,4),y=y,z=round(z-.015,4),radius=.035) for s in(-1,1)]),indent=2)+'\n')
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        for name in('exhausts.json','car00-hd.png'): (car/name).write_bytes((out/name).read_bytes())
        print('installed in %s'%car)
if __name__=='__main__': main()
