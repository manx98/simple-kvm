import struct
import unittest

from controller import packet
from flash_image import build
from video import Buffer, Descriptor, Format, Parm, Req, c


class Protocol(unittest.TestCase):
    def test_bounded_hid(self):
        self.assertEqual(packet(dict(type='keyboard', keys=[4], modifiers=2)), (1, b'\2\0\4\0\0\0\0\0'))
        self.assertEqual(packet(dict(type='mouse', x=-1, y=2, wheel=1)), (2, b'\0\xff\2\1'))
        for message in [dict(type='mouse', x=128), dict(type='keyboard', keys=[4, 4]),
                        dict(type='switch', route=True), dict(type='unknown')]:
            with self.assertRaises(ValueError):
                packet(message)

    def test_v4l2_abi_sizes(self):
        self.assertEqual(tuple(c.sizeof(t) for t in (Format, Descriptor, Parm, Req, Buffer)),
                         (208, 64, 204, 20, 88))
        self.assertEqual((Format.fmt.offset, Buffer.m.offset, Buffer.length.offset), (8, 64, 72))


class FAT(unittest.TestCase):
    def test_payload_round_trip_and_bounds(self):
        payload = b'test' * 3800
        disk = build(payload)
        self.assertEqual((len(disk), disk[510:512]), (32768, bytes.fromhex('55aa')))
        self.assertEqual(disk[1568:1579], b'KVM     PYZ')
        self.assertEqual(struct.unpack_from('<HI', disk, 1594), (2, len(payload)))
        self.assertEqual(disk[2048:2048+len(payload)], payload)
        self.assertEqual(disk[512:1024], disk[1024:1536])
        with self.assertRaises(ValueError):
            build(b'a'*30721)

    def test_launcher_uses_only_the_reserved_last_sector(self):
        payload = b'x' * (157 * 512)
        original = build(payload, 162)
        new = build(payload, 162, b'#!/bin/sh\n')
        self.assertEqual(original[4*512:-512], new[4*512:-512])
        self.assertEqual(new[-512:-502], b'#!/bin/sh\n')
        self.assertEqual(new[1600],0x41)
        self.assertEqual(new[1611],0x0f)
        self.assertEqual(new[1632:1643],b'KVMSTARTCOM')
        self.assertEqual(struct.unpack_from('<HI',new,1632+26),(159,10))
        both=build(payload[:153*512],162,b'#!/bin/sh\n',b'@echo off\r\n')
        self.assertEqual(both[1696:1707],b'WINSTARTTXT')
        with self.assertRaises(ValueError):
            build(payload+b'x',162,b'echo too big')


if __name__ == '__main__':
    unittest.main()
