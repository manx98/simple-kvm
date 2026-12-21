#!/usr/bin/env python3
"""Update the U1 storage shard and paired U2 image through CTRL only (Linux)."""
import argparse
import fcntl
import hashlib
import os
from pathlib import Path
import re
import struct
import subprocess
import time
import zlib

import j1_update
import kvmctl
import usb_isp

VERSION, BEGIN, DATA, COMMIT, VERIFY, ABORT, EXPECT = range(0x48, 0x4f)
LIMIT = 0xf700-0x5a00
LOCAL_OPTIONS = (0xb800, 0xc000)  # old and expanded U2 disk partitions
OVERLAY = 1024


def verified_file(directory,name):
    content=(directory/name).read_bytes()
    lines=(directory/'SHA256SUMS.disk').read_text().splitlines()
    actual=hashlib.sha256(content).hexdigest()
    expected=[line.split()[0] for line in lines
              if re.fullmatch(r'[0-9a-f]{64} [ *]'+re.escape(name),line)]
    if expected!=[actual]:
        raise ValueError('Disk manifest mismatch: '+name)
    return content


def bundle(directory):
    shard=verified_file(directory,'u1-storage.bin')
    disk=verified_file(directory,'disk.fat')
    image=verified_file(directory,'u2-with-ctrl-disk.bin')
    _,u2,digest=usb_isp.checked_image(directory,'u2')
    local=len(disk)-len(shard)
    if local not in LOCAL_OPTIONS or not 0<len(shard)<=LIMIT or len(shard)%512:
        raise ValueError('U1 storage size or disk geometry invalid')
    if shard!=disk[local:-OVERLAY]+bytes(OVERLAY):
        raise ValueError('U1 shard does not match disk')
    if image!=u2 or len(u2)!=63488 or u2[len(u2)-local-OVERLAY:]!=disk[-OVERLAY:]+disk[:local]:
        raise ValueError('U2 partition does not match disk')
    return shard,u2,digest


def check_unmounted(physical, root=Path('/sys'), mountinfo=Path('/proc/self/mountinfo')):
    path=(root/'bus/usb/devices'/physical).resolve(strict=True)
    busy=set()
    for item in (root/'class/block').iterdir():
        try:
            if path not in item.resolve(strict=True).parents:
                continue
            busy.add((item/'dev').read_text().strip())
        except OSError:
            continue
    mounts=[line.split() for line in mountinfo.read_text().splitlines()]
    used=[entry[4] for entry in mounts if len(entry)>4 and entry[2] in busy]
    if used:
        raise ValueError('Unmount the SIMPLEKVM drive before updating: '+', '.join(used))


def update_storage(dev,shard,*,sleep=time.sleep,clock=time.monotonic):
    if not 0<len(shard)<=LIMIT or len(shard)%512:
        raise ValueError('Page-aligned U1 disk shard out of bounds')
    meta=struct.pack('<HI',len(shard),zlib.crc32(shard))

    def replayable(op,payload=b''):
        for attempt in range(15):
            try:
                return dev.command(op,payload)
            except (TimeoutError,kvmctl.DeviceRejected) as exc:
                if attempt==14 or (isinstance(exc,kvmctl.DeviceRejected) and exc.status!=4):
                    raise
                sleep(.015)

    try:
        replayable(VERSION)
    except kvmctl.DeviceRejected as exc:
        if exc.status in (2,5,8):
            raise ValueError('This board does not have the storage-update firmware; migrate once first')
        raise
    replayable(BEGIN,meta+b'D\x01')
    try:
        for at in range(0,len(shard),56):
            replayable(DATA,struct.pack('<H',at)+shard[at:at+56])
    except (OSError,RuntimeError):
        try: dev.command(ABORT)
        except (OSError,RuntimeError): pass
        raise
    try:
        dev.command(COMMIT)
    except (TimeoutError,kvmctl.DeviceRejected) as exc:
        if isinstance(exc,kvmctl.DeviceRejected) and exc.status!=4:
            raise
        # Never send COMMIT again after an ambiguous result.
    until=clock()+12
    while clock()<until:
        try:
            dev.command(VERIFY,meta)
            return
        except (TimeoutError,kvmctl.DeviceRejected) as exc:
            if isinstance(exc,kvmctl.DeviceRejected) and exc.status not in (1,4,5):
                raise
            sleep(.25)
    raise TimeoutError('U1 storage verification failed; U2 was not written. Retry with the same trusted package.')


