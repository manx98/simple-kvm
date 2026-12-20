import struct
import sys
import unittest
from pathlib import Path
import tempfile
import zlib
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'host/utils'))
import ctrl_disk_update as d
import kvmctl


class Fake:
    def __init__(self,fail=None):
        self.calls=[]
        self.fail=fail
        self.tried=False

    def command(self,op,data=b''):
        self.calls.append((op,data))
        if self.fail=='old' and op==d.VERSION:
            raise kvmctl.DeviceRejected(op,2)
        if self.fail=='data' and op==d.DATA:
            raise kvmctl.DeviceRejected(op,5)
        if self.fail=='ack' and op in (d.COMMIT,d.DATA) and (op==d.COMMIT or not self.tried):
            self.tried=True
            raise TimeoutError('lost ACK')


class Update(unittest.TestCase):
    def test_normal_and_ambiguous_commit(self):
        shard=bytes(range(256))*2
        f=Fake('ack')
        d.update_storage(f,shard,sleep=lambda _:None)
        meta=struct.pack('<HI',len(shard),zlib.crc32(shard))
        self.assertEqual(f.calls[1],(d.BEGIN,meta+b'D\x01'))
        self.assertEqual(f.calls[2],f.calls[3])
        self.assertEqual(f.calls[-2:],[(d.COMMIT,b''),(d.VERIFY,meta)])
        self.assertEqual(sum(x==d.COMMIT for x,_ in f.calls),1)

    def test_no_mutation_on_old_firmware(self):
        f=Fake('old')
        with self.assertRaisesRegex(ValueError,'migrate'):
            d.update_storage(f,bytes(512))
        self.assertEqual(f.calls,[(d.VERSION,b'')])

    def test_reject_leaves_no_commit(self):
        f=Fake('data')
        with self.assertRaises(kvmctl.DeviceRejected):
            d.update_storage(f,bytes(512))
        self.assertEqual([op for op,_ in f.calls],[d.VERSION,d.BEGIN,d.DATA,d.ABORT])

    def test_busy_media_rejected(self):
        with tempfile.TemporaryDirectory() as tmp:
            root=Path(tmp)
            usb=root/'devices'/'1-4'
            sd=usb/'1-4:1.1'/'block'/'sdc'
            sd.mkdir(parents=True)
            (sd/'dev').write_text('8:32\n')
            sysusb=root/'bus/usb/devices'
            sysusb.mkdir(parents=True)
            (sysusb/'1-4').symlink_to(usb)
            block=root/'class/block'
            block.mkdir(parents=True)
            (block/'sdc').symlink_to(sd)
            info=root/'mountinfo'
            info.write_text('99 88 8:32 / /mnt/SIMPLEKVM ro - vfat /dev/sdc ro\n')
            with self.assertRaisesRegex(ValueError,'SIMPLEKVM'):
                d.check_unmounted('1-4',root,info)
            info.write_text('99 88 8:1 / /mnt/Other ro - vfat /dev/sda1 ro\n')
            d.check_unmounted('1-4',root,info)
