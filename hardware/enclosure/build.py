"""sh build.sh : regenerate the single review assembly and fit-test meshes.
Dimensions in mm. X to the right, +Y away from the USB-A front, +Z toward display.
"""
import hashlib
import json
import os
from pathlib import Path
import tempfile
from itertools import combinations

import FreeCAD as App
import Mesh
import MeshPart
import Part

BASE = Path(__file__).resolve().parent
cfg = json.loads((BASE / 'dimensions.json').read_text())
K, C, A, B, O, S = [cfg[x] for x in ('case','type_c','type_a','module','oled','screw')]
XY=float(cfg['print_calibration']['xy_loss_mm'])
if not 0<=XY<=.40:
    raise ValueError('xy_loss_mm must be between 0 and 0.40')
HALF_XY=XY/2
W0,D0,H,Z,T,F,R=[K[x] for x in ('width','depth','height','seam','wall','floor','roof')]
W,D=W0+XY,D0+XY
# Only chosen features, not a whole-part scale. Component references,
# connector pitches, shell Z datums, and all plug/terminal reserves stay nominal.
for key in ('pilot','bore','sink'):
    S[key]+=XY
K['lid_edge']['clearance']+=HALF_XY
K['lid_edge']['width']+=XY
B['fence']['thickness']+=XY
M, L, EPS = W/2, H-R, 0.02
V = App.Vector
report = dict(revision=cfg['revision'], status='DRAFT / unmeasured parts / no production release',
              freecad='.'.join(App.Version()[:3]), frames={}, checks={}, exports={})
printed, refs, reserve, usb_stops, pcb_contact = {}, {}, {}, {}, {}
checks = report['checks']
usb_edge_contact = {}
usb_side_contact = {}
# Canonical USB-C socket was modeled on +Y. Rotate its complete geometry
# (mouth, breakout board, seat, cuts, plug and wire envelopes) onto each side.
SIDE = {'left': (90, V(D,0,0)), 'right': (-90, V(W-D,D,0))}


def side_ports():
    for side, entries in cfg['ports'].items():
        for i, port in enumerate(entries):
            x = D/2+(i-(len(entries)-1)/2)*C['pitch']
            yield side, port, x


def side_shape(shape, side):
    angle, offset = SIDE[side]
    shape.rotate(V(0,0,0),V(0,0,1),angle)
    shape.translate(offset)
    return shape


def side_point(x,y,z,side):
    return (D-y,x,z) if side=='left' else (W-D+y,D-x,z)


def check(label, ok):
    if not ok:
        raise ValueError(label)
    checks[label] = True


def box(x, y, z, w, d, h):
    return Part.makeBox(w, d, h, V(x, y, z))


def cyl(x, y, z, diameter, h):
    return Part.makeCylinder(diameter/2, h, V(x,y,z))


def rounded(shape, axis, radius):
    edges = [e for e in shape.Edges if abs(e.tangentAt(0).dot(axis)) > .999]
    return shape.makeFillet(radius, edges)


def outline(pad, z, h):
    return rounded(box(pad,pad,z,W-2*pad,D-2*pad,h), V(0,0,1), K['radius']-pad)


def through(x,y,top,th,up=True):
    """90 deg included countersink, large end at top (or downward if up=False)."""
    depth = (S['sink']-S['bore'])/2
    direction = V(0,0,-1 if up else 1)
    p = V(x,y,top) - direction*EPS
    cone = Part.makeCone(S['sink']/2+EPS,S['bore']/2,depth+EPS,p,direction)
    return cone.fuse(Part.makeCylinder(S['bore']/2,th+2*EPS,p,direction))


def merge(body, parts):
    return body.multiFuse(parts).removeSplitter() if parts else body


def carved(body, tools):
    return body.cut(tuple(tools)).removeSplitter() if tools else body


def record(name, x, y, z):
    report['frames'][name] = [round(i,4) for i in (x,y,z)]


def port_hole(x,centre_y,centre_z,p):
    y0,y1=centre_y-T/2,centre_y+T/2
    if p is C:
        return port_profile(x,centre_z,C['metal_width'],C['metal_height'],y0,y1,
                            C['vertical_aperture_allowance'],C['aperture_corner_radius'],
                            horizontal_gap=C['horizontal_aperture_allowance'])
    return port_profile(x,centre_z,p['width'],p['height'],y0,y1,p['aperture_allowance'],.55)


def port_profile(x,z,w,h,y0,y1,gap,r,trim_width=0,horizontal_gap=None):
    dx=gap+HALF_XY-trim_width/2 if horizontal_gap is None else horizontal_gap
    dz=gap
    cut=box(x-w/2-dx,y0-EPS,z-h/2-dz,w+2*dx,y1-y0+2*EPS,h+2*dz)
    return rounded(cut,V(0,1,0),r)


def a_layout():
    slot0=A['edge_depth']
    slot1=slot0+A['front_capture_slot']
    flange0=slot0+A['flange_front_clearance']
    body0=flange0+A['flange_thickness']
    return slot0,slot1,flange0,body0,body0+A['body_depth']


def a_flange_size():
    return tuple(A[k]+2*A['flange_overhang'] for k in ('width','height'))


def a_side_depth():
    return A['body_channel_side_gap']+A['front_capture_side_depth']


def a_groove_height():
    return A['height']+A['lid_body_top_clearance']+2*A['front_capture_vertical_depth']


def a_cuts(x,z):
    slot0,slot1,_,_,_=a_layout()
    ow,oh=(A[k] for k in ('outer_opening_width','outer_opening_height'))
    w,h=(A[k] for k in ('width','height'))
    t=A['lid_body_top_clearance']
    side=A['body_channel_side_gap']
    return [
        port_profile(x,z,ow,oh,0,slot0,0,.40,horizontal_gap=0),
        port_profile(x,z+t/2,w,a_groove_height(),slot0+EPS,slot1-EPS,0,.18,
                     horizontal_gap=a_side_depth()),
        box(x-w/2-side,slot1-EPS,z-h/2,w+2*side,T-slot1+2*EPS,h+t),
    ]


def port_cuts(x, y, z, coupon=False):
    # y is outside of rear wall; breakout board extends partly INTO wall.
    g = C['pocket_allowance']
    inner = C['overhang']-C['front_projection']-g
    board_z = z-C['metal_height']/2-C['pcb_thickness']
    half_support=C['edge_support_inset']
    lo=y-T-EPS
    depth=T-inner+2*EPS
    # Leave a shelf at board seating Z under both long edges, including
    # inside the wall pocket. The middle still has its former relief.
    return [port_hole(x,y-T/2,z,C),
            box(x-C['pcb_width']/2-g-HALF_XY,lo,board_z,
                C['pcb_width']+2*g+XY,depth,z-board_z+(0 if coupon else EPS)),
            box(x-half_support,lo,board_z-g,2*half_support,depth,g+EPS)]


