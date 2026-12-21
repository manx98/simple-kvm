"""Local host metrics and 128x32 SSD1306 page-format dashboard."""
import os
import socket
from pathlib import Path

FONT = dict(zip('0123456789.IPCUME -%/GTALOFRBiK', (
    (31,17,31),(18,31,16),(29,21,23),(21,21,31),(7,4,31),
    (23,21,29),(31,21,29),(1,1,31),(31,21,31),(23,21,31),
    (0,16,0),(17,31,17),(31,5,7),(31,17,17),(31,16,31),
    (31,6,31),(31,21,17),(0,0,0),(4,4,4),(25,4,19),
    (24,4,3),(14,31,17,21,29,12),(1,31,1),  # G has a separate crossbar, not the digit 6.
    (30,5,30),(31,16,16),(14,17,14),(31,5,1),(31,5,26),
    (31,21,10),(0,29,0),(31,4,27),
)))


def linux_addresses(sock):
    import fcntl
    for _, name in socket.if_nameindex():
        nic = Path('/sys/class/net') / name
        if not (nic / 'device').exists() or (nic / 'device/driver').resolve().name in (
                'virtio_net', 'vmxnet3', 'hv_netvsc', 'xennet'):
            continue
        try:
            if (nic / 'type').read_text().strip() == '1' and (nic / 'carrier').read_text().strip() == '1':
                yield socket.inet_ntoa(fcntl.ioctl(sock,0x8915,name.encode().ljust(40,b'\0'))[20:24])
        except OSError:
            continue


def windows_addresses():
    import ctypes as C
    import struct
    from winapi import B, U
    Q = C.c_uint64
    api = C.windll.iphlpapi

    class Interface(C.Structure):
        # MIB_IF_ROW2 through OperStatus, then the fixed-size remaining fields.
        _fields_ = [('luid',Q),('index',U),('guid',B*16),('names',C.c_uint16*514),
                    ('address_length',U),('addresses',B*64),('mtu',U),('kind',U),
                    ('media',U*5),('flags',B),('oper',U),('status',U*7),('counters',Q*20)]

    n = U()
    if api.GetIpAddrTable(None,C.byref(n),False) != 122:
        return
    table = C.create_string_buffer(n.value)
    if api.GetIpAddrTable(table,C.byref(n),False):
        return
    for i in range(min(U.from_buffer(table).value,(n.value-4)//24)):
        at = 4+24*i
        ip, index = struct.unpack_from('<4sI',table,at)
        row = Interface()
        row.index = index
        if not api.GetIfEntry2(C.byref(row)) and row.kind in (6,71) and row.oper == 1 and row.flags & 3 == 1:
            yield socket.inet_ntoa(ip)


def local_ip():
    preferred = ''
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            # Route lookup only; no packet is sent.
            try:
                sock.connect(('192.0.2.1',9))
                preferred = sock.getsockname()[0]
            except OSError:
                pass
            addresses = windows_addresses() if os.name == 'nt' else linux_addresses(sock)
            valid = [a for a in addresses if not a.startswith(('0.','127.','169.254.'))]
    except OSError:
        return '-'
    return preferred if preferred in valid else (valid or ['-'])[0]


def linux_stats():
    with open('/proc/stat') as stream:
        values = [int(x) for x in stream.readline().split()[1:9]]
    mem = {}
    for line in Path('/proc/meminfo').read_text().splitlines():
        key, value = line.split(':', 1)
        mem[key] = int(value.split()[0])
    total = mem['MemTotal']
    # Match top's free field, not its separate estimate of available memory.
    return sum(values), sum(values[3:5]), total*1024, mem['MemFree']*1024


def windows_stats():
    import ctypes as C
    kernel = C.windll.kernel32
    # FILETIME is two little-endian DWORDs; aligned uint64 storage has the same layout.
    idle, system, user = (C.c_uint64() for _ in range(3))
    mem = (C.c_uint64 * 8)(64)
    if not kernel.GetSystemTimes(C.byref(idle), C.byref(system), C.byref(user)):
        raise OSError('GetSystemTimes failed')
    if not kernel.GlobalMemoryStatusEx(C.byref(mem)):
        raise OSError('GlobalMemoryStatusEx failed')
    return system.value + user.value, idle.value, mem[1], mem[2]


def percent(used, total):
    return max(0, min(100, round(100 * used / total))) if total > 0 else None


def reading(previous, stats):
    total, idle, mem, free = stats
    cpu = None
    if previous and idle >= previous[1]:
        elapsed = total - previous[0]
        cpu = percent(elapsed - (idle - previous[1]), elapsed)
    return cpu, max(0, min(mem, free)), mem


def capacity(size):
    if size <= 0:
        return '0KiB'
    scale = 1024
    for unit in 'KMGTP':
        if size < scale*1024 or unit == 'P':
            break
        scale *= 1024
    return '{:.1f}{}iB'.format(size/scale, unit)


def render(ip, cpu, free, total):
    out = bytearray(512)
    cpu_text = '--' if cpu is None else str(cpu) + '%'
    rows = ('IP '+ip, 'CPU '+cpu_text,
            'TOTAL '+(capacity(total) if total else '--'),
            'FREE  '+(capacity(free) if total else '--'))
    for page, row in enumerate(rows):
        for i, char in enumerate(row):
            x = page*128+1+7*i
            columns = FONT[char]
            width = 6 // len(columns)
            out[x:x+6] = bytes(bits << 1 for bits in columns for _ in range(width))
    return bytes(out)
