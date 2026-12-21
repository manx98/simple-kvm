"""Simple KVM control server for CPython 3.6+, Linux x86-64 and AArch64."""
import argparse
import base64
import binascii
import hashlib
import http.server
import ipaddress
import json
import mimetypes
import os
from pathlib import Path
import platform
import re
import sys
import secrets
import signal
import socket
import socketserver
import ssl
import struct
import subprocess
import threading
import time
from urllib.parse import urlsplit
import zipfile

from controller import Controller, DeviceRejected, packet
import dashboard
from video import Feed, sources

GUID = b'258EAFA5-E914-47DA-95CA-C5AB0DC85B11'
BOOT = '/_local/launch-token'


class Wire:
    def __init__(self, req):
        self.r, self.w, self.sock = req.rfile, req.wfile, req.request

    def _read(self, n):
        data = self.r.read(n)
        if len(data) != n:
            raise EOFError
        return data

    def send(self, op, data):
        size = len(data)
        length = bytes([size]) if size < 126 else (b'\x7e' + struct.pack('!H', size)
                                                     if size <= 65535 else b'\x7f' + struct.pack('!Q', size))
        self.w.write(bytes([0x80 | op]) + length + data)

    def json(self, kind, **args):
        args['type'] = kind
        self.send(1, json.dumps(args, ensure_ascii=False, separators=(',', ':')).encode('utf8'))

    def message(self):
        while True:
            op, size = self._read(2)
            if op not in (0x81, 0x88, 0x89, 0x8a) or size < 128:
                self.send(8, struct.pack('!H', 1002))
                raise EOFError
            size &= 127
            if op != 0x81 and size > 125:
                raise EOFError
            if size == 126:
                size = struct.unpack('!H', self._read(2))[0]
            if size == 127 or size > 2048:
                self.send(8, struct.pack('!H', 1009))
                raise EOFError
            mask, data = self._read(4), self._read(size)
            decoded = bytes(b ^ mask[i & 3] for i, b in enumerate(data))
            if op == 0x88:
                self.send(8, decoded if len(decoded) >= 2 else b'')
                raise EOFError
            if op == 0x89:
                self.send(10, decoded)
            if op == 0x81:
                message = json.loads(decoded.decode('utf8'))
                if not isinstance(message, dict) or not isinstance(message.get('type'), str):
                    raise ValueError('invalid command')
                return message


