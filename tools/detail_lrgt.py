#!/usr/bin/env python3
"""The Murcielago R-GT (lrgt): the game's own body, untouched, with its paint and pictures drawn anew at 2048, and new wheels.

    python3 tools/detail_lrgt.py FROM OUT [--badge emblem.png] [--script script.png] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (256, what the game reads) and car00-hd.png (2048, what
NFS_CAR_SKINS draws).  No panel of the body is moved, rounded or cut: each triangle only gets another place on the sheet.  Two
things differ: the low spoiler under the rear bumper is left out, and the wheels are made new.  --badge is the shield for the
nose, --script the lettering for the tail.  tools/detail_corv.py, detail_diab.py and detail_dcdy.py have the tools;
detail_lrgt_skin.py draws the sheet.  TECHNICAL.md, "The Murcielago in detail".
"""
import argparse, io, math, struct, sys
from pathlib import Path
import cv2
import numpy as np
import shapely
from PIL import Image
from shapely.geometry import Polygon
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_diab as I
import detail_dcdy as Y
import detail_lrgt_skin as skin
from car_perf import replace_archive_entry
from detail_corv import T, unit, k3
from detail_diab import cut, normal, circle, px, uvpx, V3, TAIL, IN_T
from detail_dcdy import add, loft, mirrored

CAR='lrgt'; I.skin=D.skin=Y.skin=skin; SW=lambda n:px(*skin.SWATCH[n]); IS=lambda t,n:all(np.allclose(u,SW(n)) for u in t.U)
TYRE_SEG=30; DISH=(.034,.060)
R_=lambda a,b:set(range(a,b+1))
# ---- the triangles of the car's own right half, by number, and what each shows
SPOILER={400,401,405,406,412,413,414}|R_(587,594)                                            # the low one under the rear bumper: left out
MIRROR=R_(525,544)|{212,213,472,473}
GROUPS=dict(net={3,4,5,549,550,551,234,470,471,140}, mesh={8,164,165,143,144,27,28}, lamp={47,48,49,50,51,351,352,353}, lens={25,26,145,439,440}, pipe={31,219},
 screen={0,214,136,137}, pane={102,100,103,204,201,202,203,208,209,210,211}, trim={101,199,200,205,206,207,104,105,108},
 black=R_(58,90)|R_(221,225), satin={121,122,123,124,226,227,138,229,429,430,259,428,427,29}, floor={24,217,2,216,172,173})
def at(L,proj,q,pick=lambda t:True):
    """the skin's point and way out under a point of a plane (metres), the outermost one"""
    best=None
    for t in L:
        if not pick(t): continue
        Q=np.array([proj(v) for v in t.P]); A=np.array([Q[1]-Q[0],Q[2]-Q[0]]).T
        if abs(np.linalg.det(A))<1e-6: continue
        s,r=np.linalg.solve(A,np.array(q)*1e3-Q[0])
        if min(s,r,1-s-r)>-4e-3: best=(t.P[0]*(1-s-r)+t.P[1]*s+t.P[2]*r,unit(t.N[0]*(1-s-r)+t.N[1]*s+t.N[2]*r)); break
    if best is None: raise ValueError('nothing of the car at %s'%(q,))
    return best
