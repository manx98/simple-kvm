"""Physical reference pages. Board pad positions come from the active 44x23 PCB."""
import base64
import csv
import io
import json
import re
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

HERE = Path(__file__).resolve().parent
BOARD = HERE.parent/'PCB'/'TwoLayer-44x23'/'compact-geometry.json'
WIDTH, HEIGHT = 2100, 1485
INK, MUTED, BLUE, RED, EDGE = '#132d49', '#536a7b', '#135da4', '#a33c16', '#ccdae4'
FONT = 'Noto Sans CJK SC, Microsoft YaHei, sans-serif'

class Sheet:
    def __init__(self, num, title, subtitle):
        self.s = [f'<svg xmlns="http://www.w3.org/2000/svg" xmlns:xlink="http://www.w3.org/1999/xlink" width="420mm" height="297mm" viewBox="0 0 {WIDTH} {HEIGHT}"><title>{escape(title)}</title>']
        self.box(0,0,WIDTH,HEIGHT,'#fafcfd','none',0)
        self.line(60,34,2040,34,INK,4)
        self.text(60,76,'SIMPLE KVM A1  /  PHYSICAL PIN REFERENCE',22,BLUE,bold=True)
        self.text(60,137,title,43,bold=True)
        self.text(2039,82,f'{num:02d} / 06',36,anchor='end',bold=True)
        self.text(2039,137,subtitle,23,MUTED,'end')
        self.line(60,1410,2040,1410,INK)
        self.text(60,1453,'实物上电前用万用表核对。看底面时为镜像，不按顶视图直接认脚。',20,RED)
    def text(self,x,y,s,size=22,color=INK,anchor='start',bold=False):
        self.s.append(f'<text x="{x}" y="{y}" font-family="{FONT}" font-size="{size}" fill="{color}" font-weight="{700 if bold else 400}" text-anchor="{anchor}">{escape(str(s))}</text>')
    def box(self,x,y,w,h,fill='#fff',stroke=EDGE,rad=8,extra=''):
        self.s.append(f'<rect x="{x:.2f}" y="{y:.2f}" width="{w:.2f}" height="{h:.2f}" rx="{rad}" fill="{fill}" stroke="{stroke}" {extra}/>')
    def line(self,x,y,u,v,color=INK,w=2):
        self.s.append(f'<line x1="{x}" y1="{y}" x2="{u}" y2="{v}" stroke="{color}" stroke-width="{w}"/>')
    def photo(self,filename,x,y,w,h,crop=None,rotate=False):
        mime='png' if filename.endswith('.png') else 'jpeg'
        raw=base64.b64encode((HERE.parent/'components'/filename).read_bytes()).decode()
        rx,ry=x+w/2,y+h/2
        if crop:
            iw,ih,view=crop
            vx,vy,vw,vh=map(float,view.split())
            rx,ry=vx+vw/2,vy+vh/2
            self.s.append(f'<svg x="{x}" y="{y}" width="{w}" height="{h}" viewBox="{view}" overflow="hidden">')
            x,y,w,h=0,0,iw,ih
        xf=f'transform="rotate(180 {rx} {ry})"' if rotate else ''
        self.s.append(f'<image x="{x}" y="{y}" width="{w}" height="{h}" {xf} xlink:href="data:image/{mime};base64,{raw}"/>')
        if crop: self.s.append('</svg>')
    def panel(self,x,y,w,h,title):
        self.box(x,y,w,h)
        self.text(x+22,y+43,title,26,BLUE,bold=True)
    def finish(self):
        return '\n'.join(self.s+['</svg>',''])