class App:
    def __init__(self, args, token, assets):
        self.args, self.token, self.assets = args, token, assets
        self.owner, self.launch_lock = threading.Lock(), threading.Lock()
        self.stopping = threading.Event()
        self.video_lock = threading.Lock()
        self.video_key, self.video_wire = b'', None
        self.ctrl = Controller(args.device, args.mock)
        self.io = threading.Lock()
        self.oled_auto = not args.no_oled_status
        self.oled_frame = None
        self.oled_epoch = 0
        self.launch, self.launch_until = '', 0

    def show_status(self):
        previous = None
        sample = dashboard.windows_stats if os.name == 'nt' else dashboard.linux_stats
        while not self.stopping.is_set():
            try:
                stats = sample()
                cpu, free, total = dashboard.reading(previous, stats)
                previous = stats
            except (OSError, ValueError, KeyError, IndexError):
                previous, cpu, free, total = None, None, 0, 0
            frame = dashboard.render(dashboard.local_ip(), cpu, free, total)
            ctrl = self.ctrl
            epoch = self.oled_epoch
            if self.io.acquire(False):
                try:
                    if ctrl.device is None:
                        self.oled_frame = None
                    try:
                        ctrl.command(0x23, bytes([self.args.no_oled_status]))
                    except DeviceRejected as exc:
                        if exc.status != 2:  # Earlier firmware has no OLED lease command.
                            raise
                    if self.oled_auto:
                        if not ctrl.last_state or not ctrl.last_state['oledReady'] or ctrl.last_state.get('oledOffline'):
                            self.oled_frame = None
                            ctrl.command(0x20)
                        elif not ctrl.last_state['oledOn']:
                            self.oled_frame = None
                            ctrl.command(0x22, b'\1')
                except (OSError, ValueError, RuntimeError):
                    self.oled_frame = None
                finally:
                    self.io.release()
            for page in range(4):
                for col in range(0, 128, 57):
                    with self.io:
                        if (self.stopping.is_set() or not self.oled_auto or epoch != self.oled_epoch or
                                ctrl.device is None or not ctrl.last_state or not ctrl.last_state['oledOn']):
                            break
                        start = page * 128 + col
                        end = min(start+57,page*128+128)
                        if self.oled_frame is not None and self.oled_frame[start:end] == frame[start:end]:
                            continue
                        try:
                            ctrl.command(0x21, bytes([page,col]) + frame[start:end])
                        except (OSError, ValueError, RuntimeError):
                            self.oled_frame = None
                            break
                    # Yield between reports so OLED redraws don't queue ahead of HID input.
                    if self.stopping.wait(.006):
                        break
                else:
                    continue
                break
            else:
                with self.io:
                    if self.oled_auto and epoch == self.oled_epoch and ctrl.device is not None:
                        self.oled_frame = frame
            self.stopping.wait(3)

    def source_list(self):
        try:
            items = sources(self.args.mock)
        except OSError:
            items = []
        def_id = ''
        if self.args.video:
            if os.name=='nt':
                path=self.args.video.casefold()
                def_id=next((x['id'] for x in items if x.get('path','').casefold()==path or x['id']==path),'')
            else:
                path=os.path.realpath(self.args.video)
                def_id=next((x['id'] for x in items if x.get('node')==path),'')
        elif items and (len(items) == 1 or self.args.mock):
            def_id = items[0]['id']
        return items, def_id

    def session(self, wire, video=False):
        hello = wire.message()
        token = hello.get('token')
        if hello['type'] != 'hello' or not isinstance(token, str):
            wire.json('fatal', error='访问令牌无效')
            return
        token = token.encode('utf8')
        error = ''
        with self.video_lock:
            if video:
                if not self.video_key or not secrets.compare_digest(token, self.video_key) or self.video_wire:
                    error = '视频会话无效'
                else:
                    self.video_wire = wire
            elif not secrets.compare_digest(token, self.token.encode('utf8')):
                error = '访问令牌无效'
            elif not self.owner.acquire(False):
                error = '已有控制会话，请先在另一个窗口断开'
            else:
                self.video_key = secrets.token_urlsafe(24).encode('ascii')
        if error:
            wire.json('fatal', error=error)
            return
        ctrl = self.ctrl
        selected, feed, seen, held, size = '', None, 0, False, ''
        try:
            if video:
                wire.json('videoReady')
            else:
                wire.json('ready', mock=self.args.mock, videoKey=self.video_key.decode('ascii'))
            while not self.stopping.is_set():
                m = wire.message()
                if self.stopping.is_set():
                    break
                op = m['type']
                if op.startswith('video') != video:
                    wire.json('fatal', error='命令与连接类型不符')
                    break
                if op == 'videoKeep':
                    continue
                if op == 'videoList':
                    items, default = self.source_list()
                    wire.json('videoSources', sources=[{k:v for k,v in x.items() if k!='path'} for x in items], selected=selected or default)
                    continue
                if op == 'videoStop':
                    if feed:
                        feed.close()
                    feed, seen = None, 0
                    continue
                if op == 'video':
                    if not feed:
                        items, default = self.source_list()
                        item = next((x for x in items if x['id'] == (selected or default)), None)
                        if item is None:
                            wire.json('videoError', error='未选择有效的 MJPEG 采集设备')
                            continue
                        image = self.assets.get('mock-b.jpg' if item['id'] == 'mock-b' else 'mock-a.jpg') if self.args.mock else None
                        feed = Feed(item.get('node',item.get('path')), parse_size(size) if size else self.args.size, self.args.fps, image, bool(size))
                    seq, image, error = feed.get()
                    if error:
                        wire.json('videoError', error=error)
                    elif seq and seq != seen:
                        wire.send(2, image)
                        seen = seq
                    else:
                        wire.json('videoWait')
                    continue
                result = dict(action=op)
                if type(m.get('id')) is int and 0 < m['id'] <= 0xffffffff:
                    result['id'] = m['id']
                try:
                    if op == 'videoSelect':
                        src = m.get('Source', m.get('source'))
                        requested = m.get('size','')
                        if requested != '':
                            parse_size(requested)
                        if not isinstance(src, str) or not any(x['id'] == src for x in self.source_list()[0]):
                            raise ValueError('所选采集设备已不可用，请刷新列表')
                        if feed:
                            feed.close()
                        feed, seen, selected = None, 0, src
                        size = requested
                        result.update(selected=selected,size=size)
                    elif video:
                        raise ValueError('未知视频命令')
                    elif op == 'oledTest':
                        with self.io:
                            self.oled_auto = False
                            self.oled_epoch += 1
                            result['state'] = dict(ctrl.oled_test())
                    else:
                        code, payload = packet(m)
                        if code in (1, 2, 8):
                            held = True
                        with self.io:
                            result['state'] = dict(ctrl.command(code, payload))
                            if code in (0x20, 0x22):
                                self.oled_frame = None
                                self.oled_epoch += 1
                                self.oled_auto = not self.args.no_oled_status and (code == 0x20 or bool(payload[0]))
                        if code == 3:
                            held = False
                except (OSError, ValueError, RuntimeError) as exc:
                    result['error'] = str(exc)
                    if not video:
                        with self.io:
                            result['state'] = None if ctrl.last_state is None else dict(ctrl.last_state)
                    if held and op in ('mouse', 'mouseAbs', 'keyboard', 'status') and ctrl.device is not None:
                        try:
                            with self.io:
                                result['state'] = dict(ctrl.command(3))
                            held = False
                        except (OSError, ValueError, RuntimeError):
                            pass
                wire.json('result', **result)
        finally:
            try:
                if held and (ctrl.device is not None or ctrl.mock):
                    try:
                        with self.io:
                            ctrl.command(3)
                    except (OSError, ValueError, RuntimeError):
                        pass
                if feed:
                    feed.close()
                if not video and self.args.mock:
                    with self.io:
                        ctrl.close()
            finally:
                with self.video_lock:
                    if video:
                        if self.video_wire is wire:
                            self.video_wire = None
                    else:
                        self.video_key = b''
                        if self.video_wire:
                            try:
                                self.video_wire.sock.shutdown(socket.SHUT_RDWR)
                            except OSError:
                                pass
                        self.owner.release()


