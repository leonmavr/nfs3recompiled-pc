"""corv: its texture drawn again at 2048 x 2048, for tools/detail_corv.py.

Every coordinate is a px of the game's 256 x 256 picture times four (0 to 1024,
y down as an image viewer shows it); the bumpers' and the side's pictures lie
upside down there, so up on the car is down in them, but for the hood's."""
import io, math, numpy as np, cairo, cv2
from PIL import Image
SIDE=2048; K=SIDE/1024
PAINT,DETAIL=117,255                      # alpha: takes the car's colour / keeps its own
EMBLEM_AT=(79,147,140,96)                     # a given badge's own space: centre, most width and height
EMBLEM=(0,668,48,692)                    # the game's own half badge, at the hood's end
BRAKE=(60,406,46); SWATCH={'chrome':(120,372),'dark':(140,372),'rubber':(160,372),'letter':(120,400),'pod':(140,400)}; SW=14
TREAD=(20,945,300,1005)
WHEEL=(897,256); 
LINES=[  # panel gaps: points, width
 [(371,697),(368,712),(361,730),(357,750),(354,775),(351,800),(350,820),(350,850),(353,868),(359,885),(368,899),(376,910),(388,926)],
 [(366,726),(450,727),(560,729),(620,732),(640,738),(656,752),(668,772),(676,792),(683,820),(688,848),(691,880),(692,928),(692.4,943)],
 [(915,795),(953,797),(962,810),(967,840),(971.5,870),(975.5,900),(978.7,930),(980.6,953.5),(981,959)],
 [(42,826),(96,824)],
 [(0,18),(60,19),(140,21),(180,25),(212,28),(222,33),(230,46),(240,72),(250,100),(262,130),(269,150),(268,160),(258,170),(242,182)],
 [(218,30),(260,30),(310,30)],[(0,230),(130,230),(205,226),(250,221),(310,218)],
 [(254,437),(258,470),(262,500),(266,540),(266,570),(262,585),(254,604)],
 [(252,609),(200,610),(185,614),(162,621),(151,630),(146,645),(146,658),(153,667),(180,667),(230,657),(254,650),(262,642),(262,630),(258,616),(252,609)],
 [(310,433),(290,418),(278,408),(270,405),(262,418),(252,432)],[(266,372),(268,388),(270,405)],
 [(0,671),(40,669),(90,665),(145,660)],
 # where two charts meet, a line goes on in the other: found on the mesh, the end of one being the start of the next
 [(270.5,425.5),(262,418)]]
HOOD=[LINES[7]+[(252,609)],[(252,609),(200,610),(185,614),(162,621),(151,630),(146,645),(145,660)],LINES[11]]     # round the lamps' covers by their inner edge
DOORS=[LINES[0],LINES[1],LINES[12]]
SUBTLE=((4.6,40,.07),(1.5,42,.50))        # the doors' and the hood's gaps: width in px, grey, how strong; soft edge, then core
MOVED=[[(962,810),(968,840),(975,862),(984,892),(993,930),(998,955)]]   # where the game has one that did not meet its next: cleaned off too
GHOSTS=[[(230,190),(247,207)]]            # a dark corner of the rear glass's, left on the paint
GAP_WIDE=20                               # px: how much of the paint round an old line is replaced
FUEL=(729,904.5,25,21); HANDLE=(637,897,25,12)
LAMPS=[(407,632,55,29),(538,632,56,29)]
LID=LINES[8]                              # the pop-up lamps' cover
LAMP_FACE=(330,944,537,1018)              # its lamp face's own space: the car's outer side at the right, up at the top
def rounded(c,x0,y0,x1,y1,r):
    c.new_sub_path(); c.arc(x1-r,y0+r,r,-math.pi/2,0); c.arc(x1-r,y1-r,r,0,math.pi/2); c.arc(x0+r,y1-r,r,math.pi/2,math.pi); c.arc(x0+r,y0+r,r,math.pi,1.5*math.pi); c.close_path()
def spline(c,p):
    c.move_to(*p[0])
    for i in range(len(p)-1):
        a=p[max(i-1,0)];b=p[i];d=p[i+1];e=p[min(i+2,len(p)-1)]
        c.curve_to(b[0]+(d[0]-a[0])/6,b[1]+(d[1]-a[1])/6,d[0]-(e[0]-b[0])/6,d[1]-(e[1]-b[1])/6,*d)
