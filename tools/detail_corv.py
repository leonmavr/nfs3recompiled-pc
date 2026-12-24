#!/usr/bin/env python3
"""The Corvette (corv) in detail: its own model with more in it, and its texture at 2048.

    python3 tools/detail_corv.py FROM OUT            # FROM: the original's car.viv and car00.tga
    python3 tools/detail_corv.py FROM OUT --badge emblem.png
    python3 tools/detail_corv.py build/car-backups/corv-orig-model OUT --install

FROM is a folder with the game's own car.viv; OUT gets car.fce, car00.tga (256,
what the game reads) and car00-hd.png (2048, what NFS_CAR_SKINS draws).
--install puts the three in gamedata/carmodel/corv, the first two in its car.viv
too.  Start from the original always, never from a car made here.

Needs numpy, Pillow, opencv-python, pycairo, shapely (2.1), trimesh, rtree and
matplotlib (the letters' outlines).  TECHNICAL.md, "The Corvette in detail", has
how each part is made and the numbers; tools/detail_corv_skin.py draws the texture.
"""
import argparse
import collections
import math
import struct
import sys
from pathlib import Path

import numpy as np
import shapely
import trimesh
from shapely.geometry import Point, Polygon

sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv_skin as skin
from car_perf import bigf_entries, replace_archive_entry

def entries(folder):
    """The files in a car's archive, by name."""
    data=(Path(folder)/'car.viv').read_bytes(); return {n.lower():data[o:o+s] for n,o,s in bigf_entries(data)}
def tris(M,p):
    V=np.array(M.vertices[p.first_vertex:p.first_vertex+p.vertices])+p.origin
    N=np.array(M.normals[p.first_vertex:p.first_vertex+p.vertices]); N/=np.maximum(np.linalg.norm(N,axis=1,keepdims=True),1e-9)
    out=[]
    for t in M.triangles[p.first_triangle:p.first_triangle+p.triangles]:
        i=list(t[1:4])
        if max(i)<len(V): out.append((V[i],N[i],np.array(t[5:8]),t[0],t[4]))
    return out
def unit(v): return v/max(np.linalg.norm(v),1e-9)
CAR='corv'
SPLIT_EPS=.0045; SPLIT_PASSES=3; SHADE_DEG=30; SHADE_LEN=.22; DISP_CAP=.10
MERGE_DEG=65; CORNER_DEG=55
TYRE_SEG=32; EXH_SEG=14
BULGE=.012; LINE_BULGE=.022; LINE_EPS=.0014; LIMIT=.016   # metres: a surface edge's, an outline's, the hard limit
WC=(897,256)                                   # wheel picture's centre, px of the 1024 view
def px(x,y): return np.array([x/1024,1-y/1024])
def uvpx(u): return np.asarray(u)*[1024,-1024]+[0,1024]
class T:                                        # a triangle
    __slots__=('P','N','U','f')
    def __init__(s,P,N,U,f): s.P=[np.array(p,float) for p in P]; s.N=[np.array(unit(np.asarray(n,float))) for n in N]; s.U=[np.asarray(u,float) for u in U]; s.f=f
k3=lambda v:tuple(np.round(v,4)+0.)
ang=lambda a,b:math.degrees(math.acos(max(-1,min(1,float(a@b)))))

def merge_normals(L):
    """one normal where a chart seam split a rounded corner in two"""
    g=collections.defaultdict(list)
    for t in L:
        for i in range(3): g[(k3(t.P[i]),t.f)].append((t,i))
    new=[]
    for v in g.values():
        cl=[]
        for t,i in v:
            for c in cl:
                if ang(c[0][0].N[c[0][1]],t.N[i])<MERGE_DEG: c.append((t,i)); break
            else: cl.append([(t,i)])
        for c in cl:
            d={k3(t.N[i]):t.N[i] for t,i in c}; n=unit(sum(d.values())); new+=[(t,i,n) for t,i in c]
    for t,i,n in new: t.N[i]=n

