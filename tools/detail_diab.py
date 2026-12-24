#!/usr/bin/env python3
"""The Diablo SV (diab) in detail: its own model with its grilles, lamps and vents cut in, a wing with
thickness, new wheels and pipes, and its texture at 2048.

    python3 tools/detail_diab.py FROM OUT [--badge emblem.png] [--script script.png] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (256) and car00-hd.png
(2048, what NFS_CAR_SKINS draws).  --badge is the shield for the nose, --script the chrome
lettering for the grille at the tail; without them neither is there.  Of the panel gaps only the
doors', the hood's and the lamp covers' are drawn.  tools/detail_corv.py has the tools (smoothing, cutting) and what
they need; tools/detail_diab_skin.py draws the texture and has the details' outlines.
TECHNICAL.md, "The Diablo in detail".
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
import detail_diab_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, Inset, unit, k3

CAR='diab'; EXHAUSTS=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR/'exhausts.json'; S=skin.S      # px: of the 256 picture x 6 (0..1536, y down)
def px(x,y): return np.array([x/S,1-y/S])
def uvpx(u): return np.asarray(u)*[S,-S]+[0,S]
D.px,D.uvpx=px,uvpx                               # the tools' too
D.skin=skin                                       # whose lamp covers, lamp face and swatches popups() takes
D.MERGE_DEG=52; D.SPLIT_EPS=.0075; D.SHADE_DEG=30; D.SHADE_LEN=.34; D.CORNER_DEG=50; D.LINE_EPS=.0045
D.BULGE=.016; D.LINE_BULGE=.028; D.LIMIT=.022; PASSES=2
D.LID_HINGE=((786,91),(786,169.5)); D.LID_FACE=((826,180.5),(820.5,102)); D.LID_RISE=.142; D.LID_TILT=.075; D.LID_FROM=-1e-3
TYRE_SEG=24; EXH_SEG=12; LAMP_SEG=22
SW=lambda n:px(*skin.SWATCH[n]); V3=lambda *v:np.array(v,float)
# the planes the details are drawn on, in mm
TAIL=lambda P:(P[0]*1e3,P[1]*1e3); SIDE=lambda P:(P[2]*1e3,P[1]*1e3); ABOVE=lambda P:(P[0]*1e3,P[2]*1e3); EITHER=lambda P:(abs(P[0])*1e3,P[2]*1e3); ACROSS=lambda P:(abs(P[0])*1e3,P[1]*1e3)
def normal(t): n=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]); return unit(n*np.sign(n@sum(t.N) or 1))
def cut(name,outline,depth,proj,push,pick,uv=None,wall=None,rings=(),flat=False):
    """a detail measured in metres on one of the planes, cut into the body and pushed in"""
    I=Inset(name,Polygon(skin.MM(outline)) if isinstance(outline,list) else outline,None if flat else (depth if callable(depth) else lambda p:depth),[skin.MM(r) for r in rings],uv=uv,wall=wall)
    I.proj,I.push,I.pick=proj,push,pick; return I
back=lambda t:max(p[2] for p in t.P)<-1.95 and normal(t)[2]<-.45
ahead=lambda t:min(p[2] for p in t.P)>1.95 and normal(t)[2]>.40
def picture(r,x0,y0,x1,y1,flip=False):
    """a picture r (px box, upright) over a box in metres; flip: the car's left, or what is seen from ahead"""
    a,b,d,e=r
    def f(p): u=(p[0]/1e3-x0)/(x1-x0); v=(p[1]/1e3-y0)/(y1-y0); return px(a+(d-a)*(1-u if flip else u),e-(e-b)*v)
    return f
