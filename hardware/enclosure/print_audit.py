"""Flag downward non-bed facets in the exported STL orientation, not a slicer.

Usage: python3 print_audit.py [directory] [old-directory]
"""
import json
import math
from pathlib import Path
import struct
import sys

TRI = struct.Struct('<12fH')
FILES = ('DRAFT_tray.stl', 'DRAFT_lid.stl')


def audit(path):
    data = path.read_bytes()
    count, = struct.unpack_from('<I', data, 80)
    if len(data) != 84 + count * TRI.size:
        raise ValueError(f'Not a complete binary STL: {path}')
    facing = flat = 0.0
    for i in range(count):
        vals = TRI.unpack_from(data, 84 + i * TRI.size)
        a,b,c = vals[3:6], vals[6:9], vals[9:12]
        if max(a[2],b[2],c[2]) < .002:
            continue # on the print bed
        u,v = [b[j]-a[j] for j in range(3)], [c[j]-a[j] for j in range(3)]
        n = [u[j]*v[k]-u[k]*v[j] for j,k in ((1,2),(2,0),(0,1))]
        norm = math.sqrt(sum(q*q for q in n))
        if norm == 0:
            continue
        nz = n[2]/norm
        if nz < -math.sqrt(.5) - .001:
            facing += norm/2
        if nz < -.99999:
            flat += norm/2
    return {'under_45deg_area_mm2':round(facing,2),'horizontal_area_mm2':round(flat,2)}


def collect(folder):
    return {name:audit(folder/name) for name in FILES}


if __name__ == '__main__':
    now = Path(sys.argv[1]) if len(sys.argv)>1 else Path(__file__).resolve().parent/'output'
    result = {'current':collect(now)}
    if len(sys.argv)>2:
        result['baseline'] = collect(Path(sys.argv[2]))
    print(json.dumps(result,indent=2))
