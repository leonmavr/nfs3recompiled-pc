#!/usr/bin/env python3
"""The Countach (cout) in detail: its own model with its vents cut and slatted, new wheels, and its texture at 2048.

    python3 tools/detail_cout.py FROM OUT [--badge emblem.png] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (512) and
car00-hd.png (2048, what NFS_CAR_SKINS draws).  Of the panel gaps only the doors' and the hood's are drawn (--lines).  tools/detail_corv.py has the tools
(smoothing, cutting) and what they need; tools/detail_cout_skin.py draws the texture.
TECHNICAL.md, "The Countach in detail".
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
import detail_corv_skin as CS
import detail_cout_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, Inset, ell, unit, k3

CAR='cout'; EXHAUSTS=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR/'exhausts.json'; S=skin.S                              # every px below is of the 512 picture x 3 (0..1536, y down)
def px(x,y): return np.array([x/S,1-y/S])
def uvpx(u): return np.asarray(u)*[S,-S]+[0,S]
D.px,D.uvpx=px,uvpx                               # the tools' too
D.MERGE_DEG=28; D.SPLIT_EPS=.0062; D.SHADE_DEG=26; D.SHADE_LEN=.16; D.CORNER_DEG=42; D.LINE_EPS=.0045
D.BULGE=.010; D.LINE_BULGE=.014; D.LIMIT=.014; PASSES=2
TYRE_SEG=24; HOLE_SEG=9; EXH_SEG=12
HOOD=(1173,.00235,.00296)                         # the hood's chart: the car's middle, metres a px across and along
FRONT=lambda P:P[2]>1.8
BACK=lambda P:P[2]<-1.8
SW=lambda n:px(*skin.SWATCH[n])
VENTS=[ # name, near end's two corners, far end's, slats, a slat's share, depth, a slat's low edge
 ('engine cover vent',(170,838),(170,927),(359,831),(359,927),6,.42,.030,.010),
 ('side intake',      (491,827),(491,940),(554,829),(549,946),8,.36,.035,.012),
 ('centre deck vent', (246,1101),(246,1150),(360,1126),(360,1164),2,.34,.025,.006)]
SIDE_INTAKE=[(491,830),(497,825),(554,829.5),(549,945),(495,943),(491,933)]     # its face has cut corners
def quadpoly(a0,a1,b0,b1): return [a0,b0,b1,a1]
def insets():
    dark=lambda p:SW('dark')
    for n,a0,a1,b0,b1,_,_,d,_ in VENTS: yield Inset(n,SIDE_INTAKE if n=='side intake' else quadpoly(a0,a1,b0,b1),lambda p,d=d:d,uv=dark,wall=SW('shade'))
    yield Inset('front intake',[(264,680.5),(290,633),(428,633),(460,680.5)],lambda p:.035,where=FRONT,wall=SW('shade'))
    yield Inset('fog lamp',[(503,659),(513,613),(614,613),(622,659)],lambda p:.016,where=FRONT,wall=SW('shade'))
    for n,p,d in skin.TAILS: yield Inset(n,p,lambda q,d=d:d,where=BACK,wall=SW('slat'))

def at(L,q,sg):
    """the skin's point and normal at a px, on one side of the car"""
    for t in L:
        if t.f!=0 or sum(p[0] for p in t.P)*sg<0: continue
        Q=np.array([uvpx(u) for u in t.U]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
        if abs(np.linalg.det(A))<1e-6: continue
        s,r=np.linalg.solve(A,np.array(q,float)-Q[0])
        if min(s,r,1-s-r)>-2e-3: return t.P[0]*(1-s-r)+t.P[1]*s+t.P[2]*r, unit(np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]))*np.sign(np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0])@sum(t.N))
    raise ValueError('nothing of the body at %s'%(q,))
def slats(L):
    """the vents' slats: each a leaf across the opening, one edge at the skin, the other lower, closed down both sides"""
    out=[]
    for n,a0,a1,b0,b1,count,share,depth,low in VENTS:
        a0,a1,b0,b1=[np.array(v,float) for v in(a0,a1,b0,b1)]; one=[]
        for sg in(-1,1):
            for i in range(count):
                f=(i+1)/(count+1); w=share/(count+1)/2
                c=[at(L,q,sg) for q in(a0+(a1-a0)*(f-w),b0+(b1-b0)*(f-w),b0+(b1-b0)*(f+w),a0+(a1-a0)*(f+w))]
                hi=[p-g*.0008 for p,g in c[:2]]; lo=[p-g*low for p,g in c[2:]]; deep=[p-g*(depth-.001) for p,g in c]
                up=unit(sum(g for _,g in c)); sd=unit(np.cross(hi[1]-hi[0],up)); sd=sd if sd@(hi[0]-lo[1])>0 else -sd
                top=unit(np.cross(hi[1]-hi[0],lo[1]-hi[0])); top=top if top@up>0 else -top
                for v,nn,u in(((hi[0],hi[1],lo[0],lo[1]),top,SW('slat')),((hi[0],hi[1],deep[1],deep[0]),sd,SW('shade')),((lo[1],lo[0],deep[2],deep[3]),-sd,SW('shade'))):
                    for t in((0,1,2),(0,2,3)): one.append(T([v[k] for k in t],[nn]*3,[u]*3,0))
        print('  %-18s slats %d'%(n,len(one))); out+=one
    D.orient(out,-1); return out

