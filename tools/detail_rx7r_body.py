"""The RX-7 Bathurst's new body, for tools/detail_rx7r.py: the surfaces of Leo's "Mazda RX-7 FD.zip", drawn to the game car's
wheels, length, width and height, in few triangles.  Half a car, its right one: x from the middle, y up, z ahead, metres.

The zip's panels stand apart by their gaps.  `sew` cuts their rolled edges off and joins them into one skin, which can then be
thinned without cracks; the gaps' own curves are kept (`gaps`), and the texture draws the doors', the hood's and the lamps'
covers' lines from them, so the lines are where the panels end."""
import collections, io, math, zipfile
import numpy as np, trimesh, scipy.spatial as ss
from scipy.interpolate import PchipInterpolator as PC
import detail_lgt1_body as E
from detail_lgt1_body import weld, clean, comps, boundary, fill, simplify, corners, shaded, seen
UNIT=.737                                                       # metres a unit of the zip
XM=PC((-.01,0,.60,.865,.945,1.0),(-.01127,0,.676,.975,1.028,1.06))        # across: the game's car is wide; the mirrors no wider than its own
YM=PC((-.70,-.448,-.308,.04,.17,.40,.615,.70),(-.873,-.612,-.462,-.100,.034,.274,.495,.582))
ZM=PC((-2.3,-2.126,-1.128,0,1.294,2.119,2.3),(-2.33,-2.153,-1.148,.0,1.315,2.160,2.345))        # along: the wheels and both ends where the game has them
def warp(P): P=np.asarray(P,float); return np.stack([XM(P[...,0]),YM(P[...,1]),ZM(P[...,2])],-1)
_R={}
def load(path):
    z=zipfile.ZipFile(path)
    for n in z.namelist():
        b=n.rsplit('/',1)[-1]
        if b.startswith('model_') and b.endswith('.obj'):
            t=trimesh.load(io.BytesIO(z.read(n)),file_type='obj',process=False,force='mesh'); V=np.array(t.vertices)*UNIT; _R[int(b[6:-4])]=weld(np.stack([V[:,1],V[:,2],-V[:,0]],1),np.array(t.faces)[:,::-1])        # the game's space is left-handed
def facets(V,F): a=np.cross(V[F[:,1]]-V[F[:,0]],V[F[:,2]]-V[F[:,0]]); s=np.linalg.norm(a,axis=1); return a/np.maximum(s,1e-12)[:,None],s/2
def directed(F):
    """the open edges, as their triangles go"""
    H={(f[i],f[(i+1)%3]):j for j,f in enumerate(F) for i in range(3)}; return [(a,b,j) for (a,b),j in H.items() if (b,a) not in H]
def onseg(p,A,B): d=B-A; t=np.clip(((p-A)*d).sum(1)/np.maximum((d*d).sum(1),1e-15),0,1); q=A+d*t[:,None]; return q,np.linalg.norm(q-p,axis=1),t
def rolled(V,F,l,reach=.015,rim=.0095,like=.94,wide=.030):
    """the panels without the edges that roll into a gap; and the gaps' points"""
    n,s=facets(V,F); C=V[F].mean(1); e=np.array([(a,b) for a,b,_ in directed(F)]); mid=np.concatenate([V[e[:,0]]*(1-t)+V[e[:,1]]*t for t in(0,.25,.5,.75)]); own=np.tile(l[e[:,0]],4); T=ss.cKDTree(mid); q=T.query_ball_point(mid,reach)
    gap=np.array([any(own[k]!=own[i] for k in r) for i,r in enumerate(q)]); G,go=mid[gap],own[gap]; face=l[F[:,0]]; drop=np.zeros(len(F),bool)
    for c in np.unique(face):
        f=np.flatnonzero(face==c); g=G[go==c]
        if not len(g): continue
        t=ss.cKDTree(g); d,_=t.query(C[f]); far=f[(d<rim+wide+.02)&(d>rim)]; ft=ss.cKDTree(C[far]) if len(far) else None
        if ft is None: continue
        for j in f[d<rim]:
            k=ft.query_ball_point(C[j],wide) or [ft.query(C[j])[1]]; k=far[k]; m=(n[k]*s[k][:,None]).sum(0); m/=max(np.linalg.norm(m),1e-12); drop[j]=n[j]@m<like
    return clean(V,F[~drop]),G
