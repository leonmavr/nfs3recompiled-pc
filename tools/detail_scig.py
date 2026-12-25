#!/usr/bin/env python3
"""The Italdesign Scighera (scig): the car's own body, with its side vents cut open and new wheels.

    python3 tools/detail_scig.py FROM OUT [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (512, what the game reads) and car00-hd.png (2048, what
NFS_CAR_SKINS draws).  Three things differ from the car as it came: the painted vents ahead of the rear wheel and in the door are an
opening with six vanes, each hinged at its front edge and turned in at its rear one; the wheels are round, with eighteen spokes and a
drilled disc behind; the wheel arches have twice the corners.  tools/detail_corv.py has the tools, detail_scig_skin.py the
picture and the vents' outlines.  TECHNICAL.md, "The Scighera in detail".
"""
import argparse, collections, io, math, struct, sys
from pathlib import Path
import cv2
import numpy as np
from PIL import Image
from shapely.geometry import Polygon
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_scig_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, Inset, unit, k3, ang

CAR='scig'; S=skin.SIDE
def px(x,y): return np.array([x/S,1-y/S])
def uvpx(u): return np.asarray(u)*[S,-S]+[0,S]
D.px,D.uvpx=px,uvpx
SW=lambda n:px(*skin.SWATCH[n]); V3=lambda *v:np.array(v,float); SIDE=lambda P:(P[2]*1e3,P[1]*1e3)
VENT_DEPTH=.165; VANE_IN=.120; VANE_THICK=.011; VANE_ROWS=4; VANE_GAP=.004; VANE_DROOP=.010     # metres: the opening; a vane's rear edge in from the skin; its front edge; its pieces; round it; its top falls to the rear
TYRE_SEG=32; RIM=.785; SPOKES=18; SWEEP=25; HUB_SEG=16; DISC_SEG=20                               # the rim's share of the tyre; degrees a spoke turns between rim and hub, as the car's picture has them
DEEP=(.040,.062)                                  # how far in the spokes' outer ends are, front and rear wheels
def normal(t): n=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]); return unit(n*np.sign(n@sum(t.N) or 1))
def add(L,q,n,u,f):
    for i in((0,1,2),(0,2,3)): L.append(T([q[j] for j in i],[n[j] for j in i],[u[j] for j in i],f))
def box(r,u,v): return px(r[0]+(r[2]-r[0])*u,r[1]+(r[3]-r[1])*v)

# ---- the wheel arches: each edge gets a corner more, on the curve through its neighbours
def arches(B):
    edge=collections.defaultdict(set); pos={}
    for t in B:
        for i in range(3):
            a,b=t.P[i],t.P[(i+1)%3]; pos[k3(a)]=a; edge[frozenset((k3(a),k3(b)))].add(t.f)
    on={e for e,f in edge.items() if 0 in f and 1 in f and len(e)==2 and all(abs(p[0])>.86 and min(math.hypot(p[1]+.27,p[2]-c) for c in(1.117,-1.483))<.47 and p[1]>-.36 for p in e)}
    adj=collections.defaultdict(list)
    for e in on: a,b=tuple(e); adj[a].append(b); adj[b].append(a)
    def tan(a,b):
        d=unit(pos[b]-pos[a]); o=[x for x in adj[a] if x!=b]
        if len(o)!=1: return d
        q=unit(pos[a]-pos[o[0]]); return unit(d+q) if ang(d,q)<50 else d
    mid={}
    for e in on: a,b=tuple(e); l=np.linalg.norm(pos[a]-pos[b]); mid[e]=(pos[a]+pos[b])/2+l/8*(tan(a,b)+tan(b,a))
    out=[]
    for t in B:
        todo=[t]
        for _ in range(3):
            new=[]
            for s in todo:
                for i in range(3):
                    j,k=(i+1)%3,(i+2)%3; q=mid.get(frozenset((k3(s.P[i]),k3(s.P[j]))))
                    if q is not None:
                        n,u=unit(s.N[i]+s.N[j]),(s.U[i]+s.U[j])/2; new+=[T([s.P[i],q,s.P[k]],[s.N[i],n,s.N[k]],[s.U[i],u,s.U[k]],s.f),T([q,s.P[j],s.P[k]],[n,s.N[j],s.N[k]],[u,s.U[j],s.U[k]],s.f)]; break
                else: new.append(s)
            todo=new
        out+=todo
    print('  arches           %d edges, %d triangles more'%(len(on),len(out)-len(B))); return out

