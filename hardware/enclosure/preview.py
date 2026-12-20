"""Optional headless engineering preview of the ACTUAL generated B-reps.
Run with FreeCADCmd -c "import runpy; runpy.run_path('preview.py')".
Needs NumPy, Pillow and Noto Sans CJK; not required to build or verify the CAD.
"""
import hashlib
import json
from pathlib import Path
import FreeCAD as App
import Part
import numpy as np
from PIL import Image, ImageDraw, ImageFont

root=Path(__file__).resolve().parent
out=root/'output'
report=json.loads((out/'checks.json').read_text())
cad=out/'simple-kvm.FCStd'
if hashlib.sha256(cad.read_bytes()).hexdigest()!=report['sha256'][cad.name]:
    raise ValueError('FCStd differs from generation report')
doc=App.openDocument(str(cad))
polys={}
for obj in doc.Case.Group + doc.ModuleEnvelopes.Group:
    points,triangles=obj.Shape.tessellate(.07)
    polys[obj.Label]=np.array([tuple(p) for p in points])[triangles]
# Show a real underside crop without the OLED/retainers installed, so the
# removed vertical seats and the retained side walls can be checked.
bb=doc.getObject('Lid').Shape.BoundBox
pcb_min=report['frames']['J6 PCB low corner']
crop=Part.makeBox(50,30,bb.ZLength+.02,App.Vector(pcb_min[0]-6,pcb_min[1]-9,bb.ZMin-.01))
points,triangles=doc.getObject('Lid').Shape.common(crop).tessellate(.07)
oled_detail={'Lid':np.array([tuple(p) for p in points])[triangles]}
App.closeDocument(doc.Name)

bg=(244,247,251)
ink='#16283b'
muted='#495f70'
teal='#087764'
paper=Image.new('RGB',(1600,1445),bg)
pen=ImageDraw.Draw(paper)


def label(x,y,text,size=23,color=ink,bold=False,anchor='lm'):
    name='/usr/share/fonts/opentype/noto/NotoSansCJK-'+('Bold' if bold else 'Regular')+'.ttc'
    pen.text((x,y),text,anchor=anchor,font=ImageFont.truetype(name,size,index=2),fill=color)


def normalize(v):
    return v/np.linalg.norm(v)


def material(name):
    if name=='Tray': return (117,161,195)
    if name=='Lid': return (202,219,232)
    if name.endswith('glass'): return (20,36,55)
    if name.startswith('Retainer'): return (246,175,73)
    if name.endswith('shell'): return (112,134,150)
    return (42,168,146)


