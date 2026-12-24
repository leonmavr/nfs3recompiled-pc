#!/usr/bin/env python3
"""The Viper GTS-R Concept (dvgr) in detail: its own model with its hood's louvres and duct, grilles, lamps, side
exhausts and bumper outlets cut in, a new wing, mirrors and wheels, and its texture at 2048.

    python3 tools/detail_dvgr.py FROM OUT [--parts FOLDER] [--badge emblem.png] [--install]

FROM is a folder with the car's own car.viv and exhausts.json; OUT gets car.fce, car00.tga (256), car00-hd.png (2048,
what NFS_CAR_SKINS draws) and exhausts.json.  --parts is the unpacked 1996 GTS (lens pictures, plate); without
it plain ones are drawn.  tools/detail_corv.py has the tools (smoothing, cutting), detail_diab.py those that work in
metres, detail_dcdy.py the lofts; detail_dvgr_skin.py draws the texture and has the outlines.
TECHNICAL.md, "The Viper GTS-R in detail".
"""
import argparse, collections, json, math, struct, sys
from pathlib import Path
import numpy as np
import shapely
import trimesh
from scipy.spatial import cKDTree
from shapely.geometry import Polygon
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_diab as I
import detail_dcdy as Y
import detail_dvgr_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, unit, k3
from detail_diab import cut, normal, hit, thin, circle, px, uvpx, V3, TAIL, SIDE, ABOVE, IN_T, IN_F, DOWN
from detail_dcdy import add, loft, fan, tube, mirrored, frame_at, picture

CAR='dvgr'; I.skin=D.skin=Y.skin=skin; SW=lambda n:px(*skin.SWATCH[n])
D.MERGE_DEG=52; SPLIT=(.0135,.0150); D.SHADE_DEG=32; D.SHADE_LEN=.75; D.CORNER_DEG=52; D.LINE_EPS=.0070
D.BULGE=.018; D.LINE_BULGE=.030; D.LIMIT=.026; PASSES=1
TYRE_SEG=15; DISH=(.050,.075); CABIN=((429,492),(221,268),(204,240))      # the cabin's swatches in the car's own picture
OUT=V3(-1,0,0); CABIN_SHARE=.10; SHELF=.030            # the dark plate under the glass, metres lower, clear of the smoothed skin
I.THIN=(.0024,1.8,16.,9.)
# ---- which triangles a cut may take
front=lambda t:min(p[2] for p in t.P)>1.6 and normal(t)[2]>.15
nose=lambda t:min(p[2] for p in t.P)>1.95 and normal(t)[1]>.05 and normal(t)[2]>.05 and max(p[0] for p in t.P)<.6
back=lambda t:max(p[2] for p in t.P)<-1.9 and normal(t)[2]<-.45
hood=lambda t:min(p[2] for p in t.P)>.2 and normal(t)[1]>.55
flank=lambda t:abs(normal(t)[0])>.55 and min(p[0] for p in t.P)>.6
above=lambda t:normal(t)[1]>.35

def insets(B):
    dark,black=(lambda p:SW('dark')),(lambda p:SW('black'))
    yield cut('headlamp',skin.LAMP,skin.LAMP_DEPTH,TAIL,IN_F,front,uv=black,wall=SW('black'))
    for o in skin.OUTER+skin.INNER:                # deep under its front edge, out to nothing at the rear
        (xa,za),(xb,zb),_,(_,zc)=o; yield cut('louvre',o,lambda p,xa=xa,xb=xb,za=za,zb=zb,zc=zc:skin.LOUVRE_DEPTH*max(0,min(1,1-((za+(zb-za)*(p[0]/1e3-xa)/(xb-xa))-p[1]/1e3)/(za-zc))),ABOVE,DOWN,hood,wall=SW('dark'))
    a,b=skin.NACA_Z; yield cut('hood duct',skin.NACA,lambda p:skin.NACA_DEPTH*max(0,min(1,1-(p[1]/1e3-a)/(b-a)))**.8,ABOVE,DOWN,hood,wall=SW('shade'))
    x0,z0,x1,z1=I.bounds(skin.COWL); yield cut('cowl intake',skin.COWL,skin.COWL_DEPTH,ABOVE,DOWN,hood,uv=lambda p:net(p[0]/1e3-.40,p[1]/1e3-1.0),wall=SW('shade'))
    for n,o in(('outlet',skin.OUTLET),('outlet, middle',skin.OUTLET_MID)): yield cut(n,o,skin.OUTLET_DEPTH,TAIL,IN_T,back,uv=lambda p:net(p[0]/1e3*.6,p[1]/1e3),wall=SW('shade'))
    # the tail's lamps: raised glass in the car's own deep recess
    for n,o,r in(('tail lamp',skin.TAIL_LAMP,skin.LENS),('low lamps',skin.TAIL_LOW,skin.LOW)):
        x0,y0,x1,y1=I.bounds(o); yield cut(n,o,-.010,TAIL,IN_T,back,uv=picture(r,x0,y0,x1,y1),wall=SW('red' if r is skin.LENS else 'steel'))
    z,y,a,b=skin.PIPE; yield cut('exhaust opening',[(z+a*math.cos(t)/1,y+b*math.sin(t)) for t in np.linspace(0,2*math.pi,12,endpoint=False)],.055,SIDE,OUT,flank,uv=dark,wall=SW('dark'))
    z0,y0,z1,y1=skin.MARK; yield cut('marker',skin.box(*skin.MARK,.008),-.006,SIDE,OUT,flank,uv=picture(skin.AMBER,z0,y0,z1,y1),wall=SW('black'))
