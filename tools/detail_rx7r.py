#!/usr/bin/env python3
"""The Mazda RX-7 Bathurst R (rx7r) in detail: the body of the model Leo supplied, at the game car's own size and wheels,
with lamps, nets, wheels and badge of its own, and a 2048 texture.

    python3 tools/detail_rx7r.py FROM OUT --model "Mazda RX-7 FD.zip" [--badge emblem.png] [--lines none] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (256), car00-hd.png (2048, what NFS_CAR_SKINS
draws) and exhausts.json.  Half a car is built, the right one, and mirrored; what reads one way (names, badge, sticker) and the
two pipes on the right come after.  detail_rx7r_body.py has the skin and how it is made one, detail_rx7r_skin.py the texture;
detail_corv.py and detail_lgt1_body.py the tools.  TECHNICAL.md, "The RX-7 Bathurst in detail".
"""
import argparse, collections, pickle, json, math, struct, sys
from pathlib import Path
import numpy as np, scipy.spatial as ss
sys.path.insert(0,str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_lgt1_body as E
import detail_rx7r_body as body_
import detail_rx7r_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, unit, k3
from detail_rx7r_skin import px
CAR='rx7r'; CACHE=None; V3=lambda *v:np.array(v,float); SW=lambda n:px(*skin.SWATCH[n]); MM=1000.
# triangles for half a car: the near model, the far ones
COUNT=dict(near=dict(body=1330,spoiler=112,mirror=64,lip=60,seals=58,quarter=16,screen=34,side=14,rear=26,cover=8,wrap=30,fog=12,marker=8,seat=44),
           far=dict(body=520,spoiler=34,mirror=18,lip=16,seals=58,screen=34,side=14,rear=26,cover=24,wrap=12,fog=12,marker=4))
EDGE=38.
def normal(t): n=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]); return unit(n*np.sign(n@sum(t.N) or 1))
def quad(L,P,N,U,f):
    for t in((0,1,2),(0,2,3)):
        p=[P[i] for i in t]
        if np.linalg.norm(np.cross(p[1]-p[0],p[2]-p[0]))>1e-9: L.append(T(p,[N[i] for i in t],[U[i] for i in t],f))
def flat(L,P,n,u,f): quad(L,P,[n]*4,[u]*4 if np.ndim(u)==1 else u,f)
def loft(L,A,B,u,f,out,closed=True,smooth=True):
    """a band between two runs of points; out: which way it looks at a point"""
    n=len(A)
    for i in range(n if closed else n-1):
        j=(i+1)%n; P=[A[i],A[j],B[j],B[i]]; g=unit(np.cross(P[1]-P[0],P[3]-P[0])) if np.linalg.norm(np.cross(P[1]-P[0],P[3]-P[0]))>1e-10 else unit(np.cross(P[2]-P[1],P[3]-P[1])); g=g if g@out(sum(P)/4)>0 else -g
        N=[unit(out(p)) for p in P] if smooth else [g]*4; N=[q if q@g>.2 else g for q in N]; quad(L,P,N,[u]*4 if np.ndim(u)==1 else u(i,j),f)
def fan(L,R,n,u,f):
    for i in range(1,len(R)-1): L.append(T([R[0],R[i],R[i+1]],[n]*3,[u(p) if callable(u) else u for p in(R[0],R[i],R[i+1])],f))
def circle(c,ax,r,n): ax=unit(ax); a=unit(np.cross(V3(0,1,0),ax)); b=np.cross(ax,a); return [c+(a*math.cos(2*math.pi*i/n)+b*math.sin(2*math.pi*i/n))*r for i in range(n)]
def disc_uv(name,c,ax,r): ax=unit(ax); a=unit(np.cross(V3(0,1,0),ax)); a=a if a[0]>0 else -a; b=V3(0,1,0)-ax*ax[1]; X,Y,R=skin.LENSES[name]; return lambda p:px(X+(p-c)@a/r*R,Y-(p-c)@b/r*R)
def box_uv(b,lo,hi,i,j): return lambda p:px(b[0]+(p[i]-lo[i])/(hi[i]-lo[i])*(b[2]-b[0]),b[3]-(p[j]-lo[j])/(hi[j]-lo[j])*(b[3]-b[1]))
def on_chart(P,n): c=skin.chart(n); return [px(*skin.CHART[c](p)) for p in P]

def bit(i,pick=None):
    """parts of a model of the zip, on the car: which of its loose ones, by their (low, high) corners in the car's metres"""
    V,F=body_.piece(i); V=body_.warp(V)
    if pick: l=E.comps(V,F); ok=[k for k in np.unique(l[F[:,0]]) if pick(V[l==k].min(0),V[l==k].max(0))]; V,F=E.clean(V,F[np.isin(l[F[:,0]],ok)])
    return V,F
def shell(V):
    """the door mirror without its insides: the hull of its housing and that of its foot"""
    o=[]
    for q in(V[V[:,0]>.868],V[(V[:,0]<.90)&(V[:,1]<.085)]):
        q=q[np.unique((q/.006).round(),axis=0,return_index=True)[1]]; h=ss.ConvexHull(q); F=h.simplices.copy(); n=np.cross(q[F[:,1]]-q[F[:,0]],q[F[:,2]]-q[F[:,0]]); w=(n*h.equations[:,:3]).sum(1)<0; F[w]=F[w][:,::-1]; o.append((q,F))
    return body_.weld(np.concatenate([a[0] for a in o]),np.concatenate([o[0][1],o[1][1]+len(o[0][0])]))
