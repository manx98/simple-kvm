#!/usr/bin/env python3
"""Upgrade U1, U2, or both through J1. Linux; no device opened without --write."""
import argparse
import hashlib
import fcntl
import os
from pathlib import Path
import re
import struct
import subprocess
import tempfile
import time
import zlib

import kvmctl
import usb_isp

BEGIN, DATA, COMMIT, VERIFY, ROM, VERSION, ABORT = range(0x40,0x47)
U1_LIMIT=9*1024
U1_LAYOUT=2
U1_IMAGE="u1-hid-layout2-update.bin"

def checked_stage(directory):
    name=U1_IMAGE
    data=(directory/name).read_bytes()
    if not 0<len(data)<=U1_LIMIT or len(data)%256:
        raise ValueError('invalid U1 update image size; do not feed the SDI bundle here')
    lines=(directory/'SHA256SUMS').read_text().splitlines()
    entries=[x.split()[0] for x in lines if re.fullmatch('[0-9a-f]{64} [ *]'+re.escape(name),x)]
    if entries!=[hashlib.sha256(data).hexdigest()]:
        raise ValueError('U1 application SHA-256 does not match the build manifest')
    return data

def update_u1(dev,image,*,clock=time.monotonic,sleep=time.sleep):
    if not 0 < len(image) <= U1_LIMIT or len(image) % 256:
        raise ValueError('U1 layout 2 image must be page-aligned and at most 9 KiB')
    meta=struct.pack('<HI',len(image),zlib.crc32(image))
    def replayable(op, payload=b''):
        for attempt in range(15):
            try:
                return dev.command(op, payload)
            except (TimeoutError, kvmctl.DeviceRejected) as exc:
                if attempt == 14 or (isinstance(exc,kvmctl.DeviceRejected) and exc.status!=4):
                    raise
                sleep(.015)
    replayable(VERSION)
    try:
        dev.command(BEGIN,meta+bytes((0x4b,U1_LAYOUT)))
    except kvmctl.DeviceRejected as exc:
        if exc.status == 5:
            raise ValueError('U1 rejected the layout-2 start; verify J7/LinkE migration before retrying')
        raise
    try:
        for i in range(0,len(image),56):
            replayable(DATA,struct.pack('<H',i)+image[i:i+56])
    except (RuntimeError,OSError):
        # No COMMIT was sent: best-effort clear the receive state.
        try:
            dev.command(ABORT)
        except (RuntimeError,OSError):
            pass
        raise
    try:
        dev.command(COMMIT)
    except (TimeoutError,kvmctl.DeviceRejected) as exc:
        if isinstance(exc,kvmctl.DeviceRejected) and exc.status!=4:
            raise
        # A lost ACK is inconclusive. Never issue COMMIT again automatically.
    until=clock()+15
    while clock()<until:
        sleep(.35)
        try:
            dev.command(VERIFY,meta)
            return
        except (TimeoutError,kvmctl.DeviceRejected) as exc:
            if isinstance(exc,kvmctl.DeviceRejected) and exc.status not in (1,4,5):
                raise
    raise TimeoutError('U1 did not confirm the new image; will not reboot or write U2')

def path_for(device):
    name=Path(device).name
    sysnode=(Path('/sys/class/hidraw')/name/'device').resolve(strict=True)
    for p in (sysnode,*sysnode.parents):
        if (p/'idVendor').is_file() and (p/'idProduct').is_file():
            return p.name
    raise ValueError('could not identify the physical USB port for J1')

def wait_for_rom(path):
    end=time.monotonic()+15
    while time.monotonic()<end:
        try:
            target=usb_isp.single_isp()
        except ValueError as exc:
            if 'found 0' not in str(exc):
                raise
            time.sleep(.2)
            continue
        if target[0]!=path:
            raise ValueError('the ISP device is not on the original J1 USB path')
        return target
    raise TimeoutError('U2 did not appear in WCH ISP on J1; use WCH-LinkE on J8 if needed')