def module_page():
    p=Sheet(5,'台架模块与连接器 · 实物方向','此页看实物；第 6 页看 PCB 焊盘。两者排针顺序不一定相同。')
    p.panel(60,170,980,565,'J1–J4  USB-C 转接小板 · 照片型号')
    p.photo('TYPE-C母座.jpg',75,235,420,385)
    p.box(655,280,110,255,'#edf3f8')
    p.box(765,316,190,183,'#cbd7e0')
    p.text(860,411,'插口朝右 →',21,anchor='middle',bold=True)
    for i,(pin,name) in enumerate([('G','GND'),('+D','D+'),('−D','D−'),('V','VBUS')]):
        y=316+i*63
        p.box(666,y-15,32,29,'#fff',BLUE,6)
        p.line(642,y,665,y,BLUE)
        p.text(628,y+7,pin+'  =  '+name,23,anchor='end',bold=True)
    p.text(82,664,'看有 USB-C 金属座和丝印的一面，焊孔在左，插口在右。',21)
    p.text(82,701,'从上到下 GND / D+ / D− / VBUS；J2、J3、J4 的 VBUS 不接。',20,RED)

    p.panel(1060,170,980,565,'U3  RS2227XN 转接板 · 照片旋转 180°（未镜像）')
    p.photo('RS2227XN.png',1390,242,316,368,(423,487,'18 63 266 339'),True)
    lf=['1  V+','2  S','3  D+','4  D−','5  GND']
    rt=['10  /OE','9  HSD2+','8  HSD2−','7  HSD1+','6  HSD1−']
    for i in range(5):
        y=261+80*i
        p.line(1354,y,1406,y,BLUE)
        p.line(1690,y,1740,y,BLUE)
        p.text(1340,y+7,lf[i],22,RED if i==0 else INK,'end',True)
        p.text(1754,y+7,rt[i],22,INK,bold=True)
    p.text(1082,664,'从元件面看，把板上方形 1 脚焊孔转到左上。',21)
    p.text(1082,701,'转接板如与照片不同，断电逐孔量到芯片引脚后再接。',20,RED)

    p.panel(60,755,980,607,'J5  USB-A 母座 · 正对插入口，白色舌片在下')
    p.photo('USBA母座.jpg',185,849,700,257,(405,797,'35 554 136 50'))
    for x,name in zip([327,477,625,770],['4 GND','3 D+','2 D−','1 VBUS']):
        p.line(x,1020,x,1130,RED if x==770 else BLUE,3)
        p.text(x,1165,name,24,anchor='middle',bold=True)
    p.text(82,1245,'以上是正面触点，不是尾部焊脚视图。',23,RED,bold=True)
    p.text(82,1284,'尾部四脚请逐一与前面触点量通断，再贴上 1–4 标记。',21)
    p.text(82,1321,'金属外壳脚不是第 5 个信号脚。',21)

    p.panel(1060,755,980,607,'J6 OLED / SW2 / SW4 · 型号未锁定，按实物确认')
    p.photo('SSD1306_IIC驱动128x32白色单色OLED屏.png',1098,819,285,309)
    p.text(1410,858,'OLED 尺寸图只有孔位，没有引脚丝印。',22,RED,bold=True)
    for i,(a,b) in enumerate([('GND','GND'),('VCC / VDD','3V3'),('SCL / SCK','OLED_SCL'),('SDA','OLED_SDA')]):
        p.text(1410,912+46*i,a+'  →  '+b,22)
    p.text(1410,1102,'这不是模块孔位顺序；以实物丝印为准。',20,MUTED)
    p.line(1082,1148,2018,1148,EDGE)
    p.text(1082,1191,'按键：PCB 候选为两焊端常开件；散装四脚件不可套用。',22,bold=True)
    p.text(1082,1233,'断电用通断档找出两组常通脚，各取一组中的一脚；',21)
    p.text(1082,1274,'两组之间应为松开不通、按下导通。无极性，不靠外形猜。',21)
    p.text(1082,1316,'J7/J8 主板实装焊盘在第 6 页，不是烧录器插头线序。',21,BLUE)
    return p.finish()