PANES=dict(screen=((0,2),.0030))          # the windscreen: the plane it is laid out on, how far (m) its edge may be off
def pane(V,F,plane,off):
    """a window anew from its own edge and a few points inside.  Thinned like the rest it loses its corners: a pane has nothing round it to hold them"""
    from shapely.geometry import Polygon, Point
    from scipy.interpolate import LinearNDInterpolator
    e=np.r_[F[:,[0,1]],F[:,[1,2]],F[:,[2,0]]]; k,n=np.unique(np.sort(e,1),axis=0,return_counts=True); nxt=collections.defaultdict(list); [(nxt[a].append(b),nxt[b].append(a)) for a,b in k[n==1]]; loops=[]; left=set(nxt)
    while left:
        a=min(left); run=[a]; left.discard(a)
        while True:
            b=[q for q in nxt[run[-1]] if q in left]
            if not b: break
            run.append(b[0]); left.discard(b[0])
        loops.append(run)
    q=V[:,list(plane)]; P=max((Polygon(q[l]) for l in loops if len(l)>2),key=lambda p:p.area).buffer(0); P=P.simplify(off); o=np.array(P.exterior.coords)[:-1]; lo,hi=q.min(0),q.max(0); size=hi-lo; m=np.maximum((size/.24).round().astype(int),1)
    g=[lo+size*[(i+.5)/m[0],(j+.5)/m[1]] for i in range(m[0]) for j in range(m[1])]; g=[p for p in g if P.buffer(-.05).contains(Point(p))]; A=np.array([*o,*g]); d,near=ss.cKDTree(q).query(A); free=[i for i in range(3) if i not in plane][0]; h=LinearNDInterpolator(q,V[:,free])(A); h=np.where(np.isnan(h)|(d<1e-6),V[near,free],h)
    W=np.zeros((len(A),3)); W[:,list(plane)]=A; W[:,free]=h; G=ss.Delaunay(A).simplices; G=G[[P.buffer(1e-5).contains(Point(A[t].mean(0))) for t in G]]; want=body_.facets(V,F)[0].mean(0); f=np.cross(W[G[:,1]]-W[G[:,0]],W[G[:,2]]-W[G[:,0]])@want<0; G[f]=G[f][:,::-1]; return W,G
class Parts:
    """the skin and every other surface once, in many triangles; `at` gives them in few"""
    def __init__(s):
        (V,F),s.edges,loose=body_.body(); s.S={}; put=lambda n,V,F,col,f:s.S.__setitem__(n,(V,F,col,f)); W=body_.warp
        put('body',W(V),F,'chart',0); V,F=loose['spoiler']; n,a=body_.facets(V,F); put('spoiler',W(V),F,'body',0); V,F=loose['mirror']; put('mirror',*shell(W(V)),'mirror',0)
        put('lip',*bit(38,lambda a,b:b[1]<-.55),'trim',0); put('seals',*bit(40),'black',1); put('quarter',*bit(47,lambda a,b:a[0]<.7),'black',1)
        put('screen',*bit(67,lambda a,b:a[0]<.1),'glass',2); put('side',*bit(67,lambda a,b:a[0]>.58),'glass',2); put('rear',*bit(68),'glass',2)
        put('cover',*bit(66),'gloss',0); put('wrap',*bit(46),'gloss',0); put('fog',*bit(53),'fog',0); put('marker',*bit(4,lambda a,b:b[2]<-1.6 and b[1]<-.26 and a[1]>-.33),'mark',0); put('seat',*bit(23),'seat',1)
        s.keep=np.ones(len(s.S['body'][0])); x,y,z=np.abs(s.S['body'][0]).T; z=s.S['body'][0][:,2]; y=s.S['body'][0][:,1]
    def weight(s):
        """where more triangles go (a smaller number keeps more): the arches, the openings, the vent"""
        V=s.S['body'][0]; x,y,z=V.T; w=np.ones(len(V)); arch=lambda cz:(np.abs(np.hypot(y+.475,z-cz)-.385)<.035)&(x>.85)&(y>-.5)
        w[arch(1.315)|arch(-1.148)]=.94; w[(z>1.85)&(y>-.60)&(y<-.33)]=.95; w[(z>.64)&(z<.92)&(y<-.25)&(y>-.55)&(x>.85)]=.93; w[(z<-1.70)&(y>-.14)]=.99; return w
    def at(s,level):
        L=[]
        for n,(V,F,col,f) in s.S.items():
            k=COUNT[level].get(n)
            if not k: continue
            if level=='far' and n in('body','seals','lip'):          # first without what is never seen
                V1,F1=body_.thin(V,F,COUNT['near'][n]*2); P=V1[F1]; g=body_.facets(V1,F1)[0]; M_=P*[-1,1,1]; q=E.seen(np.concatenate([P,M_]),np.concatenate([g,g*[-1,1,1]]))[0]; V1,F1=E.clean(V1,F1[q[:len(P)]>0]); W,G=body_.thin(V1,F1,k)
            elif n in PANES: W,G=pane(V,F,*PANES[n])
            else: W,G=body_.thin(V,F,k,s.weight() if n=='body' and level=='near' else None)
            N=E.shaded(V,F,W,G,EDGE); lo,hi=V.min(0),V.max(0); g,_=body_.facets(W,G); out=[]
            u=dict(mirror=lambda p:SW('body'),fog=box_uv(skin.FOG,lo,hi,0,1),mark=box_uv(skin.MARK,lo,hi,2,1)).get(col)
            for h,q,b in zip(G,N,g): P=W[h]; col=col if col!='mirror' or b[2]>-.8 else 'glass'; out.append(T(P,q,on_chart(P,b) if col=='chart' else [u(p) for p in P] if u else [SW(col)]*3,f))
            L.append((n,out))
            if level=='near': print('  %-9s %5d of %d'%(n,len(out),len(F)))
        return L
# ---- cuts, in millimetres on the plane they are seen from
def cut(L,name,outline,depth,plane,push,pick,uv,wall):
    i,j=plane; I=D.Inset(name,[(a*MM,b*MM) for a,b in outline],None if depth is None else (depth if callable(depth) else lambda p:depth),uv=lambda q:uv(q/MM),wall=wall); I.proj=lambda p:(p[i]*MM,p[j]*MM); I.push=push; I.pick=pick; return D.inset(L,I)