def oval(c,cx,cy,rx,ry): c.save();c.translate(cx,cy);c.scale(rx,ry);c.new_sub_path();c.arc(0,0,1,0,2*math.pi);c.restore()
class Layer:                               # a transparent sheet in 1024 px, laid on the picture with one alpha meaning
    def __init__(s): s.S=cairo.ImageSurface(cairo.FORMAT_ARGB32,SIDE,SIDE); s.c=cairo.Context(s.S); s.c.scale(K,K); s.c.set_antialias(cairo.ANTIALIAS_BEST)
    def lay(s,rgb,al,kind):
        s.S.flush(); a=np.ndarray((SIDE,SIDE,4),'u1',s.S.get_data()).astype(np.float32); w=a[...,3:4]/255.
        rgb[:]=a[...,2::-1]+rgb*(1-w)
        if kind is not None: al[:]=kind*w[...,0]+al*(1-w[...,0])
def grey(c,v,a=1): c.set_source_rgba(v/255,v/255,v/255,a)
def heal(f,g,ok,allow,sizes,feather=1.2):
    """the paint beside each old line (g) blended right across it: ok is the clean paint to blend, allow where it may go; one chart at a time"""
    num=den=0; ok=ok.astype('f4')
    for sg,k in zip(sizes,(1,1e-2,1e-4)): num=num+k*cv2.GaussianBlur(f*ok[...,None],(0,0),sg); den=den+k*cv2.GaussianBlur(ok,(0,0),sg)
    w=(np.clip(cv2.GaussianBlur(g.astype('f4'),(0,0),feather)*1.6,0,1)*allow)[...,None]; return f*(1-w)+num/np.maximum(den,1e-9)[...,None]*w