def sew(V,F,l,reach=.034):
    """panels that face each other over a gap, joined along its middle"""
    V=V.copy(); F=F.copy(); D=directed(F); nx,_=facets(V,F); A=np.array([a for a,_,_ in D]); B=np.array([b for _,b,_ in D]); J=np.array([j for *_,j in D]); own=l[A]; new=V.copy(); moved=[]
    for i,v in enumerate(A):
        ok=(own!=own[i])&(nx[J]@nx[J[i]]>.55)
        if not ok.any(): continue
        q,d,_=onseg(V[v],V[A[ok]],V[B[ok]]); k=d.argmin()
        if d[k]<reach: new[v]=(V[v]+q[k])/2; moved.append(v)
    V=new; F=[list(f) for f in F]; E_={(a,b):j for a,b,j in D}; own={a:o for a,o in zip(A,own)}; same={}
    def root(v):
        while v in same: v=same[v]
        return v
    for v in moved:
        r=root(v); ks=[(a,b) for a,b in E_ if own[a]!=own[v] and root(a)!=r and root(b)!=r]
        ka=np.array(ks); q,d,t=onseg(V[r],V[[root(a) for a in ka[:,0]]],V[[root(b) for b in ka[:,1]]]); k=d.argmin()
        if d[k]>.008: continue
        a,b=ks[k]; L=np.linalg.norm(V[root(a)]-V[root(b)]); w=a if t[k]*L<.003 else b if (1-t[k])*L<.003 else None
        if w is not None:
            w=root(w)
            if w!=r: same[r]=w
        else:                                                    # its point goes into the other panel's edge
            j=E_.pop((a,b)); f=F[j]; i=[i for i in range(3) if f[i]==a and f[(i+1)%3]==b]
            if not i: continue
            c=f[(i[0]+2)%3]; F[j]=[a,r,c]; F.append([r,b,c]); own.setdefault(r,own[v]); o=own[a]; E_[(a,r)]=j; E_[(r,b)]=len(F)-1
            for x in((c,a),):
                pass
            for (x,y),jj in list(E_.items()):
                if jj==j and (x,y)==(b,c): E_[(x,y)]=len(F)-1
    F=np.array([[root(x) for x in f] for f in F]); return clean(V,F)
def patch(V,F,most=.075):
    """what is left open and small, closed"""
    nx=collections.defaultdict(list); [nx[b].append(a) for a,b,_ in directed(F)]; V=list(V); new=[]
    def close(r):
        q=np.array([V[i] for i in r])
        if len(r)==3: new.append(tuple(r))
        elif len(r)>3 and np.ptp(q,0).max()<most: V.append(q.mean(0)); new.extend((r[i],r[(i+1)%len(r)],len(V)-1) for i in range(len(r)))
    for a in list(nx):
        r=[a]
        while r and nx[r[-1]]:
            b=nx[r[-1]].pop()
            if b in r: k=r.index(b); close(r[k:]); r=r[:k+1]
            else: r.append(b)
    return np.array(V),np.vstack([F,np.array(new)]) if new else F
def notches(V,F,near=.016,most=.11):
    """nicks in an open edge, where a gap ran out into it, closed"""
    new=[]
    for r in rim(V,F):
        shut=np.allclose(r[0],r[-1]); q=r[:-1] if shut else r; n=len(q); i=0
        if n<8: continue
        ln=np.r_[0,np.cumsum(np.linalg.norm(np.diff(np.concatenate([q,q[:1]]),axis=0),axis=1))]
        while i<n-3:
            best=None
            for j in range(i+2,min(i+40,n)):
                run=ln[j]-ln[i]
                if run>most: break
                if np.linalg.norm(q[j]-q[i])<min(near,run*.42) and run>.018: best=j
            if best is None: i+=1; continue
            k=q[i:best+1]; new+=[(k[0],k[t+1],k[t]) for t in range(1,len(k)-1)]; i=best
    if not new: return V,F
    A=np.array(new).reshape(-1,3); return weld(np.concatenate([V,A]),np.concatenate([F,np.arange(len(A)).reshape(-1,3)+len(V)]))
