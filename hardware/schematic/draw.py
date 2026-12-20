#!/usr/bin/env python3
"""Simple KVM A1. One set of pin records generates the SVGs and CSVs.

python3 draw.py [--pdf]     # optional PDF: rsvg-convert >= 2.54
python3 draw.py --check     # independently check files, no writes
"""
import argparse
import base64
import csv
import io
import re
import subprocess
from collections import defaultdict
from pathlib import Path
from xml.etree import ElementTree as ET
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
W, H = 2100, 1485  # A3, 5 design units/mm
INK, BLUE, TEAL = '#132d49', '#135da4', '#007462'
MUTED, LIGHT, RED = '#536a7b', '#ccdae4', '#a33c16'
PAPER, WHITE, SOFT = '#fafcfd', '#ffffff', '#eaf2f8'
GND, VCC = 'GND', '3V3'
PAGES, PARTS, PINS = {}, {}, {}
FONT = "'Noto Sans CJK SC','Microsoft YaHei','PingFang SC',sans-serif"
MONO = "'DejaVu Sans Mono','Liberation Mono',monospace"
# Every terminal gets one record, including explicit no-connects ('').
def part(ref, value, pkg='', note=''):
    if ref in PARTS:
        raise ValueError('duplicate symbol ' + ref)
    PARTS[ref] = (str(pg), value, pkg, note)
    el.append('<g id="%s"><title>%s</title>' % (ref, escape(ref + ' ' + value)))

def end():
    el.append('</g>')

def txt(x,y,s,size=21,color=INK,anchor='start',bold=False,mono=False):
    family = MONO if mono else FONT
    el.append(f'<text x="{x}" y="{y}" font-family="{family}" font-size="{size}" '
              f'font-weight="{700 if bold else 400}" fill="{color}" text-anchor="{anchor}">{escape(str(s))}</text>')

def rect(x,y,w,h,bg=WHITE,stroke=LIGHT,r=7,sw=2):
    el.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="{r}" '
              f'fill="{bg}" stroke="{stroke}" stroke-width="{sw}"/>')

def line(x,y,u,v,color=INK,sw=2.4):
    el.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{color}" stroke-width="{sw}" />')

def dot(x,y,color=TEAL,r=4):
    el.append(f'<circle cx="{x}" cy="{y}" r="{r}" fill="{color}"/>')

def netcolor(n):
    if n == GND: return MUTED
    if n == VCC or n.endswith('_5V'): return RED
    if n.endswith(('_DM','_DP')): return TEAL
    return BLUE

def display_net(n):
    stem, sep, suffix = n.rpartition('_')
    if sep and stem in {'CTRL', 'HID', 'H1', 'H2', 'A'} and suffix in {'DP', 'DM'}:
        stem = {'H1':'HOST 1','H2':'HOST 2','A':'USB-A'}.get(stem, stem)
        return stem + (' D+' if suffix == 'DP' else ' D−')
    return n

def net(x,y,n,anchor='start',size=20):
    txt(x,y,display_net(n),size,netcolor(n),anchor,True,True)

def terminal(ref,pin,name,n,x,y):
    k=ref,str(pin)
    if k in PINS: raise ValueError('duplicate pin '+repr(k))
    PINS[k]=name,n
    el.append(f'<circle id="{ref}-{pin}" data-pin={quoteattr(str(pin))} data-ref="{ref}" '
              f'data-net={quoteattr(n)} data-function={quoteattr(name)} cx="{x}" cy="{y}" r="3.5" '
              f'fill="{netcolor(n) if n else MUTED}"/>')

def page(number,slug,title,sub):
    global pg,el
    pg=number
    el=[]
    PAGES[f'{number:02d}-{slug}.svg']=el
    el.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="420mm" height="297mm" viewBox="0 0 {W} {H}" '
              f'role="img" aria-label={quoteattr(title)}><title>{escape(title)}</title>')
    rect(0,0,W,H,PAPER,PAPER,0,0)
    line(60,34,2040,34,INK,4)
    txt(61,76,'SIMPLE  KVM     /     A1     +     ELECTRICAL',21,BLUE,bold=True,mono=True)
    txt(61,138,title,43,INK,bold=True)
    txt(625,137,sub,23,MUTED)
    txt(2039,83,f'{pg:02d}  /  06',36,INK,'end',True,True)
    txt(2039,137,'设计稿 · 未实测 · 禁止直接投板',21,RED,'end',True)
    line(60,1410,2040,1410,INK)
    txt(60,1453,'同名网络跨页相连   /   叉号表示不接   /   芯片为元件顶视；模块、接口、按键及板上焊盘见第 5、6 页。',20,MUTED)
    txt(2038,1453,'simple-kvm   /   hardware/schematic   /   A1',19,INK,'end',True,True)

