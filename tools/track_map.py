#!/usr/bin/env python3
"""A coloured map of a track seen from above: land, road, water, houses, trees, node numbers.  Made from the
installed track's own files and pictures; it changes nothing in the game.

    python3 tools/track_map.py trk015 [picture.png] [--margin 350] [--width 2200] [--every 50]

--margin: the metres of land shown round the road.  --width: the picture's, in pixels.  --every: node numbers.
Without a picture named it goes to build/maps/<track>_map.png.  tools/track_map.cpp does the drawing; it is compiled when needed.
`just track-map trk015` (.justfile) runs this."""
import argparse,os,re,struct,subprocess,sys,tempfile
from pathlib import Path
import numpy as np
from PIL import Image,ImageDraw,ImageFont
from scipy import ndimage as nd
from scipy.spatial import cKDTree
ME=Path(__file__).resolve().parent; R=ME.parent; OUT=R/'build/maps'; OUT.mkdir(parents=True,exist_ok=True); sys.path.insert(0,str(R/'tools'))
import port_track,map_buildings as mb,place_objects as po
ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter)
ap.add_argument('track'); ap.add_argument('picture',nargs='?'); ap.add_argument('--margin',type=float,default=350); ap.add_argument('--width',type=int,default=2200); ap.add_argument('--every',type=int,default=50)
A=ap.parse_args(); TR=R/'gamedata/tracks'/A.track; O=R/'build/assets/objects'
frd=next(TR.glob('tr??.frd'),None)
if not frd: sys.exit(f'no track in {TR} (`just tracks` lists them)')
road=mb.road_of(frd.with_suffix('.col')); n=len(road)
ini=TR/'track.ini'; m=re.search(r'(?m)^name *= *(.+)',ini.read_text()) if ini.exists() else None; name=m[1].strip() if m else A.track
X0,Z0=road[:,[0,2]].min(0)-A.margin; X1,Z1=road[:,[0,2]].max(0)+A.margin
S=2*A.width/(X1-X0); W,H=2*A.width,int((Z1-Z0)*S/2)*2       # drawn at twice the size, halved at the end
SUN=np.array([-.55,.68,.48]); SUN/=np.linalg.norm(SUN)
tree=cKDTree(road[:,[0,2]])
texs=[];texid={};out=[]
def tex(key,im):
    if key not in texid:
        im=im().convert('RGBA'); texid[key]=len(texs); texs.append(im.resize((min(im.width,512),min(im.height,512)),Image.BOX))
    return texid[key]
dt=np.dtype([('p','<f4',(3,5)),('c','<f4',3),('t','<i4'),('k','<i4')])
def add(P,uv,t,k,land):
    q=P.mean(1); keep=(q[:,0]>X0-60)&(q[:,0]<X1+60)&(q[:,2]>Z0-60)&(q[:,2]<Z1+60); P,uv=P[keep],uv[keep]
    if not len(P): return
    N=np.cross(P[:,1]-P[:,0],P[:,2]-P[:,0]); N/=np.linalg.norm(N,axis=1)[:,None]+1e-9; N*=np.where(N[:,1:2]<0,-1,1)
    l=np.clip(N@SUN,0,1); l=.36+.86*l if land else .62+.62*l
    a=np.zeros(len(P),dt); a['p'][:,:,:3]=P; a['p'][:,:,3:]=uv; a['c']=l[:,None]; a['t']=t if np.isscalar(t) else t[keep]; a['k']=k; out.append(a)
