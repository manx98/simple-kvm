#!/usr/bin/env python3
"""Generate a paired, read-only FAT12 disk split across U2 then U1."""
import argparse
from pathlib import Path
import hashlib
import re
import sys
import struct
import zlib

firmware=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(firmware.parent/'kvm/python'))
from flash_image import build

defs={key:int(value,0) for key,value in re.findall(
    r'(?m)^#define U1_([A-Z_]+) (0x[0-9a-f]+|[0-9]+)$',
    (firmware/'update/layout.h').read_text())}
BOOT,APP,PAGE,END=(defs[k] for k in ('BOOT_SIZE','APP_SIZE','PAGE_SIZE','FLASH_SIZE'))
U1=BOOT+2*APP+2*PAGE
U2=0x3800
LOCAL=END-U2
LAUNCH_COUNT=2
LAUNCH_BYTES=LAUNCH_COUNT*512
LAUNCH_ADDR=U2-LAUNCH_BYTES
LAUNCHER=firmware.parent/'kvm/python/START.SH'
WIN_LAUNCHER=LAUNCHER.with_name('START.BAT')


def prepare(directory, payload):
    directory.mkdir(parents=True,exist_ok=True)
    sectors=(len(payload)+511)//512+4+LAUNCH_COUNT
    if not LOCAL < sectors*512 <= LOCAL+END-U1-PAGE:
        raise ValueError('image must span U2 and U1 and fit both banks')
    # CRC identifies U1 bytes, not the U2-only metadata or launcher overlay.
    disk=build(payload,sectors,LAUNCHER.read_bytes(),WIN_LAUNCHER.read_bytes())
    shard=bytes(disk[LOCAL:-LAUNCH_BYTES])+bytes(LAUNCH_BYTES)
    crc=zlib.crc32(shard)
    (directory/'u1-storage.bin').write_bytes(shard)
    data='#ifndef KVM_DISK_LAYOUT_H\n#define KVM_DISK_LAYOUT_H\n'
    for k,v in dict(DISK_U1_ADDR=U1,DISK_U2_ADDR=U2,DISK_SECTORS=sectors,
                    DISK_LOCAL_BYTES=LOCAL,DISK_REMOTE_BYTES=len(disk)-LOCAL,
                    DISK_LAUNCH_ADDR=LAUNCH_ADDR,DISK_LAUNCH_SECTORS=LAUNCH_COUNT,
                    DISK_ID=crc).items():
        data+='#define {} 0x{:x}u\n'.format(k,v)
    (directory/'disk_layout.h').write_text(data+'#endif\n')
    (directory/'disk.fat').write_bytes(disk)
    print('FAT12 {} B; U2 {} B, U1 {} B; SHA256 {}'.format(len(disk),LOCAL,len(disk)-LOCAL,hashlib.sha256(disk).hexdigest()))


def combine(directory):
    disk=(directory/'disk.fat').read_bytes()
    for chip,address,part,code in [('u1',U1,(directory/'u1-storage.bin').read_bytes(),'u1-hid.bin'),
                                  ('u2',LAUNCH_ADDR,disk[-LAUNCH_BYTES:]+disk[:LOCAL],'u2-controller.bin')]:
        prefix=(directory/code).read_bytes()
        if len(prefix)>address or address+len(part)>END:
            raise ValueError(chip+' firmware and disk overlap or exceed flash')
        image=prefix.ljust(address,b'\xff')+part
        if chip=='u1':
            if len(image)>END-PAGE:
                raise ValueError('U1 media overlaps publication record')
            record=struct.pack('<III',0x324d564b,len(part),zlib.crc32(part))
            record+=struct.pack('<I',zlib.crc32(record))
            image=image.ljust(END-PAGE,b'\xff')+record.ljust(PAGE,b'\xff')
        (directory/(chip+'-with-ctrl-disk.bin')).write_bytes(image)
        print('{} code {} B; disk at {:#06x}, {} B; free at end {} B'
              .format(chip,len(prefix),address,len(part),END-address-len(part)))


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action',choices=['prepare','combine'])
    p.add_argument('directory',type=Path)
    p.add_argument('payload',type=Path,nargs='?')
    args=p.parse_args()
    if args.action=='prepare':
        prepare(args.directory,args.payload.read_bytes())
    else:
        combine(args.directory)
