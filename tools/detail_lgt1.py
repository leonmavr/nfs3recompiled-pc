#!/usr/bin/env python3
"""The Lotus Elise GT1 (lgt1) in detail: a new body with the shapes of the road car, at the game car's own size, wheels
and place of everything, with lamps, wheels, pipes and badge of its own, and its texture at 2048.

    python3 tools/detail_lgt1.py FROM OUT --model "2006 Lotus Elise.zip" [--badge emblem.png] [--lines none] [--install]

FROM is a folder with the car's own car.viv; OUT gets car.fce, car00.tga (256), car00-hd.png (2048, what NFS_CAR_SKINS
draws) and exhausts.json.  Half a car is built, the right one, and mirrored, so both sides are the same.
detail_lgt1_body.py has the shape and how it is brought to few triangles; detail_corv.py, detail_diab.py and detail_dcdy.py
the tools; detail_lgt1_skin.py draws the texture.  The far models stay the game's.  TECHNICAL.md, "The Elise GT1 in detail".
"""
import argparse, json, math, struct, sys
from pathlib import Path
import numpy as np
sys.path.insert(0, str(Path(__file__).resolve().parent))
import car_model as m
import detail_corv as D
import detail_diab as I
import detail_dcdy as Y
import detail_lgt1_skin as skin
import detail_lgt1_body as body_
from car_perf import replace_archive_entry
from detail_corv import T, unit, k3
from detail_diab import normal, px, uvpx, V3
from detail_dcdy import add, loft, fan, mirrored

CAR='lgt1'; I.skin=D.skin=Y.skin=skin; SW=lambda n:px(*skin.SWATCH[n]); I.TYRE_SEG=24; DISH=.034; EDGE=38.
def wrapped(U): U=np.array(U); return U-np.floor(U.mean(0))
def disc_uv(name,c,a,b,r): X,Y_,R=skin.LENSES[name]; return lambda p:px(X+(p-c)@a/r*R,Y_-(p-c)@b/r*R)
def can(c,ax,r,name,length=0,seg=16,out='chrome',f=0):
    """a round lamp: a bright ring round its front, the glass domed in it, a tube behind if it stands free; c the middle of its front"""
    ax=unit(ax); a=unit(np.cross(V3(0,1,0),ax)); b=np.cross(ax,a); a=a if a[0]>0 else -a; ring=lambda k,h:[c+ax*h+(a*math.cos(2*math.pi*i/seg)+b*math.sin(2*math.pi*i/seg))*r*k for i in range(seg)]; mid=lambda h:(lambda q:c+ax*h)
    o0,o1,i0=ring(1,-length),ring(1,0),ring(.86,.002); g1=ring(.50,.008); L=loft([o0,o1],'black',closed=True,flip=lambda q:q-(q-c-ax*((q-c)@ax))*.5,f=1) if length else []; L+=loft([o1,i0],out,closed=True,flip=mid(-.1)); u=disc_uv(name,c,a,b,r*.86); w=lambda q:unit(ax+(q-c-ax*((q-c)@ax))/r*.7)
    i0=ring(.86,-.004)
    for i in range(seg): j=(i+1)%seg; q=[i0[i],i0[j],g1[j],g1[i]]; add(L,q,[w(v) for v in q],[u(v) for v in q],0)
    top=c+ax*.011; L+=[T([top,g1[i],g1[(i+1)%seg]],[ax,w(g1[i]),w(g1[(i+1)%seg])],[u(top),u(g1[i]),u(g1[(i+1)%seg])],0) for i in range(seg)]; return L

