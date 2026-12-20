#!/usr/bin/env python3
"""Plan or explicitly run a single Simple KVM WCH factory USB ISP update (Linux)."""
import argparse
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

PROJECT = Path(__file__).resolve().parents[2]
IMAGES = PROJECT / 'firmware' / '.build' / 'images'
LOCAL_WCHISP = PROJECT / "firmware" / ".tools" / "wchisp" / "wchisp"

def find_wchisp():
    if LOCAL_WCHISP.is_file() and os.access(LOCAL_WCHISP, os.X_OK):
        return str(LOCAL_WCHISP)
    return shutil.which("wchisp")

USB = Path('/sys/bus/usb/devices')
NAMES = {'u1': ('J2 HID', 'u1-hid.bin'), 'u2': ('J1 CTRL', 'u2-controller.bin')}

def single_isp(root=USB):
    devices = []
    for node in root.iterdir():
        try:
            vid = (node / 'idVendor').read_text().strip().lower()
            pid = (node / 'idProduct').read_text().strip().lower()
            if (vid, pid) in (('4348', '55e0'), ('1a86', '55e0')):
                devices.append((node.name, (node / 'busnum').read_text().strip(),
                                (node / 'devnum').read_text().strip()))
        except FileNotFoundError:
            continue
    if len(devices) != 1:
        raise ValueError('Expected exactly one WCH ISP device, found %d. Put only the target in BOOT.' % len(devices))
    return devices[0]

def checked_image(directory, role):
    image = directory / NAMES[role][1]
    manifest = (directory / 'SHA256SUMS').read_text().splitlines()
    matches = [m.group(1) for line in manifest
               if (m := re.fullmatch(r'([0-9a-f]{64}) [ *]' + re.escape(image.name), line))]
    if len(matches) != 1:
        raise ValueError('Expected one SHA-256 entry for ' + image.name)
    data = image.read_bytes()
    if not 0 < len(data) <= 62 * 1024:
        raise ValueError('Image is empty or too large for CH32X033')
    digest = hashlib.sha256(data).hexdigest()
    if digest != matches[0]:
        raise ValueError('SHA-256 mismatch for ' + image.name)
    return image, data, digest

def normalize_uid(uid):
    if not re.fullmatch(r'[0-9A-Fa-f]{2}(?:[- :][0-9A-Fa-f]{2}){7,15}|[0-9A-Fa-f]{16,32}', uid):
        raise ValueError('Invalid chip UID')
    return re.sub(r'[- :]', '', uid).lower()

def identify(binary, *, for_write=False):
    info = subprocess.run([binary, 'info'], capture_output=True, text=True, timeout=15,
                          check=True, env={**os.environ, 'NO_COLOR': '1'})
    report = info.stdout + '\n' + info.stderr
    if not re.search(r'\bChip:\s+CH32X033(?:F8P6)?(?:\b|\[)', report):
        raise ValueError('wchisp did not identify the device as CH32X033. Use a version with X033 support.')
    found = re.search(r'Chip UID:\s*([0-9a-fA-F:-]+)', report)
    if not found:
        raise ValueError('Cannot read chip UID; did not start a write')
    if for_write:
        # New wchisp prints the option registers rather than a single bool.
        # CH32X033 RDPR 0xA5 allows reading; all-one WRPR means no pages locked.
        legacy = re.search(r'\bCode Flash protected:\s*(true|false)\b', report, re.I)
        rdpr = re.search(r'^\s*\[7:0\]\s+RDPR\s+0x([0-9a-f]+)\b', report, re.M | re.I)
        wrpr = re.search(r'^WRPR:\s*0x([0-9a-f]+)\b', report, re.M | re.I)
        allowed = ((legacy.group(1).lower() == 'false') if legacy else
                   bool(rdpr and wrpr and int(rdpr.group(1), 16) == 0xA5
                        and int(wrpr.group(1), 16) == 0xFFFFFFFF))
        if not allowed:
            raise ValueError("Cannot confirm that flash is unprotected; no protection setting was changed")
    return normalize_uid(found.group(1))

def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('target', choices=NAMES)
    mode = p.add_mutually_exclusive_group()
    mode.add_argument('--probe', action='store_true', help='read identity only after one chip enters ISP')
    mode.add_argument('--write', action='store_true', help='write the verified target image')
    p.add_argument('--usb-path', help='Linux physical path printed by --probe')
    p.add_argument('--uid', help='UID previously obtained for this chip via --probe')
    a = p.parse_args()
    port, name = NAMES[a.target]
    print('%s: use %s; firmware %s' % (a.target.upper(), port, IMAGES / name), flush=True)
    if not (a.probe or a.write):
        print('Plan only. No device was opened.')
        return
    if a.write and (not a.usb_path or not a.uid):
        p.error('--write requires matching --usb-path and --uid from --probe')
    try:
        binary = find_wchisp()
        if not binary:
            raise ValueError('wchisp not installed; use WCHISPTool or install a version with CH32X033 support')
        device = single_isp()
        if a.write and device[0] != a.usb_path:
            raise ValueError('USB topology path does not match; did not start a write')
        uid = identify(binary, for_write=a.write)
        if device != single_isp():
            raise ValueError('ISP device changed during identification; did not start a write')
        if a.probe:
            print('usb_path=%s uid=%s (read only)' % (device[0], uid))
            return
        if uid != normalize_uid(a.uid):
            raise ValueError('Chip UID does not match; did not start a write')
        path, image, digest = checked_image(IMAGES, a.target)
        print('Writing %s sha256=%s to confirmed chip %s' % (path.name, digest, uid), flush=True)
        with tempfile.TemporaryDirectory(prefix='simple-kvm-isp-') as scratch:
            payload = Path(scratch) / path.name
            payload.write_bytes(image)
            if device != single_isp():
                raise ValueError('ISP device changed before write')
            subprocess.run([binary, 'flash', str(payload)], timeout=120, check=True)
    except (OSError, ValueError, subprocess.SubprocessError) as exc:
        p.exit(1, 'usb_isp: %s\n' % exc)

if __name__ == '__main__':
    main()