def net(x,y):
    """the grille's picture at a point of a plane, metres"""
    a,b,d,e=skin.NET; x0,y0,x1,y1=skin.NET_AT; k=(d-a)/(x1-x0); w,h=x1-x0,y1-y0; return px(a+k*(abs(x)-x0),e-k*(y-y0))
def lamp3d(c,ax,r,pic,rim='chrome',deep=.035,n=12,dome=.012):
    """a round lamp: its can, a bright ring, a domed glass"""
    c=np.array(c); u=unit(np.cross(V3(0,1,0),ax)); v=np.cross(ax,u); X,Y0,R=pic; ring=lambda k,d:[c+ax*d+(u*math.cos(2*math.pi*j/n)+v*math.sin(2*math.pi*j/n))*r*k for j in range(n)]
    L=loft([ring(1,-deep),ring(1,0)],'black',closed=True,flip=lambda q:c+ax*((q-c)@ax)) if deep else []; L+=loft([ring(1,0),ring(.86,.001)],rim,closed=True,flip=lambda q:c-ax*.2); uv=lambda q:px(X-(q-c)@u/(r*.88)*R*.95,Y0-(q-c)@v/(r*.88)*R*.95)
    o,top=ring(.86,.001),c+ax*dome; w=lambda q:unit(ax*r*2.2+(q-c)-ax*((q-c)@ax))
    for j in range(n):
        k=(j+1)%n; q=[o[j],o[k],top]; add(L,q,[w(p) for p in q],[uv(p) for p in q],0)
    return L
def headlamps(B):
    L=[]
    for x,y,r,name,behind in skin.BEAMS:
        p,n=frame_at(B,TAIL,(x,y),front); ax=unit(n*.30+V3(0,0,1)*.70); L+=lamp3d(p-V3(0,0,1)*behind*.62,ax,r,getattr(skin,name),'chrome',n=12) if name!='TURN' else lamp3d(p-V3(0,0,1)*behind*.62,ax,r,skin.TURN,'steel',.02,8)
    return L
def loop(B,pick):
    """an open edge of the skin as a ring of points"""
    E=collections.Counter(); pos={}
    for t in B:
        for i in range(3): a,b=k3(t.P[i]),k3(t.P[(i+1)%3]); E[frozenset((a,b))]+=1; pos[a]=t.P[i]
    nx=collections.defaultdict(list)
    for e,c in E.items():
        if c==1 and all(pick(k) for k in e): a,b=tuple(e); nx[a].append(b); nx[b].append(a)
    s=next(iter(nx)); r=[s]; prev=None
    while True:
        q=[k for k in nx[r[-1]] if k!=prev]; prev=r[-1]
        if not q or q[0]==s: break
        r.append(q[0]); assert len(r)<200
    return [np.array(pos[k]) for k in r]
def foglamp(B):
    R=loop(B,lambda k:k[0]>.60 and k[2]>1.74 and -.385<k[1]<-.16); c=sum(R)/len(R); q=np.array(R)-c; ax=np.linalg.svd(q)[2][2]; ax=ax if ax[2]>0 else -ax; inn=-unit(ax*.6+V3(0,0,1)*.4); s=lambda k,d:[c+(p-c)*k+inn*d for p in R]
    rows=[R,s(.92,.022),s(.84,.085)]; far=lambda p:p+(p-c)*3-inn*((p-c)@inn)*3; L=loft(rows[:2],'body',closed=True,flip=far)+loft(rows[1:],'dark',f=1,closed=True,flip=far); e=rows[-1]; o=c+inn*.085; L+=[T([o,e[j],e[(j+1)%len(e)]],[-inn]*3,[SW('dark')]*3,1) for j in range(len(e))]
    x,y,r=skin.FOG; f=c+(V3(x,y,0)-c)*[1,1,0]+inn*.046; print('  fog lamp ring    %d'%len(R)); return L+lamp3d(f,-inn,r,skin.FOGP,'steel',.035,12,.014)
def pipes(B):
    z,y,a,b=skin.PIPE; x=hit(B,SIDE,(z*1e3,y*1e3),flank)[0]; L=[]; ax=V3(1,0,0); n=8
    for dz in(-a*.47,a*.47):
        ring=lambda k,d:[V3(x+d,y+b*.74*k*math.sin(2*math.pi*j/n),z+dz+a*.42*k*math.cos(2*math.pi*j/n)) for j in range(n)]; c=lambda q:V3(q[0],y,z+dz)
        L+=loft([ring(1,-.05),ring(1,.016)],'chrome',closed=True,flip=c); L+=loft([ring(1,.016),ring(.84,.016)],'chrome',closed=True,flip=lambda q:q-ax); L+=loft([ring(.84,.016),ring(.80,-.035)],'dark',f=1,closed=True,flip=lambda q:q+(q-c(q))); L+=fan(ring(.80,-.035),ax,'deep',1)
    return L,x
def mirror(B):
    """a teardrop on a stalk, its glass to the rear"""
    c=V3(*skin.MIRROR); n=8; R=[]
    for dz,k,dx in((-.034,1.,0),(.000,.99,0),(.040,.78,-.005),(.074,.22,-.014)): R.append([c+V3(.080*k*math.cos(2*math.pi*j/n)+dx+dz*-.10,.047*k*math.sin(2*math.pi*j/n)*(1-.12*math.cos(2*math.pi*j/n)),dz) for j in range(n)])
    L=loft(R,'body',closed=True,crease=-1,flip=lambda q:V3(c[0]-(q[2]-c[2])*.2,c[1],min(q[2],c[2]+.045)-.012)); w=V3(0,0,-1); e=R[0]; m_=sum(e)/n; g=[m_+(p-m_)*.88+V3(0,0,.004) for p in e]; L+=loft([e,g],'black',closed=True,flip=lambda q:q+V3(0,0,1)); L+=fan(g,w,'glass')
    L+=tube([V3(.772,.224,.150),V3(.800,.262,.132),V3(.828,.292,.118)],[.020,.014,.012],6,'body',ends=False,flat=(1.5,.8),up=V3(0,0,1)); return L