def lip_and_boss():
    i = K['screw_inset']
    for x in (i,W-i):
        for y in (i,D-i):
            post_h = L-S['post_gap']
            lower_add.append(cyl(x,y,F-EPS,6.2,post_h-F+EPS))
            lower_cut.append(cyl(x,y,post_h-S['depth'],S['pilot'],S['depth']+EPS))
            upper_cut.append(through(x,y,H,R))
            record(f'lid screw {x:.2f} {y:.2f}',x,y,post_h)
    # ESP32-S2 Wi-Fi MSC cover principle: a rim follows the inner perimeter.
    # Interrupt it at USB openings and at the corner posts; nothing crosses plug paths.
    q=K['lid_edge']
    outer=T+q['clearance']
    z=Z-q['height']
    rim=outline(outer,z,q['height']+EPS).cut(outline(outer+q['width'],z-EPS,q['height']+3*EPS))
    # Lid prints roof down. Ramp the locator root from the sidewall into
    # the rim instead of stepping out over air on a horizontal ledge.
    root0=T-.18
    root1=outer+q['width']
    ramp_h=(root1-root0)*1.15
    def root_section(horizontal,length,depth_sign=1):
        offset=0 if depth_sign>0 else (D if horizontal else W)
        def v(u,h):
            pos=offset+depth_sign*u
            return V(0,pos,h) if horizontal else V(pos,0,h)
        p0,p1,p2=v(root0,Z),v(root1,Z),v(root0,Z+ramp_h)
        wire=Part.makePolygon([p0,p1,p2,p0])
        return Part.Face(wire).extrude(V(length,0,0) if horizontal else V(0,length,0))
    roots=[root_section(horizontal,W if horizontal else D,sign)
           for horizontal in (True,False) for sign in (-1,1)]
    relief_height=q['height']+ramp_h+3*EPS
    jog=K['screw_inset']+3.7
    relief=[box(x,y,z-EPS,jog,jog,relief_height)
            for x in (0,W-jog) for y in (0,D-jog)]
    for side,j,x in side_ports():
        _,yy,_=side_point(x,D,Z,side)
        r=(C['pcb_width']+1.6)/2
        xx=0 if side=='left' else W-6
        relief.append(box(xx,yy-r,z-EPS,6,2*r,relief_height))
    r=10.0
    relief.append(box(M-r,0,z-EPS,2*r,6,relief_height))
    lip=carved(rim,relief)
    check('edge locator keeps rim on all four sides',len(lip.Solids)>=4)
    upper_add.extend(lip.Solids)
    for shape in roots:
        upper_add.extend(carved(shape,relief).Solids)
    report['lid_edge_locator_mm']={'height':q['height'],'width':q['width'],
        'nominal_clearance_each_side':q['clearance'],'print_ramp_deg_from_horizontal':49.0}


def c_cradle(j,x,side):
    lists = (lower_add,upper_add,lower_cut,upper_cut)
    indexes = [len(parts) for parts in lists]
    w,dep,h = C['pcb_width'],C['pcb_depth'],C['pcb_thickness']
    face = D+C['front_projection']
    board_y = face-C['overhang']-dep
    top_z = Z-C['metal_height']/2
    z = top_z-h
    record(j+' mouth',*side_point(x,face,Z,side))
    refs[j+' board'] = box(x-w/2,board_y,z,w,dep,h)
    refs[j+' shell'] = box(x-C['metal_width']/2,face-C['metal_depth'],top_z,
                            C['metal_width'],C['metal_depth'],C['metal_height'])
    reserve[j+' cable'] = box(x-C['plug_width']/2,face,Z-C['plug_height']/2,C['plug_width'],12,C['plug_height'])
    tails=C['tail_half_width']
    support=C['edge_support_inset']
    reserve[j+' tails'] = box(x-tails,board_y-4,z-B['solder_depth'],2*tails,8.3,h+B['solder_depth']+1.5)
    cuts = port_cuts(x,D,Z)
    lower_cut.extend(cuts)
    upper_cut.append(cuts[0])
    for d in (-1,1):
        def rail(a,b,y,dy,bottom,top):
            return box(x+(a if d==1 else -b),board_y+y,bottom,b-a,dy,top-bottom)
        # Floor rails, outside fences, insertion reaction stops. Do not cover solder pads.
        # The marked long slots are gone: the inside face of the fence
        # now coincides with the nominal PCB edge, without moving the rail,
        # rear stop or wall pocket. There is no lateral fit allowance here.
        inner, outer = w/2, w/2+1.65+HALF_XY
        usb_side_contact[j,d]=side_shape(rail(inner,inner+.1,0,dep-.95,z,top_z),side)
        stop=rail(5.05,outer,-1.7,1.4,F-EPS,top_z)
        lower_add.extend([rail(support,outer,0,dep,F-EPS,z),
                          rail(inner,outer,-1.7,dep+.75,F-EPS,top_z),stop])
        usb_edge_contact[j,d]=side_shape(rail(support,w/2,0,dep,z-.1,z),side)
        usb_stops.setdefault(side,[]).append(side_shape(stop.copy(),side))
        # Contact only the bare edges when captured; leave space above the receptacle.
        upper_add.append(rail(C['metal_width']/2+.32,outer,6,5.5,top_z+.25,L+EPS))
    for parts,start in zip(lists,indexes):
        for i in range(start,len(parts)):
            parts[i]=side_shape(parts[i].copy(),side)
    for name in (j+' board',j+' shell'):
        side_shape(refs[name],side)
    for name in (j+' cable',j+' tails'):
        side_shape(reserve[name],side)
    bb=refs[j+' board'].BoundBox
    record(j+' PCB low corner',bb.XMin,bb.YMin,bb.ZMin)


def a_cradle():
    w,h = A['width'],A['height']
    _,seat_front,face,body0,end=a_layout()
    rear_stop=A['rear_stop_y']
    fw,fh=a_flange_size()
    record('J5 front seat edge',M,seat_front,Z)
    record('J5 rear stop face',M,rear_stop,Z)
    record('J5 DEVICE mouth',M,face,Z)
    flange=box(M-fw/2,face,Z-fh/2,fw,A['flange_thickness'],fh)
    body=box(M-w/2,body0-EPS,Z-h/2,w,end-body0+EPS,h)
    refs['J5 DEVICE shell']=flange.fuse(body).removeSplitter()
    reserve['J5 DEVICE cable'] = box(M-A['plug_width']/2,-12,Z-A['plug_height']/2,
                                      A['plug_width'],12,A['plug_height'])
    reserve['J5 DEVICE tails'] = box(M-w/2,end,Z-2,w,A['tail_reserve_depth'],4)
    holes=a_cuts(M,Z)
    lower_cut.extend(holes)
    upper_cut.extend(holes)
    # A four-edge saddle replaces the full-width pads. The central faces
    # of the shell (spring windows) and its cable exit remain open.
    inner=A['cradle_center_relief_width']/2
    outside=w/2+A['cradle_outer_side']
    guide=w/2+A['body_channel_side_gap']
    y0=T-.1
    tail=A['rear_stop_depth']
    reach=rear_stop+tail
    low=Z-h/2
    top=Z+h/2+A['lid_body_top_clearance']
    engagement=A['rear_stop_engagement']
    check('USB-A saddle retains >= 2 mm metal edge bearing on each side',
          0<inner<=w/2-2 and guide<outside and y0<end<rear_stop)
    check('USB-A seating allowance is nonnegative and at most 0.1 mm',
          0 <= A['lid_body_top_clearance'] <= .1)
    report['usb_a_saddle_mm']={
        'central_relief_width':2*inner, 'bearing_each_edge':round(w/2-inner,3),
        'shelf_start_y':y0, 'supported_body_length':round(end-y0,3),
        'side_clearance_each':A['body_channel_side_gap'],
        'rear_edge_stop_face_y':rear_stop, 'rear_edge_stop_depth':tail,
    }
    for sign in (-1,1):
        def rail(x0,x1,y,d,z0,z1):
            x=M+(x0 if sign==1 else -x1)
            return box(x,y,z0,x1-x0,d,z1-z0)
        lower_add.extend([
            rail(inner,outside,y0,reach-y0,F-EPS,low),
            rail(guide,outside,y0,reach-y0,low-EPS,Z),
            rail(inner,outside,rear_stop,tail,low-EPS,low+engagement),
        ])
        upper_add.extend([
            rail(inner,outside,y0,reach-y0,top,L+EPS),
            rail(guide,outside,y0,reach-y0,Z,top+EPS),
            rail(inner,outside,rear_stop,tail,top-A['lid_body_top_clearance']-engagement,top+EPS),
        ])