def wheel(R0,half,side,dish):
    """Local: x along the axle, out; y up, z ahead. R0 the old tyre's corner radius, dish how far in the face sits."""
    R=R0*math.sqrt(math.sin(math.pi/8)/(math.pi/8)); L=[]; cx,cy,wr=skin.WHEEL; M=.2318/wr       # metres a px: the picture's rim is .2318 m
    q=lambda z,y:px(cx+z/M,cy-y/M); black=SW('rubber')
    def ring(p,o,na,nb,U,seg=TYRE_SEG,f=1):
        for i in range(seg):
            c=[]
            for (x,r),n,j in((p,na,i),(o,nb,i),(o,nb,i+1),(p,na,i+1)):
                a=2*math.pi*j/seg; s_,c_=math.sin(a),math.cos(a); c.append((np.array([x,r*s_,r*c_]),unit(np.array([n[0],n[1]*s_,n[1]*c_])),U(r*c_,r*s_) if callable(U) else U))
            if p[1]>1e-6: L.append(T(*zip(c[0],c[1],c[3]),f))
            if o[1]>1e-6: L.append(T(*zip(c[1],c[2],c[3]),f))
    ring((-half,0),(-half,R-.02),(-1,0),(-1,.1),black,seg=12)
    ring((-half,R-.02),(half-.026,R),(-.1,1),(.2,1),black)
    tx0,ty0,tx1,ty1=skin.TREAD
    for i in range(TYRE_SEG):
        for t in L[-2*TYRE_SEG+2*i:len(L)-2*TYRE_SEG+2*i+2]:
            a=[(math.atan2(p[1],p[2])-2*math.pi*i/TYRE_SEG+.5)%(2*math.pi)-.5 for p in t.P]
            t.U=[px(tx0+(tx1-tx0)*(.05+.22*g/(2*math.pi/TYRE_SEG)+.22*(i%4)),ty0+(ty1-ty0)*(p[0]+half)/(2*half-.026)) for g,p in zip(a,t.P)]
    side_=lambda z,y:(lambda r,a:px(skin.WALL[0]+(skin.WALL[2]-skin.WALL[0])*(.02+.96*abs((a/(2*math.pi)*4)%2-1)),skin.WALL[1]+(skin.WALL[3]-skin.WALL[1])*(R-r)/(R-.236)))(math.hypot(z,y),math.atan2(y,z))
    ring((half-.026,R),(half-.004,R-.022),(.2,1),(.85,.5),black)
    ring((half-.004,R-.022),(half-.002,.236),(.85,.5),(1,-.05),side_)
    ring((half-.002,.236),(half-.006,.224),(1,0),(.8,-.6),q)
    face_r=.184; deep=half-dish
    ring((half-.006,.224),(deep,face_r),(.35,-1),(.5,-.9),q)
    holes=[[(skin.HOLE_R*math.cos(t)*M+skin.HOLE[1]*M*math.cos(a),skin.HOLE_R*math.sin(t)*M+skin.HOLE[1]*M*math.sin(a)) for a in [2*math.pi*k/HOLE_SEG for k in range(HOLE_SEG)]] for t in [math.radians(-90+72*j) for j in range(5)]]
    circ=[(face_r*math.cos(2*math.pi*i/TYRE_SEG),face_r*math.sin(2*math.pi*i/TYRE_SEG)) for i in range(TYRE_SEG)]
    for c in shapely.constrained_delaunay_triangles(Polygon(circ,holes)).geoms: L.append(T(*zip(*[(np.array([deep,y,z]),np.array([1,0,0.]),q(z,y)) for z,y in list(c.exterior.coords)[:3]]),1))
    for h in holes:
        c0=np.mean(h,0)
        for a,b in zip(h,h[1:]+h[:1]):
            n=[np.array([.15,*(c0-v)[::-1]/np.linalg.norm(c0-v)]) for v in(a,b)]; e=1.10; o=lambda v:q(*(c0+(np.array(v)-c0)*e))
            w=[(np.array([deep,a[1],a[0]]),n[0],o(a)),(np.array([deep,b[1],b[0]]),n[1],o(b)),(np.array([deep-.03,b[1],b[0]]),n[1],SW('dark')),(np.array([deep-.03,a[1],a[0]]),n[0],SW('dark'))]
            L.append(T(*zip(w[0],w[1],w[2]),1)); L.append(T(*zip(w[0],w[2],w[3]),1))
    bx,by,br=skin.BRAKE; ring((deep-.045,0),(deep-.045,.19),(1,0),(1,0),lambda z,y:px(bx+z/.19*br,by-y/.19*br),seg=12)
    for t in L:
        for a in(t.P,t.N):
            for v in a: v[0]*=side
    return L