GONE=V3(-9,-9); KEEP=set()
def pocket(L,name,outline,depth,plane,pick,floor,wall):
    """a hole with a clean edge, its walls and floor made of the outline's own points: `cut` splits them at every edge of the skin.  depth: a vector"""
    L=cut(L,name,outline,None,plane,None,pick,lambda q:GONE,None); hole=[t for t in L if t.U[0][0]<-5]; L=[t for t in L if t.U[0][0]>=-5]; P=np.concatenate([t.P for t in hole]); i,j=plane; near=ss.cKDTree(P[:,[i,j]]).query(outline)[1]; rim=[P[k] for k in near]; c=sum(rim)/len(rim); end=[p+depth for p in rim]; old=len(L)
    turn=np.sign(sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(outline,[*outline[1:],outline[0]])))          # which way round it goes, for the walls to look in
    for a,b,e,d in zip(rim,[*rim[1:],rim[0]],end,[*end[1:],end[0]]): q=np.zeros(3); q[i],q[j]=-(b-a)[j]*turn,(b-a)[i]*turn; flat(L,[a,b,d,e],unit(q),wall,0)
    n=-unit(depth); q=[(p[i],p[j]) for p in end]
    import mapbox_earcut as cutter
    for t in cutter.triangulate_float64(np.array(q,float),np.array([len(q)],'u4')).reshape(-1,3): L.append(T([end[k] for k in t],[n]*3,[floor(np.array(q[k])) for k in t],0))
    KEEP.update(id(t) for t in L[old:]); print('  %-16s %d'%(name,len(rim)*3-2)); return L
TAILS=((.541,-.017,.0415,'TAIL_R'),(.638,-.021,.0430,'TAIL_R'),(.758,-.026,.0430,'TAIL_A'))          # the round tail lamps: x, y, radius
def panel(cover):
    """the tail's black panel from behind: its outline (x, y), and the place and normal on it at a point"""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union
    from scipy.interpolate import LinearNDInterpolator
    V,F=cover; N,_=body_.facets(V,F); back=F[N[:,2]<-.12]; i=np.unique(back); vn=np.zeros_like(V); [np.add.at(vn,back[:,k],N[N[:,2]<-.12]) for k in range(3)]; h=LinearNDInterpolator(V[i][:,:2],np.c_[V[i][:,2],vn[i]]); near=ss.cKDTree(V[i][:,:2])
    def on(x,y): v=h([[x,y]])[0]; v=np.r_[V[i][near.query([x,y])[1],2],vn[i][near.query([x,y])[1]]] if np.isnan(v).any() else v; return V3(x,y,v[0]),unit(v[1:])
    return unary_union([Polygon(V[f][:,:2]).buffer(2e-4) for f in back]),on
def sheet_of(outline,inner,on,box):
    """a see-through cover: a thin skin over an outline and a few points in it, each where `on` has it"""
    from shapely.geometry import Polygon, Point
    A=np.array([*outline,*inner]); g=Polygon(outline).buffer(1e-5); o=[on(*p) for p in A]; lo,hi=A.min(0),A.max(0); u=box_uv(box,lo,hi,0,1)
    return [T([o[i][0] for i in t],[o[i][1] for i in t],[u(A[i]) for i in t],2) for t in ss.Delaunay(A).simplices if g.contains(Point(A[t].mean(0)))],[tuple(p) for p in (np.array(outline)-lo)/(hi-lo)]
def smoke(cover):
    """the thin dark cover over the three tail lamps, 4 mm off the panel and curved with it"""
    from shapely.geometry import box
    P,on=panel(cover); P=P.buffer(-.004).intersection(box(.476,-1,2,1)); P=max(getattr(P,'geoms',[P]),key=lambda q:q.area).simplify(.0022); x=[t[0] for t in TAILS]; off=lambda x,y:(lambda p,n:(p+n*.004,n))(*on(x,y))
    return sheet_of(list(P.exterior.coords)[:-1],[*[t[:2] for t in TAILS],((x[0]+x[1])/2,.02),((x[1]+x[2])/2,.02),((x[1]+x[2])/2,-.065)],off,skin.SMOKE)
def clear(L):
    """the headlamp's clear cover: the body's own skin carried on over the lamp (L: the skin before it is cut)"""
    q=body_.warp(body_.lamp_line())[:,:2]; S=[t for t in L if normal(t)[2]>.1 and min(p[2] for p in t.P)>1.7]
    def on(x,y):
        best=None
        for t in S:
            a,b,c=t.P; M_=np.array([[b[0]-a[0],c[0]-a[0]],[b[1]-a[1],c[1]-a[1]]])
            if abs(np.linalg.det(M_))<1e-12: continue
            u,v=np.linalg.solve(M_,[x-a[0],y-a[1]]); e=max(-u,-v,u+v-1)
            if best is None or e<best[0]: best=(e,a+(b-a)*u+(c-a)*v,unit(t.N[0]*(1-u-v)+t.N[1]*u+t.N[2]*v))
        return best[1],best[2]
    lo,hi=q.min(0),q.max(0); mid=lambda f:(lambda x:(x,np.interp(x,*zip(*sorted((a,b) for a,b in q if b>=(lo+hi)[1]/2-.02)))*.5+np.interp(x,*zip(*sorted((a,b) for a,b in q if b<(lo+hi)[1]/2+.02)))*.5))(lo[0]+f*(hi-lo)[0])
    return (*sheet_of([tuple(p) for p in q],[mid(f) for f in(.2,.4,.6,.8)],on,skin.LENS),on)
def tails(cover):
    """the black panel between and round the tail lamps, cut anew from its own shape with a hole for each: a pocket with the lens at its end"""
    import mapbox_earcut as cutter
    from shapely.geometry import Polygon, Point
    P,on=panel(cover)
    P=P.buffer(.0040).intersection(Polygon([(0,-1),(2,-1),(2,1),(0,1)])).simplify(.0011); a,y0,y1=.158,.0525,.0705; k=16; P=P.difference(Polygon([(-.1,y0),(a,y0),(a,y1),(-.1,y1)])); holes=[[(x+r*math.cos(2*math.pi*(i+.5)/k),y+r*math.sin(2*math.pi*(i+.5)/k)) for i in range(k)] for x,y,r,_ in TAILS]; L=[]
    for q in holes: P=P.difference(Polygon(q))
    for P in getattr(P,'geoms',[P]):
        if P.area<2e-5: continue
        R=[np.array(q.coords)[:-1] for q in(P.exterior,*P.interiors)]; A=np.concatenate(R); o=[on(*p) for p in A]; L+=[T([o[i][0] for i in t],[o[i][1] for i in t],[SW('gloss')]*3,0) for t in cutter.triangulate_float64(A,np.cumsum([len(q) for q in R]).astype('u4')).reshape(-1,3)]
    for q,(x,y,r,n) in zip(holes,TAILS):
        rim=[on(*p)[0] for p in q]; c=sum(rim)/k; end=[p*[1,1,0]+V3(0,0,c[2]+.016+(p[2]-c[2])*.55) for p in rim]; X,Y,Q=skin.LENSES[n]; loft(L,rim,end,SW('steel'),0,lambda p,c=c:(c-p)*[1,1,0]); fan(L,end,V3(0,0,-1),lambda p,x=x,y=y,r=r,X=X,Y=Y,Q=Q:px(X+(p[0]-x)/r*Q,Y-(p[1]-y)/r*Q),0)
    q=[on(*p)[0] for p in((0,y0),(a,y0),(a,y1),(0,y1))]; e=[p+V3(0,0,.006) for p in q]; loft(L,q,e,SW('dark'),0,lambda p:V3(a/2-p[0],(y0+y1)/2-p[1],0),smooth=False); l=skin.LED; flat(L,e,V3(0,0,-1),[px(l[0],l[3]),px(l[2],l[3]),px(l[2],l[1]),px(l[0],l[1])],0); return L