def make(src,badge=None,lines='doors-hood'):
    o=np.array(Image.open(io.BytesIO(src)).convert('RGBA')); small=o[...,:3].copy(); sa=o[...,3]
    # 1. the drawn details off the small picture, their place filled from round them
    M=np.zeros((1024,1024),'u1'); P=lambda p:np.round(np.array(p)).astype(np.int32)
    for l in [*LINES,*MOVED]: cv2.polylines(M,[P(l)],False,255,9)
    cv2.ellipse(M,P(FUEL[:2]).tolist(),(27,23),0,0,360,255,10); cv2.ellipse(M,P(HANDLE[:2]).tolist(),(32,20),0,0,360,255,-1)
    for x,y,a,b in LAMPS: cv2.ellipse(M,P((x,y)).tolist(),(a+10,b+9),0,0,360,255,-1)
    for x0,y0,x1,y1 in((625,624,764,641),(0,670,44,692),(908,836,960,864),(696,668,764,692),(308,290,398,340),(0,756,70,796),(416,292,662,332),(336,244,456,274),(598,500,764,602),(374,428,564,458),(214,268,246,302)): cv2.rectangle(M,(x0,y0),(x1,y1),255,-1)
    cv2.polylines(M,[P([(764,264),(700,264),(684,276),(680,290),(680,345),(690,357),(764,357)])],False,255,14)
    m4=M.reshape(256,4,256,4).max((1,3))
    # each chart is filled from itself only
    fill=small.copy(); 
    for x0,y0,x1,y1 in((0,0,77,173),(77,58,191,103),(77,103,191,173),(0,173,256,256)):
        s=small[y0:y1,x0:x1].copy(); fill[y0:y1,x0:x1]=cv2.inpaint(s,m4[y0:y1,x0:x1],3,cv2.INPAINT_TELEA)
    if lines!='all':                                  # no gaps
        G=np.zeros((1024,1024),'u1')
        for l in [*LINES,*MOVED,*GHOSTS]: cv2.polylines(G,[P(l)],False,255,GAP_WIDE)
        cv2.ellipse(G,P(FUEL[:2]).tolist(),(27,23),0,0,360,255,GAP_WIDE)
        gh=np.zeros((1024,1024),'u1'); [cv2.polylines(gh,[P(l)],False,255,GAP_WIDE) for l in GHOSTS]; gh=gh.reshape(256,4,256,4).max((1,3))
        g=G.reshape(256,4,256,4).max((1,3))>0; pt=(sa<128)&(sa>0); f=fill.astype('f4')
        for x0,y0,x1,y1 in((0,0,77,173),(77,58,191,103),(77,103,191,173),(0,173,256,256)):
            b=(slice(y0,y1),slice(x0,x1)); v=small[b].max(-1); k3=np.ones((3,3),'u1')
            dark=np.full(v.shape,150 if x1==77 else 60); dark[:]=np.where(np.arange(y0,y1)>=217,105,30)[:,None] if y0==173 else dark        # the side's: its arches; up by the windows, their black
            hole=cv2.morphologyEx((v<dark).astype('u1'),cv2.MORPH_OPEN,k3)&(m4[b]==0)&(gh[b]==0)      # arches and glass, not the lines: they neither lend nor take paint
            f[b]=heal(f[b],g[b],pt[b]&~g[b]&(m4[b]==0)&(cv2.dilate(hole,np.ones((5,5),'u1'))==0),(pt[b]|(m4[b]>0))&(hole==0),(2,5,14),1.0)
        fill=np.clip(f,0,255).round().astype('u1')
    big=cv2.resize(fill.astype(np.float32),(SIDE,SIDE),interpolation=cv2.INTER_CUBIC); soft=cv2.GaussianBlur(big,(0,0),5.0)
    keep=np.zeros((SIDE,SIDE),'f4'); 
    for x0,y0,x1,y1 in((308,0,1024,232),(764,0,1024,692)): keep[int(y0*K):int(y1*K),int(x0*K):int(x1*K)]=1
    for (cx,cy,rx,ry) in((167,690,88,169),(815,690,99,191)): cv2.ellipse(keep,(int(cx*K),int(cy*K)),(int((rx+9)*K),int((ry+9)*K)),0,0,360,1,-1)
    keep=cv2.GaussianBlur(keep,(0,0),3)[...,None]; rgb=np.clip(soft*(1-keep)+big*keep,0,255)
    al=cv2.resize(sa.astype(np.float32),(SIDE,SIDE),interpolation=cv2.INTER_NEAREST); body=np.zeros((SIDE,SIDE),bool)
    body[int(232*K):,:int(764*K)]=1; body[:int(692*K),:int(308*K)]=1; body[int(692*K):]=1; al[body]=PAINT
    al[int(785*K):int(830*K),int(780*K):int(820*K)]=DETAIL     # the windows' black
    # the bumpers' charts end at the car's middle: their last column goes on past it, so nothing bleeds in there
    e=int(757*K); y0,y1=int(233*K),int(691*K); rgb[y0:y1,e:int(767*K)]=rgb[y0:y1,e-4:e].mean(1,keepdims=True); al[y0:y1,e:int(767*K)]=PAINT
    e=int(9*K); rgb[int(196*K):int(345*K),:e]=rgb[int(196*K):int(345*K),e:e+4].mean(1,keepdims=True)
    rng=np.random.default_rng(7)
    def sheet(kind,fn): L=Layer(); fn(L.c); L.lay(rgb,al,kind)
    # 2. panel gaps, a light edge below each
    def gaps(c):
        c.set_line_cap(cairo.LINE_CAP_ROUND); c.set_line_join(cairo.LINE_JOIN_ROUND)
        c.rectangle(0,0,767,692); c.rectangle(0,692,1024,332); c.clip()
        for off,w,v,a in((-1.7,1.6,235,.40),(0,5,40,.16),(0,2.1,30,.92)):
            grey(c,v,a); c.set_line_width(w)
            for l in LINES: spline(c,[(x+off*.5,y+off) for x,y in l]); c.stroke()
            oval(c,FUEL[0]+off*.5,FUEL[1]+off,FUEL[2]-1,FUEL[3]-1); c.stroke()
            c.save(); rounded(c,684+off*.5,268+off,850,355+off,17); c.stroke(); c.restore()
    def subtle(c):
        c.set_line_cap(cairo.LINE_CAP_BUTT); c.set_line_join(cairo.LINE_JOIN_ROUND); c.rectangle(0,0,767,692); c.rectangle(0,692,1024,332); c.clip()
        for w,v,a in SUBTLE: grey(c,v,a); c.set_line_width(w); [(spline(c,l),c.stroke()) for l in [*HOOD,*DOORS]]
    if lines=='all': sheet(None,gaps)
    elif lines=='doors-hood': sheet(None,subtle)
    # 3. the side's rub strip and the bumper's crease
    def strip(c):
        p=[(294,794),(420,799),(560,808),(676,819)]; q=[(676,826),(560,816),(420,807),(294,802)]
        g=cairo.LinearGradient(0,794,0,826); 
        for d,v,a in((-3.0,40,.35),(0,214,1),(4.2,120,.9)):
            c.new_path(); spline(c,[(x,y+d) for x,y in p]); 
            for x,y in [(x,y+(d if d<0 else 0)) for x,y in q]: c.line_to(x,y)
            c.close_path(); grey(c,v,a); c.fill()
    sheet(PAINT,strip)
    # 4. black plastic: slots, ducts, rear vents
    def slots(c):
        for pts in([(420,328),(429,302),(520,297),(641,295),(654,303),(641,317),(530,326)],[(341,271),(351,254),(372,248),(449,248),(453,264),(400,269)]):
            c.new_path(); [c.line_to(*p) for p in pts]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); grey(c,20); c.fill_preserve(); c.set_line_width(2.2); grey(c,34); c.stroke()
        c.set_line_width(1.1); grey(c,52)
        for y in(253,258,263): c.move_to(352,y+2); c.line_to(448,y-1); c.stroke()
        for y in(303,309,315,321): c.move_to(508,y); c.line_to(636,y-4); c.stroke()
        for x0,x1,y,h in((380,543,431,9),(386,559,446,10)):
            c.new_path(); c.move_to(x0+3,y); c.line_to(x1-16,y); c.curve_to(x1-6,y,x1-2,y+h*.6,x1,y+h); c.line_to(x0+4,y+h); c.curve_to(x0,y+h,x0-1,y,x0+3,y); grey(c,14); c.fill()
            c.set_line_width(1.2); grey(c,150,.55); c.move_to(x0+3,y+h+1); c.line_to(x1-2,y+h+1); c.stroke()
    sheet(DETAIL,slots)
    def glass(c,shape,base,hi,black=2.6,rim=18):
        """a lens: a black surround, a body lit from above, a soft highlight"""
        shape(); grey(c,rim); c.set_line_width(black*2); c.stroke_preserve(); c.save(); c.clip_preserve(); x0,y0,x1,y1=c.path_extents(); c.new_path()
        g=cairo.LinearGradient(0,y0,0,y1); g.add_color_stop_rgb(0,*[v*.62/255 for v in base]); g.add_color_stop_rgb(.55,*[v/255 for v in base]); g.add_color_stop_rgb(1,*[min(1,v*1.18/255) for v in base]); c.set_source(g); c.paint()
        return x0,y0,x1,y1
    # 5. the tail lamps: black well, lens, fluted ring, prism disc
    def tails(c):
        for cx,cy,rx,ry in LAMPS:
            oval(c,cx,cy,rx+2.5,ry+2.2); grey(c,14); c.fill()
            oval(c,cx,cy,rx+1.2,ry+1); c.set_line_width(1.1); grey(c,64,.8); c.stroke()
            a,b=rx-5,ry-3.6
            c.save(); c.translate(cx,cy); c.scale(a,b); c.arc(0,0,1,0,2*math.pi); c.clip()
            g=cairo.RadialGradient(0,.12,0,0,0,1); g.add_color_stop_rgb(0,.76,.055,.06); g.add_color_stop_rgb(.55,.66,.03,.04); g.add_color_stop_rgb(.9,.47,.012,.025); g.add_color_stop_rgb(1,.24,.0,.01); c.set_source(g); c.paint()
            for i in range(72):                       # flutes of the outer ring
                t=2*math.pi*i/72; c.move_to(.67*math.cos(t),.67*math.sin(t)); c.line_to(.95*math.cos(t),.95*math.sin(t)); c.set_line_width(.018); c.set_source_rgba(.25,0,0,.55) if i%2 else c.set_source_rgba(1,.25,.2,.22); c.stroke()
            c.save(); c.arc(0,0,.62,0,2*math.pi); c.clip()   # the prisms
            n=13
            for i in range(-n,n+1):
                for j in range(-n,n+1):
                    x,y=i*.62/n,j*.62/n; c.rectangle(x,y,.62/n*.52,.62/n*.52); c.set_source_rgba(1,.30,.26,.26); c.fill(); c.rectangle(x+.62/n*.52,y+.62/n*.52,.62/n*.48,.62/n*.48); c.set_source_rgba(.2,0,0,.34); c.fill()
            c.restore()
            c.arc(0,0,.645,0,2*math.pi); c.set_line_width(.035); c.set_source_rgba(.20,0,.01,.85); c.stroke()
            c.arc(0,0,.675,0,2*math.pi); c.set_line_width(.018); c.set_source_rgba(1,.4,.36,.5); c.stroke()
            g=cairo.RadialGradient(-.28,.5,0,-.28,.5,.6); g.add_color_stop_rgba(0,1,.85,.82,.38); g.add_color_stop_rgba(1,1,.6,.6,0); c.set_source(g); c.paint()
            c.restore()
    sheet(DETAIL,tails)
    # 6. small lamps
    def lamps(c):
        def amber(shape,x0,x1,n):
            a,b,d,e=glass(c,shape,(226,150,20),1)
            for i in range(n):
                x=x0+(x1-x0)*i/n; c.rectangle(x,b,(x1-x0)/n*.45,e-b); c.set_source_rgba(1,.84,.38,.38); c.fill()
            for k in range(1,4): c.rectangle(a,b+(e-b)*k/4-.5,d-a,1.1); c.set_source_rgba(.42,.22,0,.55); c.fill()
            c.rectangle(a,b+(e-b)*.70,d-a,(e-b)*.12); c.set_source_rgba(1,.96,.75,.45); c.fill(); c.restore(); c.new_path()
        def sh1(): 
            c.new_path(); c.move_to(296,300); c.line_to(382,300); c.curve_to(392,301,391,310,389,317); c.curve_to(386,328,378,331,366,332); c.line_to(296,335); c.close_path()
        amber(sh1,300,392,30)
        amber(lambda:(c.new_path(),rounded(c,-20,766,60,788,7)),0,60,20)
        def red(shape,n):
            a,b,d,e=glass(c,shape,(205,24,18),1,2.0)
            for i in range(n): c.rectangle(a+(d-a)*i/n,b,(d-a)/n*.45,e-b); c.set_source_rgba(1,.42,.34,.33); c.fill()
            c.rectangle(a,b+(e-b)*.66,d-a,(e-b)*.14); c.set_source_rgba(1,.85,.8,.4); c.fill(); c.restore(); c.new_path()
        red(lambda:(c.new_path(),oval(c,933,850,19,7.5)),16); red(lambda:(c.new_path(),rounded(c,706,676,840,685,4)),50)
        # fog lamp
        glass(c,lambda:(c.new_path(),rounded(c,475,303,502,323,4)),(196,204,214),1,2.4)
        for i in range(9): c.rectangle(475+i*3,300,1.3,26); c.set_source_rgba(1,1,1,.45); c.fill()
        g=cairo.RadialGradient(488,315,0,488,315,10); g.add_color_stop_rgba(0,1,1,1,.95); g.add_color_stop_rgba(1,1,1,1,0); c.set_source(g); c.paint(); c.restore(); c.new_path()
        c.rectangle(300,232,464.5,460); c.clip()
        # plate recess: frame, reversing lamp, plate
        rounded(c,606,507,860,597,12); grey(c,20); c.fill_preserve(); c.set_line_width(2); grey(c,58); c.stroke()
        glass(c,lambda:(c.new_path(),rounded(c,617,515,666,581,6)),(170,158,142),1,2.2)
        for i in range(17): c.rectangle(617+i*3,512,1.35,72); c.set_source_rgba(1,.98,.92,.30); c.fill()
        g=cairo.RadialGradient(640,549,2,640,549,24); g.add_color_stop_rgba(0,1,1,.95,.95); g.add_color_stop_rgba(.45,1,.95,.82,.6); g.add_color_stop_rgba(1,1,.9,.7,0); c.set_source(g); c.paint(); c.restore(); c.new_path()
        rounded(c,680,519,860,580,5); g=cairo.LinearGradient(0,519,0,580); g.add_color_stop_rgb(0,.23,.22,.30); g.add_color_stop_rgb(1,.31,.29,.39); c.set_source(g); c.fill_preserve(); c.set_line_width(2.4); grey(c,96); c.stroke()
        rounded(c,685,524,860,575,3); c.set_line_width(1); grey(c,130,.5); c.stroke()
        for y in(526,573): oval(c,717,y,3,3); grey(c,176); c.fill(); oval(c,717,y,1.3,1.3); grey(c,60); c.fill()
    sheet(DETAIL,lamps)
    # 7. door handle: bowl, paddle, lock
    def handle(c):
        x,y,rx,ry=HANDLE; oval(c,x,y,rx,ry); g=cairo.LinearGradient(0,y-ry,0,y+ry); 
        for t_,v in((0,120),(.5,70),(1,38)): g.add_color_stop_rgb(t_,v/255,v/255,v/255)
        c.set_source(g); c.fill_preserve(); c.set_line_width(1.6); grey(c,28); c.stroke()
        c.new_path(); rounded(c,x-18,y-7.5,x+9,y+2.5,4.5); g=cairo.LinearGradient(0,y-8,0,y+3); g.add_color_stop_rgb(0,.60,.60,.60); g.add_color_stop_rgb(1,.86,.86,.86); c.set_source(g); c.fill_preserve(); c.set_line_width(.9); grey(c,40); c.stroke()
        oval(c,x+16,y,3.6,3.6); grey(c,205); c.fill(); c.rectangle(x+15.4,y-2.2,1.2,4.4); grey(c,30); c.fill()
    sheet(PAINT,handle)
    # 8. the wheel
    def wheel(c):
        c.translate(*WHEEL); oval(c,0,0,127,127); grey(c,17); c.fill()
        for r,w,v in((100,5.0,150),(97.5,2.2,214),(101.6,1.2,232),(93.4,3.4,92),(90,2.4,60)): c.arc(0,0,r,0,2*math.pi); c.set_line_width(w); grey(c,v); c.stroke()
        c.arc(0,0,92.5,0,2*math.pi); g=cairo.RadialGradient(0,0,20,0,0,93)
        for t_,v in((0,176),(.45,196),(.8,205),(1,168)): g.add_color_stop_rgb(t_,v/255,v/255,(v-3)/255)
        c.set_source(g); c.fill()
        for k in range(5):
            c.save(); c.rotate(math.radians(180+72*k))         # a spoke along +x: a lit ridge, shaded flanks
            for w,v,a in((19,150,.35),(13,222,.40),(7,244,.45)):
                c.move_to(32,-w*.42); c.line_to(88,-w*.62); c.line_to(88,w*.62); c.line_to(32,w*.42); c.close_path(); grey(c,v,a); c.fill()
            for s_ in(-1,1): c.move_to(38,s_*8.3); c.line_to(87,s_*12.2); c.set_line_width(1.1); grey(c,112,.8); c.stroke()
            rounded(c,76,-6.8,88.5,6.8,3); grey(c,118,.55); c.fill(); c.restore()
        O=[(355,-27),(362,-13),(362,0),(362,13),(355,27),(290,26.5),(235,22),(200,13),(184,0),(200,-13),(235,-22),(290,-26.5)]
        for k in range(5):
            p=[(r/4*math.cos(math.radians(a+72*k)),-r/4*math.sin(math.radians(a+72*k))) for r,a in O]
            c.new_path(); [c.line_to(*q) for q in p]; c.close_path(); c.set_line_join(cairo.LINE_JOIN_ROUND); grey(c,20); c.fill_preserve(); c.set_line_width(1.4); grey(c,235,.75); c.stroke()
        # hub well, nuts, cap
        c.new_path()
        for k in range(5):
            for d in(-9,9): t=math.radians(36+72*k+d); c.line_to(36.5*math.cos(t),-36.5*math.sin(t))
        c.close_path(); g=cairo.RadialGradient(0,0,6,0,0,37); g.add_color_stop_rgb(0,.30,.30,.31); g.add_color_stop_rgb(1,.50,.50,.50); c.set_source(g); c.fill_preserve(); c.set_line_width(1.5); grey(c,235); c.stroke()
        for k in range(5):
            t=math.radians(36+72*k); x,y=24*math.cos(t),-24*math.sin(t); oval(c,x,y,7.6,7.6); grey(c,34); c.fill()
            c.new_path(); [c.line_to(x+5.6*math.cos(math.pi/3*j+t),y+5.6*math.sin(math.pi/3*j+t)) for j in range(6)]; c.close_path(); grey(c,196); c.fill_preserve(); c.set_line_width(.8); grey(c,90); c.stroke(); oval(c,x,y,2.7,2.7); grey(c,58); c.fill()
        oval(c,0,0,14.2,14.2); grey(c,40); c.fill(); oval(c,0,0,12.6,12.6); g=cairo.LinearGradient(-9,-12,9,12); g.add_color_stop_rgb(0,.93,.93,.94); g.add_color_stop_rgb(1,.58,.58,.60); c.set_source(g); c.fill()
        oval(c,0,0,9.6,9.6); c.set_line_width(1); grey(c,96); c.stroke()
    sheet(DETAIL,wheel)
    # 9. free space: brake disc, swatches, tread, and the four painted tips' own colours for the far models
    def extra(c):
        x,y,r=BRAKE; oval(c,x,y,r,r); grey(c,120); c.fill()
        for i in range(24): c.arc(x,y,r*(.42+.57*i/24),0,2*math.pi); c.set_line_width(1); grey(c,150 if i%2 else 104); c.stroke()
        oval(c,x,y,r*.44,r*.44); grey(c,62); c.fill()
        for i in range(30): t=2*math.pi*i/30; q=r*(.55+.38*(i%3)/2); oval(c,x+q*math.cos(t),y+q*math.sin(t),1.3,1.3); grey(c,40); c.fill()
        for n,v in(('chrome',206),('dark',9),('rubber',21)): X,Y=SWATCH[n]; c.rectangle(X-SW/2,Y-SW/2,SW,SW); grey(c,v); c.fill()
        x0,y0,x1,y1=TREAD; c.rectangle(x0,y0,x1-x0,y1-y0); grey(c,26); c.fill()
        for i in range(56):
            X=x0+(x1-x0)*i/56
            for a,b,s_ in((0,.24,4),(.30,.48,-3),(.52,.70,3),(.76,1,-4)): c.move_to(X,y0+(y1-y0)*a); c.line_to(X+s_,y0+(y1-y0)*b); c.set_line_width(1.2); grey(c,7); c.stroke()
        for f in(.27,.5,.73): c.rectangle(x0,y0+(y1-y0)*(f-.022),x1-x0,(y1-y0)*.044); grey(c,5); c.fill()
    sheet(DETAIL,extra)
    x0,y0,x1,y1=LAMP_FACE; W,H=x1-x0,y1-y0
    def pod(c): c.rectangle(x0-3,y0-3,W+6,H+6); g=cairo.LinearGradient(0,y0,0,y1); g.add_color_stop_rgb(0,.66,.66,.66); g.add_color_stop_rgb(1,.44,.44,.44); c.set_source(g); c.fill()
    sheet(PAINT,pod)
    def face(c):
        a,b,w,h=x0+W*.10,y0+H*.17,W*.80,H*.62
        rounded(c,a-3,b-3,a+w+3,b+h+3,11); grey(c,16); c.fill(); rounded(c,a,b,a+w,b+h,9); c.clip()
        g=cairo.LinearGradient(0,b,0,b+h); 
        for t_,v in((0,70),(.35,120),(1,54)): g.add_color_stop_rgb(t_,v/255,v/255,(v+6)/255)
        c.set_source(g); c.paint()
        for k,f in((0,.29),(1,.72)):                                       # two reflectors, each a bowl round its bulb
            X,Y,R=a+w*f,b+h*.5,h*.47
            oval(c,X,Y,R*1.42,R); g=cairo.RadialGradient(X,Y-R*.1,R*.12,X,Y,R*1.42)
            for t_,v in((0,255),(.22,236),(.5,176),(.8,222),(1,96)): g.add_color_stop_rgb(t_,v/255,v/255,min(1,(v+5)/255))
            c.set_source(g); c.fill_preserve(); c.set_line_width(1.2); grey(c,40); c.stroke()
            for q in range(-9,10): c.move_to(X+q*R*.15,Y-R*math.sqrt(max(0,1-(q*.15/1.42)**2))); c.line_to(X+q*R*.15,Y+R*math.sqrt(max(0,1-(q*.15/1.42)**2))); c.set_line_width(.5); grey(c,70,.35); c.stroke()
            oval(c,X,Y,R*.30,R*.30); grey(c,252); c.fill_preserve(); c.set_line_width(1); grey(c,120); c.stroke()
        g=cairo.LinearGradient(0,b,0,b+h*.4); g.add_color_stop_rgba(0,1,1,1,.42); g.add_color_stop_rgba(1,1,1,1,0); c.set_source(g); c.paint()
    sheet(DETAIL,face)
    X,Y=SWATCH['pod']; sheet(PAINT,lambda c:(c.rectangle(X-SW/2,Y-SW/2,SW,SW),grey(c,128),c.fill()))
    X,Y=SWATCH['letter']; sheet(PAINT,lambda c:(c.rectangle(X-SW/2,Y-SW/2,SW,SW),grey(c,58),c.fill()))
    # 10. the badge
    if not badge:                                # the game's own badge, where it was, its few texels made smooth
        x0,y0,x1,y1=EMBLEM; t=(slice(y0//4,y1//4),slice(x0//4,x1//4)); a=slice(int(y0*K),int(y1*K)),slice(int(x0*K),int(x1*K)); size=(int((x1-x0)*K),int((y1-y0)*K))
        up=lambda q:cv2.resize(q.astype('f4'),size,interpolation=cv2.INTER_CUBIC)
        own=(sa[t]>=200).astype('f4'); w=np.clip((cv2.GaussianBlur(up(own),(0,0),2.2)-.36)/.20,0,1)
        col=cv2.inpaint(small[t].copy(),(own==0).astype('u1'),2,cv2.INPAINT_TELEA)     # the paint's grey kept out of its edge
        rgb[a]=np.clip(up(col),0,255)*w[...,None]+rgb[a]*(1-w[...,None]); al[a]=DETAIL*w+al[a]*(1-w)
    if badge:
        b,_,(w,h)=badge; x,y,W,H=EMBLEM_AT; q=min(W/w,H/h)*K; big=cv2.resize(b,None,fx=q,fy=q,interpolation=cv2.INTER_AREA if q<1 else cv2.INTER_CUBIC)
        X0,Y0=int(round(x*K-big.shape[1]/2)),int(round(y*K-big.shape[0]/2)); t=slice(Y0,Y0+big.shape[0]),slice(X0,X0+big.shape[1]); rgb[t]=big; al[t]=DETAIL
    rgb=np.clip(rgb+rng.normal(0,.6,rgb.shape[:2])[...,None],0,255)
    return Image.fromarray(np.dstack([rgb,al]).round().astype('u1'),'RGBA')
EMBLEM_WHITE=243; EMBLEM_SPECK=14; EMBLEM_GAP=13; EMBLEM_IN=2.0; EMBLEM_FINE=2.6     # darker than this is the badge; px: specks, gaps in its bright edge closed over, the outline brought in, and kept to
def emblem_of(path):
    """a badge's picture: its colours run out past its edge, its outline, its size -- all in its own px, cut to it"""
    from shapely.geometry import Polygon
    a=np.array(Image.open(path).convert('RGBA')); rgb=a[...,:3].copy()
    if a[...,3].min()<128: solid=(a[...,3]>=128).astype('u1')
    else:
        ink=(cv2.medianBlur(rgb,3).min(2)<EMBLEM_WHITE).astype('u1')|(rgb.min(2)<EMBLEM_WHITE-16).astype('u1')
        n,lab,st,_=cv2.connectedComponentsWithStats(ink); ink=(st[lab,4]>=EMBLEM_SPECK).astype('u1')*(lab>0)        # JPEG's noise round it left out
        shut=cv2.morphologyEx(cv2.copyMakeBorder(ink.astype('u1'),20,20,20,20,cv2.BORDER_CONSTANT),cv2.MORPH_CLOSE,cv2.getStructuringElement(cv2.MORPH_ELLIPSE,(EMBLEM_GAP,EMBLEM_GAP)))
        n,lab=cv2.connectedComponents(1-shut,connectivity=4); solid=(lab!=lab[0,0])[20:-20,20:-20].astype('u1')     # white closed in by its edge is the badge's
    solid=cv2.morphologyEx(solid,cv2.MORPH_OPEN,np.ones((3,3),'u1')); n,lab,st,_=cv2.connectedComponentsWithStats(solid); solid=(lab==1+st[1:,4].argmax()).astype('u1')
    c=max(cv2.findContours(solid,cv2.RETR_EXTERNAL,cv2.CHAIN_APPROX_NONE)[0],key=cv2.contourArea)[:,0]+.5
    g=Polygon(c).buffer(0).buffer(-EMBLEM_IN,join_style=2).simplify(EMBLEM_FINE); g=max(getattr(g,'geoms',[g]),key=lambda p:p.area)
    x0,y0,x1,y1=[int(v) for v in g.bounds]; x0,y0=max(x0-4,0),max(y0-4,0); x1,y1=min(x1+5,a.shape[1]),min(y1+5,a.shape[0])
    inner=cv2.erode(solid,np.ones((3,3),'u1')); rgb=cv2.inpaint(rgb,1-inner,4,cv2.INPAINT_TELEA)[y0:y1,x0:x1]
    import shapely
    return rgb.astype('f4'),shapely.transform(g,lambda q:q-[x0,y0]),(x1-x0,y1-y0)
def small_of(hd):
    """the 256 picture the game itself reads, from the big one"""
    a=np.array(hd).astype(np.float32); f=SIDE//256; s=a.reshape(256,f,256,f,4).mean((1,3)); al=s[...,3]; s[...,3]=np.where(al<60,0,np.where(al<186,PAINT,DETAIL)); return Image.fromarray(s.round().astype('u1'),'RGBA')
def tga_of(picture,like):
    """a 256 picture as the bytes of a car00.tga, header and tail those of `like`"""
    at=18+like[0]; rows=np.array(picture)[...,[2,1,0,3]]; rows=rows if like[17]&0x20 else rows[::-1]
    return like[:at]+rows.tobytes()+like[at+rows.size:]
