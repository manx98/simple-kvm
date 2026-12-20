import hashlib
import struct
import tempfile
import sys
import unittest
import zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'host/utils'))
import j1_update as j
import kvmctl

class Fake:
    def __init__(self, fail=None):
        self.calls=[]
        self.verify=0
        self.fail=fail
    def command(self, op, data=b''):
        self.calls.append((op,data))
        if self.fail == op:
            raise kvmctl.DeviceRejected(op,2)
        if op==j.VERIFY and self.verify==0:
            self.verify+=1
            raise kvmctl.DeviceRejected(op,4)

class OneCable(unittest.TestCase):
    def test_u1_only_does_not_request_rom(self):
        class Controller(Fake):
            def command(self, op, data=b''):
                super().command(op, data)
                if op == 0:
                    return 0, 0
        d=Controller()
        from unittest.mock import patch
        with patch.object(j, 'update_u1') as update:
            j.prepare_rom(d, b'firmware', u1_only=True)
        update.assert_called_once_with(d,b'firmware')
        self.assertEqual(d.calls,[(0,b''),(3,b''),(0,b'')])

    def test_data_replay_after_spi_ack_loss(self):
        class Flaky(Fake):
            def command(self, op, data=b''):
                super().command(op, data)
                if op==j.DATA and sum(x==op for x,_ in self.calls)==1:
                    raise kvmctl.DeviceRejected(op,4)
        d=Flaky()
        j.update_u1(d,bytes(range(256)),sleep=lambda _:None)
        self.assertEqual(d.calls[2],d.calls[3])

    def test_u2_only_never_contacts_u1(self):
        class Controller(Fake):
            def command(self, op, data=b''):
                super().command(op, data)
                if op == 0:
                    return 0, 0
        d = Controller()
        j.prepare_rom(d)
        self.assertEqual(d.calls, [(0, b''), (j.ROM, b'KVM\x01')])

    def test_u2_only_rejects_active_route(self):
        class Controller(Fake):
            def command(self, op, data=b''):
                super().command(op, data)
                return 1, 0
        d = Controller()
        with self.assertRaisesRegex(ValueError, 'disconnect'):
            j.prepare_rom(d)
        self.assertEqual(d.calls, [(0, b'')])

    def test_sequence(self):
        d=Fake()
        data=bytes(range(256))*2
        j.update_u1(d,data,sleep=lambda _:None)
        kinds=[op for op,_ in d.calls]
        self.assertEqual(kinds[:2],[j.VERSION,j.BEGIN])
        self.assertEqual(d.calls[1][1][-2:],b'K\x02')
        self.assertEqual(kinds[-3:],[j.COMMIT,j.VERIFY,j.VERIFY])
        chunks=[p for n,p in d.calls if n==j.DATA]
        self.assertEqual(b''.join(p[2:] for p in chunks),data)
        self.assertEqual([struct.unpack('<H',p[:2])[0] for p in chunks],list(range(0,len(data),56)))
        self.assertEqual(d.calls[-1][1],struct.pack('<HI',len(data),zlib.crc32(data)))
    def test_legacy_application_rejected_before_any_payload(self):
        class LegacyU1(Fake):
            def command(self, op, data=b''):
                super().command(op,data)
                if op==j.BEGIN and data[-1]!=1:
                    raise kvmctl.DeviceRejected(op,5)
        d=LegacyU1()
        with self.assertRaisesRegex(ValueError, 'LinkE'):
            j.update_u1(d,b'a'*256,sleep=lambda _:None)
        self.assertEqual([x[0] for x in d.calls],[j.VERSION,j.BEGIN])

    def test_layout_image_limits(self):
        with tempfile.TemporaryDirectory() as d:
            directory=Path(d)
            image=b'x'*(9*1024)
            (directory/'u1-hid-update.bin').write_bytes(image)
            with self.assertRaises(FileNotFoundError):
                j.checked_stage(directory)
            target=directory/j.U1_IMAGE
            target.write_bytes(image)
            (directory/'SHA256SUMS').write_text(hashlib.sha256(image).hexdigest()+'  '+j.U1_IMAGE+'\n')
            self.assertEqual(j.checked_stage(directory),image)
            target.write_bytes(image+b'x'*256)
            with self.assertRaises(ValueError):
                j.checked_stage(directory)
            dev=Fake()
            with self.assertRaises(ValueError):
                j.update_u1(dev,image+b'x'*256)
            self.assertEqual(dev.calls,[])

    def test_reject_sends_abort_not_commit(self):
        d=Fake(j.DATA)
        with self.assertRaises(kvmctl.DeviceRejected):
            j.update_u1(d,b'a'*256,sleep=lambda _:None)
        actions=[x[0] for x in d.calls]
        self.assertEqual(actions,[j.VERSION,j.BEGIN,j.DATA,j.ABORT])