def board_fence(label,axis,edge,start,length,outward):
    """A short wall outside the board edge, optionally gusseted on its outer face."""
    q=B['fence']
    t,top=q['thickness'],F+q['above_seat']
    base=F-EPS
    inner=edge+outward*q['clearance']
    outer=inner+outward*t
    pos=min(inner,outer)
    wall=(box(pos,start,base,t,length,top-base) if axis=='x' else
          box(start,pos,base,length,t,top-base))
    check(label+' wall estimated printed thickness >= 2 mm',t-XY>=2-1e-8)
    if top-F > q['rib_above_rise']:
        width=q['rib_width']
        pos_t=start+(length-width)/2
        def v(coord,z):
            return V(coord,pos_t,z) if axis=='x' else V(pos_t,coord,z)
        root=outer-outward*EPS
        a,b,c=v(root,base),v(outer+outward*q['rib_run'],base),v(root,top-.25)
        rib=Part.Face(Part.makePolygon([a,b,c,a])).extrude(V(0,width,0) if axis=='x' else V(width,0,0))
        raised=wall.fuse(rib).removeSplitter()
        check(label+' outward rib joined',len(raised.Solids)==1 and raised.Volume>wall.Volume+1)
        wall=raised
        report['chip_fences']['rib_count']+=1
    lower_add.append(wall)
    return wall


def merge_outer_fence(label,side,edge):
    # Join the two adjacent socket stops to the MCU's outer fence above
    # the floor, but leave the two terminal paths open.
    rail_gap=(C['pitch']-C['pcb_width'])/2-.35-HALF_XY
    y0=D/2-rail_gap+.15
    y1=D-y0
    outward=-1 if side=='left' else 1
    wall=board_fence(label+' joined lateral','x',edge,y0,y1-y0,outward)
    stop_end=C['overhang']-C['front_projection']+C['pcb_depth']+1.7
    board_heel=edge+outward*(B['fence']['clearance']+B['fence']['thickness']-.25)
    x0,x1=sorted((stop_end-.55 if side=='left' else W-stop_end+.55,board_heel))
    link=box(x0,y0,F-EPS,x1-x0,y1-y0,F+B['fence']['above_seat']-F+EPS)
    check(label+' bridge joins MCU fence',link.common(wall).Volume>.25)
    hits=[link.common(stop).Volume for stop in usb_stops[side]]
    check(label+' bridge joins both adjacent USB-C stops',sum(v>.1 for v in hits)==2)
    lower_add.append(link)
    report.setdefault('merged_stops',{})[side]={'length_mm':round(y1-y0,2),
        'section_width_mm':round(B['fence']['thickness']+.25+x1-x0,2)}


def merge_rear_fence(label,y,d):
    # The wall itself is the backstop's gusset. The projection only has to
    # reach the component while leaving vertical insertion clearance.
    edge=y+d+B['fence']['clearance']
    z=F+B['fence']['above_seat']
    w=B['switch_size'][0]+2*B['fence']['clearance']+2*EPS
    check(label+' rear wall stop clear of board and inside case',edge<D-T and
          D-edge-XY>=2)
    buttress=box(M-w/2,edge,F-EPS,w,D-T-edge+.3,z-F+EPS)
    rear_shell=outline(0,0,Z).cut(outline(T,F,Z-F+EPS))
    check(label+' rear stop joins shell above floor',buttress.common(rear_shell).Volume>.5)
    lower_add.append(buttress)
    report.setdefault('merged_stops',{})['rear']={'projection_mm':round(D-T-edge,2),
        'contact_width_mm':w}


def saddle(label,cx,y,sz):
    w,d,h = sz
    z = F
    record(label+' low corner',cx-w/2,y,z)
    refs[label] = box(cx-w/2,y,z,w,d,h)
    # The board underside rests on the actual case floor. Keep the central
    # land flat and pocket only the two through-hole pin rows. Nothing sits
    # under the PCB as a raised pedestal; bulky leads must be top-side.
    q=B['pcb_pin_relief']
    rw=q['width']
    pcb_contact[label]=box(cx-w/2+rw,y,F-.1,w-2*rw,d,.1)
    report.setdefault('chip_pcb_floor_contact_mm2',{})[label]=round((w-2*rw)*d,3)
    # Raised rails follow the PCB outline, not the underside. Gaps next to
    # the adjacent board are deliberate: the inter-board gap cannot fit a
    # 2 mm wall. No printed feature crosses over a board.
    g=B['fence']['clearance']
    t=B['fence']['thickness']
    x0,x1=cx-w/2,cx+w/2
    y1=y+d
    front_x=x0-g-EPS
    end_w=w+2*g+2*EPS
    is_mcu=label.startswith(('U1','U2'))
    rs_y=D-B['switch_front_from_rear']
    mcu_end=B['mcu_y']+B['mcu_size'][1]
    board_fence(label+' front','y',y,front_x,end_w,-1)
    if is_mcu:
        board_fence(label+' rear','y',y1,front_x,end_w,1)
    else:
        merge_rear_fence(label,y,d)
    lengths={}
    for side in (-1,1):
        edge=x0 if side<0 else x1
        if is_mcu and (cx-M)*side>0:
            start,stop=y-g-EPS,y1+g+EPS
            merge_outer_fence(label,'left' if side<0 else 'right',edge)
        elif is_mcu:
            start,stop=y-g-EPS,rs_y-g-.15
        else:
            start,stop=mcu_end+g+t+.15,y1+g+EPS
        check(label+' side rail length '+str(side),stop-start>=5)
        board_fence(label+' outline side '+str(side),'x',edge,start,stop-start,side)
        lengths[str(side)]=round(stop-start,2)
        x = cx-w/2 if side<0 else cx+w/2-rw
        name=label+' pin relief '+str(side)
        relief=q['depth']
        reserve[name] = box(x,y,F-relief,rw,d,relief)
        lower_cut.append(box(x,y,F-relief,rw,d,relief+EPS))

    report.setdefault('chip_outline_frames_mm',{})[label]={
        'front_rear_length':round(end_w,2),'side_lengths':lengths,
        'lateral_clearance':g,'height':B['fence']['above_seat']}


def window(cx,cy):
    # Same internal and external size: walls run parallel to print Z.
    gap=O['window_allowance']+HALF_XY
    w,d=(side+2*gap for side in O['active'])
    return box(cx-w/2,cy-d/2,L-EPS,w,d,R+2*EPS)