def refine(L,k,near):
    E=collections.defaultdict(list); pos={}
    for t in L:
        for i in range(3):
            a,b=t.P[i],t.P[(i+1)%3]; pos[k3(a)]=a
            e=b-a; na,nb=t.N[i],t.N[(i+1)%3]
            E[frozenset((k3(a),k3(b)))].append((t.f,-(e@na*na-e@nb*nb)/8,ang(na,nb)))
    feat={e for e,l in E.items() if len(l)==1 or len({x[0] for x in l})>1}
    adj=collections.defaultdict(list)
    for e in feat:
        a,b=tuple(e); adj[a].append(b); adj[b].append(a)
    def tan(a,b):                               # direction at a, going to b, along the feature line
        d=unit(pos[b]-pos[a]); o=[x for x in adj[a] if x!=b]
        if len(o)!=1: return d
        q=unit(pos[a]-pos[o[0]])
        return unit(d+q) if ang(d,q)<CORNER_DEG else d
    mid={}
    for e,l in E.items():
        a,b=tuple(e); ln=np.linalg.norm(pos[a]-pos[b])
        if e in feat: d=ln/8*(tan(a,b)+tan(b,a))
        else: d=np.mean([x[1] for x in l],0)
        s=np.linalg.norm(d); most=(LINE_BULGE if e in feat else BULGE)/3**k
        if s>most: d*=most/s; s=most
        if s>DISP_CAP*ln: d*=DISP_CAP*ln/s
        if s>(LINE_EPS if e in feat else SPLIT_EPS) or (ln>SHADE_LEN and max(x[2] for x in l)>SHADE_DEG): mid[e]=(pos[a]+pos[b])/2+d
    if mid:                                     # never further than LIMIT from the game's own surface
        ks=list(mid); q=np.array([mid[e] for e in ks]); c,ds,_=near(q)
        for e,p,o,x in zip(ks,q,c,ds):
            if x>LIMIT: mid[e]=o+(p-o)*LIMIT/x
    out=[]
    for t in L:
        m=[mid.get(frozenset((k3(t.P[i]),k3(t.P[(i+1)%3])))) for i in range(3)]
        n=sum(x is not None for x in m)
        if n==0: out.append(t); continue
        V=[(t.P[i],t.N[i],t.U[i]) for i in range(3)]
        W=[None if m[i] is None else (m[i],unit(t.N[i]+t.N[(i+1)%3]),(t.U[i]+t.U[(i+1)%3])/2) for i in range(3)]
        def add(*v): out.append(T(*zip(*v),t.f))
        if n==3: add(V[0],W[0],W[2]);add(W[0],V[1],W[1]);add(W[2],W[1],V[2]);add(W[0],W[1],W[2])
        elif n==1:
            i=[j for j in range(3) if m[j] is not None][0]; add(V[i],W[i],V[(i+2)%3]); add(W[i],V[(i+1)%3],V[(i+2)%3])
        else:
            i=[j for j in range(3) if m[j] is None][0]   # edge i..i+1 is whole
            a,b,c=V[i],V[(i+1)%3],V[(i+2)%3]; x,y=W[(i+1)%3],W[(i+2)%3]
            add(x,c,y)
            if np.linalg.norm(a[0]-x[0])<np.linalg.norm(b[0]-y[0]): add(a,b,x);add(a,x,y)
            else: add(a,b,y);add(b,x,y)
    return out

def ell(cx,cy,rx,ry,n=18): return [(cx+rx*math.cos(2*math.pi*i/n),cy+ry*math.sin(2*math.pi*i/n)) for i in range(n)]
class Inset:
    def __init__(s,name,poly,depth,rings=(),where=None,uv=None,wall=None,seam=None,axis=0): s.uv=uv; s.wall=wall; s.seam=seam; s.axis=axis; s.name=name;s.R=poly if hasattr(poly,'geom_type') else Polygon(poly);s.d=depth;s.rings=[Polygon(r) for r in rings];s.where=where; s.proj=s.push=s.pick=None     # or: the plane it is drawn on (a point to 2-D, in mm), the way in, which triangles
def lamp(name,cx,cy,rx,ry,wall,crown):
    def d(p): r=math.hypot((p[0]-cx)/rx,(p[1]-cy)/ry); return wall+(crown-wall)*(1-min(1,r)**2)
    return Inset(name,ell(cx,cy,rx,ry),d,[ell(cx,cy,rx*.55,ry*.55,10)],lambda P:P[2]<-1.9)