def board_page(netlist,bom):
    net={(r['ref'],r['pin']):r['net'] for r in csv.DictReader(io.StringIO(netlist))}
    parts={r['ref']:r for r in csv.DictReader(io.StringIO(bom))}
    footprints=json.loads(BOARD.read_text())['footprints']
    if {f['ref'] for f in footprints} != parts.keys():
        raise ValueError('footprint references differ from BOM')
    actual={}
    for f in footprints:
        for pad in f['pads']:
            k=f['ref'],pad['num']
            if k in actual: raise ValueError(f'duplicate PCB pad {k}')
            actual[k]='' if pad['net']=='NC' else pad['net']
    if actual!=net: raise ValueError(f'PCB pad/net mismatch: {actual.items() ^ net.items()}')
    p=Sheet(6,'全部位号 PCB 焊盘 · 元件面顶视','44×23 mm 双层板；各框保持 PCB 安装朝向，非实物尺寸。')
    order=lambda f: ('UJCRS'.index(f['ref'][0]),int(re.search(r'\d+$', f['ref'])[0]))
    for i,f in enumerate(sorted(footprints,key=order)):
        ref=f['ref']
        x=60+(i%7)*283; y=172+(i//7)*242
        p.box(x,y,272,230)
        part=parts[ref]
        p.text(x+12,y+28,ref,22,bold=True)
        label=part['value']
        if ref in ('J1','J2','J3','J4'): label=['CTRL','HID','HOST 1','HOST 2'][int(ref[1])-1]
        if ref=='J5': label='USB-A 转接焊盘'
        p.text(x+260,y+27,label,15,MUTED,'end')
        pads=f['pads']
        xs=[d['boardAt'][0] for d in pads]; ys=[d['boardAt'][1] for d in pads]
        stretch=min(174/max(max(xs)-min(xs),1),100/max(max(ys)-min(ys),1),4)
        cx,cy=x+136,y+99
        mx,my=(min(xs)+max(xs))/2,(min(ys)+max(ys))/2
        p.box(cx-min(107,(max(xs)-min(xs))*stretch/2+20),cy-min(72,(max(ys)-min(ys))*stretch/2+17),
              min(214,(max(xs)-min(xs))*stretch+40),min(144,(max(ys)-min(ys))*stretch+34),'#edf3f8')
        nx=max(xs)-min(xs)
        for pad in pads:
            a,b=pad['boardAt']; n=pad['num']; px=cx+(a-mx)*stretch; py=cy-(b-my)*stretch
            critical=n=='1' and ref.startswith(('U','J'))
            color=RED if critical else BLUE
            small=ref in ('U1','U2')
            w,h=(14,8) if small else (18,13)
            caption={'V':'V','DM':'D−','DP':'D+','G':'G','GND':'GND','VCC':'VCC'}.get(n,n)
            extra=f'data-foot-ref="{ref}" data-foot-pad={quoteattr(n)} data-foot-net={quoteattr(actual[(ref,n)])}'
            p.box(px-w/2,py-h/2,w,h,'#ffefe3' if critical else '#fff',color,2,extra)
            if ref.startswith('U'):
                p.text(px+15 if a>mx else px-15,py+4,caption,12,color,'start' if a>mx else 'end',critical)
            elif nx<1:
                p.text(px+18,py+5,caption,15,color,bold=critical)
            else:
                p.text(px,py+24,caption,14,color,'middle',critical)
        if ref.startswith('U'):
            p.text(cx,y+193,'1 脚标红 · 功能和网络见第 '+{'U1':'1','U2':'1','U3':'2','U4':'3'}[ref]+' 页',14,MUTED,'middle')
        elif ref.startswith('J'):
            lines={
                'J1':['V＝CTRL 5V；G＝GND','D+ / D− 按标号飞线'],
                'J2':['V 不接；G＝GND','D+ / D− 按标号飞线'],
                'J3':['V 不接；G＝GND','D+ / D− 按标号飞线'],
                'J4':['V 不接；G＝GND','D+ / D− 按标号飞线'],
                'J5':['1 VBUS · 2 D− · 3 D+ · 4 GND','不是母座尾部顺序'],
                'J6':['按 GND / VCC / SCL / SDA','模块两端分别核对丝印'],
                'J7':['1 VTREF · 2 GND · 3 DIO','4 DCK · 5 /RST'],
                'J8':['1 VTREF · 2 GND · 3 DIO','4 DCK · 5 /RST'],
            }[ref]
            for j,t in enumerate(lines): p.text(cx,y+190+20*j,t,14,MUTED,'middle')
        else:
            for j,n in enumerate(('1','2')):
                label=net[(ref,n)]
                label={'CTRL_DP':'CTRL D+','HID_DP':'HID D+'}.get(label,label)
                p.text(cx,y+186+20*j,n+' → '+label,16,MUTED,'middle')
    return p.finish()

def physical_pages(netlist,bom):
    return {'05-physical-modules.svg':module_page(), '06-physical-pads.svg':board_page(netlist,bom)}
