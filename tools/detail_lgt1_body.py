"""The Elise GT1's new body, for tools/detail_lgt1.py: the shape of Leo's "2006 Lotus Elise.zip", drawn to the game car's
wheels, length, width and height, in few triangles.  Half a car, its right one: x from the middle, y up, z ahead, metres.

The zip's panel gaps are closed (the texture has the lines), what cannot be seen is left out, and Blender's edge collapse
brings each piece to its share of the triangles."""
import collections, io, math, zipfile
import numpy as np, trimesh, scipy.sparse as sp, scipy.sparse.csgraph as cg, scipy.spatial as ss
from scipy.interpolate import PchipInterpolator as PC
ZM=PC((-2.2,-1.85,-1.51,-1.15,-.79,.0,.80,1.15,1.50,1.93,2.2),(-2.66,-2.165,-1.679,-1.294,-.909,.045,1.005,1.360,1.715,2.215,2.52))       # along: the wheels and both ends where the game has them
XT=PC((-.01,0,.33,.47,.485,.625,.72,.86,1.0),(-.0128,0,.422,.562,.580,.722,.848,1.024,1.19))                                              # across, at the tail lamps: they stay round
step=lambda t:(lambda u:u*u*(3-2*u))(np.clip(t,0,1))
def warp(P):
    P=np.array(P,float); x,y,z=np.abs(P[...,0]),P[...,1],P[...,2]; X=x*1.19
    t=step((-z-1.45)/.18)*step((y-.44)/.10); X=X*(1-t)+XT(np.minimum(x,.99))*t
    X+=.034*step((z-.45)/.35)*step((x-.55)/.26)*(1-step((z-1.62)/.25))                   # the game's front wheels are wider apart
    m=(x>.745)&(y>.62)&(z>.25)&(z<.45); X=np.where(m,.745*1.19+(x-.745)*.76,X)            # the mirrors: no wider than the game's car
    Y=y-.435; h=step((Y+.16)/.12)*(1-step((Y-.10)/.16)); Y=Y+h*(.052*step(1-np.abs(z+1.15)/.62)+.046*step(1-np.abs(z-1.15)/.60))          # and its wheels are higher
    return np.stack([X,Y,ZM(z)],-1)
_R={}
def load(path):
    z=zipfile.ZipFile(path)
    for n in z.namelist():
        b=n.rsplit('/',1)[-1]
        if b.startswith('model_') and b.endswith('.obj'): t=trimesh.load(io.BytesIO(z.read(n)),file_type='obj',process=False,force='mesh'); _R[int(b[6:-4])]=weld(np.array(t.vertices),np.array(t.faces))
def weld(V,F,q=1e-4):
    k=np.round(V/q).astype(np.int64); _,i,inv=np.unique(k,axis=0,return_index=True,return_inverse=True); return clean(V[i],inv.ravel()[F])
def clean(V,F):
    F=F[(F[:,0]!=F[:,1])&(F[:,1]!=F[:,2])&(F[:,0]!=F[:,2])]; u,inv=np.unique(F,return_inverse=True); return V[u],inv.reshape(-1,3)
def comps(V,F): return cg.connected_components(sp.coo_matrix((np.ones(len(F)*3),(F.ravel(),np.roll(F,1,1).ravel())),(len(V),)*2),False)[1]
def boundary(F):
    E=collections.Counter(tuple(sorted((f[i],f[(i+1)%3]))) for f in F for i in range(3)); return np.array([e for e,n in E.items() if n==1])
def close_gaps(V,F,d=.0045):
    b=np.unique(boundary(F)); p=list(ss.cKDTree(V[b]).query_pairs(d)); n,l=cg.connected_components(sp.coo_matrix((np.ones(len(p)),([b[i] for i,_ in p],[b[j] for _,j in p])),(len(V),)*2),False); s=np.zeros((n,3)); np.add.at(s,l,V); s/=np.bincount(l)[:,None]; return clean(s,l[F])
