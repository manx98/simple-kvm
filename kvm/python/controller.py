import os
import re
import stat
from pathlib import Path

from kvmctl import Device, DeviceRejected, update_screen

HID = Path('/sys/class/hidraw')
DESCRIPTOR = bytes.fromhex('0600ff0901a101150026ff00750895400902810209039102c0')
RAW = re.compile(r'hidraw[0-9]+$')


def number(value, lo, hi):
    if type(value) is not int or not lo <= value <= hi:
        raise ValueError('无效控制参数')
    return value


def packet(m):
    op = m['type']
    if op == 'keyboard':
        mods = number(m.get('modifiers', 0), 0, 255)
        keys = m.get('keys')
        if not isinstance(keys, list) or len(keys) > 6:
            raise ValueError('无效键码')
        codes = [number(key, 4, 0x65) for key in keys]
        if len(set(codes)) != len(codes):
            raise ValueError('重复键码')
        return 1, bytes([mods, 0] + codes).ljust(8, b'\0')
    if op == 'mouse':
        return 2, bytes([number(m.get('buttons', 0), 0, 7)] +
                        [number(m.get(k, 0), -127, 127) & 255 for k in ('x', 'y', 'wheel')])
    if op == 'mouseAbs':
        return 8, bytes([number(m.get('buttons', 0), 0, 7)]) + b''.join(
            number(m.get(k), 0, 32767).to_bytes(2, 'little') for k in ('x', 'y')) + bytes([
            number(m.get('wheel', 0), -127, 127) & 255])
    if op == 'switch':
        return 0x10, bytes([number(m.get('route'), 0, 2)])
    if op == 'oledPower':
        enabled = m.get('enabled')
        if type(enabled) is not bool:
            raise ValueError('无效 OLED 状态')
        return 0x22, bytes([enabled])
    if op in ('status', 'release', 'oledInit'):
        return {'status': 0, 'release': 3, 'oledInit': 0x20}[op], b''
    raise ValueError('未知控制命令')


def state(route, flags, ready):
    return dict(route=route, oledReady=bool(flags & 1), oledOn=bool(flags & 2), oledOffline=bool(flags & 16),
                releasePending=bool(flags & 4), switchAvailable=bool(flags & 8),
                hidReady=ready and not bool(flags & 4))


class Controller:
    def __init__(self, path=None, mock=False):
        self.path, self.mock = path, mock
        self.port, self.device = None, None
        self.ready = mock
        self.last_state = state(0, 8, True) if mock else None

    def _open(self):
        if os.name=='nt':
            from win_hid import WindowsHID, controllers
            paths=controllers()
            if self.path:
                paths=[x for x in paths if x.casefold()==self.path.casefold()]
            if len(paths)!=1:
                raise OSError('找不到唯一的 J1 CTRL；可用 --list-devices 查看设备路径')
            port=paths[0].casefold()
            if self.port and self.port!=port:
                raise OSError('J1 已换 USB 口，请重启客户端')
            self.device=WindowsHID(paths[0])
            self.port=port
        else:
            self._open_linux()

    def _open_linux(self):
        import fcntl
        if self.path:
            path = Path(self.path).resolve()
        else:
            candidates = []
            for node in HID.glob('hidraw*'):
                if not RAW.fullmatch(node.name):
                    continue
                try:
                    if (node / 'device/report_descriptor').read_bytes() == DESCRIPTOR:
                        candidates.append(node)
                except OSError:
                    continue
            if len(candidates) != 1:
                raise OSError('找不到唯一的 J1 CTRL，多个控制器时请指定 --device')
            path = Path('/dev') / candidates[0].name
        if path.parent != Path('/dev') or not RAW.fullmatch(path.name):
            raise ValueError('请指定 /dev/hidrawN 或其稳定链接')
        port = os.path.dirname(os.path.realpath(str(HID / path.name / 'device')))
        if self.port and self.port != port:
            raise OSError('J1 已换 USB 口，请重启客户端')
        fd = os.open(str(path), os.O_RDWR | os.O_NONBLOCK | os.O_CLOEXEC | os.O_NOFOLLOW)
        try:
            st = os.fstat(fd)
            if not stat.S_ISCHR(st.st_mode):
                raise OSError('不是 HID 字符设备')
            identity = Path('/sys/dev/char/%d:%d/device' % (os.major(st.st_rdev), os.minor(st.st_rdev)))
            if (identity / 'report_descriptor').read_bytes() != DESCRIPTOR:
                raise OSError('HID 描述符不匹配，请连接 J1 CTRL')
            if os.path.dirname(os.path.realpath(str(identity))) != port:
                raise OSError('J1 连接已变化，请重试')
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BaseException:
            os.close(fd)
            raise
        self.port = port
        self.device = Device(fd, timeout=0.16)

    def close(self):
        if self.device is not None:
            if os.name=='nt':
                self.device.close()
            else:
                os.close(self.device.fd)
            self.device = None
        self.ready = self.mock
        if not self.mock:
            self.last_state = None

    def _wire(self, op, payload=b''):
        try:
            route, flags = self.device.command(op, payload)
        except DeviceRejected:
            if op in (0, 1, 2, 3):
                self.ready = False
                if self.last_state:
                    self.last_state['hidReady'] = False
            raise
        except OSError:
            self.close()
            raise OSError('J1 通讯失败，状态未知，命令未重发')
        if route not in (0, 1, 2, 255):
            self.close()
            raise OSError('J1 应答无效')
        self.ready = not (flags & 4) and (self.ready or op in (1, 2, 3))
        self.last_state = state(route, flags, self.ready)
        return self.last_state

    def command(self, op, payload=b''):
        if self.mock:
            s = self.last_state
            if op == 0x10:
                s['route'] = payload[0]
            elif op == 0x20:
                s.update(oledReady=True, oledOn=True)
            elif op == 0x22:
                if not s['oledReady']:
                    raise ValueError('OLED 尚未初始化')
                s['oledOn'] = bool(payload[0])
            return s
        if self.device is None:
            self._open()
            if op == 3:
                return self._wire(3)
            # Never deliver input from a previous link on a newly opened link.
            try:
                self._wire(3)
            except DeviceRejected:
                if op in (1, 2):
                    raise
            if op in (1, 2):
                raise ValueError('J1 已重新连接，请重新捕获键鼠')
        if op in (1, 2) and not self.ready:
            raise ValueError('键鼠待验证，请先释放键鼠')
        return self._wire(op, payload)

    def oled_test(self):
        s = self.command(0)
        if not s['oledReady']:
            self.command(0x20)
        frame = bytearray(512)
        for y in range(32):
            for x in range(128):
                if x in (0, 127) or y in (0, 31) or (8 <= y < 24 and 48 <= x < 80 and (x//4+y//4)%2 == 0):
                    frame[(y//8)*128+x] |= 1 << (y%8)
        for x, y, n in ((4,3,1), (111,3,2), (4,25,3), (106,25,4)):
            for i in range(n):
                for xx in range(x+4*i, x+4*i+2):
                    for yy in range(y, y+4):
                        frame[(yy//8)*128+xx] |= 1 << (yy%8)
        if not self.mock:
            update_screen(self, frame)
        return self.command(0x22, b'\1')