# the .frd: the ground, the road and the game's own objects, with the track's pictures (classes: 1 land and road, 2 things, 3 trees)
t=port_track.read_nfs3(frd.read_bytes()); pics=[struct.unpack_from('<H',r,45)[0] for r in t['lights']]
qfs=po.decode_qfs_textures(frd.with_name(frd.stem+'0.qfs'))
def quads(points,data,k):
    r=np.frombuffer(data,np.uint8).reshape(-1,14); q=r[:,:8].copy().view('<u2').astype(int); ti=r[:,8:10].copy().view('<u2').ravel()&2047
    ok=(q.max(1)<len(points))&(ti<len(pics)); q,ti=q[ok],ti[ok]; pn=np.array([pics[i] if pics[i] in qfs else -1 for i in ti],int)
    for p in np.unique(pn):
        if p<0: continue
        s=pn==p; T=tex(int(p),lambda: Image.fromarray(np.asarray(qfs[p],np.uint8)))
        for tri,uv in(((0,1,2),((0,0),(1,0),(1,1))),((0,2,3),((0,0),(1,1),(0,1)))):
            add(points[q[s][:,tri]].astype(float),np.tile(np.asarray(uv,float),(s.sum(),1,1)),T,k,k==1)
for b in t['blocks']:
    v=np.frombuffer(b['vertex_data'],'<f4').reshape(-1,3)
    if b['chunks'][4]: quads(v,b['chunks'][4]['data'],1)
    if b['chunks'][5]: quads(v,b['chunks'][5]['data'],2)
    for ch in b['polyobj_chunks']:
        for _,data in ch['objects'] if ch else ():
            if data: quads(v,data,2)
    for objs in b['object_chunks'] or []:
        for o in objs or []:
            if o.get('cross_type')==4 and len(o.get('head',b''))>=12: quads(np.frombuffer(o['vertex_data'],'<f4').reshape(-1,3)+struct.unpack_from('<3f',o['head']),o['poly_data'],2)
# props.txt: the models
cache={}
def model(q):
    if q not in cache:
        d=(O/(q+'.nfm')).read_bytes(); h=struct.unpack_from('<4I3f',d,4); p=[d[32+48*k:80+48*k].split(b'\0')[0].decode() for k in(0,1)]
        v=np.frombuffer(d,'<f4',h[1]*6,128).reshape(-1,6)
        if h[3]: v=v.copy(); v[:,:3]=np.frombuffer(d,'<f4',h[1]*3,128+h[1]*24+h[2]*13).reshape(-1,3)
        cache[q]=(h[0],p,v,np.frombuffer(d,'<u4',h[2]*3,128+h[1]*24).reshape(-1,3))
    return cache[q]
PLANT='pine oak aleppo young palm fan sage bush agave saguaro prickly organ yucca pino tree fern'.split()
props=TR/'props.txt'; missing=set()
for l in props.read_text().splitlines() if props.exists() else ():
    f=l.split()
    if not f or f[0] not in('object','break','clock'): continue
    x,y,z,yaw,sc=map(float,f[2:7]); folder=(O/f[1]).parent; base=f[1].split('/')[-1]
    try: kind,pic,v,T=model(f[1])
    except OSError: missing.add(f[1]); continue
    if kind in(2,3): continue
    c,s=np.cos(np.radians(yaw)),np.sin(np.radians(yaw)); V=v[:,:3]*sc
    P=np.stack([V[:,0]*c-V[:,2]*s+x,V[:,1]+y,V[:,0]*s+V[:,2]*c+z],1)[T].astype(float)
    if kind==1:      # land: its second picture where it is flat, its first where it is steep; laid over the world every 8 m
        N=np.cross(P[:,1]-P[:,0],P[:,2]-P[:,0]); up=np.abs(N[:,1])/(np.linalg.norm(N,axis=1)+1e-9)
        i=[tex(folder/q,lambda q=q: Image.open(folder/q)) for q in pic if q]
        add(P,P[:,:,[0,2]]/8,np.where(up>.76,i[-1],i[0]),1,True)
    else: add(P,v[:,3:5][T],tex(folder/pic[0],lambda: Image.open(folder/pic[0])),3 if any(base.startswith(q) for q in PLANT) else 2,False)
