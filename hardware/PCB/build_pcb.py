#!/usr/bin/env python3
"""Reproduce the EasyEDA project from the reviewed A1 source; no remote editor."""
import argparse
import csv
import json
import math
import re
import subprocess
from collections import defaultdict
from pathlib import Path

HERE=Path(__file__).resolve().parent
SOURCE=HERE.parent/'schematic'
ACTIVE=HERE/'TwoLayer-44x23'
PAGES=['MCU SPI OLED','USB paths','Power and enable','WCH-LinkE and reset']
MM=1/.0254

def csv_rows(name):
    with (SOURCE/name).open(newline='',encoding='utf8') as f:
        return list(csv.DictReader(f))

def lands(name,pins,span,pitch,radial,tan):  # manufacturer package class, prototype only
    n=pins//2
    xy=[[(i+1), round(x*MM,4), round(y*MM,4),round(radial*MM,4),round(tan*MM,4)]
        for i,(x,y) in enumerate([(-span, ((n-1)/2-i)*pitch) for i in range(n)] +
                                 [(span, (i-(n-1)/2)*pitch) for i in range(n)])]
    return {'name':name,'designator':'U','pads':xy,
            'outline':[round(v*MM,3) for v in (-span-radial/2-.4,-(n-1)/2*pitch-tan/2-.35,
                                               span+radial/2+.4,(n-1)/2*pitch+tan/2+.35)]}

def pads(name,pins,spacing=1.5,diam=1.0,drill=None):
    coords=[(i-(len(pins)-1)/2)*spacing for i in range(len(pins))]
    rows=[[p,round(x*MM,4),0,round(diam*MM,4),round(diam*MM,4)]+
          ([round(drill*MM,4)] if drill else []) for p,x in zip(pins,coords)]
    a=max(abs(x) for x in coords)+diam/2+.35
    b=diam/2+.35
    return dict(name=name,designator='J',pads=rows,outline=[round(v*MM,3) for v in (-a,-b,a,b)])

def footprint(ref,rows):
    if ref.startswith('R'): return 'R0603'
    if ref.startswith('C'): return 'C0603'
    if ref in ('U1','U2'): return lands('TSSOP20_065_REVIEW',20,2.85,.65,1.45,.40)
    if ref=='U3': return lands('MSOP10_050_REVIEW',10,2.05,.50,1.25,.30)
    if ref=='U4': return {'auto':'SOT23-5'}
    if ref.startswith('SW'): return pads('REMOTE_SWITCH_2', ['1','2'],2,1.2,.7)
    order=(['V','DM','DP','G'] if ref in ('J1','J2','J3','J4') else
           ['GND','VCC','SCL','SDA'] if ref=='J6' else [r['pin'] for r in rows])
    return pads({'J5':'USB_A_WIRE_4','J6':'OLED_WIRE_4','J7':'SDI_TEST_5','J8':'SDI_TEST_5'}.get(ref,'USB_C_BREAKOUT_WIRE_4'),
                order,1.8,1.15,.65 if ref not in ('J7','J8') else None)

