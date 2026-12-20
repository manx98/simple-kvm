"""Generate a two-piece USB-A fit coupon from the current verified assembly."""
import hashlib
import json
import sys
from pathlib import Path
import FreeCAD as App
import Mesh
import MeshPart
import Part

root=Path(__file__).resolve().parent
sys.path.insert(0,str(root))
from verify import require, validate_stl

src=root/'output'
r=json.loads((src/'checks.json').read_text())
for name,digest in r['sha256'].items():
    p=(root if name in ('build.py','dimensions.json') else src)/name
    require(hashlib.sha256(p.read_bytes()).hexdigest()==digest,f'Rebuild stale source: {name}')
cfg=json.loads((root/'dimensions.json').read_text())
a=cfg['type_a']
x,_,z=r['frames']['J5 DEVICE mouth']
width=2*(a['width']/2+a['cradle_outer_side']+.85)
depth=a['rear_stop_y']+a['rear_stop_depth']+2.3
require(width>=r['nominal_mm']['type_a_inner_opening'][0]+1,'Crop cuts through groove')
V=App.Vector
crop=Part.makeBox(width,depth+.02,cfg['case']['height']+.04,V(x-width/2,-.02,-.02))
doc=App.openDocument(str(src/'simple-kvm.FCStd'))
out=root/'fit'/'usb-a'/r['revision']
out.mkdir(parents=True,exist_ok=True)
parts={}
coupons={}
manifest={'source_revision':r['revision'],'source_fcstd_sha256':r['sha256']['simple-kvm.FCStd'],
          'assembled_size_mm':[round(width,3),round(depth,3),cfg['case']['height']],
          'opening_mm':r['nominal_mm']['type_a_opening'],
          'capture_length_mm':r['nominal_mm']['type_a_front_capture_slot'],'exports':{}}
for name,suffix in (('Tray','tray'),('Lid','lid')):
    original=doc.getObject(name).Shape
    coupon=original.common(crop).removeSplitter()
    require(coupon.isValid() and len(coupon.Solids)==1,f'Invalid crop: {name}')
    coupons[name]=coupon
    shape=coupon.copy()
    if name=='Lid':
        shape.rotate(V(0,0,0),V(1,0,0),180)
    b=shape.optimalBoundingBox(False)
    shape.translate(V(-b.XMin,-b.YMin,-b.ZMin))
    mesh=MeshPart.meshFromShape(Shape=shape,LinearDeflection=.035,AngularDeflection=.15,Relative=False)
    path=out/(r['revision']+'_USB-A-fit_'+suffix+'.stl')
    mesh.write(str(path))
    mesh=Mesh.Mesh(str(path))
    require(mesh.isSolid() and mesh.countComponents()==1,f'Non-solid mesh: {name}')
    entry=dict(triangles=mesh.CountFacets,cad_mm3=round(shape.Volume,3),
               size_mm=[round(v,3) for v in (mesh.BoundBox.XLength,mesh.BoundBox.YLength,mesh.BoundBox.ZLength)],
               sha256=hashlib.sha256(path.read_bytes()).hexdigest())
    validate_stl(path,entry)
    manifest['exports'][path.name]=entry
    parts[name]=original.Volume
require(coupons['Tray'].common(coupons['Lid']).Volume<1e-6,'Closed coupon interferes')
shell=next(p.Shape for p in doc.ModuleEnvelopes.Group if p.Label=='J5 DEVICE shell')
require(abs(shell.common(crop).Volume-shell.Volume)<1e-5,'Connector is cut')
for name,coupon in coupons.items():
    require(coupon.common(shell).Volume<1e-6,'Nominal connector does not fit: '+name)
    slot=a['edge_depth']
    face=r['frames']['J5 DEVICE mouth'][1]
    for dy in (-(face-slot+.04),slot+a['front_capture_slot']-face-a['flange_thickness']+.04):
        require(coupon.common(shell.translated(V(0,dy,0))).Volume>.05,'Lost axial stop: '+name)
manifest['coupon_total_cad_mm3']=round(sum(x['cad_mm3'] for x in manifest['exports'].values()),3)
manifest['full_shell_total_cad_mm3']=round(sum(parts.values()),3)
(out/'checks.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
(out/'README.md').write_text(f"""# USB-A 试装件 · {r['revision']}

两个 STL 直接截取该版装配模型，保留外开口、前卡槽、侧托轨和后挡板。无螺丝孔，不用于测整壳刚性。
切片时按 STL 原朝向，100% 比例，沿用整壳的层高、线宽、材料和开孔补偿。下壳底面贴床，上壳外表面贴床。
打印后先把母座从上方放到下件，前挡边落入卡槽；把上件翻面盖合，对齐前脸与两个切边。
用手捏紧或用小夹子夹两侧，实际插拔，确认分型缝能合严、插头能插到底、母座不被带出。
""")
App.closeDocument(doc.Name)
print('USB_A_FIT_OK '+json.dumps(manifest))