def fold(V,F,d):
    """grooves and chamfers narrower than d drawn together, at the height of the skin beside them"""
    N=np.array(trimesh.Trimesh(V,F,process=False).vertex_normals); p=np.array(list(ss.cKDTree(V).query_pairs(d))); mid=np.abs(V[:,0])<1e-3; p=p[mid[p[:,0]]==mid[p[:,1]]]
    n,l=cg.connected_components(sp.coo_matrix((np.ones(len(p)),(p[:,0],p[:,1])),(len(V),)*2),False); S=np.zeros((n,3)); order=np.argsort(l)
    for k,i in enumerate(np.split(order,np.cumsum(np.bincount(l))[:-1])):
        m=N[i].sum(0); m/=max(np.linalg.norm(m),1e-9); h=V[i]@m; S[k]=V[i[h>=h.max()-.0015]].mean(0)
    F=l[F]; k=np.sort(F,1); _,i,c=np.unique(k,axis=0,return_index=True,return_counts=True); return clean(S,F[np.sort(i[c%2==1])])
def half(V,F):
    t=trimesh.Trimesh(V,F,process=False).slice_plane([0,0,0],[1,0,0]); V,F=weld(np.array(t.vertices),np.array(t.faces)); V[np.abs(V[:,0])<2e-3,0]=0; return clean(V,F)
def piece(i,pick=None):
    """the half of a model of the zip; pick: which of its loose parts, by their (low, high) corners"""
    V,F=half(*_R[i])
    if pick: l=comps(V,F); ok=[k for k in np.unique(l[F[:,0]]) if pick(V[l==k].min(0),V[l==k].max(0))]; V,F=clean(V,F[np.isin(l[F[:,0]],ok)])
    return V,F
def fill(V,F,most=.065):
    """small holes closed"""
    E={(f[i],f[(i+1)%3]) for f in F for i in range(3)}; nx={b:a for a,b in E if (b,a) not in E}; new=[]; seen=set()
    for a in list(nx):
        if a in seen: continue
        r=[a]; b=nx[a]
        while b!=a and b in nx and len(r)<14 and b not in r: r.append(b); b=nx[b]
        if b==a and 2<len(r)<13 and (np.ptp(V[r],0).max()<most or len(r)<5): seen|=set(r); new+=[(r[0],r[i],r[i+1]) for i in range(1,len(r)-1)]
    return V,np.vstack([F,np.array(new)]) if new else F
def body(d=.0075):
    V,F=_R[9]; l=comps(V,F); lid=[k for k in np.unique(l) if (np.abs(V[l==k]).min(0)[0]>.76 and np.ptp(V[l==k],0).max()<.06)]          # the fuel's lid: gone, its hole closed
    return fill(*fold(*half(*close_gaps(*clean(V,F[~np.isin(l[F[:,0]],lid)]))),d))
def simplify(V,F,n,weight=None):
    if n>=len(F): return V,F
    import bpy
    me=bpy.data.meshes.new('s'); me.from_pydata(V.tolist(),[],F.tolist()); o=bpy.data.objects.new('s',me); bpy.context.scene.collection.objects.link(o); q=o.modifiers.new('d','DECIMATE'); q.ratio=n/len(F); q.use_collapse_triangulate=True
    if weight is not None:
        g=o.vertex_groups.new(name='w'); [g.add([i],float(w),'REPLACE') for i,w in enumerate(weight)]; q.vertex_group='w'; q.vertex_group_factor=1.
    e=o.evaluated_get(bpy.context.evaluated_depsgraph_get()).to_mesh(); W=np.array([v.co[:] for v in e.vertices]); G=np.array([p.vertices[:] for p in e.polygons]); bpy.data.objects.remove(o); W[np.abs(W[:,0])<2e-3,0]=0; return clean(W,G)
def corners(V,F,edge):
    """a normal for each corner of each triangle: smooth, but for edges sharper than this (degrees)"""
    a=np.cross(V[F[:,1]]-V[F[:,0]],V[F[:,2]]-V[F[:,0]]); u=a/np.maximum(np.linalg.norm(a,axis=1,keepdims=True),1e-12); at=collections.defaultdict(list); E=collections.defaultdict(list); cs=math.cos(math.radians(edge))
    for j,f in enumerate(F):
        for i in range(3): at[f[i]].append((j,i)); E[tuple(sorted((f[i],f[(i+1)%3])))].append(j)
    N=np.zeros((len(F),3,3)); G=np.zeros((len(F),3),int); g=0
    for v,l in at.items():
        par={j:j for j,_ in l}
        def fd(x):
            while par[x]!=x: x=par[x]
            return x
        for j,i in l:
            for w in(F[j][(i+1)%3],F[j][(i+2)%3]):
                for o in E[tuple(sorted((v,w)))]:
                    if o in par and u[o]@u[j]>cs: par[fd(o)]=fd(j)
        ids={}; s=collections.defaultdict(lambda:np.zeros(3))
        for j,i in l: r=fd(j); ids.setdefault(r,g+len(ids)); p,q=V[F[j][(i+1)%3]]-V[v],V[F[j][(i+2)%3]]-V[v]; s[r]+=u[j]*math.acos(np.clip(p@q/max(np.linalg.norm(p)*np.linalg.norm(q),1e-12),-1,1))
        for j,i in l:
            r=fd(j); G[j,i]=ids[r]; n=s[r].copy()
            if abs(V[v][0])<1e-6: n[0]=0
            N[j,i]=n/max(np.linalg.norm(n),1e-9)
        g+=len(ids)
    return N,G,u