def wait_for_control(path):
    end=time.monotonic()+15
    while time.monotonic()<end:
        for item in Path('/sys/class/hidraw').glob('hidraw*'):
            try:
                node=Path('/dev')/item.name
                if path_for(node)!=path:
                    continue
                fd=os.open(str(node),os.O_RDWR|os.O_CLOEXEC)
                try:
                    fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
                    kvmctl.Device(fd,timeout=1).command(0)
                    return str(node)
                finally:
                    os.close(fd)
            except (OSError,RuntimeError,ValueError):
                continue
        time.sleep(.25)
    raise TimeoutError('U2 flash tool reported success, but the J1 control device did not reappear')

def prepare_rom(dev, u1=None, *, u1_only=False):
    route, _ = dev.command(0)
    if route != 0:
        raise ValueError('disconnect the switched USB-A path and unplug external peripherals before updating')
    if u1 is not None:
        try:
            dev.command(3)
        except kvmctl.DeviceRejected as exc:
            if exc.status not in (1,4):
                raise
        print('Updating U1 over SPI and checking its installed CRC…', flush=True)
        update_u1(dev, u1)
        print('U1 verified.', flush=True)
    if u1_only:
        if u1 is None:
            raise ValueError('missing U1 application')
        if dev.command(0)[0] != 0:
            raise ValueError('U1 was updated but the CTRL route is no longer off')
        return
    print('Requesting U2 factory ISP on the same J1 USB port…', flush=True)
    dev.command(ROM, b'KVM\x01')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device',help='J1 control /dev/hidrawN')
    p.add_argument('--images',type=Path,default=usb_isp.IMAGES)
    mode=p.add_mutually_exclusive_group()
    mode.add_argument('--u1-only',action='store_true',help='only update the U1 application through J1; leave U2 running')
    mode.add_argument('--u2-only',action='store_true',help='skip U1 entirely; only write U2')
    p.add_argument('--write',action='store_true',help='explicitly start the selected update')
    a=p.parse_args()
    if not a.write:
        actions = ([] if a.u2_only else ['U1 SPI stage/verify']) + ([] if a.u1_only else ['U2 factory USB ISP on the same J1 cable'])
        print('Plan: J1 HID → ' + ' → '.join(actions))
        print('No device opened. For a real update, pass --device /dev/hidrawN --write.')
        return
    if not a.device:
        p.error('--write requires J1 --device /dev/hidrawN')
    try:
        node=Path(a.device).resolve(strict=True)
        if node.parent!=Path('/dev') or not re.fullmatch(r'hidraw[0-9]+',node.name):
            raise ValueError('choose the J1 control hidraw node')
        u1=None if a.u2_only else checked_stage(a.images)
        if not a.u1_only:
            binary=usb_isp.find_wchisp()
            if not binary:
                raise ValueError('install wchisp with CH32X033 support before starting an update')
            _,u2,digest=usb_isp.checked_image(a.images,'u2')
            # Keep the initial probe read-only; in particular never act if another
            # WCH device is already in ISP before changing the connected board.
            try:
                usb_isp.single_isp()
            except ValueError as exc:
                if 'found 0' not in str(exc):
                    raise
            else:
                raise ValueError('a WCH ISP device is already present; leave only J1 control connected')
        physical=path_for(node)
        fd=os.open(str(node),os.O_RDWR|os.O_CLOEXEC)
        try:
            fcntl.flock(fd,fcntl.LOCK_EX|fcntl.LOCK_NB)
            dev=kvmctl.Device(fd,timeout=5)
            prepare_rom(dev, u1, u1_only=a.u1_only)
        finally:
            os.close(fd)
        if a.u1_only:
            return
        target=wait_for_rom(physical)
        uid=usb_isp.identify(binary,for_write=True)
        if target!=usb_isp.single_isp():
            raise ValueError('U2 USB device changed; refusing to start a write')
        with tempfile.TemporaryDirectory(prefix='simple-kvm-j1-') as window:
            fname=Path(window)/'u2-controller.bin'
            fname.write_bytes(u2)
            print('Writing U2 %s SHA-256=%s' % (uid,digest),flush=True)
            subprocess.run([binary,'flash',str(fname)],check=True,timeout=120)
        print('U2 flash tool reported success; J1 control is back at ' + wait_for_control(physical))
    except (OSError,RuntimeError,ValueError,subprocess.SubprocessError) as exc:
        p.exit(1,'j1_update: %s\n' % exc)

if __name__=='__main__':
    main()
