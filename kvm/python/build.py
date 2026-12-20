#!/usr/bin/env python3
"""Build the single-file controller using the Python standard library only."""
import argparse
import io
import tarfile
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED

root = Path(__file__).resolve().parent

def build(out, full=False, mock=False, xz=False):
    ui = root.parent / 'web/dist' if full else root / 'ui'
    if not (ui / 'index.html').is_file():
        raise SystemExit('Build web/dist first for --full')
    files = {p.name:p for p in (root/'__main__.py', root/'controller.py', root/'video.py', root/'kvmctl.py',root/'winapi.py',root/'win_hid.py',root/'win_video.py')}
    for path in ui.rglob('*'):
        if path.is_file() and not path.name.startswith(('.', 'mock-')):
            files['ui/' + path.relative_to(ui).as_posix()] = path
    if mock:
        for path in (root/'ui').glob('mock-*.jpg'):
            files['ui/' + path.name] = path
    packed=None
    if xz:
        obj=io.BytesIO()
        with tarfile.open(fileobj=obj,mode='w:xz',preset=9) as tar:
            for name in sorted(files):
                data=files[name].read_bytes()
                dest=name if name.startswith('ui/') else 'code/'+('kvm_app.py' if name=='__main__.py' else name)
                entry=tarfile.TarInfo(dest)
                entry.size=len(data)
                tar.addfile(entry,io.BytesIO(data))
        files={'__main__.py':root/'packed_main.py'}
        packed=obj.getvalue()
    with out.open('wb') as dest:
        dest.write(b'#!/usr/bin/env python3\n')
        with ZipFile(dest, 'w', compression=ZIP_DEFLATED) as archive:
            for name, path in sorted(files.items()):
                archive.writestr(ZipInfo(name), path.read_bytes(), ZIP_DEFLATED)
            if packed is not None:
                archive.writestr(ZipInfo('payload.tar.xz'),packed)
    out.chmod(0o755)
    return out.stat().st_size

if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--full', action='store_true', help='embed the existing React UI instead of the compact UI')
    p.add_argument('--xz', action='store_true', help='compress embedded web resources with stdlib LZMA')
    p.add_argument('--mock', action='store_true', help='include two synthetic MJPEG sources in the bundle')
    p.add_argument('--output', type=Path, default=root.parent/'simple-kvm-control.pyz')
    args = p.parse_args()
    size = build(args.output, args.full, args.mock, args.xz)
    print('{}: {} bytes ({:.2f} KiB)'.format(args.output, size, size/1024))
