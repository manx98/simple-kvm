import ctypes as c
import errno
import hashlib
import mmap
import os
import struct
import subprocess
import sys
if os.name != 'nt':
    import fcntl
import re
import select
import stat
import threading
import time
from pathlib import Path

U = c.c_uint32
I = c.c_int32
M = int.from_bytes(b'MJPG', 'little')
MAX_JPEG = 8 << 20
FLAGS = 0 if os.name == 'nt' else os.O_RDWR | os.O_NONBLOCK | os.O_NOFOLLOW | os.O_CLOEXEC


class FormatUnion(c.Union):
    _fields_ = [('raw', U * 50), ('align', c.c_void_p)]


class Format(c.Structure):
    _fields_ = [('type', U), ('fmt', FormatUnion)]


class Descriptor(c.Structure):
    _fields_ = [('index', U), ('type', U), ('flags', U), ('desc', c.c_char * 32),
                ('pixel', U), ('mbus', U), ('unused', U * 3)]


class Parm(c.Structure):
    _fields_ = [('type', U), ('raw', U * 50)]


class Req(c.Structure):
    _fields_ = [('count', U), ('type', U), ('memory', U), ('unused', U * 2)]


class Memory(c.Union):
    _fields_ = [('offset', U), ('userptr', c.c_ulong), ('fd', I)]


class Buffer(c.Structure):
    _fields_ = [('index', U), ('type', U), ('used', U), ('flags', U), ('field', U),
                ('stamp', c.c_long * 2), ('timecode', U * 4), ('sequence', U),
                ('memory', U), ('m', Memory), ('length', U), ('reserved2', U), ('request_fd', I)]


def ioctl(fd, command, v, duplex=True):
    # Linux x86_64 / aarch64 generic ioctl encoding.
    buf = bytearray(bytes(v))
    operation = ((3 if duplex else 1) << 30) | (len(buf) << 16) | (ord('V') << 8) | command
    fcntl.ioctl(fd, operation, buf, True)
    return type(v).from_buffer_copy(buf)


def open_node(path):
    fd = os.open(path, FLAGS)
    if not stat.S_ISCHR(os.fstat(fd).st_mode):
        os.close(fd)
        raise OSError('视频设备不是字符设备')
    return fd


def sources(mock=False):
    if mock:
        return [dict(id='mock-a', label='模拟采集卡 A'), dict(id='mock-b', label='模拟采集卡 B')]
    if os.name=='nt':
        from win_video import cameras
        return [dict(id=hashlib.sha256(path.casefold().encode()).hexdigest()[:24],
                     path=path,label=label) for path,label in cameras()]
    found = []
    for entry in sorted(Path('/sys/class/video4linux').glob('video*')):
        if not re.fullmatch(r'video[0-9]+', entry.name):
            continue
        node = '/dev/' + entry.name
        try:
            identity = str(entry.resolve().parent) + '/' + (entry / 'index').read_text().strip()
            name = (entry / 'name').read_text().strip()
            fd = open_node(node)
            try:
                for i in range(128):
                    if ioctl(fd, 2, Descriptor(index=i, type=1)).pixel == M:
                        found.append((identity, node, name))
                        break
            finally:
                os.close(fd)
        except OSError:
            continue
    return [dict(id=hashlib.sha256((ident if sum(x[0] == ident for x in found) == 1
                                    else ident + ':' + path).encode()).hexdigest()[:24],
                 node=path, label=label) for ident, path, label in found]