class HTTP(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'

    def setup(self):
        self.request.settimeout(3)
        super().setup()

    def log_message(self, *args):
        pass  # No request URLs or secrets in the access log.

    def origin(self):
        h = self.headers
        return h.get('Host') in self.server.hosts and h.get('Origin') == self.server.scheme + '://' + h.get('Host')

    def standard(self):
        for key, val in (
                ('Cache-Control', 'no-store'), ('Referrer-Policy', 'no-referrer'),
                ('X-Content-Type-Options', 'nosniff'),
                ('Content-Security-Policy', "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' blob:; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'")):
            self.send_header(key, val)

    def body(self, status, content_type, data):
        self.send_response(status)
        self.standard()
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_POST(self):
        self.close_connection = True
        app = self.server.app
        if self.path != BOOT or not self.origin() or not ipaddress.ip_address(self.client_address[0]).is_loopback or not app.args.local:
            self.body(403, 'text/plain', b'Forbidden')
            return
        token = None
        code = self.headers.get('X-KVM-Launch', '').encode('utf8')
        with app.launch_lock:
            if app.launch and time.monotonic() < app.launch_until and secrets.compare_digest(code, app.launch.encode('ascii')):
                token = app.token
                app.launch = ''
        if token is None:
            self.body(401, 'text/plain', b'Invalid or expired launch code')
            return
        self.body(200, 'application/json', json.dumps(dict(token=token)).encode('utf8'))

    def do_GET(self):
        if self.headers.get('Host') not in self.server.hosts:
            self.body(403, 'text/plain', b'Forbidden')
            return
        path = urlsplit(self.path).path
        if path in ('/ws', '/video'):
            self.websocket(path == '/video')
            return
        name = 'index.html' if path == '/' else path.lstrip('/')
        if name not in self.server.app.assets or name.startswith('mock-'):
            self.body(404, 'text/plain', b'Not found')
            return
        mime = mimetypes.guess_type(name)[0] or 'application/octet-stream'
        self.body(200, mime + ('; charset=utf-8' if name.endswith(('.html','.css','.js')) else ''), self.server.app.assets[name])

    def websocket(self, video):
        h = self.headers
        if (not self.origin() or h.get('Upgrade', '').lower() != 'websocket'
                or 'upgrade' not in [x.strip().lower() for x in h.get('Connection','').split(',')]
                or h.get('Sec-WebSocket-Version') != '13'):
            self.body(403, 'text/plain', b'Forbidden')
            return
        try:
            key = h.get('Sec-WebSocket-Key','').encode('ascii')
            if len(base64.b64decode(key, validate=True)) != 16:
                raise ValueError
        except (ValueError, binascii.Error):
            self.body(400, 'text/plain', b'Invalid key')
            return
        accept = base64.b64encode(hashlib.sha1(key + GUID).digest()).decode('ascii')
        self.close_connection = True
        self.send_response(101)
        self.send_header('Upgrade', 'websocket')
        self.send_header('Connection', 'Upgrade')
        self.send_header('Sec-WebSocket-Accept', accept)
        self.end_headers()
        self.request.settimeout(1.5)
        try:
            self.server.app.session(Wire(self), video)
        except (OSError, EOFError, ValueError, OverflowError, RecursionError):
            pass


class Server(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True

    def __init__(self, *args):
        self.slots = threading.BoundedSemaphore(16)
        super().__init__(*args)

    def process_request(self, request, addr):
        if not self.slots.acquire(False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, addr)
        except BaseException:
            self.slots.release()
            raise

    # Keep TLS handshakes off the accept loop and bound the read deadline.
    def process_request_thread(self, request, addr):
        try:
            if self.context:
                try:
                    request.settimeout(3)
                    request = self.context.wrap_socket(request, server_side=True)
                except OSError:
                    self.shutdown_request(request)
                    return
            super().process_request_thread(request, addr)
        finally:
            self.slots.release()


def asset_bundle(web):
    assets = {}
    if web:
        root = Path(web)
        assets = {str(p.relative_to(root)): p.read_bytes() for p in root.rglob('*') if p.is_file()}
    packed=sys.modules.get('_flash_assets')
    zipped=getattr(__loader__, 'archive', None)
    if packed:
        assets.update({k:v for k,v in packed.files.items() if not web or k.startswith('mock-')})
    elif zipped:
        with zipfile.ZipFile(zipped) as archive:
            for key in archive.namelist():
                if key.startswith('ui/') and not key.endswith('/'):
                    name=key[3:]
                    if not web or name.startswith('mock-'):
                        assets[name]=archive.read(key)
    else:
        root=Path(__file__).resolve().parent / 'ui'
        for p in root.rglob('*'):
            if p.is_file() and (not web or p.name.startswith('mock-')):
                assets[str(p.relative_to(root))]=p.read_bytes()
    if 'index.html' not in assets:
        raise ValueError('缺少网页资源')
    return assets


def open_browser(url):
    if os.name=='nt':
        os.startfile(url)
        return
    import pwd
    env = dict(os.environ)
    cmd = ['/usr/bin/xdg-open', url]
    if os.geteuid() == 0:
        uid = int(env.get('SUDO_UID', '0'))
        if uid <= 0:
            raise ValueError('没有普通用户桌面')
        user = pwd.getpwuid(uid)
        runtime = '/run/user/' + str(uid)
        args = ['/usr/sbin/runuser', '-u', user.pw_name, '--', '/usr/bin/env', '-i']
        env = dict(PATH='/usr/bin:/bin', USER=user.pw_name, HOME=user.pw_dir,
                   XDG_RUNTIME_DIR=runtime, DBUS_SESSION_BUS_ADDRESS='unix:path='+runtime+'/bus')
        prefix = args + ['{}={}'.format(k,v) for k,v in env.items()]
        session = subprocess.check_output(prefix + ['/usr/bin/systemctl','--user','show-environment'],
                                          stderr=subprocess.DEVNULL, timeout=3).decode('utf8')
        for line in session.splitlines():
            key, sep, value = line.partition('=')
            if sep and key in ('DISPLAY','WAYLAND_DISPLAY','XAUTHORITY','XDG_CURRENT_DESKTOP','DESKTOP_SESSION'):
                env[key] = value
        cmd = args + ['{}={}'.format(k,v) for k,v in env.items()] + cmd
        env = dict(PATH='/usr/sbin:/usr/bin:/bin',
                   DISPLAY=env.get('DISPLAY',''), WAYLAND_DISPLAY=env.get('WAYLAND_DISPLAY',''))
    if not (env.get('DISPLAY') or env.get('WAYLAND_DISPLAY')):
        raise ValueError('没有图形桌面')
    subprocess.Popen(cmd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                     stderr=subprocess.DEVNULL, start_new_session=True)


def parse_size(value):
    if not isinstance(value,str) or not re.fullmatch(r'[0-9]{2,4}x[0-9]{2,4}',value):
        raise ValueError('分辨率格式无效')
    size = tuple(int(x) for x in value.split('x'))
    if min(size)<16:
        raise ValueError('分辨率超出范围')
    return size


def main():
    if os.name=='nt' and len(sys.argv)==7 and sys.argv[1]=='--_windows-capture':
        try:
            from win_video import capture_frames
            capture_frames(sys.argv[2],*(int(x) for x in sys.argv[3:]))
        except (OSError,ValueError) as exc:
            sys.stderr.buffer.write(str(exc).encode('utf8','replace'))
            raise SystemExit(1)
        return
    if os.name!='nt' and (platform.system()!='Linux' or platform.machine() not in ('x86_64','aarch64')):
        raise SystemExit('只支持 Windows 或 Linux x86-64 / AArch64')
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--listen', default='127.0.0.1:8780')
    p.add_argument('--device')
    p.add_argument('--video')
    p.add_argument('--size', default='1280x720')
    p.add_argument('--fps', type=int, default=20, choices=range(1, 61), metavar='1..60')
    p.add_argument('--token-file')
    p.add_argument('--tls-cert')
    p.add_argument('--tls-key')
    p.add_argument('--public-host', help='non-loopback: additional Host, with port if needed')
    p.add_argument('--web-dir', help='optional directory with the built React frontend')
    p.add_argument('--mock', action='store_true')
    p.add_argument('--no-browser', action='store_true')
    p.add_argument('--no-oled-status', action='store_true', help='disable automatic OLED host status')
    p.add_argument('--list-devices',action='store_true',help='list CTRL and video devices without opening a camera stream')
    args = p.parse_args()
    if args.list_devices:
        if os.name=='nt':
            from win_hid import controllers
            print(json.dumps({'ctrl':controllers(),'video':sources()},ensure_ascii=True,indent=2))
        else:
            print(json.dumps({'video':sources()},ensure_ascii=False,indent=2))
        return
    try:
        host, sep, port = args.listen.rpartition(':')
        host = host.strip('[]')
        ip = ipaddress.ip_address(host)
        host = str(ip)
        port = int(port)
        if not sep or not 0 <= port <= 65535:
            raise ValueError
        args.size = parse_size(args.size)
    except ValueError:
        p.error('监听地址或视频尺寸无效')
    args.local = ip.is_loopback
    if bool(args.tls_cert) != bool(args.tls_key) or (not args.local and not (args.tls_cert and args.token_file)):
        p.error('TLS 证书和私钥必须同时提供；局域网访问还必须指定 --token-file')
    if args.mock and (args.device or args.video):
        p.error('模拟模式不能指定真实设备')
    try:
        if args.token_file:
            with open(args.token_file, 'rb') as f:
                raw = f.read(513)
            if len(raw) > 512:
                raise ValueError('令牌文件过大')
            token = raw.rstrip(b'\r\n').decode('utf8')
        else:
            token = secrets.token_hex(24)
        if not 16 <= len(token.encode('utf8')) <= 256:
            raise ValueError('令牌必须为 16–256 字节')
        context = None
        if args.tls_cert:
            context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            context.options |= ssl.OP_NO_TLSv1 | ssl.OP_NO_TLSv1_1
            context.load_cert_chain(args.tls_cert, args.tls_key)
        assets = asset_bundle(args.web_dir)
        if args.mock and 'mock-a.jpg' not in assets:
            raise ValueError('模拟模式需要用 python/build.py --mock 打包')
        app = App(args, token, assets)
        if ip.version == 6:
            Server.address_family = socket.AF_INET6
        with Server((host, port), HTTP) as server:
            server.context, server.app = context, app
            server.scheme = 'https' if context else 'http'
            port = server.server_address[1]
            actual = ('[%s]' % host if ip.version == 6 else host) + ':' + str(port)
            server.hosts = {actual}
            if port == (443 if context else 80):
                server.hosts.add(actual.rsplit(':',1)[0])
            if args.public_host and not args.local:
                server.hosts.add(args.public_host)
            url = server.scheme + '://' + actual
            if not args.token_file:
                print('本次本地登录令牌: ' + token, flush=True)
            print('Simple KVM ' + url, flush=True)
            if args.local and not args.no_browser:
                app.launch, app.launch_until = secrets.token_hex(24), time.monotonic() + 90
                try:
                    open_browser(url+'/#launch='+app.launch)
                except (OSError, ValueError, subprocess.SubprocessError):
                    app.launch = ''
                    print('未自动打开浏览器，请手动访问 ' + url, flush=True)
            old_term = signal.signal(signal.SIGTERM, signal.default_int_handler)
            monitor = None
            if not args.mock:
                monitor = threading.Thread(target=app.show_status, daemon=True)
                monitor.start()
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                app.stopping.set()
                if monitor:
                    monitor.join(timeout=2)
                if app.owner.acquire(timeout=3):
                    with app.io:
                        app.ctrl.close()
                    app.owner.release()
                signal.signal(signal.SIGTERM, old_term)
    except (OSError, ValueError) as exc:
        p.exit(1, 'Simple KVM: {}\n'.format(exc))


if __name__ == '__main__':
    main()