def mirror(o): return [(-x,y) for x,y in o]
def circle(x,y,r,n=LAMP_SEG): return [(x+r*math.cos(2*math.pi*i/n),y+r*math.sin(2*math.pi*i/n)) for i in range(n)]
def bounds(o): a=np.array(o); return (*a.min(0),*a.max(0))
IN_T,IN_F,DOWN=V3(0,0,1),V3(0,0,-1),V3(0,-1,0)    # the ways in: at the tail, at the nose, from above
GRILLE_DEPTH=.024; COVE=(-.372,-.08,-.74,1.01); CARD=(.86,2.06)                # metres; the underside: half its width, its front end
def insets(base):
    black,dark,body,satin=lambda p:SW('black'),lambda p:SW('dark'),lambda p:SW('body'),lambda p:SW('satin')
    # the tail: the lamps' black housings, each lamp in its own round pocket, its glass domed
    for sg in(-1,1):
        o=lambda q:q if sg>0 else mirror(q); half=lambda t,sg=sg:back(t) and sum(p[0] for p in t.P)*sg>0
        yield cut('lamp housing',o(skin.HOUSING),0,TAIL,IN_T,half,uv=satin,flat=True)
        for k,x,y,r in skin.LAMPS:
            X,Y,R=skin.LAMP[k]; x*=sg
            yield cut('tail lamp '+k,circle(x,y,r),lambda p,x=x,y=y,r=r:.018-.012*(1-min(1,math.hypot(p[0]/1e3-x,p[1]/1e3-y)/r)**2),TAIL,IN_T,half,uv=lambda p,x=x,y=y,r=r,X=X,Y=Y,R=R:px(X+(p[0]/1e3-x)/r*R,Y-(p[1]/1e3-y)/r*R),wall=SW('black'),rings=[circle(x,y,r*.62,10)])
        yield cut('rear vent',o(skin.VENT),.050,TAIL,IN_T,half,wall=SW('dark'))
        x0,y0,x1,y1=bounds(o(skin.REVERSE)); yield cut('reversing lamp',o(skin.REVERSE),.007,TAIL,IN_T,half,uv=picture(skin.CLEAR,x0,y0,x1,y1),wall=SW('black'))
        x0,y0,x1,y1=bounds(o(skin.REAR_TURN)); yield cut('bumper reflector',o(skin.REAR_TURN),.006,TAIL,IN_T,half,uv=picture(skin.AMBER,x0,y0,x1,y1),wall=SW('black'))
    yield cut('tail panel',skin.PANEL,0,TAIL,IN_T,back,uv=satin,flat=True)
    yield cut('tail grille',skin.GRILLE,GRILLE_DEPTH,TAIL,IN_T,back,uv=lambda p:px(skin.RX(p[0]/1e3),skin.RY(p[1]/1e3)),wall=SW('dark'))
    yield cut('plate recess',skin.PLATE,.014,TAIL,IN_T,back,wall=SW('shade'))
    # the nose
    for sg in(-1,1):
        o=lambda q:q if sg>0 else mirror(q); half=lambda t,sg=sg:ahead(t) and sum(p[0] for p in t.P)*sg>0
        yield cut('front slot',o(skin.SLOT),.034,TAIL,IN_F,half,uv=lambda p:px(skin.FX(.40+(abs(p[0])/1e3-.40)*.90),skin.FY(-.279+(p[1]/1e3+.279)*.78)),wall=SW('dark'))
        x0,y0,x1,y1=bounds(o(skin.FOG_LAMP)); face=[hit(base,TAIL,(x*1e3,y*1e3),half)[2] for x,y in o(skin.FOG_LAMP)]; za,zb=[max(z for z,(x,_) in zip(face,o(skin.FOG_LAMP)) if (x-(x0+x1)/2)*e>=0)-.006 for e in(-1,1)]
        def fog(p,x0=x0,x1=x1,za=za,zb=zb,half=half): u=(p[0]/1e3-x0)/(x1-x0); return hit(base,TAIL,p,half)[2]-(za+(zb-za)*u)          # its glass is flat, though the bumper is folded there
        for n,q,r,d in(('fog lamp',skin.FOG_LAMP,skin.FOG,fog),('turn lamp',skin.TURN_LAMP,skin.TURN,.007)): x0,y0,x1,y1=bounds(o(q)); yield cut(n,o(q),d,TAIL,IN_F,half,uv=picture(r,x0,y0,x1,y1,sg<0),wall=SW('black'))
    yield cut('front lip slot',skin.LIP,.034,TAIL,IN_F,ahead,uv=lambda p:px(skin.RX(abs(p[0])/1e3*.55),skin.RY(.195+p[1]/1e3+.44)),wall=SW('dark'))
    # from above, both halves at once
    up=lambda t:normal(t)[1]>.5
    a,b=skin.NACA_Z; yield cut('hood duct',skin.NACA,lambda p:.026*max(0,1-(p[1]/1e3-a)/(b-a))**.8,EITHER,DOWN,lambda t:up(t) and min(p[2] for p in t.P)>.9,wall=SW('soot'))
    a,b,d,e=skin.DECK_NET
    for x0,x1,zf,zr in skin.VENTS:                 # the shell of each is outlined first (deck_shells raises it), then the opening: a net that leans back
        o=Polygon(skin.MM(skin.louvre(x0,x1,zf,zr)[1])); shell=o.buffer(30,quad_segs=2).intersection(shapely.box(0,zr*1e3-5,460,zf*1e3+40)).simplify(4)
        yield cut('vent shell',shell,0.,EITHER,DOWN,ondeck)
        yield cut('deck vent',o,lambda p,zf=zf,zr=zr:.010+.018*(p[1]/1e3-zr)/(zf-zr),EITHER,DOWN,ondeck,uv=lambda p,x0=x0,zr=zr:px(a+(d-a)*(p[0]/1e3-x0)/.32,e-(e-b)*(p[1]/1e3-zr)/.100),wall=SW('dark'))
    yield cut('roof slot',skin.ROOF_SLOT,.022,ABOVE,DOWN,lambda t:up(t) and max(p[2] for p in t.P)<-.1,uv=dark,wall=SW('dark'))
    # the flanks' small lamps
    for sg in(-1,1):
        near=lambda t,sg=sg:min(p[0]*sg for p in t.P)>.86 and abs(normal(t)[0])>.6
        for n,(z0,y0,z1,y1),r in(('front marker',skin.MARK_F,skin.AMBER),('rear marker',skin.MARK_R,skin.RED)):
            yield cut(n,skin.box(z0,y0,z1,y1,.005),-.003,SIDE,V3(-sg,0,0),lambda t,near=near,s_=np.sign(z0):near(t) and t.P[0][2]*s_>1.6,uv=picture(r,z0,y0,z1,y1),wall=SW('black'))