def vent(L): return pocket(L,'side vent',skin.VENT,V3(-.050,0,-.012),(2,1),lambda t:normal(t)[0]>.2 and all(p[0]>.85 for p in t.P),lambda q:SW('dark'),SW('dark'))
def lamps(L,step=1):
    """the headlamps' hollows: the outline of the zip's own glass, a dark ribbed floor behind"""
    q=body_.warp(body_.lamp_line())[:,:2]; lo,hi=q.min(0),q.max(0); return pocket(L,'headlamp',[tuple(p) for p in q[::step]],V3(0,0,-.046),(0,1),lambda t:normal(t)[2]>.1 and min(p[2] for p in t.P)>1.7,box_uv(skin.BOWL,lo,hi,0,1),SW('satin'))
def discs(V):
    """the lamps of a model for the distance: flat pictures"""
    L=[]; near=ss.cKDTree(V[:,:2]); face=lambda c,ax,r,n: fan(L,circle(c,ax,r,8),unit(ax),disc_uv(n,c,ax,r),0)
    for c,r in RINGS: face(c+V3(0,0,-.004),V3(.10,.06,1),r,'HEAD')
    for x,y,r,n in TAILS: q=V[near.query([x,y],k=40)[1]]; q=q[q[:,2]<q[:,2].min()+.03]; X,Y,Q=skin.LENSES[n]; z=q[:,2].min(); slope=.35 if x>.7 else .12; c=V3(x,y,z-.004); fan(L,circle(c,V3(slope,0,-1),r,8),V3(0,0,-1),lambda p,x=x,y=y,r=r,X=X,Y=Y,Q=Q:px(X+(p[0]-x)/r*Q,Y-(p[1]-y)/r*Q),0)
    return L
def nets():
    """the net in the front's three openings, well behind them, and dark behind it"""
    L=[]; x0,y0,x1,y1=skin.NET; k=(x1-x0)/skin.NET_M
    for i,(a,b,xs) in enumerate(((-.582,-.350,(0,.16,.32,.49)),(-.560,-.380,(.49,.68,.885)))):
        V,F=bit(3,lambda lo,hi,i=i:(lo[0]<.1)==(i==0)); f=ss.cKDTree(V[:,:1]); z=lambda x:V[f.query([x],k=6)[1],2].mean()-(.035 if i==0 else .012); u=lambda p,q=xs[0]:px(x0+(p[0]-q)*k,y1-(p[1]-a)*k)
        for p,q in zip(xs,xs[1:]): P=[V3(p,a,z(p)),V3(q,a,z(q)),V3(q,b,z(q)),V3(p,b,z(p))]; n=unit(np.cross(P[1]-P[0],P[3]-P[0])); flat(L,P,n if n[2]>0 else -n,[u(v) for v in P],1)
    return L
RINGS=((V3(.649,-.282,2.014),.0430),(V3(.7445,-.2745,1.976),.0460))
def rings(seg=12):
    """the two lamps in each headlight: a bright ring, the lens in it, a tube behind"""
    L=[]; ax=unit(V3(.10,.06,1))
    for c,r in RINGS:
        o,q,i_,b=circle(c,ax,r,seg),circle(c+ax*.007,ax,r*.93,seg),circle(c+ax*.002,ax,r*.82,seg),circle(c-ax*.045,ax,r,seg); out=lambda p,c=c:(p-c)-ax*((p-c)@ax)
        loft(L,b,o,SW('steel'),0,out); loft(L,o,q,SW('chrome'),0,lambda p,c=c:out(p,c)+ax*.02); i_=q; u=disc_uv('HEAD',c,ax,r*.93); t=c+ax*.010
        for k in range(seg): p=[t,i_[k],i_[(k+1)%seg]]; L.append(T(p,[unit(ax+(v-c-ax*((v-c)@ax))/r*.6) for v in p],[u(v) for v in p],0))
    return L
def inside(near,step=11):
    """black behind the arches, under the car and under its windows, so that nothing shows through"""
    L=[]; V,F=near; e=np.unique(body_.boundary(F))
    for cz in(1.315,-1.148):
        an=lambda p:(math.degrees(math.atan2(p[1]+.475,p[2]-cz))+90)%360; q=sorted((V[i] for i in e if V[i][0]>.86 and .30<np.hypot(V[i][1]+.475,V[i][2]-cz)<.47 and V[i][1]>-.60),key=an); k=[q[0]]
        for p in q[1:-1]: k+=[p]*(an(p)-an(k[-1])>step and an(q[-1])-an(p)>6)
        k.append(q[-1]); c=V3(0,-.475,cz); r=lambda p:(p-c)*[0,1,1]; A=[V3(min(p[0]+.004,.934 if cz>0 else .950),p[1],p[2])+unit(r(p))*(.009 if cz>0 else .012) for p in k]; B=[V3(.55,p[1],p[2])+unit(r(p))*.012 for p in k]; loft(L,A,B,SW('black'),1,lambda p:-r(p),closed=False)
        lo=[V3(.55,-.60,B[0][2]),*B,V3(.55,-.60,B[-1][2])]; mid=V3(.55,-.45,cz); [L.append(T([mid,lo[i],lo[i+1]],[V3(1,0,0)]*3,[SW('black')]*3,1)) for i in range(len(lo)-1)]
    for z0,z1,x0,x1,y0,y1 in((-.78,.96,.93,.93,-.585,-.585),(.96,1.68,.55,.55,-.585,-.575),(1.68,2.08,.90,.42,-.572,-.572),(-1.50,-.78,.55,.55,-.52,-.585),(-1.98,-1.50,.82,.88,-.50,-.52)): flat(L,[V3(0,y0,z0),V3(x0,y0,z0),V3(x1,y1,z1),V3(0,y1,z1)],V3(0,-1,0),SW('dark'),1)
    for z0,z1,x0,x1,y0,y1 in((-1.72,-.62,.56,.70,.055,-.02),(-.62,.36,.74,.74,-.20,-.20),(.36,.84,.76,.62,.03,.03)): flat(L,[V3(0,y0,z0),V3(x0,y0,z0),V3(x1,y1,z1),V3(0,y1,z1)],V3(0,1,0),SW('dark'),1)          # shelf, floor, dashboard
    flat(L,[V3(0,-.20,.36),V3(.74,-.20,.36),V3(.76,.03,.36),V3(0,.03,.36)],V3(0,0,-1),SW('dark'),1); flat(L,[V3(0,-.20,-.62),V3(.74,-.20,-.62),V3(.72,-.02,-.62),V3(0,-.02,-.62)],V3(0,0,1),SW('dark'),1); return L