class Feed:
    def __init__(self, path, size, fps, mock_image=None, exact=False):
        self.stop = threading.Event()
        self.seq, self.frame, self.error = 0, None, ''
        self.lock = threading.Lock()
        self.worker = threading.Thread(target=self._run, args=(path,size,fps,mock_image,exact), daemon=True)
        self.worker.start()

    def get(self):
        with self.lock:
            return self.seq, self.frame, self.error

    def close(self):
        self.stop.set()
        self.worker.join(0.65)

    def publish(self, data):
        with self.lock:
            self.seq += 1
            self.frame = data

    def _run(self, path, size, fps, mock_image, exact):
        try:
            if mock_image is not None:
                while not self.stop.is_set():
                    self.publish(mock_image)
                    self.stop.wait(1/12)
                return
            if os.name=='nt':
                self.capture_windows(path,size,fps,exact)
            else:
                self.capture(path,size,fps,exact)
        except (OSError, ValueError) as exc:
            if not self.stop.is_set():
                with self.lock:
                    self.error = 'MJPEG 采集失败：{}'.format(exc)

    def capture_windows(self,path,size,fps,exact):
        # A driver can block ReadSample. A disposable child makes release bounded.
        argv=[sys.executable,sys.argv[0],'--_windows-capture',path,str(size[0]),str(size[1]),str(fps),str(int(exact))]
        proc=subprocess.Popen(argv,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                              stdin=subprocess.DEVNULL,creationflags=0x08000000)
        last=[time.monotonic()]
        ended=threading.Event()
        expired=threading.Event()
        def watchdog():
            while not ended.wait(.1):
                if self.stop.is_set() or time.monotonic()-last[0]>5:
                    if not self.stop.is_set():
                        expired.set()
                    if proc.poll() is None:
                        proc.terminate()
                    return
        worker=threading.Thread(target=watchdog,daemon=True)
        worker.start()
        try:
            while not self.stop.is_set():
                header=proc.stdout.read(4)
                if len(header)!=4:
                    break
                n=struct.unpack('!I',header)[0]
                if not 4<=n<=MAX_JPEG:
                    raise ValueError('Windows MJPEG 帧长度无效')
                frame=proc.stdout.read(n)
                if len(frame)!=n:
                    break
                self.publish(frame)
                last[0]=time.monotonic()
            if not self.stop.is_set():
                if expired.is_set():
                    raise OSError('没有有效的 Windows MJPEG 画面')
                message=proc.stderr.read(4096).decode('utf8','replace').strip()
                raise OSError(message or 'Windows 视频设备已停止')
        finally:
            ended.set()
            if proc.poll() is None:
                proc.terminate()
            proc.wait()
            proc.stdout.close();proc.stderr.close()
            worker.join()

    def capture(self, path, size, fps, exact=False):
        fd = open_node(path)
        mapped, started = [], False
        try:
            fmt = Format(type=1)
            fmt.fmt.raw[0], fmt.fmt.raw[1], fmt.fmt.raw[2] = size[0], size[1], M
            fmt = ioctl(fd, 5, fmt)
            if fmt.fmt.raw[2] != M:
                raise OSError('驱动未提供 MJPEG 格式')
            if exact and tuple(fmt.fmt.raw[:2]) != size:
                raise OSError('采集卡不支持所选分辨率')
            rate = Parm(type=1)
            rate.raw[2], rate.raw[3] = 1, fps
            try:
                ioctl(fd, 22, rate)
            except OSError:
                pass
            req = ioctl(fd, 8, Req(count=4, type=1, memory=1))
            if not 1 <= req.count <= 32:
                raise OSError('无效的缓冲区数量')
            for i in range(req.count):
                b = ioctl(fd, 9, Buffer(index=i, type=1, memory=1))
                if not 0 < b.length <= 16 << 20:
                    raise OSError('无效的缓冲区大小')
                mapped.append(mmap.mmap(fd, b.length, flags=mmap.MAP_SHARED,
                                        prot=mmap.PROT_READ | mmap.PROT_WRITE, offset=b.m.offset))
                ioctl(fd, 15, Buffer(index=i, type=1, memory=1))
            ioctl(fd, 18, I(1), False)
            started = True
            last = time.monotonic()
            poll = select.poll()
            poll.register(fd, select.POLLIN)
            while not self.stop.is_set():
                if time.monotonic() - last > 5:
                    raise OSError('没有有效画面，请检查 HDMI 信号')
                for _, flags in poll.poll(100):
                    if flags & (select.POLLHUP | select.POLLERR | select.POLLNVAL):
                        raise OSError('采集设备已断开或停止')
                    try:
                        b = ioctl(fd, 17, Buffer(type=1, memory=1))
                    except OSError as exc:
                        if exc.errno == errno.EAGAIN:
                            continue
                        raise
                    if b.index >= len(mapped):
                        raise OSError('无效的缓冲区编号')
                    if not (b.flags & 0x40) and 4 <= b.used <= min(MAX_JPEG, len(mapped[b.index])):
                        frame = mapped[b.index][:b.used].rstrip(b'\0')
                        if frame.startswith(b'\xff\xd8') and frame.endswith(b'\xff\xd9'):
                            self.publish(frame)
                            last = time.monotonic()
                    ioctl(fd, 15, Buffer(index=b.index, type=1, memory=1))
        finally:
            if started:
                try:
                    ioctl(fd, 19, I(1), False)
                except OSError:
                    pass
            for b in mapped:
                b.close()
            os.close(fd)