def display():
    global screen_crop
    w,d,h = O['pcb']
    pw,pd,ph = O['panel']
    ax,ay = O['active_origin']
    px,py = O['panel_origin']
    cx,cy = M,D/2+O['center_y_offset']
    x,y,z = cx-ax-O['active'][0]/2, cy-ay-O['active'][1]/2, L-O['face_gap']-ph-h
    record('J6 PCB low corner',x,y,z)
    record('J6 active center',cx,cy,z+h+ph)
    refs['J6 PCB'] = box(x,y,z,w,d,h)
    refs['J6 glass'] = box(x+px,y+py,z+h,pw,pd,ph)
    reserve['J6 visible'] = box(x+ax,y+ay,z+h+ph,*O['active'],H-z-h-ph+EPS)
    reserve['J6 header removed, wire exit'] = box(x+.3,y+.5,z-4.5,2.3,d-1,4.5)
    upper_cut.append(window(cx,cy))
    # Replace the separate long-edge rails with short corner returns as
    # part of the PCB end locator. No feature follows the glass outline.
    wall_gap=O['pcb_frame_side_clearance']
    wall=1.4
    corner=O['pcb_corner_return']
    check('OLED corner wall stays outside the glass',
          0<corner<min(px,w-px-pw))
    for end in (x-wall_gap-wall,x+w+wall_gap):
        upper_add.append(box(end,y-wall_gap,z,wall,d+2*wall_gap,L-z+EPS))
        start=end if end<x else x+w-corner
        for side_y in (y-wall_gap-wall,y+d+wall_gap):
            upper_add.append(box(start,side_y,z,wall+wall_gap+corner,wall,L-z+EPS))
    report['oled_outline_locators_mm']={
        'corner_return_along_pcb':corner,'vertical_supports':0,
        'each_side_clearance':wall_gap,'inside_xy':[round(v+2*wall_gap,3) for v in (w,d)],
        'separate_long_rails':0,
    }
    ba = z-O['bracket_gap']
    for side,u in enumerate((x+px-1.15,x+px+pw+1.45)):
        retainer(side+1,u,y+d/2,ba)
    screen_crop = box(x-3,y-8,ba-EPS,w+6,d+16,H-ba+2*EPS)


def retainer(index,cx,cy,seat):
    # Two identical OLED clamps. No such parts or fasteners on U1/U2/U3.
    pitch=O['pcb'][1]+8
    part=box(-1,-pitch/2,0,2,pitch,R)
    pad=O['retainer_pad']
    h,w,d=(pad[k] for k in ('height','width','length'))
    check('OLED retainer pad controlled height and contact width',
          abs(h-O['bracket_gap'])<1e-7 and 0<w<=2 and 0<d<O['pcb'][1])
    # Local negative Z faces the PCB after inversion. The print puts
    # the countersunk face on the bed; this pad prints last, facing up.
    part=part.fuse(box(-w/2,-d/2,-h,w,d,h+EPS)).removeSplitter()
    record('OLED retainer %d pad center'%index,cx,cy,seat+h)
    report['oled_retainer_pad_mm']=pad
    holes=[]
    for sign in (-1,1):
        offset=sign*pitch/2
        part=part.fuse(cyl(0,offset,0,5.5,R)).removeSplitter()
        holes.append(through(0,offset,R,R))
        x,y=cx,cy+offset
        upper_add.append(cyl(x,y,seat,5.5,L-seat+EPS))
        upper_cut.append(cyl(x,y,seat-EPS,S['pilot'],S['depth']+EPS))
        record('retainer %d screw %+d'%(index,sign),x,y,seat)
    part=carved(part,holes)
    part.rotate(V(0,0,0),V(1,0,0),180)
    part.translate(V(cx,cy,seat))
    printed['Retainer'+str(index)]=part


def reserve_auxiliary():
    # Space for a future protection board. Leave these volumes clear.
    bay_h=min(7,Z-K['lid_edge']['height']-F-.2)
    report['auxiliary_bay_clear_mm']=[25,8,round(bay_h,3)]
    for j,x in enumerate((9.5,W-34.5)):
        reserve['Auxiliary bay '+str(j+1)]=box(x,1.85,F,25,8,bay_h)