def emblem(base,path):
    """the badge: a plate of its own outline on the nose, with golden sides"""
    a=skin.crop(path); h,w=a.shape[:2]; import cv2
    c=max(cv2.findContours((a[...,3]>128).astype('u1'),cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0],key=len)[:,0]; g=Polygon(c).simplify(h*.006).buffer(0); k=skin.BADGE_WIDTH/w; hood=lambda t:normal(t)[1]>.3 and min(p[2] for p in t.P)>1.2; f=lambda x,y:at(base,TAIL,(x,y),hood)[0]; y=skin.BADGE_Y
    p=f(.001,y); up=unit((f(.001,y+.012)-f(.001,y-.012))*[0,1,1]); n=np.cross(V3(1,0,0),up); n*=np.sign(n[2]); rise=max((f(x,y+d)-p)@n for x in(.001,.036) for d in(-.02,0,.02))+.0028; x0,y0,x1,y1=skin.EMBLEM; s=min((x1-x0)/w,(y1-y0)/h); L=[]
    pos=lambda q,o=0:p+V3(-1,0,0)*(q[0]-w/2)*k+up*(h/2-q[1])*k+n*(rise-o); uv=lambda q:px((x0+x1)/2+(q[0]-w/2)*s,(y0+y1)/2+(q[1]-h/2)*s)          # seen from ahead, the car's right is on the left
    for t in shapely.constrained_delaunay_triangles(g).geoms: v=list(t.exterior.coords)[:3]; L.append(T([pos(q) for q in v],[n]*3,[uv(q) for q in v],0))
    r=list(g.exterior.coords); mid=p
    for u,v in zip(r,r[1:]): A,B=pos(u),pos(v); o=np.cross(B-A,n); o=unit(o if o@((A+B)/2-mid)>0 else -o); add(L,[A,B,pos(v,.011),pos(u,.011)],[o]*4,[SW('gold')]*4,0)
    print('  badge            %d'%len(L)); return L
def script(z):
    """the lettering's place on the tail, flush: cut out of the black strip over the plate's hollow"""
    y,w=skin.SCRIPT_AT; x0,y0,x1,y1=skin.SCRIPT; h=w*(y1-y0)/(x1-x0); q=skin.box_xy(skin.SCRIPT,-w/2,y-h/2,w/2,y+h/2); return cut('lettering',[(-w/2,y-h/2),(w/2,y-h/2),(w/2,y+h/2),(-w/2,y+h/2)],0,TAIL,IN_T,lambda t:max(p[2] for p in t.P)<z and normal(t)[2]<-.5 and min(p[1] for p in t.P)>.08 and max(p[1] for p in t.P)<.17 and max(abs(p[0]) for p in t.P)<.6,uv=lambda p:px(*q(p[0]/1e3,p[1]/1e3)),flat=True)
def bake(M,tga):
    """the shading painted on the car's own picture, without its grain: taken off the panels, evened out over some 5 cm and lifted
    out of the black; as the two charts (seen from the side, from above) and, for what looks ahead or back, by height alone"""
    a=np.array(Image.open(io.BytesIO(tga)).convert('RGBA')).astype('f4'); h,w=a.shape[:2]; acc=[np.zeros((c,1536,2),'f4') for c in(384,352)]; ys=[]; g=[(i,j) for i in np.linspace(0,1,41) for j in np.linspace(0,1,41) if i+j<=1]; ab=np.array(g); W=np.c_[1-ab.sum(1),ab]
    for i,(P,N,U,_,f) in enumerate(D.tris(M,M.parts[0])):
        P=np.array(P); area=np.linalg.norm(np.cross(P[1]-P[0],P[2]-P[0]))
        if P[:,0].max()<=.003 or f&3 or area<1e-7 or any(i in GROUPS[k] for k in GROUPS): continue
        q=W@np.array(U); x=np.clip((q[:,0]*w).astype(int),0,w-1); y=np.clip(((1-q[:,1])*h).astype(int),0,h-1); v=a[y,x,2]; ok=a[y,x,3]<128
        if not ok.any(): continue
        X=(W@P)[ok]; v=v[ok]; t=T(P,N,U,0); n=normal(t); ys+=[(p[1],c,area) for p,c in zip(X[::9],v[::9])] if abs(n[2])>max(abs(n[0]),n[1]) else []
        for k,(A,xy) in enumerate(zip(acc,(skin.side_(X[:,2],X[:,1]),skin.above_(X[:,0],X[:,2])))):
            if (k==0 and abs(n[0])<.35) or (k==1 and n[1]<.30): continue
            u,r=np.clip(np.round(xy[0]).astype(int),0,1535),np.clip(np.round(xy[1]-(skin.ZY[1],skin.ZX[1])[k]).astype(int),0,A.shape[0]-1); np.add.at(A,(r,u),np.c_[v*area,np.full(len(v),area)])
    def spread(A,s):
        q=np.zeros(A.shape[:2],'f4'); left=np.ones_like(q)
        for z in(s,s*3,s*9,s*30): b=cv2.GaussianBlur(A,(0,0),z); w_=np.clip(b[...,1]/(b[...,1].max()*2e-3+1e-20),0,1)*left; q+=w_*b[...,0]/np.maximum(b[...,1],1e-20); left-=w_
        return q+left*np.median(q)
    G=[spread(A,BAKE[0]) for A in acc]; top=np.percentile(G[1],70); lift=lambda v:np.clip(skin.PAINT_GREY*(np.maximum(v,1)/top)**BAKE[1],BAKE[2],160)
    ys=np.array(ys); H=np.linspace(skin.RAMP_Y[1],skin.RAMP_Y[0],3); ramp=[np.average(ys[:,1],weights=ys[:,2]*np.exp(-((ys[:,0]-y)/.09)**2)+1e-9) for y in H]
    return dict(charts=[((0,skin.ZY[1]),lift(G[0])),((0,skin.ZX[1]),lift(G[1]))],ramp=lift(np.array(ramp)))
