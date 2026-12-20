#!/usr/bin/env python3
"""Check source A1 against nets extracted independently from the native project."""
import argparse
import csv
import json
import subprocess
from pathlib import Path
ROOT=Path(__file__).resolve().parent
parser=argparse.ArgumentParser()
parser.add_argument('--tool',type=Path,required=True)
parser.add_argument('--node',default='node')
parser.add_argument('--project',type=Path,default=ROOT/'TwoLayer-44x23'/'Compact-route-trial')
a=parser.parse_args()
base=[a.node,str(a.tool.resolve()/'scripts'/'netlist.js'),'--dir',str(a.project.resolve()),'--json']
sch=json.loads(subprocess.check_output(base))
pcb=json.loads(subprocess.check_output(base+['--pcb']))
with (ROOT.parent/'schematic'/'netlist.csv').open(encoding='utf8',newline='') as f:
    src=list(csv.DictReader(f))
assert len(src)==127 and len({r['ref'] for r in src})==31
removed={f'D{i}' for i in range(1,6)} | {'R15', 'R17', 'R18', 'U5', 'R16', 'R14', 'U10', 'C11', 'SJ1'}
removed |= {'U7', 'C12', 'U6', 'R21', 'R22', 'C15'}
removed |= {'SW1','SW3','R27','R28'}
assert not {r['ref'] for r in src}.intersection(removed)
expected={(r['ref'],r['pin']):r['net'] for r in src if r['net']}
nc={(r['ref'],r['pin']) for r in src if not r['net']}
for views in (sch,pcb):
    built={}
    for view in views:
        for n in view['nets']:
            for p in n['pins']:
                key=(p['ref'],str(p['num']))
                assert key[0] not in removed, ('removed component still present', key)
                if key not in expected and key not in nc:
                    continue  # auto-generated net ports are not physical parts
                assert key not in built or built[key]==n['name'], (key,built.get(key),n['name'])
                built[key]=n['name']
    assert built==expected, {'missing':sorted(expected.items()-built.items()),'extra':sorted(built.items()-expected.items())}
unconnected={(u['ref'],str(u['num'])) for v in sch for u in v['unconnected']}
assert nc<=unconnected and not expected.keys()&unconnected
assert len(pcb)==1 and pcb[0]['pads']==len(src)
assert expected[('J1','V')]=='CTRL_5V' and {('J2','V'),('U1','16')}<=nc
assert {('J3','V'),('J4','V'),('U2','16'),('U2','17')}<=nc
assert not any(ref in {f'R{i}' for i in range(6,14)} or pin in {'A5','B5'}
               for ref,pin in expected.keys()|nc)
for i,prefix in enumerate(('CTRL','HID','H1','H2'),1):
    assert {r['pin']:r['net'] for r in src if r['ref']==f'J{i}'}=={
        'V':prefix+'_5V' if i==1 else '', 'DM':prefix+'_DM','DP':prefix+'_DP','G':'GND'}
assert expected[('J5','1')]=='CTRL_5V' and ('U2','3') in nc
assert len(nc)==18
assert len(sch)==4 and len(set(expected.values()))==27
print(f'4 sheets; 31 refs; {len(expected)} connected pins; {len(nc)} NC; 27 nets; A1/EDA schematic/PCB netlists agree')
