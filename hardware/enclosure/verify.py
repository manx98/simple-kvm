"""Portable check of the delivered files (no FreeCAD, no third-party Python packages)."""
from collections import Counter, defaultdict
from pathlib import Path
import hashlib
import json
import math
import struct
import xml.etree.ElementTree as ET
import zipfile


ROOT = Path(__file__).resolve().parent
OUT = ROOT / 'output'
TRIANGLE = struct.Struct('<12fH')


def require(condition, message):
    if not condition:
        raise ValueError(message)


def validate_stl(path, expected):
    data = path.read_bytes()
    n, = struct.unpack_from('<I',data,80)
    require(len(data)==84+n*50 and n==expected['triangles'], f'{path.name}: truncated mesh')
    volume, edges, adjacent = 0., Counter(), defaultdict(set)
    for index in range(n):
        values = TRIANGLE.unpack_from(data,84+index*TRIANGLE.size)
        a,b,c = values[3:6], values[6:9], values[9:12]
        require(all(math.isfinite(i) for i in values), f'{path.name}: non-finite vertex')
        u,v = [b[i]-a[i] for i in range(3)], [c[i]-a[i] for i in range(3)]
        normal = [u[j]*v[k]-u[k]*v[j] for j,k in ((1,2),(2,0),(0,1))]
        require(sum(i*i for i in normal)>1e-18, f'{path.name}: collapsed triangle {index}')
        volume += sum(normal[i]*a[i] for i in range(3))/6
        for p,q in ((a,b),(b,c),(c,a)):
            edges[p,q] += 1
            adjacent[p].add(q)
    require(all(count==1 and edges[y,x]==1 for (x,y),count in edges.items()),
            f'{path.name}: edge is open, duplicated or reversed')
    seen, stack = set(), [next(iter(adjacent))]
    while stack:
        p=stack.pop()
        if p not in seen:
            seen.add(p)
            stack.extend(adjacent[p]-seen)
    require(len(seen)==len(adjacent), f'{path.name}: disconnected mesh')
    require(volume>0 and abs(volume-expected['cad_mm3'])<=.004*expected['cad_mm3'],
            f'{path.name}: signed volume mismatch')
    for axis,extent in enumerate(expected['size_mm']):
        coord = [p[axis] for p in seen]
        require(abs(min(coord))<.002 and abs(max(coord)-extent)<.002,
                f'{path.name}: origin or extent mismatch, axis {axis}')
    print(f'{path.name}: {n} triangles, {len(edges)//2} paired edges, {volume:.2f} mm3')


def main():
    report=json.loads((OUT/'checks.json').read_text())
    expected={'DRAFT_lid.stl','DRAFT_tray.stl','retainer.stl'}
    if report.get('fit_samples',False):
        expected |= {'fit_io.stl','fit_oled.stl'}
    require({p.name for p in OUT.glob('*.stl')}==expected, 'unexpected STL in output')
    require(set(report['exports'])==expected, 'unexpected part manifest')
    require(set(report['sha256'])==expected|{'simple-kvm.FCStd','build.py','dimensions.json'},
            'incomplete checksum manifest')
    for name,digest in report['sha256'].items():
        path=ROOT/name if name in ('build.py','dimensions.json') else OUT/name
        require(hashlib.sha256(path.read_bytes()).hexdigest()==digest, name+': stale; sh build.sh')
    with zipfile.ZipFile(OUT/'simple-kvm.FCStd') as cad:
        require(cad.testzip() is None, 'FreeCAD zip integrity')
        objects=ET.fromstring(cad.read('Document.xml')).findall('./ObjectData/Object')
        names={obj.get('name') for obj in objects}
        require({'Tray','Lid','Retainer1','Retainer2'}<=names, 'missing FreeCAD body')
        require(not ({'Retainer3','Retainer4'} & names), 'unexpected fasteners for the chip boards')
    for name,entry in report['exports'].items():
        validate_stl(OUT/name,entry)
    print('Mechanical artifacts verified; nominal CAD only, not a physical fit test.')


if __name__=='__main__':
    main()