# ---- the pieces of the zip: model, which loose parts (low and high corner), swatch, flag, triangles
def pieces():
    S=[]; lamps=lambda lo,hi:lo[1]>.5 and hi[2]<-1.6
    def put(name,i,pick,col,f,n,smooth=EDGE,uv=None,seen=None,turn=False):
        V,F=body_.piece(i,pick); F=F[:,::-1] if turn else F
        if seen: V,F=body_.clean(V,F[seen(V[F].mean(1),np.cross(V[F[:,1]]-V[F[:,0]],V[F[:,2]]-V[F[:,0]]))])
        V=body_.warp(V); W,H=body_.simplify(V,F,n); S.append((name,V,F,W,H,col,f,smooth,uv))
    V,F=body_.body(); weight=np.where((V[:,2]<-1.55)&(V[:,1]>.5),.6,1.)          # the tail lamps' hollows stay round
    V=body_.warp(V); W,H=body_.simplify(V,F,BODY,weight); S.append(('body',V,F,W,H,'body',0,EDGE,None))
    # what is black: 2 and 11 trim, 3 the diffuser, 4 the wheels' wells and the floor
    put('front grille',2,lambda a,b:a[2]>1.68 and b[1]<.28 and b[2]>1.76,'diffuser',1,300,seen=lambda c,n:n[:,2]>-1e-9)
    put('grille floor',4,lambda a,b:a[2]>1.6,'dark',1,24)
    put('turn bezel',2,lambda a,b:a[2]>1.6 and a[1]>.3 and a[0]>.3,'satin',1,44)
    put('lamp bowl',2,lambda a,b:abs(a[0]-.5)<.02 and a[2]>1.3 and a[1]<.05,'satin',1,110,seen=lambda c,n:c[:,1]>.33)
    put('hood hollow',2,lambda a,b:a[2]>1.1 and b[2]<1.6 and a[0]<.1,'dark',1,30)
    put('hood trim',11,lambda a,b:.95<a[2]<1.1 and b[1]<.55,'black',1,38)
    put('hood leaves',11,lambda a,b:a[2]>1.15,'diffuser',1,66)
    put('side intake',2,lambda a,b:a[0]>.65 and a[2]<-.9 and b[2]>-.6,'dark',1,78)
    put('intake fins',2,lambda a,b:a[0]>.65 and -.9<a[2]<-.4 and b[2]<-.44 and b[1]<.55,'diffuser',1,54)
    put('door handle',11,lambda a,b:a[0]>.7,'dark',1,14)
    put('louvres',11,lambda a,b:b[2]<-.70 and a[1]>.6 and a[2]>-1.4,'satin',1,80)
    put('windows\' frame',11,lambda a,b:(a[0]<.1 and b[0]>.6) or (a[2]<-.5 and b[2]>-.62 and a[1]>.6),'black',1,66)
    put('windscreen seal',14,None,'black',1,16)
    put('tail surround',2,lambda a,b:b[2]<-1.45 and a[1]<.2 and a[0]<.1 and b[0]>.5,'dark',1,24,uv='flat')
    put('lamps\' hollow',11,lambda a,b:a[0]>.6 and b[2]<-1.6,'dark',1,16); put('lamps\' fins',2,lambda a,b:a[0]>.61 and b[2]<-1.6,'satin',1,28)
    put('diffuser',3,None,'diffuser',1,100)
    put('wells, floor',4,lambda a,b:a[2]<1.6,'black',1,92)
    put('mirror ring',2,lambda a,b:a[0]>.75 and a[1]>.6,'black',1,26); put('mirror glass',13,lambda a,b:a[0]>.7,'glass',2,12); put('mirror band',15,lambda a,b:a[0]>.7 and a[1]>.62,'black',1,8)
    put('windscreen',18,lambda a,b:a[2]>.2 and a[0]<.1,'glass',2,40); put('side window',18,lambda a,b:abs(a[0]-.53)<.02 and a[2]<0 and a[1]>.6,'glass',2,13)
    V,F=body_.piece(18,lambda a,b:a[0]<.1 and b[2]<-.5 and b[1]<.91); k=len(F)//2; V,F=body_.clean(V,F[:k]); V=body_.warp(V); S.append(('rear window',V,F,V,F,'glass',2,EDGE,None))
    put('turn lamp',18,lambda a,b:a[2]>1.6 and a[0]<.4,'AMBER',0,26); put('side lamp',18,lambda a,b:.6<a[2]<.8,'AMBER',0,8); put('front marker',18,lambda a,b:a[0]>.7 and 1.37<a[2]<1.4,'AMBER',0,10); put('rear marker',18,lambda a,b:a[0]>.8 and a[2]<-1,'RED',0,10)
    for i,t in enumerate(S):                        # the glass goes a little under its frames
        if t[0] in('windscreen','side window','rear window'): W,H=t[3],t[4]; c=(W.min(0)+W.max(0))/2*[t[0]=='side window',1,1]; n=np.cross(W[H[:,1]]-W[H[:,0]],W[H[:,2]]-W[H[:,0]]).sum(0); n[0]*=t[0]=='side window'; q=c+(W-c)*1.035-unit(n)*.006; S[i]=(*t[:3],q,*t[4:])
    return S