def ondeck(t): return normal(t)[1]>.5 and max(abs(p[0]) for p in t.P)<.5 and max(p[2] for p in t.P)<-1.1
SHELL=.013                                        # metres: how far a deck vent's front edge stands up
THIN=(.0004,.45,7.,3.)                            # how much a vertex taken away may change: metres, px of the picture, degrees of shading, degrees of a face
def thin(L):
    """the needless vertices of the cuts taken away: those on a straight edge or in a flat, with picture and shading as they were"""
    far,pxs,shade,tilt=THIN; cs,ct=math.cos(math.radians(shade)),math.cos(math.radians(tilt)); ids={}; pos=[]
    def pid(p):
        k=k3(p)
        if k not in ids: ids[k]=len(pos); pos.append(np.array(p))
        return ids[k]
    F=[[[pid(p) for p in t.P],list(t.U),list(t.N),t.f] for t in L]; at=collections.defaultdict(set)
    for j,(v,*_) in enumerate(F):
        if len(set(v))==3: [at[i].add(j) for i in v]
        else: F[j]=None
    def cross(v): a,b,c=(pos[i] for i in v); return np.cross(b-a,c-a)
    def attempt(v,w):
        wedge=collections.defaultdict(list)
        for j in at[v]: i=F[j][0].index(v); wedge[tuple(np.round(F[j][1][i],5)),tuple(np.round(F[j][2][i],2)+0.),F[j][3]].append((j,i))
        new=[]
        for g in wedge.values():
            aw=None
            for j,i in g:
                if w in F[j][0]:
                    k=F[j][0].index(w); q=(F[j][1][k],F[j][2][k])
                    if aw is None: aw=q
                    elif abs(aw[0]-q[0]).max()>1e-5 or aw[1]@q[1]<.9998: return None
            if aw is None: return None
            old=[cross(F[j][0]) for j,_ in g]; n=sum(old); A=np.linalg.norm(n); n=n/max(A,1e-12)
            if any(o@n<ct*np.linalg.norm(o) for o in old): return None
            tot=0; ok=False; j0,i0=g[0]; Uv,Nv=F[j0][1][i0],F[j0][2][i0]
            for j,i in g:
                if w in F[j][0]: continue
                vs=list(F[j][0]); vs[i]=w; c=cross(vs); l=np.linalg.norm(c)
                if c@n<ct*l or l<2e-7: return None
                tot+=l; U,N=list(F[j][1]),list(F[j][2]); U[i],N[i]=aw; new.append((j,[vs,U,N,F[j][3]]))
                if not ok:                         # where the vertex was, on the new face: the same place, picture and shading?
                    a,b,d=(pos[k] for k in vs); r=pos[v]-a; s=np.cross(r,d-a)@c/l**2; t=np.cross(b-a,r)@c/l**2
                    if min(s,t,1-s-t)>-.004:
                        w3=(1-s-t,s,t); ok=np.linalg.norm(r-(b-a)*s-(d-a)*t)<far and np.linalg.norm((sum(x*y for x,y in zip(w3,U))-Uv)*S)<pxs and unit(sum(x*y for x,y in zip(w3,N)))@unit(Nv)>cs
            if not ok or abs(tot-A)>2e-3*A+1e-8: return None
        return new
    left=0
    for _ in range(6):
        gone=0
        for v in list(at):
            if not at[v]: continue
            near=sorted({i for j in at[v] for i in F[j][0]}-{v},key=lambda i:np.linalg.norm(pos[i]-pos[v]))
            for w in near:
                new=attempt(v,w)
                if new is None: continue
                for j in list(at[v]): [at[i].discard(j) for i in F[j][0]]; F[j]=None
                for j,f in new: F[j]=f; [at[i].add(j) for i in f[0]]
                gone+=1; break
        left+=gone
        if not gone: break
    o=[T([pos[i] for i in f[0]],f[2],f[1],f[3]) for f in F if f]; print('  thinned          %d to %d'%(len(L),len(o))); return o
def deck_shells(L,base):
    """the front edge of each deck vent raised, so the skin ahead of it becomes a shell over the opening"""
    n=0
    for x0,x1,zf,zr in skin.VENTS:
        edge=shapely.LineString(skin.MM(skin.louvre(x0,x1,zf,zr)[0])); near=[t for t in L if max(p[2] for p in t.P)<zf+.05 and min(p[2] for p in t.P)>zr-.02 and max(abs(p[0]) for p in t.P)<.5]; up={}
        for t in near:
            for p in t.P:
                if k3(p) in up or edge.distance(shapely.Point(EITHER(p)))>.4: continue
                y=hit(base,ABOVE,ABOVE(p),ondeck)[1]
                if p[1]>y-.003: up[k3(p)]=SHELL*max(0,(p[2]-zr)/(zf-zr))**.6
        acc=collections.defaultdict(lambda:np.zeros(3)); moved=[]
        for t in near:
            ks=[k3(p) for p in t.P]
            if not any(k in up for k in ks): continue
            flat_=normal(t)[1]>.5 and t.f==0
            for p,k in zip(t.P,ks): p[1]+=up.get(k,0)
            if flat_:
                f=np.cross(t.P[1]-t.P[0],t.P[2]-t.P[0]); f*=np.sign(f[1]); moved.append((t,ks)); n+=1
                for k in ks: acc[k]+=f
        for t,ks in moved: t.N=[unit(acc[k]) if k in up else v for k,v in zip(ks,t.N)]
    print('  deck shells      %d'%n)
