"""cout: its texture drawn again at 2048 x 2048, for tools/detail_cout.py.

Every coordinate is a px of the car's 512 x 512 picture times three (0 to 1536, y
down as an image viewer shows it).  The rear's, front's and side's charts lie
upside down there; the hood's, seen from above, is half the car, its middle at 1173."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
import detail_corv_skin as CS
from detail_corv_skin import rounded, spline, oval, grey, tga_of as _tga
S=1536; SIDE=2048; K=SIDE/S; PAINT,DETAIL=117,255
OLD_WHEEL=(1340,195); WHEEL=(1344,192,185); HOLE_R,HOLE=86.2,(0,29.4)      # the rim's picture: centre, radius; its holes: how far out, radius
WALL=(966,9,1138,50); TREAD=(966,56,1138,108); BRAKE=(1003,149,35)         # tyre wall, tread, brake disc, in the old wheel back's space
SWATCH={n:(1056+22*(i%4),126+22*(i//4)) for i,n in enumerate(('dark','rubber','chrome','steel','soot','gold'))}; SWATCH.update(slat=(1178,1030),shade=(1178,1056)); SW=16
EMBLEM_AT=(1060,1062,190,218); LENS=(889,1014,946,1168)
_box=lambda a,b,d,e:[(a,b),(d,b),(d,e),(a,e)]
TAILS=[('tail lamp, turn',_box(71,450,196,502),.020),('tail lamp, red',_box(211,450,336,502),.020),('tail lamp, reverse',_box(351,450,467,502),.020), # their outlines, how deep they sit
 ('tail reflector',_box(238,423,328,442),.010),('rear fog lamp',[(284,336),(291,299),(436,299),(444,336)],.016)]
LINES=[
 [(1204,982),(1519,982)],[(1248,1030),(1330,1016),(1420,1000),(1519,983.5)],[(1248,1030),(1248,1176)],[(1204,1030),(1248,1030)],
 [(1346.5,822),(1346.5,982)],[(1395,832),(1395,982)],[(1346.5,822),(1370,827),(1395,832)],[(1514,857),(1517,900),(1519,960),(1519.5,1040),(1519.5,1176)],
 [(205.5,974),(205.5,1176)],[(26,971),(335,973),(632,974)],[(566,975),(566,996),(547,996),(547,1176)],[(20,824),(20,974)],[(96,832),(96,941)],[(527,1030),(527,1176)],[(641,794),(640,850),(634,974)],
 [(753,1290),(740,1315),(720,1350),(702,1380),(686,1412),(673,1440),(661,1475),(652,1500),(649,1534)],
 [(993,1285),(1010,1310),(1050,1368),(1090,1425),(1128,1480),(1142,1497)],
 [(495,1316),(600,1300),(700,1293),(805,1286),(1078,1285)],[(420,1221),(476,1221)],[(476,1221),(490,1258),(508,1289)],[(1320,1222),(1394,1216)],[(1394,1216),(1408,1252)],[(1318,1280),(1420,1279),(1500,1279)],
 [(30,1361),(145,1353),(178,1334),(190,1334)],[(1484,1250),(1498,1278),(1510,1303),(1519,1309)],[(1124,794),(1132,835),(1137,856)],
 [(154,763.5),(955,765)],[(175,682),(263,682)],[(461,682),(660,682),(687,663),(955,662)],[(706,717.5),(955,718)],[(473,766),(478,786)],
 [(955,427),(487,427),(424,397.5),(50,440),(41,452),(41,512),(52,519),(408,556)],[(410,567),(411,549),(447,527),(955,527)],[(659,441),(659,515)]]
HOOD=[([(1519.5,1176),(1519,983.5),(1420,1000),(1330,1016),(1248,1030),(1248,1176)],False)]            # points, whether a curve
DOORS=[(LINES[15],True),(LINES[16],True),([(753,1290),(805,1286),(993,1285)],True)]; DOOR_TOPS=[(LINES[14],True),(LINES[25],True)]
SUBTLE=((6.4,40,.07),(2.1,42,.50))        # these gaps' width in px, grey, how strong: soft edge, then core
FRAME={i for i,l in enumerate(LINES) if l[0] in((955,427),(410,567))}     # the tail panel's edge, wide in the game's picture
SPLINES=set(range(15,17))|{7,14,17,25}
def zone(c,n):                                    # nothing of one chart runs on into the next
    for z in {'hood':((0,786,1536,390),),'side':((0,1176,1536,360),),'rear':((0,215,955,361),),'front':((0,576,955,210),)}[n]: c.rectangle(*z)
    c.clip()
def make(src,badge=None,lines='doors-hood'):
    o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); small=o[...,:3].copy(); sa=o[...,3]; n=len(o); q=S//n
    P=lambda p:np.round(np.array(p,float)).astype(np.int32); M=np.zeros((S,S),'u1')
    if lines=='all': [cv2.polylines(M,[P(l)],False,255,11) for l in LINES]
    for x0,y0,x1,y1 in((62,445,476,506),(232,417,336,446),(496,606,630,664),(1366,1344,1390,1368),(228,1096,366,1172)): cv2.rectangle(M,(x0,y0),(x1,y1),255,-1)
    for p in([(276,340),(286,290),(452,290),(458,340)],[(258,684),(286,628),(432,628),(466,684)],[(162,832),(362,826),(362,930),(162,932)],[(484,816),(558,822),(558,950),(484,948)]): cv2.fillPoly(M,[P(p)],255)
    m4=M.reshape(n,q,n,q).max((1,3)); fill=small.copy()
    for x0,y0,x1,y1 in((0,215,956,576),(0,576,956,786),(0,786,1536,1176),(0,1176,1536,1536)):
        b=(slice(y0//q,y1//q),slice(x0//q,x1//q)); fill[b]=cv2.inpaint(small[b].copy(),m4[b],3,cv2.INPAINT_TELEA)
    if lines!='all':                                  # no gaps: the paint beside each old line, blended right across it
        G_=np.zeros((S,S),'u1')
        for i,l in enumerate(LINES): cv2.polylines(G_,[P(l)],False,255,42 if i in FRAME else 27)
        cv2.rectangle(G_,(48,430),(492,522),255,-1)      # and what stood round the tail lamps
        g=G_.reshape(n,q,n,q).max((1,3))>0; pt=(sa<128)&(sa>0); ink=m4>0; f=fill.astype('f4')
        for x0,y0,x1,y1 in((0,215,956,576),(0,576,956,786),(0,786,1536,1176),(0,1176,1536,1536)):
            b=(slice(y0//q,y1//q),slice(x0//q,x1//q)); ok=pt[b]&~g[b]&~ink[b]&(small[b].max(-1)>(0 if y0>1170 else 165)); f[b]=CS.heal(f[b],g[b],ok,pt[b]|ink[b],(3.5,9,25))
        fill=np.clip(f,0,255).round().astype('u1')
    up=lambda a,i=cv2.INTER_CUBIC:cv2.resize(a.astype('f4'),(SIDE,SIDE),interpolation=i)
    sharp=up(small); sharp=np.clip(sharp*1.5-cv2.GaussianBlur(sharp,(0,0),2.2)*.5,0,255); soft=cv2.GaussianBlur(up(fill),(0,0),2.6)
    keep=np.zeros((SIDE,SIDE),'f4')
    for x0,y0,x1,y1 in((0,0,1536,192),(955,0,1536,786),(660,826,955,950),(955,950,1165,1176)): keep[int(y0*K):int(y1*K),int(x0*K):int(x1*K)]=1
    keep=keep[...,None]; rgb=soft*(1-keep)+sharp*keep
    paint=cv2.GaussianBlur(up((sa<128).astype('f4')),(0,0),1.6); w=np.clip((paint-.5)/.36+.5,0,1); al=DETAIL-(DETAIL-PAINT)*w
    clear=cv2.GaussianBlur(up((sa==0).astype('f4')),(0,0),1.4)>.5; clear[int(1000*K):int(1176*K),int(880*K):int(952*K)]=False
    for x0,y0,x1,y1 in((62,445,476,506),(232,417,336,446),(496,606,630,664),(276,290,458,340),(258,628,466,684),(1366,1344,1390,1368),(162,826,362,932),(484,816,558,950),(228,1096,366,1172)): al[int(y0*K):int(y1*K),int(x0*K):int(x1*K)]=PAINT
    al[int(1262*K):int(1536*K),int(1255*K):int(1322*K)]=al[int(1262*K):int(1536*K),int(1255*K):int(1322*K)]
    class Layer:
        def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def sheet(kind,fn,where=None):
        L=Layer(); where and zone(L.c,where); fn(L.c); L.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',L.S.get_data()).astype('f4'); w=a[...,3:4]/255; rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
    # panel gaps, and the light on each one's lower edge
    def gaps(c,which,off):
        c.set_line_cap(cairo.LINE_CAP_BUTT); c.set_line_join(cairo.LINE_JOIN_ROUND)
        for d,w,v,a in((off,1.5,250,.42),(0,5.2,30,.15),(0,2.3,30,.90)):
            grey(c,v,a); c.set_line_width(w)
            for i in which:
                l=[(x+(d if abs(LINES[i][0][0]-LINES[i][-1][0])<abs(LINES[i][0][1]-LINES[i][-1][1]) else 0),y+d) for x,y in LINES[i]]
                if i in SPLINES: spline(c,l)
                else: c.move_to(*l[0]); [c.line_to(*p) for p in l[1:]]
                c.stroke()
    of=lambda y0,y1,x1=1536:[i for i,l in enumerate(LINES) if y0<=np.mean([p[1] for p in l])<y1 and max(p[0] for p in l)<=x1]
    if lines=='all': sheet(None,lambda c:gaps(c,of(786,1176),1.5),'hood'); sheet(None,lambda c:gaps(c,of(1176,1536),-1.5),'side'); sheet(None,lambda c:gaps(c,of(215,576),-1.5),'rear'); sheet(None,lambda c:gaps(c,of(576,786),-1.5),'front')
    def subtle(c,which):
        c.set_line_cap(cairo.LINE_CAP_BUTT); c.set_line_join(cairo.LINE_JOIN_ROUND)
        for w,v,a in SUBTLE: grey(c,v,a); c.set_line_width(w); [(spline(c,l) if len(l)>2 and curved else [c.line_to(*q) for q in l],c.stroke()) for l,curved in which]
    if lines=='doors-hood': sheet(None,lambda c:subtle(c,HOOD+DOOR_TOPS),'hood'); sheet(None,lambda c:subtle(c,DOORS),'side')
    path=lambda c,p:(c.new_path(),[c.line_to(*v) for v in p],c.close_path())
    # the vents as pictures, for the car's far models; the near one has them cut
    import detail_cout as G
    def vents(c):
        for _,a0,a1,b0,b1,count,share,_,_ in G.VENTS:
            path(c,(a0,b0,b1,a1)); grey(c,8); c.fill()
    sheet(DETAIL,vents,'hood')
    def bars(c):
        for _,a0,a1,b0,b1,count,share,_,_ in G.VENTS:
            for i in range(count):
                f=(i+1)/(count+1); w=share/(count+1)/2; g=lambda a,b,t:(a[0]+(b[0]-a[0])*t,a[1]+(b[1]-a[1])*t); path(c,(g(a0,a1,f-w),g(b0,b1,f-w),g(b0,b1,f+w),g(a0,a1,f+w))); grey(c,206); c.fill()
    sheet(PAINT,bars,'hood')
    def mesh(c,shape,step=5.2):
        shape(); grey(c,13); c.fill_preserve(); c.save(); c.clip_preserve(); x0,y0,x1,y1=c.path_extents(); c.new_path(); c.set_line_width(1.05); grey(c,56)
        h=y1-y0
        for i in range(int((x1-x0+h)/step)+2):
            x=x0-h+i*step; c.move_to(x,y0); c.line_to(x+h,y1); c.stroke(); c.move_to(x,y1); c.line_to(x+h,y0); c.stroke()
        c.restore(); c.set_line_width(1.6); grey(c,8); c.stroke()
    def grilles(c):
        mesh(c,lambda:path(c,[(263,681),(290,632),(428,632),(461,681)]))
    sheet(DETAIL,grilles,'front')
    def rear(c):
        mesh(c,lambda:path(c,[(456,384),(955,384),(955,410),(520,410)]),4.4); mesh(c,lambda:path(c,[(470,576),(520,549),(955,549),(955,576)]),4.4)
        path(c,[(444,226),(955,226),(955,311),(503,311),(446,281),(393,276)]); grey(c,37); c.fill()
        c.save(); rounded(c,534,231,746,305,36); grey(c,6); c.fill_preserve(); c.set_line_width(2); grey(c,78); c.stroke(); c.restore()
        for k,y in enumerate(range(236,306,13)):
            for x in range(766+(k%2)*22,955,46): rounded(c,x,y,x+35,y+6,3); grey(c,6); c.fill_preserve(); c.set_line_width(.8); grey(c,66); c.stroke()
            for x in(458,494): rounded(c,x+(k%2)*8,y,x+26+(k%2)*8,y+6,3); 
            grey(c,6); c.fill()
    sheet(DETAIL,rear,'rear')
    sheet(PAINT,lambda c:(rounded(c,766,381,860,392,2),grey(c,214),c.fill()),'rear')
    def lens(c,p,col,ribs=0,rows=0,rim=16,hot=.5):
        path(c,p); c.set_line_join(cairo.LINE_JOIN_ROUND); c.set_line_width(4.2); grey(c,rim); c.stroke_preserve(); c.save(); c.clip_preserve(); x0,y0,x1,y1=c.path_extents(); c.new_path()
        g=cairo.LinearGradient(0,y0,0,y1)
        for t,f in((0,.55),(.5,1),(1,1.22)): g.add_color_stop_rgb(t,*[min(1,v*f/255) for v in col])
        c.set_source(g); c.paint()
        for i in range(ribs): c.rectangle(x0+(x1-x0)*i/ribs,y0,(x1-x0)/ribs*.45,y1-y0); c.set_source_rgba(1,1,1,.17); c.fill()
        for i in range(1,rows): c.rectangle(x0,y0+(y1-y0)*i/rows-.5,x1-x0,1); c.set_source_rgba(0,0,0,.30); c.fill()
        X,Y=(x0+x1)/2,y0+(y1-y0)*.56; r=(x1-x0)*.42; c.save(); c.translate(X,Y); c.scale(1,(y1-y0)/(x1-x0)*1.1); g=cairo.RadialGradient(0,0,0,0,0,r); g.add_color_stop_rgba(0,1,.96,.88,hot); g.add_color_stop_rgba(1,1,.8,.6,0); c.set_source(g); c.arc(0,0,r,0,7); c.fill(); c.restore()
        c.rectangle(x0,y0+(y1-y0)*.80,x1-x0,(y1-y0)*.09); c.set_source_rgba(1,1,1,.30); c.fill(); c.restore(); c.new_path()
    box=_box
    rnd=np.random.default_rng(11)
    def glass(c,p,parts,hot,cell=(5.2,4.6)):       # a tail lamp's lens: no frame; dark glass over a mirror, its prisms each their own light
        path(c,p); c.save(); c.clip(); xs=[v[0] for v in p]; ys=[v[1] for v in p]; X0,X1,Y0,Y1=min(xs),max(xs),min(ys),max(ys)
        for y0,y1,col,floor in parts:
            c.save(); c.rectangle(X0,y0,X1-X0,y1-y0); c.clip(); col=np.array(col)/255
            g=cairo.LinearGradient(0,y0,0,y1)
            for t,f in((0,.95),(.45,.62),(1,.30)): g.add_color_stop_rgb(t,*(col*max(f,floor)))        # the chart is upside down: the pocket's shadow is at the big y
            c.set_source(g); c.paint(); cw,ch=cell; nx,ny=int((X1-X0)/cw)+1,int((y1-y0)/ch)+1
            for i in range(nx):
                for j in range(ny):
                    x,y=X0+i*cw,y0+j*ch; d=min(math.hypot((x+cw/2-hx)/(rx),(y+ch/2-hy)/(ry)) for hx,hy,rx,ry in hot); e=max(0,1-d); v=rnd.random()
                    k=.10+.55*e+.30*v**3; w=min(1,(.25*e*e+(.75 if v>.93 else 0)*(.35+e))); q=np.minimum(1,col*1.35)*(1-w)+np.array([1,.97,.93])*w
                    c.move_to(x,y); c.line_to(x+cw,y); c.line_to(x,y+ch); c.close_path(); c.set_source_rgba(*q,k); c.fill()          # each prism's lit half
                    c.move_to(x+cw,y); c.line_to(x+cw,y+ch); c.line_to(x,y+ch); c.close_path(); c.set_source_rgba(*(col*.18),.34*(1-.7*e)); c.fill()   # and its dark one
            c.restore()
        for hx,hy,rx,ry in hot:                    # the bulb's mirror
            c.save(); c.translate(hx,hy); c.scale(rx,ry); g=cairo.RadialGradient(0,0,0,0,0,.62); g.add_color_stop_rgba(0,1,.95,.86,.80); g.add_color_stop_rgba(.35,1,.80,.62,.32); g.add_color_stop_rgba(1,1,.5,.3,0); c.set_source(g); c.arc(0,0,.62,0,7); c.fill(); c.restore()
        g=cairo.LinearGradient(X0,Y0,X0+(X1-X0)*.8,Y1)                                                                  # the sky on the glass
        for t,o in((0,0),(.42,.02),(.43,.17),(.56,.10),(.57,0),(1,0)): g.add_color_stop_rgba(t,1,1,1,o)
        c.set_source(g); c.paint(); c.restore(); c.new_path()
    def tails(c):
        P={n:p for n,p,_ in TAILS}
        glass(c,P['tail lamp, turn'],[(448,504,(236,92,14),.34)],[(104,470,58,30),(166,487,30,16)])
        glass(c,P['tail lamp, red'],[(448,504,(214,14,20),.30)],[(262,467,54,28),(312,488,30,16)])
        glass(c,P['tail lamp, reverse'],[(448,481,(226,228,232),.72),(481,504,(214,14,20),.34)],[(410,464,62,22),(390,493,34,12)],(3.9,3.5))
        glass(c,P['tail reflector'],[(420,444,(210,14,20),.42)],[(290,432,36,13)],(4.2,3.8))
        glass(c,P['rear fog lamp'],[(294,338,(222,14,20),.36)],[(330,314,54,24),(412,322,40,18)])
    sheet(DETAIL,tails,'rear')
    sheet(DETAIL,lambda c:lens(c,[(504,658),(513,613),(613,613),(621,658)],(206,206,186),22,3,hot=.85),'front')
    sheet(DETAIL,lambda c:lens(c,box(1369,1348,1386,1364),(214,96,16),5,3,hot=.3),'side')
    def front(c):                                  # the lamp's glass: x along the car, y across it
        a,b,d,e=LENS; c.rectangle(a-3,b-3,d-a+6,e-b+6); c.clip(); g=cairo.LinearGradient(a,0,d,0)
        for t,v in((0,120),(.3,196),(.7,224),(1,150)): g.add_color_stop_rgb(t,v/255,v/255,(v+4)/255)
        c.set_source(g); c.paint()
        rounded(c,a+13,b+34,d-11,b+92,4); g=cairo.LinearGradient(a,0,d,0); g.add_color_stop_rgb(0,.62,.26,.03); g.add_color_stop_rgb(.55,.95,.50,.09); g.add_color_stop_rgb(1,.66,.30,.05); c.set_source(g); c.fill()
        oval(c,(a+d)/2,b+116,15,15); grey(c,246); c.fill_preserve(); c.set_line_width(1.5); grey(c,150); c.stroke()
        y=b
        while y<e: c.rectangle(a,y,d-a,1.35); grey(c,255,.42); c.fill(); c.rectangle(a,y+1.9,d-a,1.0); grey(c,40,.30); c.fill(); y+=3.7
        c.rectangle(a+1,b+1,d-a-2,e-b-2); c.set_line_width(5); grey(c,26); c.stroke()
    sheet(DETAIL,front); 
    def pops(c):                                   # the pop-up lamps' two rounds
        c.rectangle(668,828,210,122); grey(c,13); c.fill()
        for x,y,r,hot in((727,884,43,1),(821,884,42,0)):
            oval(c,x,y,r,r); g=cairo.LinearGradient(0,y-r,0,y+r); g.add_color_stop_rgb(0,.45,.45,.47); g.add_color_stop_rgb(1,.95,.95,.96); c.set_source(g); c.fill()
            oval(c,x,y,r*.90,r*.90); g=cairo.RadialGradient(x,y,2,x,y,r*.9)
            for t,v in(((0,255),(.35,250),(.75,226),(1,150)) if hot else ((0,232),(.25,120),(.6,176),(1,78))): g.add_color_stop_rgb(t,v/255,v/255,(v*.93 if hot else min(255,v+6))/255)
            c.set_source(g); c.fill_preserve(); c.save(); c.clip(); 
            for i in range(-14,15): c.rectangle(x+i*r*.066,y-r,.9,2*r); grey(c,60,.22); c.fill()
            for i in(-.45,.0,.45): c.rectangle(x-r,y+i*r,2*r,1); grey(c,60,.25); c.fill()
            c.restore(); oval(c,x,y,r*.17,r*.17); grey(c,255); c.fill_preserve(); c.set_line_width(1.2); grey(c,120); c.stroke()
    sheet(DETAIL,pops)
    # the wheel: a polished lip, a deep barrel, a face with five round holes in a star
    cx,cy,R=WHEEL; f=R/132.; cap=sharp[int((OLD_WHEEL[1]-22)*K):int((OLD_WHEEL[1]+22)*K),int((OLD_WHEEL[0]-22)*K):int((OLD_WHEEL[0]+22)*K)].copy()
    def wheel(c):
        c.rectangle(1153,0,383,386); grey(c,12); c.fill(); c.translate(cx,cy)
        for r,v in((R,238),(R-3,205),(R-8,248),(R-11,150),(R-14,96)): oval(c,0,0,r,r); grey(c,v); c.fill()
        g=cairo.RadialGradient(0,0,146,0,0,R-14); [g.add_color_stop_rgb(t,v/255,v/255,(v+5)/255) for t,v in((0,92),(.35,150),(.7,196),(1,170))]; oval(c,0,0,R-15,R-15); c.set_source(g); c.fill()
        oval(c,0,0,147,147); g=cairo.LinearGradient(-90,-120,90,120); g.add_color_stop_rgb(0,.60,.60,.64); g.add_color_stop_rgb(1,.50,.50,.54); c.set_source(g); c.fill_preserve(); c.set_line_width(2.2); grey(c,70); c.stroke()
        for i in range(30):
            t=2*math.pi*i/30; x,y=139*math.cos(t),139*math.sin(t); oval(c,x,y,2.7,2.7); grey(c,214); c.fill(); oval(c,x+.7,y+.9,1.3,1.3); grey(c,84); c.fill()
        H=[(HOLE_R*math.cos(math.radians(90+72*k)),HOLE_R*math.sin(math.radians(90+72*k))) for k in range(5)]
        def star(e):
            c.new_path()
            for k in range(5):
                t=math.radians(90+72*k); u=t+math.radians(36)
                for a,r in((t-.52,124+e),(t-.27,130+e),(t+.27,130+e),(t+.52,124+e),(u,76+e)): c.line_to(r*math.cos(a),r*math.sin(a))
            c.close_path()
        star(3); grey(c,72,.75); c.set_line_join(cairo.LINE_JOIN_ROUND); c.fill(); star(0); g=cairo.LinearGradient(-90,-120,90,120); g.add_color_stop_rgb(0,.86,.86,.90); g.add_color_stop_rgb(1,.68,.68,.72); c.set_source(g); c.fill_preserve(); c.set_line_width(1.2); grey(c,246,.8); c.stroke()
        for x,y in H: oval(c,x,y,HOLE[1]+3,HOLE[1]+3); grey(c,236); c.fill(); oval(c,x,y,HOLE[1]+.6,HOLE[1]+.6); grey(c,96); c.fill(); oval(c,x,y,HOLE[1]-1.5,HOLE[1]-1.5); grey(c,7); c.fill()
        for k in range(5):
            t=math.radians(-90+72*k); x,y=52*math.cos(t),52*math.sin(t); oval(c,x,y,13.5,13.5); grey(c,82); c.fill(); path(c,[(x+10.5*math.cos(math.pi/3*j+t),y+10.5*math.sin(math.pi/3*j+t)) for j in range(6)]); grey(c,216); c.fill_preserve(); c.set_line_width(1.1); grey(c,104); c.stroke(); oval(c,x,y,4.6,4.6); grey(c,64); c.fill()
        oval(c,0,0,33,33); grey(c,222); c.fill(); oval(c,0,0,30.5,30.5); grey(c,40); c.fill()
    sheet(DETAIL,wheel)
    s_=int(58*K); c_=cv2.resize(cap,(s_,s_),interpolation=cv2.INTER_CUBIC); y0,x0=int(cy*K-s_/2),int(cx*K-s_/2); g=np.hypot(*(np.mgrid[:s_,:s_]-s_/2+.5)); w=np.clip(28.5*K-g,0,1)[...,None]; rgb[y0:y0+s_,x0:x0+s_]=c_*w+rgb[y0:y0+s_,x0:x0+s_]*(1-w)
    # what the near model's own parts use
    def extra(c):
        c.rectangle(958,3,184,186); grey(c,14); c.fill()
        x0,y0,x1,y1=WALL; c.rectangle(x0-4,y0-3,x1-x0+8,y1-y0+4); grey(c,27); c.fill()
        for v,g,w in((.10,52,1.2),(.16,12,1.2),(.62,46,1.0),(.88,60,1.6),(.95,12,1.4)): c.rectangle(x0-4,y0+(y1-y0)*v,x1-x0+8,w); grey(c,g); c.fill()
        for i in range(58): c.rectangle(x0+i*3,y0+(y1-y0)*.02,1.1,(y1-y0)*.06); grey(c,9); c.fill()
        for x,w in((x0+38,46),(x0+104,26)): rounded(c,x,y0+(y1-y0)*.30,x+w,y0+(y1-y0)*.50,2); c.set_line_width(1.1); grey(c,58); c.stroke()
        x0,y0,x1,y1=TREAD; c.rectangle(x0-4,y0-2,x1-x0+8,y1-y0+4); grey(c,29); c.fill()
        for i in range(-2,46):
            X=x0+(x1-x0)*i/44
            for a,b,d in((0,.27,5),(.31,.49,-4),(.51,.69,4),(.73,1,-5)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+d,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,8); c.stroke()
        for v in(.29,.5,.71): c.rectangle(x0-4,y0+(y1-y0)*(v-.018),x1-x0+8,(y1-y0)*.036); grey(c,6); c.fill()
        x,y,r=BRAKE; oval(c,x,y,r,r); grey(c,118); c.fill()
        for i in range(16): oval(c,x,y,r*(.44+.54*i/16),r*(.44+.54*i/16)); c.set_line_width(.8); grey(c,152 if i%2 else 100); c.stroke()
        oval(c,x,y,r*.42,r*.42); grey(c,54); c.fill()
        col=dict(dark=(9,9,10),rubber=(22,22,23),chrome=(226,226,230),steel=(120,120,126),soot=(34,32,31),gold=(202,158,60))
        for k,v in col.items(): X,Y=SWATCH[k]; c.rectangle(X-SW/2,Y-SW/2,SW,SW); c.set_source_rgb(*[q/255 for q in v]); c.fill()
    sheet(DETAIL,extra)
    sheet(PAINT,lambda c:[(c.rectangle(SWATCH[k][0]-SW/2,SWATCH[k][1]-SW/2,SW,SW),grey(c,v),c.fill()) for k,v in(('slat',212),('shade',104))])
    if badge:
        b,_,(w,h)=badge; x,y,W,H=EMBLEM_AT; q=min(W/w,H/h)*K; im=cv2.resize(b,None,fx=q,fy=q,interpolation=cv2.INTER_AREA if q<1 else cv2.INTER_CUBIC); X0,Y0=int(round(x*K-im.shape[1]/2)),int(round(y*K-im.shape[0]/2))
        A=(slice(int(951*K),int(1174*K)),slice(int(957*K),int(1163*K))); rgb[A]=20; al[A]=DETAIL; clear[A]=False; t=slice(Y0,Y0+im.shape[0]),slice(X0,X0+im.shape[1]); rgb[t]=im
    x0,y0=int(957*K),int(2*K); clear[y0:int(190*K),x0:int(1144*K)]=False; clear[0:int(387*K),int(1152*K):]=False; al[0:int(387*K),int(1152*K):]=DETAIL
    al[clear]=0; rgb+=np.random.default_rng(7).normal(0,.5,rgb.shape[:2])[...,None]
    return Image.fromarray(np.dstack([np.clip(rgb,0,255),al]).round().astype('u1'),'RGBA')
def tga_of(hd,like):
    """the 512 picture the game itself reads, as a car00.tga like the car's own"""
    n=like[12]|like[13]<<8; f=SIDE//n; s=np.array(hd).astype('f4').reshape(n,f,n,f,4).mean((1,3)); a=s[...,3]; s[...,3]=np.where(a<60,0,np.where(a<186,PAINT,DETAIL)); return _tga(Image.fromarray(s.round().astype('u1'),'RGBA'),like)