BAKE=(24.,.34,74.)                                # how far the shading is evened out, px of the charts (3 mm); how much of its contrast stays; the darkest paint
def own(M):
    """the car's right half: its own points, normals and flags, each triangle with its new place on the sheet"""
    out=[]; which={i:n for n,g in GROUPS.items() for i in g}; lens=skin.box_xy(skin.LENS,.504,.069,.951,.243); lamp=skin.box_xy(skin.FAR_HEAD,.44,-.11,.84,.10); pipe=skin.box_xy(skin.PIPES,*skin.PIPES_AT)
    for i,(P,N,U,pg,f) in enumerate(D.tris(M,M.parts[0])):
        if max(p[0] for p in P)<=.003 or i in SPOILER: continue
        N=[n if np.isfinite(n).all() else V3(0,1,0) for n in N]; n=which.get(i); t=T(P,N,[SW('body')]*3,f)
        if n=='net': t.U=[px(*skin.net_px(p[0],p[1])) for p in P]
        elif n=='mesh': t.U=[px(*skin.net_px(p[0]-.20,p[1]-.255)) for p in P]
        elif n=='lamp': t.U=[px(*lamp(p[0],p[1])) for p in P]
        elif n=='lens': t.U=[px(*lens(p[0],p[1])) for p in P]
        elif n=='pipe': t.U=[px(*pipe(p[0],p[1])) for p in P]
        elif n=='screen': t.U=[px(*skin.screen_px(p[0],p[1])) for p in P]
        elif n=='pane': t.U=[px(*skin.pane_px(p[2],p[1])) for p in P]
        elif n: t.U=[SW('floor' if n=='trim' else n)]*3
        elif f&1: t.U=[SW('floor')]*3
        else:
            k=normal(t) if np.linalg.norm(np.cross(P[1]-P[0],P[2]-P[0]))>1e-9 else V3(1,0,0)
            if k[1]>=abs(k[0]) and k[1]>.30 and (P[0][2]<1.9 or min(p[1] for p in P)>-.17): t.U=[px(*skin.above_(p[0],p[2])) for p in P]
            elif abs(k[0])>.45 and not k[1]>abs(k[0]): t.U=[px(*skin.side_(p[2],p[1])) for p in P]
            else: x0,y0,x1,y1=skin.RAMP; y=skin.RAMP_Y; t.U=[px((x0+x1)/2,y0+(y1-y0)*np.clip((y[1]-p[1])/(y[1]-y[0]),0,1)) for p in P]
        out.append(t)
    return out
def even(B):
    """over the rear wheel the model had two normals at one point, and the light made a spike on the fender: made one, by the faces round it"""
    L=[t for t in B if t.f==0 and min(p[0] for p in t.P)>.70 and max(p[2] for p in t.P)<-.70 and min(p[2] for p in t.P)>-1.95 and max(p[1] for p in t.P)<.30 and min(p[1] for p in t.P)>-.02]; was=D.MERGE_DEG; D.MERGE_DEG=75; D.merge_normals(L); D.MERGE_DEG=was