LENS_AT=(.50,.47,.60,.80)                         # a headlamp in the raised cover's face: its middle and size, in shares of the face
def headlamps(H):
    """the raised covers' faces in the paint, a rectangular lamp let into each"""
    x0,y0,x1,y1=skin.LAMP_FACE; W,h=x1-x0,y1-y0; u,v,w,g=LENS_AT; a,b,d,e=x0+W*(u-w/2),y0+h*(v-g/2),x0+W*(u+w/2),y0+h*(v+g/2); inface=lambda t:all(x0-.5<q[0]<x1+.5 and y0-.5<q[1]<y1+.5 for q in(uvpx(k) for k in t.U))
    F=[t for t in H if inface(t)]; rest=[t for t in H if not inface(t)]; rx,ry=(d-a)*.115,(e-b)*.19; o=[]
    for cx,cy,s in((d-rx,e-ry,0),(a+rx,e-ry,90),(a+rx,b+ry,180),(d-rx,b+ry,270)): o+=[(cx+rx*math.cos(math.radians(s+k)),cy+ry*math.sin(math.radians(s+k))) for k in(0,30,60,90)]
    I=Inset('headlamp',o,lambda p:.012,uv=lambda p:px(x0+W*(p[0]-a)/(d-a),y0+h*(p[1]-b)/(e-b))+MARK,wall=SW('black')); F=D.inset(F,I)
    for t in F:                                    # the lamp keeps its picture; the rest of the face is the car's colour
        if all(k[0]>1 for k in t.U): t.U=[k-MARK for k in t.U]
        elif not all(np.allclose(k,SW('black')) for k in t.U): t.U=[SW('body')]*3
    return rest+F