BODY=1194; FEW=6                                             # pixels
def door_uv(p): a,b,c,d=skin.DOOR_AT; z0,y0,z1,y1=skin.DOOR_M; return px(a+(p[2]-z0)/(z1-z0)*(c-a),d-(p[1]-y0)/(y1-y0)*(d-b))
def triangles(S,lines):
    """the pieces as the tools' triangles, with their place in the texture"""
    L=[]; lost=0
    for name,V,F,W,H,col,f,smooth,uv in S:
        N=body_.shaded(V,F,W,H,smooth) if uv!='flat' else np.tile([0,0,-1.],(len(H),3,1)); print('  %-16s %5d of %d'%(name,len(H),len(F)))
        for h,n in zip(H,N):
            P=W[h]
            if col in skin.LENSES:
                X,Y_,R=skin.LENSES[col]; lo,hi=W.min(0),W.max(0); c=(lo+hi)/2; e=(hi-lo)/2; i=0 if e[0]>e[2]*.4 else 2; U=[px(X+(p[i]-c[i])/e[i]*R*.80,Y_-(p[1]-c[1])/e[1]*R*.80) for p in P]
            elif name=='body' and lines and min(p[0] for p in P)>.6 and abs(normal(T(P,n,[SW(col)]*3,0))[0])>.4 and -.75<P[:,2].min() and P[:,2].max()<.95 and skin.crosses(P[:,[2,1]],skin.DOOR):
                z0,y0,z1,y1=skin.DOOR_M; ok=z0<=P[:,2].min() and P[:,2].max()<=z1 and y0<=P[:,1].min() and P[:,1].max()<=y1; lost+=not ok; U=[door_uv(p) for p in P] if ok else [SW(col)]*3
            else: U=[SW(col)]*3
            L.append(T(P,n,U,f))
    if lost: print('  %d triangles on the door\'s line are outside its chart'%lost)
    return L
def lamps():
    """the round lamps, where the zip has them: headlamps in their dark bowls, tail lamps in the body's hollows"""
    L=[]; glow=None
    for c,ax,r,name in((V3(.490,.171,-2.032),V3(.30,.05,-1),.0665,'TAIL_R'),(V3(.650,.160,-1.952),V3(.46,.05,-1),.0650,'TAIL_A')): L+=can(c,ax,r,name,length=.04,out='steel',seg=16)
    for c,ax in((V3(.490,.171,-1.985),V3(.30,.05,-1)),(V3(.650,.160,-1.900),V3(.46,.05,-1))):          # dark behind them
        ax=unit(ax); a=unit(np.cross(V3(0,1,0),ax)); b=np.cross(ax,a); L+=fan([c+(a*math.cos(i*math.pi/4)+b*math.sin(i*math.pi/4))*.086 for i in range(8)],ax,'dark',1)
    for x,z,name in((.53,1.59,'HEAD2'),(.63,1.54,'HEAD')):
        V,F=body_.piece(8,lambda a,b:abs(a[0]-x)<.02 and abs(a[2]-z)<.02); V=body_.warp(V); c=(V.min(0)+V.max(0))/2; r=(V[:,1].max()-V[:,1].min())/2*1.12; L+=can(c+V3(0,.0,.012),V3(.12,.16,1),r,name,length=.03,seg=12); glow=c if name=='HEAD' else glow
    return L,glow
def closers(S):
    """between the body's wheel arches and the wells behind them, and behind the door's handle: no gap to look through"""
    V,F=[(W,H) for n,_,_,W,H,*_ in S if n=='body'][0]; L=[]; e=np.unique(body_.boundary(F))
    for cy,cz in((-.252,1.360),(-.223,-1.294)):
        ang=lambda p:(math.degrees(math.atan2(p[1]-cy,p[2]-cz))+90)%360-90; q=sorted((V[i] for i in e if V[i][0]>.88 and .30<np.hypot(V[i][1]-cy,V[i][2]-cz)<.43 and V[i][1]>-.42),key=ang); k=[q[0]]       # the lip's own points, one in about ten degrees
        for p in q[1:-1]: k+=[p]*(ang(p)-ang(k[-1])>9.5 and ang(q[-1])-ang(p)>5)
        R=[[p+V3(-.004,0,0),p+V3(-.42,0,0)+unit(p-V3(p[0],cy,cz))*.012] for p in k+[q[-1]]]
        L+=loft([[p[0] for p in R],[p[1] for p in R]],'black',f=1,flip=lambda p,cy=cy,cz=cz:p+(p-V3(p[0],cy,cz)))
    x=min(t[0] for n,_,_,W,H,*_ in S if n=='door handle' for t in W)-.004; add(L,[V3(x,.078,-.605),V3(x,.078,-.545),V3(x,.125,-.545),V3(x,.125,-.605)],[V3(1,0,0)]*4,[SW('dark')]*4,1); add(L,[V3(.03,.243,-.84),V3(.43,.243,-.84),V3(.36,.196,-1.49),V3(.03,.196,-1.49)],[V3(0,1,0)]*4,[SW('dark')]*4,1)          # dark under the louvres
    z=max(p[2] for n,_,_,W,H,*_ in S if n=='rear window' for p in W)+.012; add(L,[V3(0,.262,z),V3(.55,.262,z),V3(.555,.40,z),V3(0,.50,z)],[V3(0,0,-1)]*4,[SW('dark')]*4,1); add(L,[V3(0,.50,z),V3(.555,.40,z),V3(.40,.485,z)],[V3(0,0,-1)]*3,[SW('dark')]*3,1); return L