PIPES=((.5705,-.4955),(.657,-.4955)); PIPE_R,PIPE_Z=.0370,-2.050
def pipes(seg=12):
    L=[]
    for x,y in PIPES:
        ring=lambda k,z:[V3(x+PIPE_R*k*math.cos(2*math.pi*i/seg),y+PIPE_R*k*math.sin(2*math.pi*i/seg),z) for i in range(seg)]; out=lambda p,x=x,y=y:V3(p[0]-x,p[1]-y,0)
        loft(L,ring(.94,PIPE_Z+.17),ring(1,PIPE_Z),SW('steel'),0,out); loft(L,ring(1,PIPE_Z),ring(.86,PIPE_Z-.001),SW('chrome'),0,lambda p:V3(0,0,-1)); loft(L,ring(.86,PIPE_Z),ring(.82,PIPE_Z+.06),SW('dark'),1,lambda p,o=out:-o(p)); fan(L,ring(.82,PIPE_Z+.06),V3(0,0,-1),SW('dark'),1)
    return L
# ---- the wheel: ten spokes that part in two, as on Leo's pictures; the disc behind them as on the other cars
SEG=20; RIM=.800; LIP=.765; HUB=.215; FORK=.44; SPREAD=9.5; BACK=.060; CONE=.020
def wheel(R0,half,side):
    """x along the axle, out; the tyre's radius is that of a circle as big as the old polygon"""
    R=R0*math.sqrt(math.sin(math.pi/5)/(math.pi/5)); L=[]; at=lambda r,a,x:V3(x,r*math.sin(a),r*math.cos(a)); ring=lambda r,x,n=SEG:[at(r,2*math.pi*i/n,x) for i in range(n)]; rad_=lambda p:V3(0,p[1],p[2]); X=V3(1,0,0); r=lambda k:k*R
    a,b,c,d=skin.TREAD; tread=lambda i,j:[px(a+(c-a)*u,d-(d-b)*v) for u,v in(((i%4)/4.,0),((i%4+1)/4.,0),((i%4+1)/4.,1),((i%4)/4.,1))]
    a2,b2,c2,d2=skin.WALL; wall=lambda i,j:[px(a2+(c2-a2)*u,d2-(d2-b2)*v) for u,v in(((i%4)/4.,0),((i%4+1)/4.,0),((i%4+1)/4.,1),((i%4)/4.,1))]
    loft(L,ring(R,-half+.022),ring(R,half-.026),tread,1,rad_); fan(L,ring(R,-half+.022),-X,SW('rubber'),1)
    loft(L,ring(R,half-.026),ring(r(.955),half-.004),SW('rubber'),1,lambda p:unit(rad_(p))+X*.8); loft(L,ring(r(.955),half-.004),ring(r(RIM),half-.001),wall,1,lambda p:X+unit(rad_(p))*.15)
    loft(L,ring(r(RIM),half-.001),ring(r(LIP),half-.006),SW('chrome'),0,lambda p:X-unit(rad_(p))*.5); loft(L,ring(r(LIP),half-.006),ring(r(LIP-.03),half-BACK-.03),SW('alloy2'),0,lambda p:-rad_(p)); pass
    face=lambda k:half-BACK+.020-(1-k)*CONE*0-.030*max(0,(.5-k))/.5          # the spokes' front: in towards the hub
    def bar(p,q,w0,w1,h0,h1,ends=(1,1)):
        """a spoke's piece from p to q (radius, angle): its face with a ridge's light on it, and its sides"""
        A,B=at(r(p[0]),p[1],h0),at(r(q[0]),q[1],h1); t=unit((B-A)*[0,1,1]); s=V3(0,t[2],-t[1]); a0,a1,b0,b1=A+s*w0,A-s*w0,B+s*w1,B-s*w1; e=X*.026
        quad(L,[a0,a1,b1,b0],[unit(X+s*.45),unit(X-s*.45),unit(X-s*.45),unit(X+s*.45)],[SW('alloy')]*4,0)
        for u,v,n in((a0,b0,s),(a1,b1,-s)): quad(L,[u,v,v-e*1.0,u-e],[n]*4,[SW('alloy2')]*4,0)
    for k in range(10):
        t=2*math.pi*k/10+math.pi/10; bar((HUB*.9,t),(FORK,t),.0135,.0125,face(HUB),face(FORK))
        for s in(-1,1): bar((FORK-.02,t),(LIP-.005,t+s*math.radians(SPREAD)),.0085,.0070,face(FORK)-.0005,face(LIP)+.004)
    n=10; h=face(HUB)+.004; o,i_=ring(r(HUB),h,n),ring(r(HUB*.60),h+.005,n); loft(L,ring(r(HUB),h-.035,n),o,SW('alloy2'),0,rad_); loft(L,o,i_,SW('alloy'),0,lambda p:X+unit(rad_(p))*.25); loft(L,i_,ring(r(HUB*.36),h-.006,n),SW('alloy2'),0,lambda p:X-unit(rad_(p))*.6); fan(L,ring(r(HUB*.36),h-.006,10),X,SW('satin'),0)
    for k in range(5): c=at(r(HUB*.80),2*math.pi*k/5+.31,h+.0045); q=[c+V3(0,math.sin(j*math.pi/2.),math.cos(j*math.pi/2.))*.0085 for j in range(4)]; fan(L,q,X,SW('satin'),0)          # its nuts
    U,V_,Q=skin.DISC; dr=.56; dx=half-BACK-.024; du=lambda p:px(U+p[2]/r(dr)*Q,V_-p[1]/r(dr)*Q); d0,d1=ring(r(dr),dx,16),ring(r(.20),dx,16)
    loft(L,d0,d1,lambda i,j:[du(d0[i]),du(d0[j]),du(d1[j]),du(d1[i])],1,lambda p:X); fan(L,ring(r(LIP-.02),half-BACK-.032,12),X,SW('dark'),1)
    for t in L:
        for q in(t.P,t.N):
            for v in q: v[0]*=side
    return L
