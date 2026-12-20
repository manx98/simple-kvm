import hashlib
import importlib.util
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from types import SimpleNamespace

spec=importlib.util.spec_from_file_location('usb_isp', Path(__file__).resolve().parents[1]/'host/utils/usb_isp.py')
isp=importlib.util.module_from_spec(spec)
spec.loader.exec_module(isp)

class FlashGuard(unittest.TestCase):
    def test_only_one_boot_device(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp)
            def device(node, vid, pid):
                p=root/node; p.mkdir()
                for k,v in [('idVendor',vid),('idProduct',pid),('busnum','1'),('devnum','2')]:
                    (p/k).write_text(v)
            device('1-3','abcd','1234')
            with self.assertRaisesRegex(ValueError,'found 0'):
                isp.single_isp(root)
            device('1-4','4348','55e0')
            self.assertEqual(isp.single_isp(root), ('1-4','1','2'))
            device('1-5','1a86','55e0')
            with self.assertRaisesRegex(ValueError,'found 2'):
                isp.single_isp(root)

    def test_role_and_hash(self):
        with TemporaryDirectory() as tmp:
            d=Path(tmp)
            img=d/'u2-controller.bin'; img.write_bytes(b'controller')
            h=hashlib.sha256(img.read_bytes()).hexdigest()
            (d/'SHA256SUMS').write_text(h+'  '+img.name+'\n')
            self.assertEqual(isp.checked_image(d,'u2')[2],h)
            with self.assertRaises(ValueError):
                isp.checked_image(d,'u1')
            img.write_bytes(b'changed')
            with self.assertRaisesRegex(ValueError,'mismatch'):
                isp.checked_image(d,'u2')

    def test_uid(self):
        self.assertEqual(isp.normalize_uid('11-22-33-44-ab-cd-ef-ff'),'11223344abcdefff')
        with self.assertRaises(ValueError): isp.normalize_uid('wrong')

    def test_chip_and_protection(self):
        uid = '11-22-33-44-ab-cd-ef-ff'
        def report(model, protected):
            return SimpleNamespace(stdout='', stderr='Chip: '+model+'[0x0000]\nChip UID: '+uid+'\nCode Flash protected: '+protected)
        with patch.object(isp.subprocess, 'run', return_value=report('CH32X033F8P6','false')):
            self.assertEqual(isp.identify('wchisp', for_write=True), '11223344abcdefff')
        with patch.object(isp.subprocess, 'run', return_value=report('CH32X033F8P6','true')):
            with self.assertRaisesRegex(ValueError, 'unprotected'):
                isp.identify('wchisp', for_write=True)
        with patch.object(isp.subprocess, 'run', return_value=report('CH32V203','false')):
            with self.assertRaisesRegex(ValueError, 'CH32X033'):
                isp.identify('wchisp')


    def test_option_register_output(self):
        head = 'Chip: CH32X033F8P6[0x5a23]\nChip UID: 11-22-33-44-ab-cd-ef-ff\n'
        for rdpr, wrpr, ok in [('A5','FFFFFFFF',True), ('00','FFFFFFFF',False), ('A5','FFFFFFFE',False)]:
            report = SimpleNamespace(stdout=f'{head}  [7:0] RDPR 0x{rdpr}\nWRPR: 0x{wrpr}\n', stderr='')
            with patch.object(isp.subprocess, 'run', return_value=report):
                if ok:
                    self.assertEqual(isp.identify('wchisp', for_write=True), '11223344abcdefff')
                else:
                    with self.assertRaisesRegex(ValueError, 'unprotected'):
                        isp.identify('wchisp', for_write=True)
