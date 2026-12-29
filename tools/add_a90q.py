#!/usr/bin/env python3
"""Make gamedata/carmodel/a90q, the Audi 90 quattro IMSA GTO: a clone of a car's folder with the body of tools/detail_a90q.py,
its own ID, text and carp.txt.

    python3 tools/add_a90q.py OUT [--root gamedata/carmodel] [--donor 911t] [--again]

OUT is what detail_a90q.py made.  --again puts a new body, text and figures in the folder that is there and keeps its ID.  After
the first time: tools/engine_sound.py install a90q, then car_classes.py, car_stats.py and career_data.py with --write.

Known of the real car (1989): 2,190 cc, five cylinders, one KKK turbo, 720 PS at 7,500 rpm, 720 Nm at 6,000 rpm, 1,206 kg, four-wheel
drive all the time, 2,537 mm wheelbase, 310 km/h, 0-100 km/h in 3.1 s.  Estimates, for no source gives them: the curve between those two
points (little under 3,500 rpm, where the turbo does not blow yet), the ratios (four close gears to 250 km/h, a longer fifth that falls out of the turbo's best revs and ends at 310), the limiter,
grip, downforce and brakes.  Those are set over the road cars' (the Enzo's 3.88, 0.0028 and 13.6): slicks, wings and fourteen inch wheels.
Its drag and short gears leave it behind the big Italian cars past 250 km/h: the long fifth and the drag do that here.
The first gear's efficiency is over 1: it stands in for a start with the clutch slipping at high revs, which the game has not got (it starts
at idle, where this engine has no boost).
"""
import argparse, shutil, struct, sys
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parent)); import car_perf as c
TEXT=['Audi','90 quattro IMSA GTO','Audi 90 quattro IMSA GTO','n.a.','1989','1206 kg','n.a.','4481 mm','1999 mm','1222 mm','inline 5, 20 valves, turbo','2190 cc','720 PS at 7500 rpm','720 Nm at 6000 rpm','8200 rpm','Vented disk','slicks on 14x17 inch wheels','310 km/h','n.a.','3.1 sec','manual','5 speed','Audi','company founded - 1909','quattro - 1980','Sport quattro - 1984','Sport quattro S1 - 1985','200 quattro Trans-Am - 1988','90 quattro IMSA GTO - 1989','V8 quattro DTM - 1990',
      'Alpine White','Tornado Red','Black','Zermatt Silver','Blue','Yellow','Stone Grey','Green','White','White']
# newton metres, one figure each 256 rpm from 0
TORQUE=[90,100,115,130,145,160,172,184,196,210,226,246,272,306,348,396,448,502,554,600,638,668,692,708,717,720,716,708,697,684,662,628,575,480,360,260,200,160,130,110,90]
GEARS=[2.95,0,2.83,1.815,1.327,1.018,.70]; FINAL=3.5; ROLL=1.86; EFF=[.9,0,1.65,1.08,.97,.88,.98]          # reverse, neutral, 1 to 5; metres a turn of the 17 inch slicks
def figures(k,first=EFF[2]):
    eff=[*EFF[:2],first,*EFF[3:]]; pad=lambda v,i:list(v)+[0.]*(len(k.fields[i].values)-len(v)); v2r=[-GEARS[0]*FINAL*60/ROLL]+[g*FINAL*60/ROLL for g in GEARS[1:]]; v2r=[round(x,6) for x in v2r]
    return {1:0,2:1206.,3:7,75:7,4:4,7:pad(v2r,7),76:pad(v2r,76),8:pad(GEARS,8),77:pad(GEARS,77),9:pad(eff,9),78:pad(eff,78),10:[float(x) for x in TORQUE],11:FINAL,79:FINAL,12:1300,13:8200,14:310/3.6,15:310/3.6,
            16:.40,17:0,18:15.0,19:.56,24:2.537,25:.505,27:19,28:10,29:24,30:4.35,31:.0046,32:.36,33:.44,34:5.8,35:[355,30,17],36:[355,30,17],38:.85,45:.42,46:.80}
def put(archive,new):
    """files into the archive at their exact sizes: with a smaller one padded, the game's hash of the picture would be another"""
    d=archive.read_bytes(); E=[(n,new.pop(n,d[o:o+z])) for n,o,z in c.bigf_entries(d)]; assert not new,'not in the archive: %s'%list(new)
    at=start=16+sum(9+len(n) for n,_ in E); T=b''
    for n,b in E: T+=struct.pack('>II',at,len(b))+n.encode('latin1')+b'\0'; at+=len(b)
    archive.write_bytes(b'BIGF'+struct.pack('>III',at,len(E),start)+T+b''.join(b for _,b in E))
def main():
    ap=argparse.ArgumentParser(description=__doc__,formatter_class=argparse.RawDescriptionHelpFormatter); ap.add_argument('out'); ap.add_argument('--root',default='gamedata/carmodel'); ap.add_argument('--donor',default='911t'); ap.add_argument('--again',action='store_true'); a=ap.parse_args(); H=Path(a.out); root=Path(a.root); t=root/'a90q'; new=not a.again
    assert len(TEXT)==40 and len(TORQUE)==41; assert t.exists()!=new,'a90q is %sthere'%('' if new else 'not ')
    ID=next(i for i in range(108,256) if i not in c.used_ids(root)) if new else c.car_id(t)
    if new: shutil.copytree(root/a.donor,t,ignore=shutil.ignore_patterns('car.fec','*-hd.png'))
    try:
        for n in('eng','bri','fre','ger','ita','spa','swe'):
            f=t/('fedata.'+n); old=f.read_bytes(); h=bytearray(old[:0x2f]); assert struct.unpack_from('<I',old,0x2f)[0]==0xcf; h[:4]=b'A90Q'; h[0x18]=ID; h[0x0a]=0; off=[]; body=b''
            for s in TEXT: off.append(0xcf+len(body)); body+=s.encode('latin1')+b'\0'
            d=bytes(h)+struct.pack('<40I',*off)+body; f.write_bytes(d); put(t/'car.viv',{f.name:d})
        for n in('car.fce','car00.tga'): d=(H/n).read_bytes(); (t/n).write_bytes(d); put(t/'car.viv',{n:d})
        for n in('car00-hd.png','exhausts.json'): shutil.copyfile(H/n,t/n)
        donor=c.Car(root/'fer3').carp; k=c.Car(t).carp
        for i in[*range(17,35),*range(38,57)]:                       # the handling: the Enzo's, then its own
            if i in k.fields and i in donor.fields and len(k.fields[i].values)==len(donor.fields[i].values): v=donor.fields[i].values; k.set(i,v if len(v)>1 else v[0])
        for i,v in {0:ID,**figures(k,1.)}.items():
            if i in k.fields: k.set(i,v)
        k.save(); car=c.Car(t); s,f,_,now=c.derive_tables(car,match=3.1,root=root); c.write_accel(car.carp,s); [car.carp.set(i,figures(k)[i]) for i in(9,78)]; car.carp.save();          # the opponents' table without the start's help
        print('a90q, id %d: 0-100 %.2f s, 0-200 %.2f, 0-250 %.2f; the model alone gives %.2f'%(ID,now,c.table_time(s,55.56),c.table_time(s,69.44),c.table_time(c.accel_samples(car,1),27.78)))
        d=(t/'car.viv').read_bytes()
        for n,o,z in c.bigf_entries(d): assert n not in('car.fce','car00.tga') or d[o:o+z]==(t/n).read_bytes(),n+' differs in the archive'
    except Exception:
        if new: shutil.rmtree(t,ignore_errors=True)
        raise
if __name__=='__main__': main()