COVE=(280,625,.030)
INSETS=[lamp('tail lamp outer',407,632,55,29,.022,.006),lamp('tail lamp inner',538,632,56,29,.022,.006),
 Inset('grille slot',[(422,327),(430,303),(520,298),(640,296),(652,303),(640,316),(530,325)],lambda p:.035,where=lambda P:P[2]>1.8),
 Inset('brake duct',[(343,270),(352,254),(372,249),(448,249),(452,264),(400,268)],lambda p:.03,where=lambda P:P[2]>1.8),
 Inset('side cove',[(278,824),(290,798),(312,759),(450,763),(625,771),(625,819),(500,815),(440,832),(380,838),(300,832)],
       lambda p:COVE[2]*max(0,min(1,(COVE[1]-p[0])/(COVE[1]-COVE[0]))),where=lambda P:abs(P[0])>.9),
 Inset('door handle',ell(637,897,25,12,12),lambda p:.012,where=lambda P:abs(P[0])>.9)]

# ---- the letters across the tail and the badge on the nose: flat, cut into the skin, with a picture space of their own
TEXT='CORVETTE'; TEXT_AT=(761.3,631); TEXT_M=(.00226,.00275); LETTER=(.056,.043,.016)   # px; metres a px, across and up; width, height, gap in metres
NOSE=(7.8,681.3); NOSE_M=(.0036,.0075); EMBLEM_WIDTH=.18; EMBLEM_RAISED=.003   # px of the hood's chart; metres a px, across and along; metres
def letters():
    from matplotlib.textpath import TextPath; from matplotlib.font_manager import FontProperties
    from shapely.ops import unary_union
    fp=FontProperties(family='DejaVu Sans',weight='bold'); n=len(TEXT); w,h,gap=LETTER; tot=n*w+(n-1)*gap
    sw=px(*skin.SWATCH['letter'])
    for i,ch in enumerate(TEXT):
        polys=[Polygon(p) for p in TextPath((0,0),ch,size=100,prop=fp).to_polygons(closed_only=True) if len(p)>3]
        polys.sort(key=lambda p:-p.area); g=polys[0]
        for q in polys[1:]: g=g.difference(q) if polys[0].contains(q) else g.union(q)
        x0,y0,x1,y1=g.bounds; X0=-tot/2+i*(w+gap); sg=1 if X0+w/2>0 else -1
        g=shapely.transform(g,lambda a:np.c_[TEXT_AT[0]-np.abs(X0+(a[:,0]-x0)/(x1-x0)*w)/TEXT_M[0],TEXT_AT[1]+((a[:,1]-y0)/(y1-y0)-.5)*h/TEXT_M[1]]).simplify(.28).buffer(0)
        yield Inset('letter '+ch,g,None,where=lambda P,sg=sg:P[2]<-1.9 and P[0]*sg>-1e-3,uv=lambda p:sw)
def badge(outline,size):
    """The nose's emblem: its own outline cut into the skin, half a side of the car, raised a little."""
    X,Y,W,H=skin.EMBLEM_AT; w,h=size; cx=w/2; mm=EMBLEM_WIDTH/w           # the picture's px: outline, size
    k=min(W/w,H/h); chrome=px(*skin.SWATCH['chrome'])
    for sg in(-1,1):                                                      # the car's right is on the left from ahead
        half=outline.intersection(shapely.box(-9,-9,cx,h+9) if sg>0 else shapely.box(cx,-9,w+9,h+9))
        R=shapely.transform(half,lambda a:np.c_[NOSE[0]+np.abs(a[:,0]-cx)*mm/NOSE_M[0],NOSE[1]+(a[:,1]-h/2)*mm/NOSE_M[1]]).buffer(0)
        uv=lambda p,sg=sg:px(X+(cx-sg*(p[0]-NOSE[0])*NOSE_M[0]/mm-w/2)*k,Y+(p[1]-NOSE[1])*NOSE_M[1]/mm*k)
        yield Inset('emblem',R,lambda p:-EMBLEM_RAISED,where=lambda P,sg=sg:P[2]>1.8 and P[1]>-.2 and P[0]*sg>-1e-3,uv=uv,wall=chrome,seam=NOSE[0])
