#!/usr/bin/env python3
"""Render a small placement reference using the official geometry export."""
import argparse,html,json
from pathlib import Path
arg=argparse.ArgumentParser()
arg.add_argument('--input',type=Path,default=Path(__file__).resolve().parent/'TwoLayer-44x23')
here=arg.parse_args().input.resolve()
d=json.loads((here/'compact-design.json').read_text())
g=json.loads((here/'compact-geometry.json').read_text())
px=lambda x:34+8*x*.0254
py=lambda y:275-8*y*.0254
bw,bh=[round(d['board'][k]*.0254) for k in ('width','height')]
s=['<svg xmlns="http://www.w3.org/2000/svg" width="468" height="315" viewBox="0 0 468 315">',
   f'<rect width="468" height="315" fill="#f4f7f9"/><text x="34" y="30" font-family="sans-serif" font-weight="bold" font-size="16" fill="#142534">Simple KVM A1 / {bw} × {bh} mm</text>',
   f"<text x='34' y='50' font-family='sans-serif' font-size='11' fill='#365263'>Top-side placement · {d['board']['layers']}-layer candidate · wiring ports</text>",
   f'<rect x="34" y="{275-8*bh}" width="{8*bw}" height="{8*bh}" rx="1" fill="#17463d" stroke="#183f33"/>']
for f in g['footprints']:
    x,y,a=d['pcb']['place'][f['ref']]
    for p in f['pads']:
        w,h=p['width']*.2032,p['height']*.2032
        if a%180==90:w,h=h,w
        u,v=p['boardAt']
        s.append(f'<rect x="{px(u)-w/2:.2f}" y="{py(v)-h/2:.2f}" width="{w:.2f}" height="{h:.2f}" rx="0.6" fill="#e2ad60"/>')
    f=html.escape(f['ref'])
    k=10 if f[0] in 'UJ' else 7
    s.append(f'<text x="{px(x):.2f}" y="{py(y)+2:.2f}" text-anchor="middle" fill="white" stroke="#17463d" stroke-width="2" paint-order="stroke" font-family="sans-serif" font-size="{k}">{f}</text>')
s.extend(['<text x="34" y="299" font-family="sans-serif" font-size="11" fill="#365263">Placement reference only — not a fabrication release</text>','</svg>'])
(here/'compact-placement.svg').write_text('\n'.join(s)+'\n')