WING=((0,-2.338,-2.075,.519),(.33,-2.345,-2.075,.519),(.52,-2.310,-2.045,.516),(.622,-2.262,-2.000,.510))       # x, rear edge, front edge, top
FOIL=((0,.35),(.03,.72),(.16,1.),(.45,.90),(1,.50),(1,.36),(.50,.12),(.10,.02))                                     # front to rear, bottom 0 to top 1
def wing():
    H=.030; R=[]
    for x,zr,zf,top in WING: R.append([V3(x,top-H*(1-v)+.016*(u-.5),zf+(zr-zf)*u) for u,v in FOIL])
    w=SW('white'); b=SW('body'); L=[]
    # the bar, the stripes in the paint's place: cut at their edges
    xs=[0,skin.STRIPE_IN,.445,.52,.622]; rows=[]
    for x in xs: rows.append([V3(x,*[np.interp(x,[q[0][0] for q in R],[q[j][k] for q in R]) for k in(1,2)]) for j in range(len(FOIL))])
    L+=loft(rows,lambda i,j:b,closed=True,crease=.2); k=len(FOIL)
    for t in L:
        c=sum(t.P)/3
        if skin.STRIPE_IN<c[0]<.445: t.U=[w]*3
    # each end turns down into its leg: a thin raked fin to the deck
    sec=((0,0),(.08,.8),(.35,1),(.75,.6),(1,0),(.75,-.6),(.35,-1),(.08,-.8)); P=((.622,.506,-2.000,-2.262),(.640,.488,-1.990,-2.255),(.655,.420,-1.945,-2.222),(.700,.228,-1.780,-2.090)); F=[]
    for x,y,zf,zr in P: F.append([V3(x+s*.009,y,zf+(zr-zf)*u) for u,s in sec])
    L+=loft(F,'body',closed=True,crease=.2); L+=fan(rows[-1],V3(1,0,0),'body'); L+=fan([p+V3(0,.004,0) for p in F[0]],V3(0,1,0),'body'); return L
def emblem(B,path):
    """the nose's badge, one flat piece on the skin: a black shield with chrome sides, its silver standing up from it"""
    shield,silver,(W,H)=skin.emblem_shapes(path); w=skin.EMBLEM_WIDTH; k=w/W; y=skin.EMBLEM_Y; f=lambda yy:hit(B,TAIL,(1.,yy*1e3),nose); p=f(y); up=unit((f(y+.030)-f(y-.030))*[0,1,1]); n=np.cross(V3(1,0,0),up); n=unit(n*np.sign(n[2])); side=max((hit(B,TAIL,(w*.45*1e3,(y+d)*1e3),nose)-p)@n for d in(-.02,.02)); a,b,d,e=skin.EMBLEM; L=[]
    at=lambda q,h:p+V3(1,0,0)*(W/2-q[0])*k+up*(H/2-q[1])*k+n*(max(side,0)+h); uv=lambda q:px(a+(d-a)*q[0]/W,b+(e-b)*q[1]/H)
    for g,lo,hi,col in((shield,-.008,skin.EMBLEM_RAISED[0],'chrome'),(silver,skin.EMBLEM_RAISED[0]-.0002,skin.EMBLEM_RAISED[1],'steel')):
        for q in getattr(g,'geoms',[g]):
            for c in shapely.constrained_delaunay_triangles(q).geoms: v=list(c.exterior.coords)[:3]; L.append(T([at(x,hi) for x in v],[n]*3,[uv(x) for x in v],1 if g is shield else 0))
            for ring in(q.exterior,*q.interiors):
                c=list(ring.coords)
                for x,z in zip(c,c[1:]):
                    m_=(np.array(x)+z)/2; o=np.array([z[1]-x[1],x[0]-z[0]]); o=o/max(np.linalg.norm(o),1e-9); o=o if not q.contains(shapely.Point(m_+o*.5)) else -o; add(L,[at(x,lo),at(z,lo),at(z,hi),at(x,hi)],[unit(V3(-o[0],0,0)-up*o[1])]*4,[SW(col)]*4,0)
    print('  emblem           %d'%len(L)); return L
def filler(B):
    x,z=skin.FILLER; q=[hit(B,ABOVE,((x+.05*c)*1e3,(z+.05*s_)*1e3),above) for c,s_ in((1,0),(0,1),(-1,0),(0,-1))]; n=unit(np.cross(q[0]-q[2],q[1]-q[3])); n*=np.sign(n[1]); p=sum(q)/4; p+=n*max(0,(hit(B,ABOVE,(x*1e3,z*1e3),above)-p)@n); a=unit(np.cross(n,V3(0,0,1))); b=np.cross(n,a); k=11; ring=lambda r,h:[p+n*h+a*r*math.cos(2*math.pi*j/k)+b*r*math.sin(2*math.pi*j/k) for j in range(k)]; r=.052
    X,Y0,Q=skin.CAP; u=lambda q:px(X+(q-p)@a/r*Q,Y0-(q-p)@b/r*Q); R=[ring(r,-.005),ring(r*.95,.007),ring(r*.68,.008),ring(r*.63,.003)]; L=loft(R,'chrome',closed=True,flip=lambda q:p-n*.1,crease=.6); L+=fan(R[-1],n,'chrome')
    for t in L: t.U=[u(q) for q in t.P]
    return L