def relay(V,F,poly,raw,grid=.016,arch=None):
    """a piece of the flank laid again, smooth and whole: poly is its outline from the side (z, y), raw the points it goes through"""
    import shapely
    from shapely.geometry import Polygon, Point
    from scipy.interpolate import LinearNDInterpolator
    n,_=facets(V,F); Q=V[F][...,[2,1]]; near=np.flatnonzero((V[F][...,0].mean(1)>.75)&(Q.min(1)<poly.bounds[2:]).all(1)&(Q.max(1)>poly.bounds[:2]).all(1)); drop=np.zeros(len(F),bool); new=[]; edge=[]; bd=poly.boundary
    for j in near:
        q=Q[j]; t=Polygon(q)
        if t.area<1e-9:
            drop[j]=poly.contains(Point(q.mean(0))); continue
        if not t.intersects(poly) or t.intersection(poly).area<1e-9: continue
        drop[j]=True; g=t.difference(poly)
        if g.area<1e-9 or n[j,0]<.3: continue
        A=np.linalg.inv(np.array([q[1]-q[0],q[2]-q[0]]).T); X=V[F[j]][:,0]
        def at(p): u,v=A@(np.array(p)-q[0]); return X[0]*(1-u-v)+X[1]*u+X[2]*v
        for h in getattr(g,'geoms',[g]):
            if h.geom_type!='Polygon' or h.area<1e-9: continue
            for c in shapely.constrained_delaunay_triangles(h).geoms:
                k=[(at(p),p[1],p[0]) for p in list(c.exterior.coords)[:3]]; new.append(k)
                edge+=[v for v in k if bd.distance(Point(v[2],v[1]))<1e-6]
    e=np.unique(np.round(edge,6),axis=0); e=e[np.argsort([bd.project(Point(v[2],v[1])) for v in e])]; keep=[0]+[i for i in range(1,len(e)) if np.linalg.norm(e[i,1:]-e[i-1,1:])>1e-5]; e=e[keep]
    if arch:                                    # where the piece is open to a wheel arch: its edge goes round the wheel's middle
        o=[]
        for a,b in zip(e,np.roll(e,-1,0)):
            o.append(a); w=lambda p:(math.hypot(p[2]-arch[0],p[1]-arch[1]),math.atan2(p[1]-arch[1],p[2]-arch[0])); (r0,t0),(r1,t1)=w(a),w(b); t1+=2*math.pi*round((t0-t1)/2/math.pi); k=int(np.linalg.norm((b-a)[1:])/(grid*.8))
            if k and min(r0,r1)<.44 and abs(r0-r1)<.05:
                for i in range(1,k+1): u=i/(k+1); R_=r0+(r1-r0)*u; T_=t0+(t1-t0)*u; o.append(np.array([a[0]+(b[0]-a[0])*u,arch[1]+R_*math.sin(T_),arch[0]+R_*math.cos(T_)]))
        e=np.array(o)
    q=e[:,[2,1]]; f=LinearNDInterpolator(np.concatenate([raw[:,[2,1]],q]),np.concatenate([raw[:,0],e[:,0]]))
    a,b,c_,d=poly.bounds; g=np.array([(x,y) for x in np.arange(a,c_,grid) for y in np.arange(b,d,grid) if poly.contains(Point(x,y)) and np.hypot(*(q-(x,y)).T).min()>grid*.45 and bd.distance(Point(x,y))>grid*.3]).reshape(-1,2); W=np.concatenate([e,np.c_[f(g),g[:,1],g[:,0]]]); A=np.concatenate([q,g]); hole=Polygon(q).buffer(1e-6)
    T=ss.Delaunay(A).simplices; T=np.array([t for t in T if hole.contains(Point(A[t].mean(0))) and Polygon(A[t]).area>1e-9]); K=np.array(new).reshape(-1,3); G=np.concatenate([T,np.arange(len(K)).reshape(-1,3)+len(W)]); W=np.concatenate([W,K]); n,_=facets(W,G); G[n[:,0]<0]=G[n[:,0]<0][:,::-1]; return weld(np.concatenate([V,W]),np.concatenate([F[~drop],G+len(V)]))
def thin(V,F,n,weight=None):
    """few triangles; past the middle a strip of the other half goes along, so the middle stays in its plane"""
    if n>=len(F): return V,F
    if V[:,0].min()>1e-6: return simplify(V,F,n,weight)
    c=V[F][...,0].min(1)<.25; W,G=weld(np.concatenate([V,V*[-1,1,1]]),np.concatenate([F,F[c][:,::-1]+len(V)])); w=None if weight is None else weight[ss.cKDTree(V*[1,1,1]).query(np.abs(W)*[1,0,0]+W*[0,1,1])[1]]; W,G=simplify(W,G,int(n*len(G)/len(F)),w); W,G=right(W,G); i=np.unique(boundary(G)); i=i[W[i,0]<.014]; W[i,0]=0; return clean(W,G)