MARK=np.array([2.,0.])                            # tells the lamp's own coordinates from the face's
def shrink(q,k): c=np.mean(q,0); return [tuple(c+(np.array(p)-c)*k) for p in q]
def hit(L,proj,q,pick):
    """the skin's point under a point of a plane"""
    for t in L:
        if t.f!=0 or not pick(t): continue
        Q=np.array([proj(p) for p in t.P]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
        if abs(np.linalg.det(A))<1e-6: continue
        s,r=np.linalg.solve(A,np.array(q,float)-Q[0])
        if min(s,r,1-s-r)>-4e-3: return t.P[0]*(1-s-r)+t.P[1]*s+t.P[2]*r
    raise ValueError('nothing of the body at %s'%(q,))
def slats(name,corner,count,push,share,sink,lean,depth,col='satin'):
    """leaves across an opening: corner(u, v) is a point of the skin, u along a leaf, v from the first to the last"""
    out=[]
    for i in range(count):
        f=(i+1)/(count+1); w=share/(count+1)/2; a,b,c,d=[corner(u,v) for u,v in((0,f-w),(1,f-w),(1,f+w),(0,f+w))]
        hi=[a+push*sink,b+push*sink]; lo=[d+push*(sink+lean),c+push*(sink+lean)]; deep=[p+push*(depth-.002) for p in(a,b,c,d)]
        top=unit(np.cross(hi[1]-hi[0],lo[0]-hi[0])); top=top if top@push<0 else -top; sd=unit(np.cross(hi[1]-hi[0],push)); sd=sd if sd@(hi[0]-lo[0])>0 else -sd
        for v,n,u in(((hi[0],hi[1],lo[1],lo[0]),top,SW(col)),((hi[0],hi[1],deep[1],deep[0]),sd,SW('dark')),((lo[0],lo[1],deep[2],deep[3]),-sd,SW('dark'))):
            for t in((0,1,2),(0,2,3)): out.append(T([v[k] for k in t],[n]*3,[u]*3,1))
    D.orient(out,-1); print('  %-16s slats %d'%(name,len(out))); return out
def quadmap(q,B,proj,pick): return lambda u,v:hit(B,proj,tuple((np.array(q[0])*(1-u)+np.array(q[1])*u)*(1-v)*1e3+(np.array(q[3])*(1-u)+np.array(q[2])*u)*v*1e3),pick)

def pocket(q,frame,depth,push,rim='body',col='dark',count=0,lean=.012,leaf='black'):
    """an opening made in a flat face of four corners (a, b, c, d in turn): a rim, walls, a floor and leaves across it"""
    q=[np.array(p) for p in q]; c=sum(q)/4; n=unit(np.cross(q[2]-q[0],q[3]-q[1])); n=n if n@push<0 else -n; L=[]
    def inward(p,a,b):                            # frame metres in from both edges at p
        u,v=unit(a-p),unit(b-p); s=np.linalg.norm(np.cross(u,v)); return p+(u+v)*frame/max(s,.3)
    i=[inward(q[k],q[k-1],q[(k+1)%4]) for k in range(4)]; d=[p+push*depth for p in i]
    def quad(a,b,e,f,nn,u):
        for t in((a,b,e),(a,e,f)): L.append(T(t,[nn]*3,[u]*3,0 if u is not None and np.allclose(u,SW(rim)) and rim=='body' else 1))
    for k in range(4):
        j=(k+1)%4; quad(q[k],q[j],i[j],i[k],n,SW(rim)); w=unit(np.cross(i[j]-i[k],push)); w=w if w@(sum(i)/4-i[k])>0 else -w; quad(i[k],i[j],d[j],d[k],w,SW('dark'))
    quad(*d,n,SW(col)); D.orient(L,-1)
    if count: L+=slats('',lambda u,v:(i[0]*(1-u)+i[1]*u)*(1-v)+(i[3]*(1-u)+i[2]*u)*v,count,push,.34,.004,lean,depth,leaf)
    return L

# ---- the wing: the game's flat one, given an aerofoil, and its two struts
WING=[(0,.531),(.62,.530),(.78,.521),(.87,.499),(.935,.468),(.968,.436)]             # half its span: x, height of the top
WING_Z=(-1.872,-2.140); WING_THICK=.026; FOIL=[(0,.45),(.06,.88),(.26,1),(1,.62),(1,.38),(.50,.04),(.12,.02)]                     # front to back, bottom 0 to top 1
STRUT_X=.548; STRUT=((-1.840,-2.060,.386),(-1.905,-2.110,.512)); STRUT_HALF=(.017,.011)
def wing():
    L=[]; z0,z1=WING_Z; col=SW('satin'); xs=[(-x,y) for x,y in WING[:0:-1]]+WING; R=[]
    for x,y in xs:
        k=1-.30*max(0,(abs(x)-.86)/.108)**2; c=(z0+z1)/2-.012*(1-k); th=WING_THICK*(1 if abs(x)<.9 else .80)
        R.append([V3(x,y-th*(1-v)+.010*(u-.5)*2*.6,c+(z0-c)*k+(z1-z0)*k*u) for u,v in FOIL])
    n=len(FOIL); acc=collections.defaultdict(lambda:np.zeros(3)); F=[]
    for a in range(len(R)-1):
        for i in range(n):
            j=(i+1)%n; p=[R[a][i],R[a+1][i],R[a+1][j],R[a][j]]; mid=(sum(R[a])+sum(R[a+1]))/(2*n)
            nn=unit(np.cross(p[2]-p[0],p[3]-p[1])); nn=nn if nn@(sum(p)/4-mid)>0 else -nn
            for t in((0,1,2),(0,2,3)): F.append(([p[k] for k in t],nn))
            for q in p: acc[k3(q)]+=nn
    for P,nn in F: L.append(T(P,[(lambda s:s if s@nn>.45 else nn)(unit(acc[k3(q)])) for q in P],[col]*3,1))
    for e,sg in((R[0],-1),(R[-1],1)):
        for i in range(1,n-1): L.append(T([e[0],e[i],e[i+1]],[V3(sg,0,0)]*3,[col]*3,1))
    for sg in(-1,1):                              # a strut: wider at its foot
        (a0,b0,h0),(a1,b1,h1)=STRUT; w0,w1=STRUT_HALF; X=STRUT_X*sg
        lo=[V3(X-w0,h0,a0),V3(X+w0,h0,a0),V3(X+w0,h0-.03,b0),V3(X-w0,h0-.03,b0)]; hi=[V3(X-w1,h1,a1),V3(X+w1,h1,a1),V3(X+w1,h1,b1),V3(X-w1,h1,b1)]; c=(sum(lo)+sum(hi))/8
        for i in range(4):
            j=(i+1)%4; p=[lo[i],lo[j],hi[j],hi[i]]; nn=unit(np.cross(p[2]-p[0],p[3]-p[1])); nn=nn if nn@(sum(p)/4-c)>0 else -nn
            for t in((0,1,2),(0,2,3)): L.append(T([p[k] for k in t],[nn]*3,[SW('black')]*3,1))
    D.orient(L,-1); return L

def wheel(R0,half,side,dish):
    """Local: x along the axle, out; y up, z ahead. R0 the old ten-sided tyre's corner radius, dish how far in the face sits."""
    R=R0*math.sqrt(math.sin(math.pi/5)/(math.pi/5)); s=R0/.370; L=[]; cx,cy,wr=skin.WHEEL; rim=.2745*s; M=rim/wr      # metres a px
    q=lambda z,y:px(cx+z*side/M,cy-y/M); black=SW('rubber'); lip=rim*1.004
    def ring(p,o,na,nb,U,seg=TYRE_SEG,f=1):
        for i in range(seg):
            c=[]
            for (x,r),n,j in((p,na,i),(o,nb,i),(o,nb,i+1),(p,na,i+1)):
                a=2*math.pi*j/seg; s_,c_=math.sin(a),math.cos(a); c.append((np.array([x,r*s_,r*c_]),unit(np.array([n[0],n[1]*s_,n[1]*c_])),U(r*c_,r*s_) if callable(U) else U))
            if p[1]>1e-6: L.append(T(*zip(c[0],c[1],c[3]),f))
            if o[1]>1e-6: L.append(T(*zip(c[1],c[2],c[3]),f))
    ring((-half,0),(-half,R-.02),(-1,0),(-1,.1),black,seg=TYRE_SEG//2)
    ring((-half,R-.02),(half-.030,R),(-.1,1),(.2,1),black)
    tx0,ty0,tx1,ty1=skin.TREAD
    for i in range(TYRE_SEG):
        for t in L[-2*TYRE_SEG+2*i:len(L)-2*TYRE_SEG+2*i+2]:
            a=[(math.atan2(p[1],p[2])-2*math.pi*i/TYRE_SEG+.5)%(2*math.pi)-.5 for p in t.P]
            t.U=[px(tx0+(tx1-tx0)*(.05+.22*g/(2*math.pi/TYRE_SEG)+.22*(i%4)),ty0+(ty1-ty0)*(p[0]+half)/(2*half-.030)) for g,p in zip(a,t.P)]
    side_=lambda z,y:(lambda r,a:px(skin.WALL[0]+(skin.WALL[2]-skin.WALL[0])*(.02+.96*abs((a/(2*math.pi)*4)%2-1)),skin.WALL[1]+(skin.WALL[3]-skin.WALL[1])*min(1,max(0,(R-r)/(R-lip)))))(math.hypot(z,y),math.atan2(y,z))
    ring((half-.030,R),(half-.004,R-.024),(.2,1),(.85,.5),black)
    ring((half-.004,R-.024),(half-.001,lip),(.85,.5),(1,-.05),side_)
    ring((half-.001,lip),(half-.006,rim*.945),(1,0),(.8,-.6),q)
    face_r=rim*.70; deep=half-dish
    ring((half-.006,rim*.945),(deep,face_r),(.30,-1),(.6,-.8),q)                 # the barrel, down to the bolts
    holes=[[(x*M,y*M) for x,y in skin.opening(k)] for k in range(5)]
    circ=[(face_r*math.cos(2*math.pi*i/TYRE_SEG),face_r*math.sin(2*math.pi*i/TYRE_SEG)) for i in range(TYRE_SEG)]
    cone=lambda z,y:deep-.012*max(0,1-math.hypot(z,y)/face_r) if dish<.05 else deep+.004*max(0,1-math.hypot(z,y)/face_r)
    for c in shapely.constrained_delaunay_triangles(Polygon(circ,holes)).geoms: L.append(T(*zip(*[(np.array([cone(z,y),y,z]),np.array([1,0,0.]),q(z,y)) for z,y in list(c.exterior.coords)[:3]]),1))
    for h in holes:
        c0=np.mean(h,0)
        for a,b in zip(h,h[1:]+h[:1]):
            n=[np.array([.2,*(c0-v)[::-1]/np.linalg.norm(c0-v)]) for v in(a,b)]; o,i_=[lambda v,k=k:q(*(c0+(np.array(v)-c0)*k)) for k in(1.07,.90)]
            w=[(np.array([cone(*a),a[1],a[0]]),n[0],o(a)),(np.array([cone(*b),b[1],b[0]]),n[1],o(b)),(np.array([cone(*b)-.030,b[1],b[0]]),n[1],i_(b)),(np.array([cone(*a)-.030,a[1],a[0]]),n[0],i_(a))]
            L.append(T(*zip(w[0],w[1],w[2]),1)); L.append(T(*zip(w[0],w[2],w[3]),1))
    bx,by,br=skin.BRAKE; ring((deep-.048,0),(deep-.048,rim*.80),(1,0),(1,0),lambda z,y:px(bx+z/(rim*.80)*br,by-y/(rim*.80)*br),seg=14)
    for t in L:
        for a in(t.P,t.N):
            for v in a: v[0]*=side
    return L

PIPES=(.352,.243,-.243,-.352); PIPE=(-.222,-2.255,.0500,.24)              # height, end, radius, length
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
                if r0>0: L.append(T(*zip(v[0],v[2],v[3]),1))   # (a cone's point has one triangle a side)
        ring(-l,r*.94,0,r,1,SW('steel')); ring(0,r,0,r*.84,0,SW('chrome')); ring(-.09,0,0,r*.84,-1,SW('dark'))
    return L
BADGE_WIDTH=.074; BADGE_RAISED=.0025; BADGE_Z=2.075                       # metres; along the hood
SCRIPT_WIDTH=.385; SCRIPT_RAISED=.010; SCRIPT_THICK=.006; SCRIPT_Y=.2380       # off the tail grille's floor
def badge(outline,size):
    X,Y,W,H=skin.EMBLEM_AT; w,h=size; k=min(W/w,H/h); mm=BADGE_WIDTH/w*1e3                          # seen from ahead: the car's right is on the left
    R=shapely.transform(outline,lambda a:np.c_[-(a[:,0]-w/2)*mm,BADGE_Z*1e3+(a[:,1]-h/2)*mm]); R=R.simplify(.7)
    return cut('emblem',R,-BADGE_RAISED,ABOVE,DOWN,lambda t:normal(t)[1]>.5 and min(p[2] for p in t.P)>1.3,uv=lambda p:px(X-p[0]/mm*k,Y+(p[1]-BADGE_Z*1e3)/mm*k),wall=SW('gold'))
def script(L,outline,size):
    """the chrome script: its own outline as a plate that stands off the grille, with sides"""
    X,Y,W,H=skin.SCRIPT_AT; w,h=size; k=min(W/w,H/h); mm=SCRIPT_WIDTH/w; out=[]; pos=lambda a:np.array([(a[0]-w/2)*mm,SCRIPT_Y-(a[1]-h/2)*mm]); g=[t for t in L if back(t)]
    ys=(SCRIPT_Y-.04,SCRIPT_Y+.04); lo,up=[min(hit(g,TAIL,(x*1e3,y*1e3),back)[2] for x in(-SCRIPT_WIDTH/2,0,SCRIPT_WIDTH/2)) for y in ys]; top=lambda a:(lambda q:V3(*q,lo+(up-lo)*(q[1]-ys[0])/.08-SCRIPT_RAISED))(pos(a)); uv=lambda a:px(X+(a[0]-w/2)*k,Y+(a[1]-h/2)*k); n=V3(0,0,-1)
    for o in getattr(outline,'geoms',[outline]):
        for c in shapely.constrained_delaunay_triangles(o).geoms: v=list(c.exterior.coords)[:3]; out.append(T([top(a) for a in v],[n]*3,[uv(a) for a in v],0))
        r=list(o.exterior.coords)
        for a,b in zip(r,r[1:]):
            p=[top(a),top(b),top(b)+n*-SCRIPT_THICK,top(a)+n*-SCRIPT_THICK]; e=pos(b)-pos(a); nn=unit(V3(e[1],-e[0],0)); nn=nn if not o.contains(shapely.Point((a[0]+b[0])/2+nn[0]*.5,(a[1]+b[1])/2-nn[1]*.5)) else -nn
            for t in((0,1,2),(0,2,3)): out.append(T([p[i] for i in t],[nn]*3,[SW('steel')]*3,1))
    D.orient(out,-1); print('  %-16s %d'%('script',len(out))); return out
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
def build(source,emblem=None,letters=None):
    M=m.parse_fce(D.entries(source)['car.fce']); part=lambda i:[T(P,N,U,f&127) for P,N,U,pg,f in D.tris(M,M.parts[i])]     # the tail's 0x80 means nothing to the game (sub_49cfa0 takes 1, 2, 4, 8)
    C=pieces(part(0)); main=C[0]; mirrors=C[1]+C[2]; scoops=C[3:5]; card=[c for c in C[5:] if c[0].f==1]; old_wing=[c for c in C[5:] if c[0].f==5]
    assert [len(c) for c in scoops]==[12,12] and len(card)==1 and len(old_wing)==3,'not the game\'s own Diablo'
    def smooth(L,passes,**kw):
        was={k:getattr(D,k) for k in kw}; [setattr(D,k,v) for k,v in kw.items()]; L is main or D.merge_normals(L); old=trimesh.Trimesh(np.array([p for t in L for p in t.P]),np.arange(3*len(L)).reshape(-1,3),process=False); near=lambda q:trimesh.proximity.closest_point(old,q)
        for k in range(passes): L=D.refine(L,k,near); print('  pass',k,len(L))
        [setattr(D,k,v) for k,v in was.items()]; return L
    X=[]
    # flat faces that are openings: the intakes behind the doors, those behind the side windows, the roof scoops' mouths
    def take(L,test): r=[t for t in L if test(t)]; L[:]=[t for t in L if not test(t)]; return r
    def corners(ts):                               # the four corners of two triangles, in turn
        E=collections.Counter(); pt={}
        for t in ts:
            for i in range(3): a,b=k3(t.P[i]),k3(t.P[(i+1)%3]); pt[a]=t.P[i]; E[frozenset((a,b))]+=1
        ed=[tuple(e) for e,n in E.items() if n==1]; o=[*ed.pop(0)]
        while len(o)<4: e=next(e for e in ed if o[-1] in e); ed.remove(e); o.append(e[0] if e[1]==o[-1] else e[1])
        return [pt[k] for k in o]
    def start(q,key): i=min(range(4),key=lambda k:key(q[k])); return q[i:]+q[:i]
    holes=[]
    for sg in(-1,1):
        on=lambda t:all(p[0]*sg>0 for p in t.P)
        ts=take(main,lambda t:on(t) and all(-.74<p[2]<-.64 and p[1]>-.35 for p in t.P) and t.f==0); assert len(ts)==2; holes.append(('door intake',ts,sg))
        ts=take(main,lambda t:on(t) and t.f==1 and all(p[1]>.3 for p in t.P)); assert len(ts)==2; holes.append(('window intake',ts,sg))
    for c in scoops: ts=take(c,lambda t:t.f==1); assert len(ts)==2; holes.append(('roof scoop',ts,1 if ts[0].P[0][0]>0 else -1))
    for n,ts,sg in holes:
        q=corners(ts)
        if n=='door intake':
            q=start(q,lambda p:-p[1]); q=q if abs(q[1][0])<abs(q[3][0]) else [q[0],q[3],q[2],q[1]]; X+=pocket(q,.003,.060,unit(V3(-.25*sg,0,-1)),count=5,leaf='steel')      # a: outer top, b: inner top
        elif n=='window intake':
            q=start(q,lambda p:p[0]*sg*-1); q=q if abs(q[1][1]-q[0][1])<abs(q[3][1]-q[0][1]) or 1 else q; X+=pocket(q,.012,.075,unit(V3(-.15*sg,-.45,-1)),count=0)
        else: q=start(q,lambda p:p[1]*10+abs(p[0])); X+=pocket(q,.011,.110,V3(0,0,-1.))
    for t in card[0]:                              # the underside's flat picture stuck out through the wheels, the sills and the nose
        for p in t.P: p[0]=math.copysign(CARD[0],p[0]); p[2]=min(p[2],CARD[1])
    cove=[(t,[n.copy() for n in t.N]) for t in main if t.f==0 and all(abs(p[0])>.98 and COVE[0]<p[1]<COVE[1] and COVE[2]<p[2]<COVE[3] for p in t.P)]
    D.merge_normals(main)
    for t,_ in cove: n=normal(t); t.N=[n.copy() for _ in range(3)]              # the scoop ahead of the door intake keeps its edges
    print('  door scoop       %d'%len(cove)); B=smooth(main,PASSES); mirrors=smooth(mirrors,1,MERGE_DEG=75,SPLIT_EPS=.003); roof=sum((smooth(c,2,MERGE_DEG=62,LIMIT=.014) for c in scoops),[])
    H,mids=D.popups(B); H=headlamps(H); base=B
    for sg in(-1,1):                               # the vents under the tail lamps: leaves across them
        o=[(x*sg,y) for x,y in((.524,.002),(.912,.002),(.904,.108),(.528,.108))]; X+=slats('rear vent',quadmap(shrink(o,.985),base,TAIL,back),4,IN_T,.26,.006,.012,.050,'black')
    for I in insets(base): B=D.inset(B,I)
    deck_shells(B,base)
    if letters: X+=script(B,*letters)
    if emblem: B=D.inset(B,badge(*emblem))
    B=thin(B)
    flat=[SW(n) for n in('dark','satin','black','steel')]; a,b,d,e=np.array(skin.DECK_NET)+[-1,-1,1,1]
    for t in B:                                    # black plastic and an opening's floor take no shine
        if t.f==0 and (any(all(np.allclose(u,s) for u in t.U) for s in flat) or all(a<=q[0]<=d and b<=q[1]<=e for q in(uvpx(u) for u in t.U))): t.f=1
    E=exhausts(); D.orient(E,-1); Wg=wing(); body=B+mirrors+roof+X+E+Wg+sum(card,[]); W=[]
    print('  body: skin %d mirrors %d scoops %d openings %d pipes %d wing %d'%(len(B),len(mirrors),len(roof),len(X),len(E),len(Wg)))
    for i in range(1,5):
        Q=np.concatenate([t.P for t in part(i)]); lo,hi=Q.min(0),Q.max(0); c=(lo+hi)/2; R0=(hi[2]-lo[2])/2; w=wheel(R0,(hi[0]-lo[0])/2,1 if c[0]>0 else -1,.040 if i<3 else .095)
        o=np.array([c[0],M.parts[i].origin[1],M.parts[i].origin[2]])
        for t in w: t.P=[v+o for v in t.P]
        D.orient(w,-1); W.append(w)
    return M,body,W,(H,mids)
def far_wheels(M):
    """the far models' wheels look at the small picture: the big one took their place"""
    a,b,d,e=skin.OLD_TYRE; x0,y0,x1,y1=skin.SMALL_WHEEL; k=0; new=[]
    near=set(j for p in M.parts[:5] for j in range(p.first_triangle,p.first_triangle+p.triangles))
    for j,t in enumerate(M.triangles):
        q=np.array([uvpx(u) for u in t[5:8]])
        if j not in near and q[:,0].min()>a-8 and q[:,1].max()<e+8: k+=1; t=(*t[:5],*[tuple(px(x0+(x1-x0)*(x-a)/(d-a),y0+(y1-y0)*(y-b)/(e-b))) for x,y in q],*t[8:])
        new.append(t)
    M.triangles[:]=new; print('  far wheels: %d triangles moved'%k)
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--badge',help='a picture of the shield: see-through round it, or on white'); ap.add_argument('--script',help='a picture of the chrome script, see-through round it'); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=D.entries(a.source)['car00.tga']; em=CS.emblem_of(a.badge) if a.badge else None; sc=skin.script_of(a.script) if a.script else None
    M,B,W,H=build(a.source,em and em[1:],sc and sc[1:]); far_wheels(M); fce=D.pack(M,B,W,a.source,H); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,em,sc); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small)
    ex=json.loads(EXHAUSTS.read_text()) if EXHAUSTS.exists() else {}; ex['exhausts']=[dict(x=x,y=PIPE[0],z=round(PIPE[1]-.015,4),radius=PIPE[2]) for x in PIPES]
    (out/'exhausts.json').write_text(json.dumps(ex,indent=2)+'\n'); n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        (car/'exhausts.json').write_bytes((out/'exhausts.json').read_bytes()); (car/'car00-hd.png').write_bytes((out/'car00-hd.png').read_bytes()); print('installed in %s'%car)
if __name__=='__main__': main()
