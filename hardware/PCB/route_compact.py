#!/usr/bin/env python3
"""Produce an explicitly unqualified routing trial from the compact placement."""
import argparse
import collections
import json
import math
from pathlib import Path
import subprocess
import tempfile
import random
R=Path(__file__).resolve().parent
ACTIVE=R/'TwoLayer-44x23'

def main():
    p=argparse.ArgumentParser()
    p.add_argument('--tool',type=Path,required=True)
    p.add_argument('--node',default='node')
    p.add_argument('--force',action='store_true')
    p.add_argument('--seed',type=int)
    p.add_argument('--input',type=Path,default=ACTIVE,help='placement input directory (default: current two-layer project)')
    p.add_argument('--name')
    p.add_argument('--layers',type=int,choices=(2,4))
    p.add_argument('--grid-only',action='store_true',help=argparse.SUPPRESS)
    p.add_argument('--grid-exe',type=Path,help=argparse.SUPPRESS)
    p.add_argument('--early')
    p.add_argument('--escape')
    o=p.parse_args()
    base=o.input.resolve()
    active=base==ACTIVE
    if active and o.layers==4: p.error('the current project is restricted to two layers')
    if o.seed is None: o.seed=5 if active else 2
    if o.name is None: o.name='Simple-KVM-A1-44x23-2L-TRIAL' if active else 'Simple-KVM-A1-Route-TRIAL'
    if o.early is None: o.early='RST2_N,3V3' if active else ''
    if o.escape is None: o.escape='U1.7' if active else ''
    d=json.loads((base/'compact-design.json').read_text())
    if o.layers: d['board']['layers']=o.layers
    layers=d['board']['layers']
    geo=json.loads((base/'compact-geometry.json').read_text())
    pads=[(fp['ref'],p) for fp in geo['footprints'] for p in fp['pads']]
    counts=collections.Counter(p['net'] for _,p in pads if p['net'] not in (None,'NC'))
    usb=[prefix+ending for prefix in ('H1','H2','A','CTRL','HID') for ending in ('_DP','_DM')]
    import random
    rng=random.Random(o.seed)
    pairs=[usb[i:i+2] for i in range(0,len(usb),2)]
    if o.seed:
        rng.shuffle(pairs)
        for pair in pairs:
            if rng.random()<.5: pair.reverse()
    usb=sum(pairs,[])
    power=[n for n in ('CTRL_5V','3V3') if n in counts]
    prio=usb+power
    control=['OE_REQ_N','SW_SEL','PERIPH_PATH_OK','OLED_SCL','OLED_SDA','SPI_MISO','SPI_MOSI','SPI_SCK','SPI_NSS']
    rem=[n for n in sorted(counts,key=lambda n:(counts[n],n)) if n not in prio+control+['GND']]
    urgent=['OLED_SCL','OLED_SDA','DCK2','GND']
    if o.seed>=9:
        # Vary the ordering of non-USB signal groups to escape local congestion.
        rest=control+rem
        rng.shuffle(rest)
        nets=prio+(['GND']+rest if o.seed%2 else rest+['GND'])
    elif o.seed!=2:
        rem=[n for n in rem if n not in urgent]
        nets=prio+urgent+[n for n in control if n not in urgent]+rem
    else:
        nets=prio+control+rem+['GND']
    if layers==2:
        other=[n for n in nets if n not in prio+['GND']]
        difficulty=['SPI_MOSI','SPI_SCK','SPI_NSS','SPI_MISO','DIO1','DIO2','DCK1','DCK2','RST1_N','RST2_N']
        if o.seed%3==0:
            other=difficulty+[n for n in other if n not in difficulty]
        if o.seed%5==0:
            nets=usb+other+power+['GND']
        else:
            nets=prio+other+['GND']
    early=[n for n in o.early.split(',') if n]
    if len(set(early))!=len(early) or set(early)-set(nets): p.error('--early must list unique existing net names')
    nets=early+[n for n in nets if n not in early]
    ids={n:i for i,n in enumerate(nets)}
    links={n:len([1 for _,p in pads if p['net']==n]) for n in nets}
    line=[f"{math.floor(2*d['board']['width'])} {math.floor(2*d['board']['height'])} {len(pads)} {len(nets)} {layers}"]
    escape={s for s in o.escape.split(',') if s}
    if escape and (layers!=2 or escape-{ref+'.'+str(p['num']) for ref,p in pads if not p['hole'] and p['net'] in ids}):
        p.error('--escape requires two layers and existing connected SMD pads, for example U1.7')
    for ref,pad in pads:
        x,y=pad['boardAt']
        w,h=pad['width'],pad['height']
        if int(d['pcb']['place'][ref][2])%180==90: w,h=h,w
        line.append(f"{x*2} {y*2} {w*2} {h*2} {ids.get(pad['net'],-1)} {15 if pad['hole'] else 1} {int(ref+'.'+str(pad['num']) in escape)}")
    for n in nets:
        width=16 if n=='CTRL_5V' else 10 if n in ('3V3','GND') else 6
        line.append(f"{width*2} {2 if n=='GND' else 1 if n in usb else 0}")
    out=base/'Compact-route-trial'
    target=base/'compact-route-design.json'
    if out.exists() and not o.force: p.error('routing trial output exists; use --force')
    with tempfile.TemporaryDirectory() as tmp:
        exe=o.grid_exe or Path(tmp)/'route_grid'
        if not o.grid_exe: subprocess.run(['g++','-std=c++17','-O3',str(R/'route_grid.cpp'),'-o',exe],check=True)
        ret=subprocess.run([exe],input='\n'.join(line)+'\n',capture_output=True,text=True,check=True)
    fails=collections.Counter(nets[int(s.split()[1])] for s in ret.stderr.splitlines() if s.startswith('unrouted '))
    d['pcb'].update(mode='routed',tracks=[],vias=[])
    for s in ret.stdout.splitlines():
        tag,*v=s.split()
        num,*coords=map(int,v); net=nets[num]
        if tag=='T':
            layer,width=coords[:2]; x,y,u,v=[x/2 for x in coords[2:]]
            d['pcb']['tracks'].append(dict(net=net,layer=layer,width=width/2,points=[[x,y],[u,v]]))
        else:
            d['pcb']['vias'].append(dict(net=net,at=[x/2 for x in coords],diameter=24,drill=12))
    d['name']=o.name
    target.write_text(json.dumps(d,ensure_ascii=False,indent=2)+'\n')
    print('GRID FAILED PAD COUNT (candidate):',dict(fails),flush=True)
    print('Failed endpoints:',[(nets[int(fields[1])],pads[int(fields[3])][0],pads[int(fields[3])][1]['num'])
          for ln in ret.stderr.splitlines() if ln.startswith('unrouted ') for fields in [ln.split()]],flush=True)
    print('Candidate',len(d['pcb']['tracks']),'copper segments;',len(d['pcb']['vias']),'vias',flush=True)
    if o.grid_only: return 0
    argv=[o.node,str(o.tool/'scripts'/'build.js'),'--design',str(target),'--dir',str(out),
          '--report',str(base/'compact-route-report.json')]
    if o.force: argv+=['--force']
    return subprocess.run(argv).returncode
if __name__=='__main__': raise SystemExit(main())