def dimensions():
    port_ids=[p.split()[0] for _,p,_ in side_ports()]
    check('two Type-C sockets per side', set(cfg['ports'])==set(SIDE) and
          all(len(group)==2 for group in cfg['ports'].values()) and
          set(port_ids)=={'J1','J2','J3','J4'})
    report['type_c_left_to_right_facing_side'] = {
        side:[p.split()[0] for p in reversed(group)] for side,group in cfg['ports'].items()
    }
    support=C['edge_support_inset']
    check('USB-C continuous rail clears solder pads and is at least 0.8 mm wide',
          support-C['tail_half_width']>=.10 and C['pcb_width']/2-support>=.8)
    report['usb_c_edge_support_mm']={
        'continuous_per_side_length':C['pcb_depth'],
        'nominal_side_slot':0,
        'pcb_contact_width':round(C['pcb_width']/2-support,3),
        'nominal_solder_clearance_side':round(support-C['tail_half_width'],3),
        'pcb_seating_z':round(Z-C['metal_height']/2-C['pcb_thickness'],3),
    }
    check('adjacent Type-C plug gap', C['pitch'] >= C['plug_width']+.5)
    check('USB-C front board stop thickness', .8 <= C['overhang']-C['front_projection']-C['pocket_allowance'] < T)
    check('Type-C edge land >= 0.7', (C['pcb_width']-C['metal_width'])/2-.32 >= .7)
    check('Type-C front stops catch PCB', C['pcb_width']/2-5.05 >= .7)
    fw,fh=a_flange_size()
    check('USB-A opening passes plug nose and catches the flange on all sides',
          A['width']<A['outer_opening_width']<fw and
          A['height']<=A['outer_opening_height']<fh)
    slot0,slot1,face,body0,end=a_layout()
    check('USB-A flange has axial clearance and rear stop clears solder tails',
          0<slot0<face<body0<slot1 and slot1<=T+1e-8 and
          A['height']/2-A['rear_stop_engagement']>2.2 and A['rear_stop_y']>a_layout()[-1])
    check('Type-C side jig clearance', (D-C['pitch'])/2 >= K['screw_inset']+3.1+C['pcb_width']/2+1.95)
    wire_gap=Z-C['metal_height']/2-C['pcb_thickness']-B['solder_depth']-F
    check('USB-C solder envelope remains at least 1 mm above tray floor',wire_gap>=1-1e-7)
    relief=B['pcb_pin_relief']
    check('chip pin relief leaves at least 1.4 mm floor and a continuous central land',
          F-relief['depth']>=relief['min_floor']-1e-8 and relief['depth']>0
          and 0<relief['width']<min(B['mcu_size'][0],B['switch_size'][0])/3)
    q=B['fence']
    check('no fence above chip board envelope',0<q['above_seat']<=min(B['mcu_size'][2],B['switch_size'][2]))
    report['chip_fences']={
        'thickness_mm':q['thickness'],'predicted_print_thickness_mm':round(q['thickness']-XY,3),
        'above_board_bottom_mm':q['above_seat'],
        'above_tray_floor_mm':q['above_seat'],
        'rib_above_rise_mm':q['rib_above_rise'],'rib_count':0,
        'pcb_body_to_floor_mm':0,
        'local_pin_relief_depth_mm':relief['depth'],
        'floor_below_pin_relief_mm':round(F-relief['depth'],3),
        'usb_c_solder_floor_gap_mm':round(wire_gap,3),
    }
    check('glass AA margin', all(m+.4 <= a and a+t+.4 <= m+p for m,a,p,t in
                               zip(O['panel_origin'],O['active_origin'],O['panel'],O['active'])))
    recess = (S['sink']-S['head'])/2
    engage = S['length']+recess-R
    check('pilot and clearance diameters', 0<S['pilot']<S['major']<S['bore']<S['head']<S['sink'])
    check('post screw does not bottom', 1.5<engage-S['post_gap']<engage<S['depth']-.35)
    check('retainer blind holes stay within lid bosses',O['face_gap']+sum(v[2] for v in (O['pcb'],O['panel']))+O['bracket_gap']>=S['depth']+.15)
    check('screw head neck', R-(S['sink']-S['bore'])/2 >= 1.0)
    check('Type-C socket projection', .1<=C['front_projection']<.6)
    report['print_compensation']={'source':'esp32-s2-wifi-msc enclosure measured XY shortfall',
        'xy_loss_mm':XY,'z_loss_mm':None,'target_case_mm':[W0,D0,H],
        'scale_in_slicer_percent':100}
    report['nominal_mm'] = {
        'case':[W,D,H], 'type_c_pitch':C['pitch'], 'simultaneous_plug_gap':C['pitch']-C['plug_width'],
        'type_c_opening':[round(C['metal_width']+2*C['horizontal_aperture_allowance'],3),round(C['metal_height']+2*C['vertical_aperture_allowance'],3)],
        'type_c_horizontal_allowance_per_side':C['horizontal_aperture_allowance'],
        'type_c_vertical_allowance_per_side':C['vertical_aperture_allowance'],
        'type_a_opening':[A['outer_opening_width'],A['outer_opening_height']],
        'type_a_inner_opening':[round(A['width']+2*a_side_depth(),3),
                                round(a_groove_height(),3)],
        'type_a_capture_side_depth_each':A['front_capture_side_depth'],
        'type_a_capture_vertical_depth_each':A['front_capture_vertical_depth'],
        'type_a_measured_body':[A[k] for k in ('width','height','body_depth')],
        'type_a_flange':[round(v,3) for v in (*a_flange_size(),A['flange_thickness'])],
        'type_a_lip_depth':A['edge_depth'],
        'type_a_front_capture_slot':A['front_capture_slot'],
        'type_a_body_channel_width':round(A['width']+2*A['body_channel_side_gap'],3),
        'type_a_rear_stop_gap':round(A['rear_stop_y']-a_layout()[-1],3),
        'type_a_flange_axial_play':round(A['front_capture_slot']-A['flange_thickness'],3),
        'type_a_flange_clearance_outward_inward':[round(face-slot0,3),round(slot1-body0,3)],
        'inner_window':[round(a+2*O['window_allowance']+XY,3) for a in O['active']],
        'outer_window':[round(a+2*O['window_allowance']+XY,3) for a in O['active']],
        'tip_entry_lid':round(engage-S['post_gap'],3), 'tip_entry_retainer':round(engage,3),
        'min_tip_clearance':round(S['depth']-engage,3), 'angle_assumption_deg':90}


def label_cut(text, x, surface_y, z, rear, maxwidth):
    q = cfg['engraving']
    font = Path('/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf')
    check('engraving font available', font.is_file())
    height=q['front_height'] if text==q['front'] else q['height']
    chars = Part.makeWireString(text,str(font),height,0.0)
    face = Part.makeFace([w for glyph in chars for w in glyph],'Part::FaceMakerBullseye')
    b = face.optimalBoundingBox(False)
    check('engraving fits '+text, b.XLength <= maxwidth and b.YLength > 2.5)
    if abs(z-cfg['engraving']['front_z' if text==cfg['engraving']['front'] else 'side_z'])<EPS:
        check('rim above engraving '+text, H-z-b.YLength/2>=.35)
        height=(A['outer_opening_height'] if text==cfg['engraving']['front']
                else C['metal_height']+2*C['vertical_aperture_allowance'])
        check('wall between port and engraving '+text, z-b.YLength/2-Z-height/2>=.55)
    face.translate(V(-(b.XMin+b.XMax)/2,-(b.YMin+b.YMax)/2,0))
    tool = face.extrude(V(0,0,q['depth']+EPS))
    tool.rotate(V(0,0,0),V(1,0,0),90)
    if rear:
        tool.rotate(V(0,0,0),V(0,0,1),180)
    tool.translate(V(x, surface_y-q['depth'] if rear else surface_y+q['depth'], z))
    return tool, face.Area*q['depth']


def engrave(shape, marks, name):
    tools=[]
    expected=0
    for text,x,y,z,rear,max_width,side in marks:
        tool, volume = label_cut(text,x,y,z,rear,max_width)
        if side is not None:
            side_shape(tool,side)
        check(name+' '+text+' depth reaches only solid exterior', abs(shape.common(tool).Volume-volume)<.05)
        tools.append(tool)
        expected+=volume
    marked=carved(shape,tools)
    check(name+' engraving material removed', abs((shape.Volume-marked.Volume)-expected)<.08)
    return marked


def lid_marks():
    q=cfg['engraving']
    check('engraving leaves at least 1.25 mm of side wall', T-q['depth']>=1.25)
    ret=[]
    for side,p,x in side_ports():
        text=q['type_c'][p.split()[0]]
        record('engrave '+p.split()[0]+' '+text,*side_point(x,D,q['side_z'],side))
        ret.append((text,x,D,q['side_z'],True,C['pitch']-3,side))
    record('engrave J5 '+q['front'],M,0,q['front_z'])
    ret.append((q['front'],M,0,q['front_z'],False,34,None))
    return ret


def io_sample():
    # Cut the exact socket profiles through the same wall, exterior on the bed.
    # Rotate to put exterior (+Y) on -Z; guide mark at left end is Type-C side.
    u,v = C['pitch'],O['pcb'][1]+8
    last = 12+u+34
    slab = rounded(box(0,-T,0,last+v+5,T,16),V(0,1,0),2)
    holes = a_cuts(0,8)
    for hole in holes:
        hole.rotate(V(0,0,0),V(0,0,1),180)
        hole.translate(V(12+u+20,0,0))
    for centre in (12,12+u):
        holes.extend(port_cuts(centre,0,8,True))
    for x,pilot in zip((last,last+v/2,last+v), (S['pilot']-.10,S['pilot'],S['pilot']+.10)):
        post = Part.makeCylinder(2.75,3.2+EPS,V(x,-T+EPS,8),V(0,-1,0))
        slab = slab.fuse(post)
        holes.append(Part.makeCylinder(pilot/2,S['depth']+EPS,V(x,-T-3.2-EPS,8),V(0,1,0)))
    sample = engrave(carved(slab,holes),[
        ('CTRL',12,0,12.6,True,u-3,None),
        ('HID',12+u,0,12.6,True,u-3,None),
        ('DEVICE',12+u+20,0,14.05,True,32,None),
    ],'IO coupon')
    sample.rotate(V(0,0,0),V(1,0,0),-90)
    return sample