def plate():
    x,y0,y1=skin.PLATE; z=-2.094; P=[V3(-x,y0,z),V3(x,y0,z),V3(x,y1,z),V3(-x,y1,z)]; a,b,d,e=skin.PLATE_AT; n=V3(0,0,-1); L=[]; add(L,P,[n]*4,[px(a,e),px(d,e),px(d,b),px(a,b)],0)
    for i in range(4): q=[P[i],P[(i+1)%4],P[(i+1)%4]+V3(0,0,.012),P[i]+V3(0,0,.012)]; add(L,q,[unit((q[0]+q[1])/2-sum(P)/4)]*4,[SW('steel')]*4,1)
    return L
def wheel(R0,half,side,dish):
    """Local: x along the axle, out; y up, z ahead.  R0: the old tyre's radius."""
    R=R0; L=[]; cx,cy,wr=skin.WHEEL; rim=R*.775; M=rim/wr; q=lambda z,y:px(cx+z*side/M,cy-y/M); black=SW('rubber'); lip=rim*1.012; seg=TYRE_SEG
    def ring(p,o,na,nb,U,seg=TYRE_SEG,f=1):
        for i in range(seg):
            c=[]
            for (x,r),n,j in((p,na,i),(o,nb,i),(o,nb,i+1),(p,na,i+1)): a=2*math.pi*j/seg; s_,c_=math.sin(a),math.cos(a); c.append((np.array([x,r*s_,r*c_]),unit(np.array([n[0],n[1]*s_,n[1]*c_])),U(r*c_,r*s_) if callable(U) else U))
            if p[1]>1e-6: L.append(T(*zip(c[0],c[1],c[3]),f))
            if o[1]>1e-6: L.append(T(*zip(c[1],c[2],c[3]),f))
    ring((-half,R*.55),(-half,R-.02),(-1,0),(-1,.1),black); ring((-half,R-.02),(half-.016,R),(-.1,1),(.35,1),black); tx0,ty0,tx1,ty1=skin.TREAD
    for i in range(seg):
        for t in L[-2*seg+2*i:len(L)-2*seg+2*i+2]: a=[(math.atan2(p[1],p[2])-2*math.pi*i/seg+.5)%(2*math.pi)-.5 for p in t.P]; t.U=[px(tx0+(tx1-tx0)*(.05+.22*g/(2*math.pi/seg)+.22*(i%4)),ty0+(ty1-ty0)*(p[0]+half)/(2*half-.016)) for g,p in zip(a,t.P)]
    A=skin.WALL; wall=lambda z,y:(lambda r,a:px(A[0]+(A[2]-A[0])*(.02+.96*abs((a/(2*math.pi)*4)%2-1)),A[1]+(A[3]-A[1])*min(1,max(0,(R-r)/(R-lip)))))(math.hypot(z,y),math.atan2(y,z))
    ring((half-.016,R),(half-.001,lip),(.55,.85),(1,-.05),wall); ring((half-.001,lip),(half-.008,rim*.970),(1,0),(.7,-.7),q)
    face=rim*.950; deep=half-dish; ring((half-.008,rim*.970),(deep+.012,face),(.2,-1),(.35,-.9),lambda z,y:q(z*(1 if math.hypot(z,y)>rim*.94 else 1.02),y*(1 if math.hypot(z,y)>rim*.94 else 1.02)))
    cone=lambda z,y:deep+.012-.026*max(0,1-math.hypot(z,y)/face)**1.2; n_=lambda z,y:unit(np.array([1,-.10*y/face,-.10*z/face]))
    holes=[[(x*rim,y*rim) for x,y in h] for h in skin.spokes()]; circ=[(face*math.cos(2*math.pi*i/seg),face*math.sin(2*math.pi*i/seg)) for i in range(seg)]; hub=circle(0,0,rim*.33,10)
    solid=Polygon(circ,holes)
    for g in(solid.difference(Polygon(hub)),Polygon(hub)):
        for c in shapely.constrained_delaunay_triangles(g).geoms: L.append(T(*zip(*[(np.array([cone(z,y),y,z]),n_(z,y),q(z,y)) for z,y in list(c.exterior.coords)[:3]]),1))
    for h in holes:
        c0=np.mean(h,0); k=len(h)
        for i in range(k):
            a,b=h[i],h[(i+1)%k]; n=[np.array([.25,*(c0-v)[::-1]/np.linalg.norm(c0-v)]) for v in(a,b)]; o,i_=[lambda v,s=s:q(*(c0+(np.array(v)-c0)*s)) for s in(1.05,.93)]
            w=[(np.array([cone(*a),a[1],a[0]]),n[0],o(a)),(np.array([cone(*b),b[1],b[0]]),n[1],o(b)),(np.array([cone(*b)-.024,b[1],b[0]]),n[1],i_(b)),(np.array([cone(*a)-.024,a[1],a[0]]),n[0],i_(a))]; L.append(T(*zip(w[0],w[1],w[2]),1)); L.append(T(*zip(w[0],w[2],w[3]),1))
    bx,by,br=skin.BRAKE; ring((deep-.055,0),(deep-.055,rim*.92),(1,0),(1,0),lambda z,y:px(bx+z/(rim*.92)*br,by-y/(rim*.92)*br),seg=10)
    for t in L:
        for a in(t.P,t.N):
            for v in a: v[0]*=side
    return L