def design(placement):
    # Keep the current mechanical placement; derive schematic and footprints
    # from the reviewed source rather than reviving old factory layouts.
    board=placement['board']
    if board['layers']!=2:
        raise ValueError('only the two-layer PCB is maintained')
    by=defaultdict(list)
    for row in csv_rows('netlist.csv'): by[row['ref']].append(row)
    bom={r['ref']:r for r in csv_rows('bom.csv')}
    coords={ref:xyz for ref,xyz in placement['pcb']['place'].items() if ref not in {'SW1','SW3','R27','R28'}}
    assert set(by)==set(bom)==set(coords)
    sheets={i:[] for i in range(1,5)}
    parts=[]
    outputs={'U4':{'5'}}
    for ref,rows in by.items():
        b=bom[ref]
        prefix=re.match(r'[A-Z]+',ref).group()
        value=b['value'].replace('µ','u')
        # Pin numbers and NCs come strictly from the verified schematic table.
        pinmap={r['pin']:r['net'] or 'NC' for r in rows}
        sym=('RES' if prefix=='R' else 'CAP' if prefix=='C' else {
             'name':ref+' '+value,'designator':prefix,'pitch':12,
             'pins':[f"{r['pin']}:{r['function'].replace(':','_')}:{'O' if r['pin'] in outputs.get(ref,()) else 'P'}" for r in rows]})
        p={'id':ref,'symbol':sym,'footprint':footprint(ref,rows),'value':value,'pins':pinmap,
           'pinoutSource':'Simple KVM A1 hardware/schematic/netlist.csv; datasheet references in hardware/schematic/README.md'}
        parts.append(p); sheets[2 if ref=='C6' else int(b['sheet'])].append(ref)
    # Keep each function on its source sheet. Use named stubs so the single
    # electrical source is the netlist; no decorative crossings are invented.
    order=[['U1','U2','J6','J7','J8'],['J1','J2','U3','J3','J4','J5'],
           ['U4'],['SW2','SW4']]
    place={}
    for i,refs in sheets.items():
        refs[:]=order[i-1]+[j for j in refs if j not in order[i-1]]
        for n,ref in enumerate(refs):
            place[ref]=[180+260*(n%5),140+180*(math.ceil(len(refs)/5)-1-n//5),0]
    return {'name':placement['name'],'sheetNames':PAGES,'sheets':4,'parts':parts,
            'board':board,
            'blocks':[{'title':PAGES[i-1],'sheet':i,'parts':ids} for i,ids in sheets.items()],
            'sch':{'place':place,'wires':[]},
            'pcb':{'place':coords,'mode':'placed-only','tracks':[],'vias':[],
                   'rules':{'clearance':6,'trackWidth':6,'edgeClearance':12,'minDrill':12,'minRing':4}},
            'expect':{'pairs':[[prefix+'_DP',prefix+'_DM'] for prefix in ('H1','H2','A')]}}

def run():
    parser=argparse.ArgumentParser()
    parser.add_argument('--tool',type=Path,required=True,help='official easyeda-eprj3-skill checkout')
    parser.add_argument('--node',default='node')
    parser.add_argument('--force',action='store_true',help='rebuild the generated project, replacing manual CAD edits')
    parser.add_argument('--out',type=Path,default=ACTIVE)
    args=parser.parse_args()
    subprocess.run(['python3',str(SOURCE/'draw.py'),'--check-electrical'],cwd=SOURCE,check=True)
    out=args.out.resolve()
    j=out/'compact-design.json'
    d=design(json.loads((ACTIVE/'compact-design.json').read_text()))
    target=out/'Placement'
    out.mkdir(parents=True,exist_ok=True)
    if target.exists() and any(target.iterdir()) and not args.force:
        parser.error('generated project already exists; use --force only to replace it')
    entry=args.tool.resolve()/'scripts'/'build.js'
    if not entry.is_file(): parser.error('official build.js not found in --tool')
    def save(): j.write_text(json.dumps(d,indent=2,ensure_ascii=False)+'\n',encoding='utf8')
    save()
    call=[args.node,str(entry),'--design',str(j),'--dir',str(target)]
    p=subprocess.run(call+['--geometry'],check=True,stdout=subprocess.PIPE,text=True)
    (out/'compact-geometry.json').write_text(p.stdout)
    g=json.loads(p.stdout)
    cross=defaultdict(set)
    ports=set()
    for part in g['parts']:
        for pin in part['pins']:
            cross[pin['net']].add(part['sheet'])
    d['sch']['ports']=[]
    for part in g['parts']:
        page=part['sheet']
        for pin in part['pins']:
            net=pin['net']
            if net in ('NC','DNC') or not net: continue
            x,y=pin['sheetAt']
            end=[x+(-30 if pin['rotation']==0 else 30),y]
            first=len(cross[net])>1 and (page,net) not in ports
            d['sch']['wires'].append({'net':net,'points':[[x,y],end],'sheet':page,'label':not first})
            if first:
                ports.add((page,net))
                d['sch']['ports'].append({'net':net,'at':end,'kind':'BI','sheet':page})
    save()
    subprocess.run(call+['--report',str(out/'placement-report.json')]+(['--force'] if args.force else []),check=True)


if __name__=='__main__':
    run()