def wheel(R,half,side,dish):
    """Local: x along the axle, out; y up, z ahead.  A round tyre with a real shoulder, a turned rim, fifteen spokes each with a ridge, a hub with its nut, a disc behind."""
    L=[]; rim=R*.755; black=SW('rubber'); seg=TYRE_SEG; X0,Y0,X1,Y1=skin.LIP; lip=lambda v:px(X0+(X1-X0)*v,(Y0+Y1)/2); ca=lambda a:(math.sin(a),math.cos(a))
    def turn(rows,U,f,seg=seg,crease=.75):         # a turned part: rows of (x, radius); U(row, angle share) -> its place on the sheet
        d=[unit(V3(-(b[1]-a[1]),b[0]-a[0],0)) for a,b in zip(rows,rows[1:])]     # the way out, for rows that run from the back over the tread and in to the axle: the game hides a face seen from behind
        for i,(a,b) in enumerate(zip(rows,rows[1:])):
            na=unit(d[i]+d[i-1]) if i and d[i]@d[i-1]>crease else d[i]; nb=unit(d[i]+d[i+1]) if i+1<len(d) and d[i]@d[i+1]>crease else d[i]
            for j in range(seg):
                v=[]
                for (x,r),n,k,l in((a,na,j,i),(b,nb,j,i+1),(b,nb,j+1,i+1),(a,na,j+1,i)): s,c=ca(2*math.pi*k/seg); v.append((V3(x,r*s,r*c),V3(n[0],n[1]*s,n[1]*c),U(l,k)))
                if a[1]>1e-6: L.append(T(*zip(v[0],v[1],v[3]),f))
                if b[1]>1e-6: L.append(T(*zip(v[1],v[2],v[3]),f))
    A=skin.WALL; wall=lambda v,k:px(A[0]+(A[2]-A[0])*(.02+.96*abs((k/seg*4)%2-1)),A[1]+(A[3]-A[1])*v); B=skin.TREAD
    turn([(-half,R*.60),(-half,R*.93),(-half+.016,R)],lambda l,k:black,1)
    n=len(L); turn([(-half+.016,R),(half-.020,R)],lambda l,k:px(B[0]+(B[2]-B[0])*.5,B[1]+(B[3]-B[1])*l),1)
    for i,t in enumerate(L[n:]):                   # the tread runs round
        j=i//2; a=[(math.atan2(p[1],p[2])-2*math.pi*j/seg+.5)%(2*math.pi)-.5 for p in t.P]; t.U=[px(B[0]+(B[2]-B[0])*(.05+.15*g/(2*math.pi/seg)+.15*(j%6)),B[1]+(B[3]-B[1])*(p[0]+half-.016)/(2*half-.036)) for g,p in zip(a,t.P)]
    turn([(half-.020,R),(half-.004,R*.955),(half+.004,R*.885),(half-.004,rim*1.015)],lambda l,k:wall((0,.18,.50,1)[l],k),1)
    rows=[(half-.004,rim*1.018),(half+.001,rim*1.000),(half-.003,rim*.972),(half-.013,rim*.945),(half-.055,rim*.925),(half-.120,rim*.905)]; turn(rows,lambda l,k:lip((.02,.12,.26,.40,.70,1)[l]),0)
    # the spokes: from under the rim's edge down to the hub, slim, with a ridge and deep sides, wider where they meet either
    a0,b0,a1,b1=skin.SPOKE; N=skin.SPOKES; face=lambda r:half-.016-dish*max(0,1-(r-rim*.30)/(rim*.64))**.85
    for i in range(N):
        s,c=ca(2*math.pi*i/N+math.pi/2); w=V3(0,c,-s); o=lambda x,r,q:V3(x,r*s,r*c)+w*q; S=[]
        for v,h in((.27,.0150),(.42,.0092),(.84,.0095),(.955,.0165)):
            r=rim*v; h=h*rim/.265; x=face(r); S.append([o(x-.034,r,-h*1.05),o(x-.0035,r,-h),o(x,r,-h*.45),o(x,r,h*.45),o(x-.0035,r,h),o(x-.034,r,h*1.05)])
        for l in range(3):
            va,vb=[(1-(.27,.42,.84,.955)[q]) /.73 for q in(l,l+1)]
            for j in range(5):
                q=[S[l][j],S[l][j+1],S[l+1][j+1],S[l+1][j]]; n=unit(np.cross(q[1]-q[0],q[3]-q[0])); u=(0,.10,.32,.68,.90,1); want=V3(1,0,0) if 0<j<4 else w*(1 if j==4 else -1); n=n if n@want>0 else -n
                add(L,q,[n]*4,[px(a0+(a1-a0)*u[k],b0+(b1-b0)*(1-z)) for k,z in((j,va),(j+1,va),(j+1,vb),(j,vb))] if 0<j<4 else [px(a0+(a1-a0)*.02,b0+(b1-b0)*.5)]*4,0)
    cx,cy,wr=skin.WHEEL; q=lambda z,y:px(cx+z*side/rim*wr,cy-y/rim*wr); x=face(rim*.30); hs=16; ring=[(x-.020,rim*.325),(x+.004,rim*.318),(x+.009,rim*.295),(x+.009,rim*.262),(x+.001,rim*.245),(x+.001,rim*.130),(x+.022,rim*.112),(x+.026,rim*.085),(x+.026,0)]; n=len(L); turn(ring,lambda l,k:(0,0),0,seg=hs,crease=.85)
    for t in L[n:]: t.U=[q(p[2],p[1]) for p in t.P]
    bx,by,br=skin.BRAKE; d=half-.016-dish-.050; n=len(L); turn([(d-.020,rim*.80),(d,rim*.80),(d,0)],lambda l,k:(0,0),1,seg=18)
    for t in L[n:]: t.U=[px(bx+p[2]/(rim*.80)*br*.88,by-p[1]/(rim*.80)*br*.88) for p in t.P]
    turn([(d-.030,rim*.93),(d-.030,0)],lambda l,k:SW('dark'),1,seg=12)
    for t in L:
        for v in(*t.P,*t.N): v[0]*=side
    return L
