import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import dashboard


class DashboardTests(unittest.TestCase):
    def test_memory_capacity_and_character_spacing(self):
        self.assertEqual(dashboard.reading(None,(100,75,160,100)),(None,100,160))
        self.assertEqual(dashboard.reading((100,75,0,0),(200,125,160,20)),(50,20,160))
        self.assertEqual(dashboard.reading((100,75,0,0),(100,75,0,0)),(None,0,0))
        a = dashboard.render('255.255.255.255',100,12*2**30+2**29,int(31.8*2**30))
        self.assertEqual(len(a),512)
        for page, text in enumerate(('IP 255.255.255.255','CPU 100%','TOTAL 31.8GiB','FREE  12.5GiB')):
            for i, char in enumerate(text):
                pos = page*128+1+7*i
                if char == 'G':
                    expected = bytes((28,62,34,42,58,24))
                else:
                    expected = bytes(bits << 1 for bits in dashboard.FONT[char] for _ in range(2))
                self.assertEqual(a[pos:pos+6],expected)
                self.assertEqual(a[pos+6],0, 'every glyph must have a separating blank column')
        self.assertEqual(len(dashboard.render('-',None,2**64-1,2**64-1)),512)
        self.assertTrue(any(dashboard.render('-',None,0,0)))
        self.assertEqual(dashboard.capacity(256*1024**2), '256.0MiB')
        self.assertEqual(dashboard.capacity(0), '0KiB')
        self.assertNotEqual(a[2*128+1+10*7:2*128+1+11*7-1],
                            bytes(bits << 1 for bits in dashboard.FONT['6'] for _ in range(2)))
        self.assertEqual(dashboard.capacity(2**64-1), '16384.0PiB')
        self.assertEqual(dashboard.reading(None,(100,75,160,170)),(None,160,160))

    def test_linux_free_excludes_available_cache(self):
        from unittest.mock import mock_open
        meminfo = 'MemTotal: 32768 kB\nMemFree: 2048 kB\nMemAvailable: 12288 kB\nCached: 10240 kB\n'
        with patch('builtins.open',mock_open(read_data='cpu  10 20 30 40 50 60 70 80\n')), \
             patch.object(dashboard.Path, 'read_text', return_value=meminfo):
            self.assertEqual(dashboard.linux_stats(), (360,90,32768*1024,2048*1024))

    def test_virtual_default_route_cannot_win(self):
        class Sock:
            def __enter__(self):
                return self
            def __exit__(self,*args):
                pass
            def connect(self,target):
                pass
            def getsockname(self):
                return '10.8.0.2',0
        with patch.object(dashboard.socket,'socket',return_value=Sock()), \
             patch.object(dashboard,'linux_addresses',return_value=['169.254.1.2','192.168.1.9']), \
             patch.object(dashboard,'windows_addresses',return_value=['169.254.1.2','192.168.1.9']):
            self.assertEqual(dashboard.local_ip(),'192.168.1.9')
        with patch.object(dashboard.socket,'socket',return_value=Sock()), \
             patch.object(dashboard,'linux_addresses',return_value=[]), \
             patch.object(dashboard,'windows_addresses',return_value=[]):
            self.assertEqual(dashboard.local_ip(),'-')

    def test_startup_writes_complete_dashboard_without_browser(self):
        entry = Path(__file__).resolve().parents[1] / '__main__.py'
        spec = importlib.util.spec_from_file_location('kvm_entry',str(entry))
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        app = mod.App(SimpleNamespace(device=None,mock=False,no_oled_status=False),'unused',{})
        calls = []

        class OLED:
            device = None
            last_state = None
            def command(self, op, data=b''):
                calls.append((op,data))
                if op == 0x23:
                    self.device = object()
                    self.last_state = {'oledReady':False,'oledOn':False}
                if op == 0x20:
                    self.last_state.update(oledReady=True,oledOn=True)

        class Stop:
            stopped = False
            def is_set(self):
                return self.stopped
            def wait(self,secs):
                self.stopped = secs >= 3
                return self.stopped

        app.ctrl, app.stopping = OLED(), Stop()
        with patch.object(dashboard,'linux_stats',return_value=(100,75,160,20)), \
             patch.object(dashboard,'windows_stats',return_value=(100,75,160,20)), \
             patch.object(dashboard,'local_ip',return_value='192.168.137.123'):
            app.show_status()
        self.assertEqual([op for op,_ in calls], [0x23,0x20]+[0x21]*12)
        self.assertEqual(b''.join(data[2:] for _,data in calls[2:]),
                         dashboard.render('192.168.137.123',None,20,160))