def group(x,y,w,h,title):
    rect(x,y,w,h)
    line(x+22,y+21,x+22,y+44,TEAL,6)
    txt(x+40,y+42,title,24,INK,bold=True)

def ic(ref,value,pkg,x,y,w,h,title='',note='',size=21):
    part(ref,value,pkg,note)
    rect(x,y,w,h,'#f2f7fb',INK,5,2.7)
    rect(x+1,y+1,w-2,46,INK,INK,3,0)
    txt(x+15,y+32,ref,22,WHITE,bold=True,mono=True)
    txt(x+w-15,y+32,title or value,size,WHITE,'end',True)

def usb_pin_label(value):
    # Rendering only: the physical pin and internal net identifiers are unchanged.
    return {'DM':'D−', 'DP':'D+', '-D':'D−', '+D':'D+', 'D-':'D−',
            'PC16/DM':'PC16/D−', 'PC17/DP':'PC17/D+'}.get(str(value), str(value))

def pin(ref,p,name,n,x,y,side,label=True,stub=53,sz=20):
    """At symbol boundary (x,y); side=-1 left, +1 right."""
    outer='end' if side < 0 else 'start'
    inner='start' if side < 0 else 'end'
    if not (ref in {'J1','J2','J3','J4'} and p in {'DM','DP'}):
        txt(x-side*12,y+6,usb_pin_label(p),18,MUTED,inner,False,True)
    txt(x-side*53,y+7,usb_pin_label(name),sz,INK,inner,True,True)
    terminal(ref,p,name or str(p),n,x,y)
    if not n:
        u=x+side*21
        line(x,y,u,y,MUTED)
        line(u-6,y-6,u+6,y+6,MUTED)
        line(u-6,y+6,u+6,y-6,MUTED)
    elif label:
        u=x+side*stub
        line(x,y,u,y,netcolor(n))
        net(u+side*10,y+7,n,outer)

def passive(ref,kind,value,a,b,cx,y,*,note='',label=True,lead=95,dy=0):
    """Two-pin IEC symbol with leads. If label=False caller draws continuations."""
    iscap=kind=='C'
    isjp=kind=='SJ'
    part(ref,value,{'R':'R','C':'C','SJ':'solder bridge'}[kind],note)
    half=7 if iscap else 36
    line(cx-lead,y,cx-half,y,netcolor(a))
    line(cx+half,y,cx+lead,y,netcolor(b))
    if iscap:
        for dx in (-7,7): line(cx+dx,y-16,cx+dx,y+16,INK,4)
    elif isjp:
        for dx in (-36,36): dot(cx+dx,y,INK,6)
        line(cx-36,y,cx+18,y-20,INK,3)
    else:
        rect(cx-36,y-8,72,16,WHITE,INK,0,2.5)
    terminal(ref,1,kind+'1',a,cx-half,y)
    terminal(ref,2,kind+'2',b,cx+half,y)
    txt(cx,y-(25 if iscap or isjp else 17)+dy,ref+'  '+value,18,INK,'middle',True)
    if label:
        net(cx-lead-10,y+7,a,'end',19)
        net(cx+lead+10,y+7,b,'start',19)
    end()

def res(ref,v,a,b,x,y,**kw): passive(ref,'R',v,a,b,x,y,**kw)
def cap(ref,v,a,x,y,**kw): passive(ref,'C',v,a,GND,x,y,**kw)
def notes(x,y,lines,dy=34,size=21,color=MUTED):
    for i,t in enumerate(lines):
        txt(x,y+dy*i,t,size,color)