def build(source,badge=None,letters=None):
    e=D.entries(source); M=m.parse_fce(e['car.fce']); assert len(M.parts)==5 and M.parts[0].triangles==1226,'not the car as it came'
    B=own(M); even(B); body=B+mirrored(B); print('  body             %d, its own'%len(body))
    if letters:                                    # flat: the strip's plane does not change
        J=script(-1.95); strip=[t for t in body if t.f==1 and J.pick(t)]; ids=set(map(id,strip))
        for t in strip: t.f=0
        strip=D.inset(strip,J); [setattr(t,'f',1) for t in strip]; body=[t for t in body if id(t) not in ids]+strip
    if badge: b=emblem(B,badge); D.orient(b,-1); body+=b
    W=[]
    for i in range(1,5):
        Q=np.array([p for P,*_ in D.tris(M,M.parts[i]) for p in P]); lo,hi=Q.min(0),Q.max(0); o=(lo+hi)/2; w=wheel((hi[2]-lo[2])/2,(hi[0]-lo[0])/2,1 if o[0]>0 else -1,DISH[0] if i<3 else DISH[1])
        for t in w: t.P=[v+[o[0],M.parts[i].origin[1],M.parts[i].origin[2]] for v in t.P]
        D.orient(w,-1); W.append(w)
    print('  wheels          ',[len(w) for w in W]); return M,body,W,bake(M,e['car00.tga'])
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--badge',help='a picture for the nose: see-through round it, or on white'); ap.add_argument('--script',help='the lettering for the tail, see-through round it'); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); e=D.entries(a.source); tga=e['car00.tga']; M,B,W,baked=build(a.source,a.badge,a.script); fce=bytearray(D.pack(M,B,W,a.source,([],[(0,0,0)]*2)))
    fce[0x34:0xF8]=e['car.fce'][0x34:0xF8]         # its lamps' glow stays where it was
    fce=bytes(fce); fce+=bytes(max(0,struct.unpack_from('<I',fce,4)[0]*0x84+0x1f04-len(fce))); (out/'car.fce').write_bytes(fce)
    hd=skin.make(a.badge,a.script,baked); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small); (out/'exhausts.json').write_bytes((Path(a.source)/'exhausts.json').read_bytes())
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        (car/'car00-hd.png').write_bytes((out/'car00-hd.png').read_bytes()); print('installed in %s'%car)
if __name__=='__main__': main()
