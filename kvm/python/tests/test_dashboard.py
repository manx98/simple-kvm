import importlib.util
from pathlib import Path
import unittest
from unittest.mock import patch
from types import SimpleNamespace

import dashboard


class DashboardTests(unittest.TestCase):
    def test_percent_capacity_and_character_spacing(self):
        self.assertEqual(dashboard.reading(None,(100,75,160,100)),(None,60,160))
        self.assertEqual(dashboard.reading((100,75,0,0),(200,125,160,20)),(50,140,160))
        self.assertEqual(dashboard.reading((100,75,0,0),(100,75,0,0)),(None,0,0))
        a = dashboard.render('255.255.255.255',100,12*2**30+2**29,int(31.8*2**30))
        self.assertEqual(len(a),512)
        for page, text in enumerate(('IP 255.255.255.255','CPU 100%','MEM 12.5/31.8G','MEM 39%')):
            for i, char in enumerate(text):
                pos = page*128+1+7*i
                expected = bytes(bits << 1 for bits in dashboard.FONT[char] for _ in range(2))
                self.assertEqual(a[pos:pos+6],expected)
                self.assertEqual(a[pos+6],0, 'every glyph must have a separating blank column')
        self.assertEqual(len(dashboard.render('-',None,2**64-1,2**64-1)),512)
        self.assertTrue(any(dashboard.render('-',None,0,0)))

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
                         dashboard.render('192.168.137.123',None,140,160))