def sort(M):
    """the car's right half in groups: the skin, the cabin behind the glass, and what is made anew (left out)"""
    A=[T(P,N,U,f&15) for P,N,U,pg,f in D.tris(M,M.parts[0])]; H=[t for t in A if max(p[0] for p in t.P)>.003 and len({k3(p) for p in t.P})==3]; skin_,cabin,shelf=[],[],[]; C=lambda t,x0,y0,x1,y1:all(x0-1<=u[0]<=x1+1 and y0-1<=u[1]<=y1+1 for u in(uvpx(v) for v in t.U)); body=[SW('body')]*3
    lo=lambda t:np.min(t.P,0); hi=lambda t:np.max(t.P,0); n=collections.Counter()
    for t in H:
        a,b=lo(t),hi(t)
        if t.f==1 and any(C(t,x,y,x,y) for x,y in CABIN): cabin.append(t); continue
        if t.f==1 and C(t,141,106,141,106): [p.__setitem__(1,p[1]-SHELF) for p in t.P]; t.U=[SW('dark')]*3; shelf.append(t); continue
        if t.f==0 and b[2]<-1.74 and (b[1]>.5 or (a[0]>.61 and b[0]<.73 and a[1]>.232 and b[1]<.242)): n['wing']+=1; continue
        if a[0]>.74 and a[2]>.02 and b[2]<.20 and a[1]>.18 and t.f==0 and (a[1]>.25 or C(t,1458,1183,1482,1243)): n['mirror']+=1; continue
        if t.f==1 and (C(t,493,680,493,680) or C(t,1357,1095,1434,1192)) or (t.f==1 and C(t,1356,1094,1436,1193)): n['fog']+=1; continue
        if t.f==1 and C(t,1206,1124,1284,1288): t.f=0; t.U=body; n['headlamp']+=1
        elif t.f==1 and (C(t,288,778,359,1040) or C(t,251,793,280,1041)): t.f=0; t.U=body; n['tail lamp']+=1
        elif t.f==0 and C(t,102,869,132,982): t.U=body
        elif t.f==1 and C(t,254,1230,351,1529): t.U=[SW('black')]*3; n['plate']+=1
        elif t.f==0 and C(t,72,792,72,792): t.f=1; t.U=[net(p[2]-.30,p[1]-.13) for p in t.P]; n['scoop']+=1
        elif t.f==1 and a[2]>2.02 and b[2]<2.17 and b[0]<.5 and a[1]>-.485 and b[1]<-.14 and (C(t,1351,1255,1386,1485) or C(t,1417,1253,1501,1498) or C(t,1451,1318,1451,1318)):
            flat_=abs(normal(t)[2])>.7; t.U=[net(p[0],p[1]) for p in t.P] if flat_ else [SW('black')]*3; n['mouth']+=1
        if t.f&2: t.U=[SW('black' if t.f&4 else 'glass')]*3
        skin_.append(t)
    print('  sorted',dict(n)); assert n=={'wing':16,'mirror':7,'fog':74,'headlamp':13,'tail lamp':20,'plate':21,'scoop':1,'mouth':47},dict(n); return skin_,cabin,shelf
def striped(B,where):
    """where the picture has no room (narrow ledges) or two charts share texels: cut at the stripes' edges, in plain colours"""
    out=[]; n=0; edge=lambda p:float(np.interp(p[2],skin.STRIPE_Z,skin.STRIPE_X)); inner=lambda p:skin.STRIPE_IN; chart=lambda t:max(np.ptp([uvpx(u) for u in t.U],0))>1 and all(uvpx(u)[1]>766 for u in t.U)
    def off(t):                                    # does the picture show another place where an edge of the stripes crosses?
        for f in(inner,edge):
            d=[p[0]-f(p) for p in t.P]; c=[(a,b,d[a]/(d[a]-d[b])) for a,b in((0,1),(1,2),(2,0)) if d[a]*d[b]<0]
            if len(c)<2: continue
            q=[(t.P[a]+(t.P[b]-t.P[a])*w,uvpx(t.U[a])+(uvpx(t.U[b])-uvpx(t.U[a]))*w) for a,b,w in c[:2]]
            for w in np.linspace(.01,.99,24):
                p=q[0][0]*(1-w)+q[1][0]*w; u=(q[0][1]*(1-w)+q[1][1]*w)*skin.K; v=where[min(int(u[1]),skin.SIDE-1),min(int(u[0]),skin.SIDE-1)]
                if not np.isfinite(v[0]) or abs(v[0]-p[0])>.005 or np.linalg.norm(v-p)>.02: return True
        return False
    for t in B:
        c=sum(t.P)/3
        if t.f or not chart(t) or normal(t)[1]*(abs(c[2])<1.95)<-.2 or min(abs(p[0]) for p in t.P)>.46 or (c[2]<0 and c[1]<-.252): out.append(t); continue
        a,b=t.P[1]-t.P[0],t.P[2]-t.P[0]; e=unit(a); f=unit(b-e*(b@e)); J=np.array([uvpx(t.U[1])-uvpx(t.U[0]),uvpx(t.U[2])-uvpx(t.U[0])]).T@np.linalg.pinv(np.array([[a@e,b@e],[a@f,b@f]]))
        if np.linalg.svd(J)[1][1]>THIN_CHART[int(abs(c[2])<1.97)] and not off(t): out.append(t); continue
        if normal(t)[1]>.25 and all(skin.NOSE_AT[0]<=p[0]<=skin.NOSE_AT[2] and skin.NOSE_AT[1]<=p[2]<=skin.NOSE_AT[3] for p in t.P): out.append(T(t.P,t.N,[px(*skin.nose(p)) for p in t.P],0)); n+=1; continue      # a picture of its own, seen from above
        n+=1; none=lambda k:lambda p:k
        for lo,hi,col in((none(-1),inner,'body'),(inner,edge,'white'),(edge,none(9),'body')):
            V=list(zip(t.P,t.N))
            for lim,s in((lo,1),(hi,-1)):
                W=[]
                for (p,m_),(q,k_) in zip(V,V[1:]+V[:1]):
                    dp,dq=(p[0]-lim(p))*s,(q[0]-lim(q))*s
                    if dp>=0: W.append((p,m_))
                    if dp*dq<0: w=dp/(dp-dq); W.append((p+(q-p)*w,m_+(k_-m_)*w))
                V=W
                if not V: break
            for i in range(1,len(V)-1):
                P=[V[0][0],V[i][0],V[i+1][0]]
                if np.linalg.norm(np.cross(P[1]-P[0],P[2]-P[0]))>1e-7: out.append(T(P,[V[0][1],V[i][1],V[i+1][1]],[SW(col)]*3,0))
    print('  stripes cut on   %d'%n); return out