def shaded(V,F,W,H,edge):
    """the few triangles (W,H) with the shading of the many (V,F)"""
    N,_,_=corners(V,F,edge); _,G,u=corners(W,H,edge); C=W[H].mean(1,keepdims=True); q=W[H]*.93+C*.07; t=trimesh.Trimesh(V,F,process=False); p,_,j=trimesh.proximity.closest_point(t,q.reshape(-1,3)); b=np.clip(trimesh.triangles.points_to_barycentric(V[F[j]],p),0,1); n=(N[j]*b[...,None]).sum(1).reshape(-1,3,3); un=np.repeat(u[:,None],3,1); bad=(n*un).sum(-1)<.45; n[bad]=un[bad]
    s=np.zeros((G.max()+1,3)); np.add.at(s,G.ravel(),n.reshape(-1,3)); s/=np.maximum(np.linalg.norm(s,axis=1,keepdims=True),1e-9); n=s[G]; n[...,0]=np.where(np.abs(W[H][...,0])<1e-6,0,n[...,0]); n/=np.maximum(np.linalg.norm(n,axis=-1,keepdims=True),1e-9); bad=(n*un).sum(-1)<.15; n[bad]=un[bad]; return n
def seen(P,N,size=760):
    """how many pixels of each triangle (P: n,3,3; its way out N) are seen from its front and from its back, from all round the car"""
    front,rear=np.zeros(len(P)),np.zeros(len(P)); g=[(a,e) for e,k in((-4,10),(9,14),(28,10),(52,6)) for a in np.arange(k)*180./(k-1 or 1)]          # one side is enough: the car is the same on both
    for a,e in g:
        a,e=math.radians(a),math.radians(e); d=np.array([math.sin(a)*math.cos(e),math.sin(e),math.cos(a)*math.cos(e)]); u=np.cross([0,1.,0],d); u/=np.linalg.norm(u); v=np.cross(d,u); k=size/4.6; X=(P@u+2.3)*k; Y=(P@v+2.3)*k; Z=P@d; H=size; zb=np.full((H,size),-9.); ib=np.full((H,size),-1)
        A=(X[:,1]-X[:,0])*(Y[:,2]-Y[:,0])-(X[:,2]-X[:,0])*(Y[:,1]-Y[:,0])
        x0,x1,y0,y1=[f(q).astype(int) for q,f in((X.min(1),np.floor),(X.max(1),np.ceil),(Y.min(1),np.floor),(Y.max(1),np.ceil))]
        for i in np.flatnonzero((np.abs(A)>.02)&(x1>0)&(y1>0)&(x0<size)&(y0<H)):
            r,q=np.arange(max(y0[i],0),min(y1[i]+1,H))[:,None]+.5,np.arange(max(x0[i],0),min(x1[i]+1,size))[None]+.5; s=((q-X[i,0])*(Y[i,2]-Y[i,0])-(r-Y[i,0])*(X[i,2]-X[i,0]))/A[i]; t=((r-Y[i,0])*(X[i,1]-X[i,0])-(q-X[i,0])*(Y[i,1]-Y[i,0]))/A[i]; w=1-s-t; z=w*Z[i,0]+s*Z[i,1]+t*Z[i,2]; c=slice(max(y0[i],0),min(y1[i]+1,H)),slice(max(x0[i],0),min(x1[i]+1,size)); ok=(s>=0)&(t>=0)&(w>=0)&(z>zb[c]); zb[c][ok]=z[ok]; ib[c][ok]=i
        n=np.bincount(ib[ib>=0],minlength=len(P)); f=N@d>0; front+=n*f; rear+=n*~f
    return front,rear
