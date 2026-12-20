#!/usr/bin/env python3
"""Measure first-attempt CTRL-to-U1 SPI replies without changing flash."""
import argparse
import collections
import fcntl
import os
import statistics
import time

import j1_update
import kvmctl


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--device', required=True, help='CTRL HID device')
    p.add_argument('--count', type=int, default=200)
    p.add_argument('--interval-ms', type=float, default=25)
    a = p.parse_args()
    if not 1 <= a.count <= 10000 or not 0 <= a.interval_ms <= 10000:
        p.error('invalid count or interval')
    duration = collections.defaultdict(list)
    fd = os.open(a.device, os.O_RDWR | os.O_CLOEXEC)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        dev = kvmctl.Device(fd, timeout=1)
        if dev.command(0)[0] != 0:
            p.error('disconnect the USB-A data route before testing')
        for i in range(a.count):
            started = time.monotonic()
            try:
                dev.command(j1_update.VERSION)
                result = 'ok'
            except kvmctl.DeviceRejected as exc:
                result = 'status_%02x' % exc.status
            except TimeoutError:
                result = 'timeout'
            elapsed_ms = (time.monotonic() - started) * 1000
            if result == 'status_04':
                result += '_early' if elapsed_ms < 50 else '_late'
            duration[result].append(elapsed_ms)
            if i + 1 < a.count:
                time.sleep(a.interval_ms / 1000)
    finally:
        os.close(fd)
    for result, readings in sorted(duration.items()):
        print('%s: %d/%d, min/median/max %.1f/%.1f/%.1f ms' %
              (result, len(readings), a.count, min(readings),
               statistics.median(readings), max(readings)))


if __name__ == '__main__':
    main()
