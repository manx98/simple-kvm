"""Generate U1 linker layouts and turn the linked binaries into install images."""
import argparse
from pathlib import Path
import re

layout_file = Path(__file__).with_name('layout.h')
layout = {key:int(value,0) for key,value in re.findall(
    r'(?m)^#define U1_([A-Z_]+) (0x[0-9a-f]+|[0-9]+)$',layout_file.read_text())}
boot_size, app_size, page = (layout[k] for k in ('BOOT_SIZE','APP_SIZE','PAGE_SIZE'))


def linkers(directory, template):
    source = template.read_text()
    pattern = r'ORIGIN\s*=\s*0x00000000,\s*LENGTH\s*=\s*62K'
    for name, offset, length in [('boot',0,boot_size),('app',boot_size,app_size)]:
        linker, count = re.subn(pattern,'ORIGIN = 0x%08x, LENGTH = 0x%x' % (offset,length),source)
        if count != 1:
            raise ValueError('unexpected SDK Flash memory region')
        (directory/('u1-'+name+'.ld')).write_text(linker)


def bundle(directory):
    boot=(directory/'u1-boot.bin').read_bytes()
    app=(directory/'u1-hid-raw.bin').read_bytes()
    if not (0 < len(boot) <= boot_size and 0 < len(app) <= app_size):
        raise ValueError('U1 region overflow')
    padded=app.ljust((len(app)+page-1)//page*page,b'\xff')
    name = 'u1-hid-layout%d-update.bin' % layout['LAYOUT_VERSION']
    (directory/name).write_bytes(padded)
    (directory/'u1-hid.bin').write_bytes(boot.ljust(boot_size,b'\xff')+padded)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action',choices=['linkers','bundle'])
    parser.add_argument('directory',type=Path)
    parser.add_argument('template',type=Path,nargs='?')
    args=parser.parse_args()
    if args.action=='linkers':
        linkers(args.directory,args.template)
    else:
        bundle(args.directory)