def inset(L,I,only=False):
    out=[];walls=[];floor=[];bd=I.R.boundary; flat=I.d is None
    for t in L:
        q=np.array([I.proj(p) for p in t.P] if I.proj else [uvpx(u) for u in t.U]); tri=Polygon(q)
        if t.f!=0 or tri.area<1e-6 or (I.pick and not I.pick(t)) or (I.where and not all(I.where(p) for p in t.P)) or not tri.intersects(I.R) or tri.intersection(I.R).area<1e-3: out.append(t); continue
        A=np.array([q[1]-q[0],q[2]-q[0]]).T; Ai=np.linalg.inv(A)
        def vert(p):
            s,r=Ai@(np.array(p)-q[0]); w=(1-s-r,s,r)
            return sum(a*b for a,b in zip(w,t.P)),unit(sum(a*b for a,b in zip(w,t.N))),sum(a*b for a,b in zip(w,t.U))
        sgn=np.sign(np.linalg.det(A))
        def tris(g):
            for h in getattr(g,'geoms',[g]):
                if h.geom_type!='Polygon' or h.area<1e-3: continue
                for c in shapely.constrained_delaunay_triangles(h).geoms:
                    p=list(c.exterior.coords)[:3]
                    if c.area<1e-4: continue
                    if (c.exterior.is_ccw)!=(sgn>0): p=p[::-1]
                    yield p
        for p in tris(tri.difference(I.R)): out.append(T(*zip(*[vert(x) for x in p]),t.f))
        g=tri.intersection(I.R); parts=[]
        for r in I.rings: parts.append(g.intersection(r)); g=g.difference(r)
        for h in parts+[g]:
            for p in tris(h):
                v=[vert(x) for x in p]
                if flat: floor.append(T([x[0] for x in v],[x[1] for x in v],[I.uv(np.array(x)) for x in p],t.f)); continue
                f=[(a-n*I.d(x) if I.push is None else a+I.push*I.d(x),n,I.uv(np.array(x)) if I.uv else u) for (a,n,u),x in zip(v,p)]
                floor.append(T(*zip(*f),t.f))
                for i in range(3):
                    a,b=i,(i+1)%3
                    if all(bd.distance(Point(z))<1e-3 for z in(p[a],p[b],((p[a][0]+p[b][0])/2,(p[a][1]+p[b][1])/2))) and max(abs(I.d(p[a])),abs(I.d(p[b])))>5e-4 and not (I.seam and max(abs(p[a][I.axis]-I.seam),abs(p[b][I.axis]-I.seam))<.02):
                        e=v[b][0]-v[a][0]; nn=unit(np.cross(v[a][1] if I.push is None else I.push,e))   # into the recess
                        if nn@(sum(x[0] for x in v)/3-v[a][0])<0: nn=-nn
                        if I.d(p[a])<0: nn=-nn              # raised: its sides look out
                        ua,ub=(v[a][2],v[b][2]) if I.wall is None else (I.wall,I.wall); A0,B0,A1,B1=(v[a][0],nn,ua),(v[b][0],nn,ub),(f[a][0],nn,ua),(f[b][0],nn,ub)
                        for w in((A0,B0,B1),(A0,B1,A1)):
                            if np.linalg.norm(np.cross(w[1][0]-w[0][0],w[2][0]-w[0][0]))<1e-8: continue
                            walls.append(T(*zip(*w),t.f))
    # the floor's own normals
    if only: return floor
    if flat: print('  %-16s %d'%(I.name,len(floor))); return out+floor
    acc=collections.defaultdict(lambda:np.zeros(3))
    for t in floor:
        fn=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]); fn=fn if fn@t.N[0]>0 else -fn
        for p in t.P: acc[k3(p)]+=fn
    for t in floor: t.N=[unit(acc[k3(p)]) for p in t.P]
    print('  %-16s floor %d walls %d'%(I.name,len(floor),len(walls)))
    orient(walls,-1); return out+floor+walls

