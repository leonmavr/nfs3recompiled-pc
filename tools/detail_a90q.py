#!/usr/bin/env python3
"""The Audi 90 quattro IMSA GTO (a90q), a car of its own: the body of the model Leo supplied, in few triangles, in plain paint,
with lamps, nets, vents and wheels of its own, and a 2048 texture.

    python3 tools/detail_a90q.py OUT --model "1989 Audi 90 quattro IMSA GTO.zip" [--lines none]

OUT gets car.fce, car00.tga (256), car00-hd.png (2048, what NFS_CAR_SKINS draws) and exhausts.json; tools/add_a90q.py makes the
car of them.  Half a car is built, the right one, and mirrored; the exhaust, on the right only, comes after.  The model is at the
real car's wheelbase and track, so nothing is stretched.  detail_a90q_skin.py has the texture; the tools are the RX-7's, the
Elise's and the Corvette's.  TECHNICAL.md, "The Audi 90 IMSA GTO".
"""
import argparse, io, json, math, struct, sys, zipfile
from pathlib import Path
import numpy as np, scipy.spatial as ss, trimesh
sys.path.insert(0,str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_lgt1_body as E
import detail_rx7r_body as B
import detail_rx7r as X
import detail_a90q_skin as skin
from detail_corv import T, unit, k3
from detail_rx7r import V3, flat, loft, fan, circle, normal, pocket, mirrored, facing
from shapely.geometry import Polygon, Point, MultiPoint, box
from shapely.ops import unary_union
px=skin.px; SW=lambda n:px(*skin.SWATCH[n]); X.skin=skin; X.SW=SW
UP=.65                                                          # the zip stands on the ground; the game's cars have their middle at 0
COUNT=dict(near=dict(body=1540,wing=128,mirror=26),far=dict(body=430,wing=44,mirror=12))
EDGE=36.; WHEELS=((.8375,-.318,1.196),(.8375,-.318,-1.3415)); TYRE,HALF=.305,.1705
_R={}
def load(path):
    z=zipfile.ZipFile(path)
    for n in z.namelist():
        b=n.rsplit('/',1)[-1]
        if b.startswith('model_') and b.endswith('.obj') and int(b[6:-4]) in(0,2,3,4,8,9,19,34):
            t=trimesh.load(io.BytesIO(z.read(n)),file_type='obj',process=False,force='mesh'); _R[int(b[6:-4])]=E.weld(np.array(t.vertices)*[-1,1,1]-[0,UP,0],np.array(t.faces)[:,::-1])          # the game's space is left-handed
def part(i,pick=None,left=True):
    """half of a model of the zip; left: the car's left one turned over (the right has the exhaust's hole); pick: which of its loose parts, by their corners and size"""
    V,F=_R[i]
    if pick: l=E.comps(V,F); ok=[k for k in np.unique(l) if pick(V[l==k].min(0),V[l==k].max(0),(l[F[:,0]]==k).sum())]; V,F=E.clean(V,F[np.isin(l[F[:,0]],ok)])
    if left: V=V*[-1,1,1]; F=F[:,::-1]
    return B.right(V,F)
def heights(P,smooth=1e-5):
    from scipy.interpolate import RBFInterpolator
    k=np.unique((P[:,:2]/.006).round(),axis=0,return_index=True)[1]; P=P[k]; return RBFInterpolator(P[:,:2],P[:,2],neighbors=min(90,len(P)),smoothing=smooth,kernel='thin_plate_spline')
def mend(V,F,poly,top=False,grid=.03,seam=None,face=.5):
    """a piece of the skin laid again, smooth and whole, over what was in it; poly: its outline from the side (z, y), or from above (z, x); seam: a step in it, from one y to the other; face: how squarely the skin round it looks out"""
    turn=(lambda P:P[:,[1,0,2]]+[1,0,0]) if top else (lambda P:P); W=turn(V); G=F[:,::-1] if top else F; n,_=B.facets(W,G); i=np.unique(G[(n[:,0]>face)&(W[G][...,0].min(1)>.75)]); q=poly.buffer(.06); i=[k for k in i if q.contains(Point(W[k,2],W[k,1])) and not poly.buffer(.002).contains(Point(W[k,2],W[k,1]))]; P=W[i][:,[2,1,0]]; h=heights(P); a,b,c,d=poly.buffer(.01).bounds
    if seam:
        lo,hi=[heights(P[q],1e-3) for q in(P[:,1]<seam[0]-.006,P[:,1]>seam[1]+.010)]; h=lambda g: (lambda t:lo(g)*(1-t)+hi(g)*t)(np.clip((g[:,1]-seam[0])/(seam[1]-seam[0]),0,1))
    g=np.array([(x,y) for x in np.arange(a,c+.01,.012) for y in np.arange(b,d+.01,.004 if seam else .012)]); W,G=B.relay(W,G,poly,np.c_[h(g),g[:,1],g[:,0]],grid)
    return (W[:,[1,0,2]]-[0,1,0],G[:,::-1]) if top else (W,G)
SCOOP=[(-.800,-.055),(-.755,-.062),(-.700,-.085),(-.650,-.108),(-.600,-.116),(-.560,-.121),(-.560,-.129),(-.600,-.134),(-.650,-.142),(-.700,-.163),(-.755,-.186),(-.800,-.190)]          # the intake ahead of the rear wheel, from the side: z, y
VANES=[(1.572,-.322),(1.634,-.252),(1.900,-.252),(1.900,-.484),(1.572,-.484)]; LOUVRE=[(.312,1.366),(.284,1.772),(.540,1.783),(.568,1.377)]          # the bumper's side; the hood's, from above: x, z
def body():
    """the skin in one piece: gaps closed, the drawn or rebuilt parts' places smooth, nothing that is never seen"""
    V,F=part(0,lambda a,b,n:n>2000 and a[1]+UP<.2 or n in(610,446))
    for z0,z1,y0,y1 in((.7475,.824,-.242,-.098),*[(a-.012,b+.012,c-.012,d+.012) for a,b,c,d in skin.HANDLES]): V,F=mend(V,F,box(z0,y0,z1,y1))
    V,F=mend(V,F,box(1.541,-.2385,1.614,-.086),grid=.012,seam=(-.217,-.203),face=.8); V,F=mend(V,F,Polygon([(1.552,-.2385),(1.917,-.2385),(1.917,-.502),(1.552,-.502)]),face=.8)
    V,F=mend(V,F,Polygon([(-.825,-.040),(-.70,-.062),(-.54,-.100),(-.54,-.150),(-.70,-.186),(-.825,-.212)])); V,F=mend(V,F,Polygon([(1.330,.250),(1.330,.605),(1.815,.605),(1.815,.250)]),True)
    n,_=B.facets(V,F); P=V[F]; f=E.seen(np.concatenate([P,P*[-1,1,1]]),np.concatenate([n,n*[-1,1,1]]),1000)[0]; f=f[:len(P)]+f[len(P):]; V,F=E.clean(V,F[f>0]); rims=B.rim(V,F); return (*B.patch(*E.fold(V,F,.006),.12),rims)
def tris(V,F,W,G,col,f=0,edge=EDGE):
    """triangles with the shading of the many; col: a swatch, 'chart', or a way from a point to its place in the picture"""
    N=E.shaded(V,F,W,G,edge); n,_=B.facets(W,G); return [T(W[h],q,[col(p) for p in W[h]] if callable(col) else on_chart(W[h],b) if col=='chart' else [SW(col)]*3,f) for h,q,b in zip(G,N,n)]
def on_chart(P,n): c=skin.chart(n); return [px(*skin.CHART[c](p)) for p in P]
def lay(outline,h,plane,col,f=0,sink=0.,step=.12,out=None,few=.0015):
    """a skin over an outline: its edge, points inside it a step apart, each at the height h gives; plane: which axes the outline is in; out: about where it looks"""
    P=outline if hasattr(outline,'geom_type') else Polygon(outline); P=P.buffer(0).simplify(few); P=max(getattr(P,'geoms',[P]),key=lambda q:q.area); i,j=plane; k=3-i-j; o=np.array(P.exterior.segmentize(step*1.3).coords)[:-1]; a,b,c,d=P.bounds; nx,ny=max(1,round((c-a)/step)),max(1,round((d-b)/step))
    g=[(a+(c-a)*(u+.5)/nx,b+(d-b)*(v+.5)/ny) for u in range(nx) for v in range(ny)]; g=[p for p in g if P.buffer(-step*.30).contains(Point(p))]; A=np.array([*o,*g]); eps=.004; H=h(A); W=np.zeros((len(A),3)); W[:,i]=A[:,0]; W[:,j]=A[:,1]; W[:,k]=H
    M=np.zeros((len(A),3)); M[:,k]=1; M[:,i]=-(h(A+[eps,0])-h(A-[eps,0]))/(2*eps); M[:,j]=-(h(A+[0,eps])-h(A-[0,eps]))/(2*eps); M/=np.linalg.norm(M,axis=1,keepdims=True); M*=np.sign(M@out)[:,None]; W=W-M*sink
    return [T([W[q] for q in t],[M[q] for q in t],[col(W[q]) if callable(col) else SW(col) for q in t],f) for t in ss.Delaunay(A).simplices if P.buffer(1e-6).contains(Point(A[t].mean(0))) and Polygon(A[t]).area>1e-8]
def shadow(V,F,plane,grow=2e-4): i,j=plane; return unary_union([Polygon(V[f][:,[i,j]]).buffer(grow) for f in F])
def picture(b,r,i,j,clamp=True):
    """from a point to a picture b that shows r (low, high of axis i, then of j) of the car"""
    def u(p):
        s,t=(abs(p[i])-r[0])/(r[1]-r[0]) if i==0 else (p[i]-r[0])/(r[1]-r[0]),(p[j]-r[2])/(r[3]-r[2])
        if clamp: s,t=np.clip([s,t],-.004,1.004)
        return px(b[0]+s*(b[2]-b[0]),b[3]-t*(b[3]-b[1]))
    return u
class Surfaces:
    """everything of half a car that is read off the zip, once"""
    def __init__(s):
        s.V,s.F,s.rims=body(); s.wing=part(0,lambda a,b,n:n==2256); s.mirrors=[]; V,F=part(19); l=E.comps(V,F)
        for k in np.unique(l): s.mirrors.append(V[l==k])
        s.screen=part(34,lambda a,b,n:a[0]<-.1 and b[2]>1); s.rear=part(34,lambda a,b,n:a[0]<-.1 and b[2]<-1); s.side=part(34,lambda a,b,n:b[0]<0 or a[0]>0,False); s.band=part(9); s.lamp=part(8); s.duct=part(4,lambda a,b,n:n==30); s.lens=part(2,None,False); s.frame=part(3,lambda a,b,n:n>100,False)
        x,y,z=s.V.T; w=np.ones(len(s.V)); arch=lambda cz:np.abs(np.hypot(y+.318,z-cz)-.360)<.035; w[(arch(1.196)|arch(-1.3415))&(x>.9)&(y>-.5)]=.93; w[(z>1.95)&(y<-.28)]=.95; w[(z<-2.0)&(x>.70)&(y>-.21)]=.96; w[(z<-2.15)&(x<.83)&(np.abs(y+.022)<.115)]=.92; s.weight=w
    def skin(s,level):
        n=COUNT[level]; V,F=s.V,s.F
        W,G=B.thin(V,F,n['body'],s.weight); L=dict(body=tris(V,F,W,G,'chart')); V,F=s.wing; W,G=B.thin(V,F,n['wing']); L['wing']=tris(V,F,W,G,'body')
        L['mirror']=[]
        for q in s.mirrors:
            q=q[np.unique((q/.008).round(),axis=0,return_index=True)[1]]; h=ss.ConvexHull(q); H=h.simplices.copy(); nn=np.cross(q[H[:,1]]-q[H[:,0]],q[H[:,2]]-q[H[:,0]]); w=(nn*h.equations[:,:3]).sum(1)<0; H[w]=H[w][:,::-1]; q,H=E.clean(q,H); W,G=E.simplify(q,H,n['mirror']); g,_=B.facets(W,G); L['mirror']+=[T(W[t],[b]*3,[SW('glass' if b[2]<-.75 and W[t][:,0].min()>.75 else 'satin')]*3,0) for t,b in zip(G,g)]
        return L
def black_ducts(L):
    """the openings beside the tail lamps are black inside"""
    for t in L:
        c=sum(t.P)/3; n=normal(t)
        if .76<c[0]<.935 and -.185<c[1]<.095 and c[2]<-1.95 and (c[2]>-2.155 or n[0]<-.45) and max(p[0] for p in t.P)<.935: t.U=[SW('dark')]*3; t.f=1
    return L
def quarterwise(L,A,Bs,u,f,out): loft(L,A,Bs,u,f,out,closed=False)
def louvre(L):
    """the hood's outlet: a raised frame, a dark hollow, eight slats that rise to the rear and are open behind"""
    up=[t for t in L if normal(t)[1]>.5 and min(p[2] for p in t.P)>.7]; P=np.concatenate([t.P for t in up]); h=heights(P[(P[:,0]<.72)&(P[:,2]>1.1)][:,[0,2,1]]); y=lambda x,z:float(h([[x,z]])[0]); o=LOUVRE; c=np.mean(o,0); grow=lambda k:[tuple(c+(np.array(p)-c)*[1+k/.13,1+k/.205]) for p in o]
    L=pocket(L,'hood outlet',o[::-1],V3(0,-.034,0),(0,2),lambda t:normal(t)[1]>.5 and min(p[2] for p in t.P)>.7,lambda q:SW('dark'),SW('dark')); at=lambda q,d:[V3(x,y(x,z)+d,z) for x,z in q]; new=[]
    a,b,d=at(grow(.014),0),at(grow(.007),.0085),at(o,.0080); mid=V3(c[0],0,c[1]); away=lambda p:(p-mid)*[1,0,1]; loft(new,a,b,SW('body'),0,lambda p:unit(away(p))+V3(0,.8,0),smooth=False); loft(new,b,d,SW('body'),0,lambda p:V3(0,1,0),smooth=False)
    A,B_,C_,D_=[np.array(p) for p in o]; n=8
    e=lambda f,d:at([tuple(B_+(A-B_)*f),tuple(C_+(D_-C_)*f)],d)
    for k in range(n):                                   # a slat: its front lip in the dark, its face, the edge behind
        a,b,d=e((k+.16)/n,.0005),e((k+.34)/n,.0030),e((k+.80)/n,.0095)
        for (p,q),(r,s),col in((a,b,'black'),(b,d,'body')): g=unit(np.cross(q-p,r-p)); flat(new,[p,q,s,r],g if g[1]>0 else -g,SW(col),0)
        w=V3(0,.014,0); flat(new,[d[0],d[1],d[1]-w,d[0]-w],V3(0,0,-1),SW('black'),1)
    X.KEEP.update(id(t) for t in new); return L+new
def side_at(L):
    """the flank's x at a place (z, y)"""
    P=np.concatenate([t.P for t in L if normal(t)[0]>.45]); P=P[P[:,0]>.8]; h=heights(P[:,[2,1,0]]); return lambda z,y:float(h([[z,y]])[0])
def vanes(L,at):
    """the bumper's side outlet: four upright vanes over a dark hollow, each open towards the wheel"""
    L=pocket(L,'side vanes',VANES,V3(-.075,0,0),(2,1),lambda t:normal(t)[0]>.3 and min(p[0] for p in t.P)>.75,lambda q:SW('dark'),SW('dark')); new=[]
    for z0,z1 in((1.644,1.690),(1.714,1.760),(1.784,1.830),(1.854,1.900)):
        q=[(z1,-.484),(z1,-.252),(z0,-.252),(z0,-.484)]; P=[V3(at(z,y)-(.0015 if z==z1 else .016),y,z) for z,y in q]; n=unit(np.cross(P[1]-P[0],P[3]-P[0])); n=n if n[0]>0 else -n; flat(new,P,n,on_chart(P,V3(1,0,0)),0)
        for a,b,w in((P[0],P[1],1),(P[2],P[3],-1)): d=V3(-.024,0,0); flat(new,[a,b,b+d,a+d],V3(0,0,w),SW('body'),0)
    X.KEEP.update(id(t) for t in new); return L+new
def scoop(L):
    """the flank's intake: a ramp that goes in towards the rear, its mouth dark"""
    old=len(L); L=X.cut(L,'scoop',SCOOP,None,(2,1),None,lambda t:normal(t)[0]>.3 and min(p[0] for p in t.P)>.75,lambda q:X.GONE,None); hole=[t for t in L if t.U[0][0]<-5]; L=[t for t in L if t.U[0][0]>=-5]; P=np.concatenate([t.P for t in hole]); near=ss.cKDTree(P[:,[2,1]]).query(SCOOP)[1]; rim=[P[k] for k in near]; new=[]
    deep=lambda z:.050*min(1,max(0,(-.565-z)/.235))**.8; end=[p-V3(deep(p[2]),0,0) for p in rim]; n=len(rim); c=V3(.98,-.125,-.72)
    for i in range(n-1):
        if deep(rim[i][2])+deep(rim[i+1][2])>1e-4: w=c-(rim[i]+rim[i+1])/2; flat(new,[rim[i],rim[i+1],end[i+1],end[i]],unit(V3(0,np.sign(w[1]),.12)),SW('body'),0)
    for i in range(n//2-1): a,b=end[i],end[i+1]; d,e=end[n-1-i],end[n-2-i]; flat(new,[a,b,e,d],unit(V3(1,0,.21)),SW('body') if i else SW('dark'),0)
    flat(new,[rim[0],end[0],end[-1],rim[-1]],V3(0,0,1),SW('dark'),1); X.KEEP.update(id(t) for t in new); print('  scoop            %d'%len(new)); return L+new
def lamp_box(q): return min(p[0] for p in q),max(p[0] for p in q),min(p[1] for p in q),max(p[1] for p in q)
def front(s,far=False):
    """the grille's band with the headlamp's hollow in it, the bulb's bowl, the nets behind the bumper's openings; and the lamp's clear cover"""
    V,F=s.band; W,G=s.lamp; h=heights(np.concatenate([V,W])[:,[0,1,2]]); P=unary_union([shadow(V,F,(0,1)),shadow(W,G,(0,1))]).buffer(.014).buffer(-.002).intersection(box(0,-1,2,1)); P=Polygon(P.exterior); L=lay(P,h,(0,1),picture(skin.STRIP,skin.STRIP_M,0,1),out=V3(0,0,1),sink=.0045,step=.13,few=.002 if not far else .005)
    q=shadow(W,G,(0,1)).buffer(.004).buffer(-.006).simplify(.0016 if not far else .004); q=max(getattr(q,'geoms',[q]),key=lambda g:g.area); o=list(q.exterior.coords)[:-1]; r=lamp_box(o); L=pocket(L,'headlamp',o,V3(0,0,-.050),(0,1),lambda t:normal(t)[2]>.03,picture(skin.BOWL,r,0,1),SW('steel')); cover=lay(q,h,(0,1),picture(skin.LENS,r,0,1),2,.0030,.16,V3(0,0,1)); u=[((x-r[0])/(r[1]-r[0]),(y-r[2])/(r[3]-r[2])) for x,y in o]
    if not far:                                         # the bowl stands in the hollow: a ring, the mirror behind it, the bulb
        x0,y0,x1,y1=skin.BOWL; X_,Y_,R=skin.LAMP; k=(x1-x0)/(r[1]-r[0]); cx,cy=r[0]+(X_-x0)/k,r[3]-(Y_-y0)/((y1-y0)/(r[3]-r[2])); rad=R/k*.92; z=float(h([[cx,cy]])[0]); ax=unit(V3(.10,.04,1)); c=V3(cx,cy,z-.022); at=lambda p,sc=1.:px(X_+(p[0]-cx)/rad*R*sc,Y_-(p[1]-cy)/rad*R*sc); out=lambda p:(p-c)-ax*((p-c)@ax); a,b,d=circle(c,ax,rad,12),circle(c-ax*.026,ax,rad*.42,12),circle(c-ax*.030,ax,rad*.98,12); n=len(L)
        loft(L,d,a,SW('chrome'),0,out); loft(L,a,b,lambda i,j:[at(a[i]),at(a[j]),at(b[j]),at(b[i])],0,lambda p:ax*1.4-unit(out(p))); t=c-ax*.004
        for i in range(12): L.append(T([t,b[i],b[(i+1)%12]],[ax]*3,[at(v) for v in(t,b[i],b[(i+1)%12])],0))
        X.KEEP.update(id(t) for t in L[n:])
    V,F=s.duct; g=heights(V[:,[0,1,2]]); N=[]; q=box(0,-.512,.672,-.300); x0,y0,x1,y1=skin.NET; N+=lay(q,lambda A:g(np.clip(A,[.0,-.499],[.645,-.318]))-.034,(0,1),lambda p:px(x0+p[0]/skin.NET_M*(x1-x0),y1-(p[1]+.512)/skin.NET_M*(x1-x0)),1,0,.17,V3(0,0,1)); return L,cover,N,u
def tail(s,far=False):
    """the tail's band: the lamps round the corner, the black panel sunk between them with the rings on it"""
    V,F=E.weld(np.concatenate([s.lens[0],s.frame[0]]),np.concatenate([s.lens[1],s.frame[1]+len(s.lens[0])])); n,_=B.facets(V,F); k=np.unique(F[n[:,2]<-.12]); q=V[k]; q=q[(q[:,0]>.318)|(q[:,2]<-2.275)]; h=heights(q[:,[0,1,2]]); P=shadow(*s.lens,(0,1)).union(box(0,-.119,.6,.068)).buffer(.014).buffer(-.002).intersection(box(0,-1,2,1)); P=Polygon(P.exterior)
    L=lay(P,h,(0,1),picture(skin.TAILS,skin.TAIL_M,0,1),out=V3(0,0,-1),sink=.0040,step=.10 if not far else .2,few=.002 if not far else .005); r=(0,.308,-.097,.059)
    o=[(-.01,-.097),(.300,-.097),(.308,-.089),(.308,.051),(.300,.059),(-.01,.059)]; o=[(max(x,0),y) for x,y in o]
    if far: L=X.cut(L,'plate',o,None,(0,1),None,lambda t:normal(t)[2]<-.2,lambda q:picture(skin.PLATE,r,0,1)(V3(q[0],q[1],0)),None); return L
    L=pocket(L,'plate',o,V3(0,0,.024),(0,1),lambda t:normal(t)[2]<-.2,lambda q:picture(skin.PLATE,r,0,1)(V3(q[0],q[1],0)),SW('gloss')); return [t for t in L if max(p[0] for p in t.P)>1e-4]
def windows(s,far=False):
    """dark glass a little behind the frames"""
    o=dict(); step=.34 if not far else .6
    for n,(V,F),out in(('screen',s.screen,V3(0,.7,.7)),('rear',s.rear,V3(0,.7,-.7))):
        P=shadow(V,F,(0,2))
        if n=='screen':                                  # the zip has a strip with lettering between the glass and the roof: glass here, up to the roof's edge
            r=next(r for r in s.rims if r[:,1].max()>.55 and .15<r[:,2].min() and r[:,2].max()<.9); r=r if r[0][0]<r[-1][0] else r[::-1]; r=r[:next(k for k,p in enumerate(r) if p[1]<.12)]; P=P.union(Polygon([*r[:,[0,2]],(0,r[-1][2])]).buffer(0)); V=np.concatenate([V,r[r[:,1]>.39]-[0,.007,0]])          # a little lower, or it comes through the roof
        P=P.buffer(.012).intersection(box(0,-9,2,9)); o[n]=lay(Polygon(P.exterior),heights(V[:,[0,2,1]],1e-4),(0,2),'glass',2,.004,step,out,.003)
    V,F=s.side; P=MultiPoint(V[:,[2,1]]).convex_hull; hole=max((r for r in s.rims if r[:,0].min()>.45 and r[:,1].mean()>.15 and abs(r[:,2].mean()+.4)<.6 and np.ptp(r[:,2])>1.2),key=len,default=None)
    if hole is not None: P=Polygon(hole[:,[2,1]]).buffer(0); P=max(getattr(P,'geoms',[P]),key=lambda q:q.area); V=np.concatenate([V,hole])
    a,b,c,d=P.bounds; o['side']=lay(Polygon(P.buffer(.012).exterior),heights(V[:,[2,1,0]],1e-3),(2,1),picture(skin.GLASS,(-1.56,.69,b,d),2,1),2,.005,step,V3(1,.3,0),.004); return o
def inside(near,step=13):
    """black behind the arches, under the car and under its windows, so that nothing shows through"""
    L=[]; V,F=near; e=np.unique(B.boundary(F)); black=SW('black'); dark=SW('dark')
    for _,cy,cz in WHEELS:
        an=lambda p:(math.degrees(math.atan2(p[1]-cy,p[2]-cz))+90)%360; q=sorted((V[i] for i in e if V[i][0]>.88 and .30<np.hypot(V[i][1]-cy,V[i][2]-cz)<.47 and V[i][1]>-.555),key=an); k=[q[0]]
        for p in q[1:-1]: k+=[p]*(an(p)-an(k[-1])>step and an(q[-1])-an(p)>6)
        k.append(q[-1]); c=V3(0,cy,cz); r=lambda p:(p-c)*[0,1,1]; A=[p+unit(r(p))*.006 for p in k]; Bq=[V3(.60,p[1],p[2])+unit(r(p))*.012 for p in k]; loft(L,A,Bq,black,1,lambda p:-r(p),closed=False); lo=[V3(.60,-.555,Bq[0][2]),*Bq,V3(.60,-.555,Bq[-1][2])]; mid=V3(.60,cy,cz); [L.append(T([mid,lo[i],lo[i+1]],[V3(1,0,0)]*3,[black]*3,1)) for i in range(len(lo)-1)]
    for z0,z1,x0,x1,y0,y1 in((-.98,.82,1.0,1.0,-.545,-.545),(.82,1.56,.60,.60,-.545,-.545),(1.56,2.17,1.0,.62,-.545,-.545),(-1.72,-.98,.60,.60,-.525,-.545),(-2.34,-1.72,.62,.99,-.385,-.525)): flat(L,[V3(0,y0,z0),V3(x0,y0,z0),V3(x1,y1,z1),V3(0,y1,z1)],V3(0,-1,0),dark,1)
    for z0,z1,x0,x1,y0,y1 in((-1.92,-1.02,.60,.70,.165,-.02),(-1.02,.45,.76,.76,-.22,-.22),(.45,1.06,.76,.62,.10,.13)): flat(L,[V3(0,y0,z0),V3(x0,y0,z0),V3(x1,y1,z1),V3(0,y1,z1)],V3(0,1,0),dark,1)
    flat(L,[V3(0,-.22,.45),V3(.76,-.22,.45),V3(.76,.10,.45),V3(0,.10,.45)],V3(0,0,-1),dark,1); flat(L,[V3(0,-.22,-1.02),V3(.74,-.22,-1.02),V3(.72,-.02,-1.02),V3(0,-.02,-1.02)],V3(0,0,1),dark,1)
    flat(L,[V3(.70,-.52,1.985),V3(.86,-.52,1.90),V3(.86,-.29,1.90),V3(.70,-.29,1.985)],V3(0,0,1),dark,1)          # behind the brake's duct beside the net
    return L
def cabin():
    """what a dark window lets through: the driver's seat, on the left, and the cage's bars"""
    L=[]; x0,x1=-.62,-.20; s=SW('seat')
    for P,n in(([V3(x0,-.12,-.34),V3(x1,-.12,-.34),V3(x1,.40,-.55),V3(x0,.40,-.55)],V3(0,.3,1)),([V3(x0,-.10,.10),V3(x1,-.10,.10),V3(x1,-.14,-.34),V3(x0,-.14,-.34)],V3(0,1,0)),([V3(x0,-.12,-.36),V3(x1,-.12,-.36),V3(x1,.40,-.57),V3(x0,.40,-.57)],V3(0,-.3,-1))): flat(L,P,unit(n),s,1)
    def bar(a,b,r=.020):
        ax=unit(b-a); u=unit(np.cross(ax,V3(.1,.2,1))); v=np.cross(ax,u); A=[a+(u*math.cos(t)+v*math.sin(t))*r for t in(0,2.094,4.189)]; loft(L,A,[p+b-a for p in A],SW('bar'),1,lambda p:(p-a)-ax*((p-a)@ax))
    for g in(-1,1): bar(V3(.66*g,-.2,-.50),V3(.52*g,.50,-.56)); bar(V3(.52*g,.50,-.56),V3(.56*g,.10,-1.45))
    bar(V3(-.52,.50,-.56),V3(.52,.50,-.56)); bar(V3(-.52,.49,-.57),V3(.56,.06,-1.40)); X.KEEP.update(id(t) for t in L); return L
PIPE=V3(.974,-.398,.359); BLOW=unit(V3(1,-.10,-.42))
def pipe(seg=12):
    """the exhaust out of the passenger's door: a black collar on the skin, the pipe through it, cut off square to the car"""
    L=[]; X_=V3(1,0,0); c=PIPE+V3(.010,0,0); ring=lambda r,x,z=0.,k=1.: [V3(x,c[1]+r*math.sin(2*math.pi*i/seg),c[2]+z+r*k*math.cos(2*math.pi*i/seg)) for i in range(seg)]; a,b=ring(.092,.968),ring(.066,1.004); loft(L,a,b,SW('rubber'),1,lambda p:(p-c)*[0,1,1]+V3(.03,0,0)); fan(L,b,X_,SW('dark'),1); r=.047; u=unit(np.cross(BLOW,V3(0,1,0))); v=np.cross(u,BLOW); tube=lambda q,d:[c+BLOW*(d+.40*(math.cos(2*math.pi*i/seg)*q)*(1 if d>.05 else 0))+(u*math.cos(2*math.pi*i/seg)+v*math.sin(2*math.pi*i/seg))*q for i in range(seg)]; out=lambda p:(p-c)-BLOW*((p-c)@BLOW)
    A,Bq,C_,D_=tube(r,-.02),tube(r,.115),tube(r*.90,.115),tube(r*.88,.03); loft(L,A,Bq,SW('satin'),1,out); loft(L,Bq,C_,SW('steel'),1,lambda p:BLOW); loft(L,C_,D_,SW('dark'),1,lambda p:-out(p)); fan(L,D_,BLOW,SW('dark'),1); X.KEEP.update(id(t) for t in L); return L
def small():
    """on the whole car: the wiper, the roof's two aerials"""
    L=[]
    def stick(a,b,r0,r1,col):
        ax=unit(b-a); u=unit(np.cross(ax,V3(0,0,1) if abs(ax[2])<.8 else V3(0,1,0))); v=np.cross(ax,u); k=[(math.cos(t),math.sin(t)) for t in(0,2.094,4.189)]; loft(L,[a+(u*p+v*q)*r0 for p,q in k],[b+(u*p+v*q)*r1 for p,q in k],SW(col),1,lambda p:(p-a)-ax*((p-a)@ax))
    stick(V3(-.02,.193,1.010),V3(.135,.462,.450),.0075,.0065,'black'); stick(V3(0,.625,-.22),V3(0,.80,-.25),.0040,.0018,'black'); stick(V3(0,.636,-.60),V3(.0,.86,-.86),.0045,.0018,'black'); X.KEEP.update(id(t) for t in L); return L
# ---- the wheel, as on Leo's picture: fifteen short, flat spokes that lie over the edge of a big plain disc
SEG=24; RIM=.800; LIP=.772; PLATE_R=.545; RECESS=.235; SPOKE=.455
def wheel(side,seg=SEG):
    R=TYRE; L=[]; at=lambda r,a,x:V3(x,r*R*math.sin(a),r*R*math.cos(a)); ring=lambda r,x,n=seg:[at(r,2*math.pi*i/n,x) for i in range(n)]; rad=lambda p:V3(0,p[1],p[2]); X_=V3(1,0,0); h=HALF
    def strip(b): a,b_,c,d=b; return lambda i,j:[px(a+(c-a)*u,d-(d-b_)*v) for u,v in(((i%4)/4.,0),((i%4+1)/4.,0),((i%4+1)/4.,1),((i%4)/4.,1))]
    loft(L,ring(1,-h+.014),ring(1,h-.018),strip(skin.TREAD),1,rad); fan(L,ring(1,-h+.014),-X_,SW('rubber'),1); loft(L,ring(1,h-.018),ring(.965,h-.003),SW('rubber'),1,lambda p:unit(rad(p))+X_*.8); loft(L,ring(.965,h-.003),ring(RIM,h),strip(skin.WALL),1,lambda p:X_+unit(rad(p))*.12)
    loft(L,ring(RIM,h),ring(LIP,h-.005),SW('chrome'),0,lambda p:X_-unit(rad(p))*.4); loft(L,ring(LIP,h-.005),ring(LIP-.02,h-.085),SW('alloy2'),0,lambda p:-rad(p)); fan(L,ring(LIP-.01,h-.085),X_,SW('dark'),1)
    f=h-.026; n=15; loft(L,ring(PLATE_R,f-.030,n),ring(PLATE_R,f-.004,n),SW('alloy2'),0,rad); loft(L,ring(PLATE_R,f-.004,n),ring(RECESS+.03,f+.002,n),SW('alloy3'),0,lambda p:X_+unit(rad(p))*.10); loft(L,ring(RECESS+.03,f+.002,n),ring(RECESS,f-.010,n),SW('alloy2'),0,lambda p:X_-unit(rad(p))*.9); fan(L,ring(RECESS,f-.010,n),X_,SW('alloy2'),0)
    for k in range(15):                                  # a spoke: its flat face, its two sides, its end on the disc
        t=2*math.pi*k/15; c=V3(0,math.sin(t),math.cos(t)); s=V3(0,c[2],-c[1]); a,b=c*SPOKE*R+X_*(f+.0075),c*(LIP-.004)*R+X_*(h-.009); a0,a1,b0,b1=a+s*.0098,a-s*.0098,b+s*.0118,b-s*.0118; flat(L,[a0,a1,b1,b0],unit(X_),SW('alloy'),0); d=X_*.011; e=X_*.034
        for u,v,w in((a0,b0,s),(a1,b1,-s)): flat(L,[u,v,v-e,u-d],w,SW('alloy2'),0)
        flat(L,[a0,a1,a1-d,a0-d],-c,SW('alloy2'),0)
    q=ring(.118,f+.001,10); loft(L,ring(.118,f-.012,10),q,SW('alloy2'),0,rad); fan(L,q,X_,SW('satin'),0)          # the cap
    for k in range(5): c=at(.180,2*math.pi*k/5+math.pi/2,f-.0085); fan(L,[c+V3(0,math.sin(j*math.pi/2.5),math.cos(j*math.pi/2.5))*.0105 for j in range(5)],X_,SW('dark'),0)          # its bolts
    U,V_,Q=skin.DISC; dx=h-.070; d0,d1=ring(.70,dx,15),ring(.50,dx,15); u=lambda p:px(U+p[2]/(.70*R)*Q,V_-p[1]/(.70*R)*Q); loft(L,d0,d1,lambda i,j:[u(d0[i]),u(d0[j]),u(d1[j]),u(d1[i])],1,lambda p:X_)
    return turned(L,side)
def far_wheel(side):
    n=12; ring=lambda x:[V3(x,TYRE*math.sin(2*math.pi*i/n),TYRE*math.cos(2*math.pi*i/n)) for i in range(n)]; L=[]; U,V_,Q=skin.WHEEL; X_=V3(1,0,0); loft(L,ring(-HALF),ring(HALF),SW('rubber'),1,lambda p:V3(0,p[1],p[2])); fan(L,ring(HALF),X_,lambda p:px(U+p[2]/TYRE*Q,V_-p[1]/TYRE*Q),1); fan(L,ring(-HALF),-X_,SW('dark'),1); return turned(L,side)
def turned(L,side):
    for t in L:
        for q in(t.P,t.N):
            for v in q: v[0]*=side
    return L
ORIGINS=[V3(s*x,y,z) for x,y,z in WHEELS for s in(-1,1)]
def build(model):
    load(model); s=Surfaces(); near=s.skin('near'); V,F=B.weld(np.concatenate([t.P for t in near['body']]),np.arange(3*len(near['body'])).reshape(-1,3)); at=side_at(near['body']); near['body']=scoop(vanes(louvre(black_ducts(near['body'])),at)); near['front'],cover,near['nets'],lens=front(s); near['tail']=tail(s); glass=windows(s); near['inside']=inside((V,F)); print('  half: '+', '.join('%s %d'%(n,len(L)) for n,L in near.items())); H=[t for L in near.values() for t in L]; X.OF.update((id(t),n) for n,L in near.items() for t in L); D.orient(H,-1)
    W,FW=[],[]
    for o in ORIGINS:
        for f,out in((wheel,W),(far_wheel,FW)):
            w=f(1 if o[0]>0 else -1); D.orient(w,-1)
            for t in w: t.P=[v+o for v in t.P]
            out.append(w)
    one=pipe()+small()+cabin(); D.orient(one,-1); H=facing(H,one+[t for w in W for t in w]); caps=[t for L in glass.values() for t in L]+cover; print('  glass and covers %d a half, one-offs %d, wheels %s'%(len(caps),len(one),[len(w) for w in W])); A=H+mirrored(H)+one+caps+mirrored(caps); D.orient(A,-1)
    far=s.skin('far'); V,F=B.weld(np.concatenate([t.P for t in far['body']]),np.arange(3*len(far['body'])).reshape(-1,3)); black_ducts(far['body']); far['front'],c2,far['nets'],_=front(s,True); far['tail']=tail(s,True); g2=[t for L in windows(s,True).values() for t in L]; far['inside']=inside((V,F),24); L=[t for q in far.values() for t in q]; D.orient(L,-1); L+=g2; L=L+mirrored(L)+pipe(6); D.orient(L,-1); return A,W,L,FW,lens
WHITE=[(36,5,240,112),(2,240,196,112),(170,20,24,118),(170,6,176,118),(158,226,150,116),(34,232,226,112),(170,8,96,120),(96,150,62,122)]          # Alpine White, Tornado Red, Black, Zermatt Silver, blue, yellow, Stone Grey, green
def pack(A,W,far,FW):
    names=['high body','left front wheel','right front wheel','left rear wheel','right rear wheel','medium body','medium l front wheel','medium r front wheel','medium l rear wheel','medium r rear wheel','small body','tiny body']; one=far+[t for w in FW for t in w]; O=V3(0,0,0); V,N,Ts,PS,F=[],[],[],[],[]
    for name,o,L in zip(names,[O,*ORIGINS,O,*ORIGINS,O,O],[A,*W,far,*FW,one,one]):
        fv,ft=len(V),len(Ts); idx={}
        for t in L:
            ii=[]
            for q,n in zip(t.P,t.N):
                k=(k3(q),tuple(np.round(n,2)+0.))
                if k not in idx: idx[k]=len(V); V.append(tuple(q-o)); N.append(tuple(n))
                ii.append(idx[k])
            Ts.append((ii,[tuple(u) for u in t.U])); F.append(t.f)
        PS.append((name,tuple(o),fv,len(V)-fv,ft,len(Ts)-ft))
    lamps=[('HFLO',(-.71,-.105,1.99)),('HFRE',(.71,-.105,1.99)),('TRLN',(-.70,-.02,-2.26)),('TRRN',(.70,-.02,-2.26)),('TRLNN',(-.50,-.02,-2.31)),('TRRNN',(.50,-.02,-2.31))]; b=bytearray(m._pack_fce(m.blank_header(lamps,WHITE,WHITE),V,N,Ts,PS)); at=m.HEADER_SIZE+struct.unpack_from('<I',b,0x18)[0]
    for i,f in enumerate(F): struct.pack_into('<I',b,at+i*0x38+0x1c,f)
    struct.pack_into('<3f',b,0x28,1.04,.623,2.32); return bytes(b)+bytes(max(0,len(Ts)*0x84+0x1f04-len(b)))          # half the size: the game rests the box on the road, so its height is twice the tyres' depth
def tga(hd):
    """the 256 picture the game's own archive holds"""
    a=np.array(skin.small_of(hd)); return struct.pack('<BBBHHBHHHHBB',0,0,2,0,0,0,0,0,256,256,32,8)+a[::-1][...,[2,1,0,3]].tobytes()
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('out'); ap.add_argument('--model',required=True); ap.add_argument('--lines',choices=('doors-hood','none'),default='doors-hood'); a=ap.parse_args(); out=Path(a.out); out.mkdir(parents=True,exist_ok=True)
    A,W,far,FW,lens=build(a.model); fce=pack(A,W,far,FW); (out/'car.fce').write_bytes(fce); rgb,al=skin.make(a.lines); skin.cover(rgb,al,lens); hd=skin.picture(rgb,al); hd.save(out/'car00-hd.png'); (out/'car00.tga').write_bytes(tga(hd)); e=PIPE+BLOW*.150
    (out/'exhausts.json').write_text(json.dumps(dict(exhausts=[dict(x=round(float(e[0]),4),y=round(float(e[1]),4),z=round(float(e[2]),4),radius=.047,aim=[round(float(v),3) for v in BLOW])]),indent=2)+'\n')
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model (body %d, wheels %d), %d in a far one; the file holds: %s'%(len(A)+sum(map(len,W)),len(A),sum(map(len,W)),len(far)+sum(map(len,FW)),n<=(len(fce)-0x1f04)//0x84))
if __name__=='__main__': main()