def far_wheel(R0,half,side):
    R=R0*.985; n=12; ring=lambda k,x:[V3(x,R*k*math.sin(2*math.pi*i/n),R*k*math.cos(2*math.pi*i/n)) for i in range(n)]; L=[]; U,V_,Q=skin.WHEEL; X=V3(1,0,0); loft(L,ring(1,-half),ring(1,half),SW('rubber'),1,lambda p:V3(0,p[1],p[2])); fan(L,ring(1,half),X,lambda p:px(U+p[2]/R*Q,V_-p[1]/R*Q),1); fan(L,ring(1,-half),-X,SW('dark'),1)
    for t in L:
        for q in(t.P,t.N):
            for v in q: v[0]*=side
    return L
# ---- the pop-up lamps
RISE=.118
def lid_ring(edges,n=26):
    """the cover's outline from above (x, z), at the middle of its gap"""
    from shapely.geometry import Polygon
    p=Polygon(body_.warp(edges['lid'][0])[:,[0,2]]).buffer(0).buffer(.0115); return p
def popup(skin_V,skin_F,poly):
    """the cover, turned up about its rear edge over a dark box with the lamp across its front; it is cut along its own line on the body"""
    from scipy.interpolate import LinearNDInterpolator
    from shapely.geometry import Point
    V=skin_V; N,_=body_.facets(V,skin_F); up=np.unique(skin_F[(N[:,1]>.35)]); up=up[(V[up][:,2]>1.3)&(V[up][:,1]>-.25)&(V[up][:,0]>.3)]; vn=np.zeros_like(V); [np.add.at(vn,skin_F[:,i],N) for i in range(3)]; h=LinearNDInterpolator(V[up][:,[0,2]],np.c_[V[up][:,1],vn[up]])
    b=poly.exterior; q=[b.interpolate(i/26,normalized=True).coords[0] for i in range(26)]; x0,z0,x1,z1=poly.bounds; g=[(x,z) for x in np.linspace(x0,x1,6)[1:-1] for z in np.linspace(z0,z1,6)[1:-1] if poly.buffer(-.028).contains(Point(x,z))]; A=np.array(q+g); H=h(A); P=np.c_[A[:,0],H[:,0],A[:,1]]; M=H[:,1:]/np.linalg.norm(H[:,1:],axis=1,keepdims=True)
    r=P[:26]; rear=r[r[:,2]<z0+.035]; a,c=rear[rear[:,0].argmin()],rear[rear[:,0].argmax()]; ax=unit(c-a); reach=max(np.linalg.norm(np.cross(p-a,ax)) for p in r); th=math.asin(RISE/reach); th=th if np.cross(ax,V3(0,0,1))[1]>0 else -th
    rot=lambda v:v*math.cos(th)+np.cross(ax,v)*math.sin(th)+ax*(ax@v)*(1-math.cos(th)); lift=lambda p:a+rot(p-a)+V3(0,.006,0); L=[]
    for t in ss.Delaunay(A).simplices:
        if poly.buffer(1e-4).contains(Point(A[t].mean(0))): L.append(T([lift(P[i]) for i in t],[rot(M[i]) for i in t],[SW('body')]*3,0))
    c=P[:26].mean(0); ccw=[]; X0,Y0,X1,Y1=skin.POP; front=[]
    for i in range(26):
        p,q=P[i],P[(i+1)%26]; n=(p+q)/2-c; e=q-p; w=unit(V3(e[2],0,-e[0])); w=w if w@n>0 else -w; ccw.append((p,q,w)); front.append(w[2]>.55)
    F=[t for t,k in zip(ccw,front) if k]; xs=[p[0] for t in F for p in t[:2]]; lo,hi=min(xs),max(xs); mids=[]
    for (p,q,w),k in zip(ccw,front):
        low=lambda v:v-V3(0,.014,0); u=lambda v,y:px(X0+(v[0]-lo)/(hi-lo)*(X1-X0),y); flat(L,[low(p),low(q),lift(q),lift(p)],w,[u(p,Y1),u(q,Y1),u(q,Y0),u(p,Y0)] if k else SW('body'),0 if k else 0); mids+=[(lift(p)+p)/2]*int(k)
    return L,np.mean(mids,0)+V3(0,0,.03)
