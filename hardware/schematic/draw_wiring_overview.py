#!/usr/bin/env python3
"""Regenerate or check the single-sheet A1 bench wiring SVG (standard library only)."""
import argparse,csv
from collections import Counter,defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape,quoteattr
from draw import display_net, usb_pin_label

P=Path(__file__).resolve().parent
OUT=P/'00-wiring-overview.svg'
with (P/'netlist.csv').open(encoding='utf-8') as f:
    pins=list(csv.DictReader(f))
with (P/'bom.csv').open(encoding='utf-8') as f:
    parts={r['ref']:r for r in csv.DictReader(f)}
nets=defaultdict(list)
for row in pins:
    nets[row['net']].append(row)
W,H=2000,5160
ink='#172c43'; muted='#4b6076'; edge='#dbe4ec'; paper='#f0f4f7'
teal='#006e64'; blue='#245b96'; red='#a33c16'; purple='#63458b'
family='Noto Sans CJK SC, Microsoft YaHei, PingFang SC, sans-serif'
out=[]
def add(s):out.append(s)
def text(x,y,s,size=20,color=ink,bold=False):
    add(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" fill="{color}" font-weight="{700 if bold else 400}">{escape(str(s))}</text>')
def rect(x,y,w,h,fill='#fff',stroke=edge,r=12):
    add(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" fill="{fill}" stroke="{stroke}" />')
def line(x,y,X,Y,c=edge,w=2):
    add(f'<path d="M{x} {y}H{X}" stroke="{c}" stroke-width="{w}" />' if y==Y else f'<path d="M{x} {y}L{X} {Y}" stroke="{c}" stroke-width="{w}" />')
def dot(x,y,c,r=4):
    add(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{c}"/>')
def rev(r):
    return (r['ref'],r['pin'])
def key(r):
    ref,p=rev(r)
    return f'{ref}.{p}'
def chip(r):
    ref,p=rev(r)
    fn=usb_pin_label(r['function'])
    if ref in {'J1','J2','J3','J4'}:
        return f'{ref} '+{'DM':'D−','DP':'D+','V':'VBUS','G':'GND'}[p]
    if ref=='J5':
        return f'J5.{p} {fn.replace("D-","D−")}'
    if ref in ('J6',):
        return f'{ref} {p}'
    if ref in ('J7','J8') or ref.startswith('U'):
        return f'{ref}.{p} {fn.replace("D-","D−")}'
    return f'{ref}.{p}'
def attr(r):
    return ' '.join(f'data-{k}={quoteattr(r[k])}' for k in ('ref','pin','function','net'))
def showpin(x,y,r,short=False,size=19):
    add(f'<g {attr(r)}><title>{escape(chip(r)+" · "+display_net(r["net"] or "NC"))}</title>')
    text(x,y,key(r) if short else chip(r),size,ink,True)
    add('</g>')
titles={
'CTRL_DM':'CTRL  D−','CTRL_DP':'CTRL  D+','HID_DM':'HID  D−','HID_DP':'HID  D+',
'H1_DM':'HOST 1  D−','H1_DP':'HOST 1  D+','H2_DM':'HOST 2  D−','H2_DP':'HOST 2  D+',
'A_DM':'USB-A  D−','A_DP':'USB-A  D+',
}
# An explicit main route order is chosen for fly wiring. The remaining endpoints are branches, never series connections.
order={
 **{n:[f'J{i}',u] for i,u,p in [(1,'U2','CTRL'),(2,'U1','HID'),(3,'U3','H1'),(4,'U3','H2'),(5,'U3','A')] for n in [p+'_DM',p+'_DP']},
 'SPI_MISO':['U1','U2'],'SPI_MOSI':['U2','U1'],'SPI_NSS':['U2','U1'],'SPI_SCK':['U2','U1'],
 'OLED_SCL':['U2','J6'],'OLED_SDA':['U2','J6'],
 'CTRL_5V':['J1','J5'],
 'SW_SEL':['U2','U3'],'SW_OE_N':['U2','U3'],
 'DIO1':['U1','J7'],'DCK1':['U1','J7'],'RST1_N':['U1','J7'],
 'DIO2':['U2','J8'],'DCK2':['U2','J8'],'RST2_N':['U2','J8'],
}
def bynet(n):
    a=order[n]
    return sorted(nets[n],key=lambda r:(a.index(r['ref']) if r['ref'] in a else 3, r['ref'],r['pin']))
def panel(x,y,title,names,color):
    w=950; rh=47
    hh=88+rh*len(names)
    rect(x,y,w,hh)
    rect(x+16,y+14,7,29,color,color,2)
    text(x+34,y+39,title,26,ink,True)
    text(x+18,y+68,'网络 / 线名',16,muted,True)
    text(x+213,y+68,'主线 起点',16,muted,True)
    text(x+446,y+68,'主线 另一端',16,muted,True)
    text(x+676,y+68,'同网分支 · 并接',16,muted,True)
    for i,n in enumerate(names):
        top=y+77+rh*i
        rr=bynet(n)
        if i%2==0:rect(x+10,top,w-20,rh,'#f5f8fb','none',3)
        text(x+20,top+28,titles.get(n,n),18,color,True)
        showpin(x+212,top+28,rr[0])
        line(x+383,top+21,x+431,top+21,color,2.3)
        dot(x+383,top+21,color);dot(x+431,top+21,color)
        showpin(x+447,top+28,rr[1])
        if len(rr)>2:
            line(x+649,top+21,x+669,top+21,color,1.8)
            dot(x+649,top+21,color,3)
        for j,r in enumerate(rr[2:]):
            dx,dy=(j%3)*77,(j//3)*19
            showpin(x+676+dx,top+(23 if len(rr)>5 else 28)+dy,r,True,16)
    return hh
def grid(x,y,title,ns,color):
    w=950; cols=8
    hh=77+((len(ns)+cols-1)//cols)*34
    rect(x,y,w,hh)
    text(x+18,y+35,title,24,color,True)
    text(x+18,y+59,'本区所有节点同网；就近分支，勿串过元件。',16,muted)
    for i,r in enumerate(ns):
        dx,dy=18+(i%cols)*114,82+(i//cols)*34
        showpin(x+dx,y+dy,r,True,17)
    return hh
add(f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img" aria-labelledby="title desc">')
add('<title id="title">Simple KVM A1 双 CH32 台架飞线总图</title><desc id="desc">源自 A1 原理图逐针表，一张图汇总全部网络及不接端子。未实物验证。</desc>')
rect(0,0,W,H,paper,paper,0)
rect(28,24,1944,149,ink,ink,15)
text(52,61,'SIMPLE KVM   /   A1 BENCH WIRING',22,'#a7cbeb',True)
text(50,121,'双 CH32 飞线总图',50,'#fff',True)
text(750,118,'按网络逐行焊接   ·   27 个网络   ·   18 个不接端子',23,'#d9e6f2')
text(53,153,'U1 键鼠 USB + SPI 从机    /    U2 CTRL + SPI 主机 + OLED    /    U3 只切换外设 D±',20,'#dfebf5')
rect(28,185,1944,126,'#fff5eb','#edc9a9')
text(48,218,'先断电校线：J1 CTRL 是唯一 5 V 电源；J2 / J3 / J4 的 VBUS 全部悬空。',27,red,True)
text(48,254,'J1 VBUS 直连 J5.1，无跳线；USB-A 无板载限流或防反灌。用已确认的限流电源，勿将其他 VBUS 并入。',21,ink)
text(48,286,'USB D+ / D− 成对短接，本版不装数据线 ESD；3V3 与 5V 不混接。转接板需各自具备 CC1 / CC2 Rd，CC 不进主板。',21,ink)
x1,x2=28,1022
y1=y2=324
for title,ls,c in [
 ('01  USB 数据 · J1/J2 独立，J3/J4 ↔ J5 切换',list(titles),teal),
 ('02  两颗 CH32：SPI 与 OLED',['SPI_NSS','SPI_SCK','SPI_MOSI','SPI_MISO','OLED_SCL','OLED_SDA'],blue),
 ]:
    y1+=panel(x1,y1,title,ls,c)+12
for title,ls,c in [
 ('03  5 V 直供与 RS2227XN 选路',['CTRL_5V','SW_SEL','SW_OE_N'],red),
 ('04  WCH-LinkE 烧录与复位',['DIO1','DCK1','RST1_N','DIO2','DCK2','RST2_N'],blue),
 ]:
    y2+=panel(x2,y2,title,ls,c)+12
def note(x,y,title,lines,h):
    rect(x,y,950,h,'#f9fcff',edge)
    text(x+18,y+34,title,24,ink,True)
    for k,s in enumerate(lines):text(x+18,y+64+k*26,s,18,muted)
note(x1,y1,'容易看反的针脚 / 分支',[
 'J5 USB-A 母座：实物针号标在 USB 接口页第 2 页；外壳不计针。',
 'J1–J4 按丝印认脚，顺序看下方实物图；别照搬主板焊盘顺序。',
 'CTRL / HID 的 D+ 均直连对应 MCU，不再引出烧录支路。',
 'J6 按模块丝印接；已有 3V3 I²C 上拉时不重复装 R3、R4。',
 'U3.10 /OE 高＝两路断，低＝允许；R19 确保复位时拉高。',
 '默认 WCH-LinkE：J7 刷 U1、J8 刷 U2；J1 供电。',
 ],224)
note(x2,y2,'新版供电 / 数据接法',[
 'J1 VBUS 与 J5.1 常通，CTRL 上电后 USB-A 就有电。',
 '断开命令只拉高 U3 /OE，不会让 J5 掉电。',
 'U2 PB1 不接；不得把 5 V 引到 CH32 的 GPIO。',
 'J2 不检测主机供电。台架上只接已上电的目标主机。',
 ],180)
y=1510
assert y>=max(y1+224,y2)
grid(x1,y,'05  3V3 总线 · 只接 U4 稳压输出',nets['3V3'],red)
grid(x2,y,'06  GND 公共地 · 非隔离',nets['GND'],blue)
note(x1,1819,'焊前备料 · 电阻 / 电容',[
 'R1/R2/R5/R19/R20 = 10 kΩ；R3/R4 = 4.7 kΩ。',
 'J2 只接 D−、D+、GND；U1 PA2 不接。',
 'C1/C3/C5/C6 = 100 nF；C2/C4/C9/C10 = 1 µF。',
 'C7/C8 = 2.2 µF；去耦电容靠近对应电源脚。',
 'U4：TLV75533PDBVR（1FWF）；实测件 TLV75733PDBVR（1FKF）同脚位。',
 'SW2 / SW4 为常开独立复位；不装 BOOT 按键。',
 ],218)
rect(x2,1819,950,218)
text(x2+18,1853,'07  NC · 以下端子不接；未在此列出的外壳端子按实物另核',22,ink,True)
for i,r in enumerate(nets['']):
    showpin(x2+19+(i%6)*153,1893+(i//6)*37,r,True,18)
text(x2+18,2012,'J2.V / J3.V / J4.V 虽有焊盘，绝不能与彼此或其他 5 V 网短接。',19,red,True)
rect(28,2050,1944,278)
text(47,2087,'08  芯片针脚号方向  /  顶视，1 脚标记朝左上；以器件实物圆点 / 斜边为准',25,ink,True)
def package(x,y,title,N,labels):
    text(x,y,title,19,ink,True)
    bx=x+175; by=y+22; bw=102; step=14
    rect(bx,by,bw,N*step+12,'#eaf1f7',edge,7)
    dot(bx+14,by+15,red,4)
    for i in range(N):
        yy=by+13+i*step
        for s,num in [(0,i+1),(1,2*N-i)]:
            xx=bx if s==0 else bx+bw
            z=xx-15 if s==0 else xx+15
            line(min(xx,z),yy,max(xx,z),yy,red if num==1 else muted,1)
            text(x+2 if s==0 else z+8,yy+4,labels[num],12,red if num==1 else ink,num==1)
for x,ref,headline,N in [(54,'U1','U1 · CH32X033F8P6 · TSSOP-20',10),
                          (699,'U2','U2 · CH32X033F8P6 · TSSOP-20',10),
                          (1344,'U3','U3 · RS2227XN · MSOP-10',5)]:
    package(x,2125,headline,N,{int(r['pin']):f'{r["pin"]:>2}  {r["function"]}  '+(r['net'] or 'NC')
                                for r in pins if r['ref']==ref})
text(48,2362,'A1 台架图 · 只用于对照与接线，不是已验证成品。详见 hardware/schematic/README.md。',18,muted)
from draw_physical import physical_pages
for i,page_svg in enumerate(physical_pages((P/'netlist.csv').read_text(),(P/'bom.csv').read_text()).values()):
    inner=page_svg.split('>',1)[1].rsplit('</svg>',1)[0]
    add(f'<svg x="28" y="{2374+i*1376}" width="1944" height="1376" viewBox="0 0 2100 1485" xmlns:xlink="http://www.w3.org/1999/xlink">{inner}</svg>')
add('</svg>')
svg='\n'.join(out)+'\n'
def verify(data):
    root=ET.fromstring(data)
    keys=('ref','pin','function','net')
    actual=Counter(tuple(t.get('data-'+k) for k in keys) for t in root.iter() if t.get('data-ref'))
    expected=Counter(tuple(t[k] for k in keys) for t in pins)
    if actual!=expected:
        raise ValueError(f'SVG != netlist.csv; missing {expected-actual}; extra {actual-expected}')
    print(f'OK: {len(parts)} refs, {len(pins)} terminals, {len(nets)-1} nets, {len(nets[""])} NC.')
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--check',action='store_true')
    a=p.parse_args()
    if a.check:
        current=OUT.read_text(encoding='utf-8')
        verify(current)
        if current!=svg: raise ValueError('SVG not regenerated from current inputs')
    else:
        verify(svg)
        OUT.write_text(svg,encoding='utf-8')