PIPES=(.290,.217,-.217,-.290); PIPE=(-.2125,-2.100,.0365,.135)            # height, end, radius, length
def exhausts():
    L=[]; y,z,r,l=PIPE; ax=np.array([0,0,-1.])
    for x in PIPES:
        c=np.array([x,y,z])
        def ring(z0,r0,z1,r1,sg,U):
            for i in range(EXH_SEG):
                v=[]
                for h,rr,j in((z0,r0,i),(z1,r1,i),(z1,r1,i+1),(z0,r0,i+1)):
                    a=2*math.pi*j/EXH_SEG; d=np.array([math.cos(a),math.sin(a),0]); v.append((c+ax*h+d*rr,d*sg if sg else ax,U))
                L.append(T(*zip(v[0],v[1],v[2]),1))
                if r0>0: L.append(T(*zip(v[0],v[2],v[3]),1))
        ring(-l,r,0,r,1,SW('steel')); ring(0,r,0,r*.86,0,SW('chrome')); ring(0,r*.86,-.07,r*.86,-1,SW('soot')); ring(-.07,0,-.07,r*.86,0,SW('dark'))
    return L
BADGE_WIDTH=.062; BADGE_RAISED=.002; BADGE_AT=1480
def badge(outline,size):
    X,Y,W,H=skin.EMBLEM_AT; w,h=size; cx=w/2; mm=BADGE_WIDTH/w; k=min(W/w,H/h); mid,ax,al=HOOD
    for sg in(-1,1):
        half=outline.intersection(shapely.box(-9,-9,cx,h+9) if sg>0 else shapely.box(cx,-9,w+9,h+9))
        R=shapely.transform(half,lambda a:np.c_[BADGE_AT+(a[:,1]-h/2)*mm/al,mid-np.abs(a[:,0]-cx)*mm/ax]).buffer(0)
        uv=lambda p,sg=sg:px(X-sg*(mid-p[1])*ax/mm*k,Y+(p[0]-BADGE_AT)*al/mm*k)
        g=Inset('emblem',R,lambda p:-BADGE_RAISED,where=lambda P,sg=sg:P[2]>1.5 and P[0]*sg>-1e-3,uv=uv,wall=SW('gold'),seam=mid,axis=1); yield g

def pieces(L):
    """the body's separate pieces, as lists of its triangles"""
    par={}
    def fd(x):
        while par.setdefault(x,x)!=x: x=par[x]
        return x
    for t in L:
        for p in t.P[1:]: par[fd(k3(p))]=fd(k3(t.P[0]))
    C=collections.defaultdict(list)
    for t in L: C[fd(k3(t.P[0]))].append(t)
    return sorted(C.values(),key=lambda c:-len(c))
def lift(c,L,clear=.0015):
    """a decal kept over the smoothed skin"""
    s=trimesh.Trimesh(np.array([p for t in L for p in t.P]),np.arange(3*len(L)).reshape(-1,3),process=False); n=unit(sum(sum(t.N) for t in c)); g=np.linspace(0,1,7)
    q=np.array([t.P[0]*(1-a-b)+t.P[1]*a+t.P[2]*b for t in c for a in g for b in g if a+b<=1.001]); h,i,_=s.ray.intersects_location(q+n*.03,np.tile(-n,(len(q),1)),multiple_hits=False)
    k=max(0,clear+((h-q[i])@n).max()) if len(h) else 0
    for t in c: t.P=[p+n*k for p in t.P]
    return k