THIN_CHART=(330,140)                              # px of the picture a metre: nose and tail, between
def chart_in(J,t): return J.R.buffer(1).contains(shapely.Point(ABOVE(sum(t.P)/3)))
NEAR_GLASS=.0015
def close_glass(B,cabin):
    """the round tongue of roof that hung into the rear glass taken away: the roof ends in one line across, its black frame goes on, glass fills the rest"""
    low=lambda t:max(p[0] for p in t.P)<.157 and max(p[2] for p in t.P)<-.840 and min(p[1] for p in t.P)>.44; tongue=[t for t in B if t.f==0 and low(t)]; frame=[t for t in B if t.f==6 and low(t)]; assert len(tongue)==4 and len(frame)==3,(len(tongue),len(frame))
    gone=set(map(id,tongue+frame)); B=[t for t in B if id(t) not in gone]; at={k3(p):(p,n,u) for t in tongue for p,n,u in zip(t.P,t.N,t.U)}; pane={}
    for t in B:
        if t.f==10:
            for p,n in zip(t.P,t.N): pane[k3(p)]=(p,n)
    edge=sorted((v for v in pane.values() if v[0][0]<.152 and -1.20<v[0][2]<-.90 and v[0][1]>.45),key=lambda v:-v[0][0]); top=max(at.values(),key=lambda v:v[0][2]); tip=min(at.values(),key=lambda v:v[0][2]); side=max(at.values(),key=lambda v:v[0][0]); on=lambda z:(lambda k:top[0]*(1-k)+tip[0]*k)((z-top[0][2])/(tip[0][2]-top[0][2]))
    k=(ROOF_END-top[0][2])/(tip[0][2]-top[0][2]); c=on(ROOF_END); m_=on(ROOF_END-.016); up=unit(top[1]+side[1]); new=[T([top[0],c,side[0]],[top[1],up,side[1]],[top[2],top[2]*(1-k)+tip[2]*k,side[2]],0)]; g=[p for p,_ in edge]; bl=[SW('black')]*4
    add(new,[c,side[0],g[0],m_],[up]*4,bl,6); n0=unit(edge[0][1]*[0,1,1])
    for (a,na),(b,nb) in zip(edge,edge[1:]): new.append(T([m_,a,b],[n0,na,nb],[SW('glass')]*3,10))
    assert len(edge)>=4 and edge[-1][0][0]<.01,[v[0].round(3).tolist() for v in edge]; D.orient(new,-1); print('  rear glass       %d for %d'%(len(new),len(gone)))
    return B+new,[t for t in cabin if not(max(p[0] for p in t.P)<.16 and max(p[2] for p in t.P)<-.835 and min(p[1] for p in t.P)>.43 and min(p[2] for p in t.P)<-.95)],[(t.P,t.N,[uvpx(u) for u in t.U]) for t in tongue]
def lining(B):
    """a dark band in from the edge of every pane but its foot, seen from both sides: the glass is see-through, and the road showed between it and the cabin"""
    E=collections.defaultdict(list); L=[]; up=collections.defaultdict(lambda:np.zeros(3))
    for t in B:
        if t.f!=10: continue
        for i in range(3): E[frozenset((k3(t.P[i]),k3(t.P[(i+1)%3])))].append((t.P[i],t.P[(i+1)%3],normal(t)))
    rim=[l[0] for l in E.values() if len(l)==1 and max(l[0][0][0],l[0][1][0])>.004 and (l[0][0][1]+l[0][1][1])/2>LINING[0]]
    for a,b,n in rim: up[k3(a)]+=n; up[k3(b)]+=n
    for a,b,n in rim: u,v=unit(up[k3(a)]),unit(up[k3(b)]); add(L,[a-u*.003,b-v*.003,b-v*LINING[1],a-u*LINING[1]],[n]*4,[SW('dark')]*4,5)
    print('  glass lining     %d'%len(L)); return L
LINING=(.292,.060)                                 # metres: from this height up, how deep
ROOF_END=-.874                                     # metres: where the roof stops in the middle, in line with its two sides
def spots(L):
    """points all over some triangles, to be near to"""
    g=[(a,b) for a in np.linspace(0,1,9) for b in np.linspace(0,1,9) if a+b<=1]; return cKDTree(np.array([t.P[0]*(1-a-b)+t.P[1]*a+t.P[2]*b for t in L for a,b in g]))