def nets():
    """the mesh each side of the number plate's place, black hexagons over the dark"""
    V,F=body_.piece(7); V=body_.warp(V); t=body_.trimesh.Trimesh(V,F,process=False); L=[]; a,b,c,d=skin.NET; m_=(c-a)/skin.NET_M[0]; xs=np.linspace(V[:,0].min(),V[:,0].max(),4); ys=(V[:,1].min(),V[:,1].max()); o=V3(0,0,0)
    q=np.array([[x,y,-2.4] for x in xs for y in ys]); z=[V[np.argmin(np.hypot(V[:,0]-x,(V[:,1]-y)*1.5))][2] for x,y,_ in q]; P=[V3(x,y,w-.022) for (x,y,_),w in zip(q,z)]; u=lambda p:px(a+(p[0]-xs[0])*m_,d-(p[1]-ys[0])*m_)
    for i in range(3): k=[P[2*i],P[2*i+2],P[2*i+3],P[2*i+1]]; n=unit(np.cross(k[1]-k[0],k[3]-k[0])); n=n if n[2]<0 else -n; add(L,k,[n]*4,[u(p) for p in k],1)
    return L
PIPE=(.0455,-.353,.0400,-1.965)                              # x, y, radius, how far back
def pipe():
    x,y,r,z=PIPE; n=10; ring=lambda k,h:[V3(x+r*k*math.cos(2*math.pi*i/n),y+r*k*math.sin(2*math.pi*i/n),z+h) for i in range(n)]; c=lambda q:V3(x,y,q[2]); L=loft([ring(.95,.16),ring(1,0)],'steel',closed=True,flip=c); L+=loft([ring(1,0),ring(.84,-.001)],'chrome',closed=True,flip=lambda q:q+V3(0,0,1)); L+=loft([ring(.84,0),ring(.80,.055)],'dark',f=1,closed=True,flip=lambda q:q+(q-c(q))); return L+fan(ring(.80,.055),V3(0,0,-1),'dark',1)
def emblem(L):
    """the round badge, laid on the nose"""
    y,r=skin.BADGE; t=body_.trimesh.Trimesh(np.array([p for t in L if t.f==0 for p in t.P]),np.arange(3*sum(t.f==0 for t in L)).reshape(-1,3),process=False); hit=lambda y:t.ray.intersects_location([[.004,y,4.]],[[0,0,-1.]])[0]; at=lambda y:max(hit(y),key=lambda p:p[2])*[0,1,1]
    p=at(y); s=unit(at(y+r*.7)-at(y-r*.7)); a=V3(-1,0,0); n=unit(np.cross(a,s)); n=n if n[2]>0 else -n; b=s if s[1]>0 else -s; k=16; ring=lambda q,h:[p+n*h+(a*math.cos(2*math.pi*i/k)+b*math.sin(2*math.pi*i/k))*r*q for i in range(k)]; X,Y_,R=skin.EMBLEM
    L=loft([ring(1,-.010),ring(1,.0045)],'chrome',closed=True,flip=lambda q:p); t=ring(1,.0045); u=lambda q:px(X+(q-p)@a/r*R*.985,Y_-(q-p)@b/r*R*.985); return L+[T([t[0],t[i],t[i+1]],[n]*3,[u(t[0]),u(t[i]),u(t[i+1])],0) for i in range(1,k-1)]
