#!/usr/bin/env python3
"""Report planar distance on each draft USB path, excluding via vertical length."""
import argparse,collections,heapq,json,math
from pathlib import Path
p=argparse.ArgumentParser()
active=Path(__file__).resolve().parent/'TwoLayer-44x23'
p.add_argument('--design',type=Path,default=active/'compact-route-design.json')
p.add_argument('--geometry',type=Path,default=active/'compact-geometry.json')
a=p.parse_args()
d=json.loads(a.design.read_text())
g=json.loads(a.geometry.read_text())
fp={f['ref']:f for f in g['footprints']}
routes={'CTRL':('J1','U2'),'HID':('J2','U1'),'H1':('J3','U3'),'H2':('J4','U3'),'A':('J5','U3')}

def distance(net,refs):
    graph=collections.defaultdict(list)
    def link(u,v,w):
        graph[u].append((v,w));graph[v].append((u,w))
    segments=[]
    for line in d['pcb']['tracks']:
        if line['net']!=net:continue
        l=line['layer']
        for (x,y),(u,v) in zip(line['points'],line['points'][1:]):
            ax=(l,x,y); bx=(l,u,v)
            mm=math.hypot(x-u,y-v)*.0254
            segments.append((ax,bx,mm))
            link(ax,bx,mm)
    for via in d['pcb']['vias']:
        if via['net']!=net:continue
        x,y=via['at']
        for side in (2,15,16):link((1,x,y),(side,x,y),0)
    nodes=list(graph)
    for a,b,length in segments:
        l,x,y=a; _,u,v=b
        near=[]
        for c in nodes:
            layer,j,k=c
            if layer!=l or not min(x,u)<=j<=max(x,u) or not min(y,v)<=k<=max(y,v):continue
            if abs((u-x)*(k-y)-(v-y)*(j-x))>1e-6:continue
            near.append((math.hypot(j-x,k-y),c))
        near.sort()
        for (i,c),(j,e) in zip(near,near[1:]):link(c,e,(j-i)*.0254)
    def box(f):
        pin=next(p for p in fp[f]['pads'] if p['net']==net)
        x,y=pin['boardAt']; w,h=pin['width'],pin['height']
        if d['pcb']['place'][f][2]%180: w,h=h,w
        return {n for n in graph if abs(n[1]-x)<=w/2 and abs(n[2]-y)<=h/2 and (pin['hole'] or n[0]==1)}
    for f in fp:
        if not any(p['net']==net for p in fp[f]['pads']):continue
        ends=sorted(box(f))
        if ends:
            for n in ends[1:]:link(ends[0],n,0)
    start,end=map(box,refs)
    best={n:0 for n in start}
    q=[(0,n) for n in start]
    heapq.heapify(q)
    while q:
        dist,n=heapq.heappop(q)
        if dist!=best[n]:continue
        if n in end:return round(dist,3)
        for dest,w in graph[n]:
            t=dist+w
            if t<best.get(dest,math.inf):best[dest]=t;heapq.heappush(q,(t,dest))
    return None
res={}
for n,refs in routes.items():
    a,b=map(lambda side:distance(n+side,refs),('_DP','_DM'))
    res[n]={'DP_mm':a,'DM_mm':b,'delta_mm':round(abs(a-b),3) if None not in (a,b) else None}
print(json.dumps(res,indent=2))