# ---- the vents
LINE=[skin.line_m(l) for l in skin.LINES]; ARC=skin.line_m(skin.ARC); SILL=skin.metres(*skin.at(0,skin.SILL))[1]
z_of=lambda l,y:float(np.interp(y,l[:,1],l[:,0])); arc=lambda z:float(np.interp(z,ARC[:,0],ARC[:,1]))
def meet(l):                                      # where a line reaches the arc
    ys=np.linspace(SILL,.3,900); return next(y for y in ys if y>=arc(z_of(l,y)))
def outline():
    a,b=LINE[0],LINE[-1]; ya,yb=meet(a),meet(b); za,zb=z_of(a,ya),z_of(b,yb); up=lambda l,y:[(z_of(l,v),v) for v in np.linspace(SILL,y,4)]
    return up(a,ya)+[(z,arc(z)) for z in np.linspace(za,zb,14)[1:-1]]+up(b,yb)[::-1]
def skin_at(L,sg):
    near=[t for t in L if t.f==0 and all(p[0]*sg>.9 for p in t.P) and abs(normal(t)[0])>.5]
    def f(z,y):
        best=None
        for t in near:
            Q=np.array([(p[2],p[1]) for p in t.P]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
            if abs(np.linalg.det(A))<1e-9: continue
            s,r=np.linalg.solve(A,np.array([z,y])-Q[0]); e=min(s,r,1-s-r)
            if best is None or e>best[0]: best=(e,t.P[0]*(1-s-r)+t.P[1]*s+t.P[2]*r,unit(t.N[0]*(1-s-r)+t.N[1]*s+t.N[2]*r))
        assert best and best[0]>-.05,(z,y,best); return best[1:]
    return f
def vents(B):
    ring=outline(); out=[]
    for sg in(1,-1):
        at=skin_at(B,sg); I=Inset('vents',Polygon([(z*1e3,y*1e3) for z,y in ring]),lambda p:VENT_DEPTH,uv=lambda p:SW('dark'),wall=SW('edge')); I.proj=SIDE; I.push=V3(-sg,0,0); I.pick=lambda t,sg=sg:all(p[0]*sg>.9 for p in t.P) and abs(normal(t)[0])>.5
        ids=set(map(id,B)); was=len(B); B=D.inset(B,I); new=[t for t in B if id(t) not in ids]
        for t in new:                             # the floor is matt; the walls go dark as they go in
            if all(np.allclose(u,SW('dark')) for u in t.U): t.f=1
            elif all(np.allclose(u,SW('edge')) for u in t.U): t.U=[box(skin.WALL,.5,.01 if abs(p[0])>.90 else .99) for p in t.P]
        for k in range(len(LINE)-1):
            rear,front=LINE[k],LINE[k+1]; top=meet(front)-VANE_GAP; low=SILL+VANE_GAP; back=top-VANE_DROOP if k<4 else meet(rear)-skin.WEDGE; deep=VANE_IN*(1,1,1,1,1,.8)[k]; F=[];G=[];R=[];W=[]
            for i in range(VANE_ROWS+1):
                w=i/VANE_ROWS; y=low+(top-low)*w; yr=low+(back-low)*w; zf=z_of(front,y)-VANE_GAP; zr=z_of(rear,yr)+.001; p,n=at(zf,y); q,_=at(zr,yr); out_=V3(sg,0,0)
                F.append(p-out_*.002); G.append(p-out_*(.002+VANE_THICK)-V3(0,0,.003)); R.append(q-out_*deep); W.append(w)
            face=[unit(np.cross(F[min(i+1,VANE_ROWS)]-F[max(i-1,0)],R[i]-F[i])) for i in range(VANE_ROWS+1)]; face=[n*np.sign(n[0]*sg) for n in face]; edge=[unit(V3(sg*.45,0,1))]*2; L=[]
            for i in range(VANE_ROWS):
                j=i+1; add(L,[F[i],F[j],R[j],R[i]],[face[i],face[j],face[j],face[i]],[box(skin.VANE,1,W[i]),box(skin.VANE,1,W[j]),box(skin.VANE,0,W[j]),box(skin.VANE,0,W[i])],0)
                add(L,[F[i],F[j],G[j],G[i]],edge*2,[SW('edge')]*4,0); add(L,[G[i],G[j],R[j],R[i]],[-face[i],-face[j],-face[j],-face[i]],[SW('inside')]*4,1)
            L.append(T([F[-1],G[-1],R[-1]],[V3(0,1,0)]*3,[SW('edge'),SW('edge'),SW('inside')],0)); D.orient(L,-1); out+=L
    print('  vanes            %d'%len(out)); return B+out

# ---- a wheel.  Local: x along the axle, out; y up, z ahead
def wheel(R,half,side,deep):
    L=[]; rim=R*RIM; ca=lambda a:(math.sin(a),math.cos(a))
    def turn(rows,U,f,seg,crease=.75):             # a turned part: rows of (x, radius) from the back over the tread and in to the axle
        d=[unit(V3(-(b[1]-a[1]),b[0]-a[0],0)) for a,b in zip(rows,rows[1:])]
        for i,(a,b) in enumerate(zip(rows,rows[1:])):
            na=unit(d[i]+d[i-1]) if i and d[i]@d[i-1]>crease else d[i]; nb=unit(d[i]+d[i+1]) if i+1<len(d) and d[i]@d[i+1]>crease else d[i]
            for j in range(seg):
                v=[]
                for (x,r),n,k,l in((a,na,j,i),(b,nb,j,i+1),(b,nb,j+1,i+1),(a,na,j+1,i)): s,c=ca(2*math.pi*k/seg); v.append((V3(x,r*s,r*c),V3(n[0],n[1]*s,n[1]*c),U(l,k)))
                if a[1]>1e-6: L.append(T(*zip(v[0],v[1],v[3]),f))
                if b[1]>1e-6: L.append(T(*zip(v[1],v[2],v[3]),f))
    zig=lambda k,n,m:abs((k/n*m*2)%2-1)             # there and back, so a strip has no seam
    turn([(-half,R*.70),(-half+.020,R)],lambda l,k:SW('rubber'),1,TYRE_SEG)
    turn([(-half+.020,R),(half-.020,R)],lambda l,k:box(skin.TREAD,.04+.92*zig(k,TYRE_SEG,TYRE_SEG/4),(.02,.98)[l]),1,TYRE_SEG)
    turn([(half-.020,R),(half-.004,R*.962),(half,R*.885),(half-.006,rim*1.012)],lambda l,k:box(skin.TYRE,.04+.92*zig(k,TYRE_SEG,4),(.02,.22,.55,.98)[l]),1,TYRE_SEG,crease=.6)
    turn([(half-.006,rim*1.014),(half+.001,rim*.992),(half-.006,rim*.955),(half-deep-.050,rim*.895)],lambda l,k:box(skin.LIP,(.02,.12,.27,.97)[l],.04+.92*zig(k,TYRE_SEG,4)),0,TYRE_SEG,crease=.8)
    # the spokes: straight, off the hub at a slant, a ridge down the middle, deep sides
    x_hub=half-.022-deep*.35; r0,r1=rim*.262,rim*.930; k=rim/.25; pt=lambda r,a:V3(0,r*math.sin(a),r*math.cos(a))
    for i in range(SPOKES):
        a=2*math.pi*i/SPOKES-math.radians(92.5); p,q=pt(r1,a),pt(r0,a+math.radians(SWEEP)); d=unit(p-q); w=np.cross(V3(1,0,0),d); C=[]
        for c,x,h,dp in((q,x_hub,.0048*k,.026),(p,half-.012-deep*.72,.0082*k,.032)):
            C.append([c+V3(x-dp,0,0)-w*h*1.15,c+V3(x-.004,0,0)-w*h,c+V3(x,0,0),c+V3(x-.004,0,0)+w*h,c+V3(x-dp,0,0)+w*h*1.15])
        for l,(va,vb) in enumerate(((1,.02),)):
            for j in range(4):
                v=[C[l][j],C[l][j+1],C[l+1][j+1],C[l+1][j]]; n=unit(np.cross(v[1]-v[0],v[3]-v[0])); want=V3(1,0,0) if j in(1,2) else w*(1 if j==3 else -1); n=n if n@want>0 else -n
                if j in(1,2): u0,u1=((.06,.5),(.5,.94))[j-1]; add(L,v,[unit(n+V3(.6,0,0))]*4,[box(skin.SPOKE,u,z) for u,z in((u0,va),(u1,va),(u1,vb),(u0,vb))],0)
                else: add(L,v,[n]*4,[SW('dim')]*4,0)
    # the hub: a ring, a well, the centre nut
    n=len(L); hub=lambda z,y:px(skin.HUB[0]+z/(rim*.29)*skin.HUB[2]*.97,skin.HUB[1]+y/(rim*.29)*skin.HUB[2]*.97)
    turn([(x_hub-.034,rim*.29),(x_hub+.001,rim*.285),(x_hub+.005,rim*.255),(x_hub-.002,rim*.195),(x_hub-.020,rim*.180),(x_hub-.020,0)],lambda l,k:(0,0),0,HUB_SEG,crease=.8)
    for t in L[n:]: t.U=[hub(p[2],p[1]) for p in t.P]
    # the brake disc, in the dark behind
    x=half-deep-.062; r=rim*.80; n=len(L); turn([(x-.022,r),(x,r),(x,0)],lambda l,k:(0,0),1,DISC_SEG)
    for t in L[n:]: t.U=[px(skin.BRAKE[0]+p[2]/r*skin.BRAKE[2]*.99,skin.BRAKE[1]+p[1]/r*skin.BRAKE[2]*.99) for p in t.P]
    turn([(x-.026,rim*.93),(x-.026,0)],lambda l,k:SW('dark'),1,DISC_SEG)
    for t in L:
        for v in(*t.P,*t.N): v[0]*=side
    return L
def far(M):
    """the far models' wheels go on showing the car's wheel picture, where it is now"""
    G=[]
    for t in M.triangles:
        q=[uvpx(u) for u in t[5:8]]
        for old,new in((skin.WHEEL_OLD,skin.WHEEL),(skin.BLACK_OLD,skin.BLACK)):
            if all(old[0]-1<=x<=old[2]+1 and old[1]-1<=y<=old[3]+1 for x,y in q): q=[(new[0]+(x-old[0])/(old[2]-old[0])*(new[2]-new[0]),new[1]+(y-old[1])/(old[3]-old[1])*(new[3]-new[1])) for x,y in q]; t=(*t[:5],*[tuple(px(*v)) for v in q]); break
        G.append(t)
    M.triangles[:]=G
def build(source):
    e=D.entries(source); M=m.parse_fce(e['car.fce']); assert len(M.parts)==13 and M.parts[0].triangles==1240,'not the car as it came'
    B=[T(P,[n if np.isfinite(n).all() else V3(0,1,0) for n in N],U,f) for P,N,U,_,f in D.tris(M,M.parts[0])]; cover=np.zeros((S,S),'u1')
    for i in(0,5):
        for t in D.tris(M,M.parts[i]): cv2.fillPoly(cover,[np.round(uvpx(t[2])).astype(int)],1)
    B=vents(arches(B)); W=[]
    for i in range(1,5):
        Q=np.array([p for P,*_ in D.tris(M,M.parts[i]) for p in P]); lo,hi=Q.min(0),Q.max(0); o=M.parts[i].origin; R=(hi[2]-lo[2])/2*.990; w=wheel(R,(hi[0]-lo[0])/2,1 if o[0]>0 else -1,DEEP[i>2])
        for t in w: t.P=[v+np.array(o) for v in t.P]
        D.orient(w,-1); W.append(w)
    print('  wheels          ',[len(w) for w in W]); far(M); return M,B,W,cover
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); e=D.entries(a.source); tga=e['car00.tga']; M,B,W,cover=build(a.source); fce=bytearray(D.pack(M,B,W,a.source,([],[(0,0,0)]*2))); fce[0x34:0xF8]=e['car.fce'][0x34:0xF8]      # its lamps' glow stays
    fce=bytes(fce); n=struct.unpack_from('<I',fce,4)[0]; fce+=bytes(max(0,n*0x84+0x1f04-len(fce))); (out/'car.fce').write_bytes(fce)
    hd,small=skin.make(Image.open(io.BytesIO(tga)).convert('RGBA'),cover); hd.save(out/'car00-hd.png'); small=skin.tga_of(small,tga); assert len(small)==len(tga); (out/'car00.tga').write_bytes(small)
    pipes=Path(a.source)/'exhausts.json'
    if pipes.exists(): (out/'exhausts.json').write_bytes(pipes.read_bytes())
    print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        (car/'car00-hd.png').write_bytes((out/'car00-hd.png').read_bytes()); print('installed in %s'%car)
if __name__=='__main__': main()