def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--images',required=True,type=Path,help='directory produced by make disk-images')
    p.add_argument('--device',help='exact J1 CTRL hidraw node')
    p.add_argument('--u2-uid',help='known U2 chip UID')
    p.add_argument('--u1-only',action='store_true',
                   help='repair or initialize U1 storage only; U2 must already match the bundle')
    p.add_argument('--write',action='store_true',help='actually update both pieces of the read-only drive')
    a=p.parse_args()
    if a.write and (not a.device or (not a.u1_only and not a.u2_uid)):
        p.error('--write needs --device; updating U2 also needs the known --u2-uid')
    try:
        shard,image,digest=bundle(a.images)
        if not a.write:
            print('Verified bundle: U1 storage {} B, U2 image {} B; no device opened.'.format(len(shard),len(image)))
            return
        node=Path(a.device).resolve(strict=True)
        if node.parent!=Path('/dev') or not re.fullmatch(r'hidraw[0-9]+',node.name):
            raise ValueError('Select the exact J1 CTRL hidraw node')
        if not a.u1_only:
            uid=usb_isp.normalize_uid(a.u2_uid)
            binary=usb_isp.find_wchisp()
            if not binary:
                raise ValueError('Install wchisp with CH32X033 support')
            try:
                usb_isp.single_isp()
            except ValueError as exc:
                if 'found 0' not in str(exc):
                    raise
            else:
                raise ValueError('Unplug the other WCH ISP device before proceeding')
        physical=j1_update.path_for(node)
        check_unmounted(physical)
        # Store the verified image off the drive before sending any writes.
        import tempfile
        with tempfile.TemporaryDirectory(prefix='simple-kvm-disk-update-') as work:
            payload=Path(work)/'u2-controller.bin'
            payload.write_bytes(image)
            fd=os.open(str(node),os.O_RDWR|os.O_CLOEXEC|os.O_NOFOLLOW)
            try:
                fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                dev=kvmctl.Device(fd,timeout=3)
                if dev.command(0)[0]!=0:
                    raise ValueError('Disconnect the USB-A data route before updating')
                if a.u1_only:
                    try:
                        dev.command(EXPECT,struct.pack('<HI',len(shard),zlib.crc32(shard)))
                    except kvmctl.DeviceRejected as exc:
                        raise ValueError('U2 is not running the paired image from this bundle') from exc
                print('Updating U1 storage through CTRL…',flush=True)
                update_storage(dev,shard)
                print('U1 storage readback CRC passed.',flush=True)
                if a.u1_only:
                    print('U2 was not written. Reconnect CTRL to remount the disk.')
                    return
                check_unmounted(physical)
                j1_update.prepare_rom(dev)
            finally:
                os.close(fd)
            target=j1_update.wait_for_rom(physical)
            if usb_isp.identify(binary,for_write=True)!=uid or target!=usb_isp.single_isp():
                raise ValueError('U2 physical port or UID mismatch; no U2 write was issued')
            print('Writing paired U2 image SHA-256 '+digest,flush=True)
            subprocess.run([binary,'flash',str(payload)],check=True,timeout=120)
        print('CTRL has reappeared at '+j1_update.wait_for_control(physical))
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
        p.exit(1,'ctrl_disk_update: '+str(exc)+'\n')


if __name__=='__main__':
    main()
