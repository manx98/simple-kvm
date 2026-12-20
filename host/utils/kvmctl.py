#!/usr/bin/env python3
"""Send framed commands to an explicitly selected Simple KVM hidraw device."""
import argparse
try:
    import fcntl
except ImportError:
    fcntl = None  # The packet codec is also used by the native Windows client.
import os
from pathlib import Path
import secrets
import select
import sys
import time

FRAME_SIZE = 64
MAX_DATA = 59

def crc8(data):
    crc = 0
    for byte in data:
        crc ^= byte
        for _ in range(8):
            crc = ((crc << 1) ^ (7 if crc & 128 else 0)) & 255
    return crc

def pack(seq, op, payload=b''):
    if len(payload) > MAX_DATA:
        raise ValueError('USB request exceeds 59 payload bytes')
    body = (bytes((0xa5, seq, op, len(payload))) + payload).ljust(63, b'\0')
    return body + bytes((crc8(body),))

def unpack(report, seq):
    if len(report) != FRAME_SIZE or report[0] != 0x5a or report[1] != seq:
        return None
    n = report[3]
    if n > MAX_DATA or any(report[4 + n:63]) or crc8(report[:63]) != report[63]:
        return None
    return report[2], report[4:4+n]

class DeviceRejected(RuntimeError):
    def __init__(self, op, status):
        self.op, self.status = op, status
        super().__init__('device rejected op 0x%02x: status 0x%02x' % (op, status))

class Device:
    def __init__(self, fd, timeout=1.0):
        self.fd = fd
        self.seq = secrets.randbelow(256)
        self.timeout = timeout

    def command(self, op, payload=b''):
        try:
            return self._command_once(op, payload)
        except DeviceRejected as exc:
            if exc.status != 10:  # Only a sequence conflict proves nothing was executed.
                raise
            return self._command_once(op, payload)

    def _command_once(self, op, payload):
        seq = self.seq
        self.seq = (seq + 1) & 255
        request = b'\0' + pack(seq, op, payload)   # hidraw write prefix: no report ID
        if os.write(self.fd, request) != len(request):
            raise OSError('short HID write')
        deadline = time.monotonic() + self.timeout
        while True:
            remaining = deadline - time.monotonic()
            if remaining <= 0 or not select.select([self.fd], [], [], remaining)[0]:
                raise TimeoutError('no valid reply (command may have executed; not retried)')
            report = os.read(self.fd, FRAME_SIZE)
            if not report:
                raise OSError('control device disconnected')
            result = unpack(report, seq)
            if result is not None:
                status, data = result
                if len(data) != 4 or data[0] != op or data[1] != 1:
                    continue
                if status != 0:
                    raise DeviceRejected(op, status)
                return data[2:]

def update_screen(device, framebuffer):
    if len(framebuffer) != 512:
        raise ValueError('framebuffer must be exactly 512 bytes (128 columns × 4 pages)')
    for page in range(4):
        for column in range(0, 128, 57):
            chunk = framebuffer[page*128 + column:page*128 + min(128, column+57)]
            device.command(0x21, bytes((page, column)) + chunk)

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device', required=True, help='controller USB HID, e.g. /dev/hidraw2')
    sub = p.add_subparsers(dest='op', required=True)
    sub.add_parser('status')
    sub.add_parser('release')
    keyboard = sub.add_parser('keyboard', help='set boot keyboard state by numeric HID usage')
    keyboard.add_argument('--modifiers', type=lambda x: int(x, 0), choices=range(256), default=0, metavar='MASK')
    keyboard.add_argument('keys', nargs='*', type=lambda x: int(x, 0), metavar='HID_USAGE')
    switch = sub.add_parser('switch')
    switch.add_argument('port', type=int, choices=(0, 1, 2))
    mouse = sub.add_parser('mouse')
    mouse.add_argument('dx', type=int, choices=range(-127, 128), metavar='DX')
    mouse.add_argument('dy', type=int, choices=range(-127, 128), metavar='DY')
    mouse.add_argument('--wheel', type=int, choices=range(-127, 128), default=0, metavar='WHEEL')
    mouse.add_argument('--buttons', type=int, choices=range(8), default=0)
    sub.add_parser('oled-init')
    display = sub.add_parser('oled-display')
    display.add_argument('enabled', type=int, choices=(0, 1))
    frame = sub.add_parser('oled-frame')
    frame.add_argument('file', type=Path, help='512 bytes, SSD1306 page order')
    args = p.parse_args()
    if args.op == 'keyboard' and (len(args.keys) > 6 or len(set(args.keys)) != len(args.keys)
                                  or any(not 4 <= key <= 0x65 for key in args.keys)):
        p.error('keyboard accepts up to six distinct HID usages in 0x04–0x65')
    device_path = Path(args.device).resolve()
    if device_path.parent != Path('/dev') or not device_path.name.startswith('hidraw') or not device_path.name[6:].isdigit():
        p.error('--device must resolve to a specific /dev/hidrawN controller port')
    try:
        bitmap = args.file.read_bytes() if args.op == 'oled-frame' else None
        fd = os.open(str(device_path), os.O_RDWR | os.O_CLOEXEC)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            device = Device(fd)
            try:
                route, flags = device.command(0)  # validate controller protocol before acting
            except DeviceRejected as exc:
                # A correctly framed busy/unknown status confirms the protocol,
                # but a release must remain possible if renewing the lease fails.
                if args.op != 'release' or exc.status not in (1, 4):
                    raise
                route, flags = 255, 0
            if args.op == 'status':
                print('route=%s oled_initialized=%d oled_on=%d release_pending=%d oe_available=%d' %
                      ({0:'off', 1:'1', 2:'2'}.get(route, 'unknown'),
                       bool(flags & 1), bool(flags & 2), bool(flags & 4), bool(flags & 8)))
            elif args.op == 'keyboard':
                device.command(1, bytes((args.modifiers, 0, *args.keys)).ljust(8, b'\0'))
            elif args.op == 'release':
                device.command(3)
            elif args.op == 'switch':
                device.command(0x10, bytes((args.port,)))
            elif args.op == 'mouse':
                device.command(2, bytes((args.buttons, args.dx & 255, args.dy & 255, args.wheel & 255)))
            elif args.op == 'oled-init':
                device.command(0x20)
            elif args.op == 'oled-display':
                device.command(0x22, bytes((args.enabled,)))
            else:
                update_screen(device, bitmap)
        finally:
            os.close(fd)
    except (OSError, ValueError, RuntimeError) as exc:
        p.exit(1, 'kvmctl: %s\n' % exc)

if __name__ == '__main__':
    main()
