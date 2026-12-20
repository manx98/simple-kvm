import importlib.util
import unittest
from pathlib import Path
spec = importlib.util.spec_from_file_location('kvmctl', Path(__file__).resolve().parents[1] / 'host/utils/kvmctl.py')
kvmctl = importlib.util.module_from_spec(spec)
spec.loader.exec_module(kvmctl)

class TestClient(unittest.TestCase):
    def test_wire(self):
        self.assertEqual(kvmctl.crc8(b'123456789'), 0xf4)
        req = kvmctl.pack(22, 2, bytes([1,255,1,0]))
        self.assertEqual(req[:8], bytes([0xa5,22,2,4,1,255,1,0]))
        self.assertEqual(len(req), 64)
        rep = bytearray(req)
        rep[0], rep[2] = 0x5a, 0
        rep[63] = kvmctl.crc8(rep[:63])
        self.assertEqual(kvmctl.unpack(rep, 22), (0, bytes([1,255,1,0])))
        self.assertIsNone(kvmctl.unpack(rep, 23))
        rep[50] = 2
        self.assertIsNone(kvmctl.unpack(rep, 22))

    def test_conflict_retries_but_unknown_does_not(self):
        class Fake(kvmctl.Device):
            calls = 0
            status = 10
            def _command_once(self, op, payload):
                self.calls += 1
                if self.calls == 1:
                    raise kvmctl.DeviceRejected(op, self.status)
                return b'\x00\x00'
        d = Fake(-1)
        self.assertEqual(d.command(2), b'\x00\x00')
        self.assertEqual(d.calls, 2)
        d = Fake(-1)
        d.status = 4
        with self.assertRaises(kvmctl.DeviceRejected):
            d.command(2)
        self.assertEqual(d.calls, 1)

    def test_oled_full_frame(self):
        class Fake:
            writes = []
            def command(self, op, data):
                self.writes.append((op, data))
        d = Fake()
        frame = bytes(range(256)) * 2
        kvmctl.update_screen(d, frame)
        self.assertEqual(len(d.writes), 12)
        self.assertEqual(b''.join(data[2:] for _, data in d.writes), frame)
        self.assertEqual([data[:2] for _,data in d.writes[:3]], [bytes((0,x)) for x in (0,57,114)])
