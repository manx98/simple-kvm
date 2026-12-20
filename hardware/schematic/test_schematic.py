"""Source/exports and negative electrical tests. No device access."""
import csv
import io
import re
import unittest
from xml.etree import ElementTree as ET

import draw


class TestSchematic(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        draw.logic()
        draw.usb()
        draw.power()
        draw.programming()
        cls.expected = draw.outputs()
        cls.files = {p: (draw.HERE / p).read_text(encoding='utf-8') for p in cls.expected}

    def test_files(self):
        draw.verify(self.files)
        self.assertEqual(self.files, self.expected)

    def test_corrupt_csv_only(self):
        files = self.files.copy()
        files['netlist.csv'] = files['netlist.csv'].replace('CTRL_5V', 'H1_5V')
        with self.assertRaisesRegex(ValueError, 'CSV mismatch'):
            draw.verify(files)

    def check_bad_design(self, mapping):
        """Mutate *both* the diagram records and the netlist, not just the CSV."""
        files = self.files.copy()
        rows = list(csv.reader(io.StringIO(files['netlist.csv'])))
        located = set()
        for row in rows[1:]:
            key = row[0] + '.' + row[1]
            if key in mapping:
                row[3] = mapping[key]
                located.add(key)
        self.assertEqual(located, set(mapping))
        buf = io.StringIO(newline='')
        csv.writer(buf, lineterminator='\n').writerows(rows)
        files['netlist.csv'] = buf.getvalue()
        for path in draw.PAGES:
            root = ET.fromstring(files[path])
            for el in root.findall('.//{*}circle[@data-pin]'):
                key = el.get('data-ref') + '.' + el.get('data-pin')
                if key in mapping:
                    el.set('data-net', mapping[key])
            files[path] = ET.tostring(root, encoding='unicode')
        with self.assertRaisesRegex(ValueError, 'wrong pins|dangling net|unexpected|sense-only'):
            draw.verify(files)

    def test_reject_connected_hid_power(self):
        self.check_bad_design({'J2.V': 'CTRL_5V'})

    def test_reject_rewired_hid_sense_pin(self):
        self.check_bad_design({'U1.16': '3V3'})

    def test_reject_connected_host_power(self):
        self.check_bad_design({'J3.V': 'CTRL_5V', 'J4.V': 'HID_5V'})

    def test_reject_diff_pair_swap(self):
        self.check_bad_design({'U3.6': 'H1_DP', 'U3.7': 'H1_DM'})

    def test_reject_incorrect_switch_enable(self):
        self.check_bad_design({'U3.10': 'SW_SEL'})

    def test_reject_missing_oe_pullup(self):
        self.check_bad_design({'R19.2': ''})

    def test_reject_wrong_j5_supply(self):
        self.check_bad_design({'J5.1': 'HID_5V'})

    def test_reject_cc_on_mainboard(self):
        self.check_bad_design({'J2.G': 'HID_CC1', 'J4.G': 'HID_CC1'})

    def test_reject_detect_power_feeding_mainboard(self):
        self.check_bad_design({'U4.1': 'HID_5V', 'U4.3': 'HID_5V'})

    def test_reject_swapped_spi(self):
        self.check_bad_design({'U1.1': 'SPI_MOSI', 'U1.2': 'SPI_MISO'})

    def test_reject_crossed_debug_clock(self):
        self.check_bad_design({'J7.4': 'DCK2', 'J8.4': 'DCK1'})

    def test_reject_reset_button_on_vbus(self):
        self.check_bad_design({'SW2.1': 'HID_5V'})

    def test_firmware_pins(self):
        header = draw.HERE.parents[1] / 'firmware/ch32/board.h'
        if not header.is_file():
            self.skipTest('board.h absent in stand-alone schematic export')
        pin_numbers = dict(re.findall(r'\b([A-Z][A-Z0-9_]*)\s*=\s*([0-9]+)\b',
                                      header.read_text(encoding='utf-8')))
        for ref, signals in [
            ('U1', {}),
            ('U2', {'SELECT':'SW_SEL','OE_N':'SW_OE_N',
                    'SCL':'OLED_SCL','SDA':'OLED_SDA'})
        ]:
            signals.update({s: 'SPI_'+s for s in ('NSS','SCK','MISO','MOSI')})
            for key, net in signals.items():
                gpio = 'PA' + pin_numbers[key]
                self.assertEqual([func for (r,p),(func,n) in draw.PINS.items() if r==ref and n==net],
                                 [gpio], f'{ref} {key} vs {net}')


if __name__ == '__main__':
    unittest.main()