def logic():
    page(1,'logic','双 MCU、SPI 与显示','键鼠输出与控制各走一组 USB 2.0 数据线。')
    group(60,175,1980,657,'01A    共用 3.3 V 逻辑域     /     U1 为从机，U2 为主机')
    names={1:'PA6',2:'PA7',3:'PB1',4:'PB7/RST',5:'PC16/DM',6:'PC17/DP',
           7:'GND',8:'PC18/DIO',9:'VDD',10:'PA9',11:'PA11',12:'PA10',
           13:'PC3',14:'PA0',15:'PA1',16:'PA2',17:'PA3',18:'PC19/DCK',19:'PA4',20:'PA5'}
    spi={19:'SPI_NSS',20:'SPI_SCK',2:'SPI_MOSI',1:'SPI_MISO'}
    for i,x in [(1,339),(2,1329)]:
        ref=f'U{i}'
        n=dict(spi)
        n.update({4:f'RST{i}_N',7:GND,8:f'DIO{i}',9:VCC,18:f'DCK{i}'})
        if i==1:
            n.update({5:'HID_DM',6:'HID_DP'})
        else:
            n.update({5:'CTRL_DM',6:'CTRL_DP',11:'OLED_SDA',
                      12:'OLED_SCL',14:'SW_SEL',15:'SW_OE_N'})
        ic(ref,'CH32X033F8P6','TSSOP20',x,256,432,522,
           'CH32X033F8P6   /   '+('HID' if i==1 else 'CTRL'))
        dot(x+28,317,RED,5)
        txt(x+43,323,'顶视 · 1 脚',17,MUTED)
        for side,ps in ((-1,range(1,11)),(1,range(20,10,-1))):
            for row,p in enumerate(ps):
                pin(ref,p,names[p],n.get(p,''),x+(432 if side>0 else 0),353+44*row,side)
        end()
    txt(1050,485,'SPI 同名网直连',20,MUTED,'middle',True)
    txt(1050,521,'Mode 0 / MSB first / 12 B',17,MUTED,'middle',mono=True)
    txt(1050,554,'NSS 闲置高；MISO 未选中时高阻',15,MUTED,'middle')
    txt(1050,809,'PA7 与 PB0 共用焊脚 2，不另接 PB0。PB7 复位功能须核对选项字节；调试口仅作电压参考，禁止向 3V3 注电。',20,MUTED,'middle')
    for i,x in [(1,60),(2,1400)]:
        group(x,853,640,523,f'01{["B","D"][i-1]}    U{i} 调试、复位与去耦')
        ref=f'J{i+6}'
        ic(ref,'WCH debug','5 test pads',x+67,920,268,237,'WCH-LinkE','自定测试点顺序，VTREF 只检测')
        for j,(f,n) in enumerate([('VTREF',VCC),('GND',GND),('DIO',f'DIO{i}'),('DCK',f'DCK{i}'),('/RST',f'RST{i}_N')]):
            pin(ref,j+1,f,n,x+335,993+35*j,1)
        end()
        res(f'R{i}','10k',VCC,f'RST{i}_N',x+307,1204)
        cap(f'C{2*i-1}','100nF',VCC,x+307,1272,note=f'U{i} pin 9，近端')
        cap(f'C{2*i}','1µF',VCC,x+307,1340,note=f'U{i} 本地')
    group(720,853,660,523,'01C    OLED 与总线默认状态')
    ic('J6','SSD1306 128x32','I2C module',776,920,276,207,'I²C · 128×32','按丝印接线；逻辑名不代表焊盘顺序')
    for j,(p,n) in enumerate([('GND',GND),('VCC',VCC),('SCL','OLED_SCL'),('SDA','OLED_SDA')]):
        pin('J6',p,'',n,1052,993+35*j,1)
    end()
    for i,n in [(3,'OLED_SCL'),(4,'OLED_SDA')]:
        res(f'R{i}','4.7k *',VCC,n,1024,1176+(i-3)*51,note='模块已上拉至 3V3 则不重复装；确认总线上升时间')
    res('R5','10k',VCC,'SPI_NSS',1024,1278)
    cap('C5','100nF',VCC,1024,1340,note='J6 近端')
    txt(1050,1401,'* OLED 电源与上拉仅 3.3 V；按模块丝印连接，若已有合适的上拉，R3/R4 不装。',18,MUTED,'middle')

