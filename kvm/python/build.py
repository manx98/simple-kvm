#!/usr/bin/env python3
"""Build the single-file controller using the Python standard library only."""
import argparse
import ast
import lzma
import tokenize
import io
import struct
from pathlib import Path
from zipfile import ZipFile, ZipInfo, ZIP_DEFLATED, ZIP_STORED

root = Path(__file__).resolve().parent

def compact_source(data):
    """Reduce firmware disk usage without changing the Python AST."""
    source = data.decode('utf-8')
    lines = source.splitlines(keepends=True)
    original = ast.parse(data)
    # Drop only standalone leading docstrings that have known source spans.
    # Keep otherwise empty bodies valid and preserve lines in multiline strings.
    for node in ast.walk(original):
        if not isinstance(node,(ast.Module,ast.ClassDef,ast.FunctionDef,ast.AsyncFunctionDef)):
            continue
        body = node.body
        if not isinstance(body, list) or len(body) < 2:
            continue
        doc = body[0]
        if not (isinstance(doc, ast.Expr) and
                isinstance(getattr(doc.value, 'value', None), str) and
                getattr(doc, 'end_lineno', None) and
                not lines[doc.end_lineno-1].encode()[doc.end_col_offset:].strip()):
            continue
        lines[doc.lineno-1:doc.end_lineno] = ['\n']*(doc.end_lineno-doc.lineno+1)
        body.pop(0)
    source = ''.join(lines)
    protected = set()
    gaps = {}
    prev = None
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type == tokenize.STRING and tok.start[0] != tok.end[0]:
            protected.update(range(tok.start[0],tok.end[0]+1))
        if (prev and prev.end[0] == tok.start[0] and prev.end[1] < tok.start[1]
                and prev.type in (tokenize.NAME,tokenize.OP,tokenize.STRING,tokenize.NUMBER)
                and tok.type in (tokenize.NAME,tokenize.OP,tokenize.STRING,tokenize.NUMBER)
                and (prev.string in ('=',',',':','+','-','*','/','==','!=','<','>','<=','>=','|','&','%')
                     or tok.string in ('=',',',':','+','-','*','/','==','!=','<','>','<=','>=','|','&','%'))):
            gaps.setdefault(tok.start[0],[]).append((prev.end[1],tok.start[1]))
        prev = tok
        if tok.type == tokenize.COMMENT:
            i,col = tok.start
            lines[i-1] = lines[i-1][:col].rstrip() + '\n'
    for line, ranges in gaps.items():
        for left,right in reversed(ranges):
            lines[line-1] = lines[line-1][:left]+lines[line-1][right:]
    result = ''.join(
        line if i in protected else ' ' * ((len(line)-len(line.lstrip(' ')))//4) + line.lstrip(' ')
        for i,line in enumerate(lines,1) if line.strip() or i in protected
    ).encode()
    if ast.dump(ast.parse(result)) != ast.dump(original):
        raise ValueError('Packed Python source changed structurally')
    return result


def build(out, full=False, mock=False, xz=False):
    ui = root.parent / 'web/dist' if full else root / 'ui'
    if not (ui / 'index.html').is_file():
        raise SystemExit('Build web/dist first for --full')
    files = {p.name:p for p in (root/'__main__.py', root/'controller.py', root/'dashboard.py', root/'video.py', root/'kvmctl.py',root/'winapi.py',root/'win_hid.py',root/'win_video.py')}
    for path in ui.rglob('*'):
        if path.is_file() and not path.name.startswith(('.', 'mock-')):
            files['ui/' + path.relative_to(ui).as_posix()] = path
    if mock:
        for path in (root/'ui').glob('mock-*.jpg'):
            files['ui/' + path.name] = path
    packed=None
    if xz:
        obj=io.BytesIO()
        # The large web assets compress better before the Python files.
        def order(name):
            return (0 if name.endswith('.js') else 1 if name.endswith('.css') else 2, name)
        for name in sorted(files,key=order):
            data = files[name].read_bytes()
            dest = name if name.startswith('ui/') else 'code/'+('kvm_app.py' if name=='__main__.py' else name)
            if dest.startswith('code/'):
                data = compact_source(data)
            key = dest.encode('utf8')
            obj.write(struct.pack('<BI',len(key),len(data)))
            obj.write(key)
            obj.write(data)
        files={'__main__.py':root/'packed_main.py'}
        packed=lzma.compress(obj.getvalue(),filters=[dict(id=lzma.FILTER_LZMA2,preset=9|lzma.PRESET_EXTREME,pb=0,nice_len=96)])
    with out.open('wb') as dest:
        dest.write(b'#!/usr/bin/env python3\n')
        with ZipFile(dest, 'w', compression=ZIP_DEFLATED) as archive:
            for name, path in sorted(files.items()):
                archive.writestr(ZipInfo(name), compact_source(path.read_bytes()) if packed is not None else path.read_bytes(), ZIP_DEFLATED)
            if packed is not None:
                archive.writestr(ZipInfo('payload.xz'),packed,ZIP_STORED)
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