def project(x,y,w,h,camera,tray=False,ports_only=False,parts=None):
    # Triangle Z-buffer avoids sorting errors where the lip overlaps seated modules.
    factor=2
    u,v=w*factor,h*factor
    cam=normalize(np.array(camera))
    right=normalize(np.cross([0,0,1],cam))
    down=np.cross(right,cam)
    rot=np.vstack([right,down,cam])
    use={k:p@rot.T for k,p in (polys if parts is None else parts).items()
         if not (tray and (k in ['Lid','Retainer1','Retainer2'] or k.startswith('J6')))
         and not (ports_only and k not in ['Tray','Lid'])}
    points=np.concatenate(list(use.values())).reshape(-1,3)
    mid=(points.max(axis=0)+points.min(axis=0))/2
    span=points.max(axis=0)-points.min(axis=0)
    scale=min((u-4)/span[0],(v-4)/span[1])
    depth=np.full((v,u),-1e6)
    pixels=np.full((v,u,3),255,np.uint8)
    sunlight=normalize(np.array([-.45,-.78,.67]))
    for name,triangles in use.items():
        tris=(triangles-mid)*scale+np.array([u/2,v/2,0])
        normals=np.cross(tris[:,1]-tris[:,0],tris[:,2]-tris[:,0])
        normals/=np.maximum(np.linalg.norm(normals,axis=1),1e-15)[:,None]
        for tri,n in zip(tris,normals):
            if n[2]>=-1e-9:
                continue
            left,top=np.maximum(np.floor(tri.min(axis=0)[:2]).astype(int),0)
            end,bot=np.minimum(np.ceil(tri.max(axis=0)[:2]).astype(int),[u-1,v-1])
            jj,ii=np.ogrid[top:bot+1,left:end+1]
            a,b,c=tri
            dx,dy=ii-a[0],jj-a[1]
            p,q=b-a,c-a
            det=p[0]*q[1]-q[0]*p[1]
            if abs(det)<1e-10: continue
            alpha=(q[1]*dx-q[0]*dy)/det
            beta=(p[0]*dy-p[1]*dx)/det
            z=a[2]+alpha*p[2]+beta*q[2]
            patch=np.s_[top:bot+1,left:end+1]
            visible=(alpha>=-1e-6)&(beta>=-1e-6)&(alpha+beta<=1.000001)&(z>depth[patch])
            depth[patch][visible]=z[visible]
            brightness=.62+.47*max(0,float(-n@sunlight))+.06*(-n[2])
            pixels[patch][visible]=np.minimum(255,np.array(material(name))*brightness)
    # Elevations are face silhouettes: hide far-side walls visible through the cutouts.
    if ports_only:
        jj,ii=np.ogrid[:v,:u]
        face=(abs(ii-u/2)<(span[0]/2-5)*scale)&(abs(jj-v/2)<(span[1]/2-.15)*scale)
        pixels[face&(depth<(span[2]/2-1.81)*scale)]=(31,52,72)
    edges=np.zeros((v,u),bool)
    for axis in (0,1):
        edges|=(depth-np.roll(depth,1,axis)>.18*scale)|(depth-np.roll(depth,-1,axis)>.18*scale)
    pixels[edges]=(pixels[edges]*.70).astype(np.uint8)
    paper.paste(Image.fromarray(pixels).resize((w,h),Image.Resampling.LANCZOS),(x,y))
    return lambda X: x+w/2+((np.array(X)@right)-mid[0])*scale/factor


label(48,53,'Simple-KVM    /    双 CH32X033',36,ink,True)
label(1552,55,'机械验证稿   '+report['revision']+'      ·      '+' × '.join(map(str,report['nominal_mm']['case']))+' mm',24,teal,True,'rm')
for x in (32,810):
    for a,b in ((109,654),(684,981)):
        pen.rounded_rectangle((x,a,x+758,b),23,fill='white')
label(65,157,'01    合盖 · 前侧',27,ink,True)
label(842,157,'02    底壳 · 去掉上盖和显示模块',27,ink,True)
project(57,206,710,361,[-.74,-1,.85])
project(834,190,710,391,[.35,-.63,1.3],tray=True)
label(65,611,'顶面按 OLED 发光区开窗，前面为 USB-A 外设口。',21,muted)
label(842,611,'两块 CH32 和 RS 转接板贴底，外围限位框保留。',21,muted)
label(65,726,'03    左侧 · 键鼠和控制',24,ink,True)
label(842,726,'04    右侧 · 两台电脑',24,ink,True)
for x,sign in ((100,-1),(878,1)):
    px=project(x,766,622,154,[sign,0,0],ports_only=True)
    limit=report['nominal_mm']['case'][0]
    for key,point in report['frames'].items():
        if key.endswith(' mouth') and (point[0]<0 if sign<0 else point[0]>limit):
            label(px(point),945,key.split()[0],19,teal,True,'mm')
pen.rounded_rectangle((32,1002,1568,1376),23,fill='white')
label(65,1047,'05    上盖内侧 · OLED 局部',24,ink,True)
project(542,1040,520,306,[0,-.001,-1],parts=oled_detail)
label(65,1113,'取消所有 PCB 承托',24,teal,True)
label(65,1155,'外边只做横向定位',21,muted)
label(65,1195,'四个压条螺柱和开窗不动',21,muted)
label(48,1403,'从装配实体投影。下排只显示端面开孔；图中不含螺丝、线束及供电保护板。',21,muted)
label(1552,1403,'先打局部试片，未实物验证',21,'#a55322',True,'rm')
paper.save(out/'preview.png')
print('MECHANICAL_PREVIEW_OK')