def valid(label,shape):
    if shape.isNull() or not shape.isValid() or len(shape.Solids)!=1 or shape.Volume<=0:
        raise ValueError('Not one valid solid: '+label+' solids='+str(len(shape.Solids)))


def collision(label,a,b):
    if a.BoundBox.intersect(b.BoundBox):
        overlap=a.common(b).Volume
        if overlap > 1e-5:
            raise ValueError('%s overlap %.6f mm^3'%(label,overlap))


def verify():
    for label,solid in (printed|refs|reserve).items():
        valid(label,solid)
    edge=C['metal_height']/2+C['vertical_aperture_allowance']
    for side,port,x in side_ports():
        for name,sign in (('Tray',-1),('Lid',1)):
            shape=printed[name]
            def aperture_probe(dist):
                height=.04
                z=Z+sign*(edge+dist)-height/2
                return side_shape(box(x-1,D-.4,z,2,.3,height),side)
            tag=port+' vertical aperture '+name
            collision(tag+' inside edge is clear',aperture_probe(-.05),shape)
            outside=aperture_probe(.05)
            check(tag+' outside edge is solid',
                  abs(shape.common(outside).Volume-outside.Volume)<1e-5)
            xedge=C['metal_width']/2+C['horizontal_aperture_allowance']
            probe_z=Z+sign*.4-.15
            for face in (-1,1):
                def horizontal_probe(dist):
                    thin=.04
                    px=x+face*(xedge+dist)-thin/2
                    return side_shape(box(px,D-.4,probe_z,thin,.3,.3),side)
                tag=port+' horizontal aperture '+name+' '+str(face)
                collision(tag+' inside edge is clear',horizontal_probe(-.05),shape)
                outside=horizontal_probe(.05)
                check(tag+' outside edge is solid',
                      abs(shape.common(outside).Volume-outside.Volume)<1e-5)
    for (port,side),land in usb_edge_contact.items():
        check('%s full-length edge support %d'%(port,side),
              abs(printed['Tray'].common(land).Volume-land.Volume)<1e-5)
    for (port,side),land in usb_side_contact.items():
        check('%s marked side slot filled %d'%(port,side),
              abs(printed['Tray'].common(land).Volume-land.Volume)<1e-5)
    for name,land in pcb_contact.items():
        check(name+' PCB underside is flush with case floor',
              abs(refs[name].BoundBox.ZMin-F)<1e-7
              and abs(printed['Tray'].common(land).Volume-land.Volume)<1e-5)
    g=B['fence']['clearance']
    for name in pcb_contact:
        board=refs[name]
        for vx,vy in ((1,0),(-1,0),(0,1),(0,-1)):
            tag='%s frame %d/%d'%(name,vx,vy)
            near=board.translated(V(vx*(g-.05),vy*(g-.05),0))
            far=board.translated(V(vx*(g+.15),vy*(g+.15),0))
            collision(tag+' assembly clearance',near,printed['Tray'])
            check(tag+' limits travel',far.common(printed['Tray']).Volume>.1)
    for name,relief in reserve.items():
        if ' pin relief ' not in name:
            continue
        b=relief.BoundBox
        pocket_bottom=box(b.XMin,b.YMin,b.ZMin-.1,b.XLength,b.YLength,.1)
        check(name+' pocket has solid floor',abs(printed['Tray'].common(pocket_bottom).Volume-pocket_bottom.Volume)<1e-5)
    # Full B-rep intersections between parts, modules, and reserved terminal/plug regions.
    pairs = list(combinations((printed|refs|reserve).items(),2))
    n,ignored=0,0
    for (na,a),(nb,b) in pairs:
        # USB-C pad envelopes deliberately contain the rear strip of their own PCB.
        if na.endswith(' board') and nb==na[:-6]+' tails':
            ignored+=1
            continue
        collision(na+' vs '+nb,a,b)
        n+=1
    check('only intentional solder pad intersections excluded',ignored==sum(map(len,cfg['ports'].values())))
    checks['static_part_pairs']=n
    for x,y in ((1,0),(-1,0),(0,1),(0,-1)):
        label='lid rim shift '+str((x,y))
        near=printed['Lid'].translated(V(.2*x,.2*y,0))
        collision(label+' within design clearance',near,printed['Tray'])
        far_distance=K['lid_edge']['clearance']+.15
        far=printed['Lid'].translated(V(far_distance*x,far_distance*y,0))
        check(label+' engages tray beyond design clearance',
              far.common(printed['Tray']).Volume>.1)

    # Sweep straight down with lid off. Check terminal regions as well as metal cases;
    # OLED goes upward into its own lid before the two bridges are screwed in place.
    for name,part in (refs|reserve).items():
        b=part.BoundBox
        if name.startswith('J6'):
            if name.endswith('visible'):
                continue
            sweep=box(b.XMin,b.YMin,0,b.XLength,b.YLength,b.ZMax)
            collision(name+' upward insertion',sweep,printed['Lid'])
        else:
            if name=='J5 DEVICE shell':
                _,_,face,body0,end=a_layout()
                fw,fh=a_flange_size()
                for tag,w,h,y0,y1 in (('flange',fw,fh,face,body0),
                                      ('body',A['width'],A['height'],body0,end)):
                    low=Z-h/2
                    sweep=box(M-w/2,y0,low,w,y1-y0,H+1-low)
                    collision(name+' '+tag+' downward insertion',sweep,printed['Tray'])
            else:
                sweep=box(b.XMin,b.YMin,b.ZMin,b.XLength,b.YLength,H+1-b.ZMin)
                collision(name+' downward insertion',sweep,printed['Tray'])
    checks['vertical_envelopes']=len(refs)+len(reserve)
    shell=refs['J5 DEVICE shell']
    # Check both actual slot faces independently; the front face is the datum.
    slot0,slot1,face,body0,end=a_layout()
    fw,fh=a_flange_size()
    flange=box(M-fw/2,face,Z-fh/2,fw,body0-face,fh)
    for label,sign,gap in (('outward',-1,face-slot0),('inward',1,slot1-body0)):
        free=shell.translated(V(0,sign*(gap-.01),0))
        contact=flange.translated(V(0,sign*(gap+.025),0))
        hit={}
        for half in ('Tray','Lid'):
            collision('J5 flange free before '+label+' slot edge '+half,free,printed[half])
            hit[half]=round(contact.common(printed[half]).Volume,5)
            check('J5 flange engages '+label+' edge '+half,hit[half]>.05)
        report.setdefault('device_axial_checks_mm3',{})[label]=hit
    throat=box(M-(A['width']-.2)/2,-10,Z-(A['height']-.2)/2,
               A['width']-.2,T+10,A['height']-.2)
    for half in ('Tray','Lid'):
        collision('J5 unobstructed plug throat '+half,throat,printed[half])
    # Confirm the actual exterior face bounds, separate from the interior groove.
    edge=A['outer_opening_height']/2
    for half,sign in (('Tray',-1),('Lid',1)):
        def lip_strip(a,b):
            return box(M-4,.05,Z+min(sign*a,sign*b),8,slot0-.10,b-a)
        collision('J5 exterior open inside height '+half,lip_strip(edge-.08,edge-.02),printed[half])
        guard=lip_strip(edge+.02,edge+.08)
        check('J5 exterior solid past requested height '+half,
              abs(printed[half].common(guard).Volume-guard.Volume)<1e-6)
    seat_front=A['edge_depth']+A['front_capture_slot']
    for half,probe_z in (('Tray',Z-A['height']/2-.14),
                         ('Lid',Z+A['height']/2+A['lid_body_top_clearance']+.10)):
        # At the inner wall plane the two side rails, rather than the open
        # center, form the rear wall of the flange slot.
        inner=A['cradle_center_relief_width']/2
        before=box(M+inner+.15,seat_front-.09,probe_z,1.5,.05,.04)
        after=before.translated(V(0,.13,0))
        collision('J5 front slot clear up to seat edge '+half,before,printed[half])
        check('J5 front slot closes at the seat edge '+half,
              abs(printed[half].common(after).Volume-after.Volume)<1e-6)
    depth=A['front_capture_vertical_depth']
    for half,edge,sign in (
        ('Tray',Z-A['height']/2,-1),
        ('Lid',Z+A['height']/2+A['lid_body_top_clearance'],1),
    ):
        def vertical(a,b):
            z0=min(edge+sign*a,edge+sign*b)
            return box(M-2,slot0+.1,z0,4,slot1-slot0-.2,b-a)
        collision('J5 vertical recess clear '+half,vertical(0,depth-.02),printed[half])
        guard=vertical(depth+.02,depth+.08)
        check('J5 vertical recess ends at specified depth '+half,
              abs(printed[half].common(guard).Volume-guard.Volume)<1e-6)
    body_half=A['width']/2+A['body_channel_side_gap']
    groove_side=body_half+A['front_capture_side_depth']
    # Probe the actual new side boundary on both halves and both sides.
    # At z = seam +/- 1 the corner rounds do not affect the slice.
    for half,test_z in (('Tray',Z-1),('Lid',Z+1)):
        for side in (-1,1):
            def lateral(a,b):
                x=M+(a if side>0 else -b)
                return box(x,slot0+.1,test_z,b-a,slot1-slot0-.2,.1)
            collision('J5 side recess clear '+half+' '+str(side),
                      lateral(body_half,groove_side-.02),printed[half])
            guard=lateral(groove_side+.02,groove_side+.08)
            check('J5 side recess ends at specified depth '+half+' '+str(side),
                  abs(printed[half].common(guard).Volume-guard.Volume)<1e-6)
    for half,test_z in (('Tray',Z-1),('Lid',Z+1)):
        for sign in (-1,1):
            test_x=M+sign*(body_half+.13)-.04
            before=box(test_x,seat_front-.09,test_z,.08,.05,.10)
            after=before.translated(V(0,.15,0))
            tag='J5 front wider notch real edge '+half+' '+str(sign)
            collision(tag+' clear before shoulder',before,printed[half])
            check(tag+' solid behind shoulder',
                  abs(printed[half].common(after).Volume-after.Volume)<1e-6)
    # Probes below/above the spring windows and along the side fences.
    low=Z-A['height']/2
    high=Z+A['height']/2
    top=high+A['lid_body_top_clearance']
    inner=A['cradle_center_relief_width']/2
    outer=A['width']/2
    guide=outer+A['body_channel_side_gap']
    rear=A['rear_stop_y']
    for half,seat,sgn in (('Tray',low,-1),('Lid',top,1)):
        solid=printed[half]
        z=min(seat,seat+sgn*.9)
        relief=box(M-inner+.02,T+.05,z,2*inner-.04,rear+1-T-.05,.9)
        collision('J5 open spring and wire relief '+half,relief,solid)
        for side in (-1,1):
            xp=lambda a,b: M+(a if side>0 else -b)
            # Contact continuously along each bare side of the metal body.
            z=min(seat,seat+sgn*.08)
            land=box(xp(inner+.04,outer-.04),T+.05,z,outer-inner-.08,end-T-.10,.08)
            check('J5 continuous edge bearing '+half+' '+str(side),
                  abs(solid.common(land).Volume-land.Volume)<1e-5)
            zg=Z+(0.35 if half=='Lid' else -.45)
            clear_side=box(xp(outer+.01,guide-.01),T+.05,zg,guide-outer-.02,10,.1)
            collision('J5 saddle side clearance '+half+' '+str(side),clear_side,solid)
            wall=box(xp(guide+.01,guide+.09),T+.05,zg,.08,10,.1)
            check('J5 lateral fence continuous '+half+' '+str(side),
                  abs(solid.common(wall).Volume-wall.Volume)<1e-6)
            zr=low+.11 if half=='Tray' else high-.21
            free=box(xp(inner+.15,outer-.15),rear-.12,zr,outer-inner-.30,.10,.10)
            stop=free.translated(V(0,.14,0))
            collision('J5 rear stop approach clear '+half+' '+str(side),free,solid)
            check('J5 edge stop at unchanged rear plane '+half+' '+str(side),
                  abs(solid.common(stop).Volume-stop.Volume)<1e-6)
    cx,cy,_=report['frames']['J6 active center']
    mouth=window(cx,cy).BoundBox
    for z in (L+.04,(L+H)/2-.025,H-.09):
        check_slice=box(mouth.XMin,mouth.YMin,z,mouth.XLength,mouth.YLength,.05)
        collision('OLED window fully open at Z %.2f'%z,check_slice,printed['Lid'])
        for px,py,w,d in ((mouth.XMin-.06,cy-.5,.05,1),
                          (mouth.XMax+.01,cy-.5,.05,1),
                          (cx-.5,mouth.YMin-.06,1,.05),
                          (cx-.5,mouth.YMax+.01,1,.05)):
            guard=box(px,py,z,w,d,.05)
            check('OLED straight wall at %.2f %.2f %.2f'%(px,py,z),
                  abs(printed['Lid'].common(guard).Volume-guard.Volume)<1e-6)
    b=refs['J6 PCB'].BoundBox
    pad=O['retainer_pad']
    for i in (1,2):
        part=printed['Retainer'+str(i)]
        cx,cy,z=report['frames']['OLED retainer %d pad center'%i]
        w,d=pad['width'],pad['length']
        contact=box(cx-w/2,cy-d/2,z-.1,w,d,.1)
        check('OLED retainer %d touches PCB mounting plane'%i,
              abs(z-b.ZMin)<1e-6 and
              abs(part.common(contact).Volume-contact.Volume)<1e-5)
        footprint=contact.BoundBox
        glass=refs['J6 glass'].BoundBox
        check('OLED retainer %d pad stays on bare PCB end'%i,
              b.XMin < footprint.XMin and footprint.XMax < b.XMax and
              b.YMin < footprint.YMin and footprint.YMax < b.YMax and
              (footprint.XMax<glass.XMin or footprint.XMin>glass.XMax))
    gap=report['oled_outline_locators_mm']['each_side_clearance']
    full_footprint=box(b.XMin,b.YMin,b.ZMax,b.XLength,b.YLength,L-b.ZMax)
    collision('OLED no vertical support above any part of PCB',full_footprint,printed['Lid'])
    for x in (b.XMin-gap+EPS,b.XMax-1.2):
        former=box(x,b.YMin+2,b.ZMax,1.2+gap-EPS,b.YLength-4,L-b.ZMax)
        collision('OLED marked ledge remains removed %.2f'%x,former,printed['Lid'])
    # Probe the complete former side-rail footprints below the roof so no
    # continuous baffle is reintroduced outside the middle of either PCB edge.
    gap=report['oled_outline_locators_mm']['each_side_clearance']
    for y in (b.YMin-gap-1.4,b.YMax+gap):
        former=box(b.XMin+8,y,b.ZMin,b.XLength-16,1.4,L-b.ZMin)
        collision('OLED no separate long edge baffle %.2f'%y,former,printed['Lid'])
    for vx,vy in ((1,0),(-1,0),(0,1),(0,-1)):
        name='OLED PCB edge stop %d/%d'%(vx,vy)
        near=refs['J6 PCB'].translated(V(vx*(gap-.02),vy*(gap-.02),0))
        far=refs['J6 PCB'].translated(V(vx*(gap+.02),vy*(gap+.02),0))
        collision(name+' clears nominal side play',near,printed['Lid'])
        check(name+' engages only after nominal side play',far.common(printed['Lid']).Volume>.03)

    # Any nominal boss/tray intrusion into the lid path before closure is a failure.
    for dz in (.2,1,2,4,8,12):
        raised = printed['Lid'].translated(V(0,0,dz))
        collision('lid z+'+str(dz),raised,printed['Tray'])
        for name,part in (refs|reserve).items():
            if not name.startswith('J6'):
                collision('lid z+'+str(dz)+' vs '+name,raised,part)
    checks['lid_lowering_steps']=6