def script(L,high=.0055,deep=.003):
    """the car's name between the tail lamps, letters of raised metal"""
    from mapbox_earcut import triangulate_float64 as cut
    w,h,y0=skin.SCRIPT_M; a,b,c,d=skin.SCRIPT_AT; t=body_.trimesh.Trimesh(np.array([p for q in L if q.f==0 for p in q.P]),np.arange(3*sum(q.f==0 for q in L)).reshape(-1,3),process=False)
    def at(x,y): q=t.ray.intersects_location([[abs(x)+.0003,y,-4.]],[[0,0,1.]])[0]; return min(q,key=lambda p:p[2])[2]
    def out(x,y): e=.03; return unit(V3((at(x+e,y)-at(x-e,y))/2/e,(at(x,y+e)-at(x,y-e))/2/e,-1))
    M=[]
    for p in skin.SCRIPT:
        p=[(u*w,y0+v*h) for u,v in p]; N=[out(*q) for q in p]; P=[V3(x,y,at(x,y)) for x,y in p]; top=[q+n*high for q,n in zip(P,N)]; low=[q-n*deep for q,n in zip(P,N)]; uv=[px((a+c)/2+x/w*(c-a),(b+d)/2-(y-y0)/h*(d-b)) for x,y in p]; k=len(p)
        for i,j,l in cut(np.array(p),np.array([k],'u4')).reshape(-1,3): M.append(T([top[i],top[j],top[l]],[N[i],N[j],N[l]],[uv[i],uv[j],uv[l]],0))
        s=1 if sum(p[i][0]*p[(i+1)%k][1]-p[(i+1)%k][0]*p[i][1] for i in range(k))>0 else -1
        for i in range(k): j=(i+1)%k; n=unit(V3(p[j][1]-p[i][1],p[i][0]-p[j][0],0)*s); add(M,[top[i],top[j],low[j],low[i]],[n]*4,[SW('steel')]*4,0)
    print('  the name %d'%len(M)); return M
def brake_light():
    """the row of red lamps at the top of the rear window"""
    V,F=body_.piece(18,lambda a,b:a[0]<.1 and a[1]>.88 and b[2]<-.5); V=body_.warp(V); x,y0,y1=V[:,0].max(),V[:,1].min()+.003,V[:,1].max()-.003; z=lambda y:V[np.abs(V[:,1]-y)<.015][:,2].min()-.002; a,b,c,d=skin.BRAKE_LIGHT; q=[V3(-x,y0,z(y0)),V3(x,y0,z(y0)),V3(x,y1,z(y1)),V3(-x,y1,z(y1))]; n=unit(np.cross(q[1]-q[0],q[3]-q[0])); n=n if n[2]<0 else -n; L=[]; add(L,q,[n]*4,[px(a,d),px(c,d),px(c,b),px(a,b)],0); return L
COVER={(.902,.084,1.759):(1363,838),(.768,.110,1.767):(1348,874),(.640,-.028,1.989):(1390,899),(.683,.100,1.762):(1339,906),(.788,.137,1.674):(1320,868),(.926,.126,1.676):(1337,833),(.953,.008,1.754):(1364,823),(.807,-.080,1.937):(1417,834)}        # the game's lamp cover, given its place on the hood's chart
def old_skin(M,part):
    """the right half of the game's own skin, for `skin.places`: the far models' charts are drawn from it"""
    H=[]
    for t in part(0):
        xs=[p[0] for p in t.P]; q=np.array([uvpx(u) for u in t.U]).mean(0)
        if min(xs)<-.004 or max(xs)<.004 or t.f not in(0,): continue
        if .77<min(xs) and max(xs)<.98 and min(p[1] for p in t.P)>.07 and min(p[2] for p in t.P)>.66 and max(p[2] for p in t.P)<.76: continue         # the game's mirror
        if 1060<q[0]<1256 and q[1]<160: continue                    # its lamp's box
        H.append((t.P,[normal(t)]*3,t.U))
        if 900<q[0]<1056 and q[1]<186: H.append((t.P,[normal(t)]*3,[px(*COVER[min(COVER,key=lambda k:np.linalg.norm(p-V3(*k)))]) for p in t.P]))
        if normal(t)[0]<-.5 and min(p[2] for p in t.P)>.3: H.pop()
    return [(np.array(P),N,np.array(U)) for P,N,U in H]