if missing: print('models not found:',', '.join(sorted(missing)))
a=np.concatenate(out); exe=OUT/'raster'; src=ME/'track_map.cpp'
if not exe.exists() or exe.stat().st_mtime<src.stat().st_mtime: subprocess.run(['g++','-O3','-march=native','-w',src,'-o',exe],check=True)
with tempfile.TemporaryDirectory() as tmp:
    a.tofile(tmp+'/tri.bin')
    with open(tmp+'/tex.bin','wb') as f:
        f.write(struct.pack('<i',len(texs)))
        for im in texs: f.write(struct.pack('<2i',*im.size)+im.tobytes())
    subprocess.run([exe,*map(str,(W,H,X0,Z1,S))],cwd=tmp,check=True)
    Z=np.fromfile(tmp+'/z.bin','<f4').reshape(H,W); C=np.fromfile(tmp+'/c.bin','u1').reshape(H,W,4)
k=C[...,3]; rgb=C[...,:3].astype(np.float32); empty=Z<-1e8
# water: ground.txt's lakes (level, then their shore) and sea
wet=np.zeros((H,W),bool); g=TR/'ground.txt'
for l in g.read_text().splitlines() if g.exists() else ():
    f=l.split()
    if f[:1] in(['lake'],['stream'],['shallows']):
        p=np.array(f[2:],float).reshape(-1,2); im=Image.new('1',(W,H)); ImageDraw.Draw(im).polygon([((x-X0)*S,(Z1-z)*S) for x,z in p],fill=1); wet|=np.array(im)&(Z<float(f[1])+.05)
    if f[:1]==['sea']: wet|=Z<float(f[1])+.05
top=np.where(empty,np.nanmin(np.where(empty,np.inf,Z)),Z)
sh=np.zeros((H,W),bool); dx,dz,up=-.55,.48,.68; q0=np.hypot(dx,dz)
for i in range(1,130):
    ox,oy=int(round(dx/q0*i)),int(round(-dz/q0*i)); q=np.full((H,W),-1e9,np.float32)
    q[max(0,-oy):H-max(0,oy),max(0,-ox):W-max(0,ox)]=top[max(0,oy):H+min(0,oy),max(0,ox):W+min(0,ox)]; sh|=q>top+i/S*up/q0*1.35+1
im=np.where(wet[...,None],[52,120,152],rgb)*(1-.36*nd.gaussian_filter(sh.astype(np.float32),.8)[...,None]); im[empty&~wet]=[30,34,40]
im=Image.fromarray(np.clip(im,0,255).astype(np.uint8)).resize((W//2,H//2),Image.LANCZOS)
d=ImageDraw.Draw(im,'RGBA'); s=S/2; px=lambda x,z:((x-X0)*s,(Z1-z)*s)
ft=lambda n,b=True: ImageFont.truetype('/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf'%('-Bold' if b else ''),n)
d.line([px(*p) for p in road[list(range(n))+[0]][:,[0,2]]],fill=(255,255,255,150),width=2)
for i in range(0,n-A.every//2,A.every):
    p=road[i]; f=(road[(i+3)%n]-road[i-3])[[0,2]]; f=f/np.hypot(*f); x,y=px(p[0],p[2])
    d.ellipse((x-4,y-4,x+4,y+4),fill=(255,214,60),outline=(20,20,20)); d.text((x+f[1]*24,y+f[0]*24),str(i),font=ft(15),fill=(255,226,110),anchor='mm',stroke_width=3,stroke_fill=(15,18,22))
x,y=26,im.height-120; d.rounded_rectangle((x-12,y-10,x+max(500*s+80,330),y+104),8,fill=(18,24,32,215)); d.text((x,y),name,font=ft(20),fill='white')
d.line((x,y+42,x+500*s,y+42),fill='white',width=4); d.text((x+500*s+8,y+42),'500 m',font=ft(15),fill='white',anchor='lm')
d.text((x,y+54),'Yellow: road node numbers',font=ft(15,0),fill=(255,226,110)); d.text((x,y+76),f'Road height: {road[:,1].min():.0f} to {road[:,1].max():.0f} m',font=ft(15,0),fill='white')
to=Path(A.picture or OUT/f'{A.track}_map.png'); im.save(to); print(to,im.size,name)