# ---- the pop-up lamps: the cover itself, raised about its rear edge, over a face with the lamps
LID_RISE=.125; LID_CLEAR=.006; LID_FROM=.3; LID_TILT=0.        # metres: its front edge up, all of it off the skin, how far from the car's middle its skin starts; the front's droop towards the outside, metres a metre
LID_HINGE=((252,609),(162,621)); LID_FACE=((151,664),(256,648))   # px of the hood's chart: the hinge's ends; the face's, inner and outer
def curve(p,n=4):
    """points along a closed outline of the texture's (skin.spline's curve)"""
    p=p[:-1] if p[0]==p[-1] else p; o=[]; N=len(p)
    for i in range(N):
        a,b,d,e=(np.array(p[(i+k)%N],float) for k in(-1,0,1,2)); c1,c2=b+(d-a)/6,d-(e-b)/6
        for j in range(n): t=j/n; o.append(tuple((1-t)**3*b+3*t*(1-t)**2*c1+3*t*t*(1-t)*c2+t**3*d))
    return o
def popups(L):
    """(the two lamps' triangles, each lamp's middle), from the smooth body: their covers are cut out of its skin"""
    ring=Polygon(curve(skin.LID,3)); out=[]; mids=[]; x0,y0,x1,y1=skin.LAMP_FACE; side=px(*skin.SWATCH['pod'])
    for sg in(-1,1):
        near=[t for t in L if t.f==0 and all(p[2]>1.5 and p[0]*sg>LID_FROM for p in t.P)]; put={}
        def at(q):                               # the skin's point and normal at a px of the chart
            for t in near:
                Q=np.array([uvpx(u) for u in t.U]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
                if abs(np.linalg.det(A))<1e-6: continue
                s,r=np.linalg.solve(A,np.array(q)-Q[0])
                if min(s,r,1-s-r)>-1e-3: return t.P[0]*(1-s-r)+t.P[1]*s+t.P[2]*r
            raise ValueError('the lamp cover is off the hood at %s'%(q,))
        a,b=at(LID_HINGE[0]),at(LID_HINGE[1]); ax=unit(b-a); reach=max(np.linalg.norm(np.cross(at(q)-a,ax)) for q in LID_FACE)
        th=math.asin(LID_RISE/reach)
        if np.cross(ax,np.array([0,0,1.]))[1]<0: th=-th
        rot=lambda v:v*math.cos(th)+np.cross(ax,v)*math.sin(th)+ax*(ax@v)*(1-math.cos(th)); lift=lambda p:a+rot(p-a)+np.array([0,LID_CLEAR-LID_TILT*max(0,abs(p[0])-abs(b[0]))*min(1,np.linalg.norm(np.cross(p-a,ax))/reach),0])
        lid=inset(near,Inset('lamp cover',ring,lambda p:0.,where=lambda P:True),only=True); edge=collections.Counter()
        for t in lid:
            for i in range(3): edge[frozenset((k3(t.P[i]),k3(t.P[(i+1)%3])))]+=1; put[k3(t.P[i])]=t.P[i],uvpx(t.U[i])
        rim=[tuple(e) for e,n in edge.items() if n==1 and len(e)==2]; mid=np.mean([v[0] for v in put.values()],0)
        # the face's edges: the rim's between the two corners, going by the angle round the cover's middle
        c=np.mean([v[1] for v in put.values()],0); an=lambda q:math.atan2(q[1]-c[1],q[0]-c[0]); f0,f1=an(LID_FACE[1]),an(LID_FACE[0]); span=(f1-f0)%(2*math.pi)
        inface=lambda q:(an(q)-f0)%(2*math.pi)<=span+1e-6
        face=[]; walls=[]
        for A,B in rim:
            (pa,qa),(pb,qb)=put[A],put[B]; (face if inface((qa+qb)/2) else walls).append((pa,qa,pb,qb))
        order=sorted(face,key=lambda e:(an((e[1]+e[3])/2)-f0)%(2*math.pi)); run=0; tot=sum(np.linalg.norm(e[0]-e[2]) for e in order); new=[]; nrm=collections.defaultdict(lambda:np.zeros(3))
        def quad(pa,pb,ua,ub,smooth):
            low=lambda p:p-np.array([0,.012,0]); P=[low(pa),low(pb),lift(pb),lift(pa)]; n=unit(np.cross(P[1]-P[0],P[3]-P[0])); n=n if n@((pa+pb)/2-mid)>0 else -n
            for t in(((0,1,2)),((0,2,3))): new.append((T([P[i] for i in t],[n]*3,[(ua[0],ub[0],ub[1],ua[1])[i] for i in t],0),smooth,[k3((pa,pb,pb,pa)[i]) for i in t]))
            for p in(pa,pb): nrm[smooth,k3(p)]+=n
        for pa,qa,pb,qb in order:                # from the outer corner to the inner
            if (an(qa)-an(qb))%(2*math.pi)<math.pi: pa,qa,pb,qb=pb,qb,pa,qa
            l=np.linalg.norm(pa-pb); ua,ub=[px(x1-(x1-x0)*v/tot,y1) for v in(run,run+l)]; run+=l; up=px(0,y0)-px(0,y1)
            quad(pa,pb,(ua,ua+up),(ub,ub+up),1)
        for pa,qa,pb,qb in walls: quad(pa,pb,(side,side),(side,side),2)
        for t,g,ks in new: t.N=[unit(nrm[g,k]) for k in ks]
        W=[t for t,_,_ in new]; orient(W,-1)
        lid=[T([lift(p) for p in t.P],[rot(n) for n in t.N],t.U,0) for t in lid]; out+=lid+W
        F=[t for t,g,_ in new if g==1]; m0=np.mean([p for t in F for p in t.P],0); n0=unit(sum(t.N[0] for t in F)); mids.append(m0+n0*.012)
    print('  pop-up lamps     %d'%len(out)); return out,mids
def orient(L,ref):                              # the game's winding: same side as the originals'
    for t in L:
        fn=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0])
        if (fn@sum(t.N))*ref<0: t.P.reverse();t.N.reverse();t.U.reverse()