def for_print(source,flip=False):
    shape=source.copy()
    if flip:
        shape.rotate(V(0,0,0),V(1,0,0),180)
    b=shape.optimalBoundingBox(False)
    shape.translate(V(-b.XMin,-b.YMin,-b.ZMin))
    return shape


def write_mesh(out,filename,shape):
    valid(filename,shape)
    mesh=MeshPart.meshFromShape(Shape=shape,LinearDeflection=.035,AngularDeflection=.15,Relative=False)
    path=out/(filename+'.stl')
    mesh.write(str(path))
    actual=Mesh.Mesh(str(path))
    # Reload the bytes the slicer receives, then test manifoldness and shell count.
    if not actual.isSolid() or actual.countComponents()!=1 or abs(actual.Volume-shape.Volume)>shape.Volume*.004:
        raise ValueError('Bad mesh '+filename+' '+str(actual.Volume))
    report['exports'][path.name]={'watertight':True, 'components':1,
        'size_mm':[round(x,3) for x in [actual.BoundBox.XLength,actual.BoundBox.YLength,actual.BoundBox.ZLength]],
        'triangles':actual.CountFacets,'cad_mm3':round(shape.Volume,3),'mesh_mm3':round(actual.Volume,3)}


def document(out):
    doc=App.newDocument('SimpleKVM')
    doc.Label='Simple-KVM '+cfg['revision']+' DRAFT'
    for group,objects in [('Case',printed),('ModuleEnvelopes',refs),('Clearances',reserve)]:
        folder=doc.addObject('App::DocumentObjectGroup',group)
        for name,shape in objects.items():
            obj=doc.addObject('Part::Feature',name.split()[0])
            obj.Label=name
            obj.Shape=shape
            folder.addObject(obj)
            obj.Visibility=(group!='Clearances')
    doc.recompute()
    filename=out/'simple-kvm.FCStd'
    doc.saveAs(str(filename))
    App.closeDocument(doc.Name)
    reopened=App.openDocument(str(filename))
    for item in reopened.Case.Group:
        valid(item.Label,item.Shape)
        if abs(item.Shape.Volume-printed[item.Label].Volume)>1e-3:
            raise ValueError('FCStd volume mismatch')
    check('reopened FCStd and checked case volumes',len(reopened.Case.Group)==len(printed))
    App.closeDocument(reopened.Name)