# ---- what reads one way, on the whole car
EMBLEM=(-.187,.054,.0430)                                     # the badge on the nose: height, half its width and height; on the tail its own
def marks(L,small=False):
    k=lambda n:36; X0,Y0,X1,Y1=skin.BADGE; ring=lambda y,a,b,p=2.35,n=22:[(a*np.sign(math.cos(t))*abs(math.cos(t))**(2/p),y+b*np.sign(math.sin(t))*abs(math.sin(t))**(2/p)) for t in(2*math.pi*(i+.5)/n for i in range(n))]
    y,a,b=EMBLEM; L=cut(L,'badge',ring(y,a*1.03,b*1.03),.0028,(0,1),V3(0,0,-1),lambda t:normal(t)[2]>.03 and max(p[2] for p in t.P)>1.9 and min(p[2] for p in t.P)>.4,lambda q:px((X0+X1)/2-q[0]/a*(X1-X0)/2,(Y0+Y1)/2-(q[1]-y)/b*(Y1-Y0)/2),SW('body'))
    y,a,b=TAIL_EMBLEM; L=cut(L,'badge behind',ring(y,a*1.03,b*1.03,n=16),None,(0,1),None,lambda t:normal(t)[2]<-.2 and max(p[2] for p in t.P)<-1.8,lambda q:px((X0+X1)/2+q[0]/a*(X1-X0)/2,(Y0+Y1)/2-(q[1]-y)/b*(Y1-Y0)/2),SW('body'))
    for n,s,(x0,x1,y0,y1) in(('RX7',-1,RX),('MAZDA',1,NAME)):
        r=dict(RX7=skin.RX7,MAZDA=skin.MAZDA)[n]; lo,hi=(-x1,-x0) if s<0 else (x0,x1); L=cut(L,n,[(lo,y0),(hi,y0),(hi,y1),(lo,y1)],None,(0,1),None,lambda t:normal(t)[2]<-.2 and max(p[2] for p in t.P)<-1.8,lambda q,lo=lo,hi=hi,r=r,y0=y0,y1=y1:px(r[0]+(q[0]-lo)/(hi-lo)*(r[2]-r[0]),r[3]-(q[1]-y0)/(y1-y0)*(r[3]-r[1])),None)
    z0,z1,y0,y1=STICK
    for s in(-1,1): r=skin.STICKER; L=cut(L,'sticker',[(z0,y0),(z1,y0),(z1,y1),(z0,y1)],None,(2,1),None,lambda t,s=s:normal(t)[0]*s>.2 and t.P[0][0]*s>.3,lambda q,s=s:px(r[0]+((q[0]-z0) if s>0 else (z1-q[0]))/(z1-z0)*(r[2]-r[0]),r[3]-(q[1]-y0)/(y1-y0)*(r[3]-r[1])),None)
    return L
TAIL_EMBLEM=(-.053,.0400,.0318); NAME=(.262,.412,-.0715,-.0405); RX=(.283,.433,-.0715,-.0405); STICK=(-1.020,-.880,.095,.165)
def words():
    """the names' outlines, from the zip's own letters: right of the middle MAZDA, left RX-7"""
    V,F=body_._R[21]; V=np.stack([np.sign(V[:,0])*body_.XM(np.abs(V[:,0])),body_.YM(V[:,1])],1); o={}
    from shapely.geometry import Polygon; from shapely.ops import unary_union
    for n,s in(('RX7',-1),('MAZDA',1)):
        x0,x1,y0,y1=RX if s<0 else NAME; t=[Polygon(V[f]) for f in F if (V[f][:,0].mean()>0)==(s>0)]; g=unary_union([p.buffer(1e-5) for p in t if p.area>1e-9]).simplify(1e-4); lo=-x1 if s<0 else x0; f=lambda c:[((x-lo)/(x1-x0),(y-y0)/(y1-y0)) for x,y in c.coords]; o[n]=[f(r) for p in getattr(g,'geoms',[g]) for r in(p.exterior,*p.interiors)]
    return o
def lines(S,lid):
    """the doors', the hood's and the covers' lines, chart by chart, on the skin"""
    from shapely.geometry import Polygon, LineString
    from scipy.interpolate import LinearNDInterpolator
    W=body_.warp; V,F=S['body'][:2]; N,_=body_.facets(V,F); out=dict(side=[],top=[],front=[])
    up=np.unique(F[N[:,1]>.35]); h=ss.cKDTree(V[up][:,[0,2]])
    def height(x,z): d,i=h.query([x,z],k=12); w=1/(d+.004)**2; A=np.c_[np.ones(12),V[up[i]][:,[0,2]]-[x,z]]*w[:,None]**.5; return np.linalg.lstsq(A,V[up[i],1]*w**.5,rcond=1e-3)[0][0]
    parts=lambda g:[np.array(q.coords) for q in getattr(g,'geoms',[g]) if q.geom_type in('LineString','LinearRing') and q.length>.02]
    hood=Polygon(W(E_['hood'][0])[:,[0,2]]).buffer(0).buffer(.0115); runs=parts(LineString(lid.exterior.coords)); ex=hood.exterior.difference(lid.buffer(.012)); z_rear=[]
    for q in parts(ex):                         # not its rear edge, under the windscreen, nor the middle
        keep=[]
        for a,b in zip(q,q[1:]):
            m_=(a+b)/2; side=abs(b[1]-a[1])>abs(b[0]-a[0])*.8; ok=m_[0]>.004 and not(m_[1]<1.05 and not side)
            if ok: keep+=[a,b] if not keep else [b]
            elif keep: runs.append(np.array(keep)); keep=[]
        if keep: runs.append(np.array(keep))
    P=[[(x if x>.012 else 0,height(x,z),z) for x,z in LineString(r).segmentize(.02).coords] for r in runs]; out['top']=P; out['front']=P
    door=Polygon(W(E_['door'][0])[:,[2,1]]).buffer(0).buffer(.0105); belt=.02; keep=[]; q=np.array(door.exterior.segmentize(.01).coords); ok=q[:,1]<belt; k=np.flatnonzero(~ok)[0]; q=np.roll(q[:-1],-k,0); ok=np.roll(ok[:-1],-k)
    for p,o in zip(q,ok):
        if o: keep.append((.9,p[1],p[0]))
        elif keep: out['side'].append(keep); keep=[]
    if keep: out['side'].append(keep)
    return out
def mirrored(L): return [T([p*[-1,1,1] for p in t.P],[n*[-1,1,1] for n in t.N],[u.copy() for u in t.U],t.f) for t in L]
FEW=6; OF={}
def facing(half,rest):
    """the game draws a triangle from its front only: what is seen from behind is turned, what is seen from both sides doubled, what is never seen left out"""
    full=half+mirrored(half)+rest; f,r=E.seen(np.array([t.P for t in full]),np.array([normal(t) for t in full])); n=len(half); f,r=f[:n]+f[n:2*n],r[:n]+r[n:2*n]; new=[]; c=[0,0,0]; low=lambda t:t.f==1 and normal(t)[1]<-.8
    from collections import Counter; both=Counter()
    for t,a,b in zip(half,f,r):
        w=normal(t); back=T([p-w*.0012 for p in t.P[::-1]],[-q for q in t.N[::-1]],t.U[::-1],t.f)
        if a+b==0 and not low(t) and id(t) not in KEEP: c[2]+=1; continue
        if t.f==2 or low(t) or id(t) in KEEP: new.append(t)
        elif b>FEW and a<=b*.08: new.append(T(t.P[::-1],[-q for q in t.N[::-1]],t.U[::-1],t.f)); c[0]+=1
        elif b>3*FEW and b>.15*a and OF.get(id(t)) not in('inside','lip','mirror','nets'): new+=[t,back]; c[1]+=1; both[OF.get(id(t))]+=1
        else: new.append(t)
    print('  turned %d, given both sides %d, never seen %d'%tuple(c),dict(both)); return new
