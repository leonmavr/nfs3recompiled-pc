"""scig: its texture at 2048 x 2048, for tools/detail_scig.py, and the outlines of its side vents.

The car's own 512 picture, made four times bigger, with two things drawn anew: the vents in the flank, and small pictures for the
new wheels and vanes in places the old wheels had.  Every px is of the 2048 sheet; the flank's chart lies upside down (y grows
towards the roof)."""
import math, numpy as np, cairo, cv2
from PIL import Image
from detail_corv_skin import tga_of
SIDE=2048; OLD=512; F=SIDE//OLD; PAINT,DETAIL=117,255
# ---- the flank's chart in metres: px = side_(z, y)
CHART=((1044.8,481.7),(1880.5,614.7))
side_=lambda z,y:(CHART[0][0]+CHART[0][1]*z,CHART[1][0]+CHART[1][1]*y)
metres=lambda x,y:((x-CHART[0][0])/CHART[0][1],(y-CHART[1][0])/CHART[1][1])
# ---- the vents, as the game's picture has them, px of an enlargement by 8 of the 512 picture from (100, 385)
at=lambda x,y:((100+x/8)*F,(385+y/8)*F)
LINES=[[(350,268),(338,500),(305,690)],[(508,268),(497,470),(465,660)],[(657,268),(648,470),(625,630)],[(806,268),(795,440),(768,590)],[(948,268),(932,440),(918,540)],[(1115,268),(1112,350),(1101,440)],[(1287,268),(1286,285),(1284,305)]]     # from the wheel to the arc's tip: edges of the six openings
ARC=[(10,743),(150,731),(305,707),(465,676),(625,642),(768,600),(918,543),(1010,497),(1100,440),(1215,358),(1335,266)]     # the edge over them, down to the sill
DOOR=[(918,543),(912,585),(905,630)]              # the door's own gap where it meets the arc
WEDGE=.040                                         # metres: how far under the arc the two front vanes' rear corners are
SILL=274
# ---- where the new pictures are: the old wheel (WHEEL) and tyre (BLACK) pictures go to smaller places for the far models
WHEEL_OLD=(1531,0,2047,522); WHEEL=(1532,0,1916,388); BLACK_OLD=(1274,0,1526,254); BLACK=(1928,440,1988,500)
BRAKE=(1400,128,118); VANE=(1544,400,1664,508); WALL=(1676,400,1704,508); SPOKE=(1716,400,1772,508); LIP=(1784,400,1916,508)
TREAD=(1928,6,2042,102); TYRE=(1928,112,2042,212); HUB=(1984,276,54)
SWATCH={n:(1940+26*(i%4),350+26*(i//4)) for i,n in enumerate(('rubber','dark','edge','inside','steel','dim','black','nut'))}
def smooth(p,n=8):
    """a curve through the points"""
    p=[np.array(q,float) for q in p]; p=[2*p[0]-p[1],*p,2*p[-1]-p[-2]]; o=[]
    for a,b,c,d in zip(p,p[1:],p[2:],p[3:]):
        for i in range(n): t=i/n; o.append(.5*(2*b+(c-a)*t+(2*a-5*b+4*c-d)*t*t+(3*b-a-3*c+d)*t**3))
    return np.array(o+[p[-2]])
def line_m(p): return np.array([metres(*at(*q)) for q in smooth(p)])      # in metres (z, y)
def clean(small):
    """the flank without its painted lines, on the 512 picture"""
    m=np.zeros((OLD,OLD),'u1')
    for p,w in [(l,3) for l in LINES]+[(ARC,4)]:
        q=np.array([[a/F,b/F] for a,b in (at(*v) for v in smooth(p))]); q=q[q[:,1]>385+277/8]; cv2.polylines(m,[np.round(q*16).astype(int)],False,255,w,cv2.LINE_AA,4)
    m[:385+34]=0; ok=small[...,3]==PAINT; m[~ok]=0; g=small.copy(); black=(~ok)|(small[...,2]<60)
    v=cv2.inpaint(np.where(black,118,small[...,2]).astype('u1'),cv2.dilate(m,np.ones((3,3),'u1')),4,cv2.INPAINT_TELEA); keep=(m>0)&~black
    g[keep,:3]=v[keep][:,None]; return g
def bigger(small):
    """four times bigger; own colour and paint stay apart, the key keeps its edge"""
    a=small.astype('f4'); al=a[...,3]; own=np.where(al>=128,1.,0.).astype('f4'); size=(SIDE,SIDE)
    rgb=np.clip(cv2.resize(a[...,:3],size,interpolation=cv2.INTER_CUBIC),0,255); w=np.clip(cv2.resize(own,size,interpolation=cv2.INTER_LINEAR),0,1); key=cv2.resize((al<8).astype('f4'),size,interpolation=cv2.INTER_LINEAR)>.5
    return np.dstack([rgb,np.where(key,0,PAINT+(DETAIL-PAINT)*w)]).astype('f4')
def pad(a,cover):
    """the paint runs on past the arches' edges, so none of the black beside them shows as steps"""
    x0,y0,x1,y1=130,1560,1760,1930; c=cover[y0:y1,x0:x1]; core=cv2.erode(c,np.ones((11,11),'u1')); near=cv2.dilate(c,np.ones((15,15),'u1'))
    _,lab=cv2.distanceTransformWithLabels((core==0).astype('u1'),cv2.DIST_L2,5,labelType=cv2.DIST_LABEL_PIXEL); s=a[y0:y1,x0:x1]; ys,xs=np.nonzero(core); src=np.zeros((lab.max()+1,2),int); src[lab[ys,xs]]=np.c_[ys,xs]
    arch=np.zeros_like(c)
    for cx,cy,r in((324,1700,240),(1588,1700,240)): cv2.circle(arch,(cx-x0,cy-y0),r,1,-1)
    q=s[src[lab][...,0],src[lab][...,1]]; t=(near>0)&(core==0)&(arch>0)&((s[...,2]<q[...,2]-4)|(s[...,3]!=PAINT))&(q[...,3]==PAINT); s[t]=q[t]          # only what is darker than the paint beside it
def stroke(a,p,width,v,k,blur=0,off=0):
    """a soft line in the paint"""
    m=np.zeros((SIDE,SIDE),'u1'); q=np.array([at(*x) for x in smooth(p)])+[0,off]; cv2.polylines(m,[np.round(q*16).astype(int)],False,255,1,cv2.LINE_AA,4) if width<=1 else cv2.polylines(m,[np.round(q*16).astype(int)],False,255,width,cv2.LINE_AA,4)
    m=cv2.GaussianBlur(m,(0,0),blur) if blur else m; w=(m/255.*k)[...,None].astype('f4'); w[a[...,3]!=PAINT]=0; a[...,:3]=a[...,:3]*(1-w)+v*w
def vents_flat(a):
    """the six openings as the medium model shows them: a picture; the near one has them cut in"""
    from_=lambda l,y:np.interp(y,l[:,1],l[:,0]); L=[np.array([at(*q) for q in smooth(l)]) for l in LINES]; A=np.array([at(*q) for q in smooth(ARC)]); y0=at(0,SILL)[1]
    x0,x1=int(L[0][:,0].min())-6,int(L[-1][:,0].max())+6; X,Y=np.meshgrid(np.arange(x0,x1),np.arange(int(y0),int(A[:,1].max())))
    top=np.interp(X,A[:,0],A[:,1]); e=[from_(l,Y) for l in L]; s=a[Y[0,0]:Y[-1,0]+1,x0:x1]; assert s.shape[:2]==X.shape
    for i in range(len(L)-1):
        u=(X-e[i])/(e[i+1]-e[i]); hit=np.interp(L[i+1][-1,0],A[:,0],A[:,1]); t=(u>=0)&(u<1)&(Y<top); up=hit-7*(1-u) if i<4 else hit*u+(np.interp(L[i][-1,0],A[:,0],A[:,1])-WEDGE*CHART[1][1])*(1-u); vane=Y<up; s[t&vane,:3]*=(.42+.58*np.clip(u,0,1)**.7)[t&vane][:,None]; s[t&~vane]=(7,7,8,DETAIL)
def rect(a,r,v,alpha): x0,y0,x1,y1=r; a[y0:y1,x0:x1,:3]=np.asarray(v,'f4')[...,None] if np.ndim(v)==2 else v; a[y0:y1,x0:x1,3]=alpha
def disc(a):
    """the brake: a drilled steel ring with worn tracks on a dark hat"""
    cx,cy,r=BRAKE; k=4; n=(r+8)*2; y,x=np.mgrid[0:n*k,0:n*k]; x=(x+.5)/k-n/2; y=(y+.5)/k-n/2; q=np.hypot(x,y)/r; th=np.arctan2(y,x)
    g=150+34*np.cos(2*th-.8)+9*np.sin(q*170)+5*np.sin(q*71+1); g=np.where(q<.50,34+16*np.cos(2*th)+10*(q>.44),g); g=np.where((q>.485)&(q<.52),22,g); g=np.where(q>.985,70,g)
    for ring,(rr,off) in enumerate(((.60,0),(.71,.33),(.82,.66),(.92,1.))):
        N=24; d=(th/(2*math.pi)*N+off)%1-.5; g=np.where(np.hypot(d*2*math.pi/N*rr,q-rr)<.0225,16,g)
    g=cv2.resize(np.clip(g,0,255).astype('f4'),(n,n),interpolation=cv2.INTER_AREA); rect(a,(cx-n//2,cy-n//2,cx+n//2,cy+n//2),20,DETAIL); a[cy-n//2:cy+n//2,cx-n//2:cx+n//2,:3]=g[...,None]*np.array([1,.995,.985])
def pictures(a):
    for r in((1526,0,2048,522),(1270,0,1530,256)): a[r[1]:r[3],r[0]:r[2]]=(0,0,0,DETAIL)
    disc(a); lin=lambda r,ax:np.linspace(0,1,r[2+ax]-r[ax])
    # a vane: across, its rear edge (deep in) to its front one at the skin; along, the sill to the arc.  Paint
    u,v=np.meshgrid(lin(VANE,0),lin(VANE,1)); g=(103+30*v)*(.20+.80*u**.85); g=np.where(u>.955,g*1.18,g); rect(a,VANE,g,PAINT)
    v=np.repeat(lin(WALL,1)[:,None],WALL[2]-WALL[0],1); rect(a,WALL,np.where(v<.07,112,112*np.exp(-(v-.07)*6.5)+7),PAINT)
    u,v=np.meshgrid(lin(SPOKE,0),lin(SPOKE,1)); c=np.abs(u-.5)*2; g=226-46*c**2; g=g*(.80+.20*np.clip(v*5,0,1))*(1-.18*np.clip((v-.80)*5,0,1)); g=np.where(c>.93,120,g); rect(a,SPOKE,g,DETAIL)
    u,v=np.meshgrid(lin(LIP,0),lin(LIP,1)); g=np.interp(u,[0,.10,.16,.24,.32,.40,.62,1],[150,232,238,178,206,176,112,44])*(1+.10*np.sin(v*2*math.pi)*np.clip((u-.2)*3,0,1)); rect(a,LIP,np.clip(g,0,250),DETAIL)
    u,v=np.meshgrid(lin(TREAD,0),lin(TREAD,1)); g=np.full(u.shape,30.); g[(np.abs((v*5)%1-.5)>.44)]=9; g[((u*6+np.abs(v-.5)*1.6)%1<.10)&(np.abs(v-.5)>.13)]=11; rect(a,TREAD,g,DETAIL)
    u,v=np.meshgrid(lin(TYRE,0),lin(TYRE,1)); g=np.interp(v,[0,.10,.2,.55,.85,.93,1],[33,28,25,29,24,38,14]); g+=5*(((u*40)%1)<.5)*(v<.10); rect(a,TYRE,g,DETAIL)
    cx,cy,r=HUB; y,x=np.mgrid[-r:r,-r:r]+.5; q=np.hypot(x,y)/r; th=np.arctan2(y,x); g=np.interp(q,[0,.36,.40,.62,.66,.78,.84,.95,1],[12,14,44,34,92,205,232,196,170])+18*np.cos(2*th-.9)*(q>.66); six=np.cos(((th+math.pi/6)%(math.pi/3))-math.pi/6)*q; g=np.where(six<.33,np.where(six<.26,9,66),g); a[cy-r:cy+r,cx-r:cx+r,:3]=np.clip(g,0,250)[...,None]*np.array([.985,.99,1.]); a[cy-r:cy+r,cx-r:cx+r,3]=DETAIL
    for n,(x,y) in SWATCH.items():
        c,al={'rubber':(24,DETAIL),'dark':(9,DETAIL),'edge':(168,PAINT),'inside':(26,PAINT),'steel':(180,DETAIL),'dim':(58,DETAIL),'black':(14,DETAIL),'nut':(70,DETAIL)}[n]; a[y-12:y+12,x-12:x+12]=(c,c,c,al)
def shrink(a,old,new,src):
    x0,y0,x1,y1=old; u0,v0,u1,v1=new; p=cv2.resize(src[y0:y1,x0:x1],(u1-u0,v1-v0),interpolation=cv2.INTER_AREA); p[...,3]=np.where(p[...,3]<90,0,np.where(p[...,3]<186,PAINT,DETAIL)); a[v0:v1,u0:u1]=p
def make(tga_small,cover):
    """(the 2048 picture, the 512 one the game itself reads)"""
    s=np.array(tga_small); a=bigger(clean(s)); src=bigger(s).copy(); pad(a,cover); pictures(a); shrink(a,WHEEL_OLD,WHEEL,src); shrink(a,BLACK_OLD,BLACK,src); shut=(a[...,3]==PAINT).copy(); vents_flat(a)
    stroke(a,DOOR,5,70,.75,1); stroke(a,ARC,4,40,.80); stroke(a,ARC,12,60,.20,3)
    hd=np.clip(a,0,255).round().astype('u1'); m=cv2.resize(hd,(OLD,OLD),interpolation=cv2.INTER_AREA); m[...,3]=np.where(m[...,3]<60,0,np.where(m[...,3]<186,PAINT,DETAIL))
    was=bigger(s).round().clip(0,255).astype('u1'); d=(np.abs(hd.astype(int)-was).max(2)>3).reshape(OLD,F,OLD,F).any((1,3)); m[~d]=s[~d]            # what did not change is the car's own, texel for texel
    return Image.fromarray(hd,'RGBA'),Image.fromarray(m,'RGBA')
