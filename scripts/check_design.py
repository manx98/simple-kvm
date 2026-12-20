#!/usr/bin/env python3
"""Read-only connectivity gate across named design interfaces. Not an ERC."""
import csv
from pathlib import Path

root = Path(__file__).resolve().parents[1]
with (root / 'hardware/schematic/netlist.csv').open(newline='') as f:
    rows = list(csv.DictReader(f))
pin = {(r['ref'], r['pin']): r['net'] for r in rows}
assert len(pin) == len(rows), 'duplicate ref/pin in netlist'

def same(net, *ends):
    for endpoint in ends:
        device, pin_number = endpoint.split('.')
        assert pin.get((device, pin_number)) == net, (net, endpoint, pin.get((device, pin_number)))

for n, name in [('19','SPI_NSS'),('20','SPI_SCK'),('1','SPI_MISO'),('2','SPI_MOSI')]:
    same(name, 'U1.' + n, 'U2.' + n)
for j, prefix in [(1,'CTRL'),(2,'HID'),(3,'H1'),(4,'H2')]:
    for idx in ('1','2'):
        same(prefix + '_CC' + idx, 'J%d.%s5' % (j, 'A' if idx == '1' else 'B'))
    same(prefix + '_5V', 'J%d.V' % j)

same('CTRL_DM', 'J1.DM', 'U2.5')
same('CTRL_DP', 'J1.DP', 'U2.6')
same('HID_DM', 'J2.DM', 'U1.5')
same('HID_DP', 'J2.DP', 'U1.6')
same('H1_DM', 'J3.DM', 'U3.6')
same('H1_DP', 'J3.DP', 'U3.7')
same('H2_DM', 'J4.DM', 'U3.8')
same('H2_DP', 'J4.DP', 'U3.9')
same('A_DM', 'J5.2', 'U3.4')
same('A_DP', 'J5.3', 'U3.3')
same('A_5V', 'J5.1', 'U5.5')
same('CTRL_5V', 'J1.V', 'U5.2')
same('HID_OK', 'U1.16')
same('H1_OK', 'U2.16')
same('H2_OK', 'U2.17')
same('PERIPH_PATH_OK', 'U2.3', 'U5.6')
same('SW_SEL', 'U2.14', 'U3.2')
same('OE_REQ_N', 'U2.15')
same('SW_OE_N', 'U3.10')
same('OLED_SCL', 'U2.12', 'J6.SCL')
same('OLED_SDA', 'U2.11', 'J6.SDA')
print('Connector roles, distinct VBUS/CC net names and shared controller pins checked.')
