"""Small zipapp entry point for the LZMA-compressed disk distribution."""
import importlib.abc
import importlib.util
import io
import sys
import lzma
import struct
import types
import zipfile

with zipfile.ZipFile(__loader__.archive) as bundle:
    records = io.BytesIO(lzma.decompress(bundle.read('payload.xz')))
payload = {}
while True:
    header = records.read(5)
    if not header:
        break
    namesize,size = struct.unpack('<BI',header)
    name = records.read(namesize).decode('utf8')
    data = records.read(size)
    if not name or name in payload or len(data) != size:
        raise ValueError('Invalid client package')
    payload[name] = data
del records


class Modules(importlib.abc.MetaPathFinder,importlib.abc.Loader):
    def find_spec(self, fullname, path=None, target=None):
        return importlib.util.spec_from_loader(fullname,self) if 'code/'+fullname+'.py' in payload else None

    def create_module(self,spec):
        return None

    def exec_module(self,module):
        name='code/'+module.__name__+'.py'
        module.__file__=__loader__.archive+'/'+name
        exec(compile(payload[name],module.__file__,'exec'),module.__dict__)


assets=types.ModuleType('_flash_assets')
assets.files={k[3:]:v for k,v in payload.items() if k.startswith('ui/')}
sys.modules[assets.__name__]=assets
sys.meta_path.insert(0,Modules())
from kvm_app import main
main()