def build(source,model,lines):
    M=m.parse_fce(D.entries(source)['car.fce']); part=lambda i:[T(P,N,wrapped(U),f&15) for P,N,U,pg,f in D.tris(M,M.parts[i])]; assert M.parts[0].triangles==656 and len(M.parts)==12,'not the game\'s own Elise'
    body_.load(model); S=pieces(); A=triangles(S,lines); X,glow=lamps(); X+=nets()+closers(S); one=emblem(A)+brake_light()+script(A); parts=dict(pipes=pipe()); print('  lamps, nets %d'%len(X))
    for k,v in parts.items(): print('  %-16s %d'%(k,len(v))); X+=v
    D.orient(A,-1); D.orient(X,-1); half=A+X; W=[]
    for i in range(1,5):
        Q=np.concatenate([t.P for t in part(i)]); lo,hi=Q.min(0),Q.max(0); o=(lo+hi)/2; w=I.wheel((hi[2]-lo[2])/2,(hi[0]-lo[0])/2,1 if o[0]>0 else -1,DISH)
        for t in w: t.P=[v+[o[0],M.parts[i].origin[1],M.parts[i].origin[2]] for v in t.P]
        D.orient(w,-1); W.append(w)
    # the game draws a triangle from its front only: turn what is seen from behind, and give both sides to what is seen from both; leave out what is never seen
    full=half+mirrored(half)+one+[t for w in W for t in w]; f,r=body_.seen(np.array([t.P for t in full]),np.array([normal(t) for t in full])); n=len(half); f,r=f[:n]+f[n:2*n],r[:n]+r[n:2*n]; new=[]; count=[0,0,0]; slit=lambda t:t.f==1 and all(.15<p[1]<.32 and p[2]<-.6 for p in t.P) and normal(t)[1]>.8          # the louvres' floor
    low=lambda t:all(p[1]<-.33 for p in t.P) and abs(normal(t)[1])>.8
    for t,a,b in zip(half,f,r):
        w=normal(t); back=T([p-w*.0012 for p in t.P[::-1]],[-q for q in t.N[::-1]],t.U[::-1],t.f)          # a hair behind, so that the two never fight
        if a+b==0 and not low(t) and not slit(t): count[2]+=1; continue
        if b>FEW and a<=b*.08 and not low(t): new.append(T(t.P[::-1],[-q for q in t.N[::-1]],t.U[::-1],t.f)); count[0]+=1
        elif b>2*FEW and b>.12*a and not low(t): new+=[t,back]; count[1]+=1
        else: new.append(t)
    print('  turned %d, given both sides %d, never seen %d'%tuple(count)); half=new; body=half+mirrored(half)+one; D.orient(body,-1)
    print('  body %d, wheels %s'%(len(body),[len(w) for w in W])); return M,body,W,old_skin(M,part),glow
def pack(M,B,W,source,glow):
    f=D.pack(M,B,W,source,([],[glow*[-1,1,1]+[0,0,.03],glow+[0,0,.03]])); f+=bytes(max(0,struct.unpack_from('<I',f,4)[0]*0x84+0x1f04-len(f))); return f          # the headlights' glow at the new lamps
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('source'); ap.add_argument('out'); ap.add_argument('--model',required=True,help='"2006 Lotus Elise.zip"'); ap.add_argument('--badge',help="the round badge's relief, dark lines on light"); ap.add_argument('--lines',choices=('doors','none'),default='doors'); ap.add_argument('--install',action='store_true'); a=ap.parse_args()
    out=Path(a.out); out.mkdir(parents=True,exist_ok=True); tga=D.entries(a.source)['car00.tga']; M,B,W,S_,glow=build(a.source,a.model,a.lines!='none'); fce=pack(M,B,W,a.source,glow); (out/'car.fce').write_bytes(fce)
    hd=skin.make(tga,skin.places(S_),a.badge,a.lines); hd.save(out/'car00-hd.png'); small=skin.tga_of(hd,tga); (out/'car00.tga').write_bytes(small); x,y,r,z=PIPE
    old=Path(a.source)/'exhausts.json'; ex=json.loads(old.read_text()) if old.exists() else {}
    (out/'exhausts.json').write_text(json.dumps(dict(ex,exhausts=[dict(x=round(x*s,4),y=y,z=round(z-.015,4),radius=r) for s in(-1,1)]),indent=2)+'\n')
    n=struct.unpack_from('<I',fce,4)[0]; print('%d triangles in the near model; the file holds: %s'%(len(B)+sum(map(len,W)),n<=(len(fce)-0x1f04)//0x84))
    if a.install:
        car=Path(__file__).resolve().parent.parent/'gamedata'/'carmodel'/CAR
        for name,payload in(('car.fce',fce),('car00.tga',small)): replace_archive_entry(car/'car.viv',name,payload); (car/name).write_bytes(payload)
        for name in('exhausts.json','car00-hd.png'): (car/name).write_bytes((out/name).read_bytes())
        print('installed in %s'%car)
if __name__=='__main__': main()