def arches(B):
    """the wheel wells made simpler: a band in from the skin's own edge, a wall at its end"""
    at=lambda t:t.f==1 and all(np.linalg.norm(uvpx(u)-(528,640))<2 for u in t.U) and min(p[2] for p in t.P)>-1.45; A=[t for t in B if at(t)]; out=[t for t in B if not at(t)]; L=[]; n=0
    for sg in(-1,1):
        E=collections.Counter(); pos={}; g=[t for t in A if sum(p[2] for p in t.P)*sg>0]
        for t in g:
            for i in range(3): a,b=k3(t.P[i]),k3(t.P[(i+1)%3]); E[frozenset((a,b))]+=1; pos[a]=t.P[i]
        nx=collections.defaultdict(list)
        for e,c in E.items():
            if c==1 and len(e)==2 and all(k[0]>.80 for k in e): a,b=tuple(e); nx[a].append(b); nx[b].append(a)
        ends=[k for k in nx if len(nx[k])==1]; s=min(ends,key=lambda k:k[2]); r=[s]; prev=None
        while True:
            q=[k for k in nx[r[-1]] if k!=prev]; prev=r[-1]
            if not q: break
            r.append(q[0])
        R=[np.array(pos[k]) for k in r]; inn=[V3(.50,p[1],p[2]) for p in R]; c=V3(.5,-.30,(R[0][2]+R[-1][2])/2); n+=len(R); bl=SW('dark')
        for a,b,e,f in zip(R,R[1:],inn[1:],inn): w=c-(a+b)/2; w[0]=0; add(L,[a,b,e,f],[unit(w)]*4,[bl]*4,1)
        L+=[T([c,a,b],[V3(1,0,0)]*3,[bl]*3,1) for a,b in zip(inn,inn[1:])]; assert min(R[0][1],R[-1][1])<-.45 and len(R)>10,(len(R),R[0],R[-1])
    D.orient(L,-1); print('  wheel wells      %d for %d'%(len(L),len(A))); return out,L
def lighter(L,share):
    """the cabin behind the glass with fewer triangles (Blender's collapse), and a little smaller, so none comes through the skin"""
    import bpy
    out=[]
    for u in CABIN:
        g=[t for t in L if np.linalg.norm(uvpx(t.U[0])-u)<2]; ids={}; V=[]; F=[]
        for t in g:
            f=[]
            for p in t.P:
                k=k3(p)
                if k not in ids: ids[k]=len(V); V.append(tuple(p))
                f.append(ids[k])
            if len(set(f))==3: F.append(f)
        me=bpy.data.meshes.new('c'); me.from_pydata(V,[],F); o=bpy.data.objects.new('c',me); bpy.context.scene.collection.objects.link(o); d=o.modifiers.new('d','DECIMATE'); d.ratio=share; e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); e.calc_loop_triangles(); v=[np.array(x.co) for x in e.vertices]; n=[np.array(x.normal) for x in e.vertices]; s=np.sign(sum(np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0])@sum(t.N) for t in g))
        v=[q*[.97,1,.99]-[0,.014,0] for q in v]; out+=[T([v[i] for i in t.vertices],[n[i]*s for i in t.vertices],[SW('dark')]*3,1) for t in e.loop_triangles]
    print('  cabin            %d for %d'%(len(out),len(L))); return out
def build(source,badge=None):
    M=m.parse_fce(D.entries(source)['car.fce']); assert len(M.parts)==5 and M.parts[0].triangles==2284,'not the car as it came'
    B,cabin,shelf=sort(M)
    for t in B:
        for p in t.P:
            if abs(p[0])<.003: p[0]=0.
    B,cabin,tongue=close_glass(B,cabin); D.merge_normals(B)
    for t in B:
        for p,n in zip(t.P,t.N):
            if p[0]==0 and abs(normal(t)[0])<.8: n[0]=0; n/=max(np.linalg.norm(n),1e-9)
    C=B+mirrored(B); old=trimesh.Trimesh(np.array([p for t in C for p in t.P]),np.arange(3*len(C)).reshape(-1,3),process=False); rim=spots([t for t in C if t.f==6]); fin=spots([t for t in C if t.f==1 and max(p[2] for p in t.P)<-1.40 and max(p[1] for p in t.P)<-.24])
    def near(q):                                   # tighter by the glass, whose frames are 2 cm wide and would fold over, and none for the tail's flat fins
        c,d,i=trimesh.proximity.closest_point(old,q); d=np.array(d); a,b=rim.query(q)[0]<.05,fin.query(q)[0]<.02; return c,np.where(b,d*D.LIMIT/.0004+D.LIMIT*(d>4e-4),np.where(a,d*D.LIMIT/NEAR_GLASS,d)),i
    # both halves at once, or the middle would count as an edge and get a ridge
    for k in range(PASSES): D.SPLIT_EPS=SPLIT[k]; B=[t for t in D.refine(B+mirrored(B),k,near) if max(p[0] for p in t.P)>1e-4]; print('  pass',k,len(B))
    B,wells=arches(B); cabin=lighter(cabin,CABIN_SHARE)+shelf+lining(B); charts=[(t.P,t.N,[uvpx(u) for u in t.U]) for t in B if t.f==0 and any(all(c[0]-1<=u[0]<=c[2]+1 and c[1]-1<=u[1]<=c[3]+1 for u in(uvpx(v) for v in t.U)) for c in skin.CHARTS) and max(np.ptp([uvpx(u) for u in t.U],0))>1]; where=skin.places(tongue+charts+skin.nose_chart()); base=B; pp,px_=pipes(base); parts=dict(headlamps=headlamps(base),fog=foglamp(base),pipes=pp,mirror=mirror(base),wing=wing(),filler=filler(base)); X=[]; print('  half: '+', '.join('%s %d'%(k,len(v)) for k,v in parts.items()))
    for v in parts.values(): X+=v
    X+=wells; own=set(map(id,B))
    for J in insets(base):
        B0=set(map(id,B)); B=D.inset(B,J)
        if J.name in('louvre','hood duct'):
            for t in B: t.f=1 if id(t) not in B0 and not all(np.allclose(u,SW('shade')) for u in t.U) and chart_in(J,t) else t.f
    new=[t for t in B if id(t) not in own]; D.orient(new,-1); D.orient(X,-1); B=thin(striped(B,where[0])); flat=[SW(n) for n in('dark','black','deep')]; a,b,d,e=skin.NET
    for t in B:
        if t.f==0 and (any(all(np.allclose(u,s) for u in t.U) for s in flat) or all(a-1<=q[0]<=d+1 and b-1<=q[1]<=e+1 for q in(uvpx(u) for u in t.U))): t.f=1
    left=mirrored(B+X+cabin)
    for r in(skin.PLATE_AT,):           # what reads forward does so on both sides
        for t in left:
            q=[uvpx(u) for u in t.U]
            if all(r[0]-1<=v[0]<=r[2]+1 and r[1]-1<=v[1]<=r[3]+1 for v in q): t.U=[px(r[0]+r[2]-v[0],v[1]) for v in q]
    one=plate()+(emblem(base,badge) if badge else []); D.orient(one,-1); body=B+X+cabin+left+one; W=[]
    for i in range(1,5):
        Q=np.array([p for P,*_ in D.tris(M,M.parts[i]) for p in P]); lo,hi=Q.min(0),Q.max(0); o=(lo+hi)/2; w=wheel((hi[2]-lo[2])/2,(hi[0]-lo[0])/2,1 if o[0]>0 else -1,DISH[0] if i<3 else DISH[1])
        for t in w: t.P=[v+[o[0],M.parts[i].origin[1],M.parts[i].origin[2]] for v in t.P]
        D.orient(w,-1); W.append(w)
    print('  body %d (skin %d, parts %d, cabin %d a side), wheels %s'%(len(body),len(B),len(X),len(cabin),[len(w) for w in W])); return M,body,W,where,px_