def wheel(R0,half,side):
    """R0: the old 10-gon's corner radius. Local: x along side, y up, z ahead."""
    R=R0*math.sqrt(math.sin(math.radians(36))/math.radians(36)); s=R0/.3705
    m=.000728*s; L=[]                            # metres a px of the 16x wheel picture
    cone=lambda r:(-.0885*(1-r/R0))+half         # the old face's dish
    black=px(*skin.SWATCH['rubber'])
    bx,by,br=skin.BRAKE; disc=lambda z,y:px(bx+z/(.195*s)*br,by-y/(.195*s)*br)
    tx0,ty0,tx1,ty1=skin.TREAD
    def uvp(z,y): return px(*WC)+np.array([z,y])*(.1243/R0)
    def ring(p,q,na,nb,U,f=1,seg=TYRE_SEG):
        for i in range(seg):
            c=[]
            for (x,r),n,j in((p,na,i),(q,nb,i),(q,nb,i+1),(p,na,i+1)):
                a=2*math.pi*j/seg; cy,cz=math.sin(a),math.cos(a)
                c.append((np.array([x,r*cy,r*cz]),unit(np.array([n[0],n[1]*cy,n[1]*cz])),U(r*cz,r*cy) if callable(U) else U))
            if p[1]>1e-6: L.append(T(*zip(c[0],c[1],c[3]),f))
            if q[1]>1e-6: L.append(T(*zip(c[1],c[2],c[3]),f))
    lip=.297*s
    ring((-half,0),(-half,R-.03),(-1,0),(-1,.2),black)
    ring((-half,R-.03),(-half+.03,R),(-1,.2),(-.2,1),black)
    ring((-half+.03,R),(half-.034,R),(-.1,1),(.15,1),black)
    for i in range(TYRE_SEG):                    # the tread, a piece of its strip a segment
        for t in L[-2*TYRE_SEG+2*i:len(L)-2*TYRE_SEG+2*i+2]:
            a=[math.atan2(p[1],p[2])%(2*math.pi) for p in t.P]; f=[(x-2*math.pi*i/TYRE_SEG+.5)%(2*math.pi)-.5 for x in a]
            t.U=[px(tx0+(tx1-tx0)*(.1+.2*q/(2*math.pi/TYRE_SEG)+.2*(i%3)),ty0+(ty1-ty0)*(p[0]+half-.03)/(2*half-.064)) for q,p in zip(f,t.P)]
    ring((half-.034,R),(half-.006,R-.016),(.15,1),(.8,.7),black)
    ring((half-.006,R-.016),(half-.004,lip),(.8,.7),(1,-.1),black)
    ring((half-.004,lip),(half-.007,lip-.010),(1,.1),(.9,-.5),uvp)
    face_r=.272*s
    ring((half-.007,lip-.010),(cone(face_r),face_r),(.7,-.7),(.7,-.7),uvp)
    # openings and hub well, measured on the wheel picture
    O=[(355,-27),(362,-13),(362,0),(362,13),(355,27),(290,26.5),(235,22),(200,13),(184,0),(200,-13),(235,-22),(290,-26.5)]
    pol=lambda r,a:(r*math.cos(math.radians(a)),r*math.sin(math.radians(a)))
    holes=[[pol(r*m,a+72*k) for r,a in O] for k in range(5)]
    hub=[pol(146*m,36+72*k+d) for k in range(5) for d in(-9,9)]
    circ=[pol(face_r,360*i/TYRE_SEG) for i in range(TYRE_SEG)]
    face=Polygon(circ,[*holes,hub]); fn=np.array([1,0,0.])
    def fv(p,depth=0,n=None):
        r=math.hypot(*p); d=.0885/R0
        return np.array([cone(r)-depth,p[1],p[0]]),(unit(np.array([1,-d*p[1]/max(r,1e-6),-d*p[0]/max(r,1e-6)])) if n is None else n),uvp(p[0],p[1])
    def flat(poly,depth):
        for c in shapely.constrained_delaunay_triangles(poly).geoms: L.append(T(*zip(*[fv(p,depth) for p in list(c.exterior.coords)[:3]]),1))
    flat(face,0)
    def wall(loop,depth,U):
        cx=np.mean(loop,0)
        for a,b in zip(loop,loop[1:]+loop[:1]):
            e=np.array(b)-a; n2=np.array([-e[1],e[0]]); n2=n2 if n2@(cx-a)>0 else -n2
            n=unit(np.array([0,n2[1],n2[0]])); q=[fv(a,0,n),fv(b,0,n),fv(b,depth,n),fv(a,depth,n)]
            q=[(p,nn,uvp(*(np.array(w)*(1 if U is None else 1)+(0 if U is None else n2/np.linalg.norm(n2)*U))) ) for (p,nn,_),w in zip(q,(a,b,b,a))]
            L.append(T(*zip(q[0],q[1],q[2]),1)); L.append(T(*zip(q[0],q[2],q[3]),1))
    for h in holes: wall(h,.045,-.006*s)          # the spoke's side takes the spoke's own metal
    wall(hub,.014,.004); flat(Polygon(hub),.014)
    back=half-.115; ring((back,0),(back,.27*s),(1,0),(1,0),black,seg=16)
    ring((back+.02,.10*s),(back+.02,.195*s),(1,0),(1,0),disc,seg=20)   # brake disc
    ring((back,.29*s),(half-.03,.275*s),(.2,-1),(.2,-1),black,seg=20)          # rim barrel
    for t in L:
        for a in(t.P,t.N):
            for v in a: v[0]*=side
    return L

