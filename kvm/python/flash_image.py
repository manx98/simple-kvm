#!/usr/bin/env python3
"""Create a 32 KiB FAT12 superfloppy containing KVM.PYZ; not MCU firmware."""
import argparse
from pathlib import Path
import struct

SECTOR = 512
TOTAL = 64
DATA = 4  # boot + two one-sector FATs + one-sector fixed root


def long_entry(long_name, short_name):
    """Single VFAT directory slot; the display name and the DOS alias differ."""
    chars=long_name.encode('utf-16-le')+b'\0\0'
    if len(chars)>26 or len(short_name)!=11:
        raise ValueError('unsupported VFAT entry')
    chars=chars.ljust(26,b'\xff')
    checksum=0
    for value in short_name:
        checksum=(((checksum&1)<<7)+(checksum>>1)+value)&255
    return b'\x41'+chars[:10]+bytes((0x0f,0,checksum))+chars[10:22]+b'\0\0'+chars[22:]


def build(payload, sectors=TOTAL, launcher=None, windows=None):
    if not 8 <= sectors <= 174:
        raise ValueError('FAT12 geometry out of range for single-sector FATs')
    if not 0 < len(payload) <= (sectors-DATA)*SECTOR:
        raise ValueError('KVM.PYZ does not fit the selected FAT12 image')
    # Linux vfat showexec assigns execute modes from the DOS alias extension.
    # The visible names still give Windows its real .BAT and Linux its .SH.
    extra=[x for x in (('START.SH',b'KVMSTARTCOM',launcher),
                       ('START.BAT',b'WINSTARTTXT',windows)) if x[2] is not None]
    if any(not 0 < len(script) <= SECTOR for _,_,script in extra) or len(payload) > (sectors-DATA-len(extra))*SECTOR:
        raise ValueError('Each launcher requires one free sector')
    disk = bytearray(sectors*SECTOR)
    disk[0:3] = b'\xeb\x3c\x90'
    disk[3:11] = b'SIMPLEKV'
    struct.pack_into('<HBHBHHBHHHII', disk, 11, 512, 1, 1, 2, 16, sectors, 0xf8, 1, 1, 1, 0, 0)
    disk[36:39] = b'\x80\x00\x29'
    struct.pack_into('<I', disk, 39, 0x534b564d)
    disk[43:54] = b'SIMPLEKVM  '
    disk[54:62] = b'FAT12   '
    disk[510:512] = b'\x55\xaa'
    fat = bytearray(SECTOR)
    fat[:3] = b'\xf8\xff\xff'
    clusters = (len(payload)+SECTOR-1)//SECTOR
    def fat_entry(i, entry):
        position = i+i//2
        old = struct.unpack_from('<H', fat, position)[0]
        entry = (old & 15) | (entry << 4) if i & 1 else (old & 0xf000) | entry
        struct.pack_into('<H', fat, position, entry)
    for i in range(2, 2+clusters):
        fat_entry(i, 0xfff if i == 1+clusters else i+1)
    for i in range(len(extra)):
        fat_entry(sectors-DATA+2-len(extra)+i,0xfff)
    disk[SECTOR:2*SECTOR] = disk[2*SECTOR:3*SECTOR] = fat
    root = 3*SECTOR
    disk[root:root+12] = b'SIMPLEKVM  \x08'
    root += 32
    disk[root:root+12] = b'KVM     PYZ\x21'  # archive + read-only
    struct.pack_into('<H', disk, root+24, 0x5d94)  # valid DOS date, deterministic
    struct.pack_into('<HI', disk, root+26, 2, len(payload))
    disk[DATA*SECTOR:DATA*SECTOR+len(payload)] = payload
    for i,(name,alias,script) in enumerate(extra):
        root+=32
        disk[root:root+32]=long_entry(name,alias)
        root+=32
        disk[root:root+12]=alias+b'\x21'
        struct.pack_into('<H',disk,root+24,0x5d94)
        sector=sectors-len(extra)+i
        struct.pack_into('<HI',disk,root+26,sector-DATA+2,len(script))
        disk[sector*SECTOR:sector*SECTOR+len(script)]=script
    return disk


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--sectors', type=int, default=TOTAL)
    p.add_argument('payload', type=Path)
    p.add_argument('image', type=Path)
    args = p.parse_args()
    args.image.write_bytes(build(args.payload.read_bytes(),args.sectors))
    print('{}: {} bytes, before MSC code'.format(args.image, args.sectors*SECTOR))