def levels(M):
    """the parts the game's own cars have: near 0-4, medium 5-9 (the car's old near ones), small 10 and tiny 11 (the same in one, without its cabin), raised lamps 12 (none)"""
    near=list(M.parts); new=list(near); q=lambda name,p,lod:m.Part(len(new),name,p.origin,p.first_vertex,p.vertices,p.first_triangle,p.triangles,lod)
    dark=tuple(SW('dark')); plain=lambda t:max(np.ptp(np.array(t[5:8])*skin.S,0))<1.5 and t[5][1]>.5       # their black corners of the picture are in use now
    M.triangles[:]=[(*t[:4],t[4]&15,*([dark]*3 if plain(t) and not any(np.linalg.norm(uvpx(t[5])-c)<2 for c in CABIN) else [tuple(SW('black' if t[4]&4 else 'glass'))]*3 if t[4]&2 else t[5:8])) for t in M.triangles]      # the glass in plain colours: beside the new paint its corner of the picture had a fringe
    b=near[0]
    for i in range(b.first_triangle,b.first_triangle+b.triangles):          # the roof's tongue is glass here too
        t=M.triangles[i]; P=np.array([M.vertex(b,b.first_vertex+j) for j in t[1:4]])
        if t[4]==0 and abs(P[:,0]).max()<.157 and P[:,2].max()<-.840 and P[:,1].min()>.44 and P[:,2].min()>-1.25: M.triangles[i]=(*t[:4],10,*([tuple(SW('glass'))]*3))
    for n,p in zip(('medium body','medium l front wheel','medium r front wheel','medium r rear wheel','medium l rear wheel'),near): new.append(q(n,p,'medium'))
    fv,ft=len(M.vertices),len(M.triangles); o=near[0].origin; uv=[px(x,y) for x,y in CABIN]
    for p in near:
        k=len(M.vertices)-fv; M.vertices+=[tuple(np.array(v)+p.origin-o) for v in M.vertices[p.first_vertex:p.first_vertex+p.vertices]]; M.normals+=M.normals[p.first_vertex:p.first_vertex+p.vertices]
        M.triangles+=[(t[0],*[x+k for x in t[1:4]],*t[4:]) for t in M.triangles[p.first_triangle:p.first_triangle+p.triangles] if not any(all(np.linalg.norm((np.array(u)-c)*skin.S)<2 for u in t[5:8]) for c in uv)]
    M.triangles[:]=[(*t[:5],*([dark]*3)) if plain(t) else t for t in M.triangles]
    small=m.Part(10,'small body',o,fv,len(M.vertices)-fv,ft,len(M.triangles)-ft,'small'); new.append(small); new.append(q('tiny body',small,'tiny')); new.append(m.Part(12,'high headlights',(0.,0.,0.),0,0,0,0,'high')); M.parts[:]=new
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--badge',help='a picture for the nose: a light emblem on black'); ap.add_argument('--parts',help='the unpacked 1996 GTS'); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); e=D.entries(a.source); tga=e['car00.tga']; M,B,W,where,x=build(a.source,a.badge); levels(M); fce=bytearray(D.pack(M,B,W,a.source,([],[(0,0,0)]*2)))
    fce[0x34:0xF8]=e['car.fce'][0x34:0xF8]         # its lamps' glow stays where it was
    fce=bytes(fce); fce+=bytes(max(0,struct.unpack_from('<I',fce,4)[0]*0x84+0x1f04-len(fce))); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,where,a.parts,a.badge); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small); z,y,l,h=skin.PIPE
    j=json.loads((Path(a.source)/'exhausts.json').read_text()); j['exhausts']=[dict(x=round(s*(x+.012),4),y=y,z=z,radius=.05) for s in(1,-1)]; (out/'exhausts.json').write_text(json.dumps(j,indent=2)+'\n')
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        for name in('exhausts.json','car00-hd.png'): (car/name).write_bytes((out/name).read_bytes())
        print('installed in %s'%car)
if __name__=='__main__': main()