def build(source,model):
    global E_
    M=m.parse_fce(D.entries(source)['car.fce']); assert M.parts[0].triangles==638 and len(M.parts)==13,"not the car's own model"
    body_.load(model); S=pickle.load(open(CACHE,'rb')) if CACHE else Parts(); E_=S.edges; lid=lid_ring(S.edges); near=dict(S.at('near')); V,F=body_.weld(np.concatenate([t.P for t in near['body']]),np.arange(3*len(near['body'])).reshape(-1,3))
    near['cover']=tails(S.S['cover'][:2]); near['body']=vent(near['body']); glass,lens,on=clear(near['body']); dark,smoked=smoke(S.S['cover'][:2]); [print('  a lamp is %.0f mm behind its cover'%((on(*(c+unit(V3(.10,.06,1))*.010)[:2])[0][2]-c[2]-.010)*1000)) for c,_ in RINGS]; near['body']=lamps(near['body']); near.update(nets=nets(),rings=rings(),inside=inside((V,F))); print('  half: '+', '.join('%s %d'%(n,len(L)) for n,L in near.items())); H=[t for L in near.values() for t in L]; OF.update((id(t),n) for n,L in near.items() for t in L); D.orient(H,-1); W=[]; FW=[]
    for i in range(1,5):
        Q=np.concatenate([t[0] for t in D.tris(M,M.parts[i])]); lo,hi=Q.min(0),Q.max(0); c=(lo+hi)/2; o=M.parts[i].origin
        for f,out in((wheel,W),(far_wheel,FW)):
            w=f((hi[2]-lo[2])/2,(hi[0]-lo[0])/2,1 if c[0]>0 else -1); D.orient(w,-1)
            for t in w: t.P=[v+[c[0],o[1],o[2]] for v in t.P]
            out.append(w)
    one=pipes(); D.orient(one,-1); H=facing(H,one+[t for w in W for t in w]); caps=glass+dark; B=marks(H+mirrored(H))+one+caps+mirrored(caps); D.orient(B,-1)
    far=[t for _,L in S.at('far') for t in L]; far=lamps(far,2); far+=discs(S.S['cover'][0]); V,F=body_.weld(np.concatenate([t.P for t in far]),np.arange(3*len(far)).reshape(-1,3)); far+=nets()+inside((V,F),20); D.orient(far,-1); far=far+dark; far=far+mirrored(far); D.orient(far,-1)
    pop,glow=popup(S.S['body'][0],S.S['body'][1],lid); D.orient(pop,-1); P=pop+mirrored(pop); D.orient(P,-1); print('  pop-up lamps %d, wheels %s'%(len(P),[len(w) for w in W])); return M,B,W,far,FW,P,glow,(lines(S.S,lid),lens,smoked)
def pack(M,B,W,far,FW,P,glow,source):
    e=D.entries(source)['car.fce']; V=[];N=[];Ts=[];PS=[];F=[]; one=far+[t for w in FW for t in w]; new=[B,*W,far,*FW,one,one,P]
    for p,L in zip(M.parts,new):
        fv,ft=len(V),len(Ts); idx={}
        for t in L:
            ii=[]
            for q,n in zip(t.P,t.N):
                k=(k3(q),tuple(np.round(n,2)+0.))
                if k not in idx: idx[k]=len(V); V.append(tuple(q-p.origin)); N.append(tuple(n))
                ii.append(idx[k])
            Ts.append((ii,[tuple(u) for u in t.U])); F.append(t.f)
        PS.append((p.name,p.origin,fv,len(V)-fv,ft,len(Ts)-ft))
    b=bytearray(m._pack_fce(e[:m.HEADER_SIZE],V,N,Ts,PS)); at=m.HEADER_SIZE+struct.unpack_from('<I',b,0x18)[0]
    for i,f in enumerate(F): struct.pack_into('<I',b,at+i*0x38+0x1c,f)
    struct.pack_into('<6f',b,0x38,*(glow*[-1,1,1]),*glow); b[0x28:0x34]=e[0x28:0x34]          # the headlights' glow; the half size stays the game's
    return bytes(b)+bytes(max(0,struct.unpack_from('<I',b,4)[0]*0x84+0x1f04-len(b)))
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--model',required=True,help='"Mazda RX-7 FD.zip"'); ap.add_argument('--badge',help='a picture of the badge, on white'); ap.add_argument('--lines',choices=('doors-hood','none'),default='doors-hood'); ap.add_argument('--parts',help='the surfaces as an earlier run pickled them, to save a minute'); ap.add_argument('--install',action='store_true'); a=ap.parse_args(); global CACHE; CACHE=a.parts
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=D.entries(a.source)['car00.tga']; M,B,W,far,FW,P,glow,ln=build(a.source,a.model); fce=pack(M,B,W,far,FW,P,glow,a.source); (out/'car.fce').write_bytes(fce)
    rgb,al,sheet=skin.make(ln[0],a.badge,a.lines); skin.names(rgb,al,sheet,words()); skin.covers(rgb,al,*ln[1:]); hd=skin.picture(rgb,al); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small)
    old=Path(a.source)/'exhausts.json'; ex=json.loads(old.read_text()) if old.exists() else {}; (out/'exhausts.json').write_text(json.dumps(dict(ex,exhausts=[dict(x=x,y=y,z=round(PIPE_Z-.015,4),radius=PIPE_R) for x,y in PIPES]),indent=2)+'\n')
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model (body %d, wheels %d), %d in a far one; the file holds: %s'%(len(B)+sum(map(len,W)),len(B),sum(map(len,W)),len(far)+sum(map(len,FW)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        for name in('exhausts.json','car00-hd.png'): (car/name).write_bytes((out/name).read_bytes())
        print('installed in %s'%car)
if __name__=='__main__': main()