def exhausts():
    L=[]
    for cx in(.322,.140,-.140,-.322):
        c=np.array([cx,-.318,-2.186]); ax=np.array([0,0,-1.]); rx,ry=.066,.036
        def ring(z0,k0,z1,k1,sg,U,cap=False):
            for i in range(EXH_SEG):
                q=[]
                for z,k,j in((z0,k0,i),(z1,k1,i),(z1,k1,i+1),(z0,k0,i+1)):
                    a=2*math.pi*j/EXH_SEG; n=np.array([math.cos(a)/rx,math.sin(a)/ry,0]); n=unit(n)*sg if sg else ax
                    q.append((c+ax*z+[rx*k*math.cos(a),ry*k*math.sin(a),0],n,U))
                L.append(T(*zip(q[0],q[1],q[2]),1)); 
                if k0>0: L.append(T(*zip(q[0],q[2],q[3]),1))
        chrome=px(*skin.SWATCH['chrome']); dark=px(*skin.SWATCH['dark'])
        ring(-.05,1,.045,1,1,chrome); ring(.045,1,.045,.84,0,chrome); ring(.045,.84,-.02,.84,-1,dark); ring(-.02,0,-.02,.84,0,dark)
    return L

def build(source,emblem=None):
    M=m.parse_fce(entries(source)['car.fce']); high=[p for p in M.parts if p.lod=='high' and 'light' not in p.name.lower()]; G=[tris(M,p) for p in high]; parts=[[T(P,N,U,fl) for P,N,U,pg,fl in g] for g in G]
    s=[np.sign(np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0])@sum(t.N)) for t in parts[0]]; ref=np.sign(sum(s)); print('winding',ref,sum(x!=ref for x in s))
    card=lambda t:t.f==1 and all(abs(abs(p[0])-1.05)<.0045 and p[1]<-.33 for p in t.P)
    C=[t for t in parts[0] if card(t)]; B=[t for t in parts[0] if not card(t)]; print('card',len(C)); merge_normals(B)
    old=trimesh.Trimesh(np.array([p for t in parts[0] if not card(t) for p in t.P]),np.arange(3*(len(parts[0])-len(C))).reshape(-1,3),process=False)
    near=lambda q:trimesh.proximity.closest_point(old,q)
    for k in range(SPLIT_PASSES): B=refine(B,k,near); print('pass',k,len(B))
    H,mids=popups(B)
    for I in [*INSETS,*letters(),*(badge(*emblem) if emblem else ())]: B=inset(B,I)
    for t in B:                                 # the painted tips go dark: the tips are real now
        q=np.array([uvpx(u) for u in t.U])
        if t.f==1 and q[:,0].min()>460 and q[:,0].max()<765 and q[:,1].max()<232: t.U=[px(*skin.SWATCH['dark'])]*3
    X=exhausts(); orient(X,ref); B=B+X+C
    W=[]
    for p,g in zip(M.parts[1:5],parts[1:5]):
        Q=np.concatenate([t.P for t in g]); lo,hi=Q.min(0),Q.max(0); R0=(hi[2]-lo[2])/2; c=(lo+hi)/2; side=1 if c[0]>0 else -1
        w=wheel(R0,(hi[0]-lo[0])/2,side)
        ctr=np.array([c[0],(np.array(p.origin)[1]),(np.array(p.origin)[2])])
        for t in w: t.P=[v+ctr for v in t.P]
        orient(w,ref); W.append(w)
    return M,B,W,(H,mids)