def right(V,F):
    t=trimesh.Trimesh(V,F,process=False).slice_plane([0,0,0],[1,0,0]); V,F=weld(np.array(t.vertices),np.array(t.faces)); V[np.abs(V[:,0])<2e-3,0]=0; return clean(V,F)
def piece(i,pick=None):
    V,F=right(*_R[i])
    if pick: l=comps(V,F); ok=[k for k in np.unique(l[F[:,0]]) if pick(V[l==k].min(0),V[l==k].max(0))]; V,F=clean(V,F[np.isin(l[F[:,0]],ok)])
    return V,F
HOLDER=((-.2306,2.102),(-.229,2.105),(-.228,2.1065),(-.226,2.1075),(-.218,2.108),(-.208,2.107),(-.197,2.104),(-.184,2.099),(-.170,2.092),(-.154,2.083),(-.139,2.074),(-.126,2.065),(-.114,2.055),(-.103,2.045),(-.094,2.036),(-.084,2.025),(-.072,2.010))          # the front bumper's section beside the plate's holder: y, z
def bare(V,F):
    """the front bumper without the plate's holder: the section beside it, carried on across with the bumper's own bulge"""
    from shapely.geometry import Polygon, Point
    h=np.array(HOLDER); at=lambda x,y:np.interp(y,h[:,0],h[:,1])+.35*(.0576-x*x); x,y,z=V.T; b=(x<.215)&(y>-.2312)&(y<-.0835)&(z>2.03); V=V.copy(); V[b,2]=np.where((x[b]<1e-3)&(y[b]>-.2285),at(x[b],y[b]),np.minimum(z[b],at(x[b],y[b]))); c=V[F].mean(1); out=(c[:,0]<.215)&(c[:,1]>-.2303)&(c[:,1]<-.076)&(c[:,2]>2.005); R=F[out]; loops=rim(V,R)
    idx={tuple(v):i for i,v in enumerate(V)}; r=[idx[tuple(v)] for v in loops[0]][:-1]; q=V[r][:,:2]; poly=Polygon(q).buffer(0); g=np.array([(x,y) for x in np.arange(0,.22,.022) for y in np.arange(-.222,-.08,.0145) if poly.buffer(-.007 if x else 0).contains(Point(max(x,.008),y)) and np.hypot(*(q-(x,y)).T).min()>.007]); A=np.concatenate([q,g]); W=np.concatenate([V[r],np.c_[g,at(g[:,0],g[:,1])]])
    T=ss.Delaunay(A).simplices; T=np.array([t for t in T if poly.buffer(1e-5).contains(Point(A[t].mean(0))) and Polygon(A[t]).area>1e-7]); n,_=facets(W,T); T[n[:,2]<0]=T[n[:,2]<0][:,::-1]
    return weld(np.concatenate([V,W]),np.concatenate([F[~out],T+len(V)]))
def names(V,F):
    """which panel each part of model 24 is"""
    l=comps(V,F); o={}
    for k in np.unique(l):
        a,b=V[l==k].min(0),V[l==k].max(0)
        o[k]='mirror' if b[0]>.90 else 'spoiler' if a[1]>.19 and b[2]<-1.5 else 'hatch' if a[1]>.15 and b[2]<-.6 else 'hood' if a[0]<.01 and a[2]>.5 and b[1]>.15 and a[1]>-.1 else 'door' if a[0]>.6 and b[2]<.6 and a[2]<-.6 and b[1]>.2 else 'sill' if a[0]>.8 and b[2]<.5 else 'vent' if a[0]>.8 and a[2]>.6 else 'fender' if a[0]>.6 else 'nose' if a[2]>1.5 else 'tail' if b[2]<-1.7 else 'shell'
    return l,o