def run():
    global lower_add,upper_add,lower_cut,upper_cut
    dimensions()
    lower_add,upper_add,lower_cut,upper_cut = [],[],[],[]
    bottom = outline(0,0,Z).cut(outline(T,F,Z-F+EPS))
    cover = outline(0,Z,H-Z).cut(outline(T,Z-EPS,L-Z+EPS))
    lip_and_boss()
    for side,j,x in side_ports():
        c_cradle(j,x,side)
    # Check the mouth and engraving stay paired on the correct physical wall.
    for side,j,x in side_ports():
        a,b,c=report['frames'][j+' mouth']
        check(j+' outward mouth',
              abs(a-(-C['front_projection'] if side=='left' else W+C['front_projection']))<1e-5
              and abs(b-(x if side=='left' else D-x))<1e-5 and c==Z)
    a_cradle()
    saddle('U2 CTRL',B['mcu_x'],B['mcu_y'],B['mcu_size'])
    saddle('U1 HID',W-B['mcu_x'],B['mcu_y'],B['mcu_size'])
    saddle('U3 RS2227XN',M,D-B['switch_front_from_rear'],B['switch_size'])
    display()
    oled_wire=reserve['J6 header removed, wire exit']
    gap=oled_wire.BoundBox.ZMin-refs['U2 CTRL'].BoundBox.ZMax
    check('at least 1 mm extra below OLED wire envelope where it crosses the MCU',
          gap>=1-1e-7)
    report['stack_clearances_mm']={
        'oled_wire_bottom_to_mcu_top':round(gap,3),
        'oled_glass_to_lid_nominal_unrestrained':O['face_gap'],
        'usb_a_body_top_to_local_seat':A['lid_body_top_clearance'],
        'shell_screw_post_to_roof':S['post_gap']}
    reserve_auxiliary()
    check("OLED retainers only; no fasteners on U1/U2/U3", set(printed)=={"Retainer1","Retainer2"})
    printed['Tray']=carved(merge(bottom,lower_add),lower_cut)
    printed['Lid']=engrave(carved(merge(cover,upper_add),upper_cut),lid_marks(),'Lid')
    fit_samples=os.environ.get('ENCLOSURE_FIT_SAMPLES')=='1'
    report['fit_samples']=fit_samples
    verify()
    target=BASE/'output'
    target.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(prefix='stage-',dir=target) as tmp:
        out=Path(tmp)
        document(out)
        if fit_samples:
            write_mesh(out,'fit_io',for_print(io_sample()))
            write_mesh(out,'fit_oled',for_print(printed['Lid'].common(screen_crop),True))
        write_mesh(out,'retainer',for_print(printed['Retainer1']))
        write_mesh(out,'DRAFT_tray',for_print(printed['Tray']))
        write_mesh(out,'DRAFT_lid',for_print(printed['Lid'],True))
        report['sha256']={p.name:hashlib.sha256(p.read_bytes()).hexdigest()
                          for p in [BASE/'build.py',BASE/'dimensions.json',*sorted(out.iterdir())]}
        (out/'checks.json').write_text(json.dumps(report,indent=2,ensure_ascii=False)+'\n')
        for p in out.iterdir():
            p.replace(target/p.name)
    if not fit_samples:
        for name in ('fit_io.stl','fit_oled.stl'):
            (target/name).unlink(missing_ok=True)
    print('SIMPLE_KVM_BUILD_OK',len(printed),len(refs),checks,flush=True)


run()