def build(source,emblem=None):
    M=m.parse_fce(D.entries(source)['car.fce']); part=lambda i:[T(P,N,U,f) for P,N,U,pg,f in D.tris(M,M.parts[i])]
    C=pieces(part(0)); main=C[0]; mirrors=C[1]+C[2]; rest=[]
    for c in C[3:]:
        P=np.concatenate([t.P for t in c]); u=np.concatenate([[uvpx(v) for v in t.U] for t in c])
        pipe=len(c)==16 and P[:,2].max()<-1.5; old=len(c)==2 and u[:,1].min()>945 and u[:,1].max()<1180 and P[:,2].min()>1.9
        if not(pipe or (old and emblem)): rest.append(c)
    def smooth(L,passes):
        D.merge_normals(L); old=trimesh.Trimesh(np.array([p for t in L for p in t.P]),np.arange(3*len(L)).reshape(-1,3),process=False); near=lambda q:trimesh.proximity.closest_point(old,q)
        for k in range(passes): L=D.refine(L,k,near); print('  pass',k,len(L))
        return L
    B=smooth(main,PASSES); mirrors=smooth(mirrors,1); leaves=slats(B); base=B
    for I in [*insets(),*(badge(*emblem) if emblem else ())]: B=D.inset(B,I)
    for t in B:                                   # an opening's floor takes no shine
        if all(np.allclose(u,SW('dark')) for u in t.U): t.f=1
    for c in rest:
        if len(c)==2: print('  decal lifted %.1f mm'%(1e3*lift(c,base)))
    rest=sum(rest,[]); X=exhausts(); D.orient(X,-1); body=B+mirrors+rest+leaves+X; W=[]
    print('  body: skin %d mirrors %d other %d slats %d pipes %d'%(len(B),len(mirrors),len(rest),len(leaves),len(X)))
    for i in range(1,5):
        Q=np.concatenate([t.P for t in part(i)]); lo,hi=Q.min(0),Q.max(0); c=(lo+hi)/2; R0=(hi[2]-lo[2])/2; w=wheel(R0,(hi[0]-lo[0])/2,1 if c[0]>0 else -1,.036 if i<3 else .088)
        o=np.array([c[0],M.parts[i].origin[1],M.parts[i].origin[2]])
        for t in w: t.P=[v+o for v in t.P]
        D.orient(w,-1); W.append(w)
    return M,body,W,base
def pack(M,B,W,source):
    e=D.entries(source)['car.fce']; V=[];N=[];Ts=[];PS=[];F=[]; f=skin.WHEEL[2]/132.; wx,wy=skin.OLD_WHEEL
    for i,p in enumerate(M.parts):
        fv,ft=len(V),len(Ts); new={0:B,1:W[0],2:W[1],3:W[2],4:W[3]}.get(i)
        if new is None:
            V+=M.vertices[p.first_vertex:p.first_vertex+p.vertices]; N+=M.normals[p.first_vertex:p.first_vertex+p.vertices]
            for t in M.triangles[p.first_triangle:p.first_triangle+p.triangles]:
                q=np.array([uvpx(u) for u in t[5:8]])
                if q[:,0].min()>1152 and q[:,1].max()<387 and q[:,1].min()>5: q=[(skin.WHEEL[0]+(x-wx)*f,skin.WHEEL[1]+(y-wy)*f) for x,y in q]   # the wheel's picture is bigger now
                Ts.append(([x+fv for x in t[1:4]],[tuple(px(*v)) for v in q])); F.append(t[4])
        else:
            idx={}
            for t in new:
                ii=[]
                for q,n in zip(t.P,t.N):
                    k=(k3(q),tuple(np.round(n,2)+0.))
                    if k not in idx: idx[k]=len(V); V.append(tuple(q-p.origin)); N.append(tuple(n))
                    ii.append(idx[k])
                Ts.append((ii,[tuple(u) for u in t.U])); F.append(t.f)
        PS.append((p.name,p.origin,fv,len(V)-fv,ft,len(Ts)-ft))
    b=bytearray(m._pack_fce(e[:m.HEADER_SIZE],V,N,Ts,PS)); a=m.HEADER_SIZE+struct.unpack_from('<I',b,0x18)[0]
    for i,g in enumerate(F): struct.pack_into('<I',b,a+i*0x38+0x1c,g)
    b[0x28:0x34]=e[0x28:0x34]; return bytes(b)
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--badge',help="a picture for the nose: see-through round it, or on white"); ap.add_argument('--lines',choices=('doors-hood','all','none'),default='doors-hood',help="which panel gaps to draw: the doors' and the hood's, thin and soft (as it is); every one, sharp; none"); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=D.entries(a.source)['car00.tga']; em=CS.emblem_of(a.badge) if a.badge else None
    M,B,W,_=build(a.source,em and em[1:]); fce=pack(M,B,W,a.source); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,em,a.lines); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small)
    ex=json.loads(EXHAUSTS.read_text()) if EXHAUSTS.exists() else {}; ex['exhausts']=[dict(x=x,y=PIPE[0],z=round(PIPE[1]-.015,4),radius=PIPE[2]) for x in PIPES]
    (out/'exhausts.json').write_text(json.dumps(ex,indent=2)+'\n'); n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        (car/'exhausts.json').write_bytes((out/'exhausts.json').read_bytes()); (car/'car00-hd.png').write_bytes((out/'car00-hd.png').read_bytes()); print('installed in %s'%car)
if __name__=='__main__': main()