def body():
    """the skin in one piece with the lamps' covers in it; the gaps' curves by panel; the loose parts (mirror, spoiler)"""
    V,F=right(*_R[24]); l,o=names(V,F); part=lambda n:clean(V,F[np.isin(l[F[:,0]],[k for k in o if o[k]==n])]); W,G=right(*_R[65]); loose={n:part(n) for n in('mirror','spoiler')}
    keep=[n for n in o.values() if n not in loose]; P=[part(n) for n in keep]+[(W,G)]; keep.append('lid'); P=[bare(*p) if n=='nose' else patch(*p,.19) if n=='vent' else p for n,p in zip(keep,P)]
    off=np.cumsum([0]+[len(p[0]) for p in P]); A=np.concatenate([p[0] for p in P]); B=np.concatenate([p[1]+k for p,k in zip(P,off)]); tag=np.concatenate([np.full(len(p[0]),i) for i,p in enumerate(P)]); T=ss.cKDTree(A)
    tag0=tag; A2,B2=A,B
    for step in(dict(rim=.030,like=.45,wide=.045),{},dict(reach=.03)): (A2,B2),_=rolled(A2,B2,tag,**step); tag=tag0[T.query(A2)[1]]
    lines={n:rim(A2,B2[tag[B2[:,0]]==i]) for i,n in enumerate(keep)}; S=sew(A2,B2,tag); print('  sewn: %d open edges, %d before'%(len(boundary(S[1])),len(boundary(B2)))); S=patch(*E.close_gaps(*S,.006)); from shapely.geometry import Polygon, box
    back=lambda a,b,c,d:box(*[float(np.interp(v,f(g),g)) for v,f,g in((a,ZM,np.linspace(-2.1,2.1,2001)),(b,YM,np.linspace(-.44,.6,2001)),(c,ZM,np.linspace(-2.1,2.1,2001)),(d,YM,np.linspace(-.44,.6,2001)))]); NICKS=back(1.590,-.350,1.700,-.235),back(-.810,-.420,-.735,-.285)          # where three panels meet at an arch
    n,_=facets(V,F); top=F[(n[:,0]>.72)&(V[F][...,0].min(1)>.75)]; raw=V[np.unique(top)]; ring=max(rim(*part('vent')),key=len)          # what looks sideways, as it was before the sewing
    for q in(Polygon(ring[:,[2,1]]).buffer(.022),box(.53,-.41,.60,-.27),): S=relay(*S,q,raw)
    for q,c in zip(NICKS,((1.294,-.320),(-1.128,-.320))): S=relay(*S,q,raw,.013,c)
    S=lamp(*S,lines['lid'][0]); return notches(*S),lines,loose
def lamp_line():
    """the headlamp's outline from ahead, as the zip's own glass has it (not yet warped): x, y"""
    return max(rim(*piece(51)),key=len)[:-1]
def lamp(V,F,lid):
    """the skin carried on smoothly across the headlamp's opening, which is cut again later with a clean edge"""
    from shapely.geometry import Polygon, Point
    from scipy.interpolate import RBFInterpolator
    from shapely import affinity
    from shapely.ops import unary_union
    t=math.radians(38); Q=np.array([[1,0,0],[0,math.cos(t),-math.sin(t)],[0,math.sin(t),math.cos(t)]]); z=V[:,2]; V=V@Q.T          # seen from ahead and above, as both the lamp and its cover are seen well from there
    q=Polygon((lamp_line()@Q.T)[:,:2]).buffer(0); poly=q.buffer(.024).union(affinity.translate(q,.006,.034).buffer(.034)); e=lid@Q.T; low=e[:,1]<np.median(e[:,1])+.01; poly=poly.union(unary_union([Point(*p[:2]).buffer(.017) for p in e[low]])).buffer(.012).buffer(-.012); poly=Polygon(poly.exterior); n,_=facets(V,F); i=np.unique(F[(n[:,2]>.25)&(z[F].min(1)>1.6)]); i=i[[(lambda p:poly.buffer(.07).contains(p) and not q.buffer(.013).contains(p))(Point(*V[k,:2])) for k in i]]
    raw=V[i]; k=np.unique((raw[:,:2]/.006).round(),axis=0,return_index=True)[1]; raw=raw[k]; h=RBFInterpolator(raw[:,:2],raw[:,2],neighbors=120,smoothing=1e-5,kernel='thin_plate_spline'); a,b,c,d=poly.buffer(.01).bounds; g=np.array([(x,y) for x in np.arange(a,c,.007) for y in np.arange(b,d,.007)]); g=np.c_[g,h(g)]
    W,G=relay(V[:,::-1].copy(),F[:,::-1],Polygon(np.array(poly.exterior.simplify(5e-4).coords)),g[:,::-1],.013); return W[:,::-1]@Q,G[:,::-1]
def rim(V,F):
    """a panel's outlines, each a run of points"""
    nx={a:b for a,b,_ in directed(F)}; out=[]
    while nx:
        a,b=nx.popitem(); r=[a,b]
        while b in nx: b=nx.pop(b); r.append(b)
        out.append(V[r])
    return sorted(out,key=len,reverse=True)