def pack(M,B,W,source,lamps):
    e=entries(source)['car.fce']
    V=[];N=[];Ts=[];PS=[];F=[]
    for i,p in enumerate(M.parts):
        fv,ft=len(V),len(Ts)
        new={0:B,1:W[0],2:W[1],3:W[2],4:W[3]}.get(i,lamps[0] if p.name.endswith('headlights') else None)
        if new is None:                         # medium, small, tiny, headlights: as they were
            V+=M.vertices[p.first_vertex:p.first_vertex+p.vertices]; N+=M.normals[p.first_vertex:p.first_vertex+p.vertices]
            for t in M.triangles[p.first_triangle:p.first_triangle+p.triangles]: Ts.append(([x+fv for x in t[1:4]],t[5:8])); F.append(t[4])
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
    b=bytearray(m._pack_fce(e[:m.HEADER_SIZE],V,N,Ts,PS)); at=m.HEADER_SIZE+struct.unpack_from('<I',b,0x18)[0]
    for i,f in enumerate(F): struct.pack_into('<I',b,at+i*0x38+0x1c,f)
    l,g=sorted(lamps[1],key=lambda v:v[0]); struct.pack_into('<6f',b,0x38,*l,*g)   # where the game puts the headlights' glow
    b[0x28:0x34]=e[0x28:0x34]                   # the half size stays the game's
    return bytes(b)

def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--badge',help='a picture for the nose: see-through round it, or on white')
    ap.add_argument('--lines',choices=('doors-hood','all','none'),default='doors-hood',help="which panel gaps to draw: the doors' and the hood's, thin and soft (as it is); every one, sharp; none"); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=entries(a.source)['car00.tga']
    emblem=skin.emblem_of(a.badge) if a.badge else None; M,B,W,H=build(a.source,emblem and emblem[1:]); fce=pack(M,B,W,a.source,H); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,emblem,a.lines); hd.save(out/'car00-hd.png'); small=skin.tga_of(skin.small_of(hd),tga); (out/'car00.tga').write_bytes(small)
    print('%d triangles in the near model'%(len(B)+sum(map(len,W))))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        (car/'car00-hd.png').write_bytes((out/'car00-hd.png').read_bytes()); print('installed in %s'%car)

if __name__=='__main__':
    main()