def usb():
    page(2,'usb','USB 接口与复用开关','四个 USB-C 上行；仅 J5 为 USB-A 外设母座。')
    ports=[('CTRL','控制电脑 → U2','J1 给逻辑供电'),('HID','目标电脑 → U1','VBUS 不接'),
           ('H1','HOST 1 → U3 通道 1','VBUS 不接'),('H2','HOST 2 → U3 通道 2','VBUS 不接')]
    for i,(p,dest,supply) in enumerate(ports,1):
        x=60+((i-1)%2)*1000
        y=174+((i-1)//2)*376
        group(x,y,980,359,f'02{"ABCD"[i-1]}    {dest}    /    {supply}')
        j=f'J{i}'
        ic(j,'USB-C 2.0 UFP','USB2.0 4-wire breakout',x+25,y+63,255,279,'Type-C 母座',
           '主板只接 VBUS、D−、D+、GND；CC 只在转接小板上处理')
        for k,(ps,f,n) in enumerate(list(reversed([('V','VBUS',p+'_5V' if i==1 else ''),('DM','-D',p+'_DM'),('DP','+D',p+'_DP'),
                                     ('G','GND',GND)]))):
            yy=y+133+k*38
            pin(j,ps,f,n,x+280,yy,1,False)
            if not n: continue
            if ps=='V':
                line(x+280,yy,x+385,yy,RED)
                net(x+400,yy+7,n)
            elif k<4:
                line(x+280,yy,x+430,yy,netcolor(n))
                net(x+445,yy+7,n)
        end()
        txt(x+327,y+298,'转接板：CC1、CC2 各通过独立 5.1 kΩ Rd 接地',19,MUTED,'start',True)
        txt(x+327,y+326,'CC 不引到主板；装机前验证 C 对 C 正反插',18,MUTED)
    txt(1100,545,'J2 仅 D− / D+ / GND；CTRL 上电后不检测目标主机 VBUS。',18,RED)
    group(60,927,1980,452,'02E    外设数据切换    /    /OE 拉高断开，拉低时 S=0 接 HOST 1、S=1 接 HOST 2')
    ic('J5','USB-A peripheral','Type-A receptacle',93,1012,261,281,'外设母座','1 VBUS, 2 D−, 3 D+, 4 GND；按实物核对焊盘朝向')
    for k,(f,n) in enumerate([('VBUS','CTRL_5V'),('D-','A_DM'),('D+','A_DP'),('GND',GND)]):
        pin('J5',k+1,f,n,354,1103+k*51,1)
    end()
    ic('U3','RS2227XN','MSOP10',777,1012,391,326,'RS2227XN · MSOP10')
    dot(805,1079,RED,5)
    txt(820,1085,'顶视 · 1 脚',17,MUTED)
    for k,(l,r) in enumerate(zip([(1,'V+',VCC),(2,'S','SW_SEL'),(3,'D+','A_DP'),(4,'D-','A_DM'),(5,'GND',GND)],
                                  [(10,'/OE','SW_OE_N'),(9,'HSD2+','H2_DP'),(8,'HSD2-','H2_DM'),
                                   (7,'HSD1+','H1_DP'),(6,'HSD1-','H1_DM')])):
        yy=1103+51*k
        pin('U3',*l,777,yy,-1)
        pin('U3',*r,1168,yy,1)
    end()
    rect(1460,998,548,264,SOFT,TEAL,8,1.8)
    txt(1477,1025,'J5 · USB-A 母座实物（正对插入口）',21,INK,bold=True)
    photo = base64.b64encode((HERE.parent/'components'/'USBA母座.jpg').read_bytes()).decode('ascii')
    # A viewport crops the front-view tile without mirroring or editing the reference photo.
    el.append('<svg x="1519" y="1034" width="420" height="154" viewBox="35 554 136 50" overflow="hidden">')
    el.append(f'<image x="0" y="0" width="405" height="797" xmlns:xlink="http://www.w3.org/1999/xlink" xlink:href="data:image/jpeg;base64,{photo}"/>')
    el.append('</svg>')
    for x, label, color in [(1604,'4 GND',INK),(1694,'3 D+',TEAL),(1783,'2 D−',TEAL),(1870,'1 VBUS',RED)]:
        line(x,1150,x,1202,WHITE,5)
        line(x,1150,x,1202,color,2.4)
        txt(x,1222,label,17,color,'middle',True,True)
    txt(1477,1247,'白色舌片在下。尾部焊脚上电前用万用表逐针对应。',17,MUTED)
    notes(1472,1290,['D± 按图直接连接；本版不加数据线 ESD 阵列。','HSD 掉电漏电须实测，不假设高阻。','U3 去耦及 /OE 上拉见第 3 页。'],37,19)
    txt(1050,1402,'Type-C 的 A6/B6 同为 D+，A7/B7 同为 D−。小板只引出四焊盘，CC 与正反插的连通性必须另验。',18,MUTED,'middle')

def power():
    page(3,'power','电源与开关控制','J1 单独给逻辑供电。J5 直连 J1 的 5 V；J2、J3、J4 的 VBUS 不并入。')
    group(60,174,967,493,'03A    J1 → 全板逻辑    /    仅 5 V，不协商 PD')
    ic('U4','TLV75533PDBVR','SOT23-5 DBV',362,252,386,239,'TLV75533P · DBV','3.3 V 输出，检查热耗散及电容降额')
    # DBV top-view pin order. Do not change the pin-to-net mapping.
    el.append(f'<circle cx="390" cy="319" r="5" fill="{INK}"/>')
    txt(407,325,'DBV 顶视 · 1 脚方向',17,MUTED)
    for i,(p,f,n) in enumerate([(1,'IN','CTRL_5V'),(2,'GND',GND),(3,'EN','CTRL_5V')]):
        pin('U4',p,f,n,362,342+53*i,-1)
    pin('U4',5,'OUT',VCC,748,342,1)
    pin('U4',4,'NC','',748,448,1)
    end()
    txt(552,478,'同脚位实物：TLV75733PDBVR · 1FKF',16,MUTED,'middle')
    cap('C7','2.2µF','CTRL_5V',546,554,note='U4 IN 近端；有效容值 ≥1µF')
    cap('C8','2.2µF',VCC,546,626,note='U4 OUT 近端；有效容值 ≥1µF')
    group(1045,174,995,493,'03B    J1 → J5    /    CTRL 5 V 直供 USB-A')
    net(1102,291,'CTRL_5V')
    txt(1110,337,'J1 VBUS 与 J5.1 VBUS 为同一网络。',26,INK,bold=True)
    notes(1110,402,['不经开关芯片，不设跳线。断开数据不等于 USB-A 掉电。',
                   '本板无独立 USB-A 限流和防反灌；仅用已确认的限流台架电源。'],40,21)
    cap('C9','1µF','CTRL_5V',1310,554,note='CTRL 5V 支路去耦')
    cap('C10','1µF','CTRL_5V',1777,554,note='J5 近端台架去耦，储能与浪涌未验证')
    group(60,687,1980,512,'03C    U2 PA1 直连 U3 /OE    /    R19 上拉，复位默认断开数据')
    res('R19','10k',VCC,'SW_OE_N',540,833,note='U2 PA1 / U3 /OE 共用复位上拉')
    res('R20','10k','SW_SEL',GND,540,964,note='U3 S 默认通道 1，不代表已开启')
    cap('C6','100nF',VCC,540,1095,note='U3 pin 1 近端')
    notes(1110,829,['U2.15 PA1 → U3.10 /OE：高＝断开；低＝允许。',
                    'U2.14 PA0 → U3.2 S：0 选 HOST 1；1 选 HOST 2。',
                    '先断后接；PB1 悬空，不再有外设路径许可输入。'],62,25)
    rect(60,1222,1980,155,'#fff5ec','#ebcbb7')
    txt(91,1262,'J5 与逻辑共占 CTRL 供电预算；数据断开时 VBUS 仍带电。',24,RED,bold=True)
    notes(91,1304,['接入外设前实测板载及外设总电流、启动浪涌、线损及挂起。',
                   'J3/J4 的 VBUS 各自悬空，禁止回接本板 5 V；不接可能从 USB-A VBUS 反向送电的外设。'],39,21,INK)

def momentary(ref, value, a, b, cx, y, note):
    part(ref, value, 'momentary normally open', note)
    terminal(ref, 1, 'NO1', a, cx-28, y)
    terminal(ref, 2, 'NO2', b, cx+28, y)
    line(cx-103,y,cx-28,y,netcolor(a))
    line(cx+28,y,cx+103,y,netcolor(b))
    line(cx-28,y,cx+14,y-24,INK,3)
    net(cx-111,y+7,a,'end')
    net(cx+111,y+7,b)
    txt(cx,y-36,ref+' '+value,19,INK,'middle',True)
    end()

def programming():
    page(4,'wch-linke','WCH-LinkE 烧录与独立复位','仅用 WCH-LinkRV · J7 刷 U1、J8 刷 U2 · J1 CTRL 给板供电。')
    for i,y in [(1,180),(2,765)]:
        group(60,y,1980,530,f'04{chr(64+i)}    U{i} 烧录与单独复位  /  J{i+6}')
        momentary(f'SW{2*i}',f'RESET{i}',f'RST{i}_N',GND,535,y+170,
                  '默认开路；独立复位，冷上电可作兜底')
        notes(93,y+287,[f'J{i+6}.2 GND → GND；.3 DIO（PC18）→ SWDIO/TMS；.4 DCK（PC19）→ SWCLK/TCK。',
              f'J{i+6}.1 VTREF 仅测量；.5 /RST 默认不接。J1 CTRL 供电，烧录器 3V3 / 5V 均不接。',
              f'下载完整镜像：{"u1-hid.hex" if i==1 else "u2-controller.hex"}。逐颗下载并校验；不需要 BOOT 按键。'],
              53,22)

def outputs():
    """The output files are generated only after the electrical invariants pass."""
    out={}
    for name,elements in PAGES.items():
        out[name]='\n'.join(elements+['</svg>',''])
    def csv_text(rows):
        buf=io.StringIO(newline='')
        csv.writer(buf,lineterminator='\n').writerows(rows)
        return buf.getvalue()
    def order(s):
        return tuple((1,int(t)) if t.isdigit() else (0,t) for t in re.split('([0-9]+)',s))
    out['netlist.csv']=csv_text([['ref','pin','function','net','sheet']]+[
        (r,p,*PINS[r,p],PARTS[r][0]) for r,p in sorted(PINS,key=lambda rp:(order(rp[0]),order(rp[1])))])
    out['bom.csv']=csv_text([['ref','value','type_or_package','sheet','note']]+[
        (r,v,p,s,n) for r in sorted(PARTS,key=order) for s,v,p,n in [PARTS[r]]])
    return out

def verify(files):
    """Checks of the emitted documents, separate from the drawing primitives.

    Not a PCB ERC, signal-integrity simulation, or electrical safety approval.
    """
    def require(ok,reason):
        if not ok: raise ValueError(reason)
    observed={}
    parts=set()
    for name,svg in files.items():
        if not name.endswith('.svg'): continue
        root=ET.fromstring(svg)
        for g in root.findall('.//{*}g'):
            r=g.attrib['id']
            require(r not in parts,'duplicate reference '+r)
            parts.add(r)
            for c in g.findall('.//{*}circle[@data-pin]'):
                a=c.attrib
                key=(r,a['data-pin'])
                require(r==a['data-ref'] and key not in observed,'terminal mismatch '+str(key))
                observed[key]=(a['data-function'],a['data-net'],str(int(name[:2])))
    records=list(csv.DictReader(io.StringIO(files['netlist.csv'])))
    table={(row['ref'],row['pin']):(row['function'],row['net'],row['sheet']) for row in records}
    require(observed==table and len(table)==len(records),'SVG terminal data / CSV mismatch')
    bom=list(csv.DictReader(io.StringIO(files['bom.csv'])))
    require({r['ref'] for r in bom}==parts and len(bom)==len(parts),'BOM mismatch')
    nets=defaultdict(set)
    for (r,p),(_,n,_) in table.items():
        if n: nets[n].add(r+'.'+p)
    require(all(len(v)>=2 for v in nets.values()),'dangling net: '+str([n for n,v in nets.items() if len(v)<2]))
    def check(ref,expected):
        actual={p:n for (r,p),(_,n,_) in table.items() if r==ref}
        desired=({str(k):v for k,v in expected.items()} if isinstance(expected,dict) else
                 {str(k+1):v for k,v in enumerate(expected)})
        require(actual==desired,ref+' wrong pins: '+repr(actual))
    check('U1',['SPI_MISO','SPI_MOSI','','RST1_N','HID_DM','HID_DP',GND,'DIO1',VCC,'','','','','','','','','DCK1','SPI_NSS','SPI_SCK'])
    check('U2',['SPI_MISO','SPI_MOSI','','RST2_N','CTRL_DM','CTRL_DP',GND,'DIO2',VCC,'','OLED_SDA','OLED_SCL','','SW_SEL','SW_OE_N','','','DCK2','SPI_NSS','SPI_SCK'])
    check('U3',[VCC,'SW_SEL','A_DP','A_DM',GND,'H1_DM','H1_DP','H2_DM','H2_DP','SW_OE_N'])
    check('U4',['CTRL_5V',GND,'CTRL_5V','',VCC])
    check('J5',['CTRL_5V','A_DM','A_DP',GND])
    check('J6',{'VCC':VCC,'GND':GND,'SCL':'OLED_SCL','SDA':'OLED_SDA'})
    for i in (1,2):
        check(f'J{i+6}',[VCC,GND,f'DIO{i}',f'DCK{i}',f'RST{i}_N'])
    require(not parts.intersection({f'D{i}' for i in range(1,6)}), 'USB ESD arrays must be absent')
    for i,p in enumerate(('CTRL','HID','H1','H2','A'),1):
        for d in ('_DP','_DM'):
            taps=2
            require(len(nets[p+d])==taps,'data pair has unexpected tap '+p+d)
        if i==5: continue
        check(f'J{i}',{'V':p+'_5V' if i==1 else '','DM':p+'_DM','DP':p+'_DP','G':GND})
    require(not parts.intersection({'U6','U7','C12','C15','R21','R22','U8','U9','C13','C14','R23','R24','R25','R26'}),
            'unexpected VBUS detection components')
    require(not any(n.startswith(('H1_','H2_')) and not n.endswith(('_DM','_DP')) for n in nets),
            'unexpected HOST presence or VBUS nets')
    require(not any(n.endswith(('_CC1','_CC2')) for n in nets),'unexpected CC net on mainboard')
    require(not parts.intersection({f'R{i}' for i in range(6,14)}),'unexpected CC termination on mainboard')
    require(not parts.intersection({'U5','U10','SJ1','R14','R15','R16','R17','R18','C11'}), 'unexpected removed hardware')
    require(nets['CTRL_5V']=={'J1.V','J5.1','U4.1','U4.3','C7.1','C9.1','C10.1'}, 'unexpected CTRL-to-J5 supply path')
    require(nets['SW_OE_N']=={'U2.15','U3.10','R19.2'}, 'unexpected switch enable wiring')
    for i,(a,b) in enumerate([(VCC,'RST1_N'),(VCC,'RST2_N'),(VCC,'OLED_SCL'),(VCC,'OLED_SDA'),(VCC,'SPI_NSS')],1):
        check('R'+str(i),[a,b])
    check('R19',[VCC,'SW_OE_N'])
    check('R20',['SW_SEL',GND])
    require(PARTS['R19'][1]=='10k','unsafe /OE reset pull-up')
    require(not parts.intersection({'R27','R28','SW1','SW3'}), 'unexpected USB ISP components')
    require(not any(n.startswith('ISP') for n in nets), 'unexpected ISP net')
    for i in (1,2):
        check('SW'+str(2*i),[f'RST{i}_N',GND])
    require(nets['HID_DP']=={'J2.DP','U1.6'},'unexpected HID data tap')
    require(nets['CTRL_DP']=={'J1.DP','U2.6'},'unexpected CTRL data tap')
    print(f'OK: {len(PAGES)} sheets, {len(parts)} references, {len(observed)} terminals, {len(nets)} nets. Design checks only.')

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--pdf',action='store_true',help='also render six-page PDF with rsvg-convert')
    mode.add_argument('--check-electrical',action='store_true',help='check SVG/CSV without derived PCB pad pages')
    mode.add_argument('--electrical-only',action='store_true',help='only generate electrical SVG/CSV before rebuilding PCB')
    mode.add_argument('--check',action='store_true',help='verify current SVGs and CSVs without writing')
    args=parser.parse_args()
    logic(); usb(); power(); programming()
    generated=outputs()
    from draw_physical import physical_pages
    physical={} if args.check_electrical or args.electrical_only else physical_pages(generated['netlist.csv'],generated['bom.csv'])
    if args.check or args.check_electrical:
        for name,value in physical.items():
            if (HERE/name).read_text(encoding='utf-8')!=value: raise ValueError(name+': regenerate physical page')
        files={name:(HERE/name).read_text(encoding='utf-8') for name in generated}
        verify(files)
        for name,value in generated.items():
            if files[name]!=value: raise ValueError(name+': generated file does not match draw.py')
        print('On-disk SVG/CSV synchronized with draw.py.')
        return
    verify(generated)
    for name,value in (generated | physical).items():
        (HERE/name).write_text(value,encoding='utf-8')
    if args.pdf:
        result=subprocess.run(['rsvg-convert','--format=pdf',*PAGES,*physical],cwd=HERE,stdout=subprocess.PIPE,check=True)
        if not result.stdout.startswith(b'%PDF-'): raise ValueError('not a PDF')
        (HERE/'simple-kvm.pdf').write_bytes(result.stdout)

if __name__=='__main__':
    main()
