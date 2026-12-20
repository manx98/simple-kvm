"""Windows HID class, leaves MSC and the rest of the composite device alone."""
import ctypes as C
import secrets
import time

from kvmctl import DeviceRejected, pack, unpack
from winapi import B, H, I, P, U, GUID, bind

K = C.WinDLL('kernel32',use_last_error=True)
S = C.WinDLL('setupapi',use_last_error=True)
D = C.WinDLL('hid',use_last_error=True)
W = C.c_wchar_p
INVALID = P(-1).value


class Interface(C.Structure):
    _fields_=[('size',U),('guid',GUID),('flags',U),('reserved',C.c_size_t)]


class Overlapped(C.Structure):
    _fields_=[('internal',C.c_size_t),('high',C.c_size_t),('offset',U),('offset_high',U),('event',P)]


# HIDP_CAPS all members are USHORT; the unused array in the middle has 17 entries.
class Caps(C.Structure):
    _fields_=[('usage',H),('page',H),('input',H),('output',H),('feature',H),
              ('reserved',H*17),('links',H),('input_buttons',H),('input_values',H),
              ('input_indices',H),('output_buttons',H),('output_values',H),
              ('output_indices',H),('feature_buttons',H),('feature_values',H),('feature_indices',H)]


class ValueCaps(C.Structure):
    _fields_=[('page',H),('report',B),('alias',B),('bits',H),('collection',H),
              ('link_usage',H),('link_page',H),('range',B),('string_range',B),
              ('designator_range',B),('absolute',B),('null',B),('reserved',B),
              ('bit_size',H),('count',H),('reserved2',H*5),
              ('units_exp',U),('units',U),('logical_min',I),('logical_max',I),
              ('physical_min',I),('physical_max',I),('usage_fields',H*8)]


get_guid=bind(D,'HidD_GetHidGuid',None,C.POINTER(GUID))
prepare=bind(D,'HidD_GetPreparsedData',B,P,C.POINTER(P))
free=bind(D,'HidD_FreePreparsedData',B,P)
caps=bind(D,'HidP_GetCaps',I,P,C.POINTER(Caps))
value_caps=bind(D,'HidP_GetValueCaps',I,I,C.POINTER(ValueCaps),C.POINTER(H),P)
get_devs=bind(S,'SetupDiGetClassDevsW',P,C.POINTER(GUID),W,P,U)
enum=bind(S,'SetupDiEnumDeviceInterfaces',I,P,P,C.POINTER(GUID),U,C.POINTER(Interface))
detail=bind(S,'SetupDiGetDeviceInterfaceDetailW',I,P,C.POINTER(Interface),P,U,C.POINTER(U),P)
destroy=bind(S,'SetupDiDestroyDeviceInfoList',I,P)
create=bind(K,'CreateFileW',P,W,U,U,P,U,U,P)
close=bind(K,'CloseHandle',I,P)
event=bind(K,'CreateEventW',P,P,I,I,W)
wait=bind(K,'WaitForSingleObject',U,P,U)
cancel=bind(K,'CancelIoEx',I,P,C.POINTER(Overlapped))
result=bind(K,'GetOverlappedResult',I,P,C.POINTER(Overlapped),C.POINTER(U),I)
read=bind(K,'ReadFile',I,P,P,U,C.POINTER(U),C.POINTER(Overlapped))
write=bind(K,'WriteFile',I,P,P,U,C.POINTER(U),C.POINTER(Overlapped))


def identified(handle):
    parsed=P()
    if not prepare(handle,C.byref(parsed)):
        return False
    try:
        info=Caps()
        if caps(parsed,C.byref(info))!=0x00110000 or (
            info.page,info.usage,info.input,info.output,info.feature,
            info.input_buttons,info.output_buttons,info.input_values,info.output_values
        )!=(0xff00,1,65,65,0,0,0,1,1):
            return False
        for kind,usage in [(0,2),(1,3)]:
            cap=ValueCaps()
            n=H(1)
            if value_caps(kind,C.byref(cap),C.byref(n),parsed)!=0x00110000 or n.value!=1:
                return False
            if (cap.page,cap.report,cap.bit_size,cap.count,cap.usage_fields[0])!=(0xff00,0,8,64,usage):
                return False
        return True
    finally:
        free(parsed)


def controllers():
    guid=GUID()
    get_guid(C.byref(guid))
    items=get_devs(C.byref(guid),None,None,0x12)
    if items==INVALID:
        raise C.WinError(C.get_last_error())
    paths=[]
    try:
        index=0
        while True:
            item=Interface(size=C.sizeof(Interface))
            if not enum(items,None,C.byref(guid),index,C.byref(item)):
                code=C.get_last_error()
                if code==259:
                    break
                raise C.WinError(code)
            index+=1
            need=U()
            detail(items,C.byref(item),None,0,C.byref(need),None)
            if not 8<=need.value<=65536:
                continue
            buf=C.create_string_buffer(need.value)
            U.from_buffer(buf).value=8 if C.sizeof(P)==8 else 6
            if not detail(items,C.byref(item),buf,len(buf),None,None):
                continue
            path=C.wstring_at(C.addressof(buf)+4)
            handle=create(path,0,3,None,3,0,None)
            if handle==INVALID:
                continue
            try:
                if identified(handle):
                    paths.append(path)
            finally:
                close(handle)
    finally:
        destroy(items)
    return paths


class WindowsHID:
    def __init__(self, path):
        self.seq=secrets.randbelow(256)
        # A shared read probe is permitted, but another writable KVM client must fail.
        self.handle=create(path,0xc0000000,1,None,3,0x40000000,None)
        if self.handle==INVALID:
            raise C.WinError(C.get_last_error())
        if not identified(self.handle):
            self.close()
            raise OSError('Windows HID 描述符与 J1 不匹配')

    def close(self):
        if self.handle!=INVALID:
            close(self.handle);self.handle=INVALID

    def io(self, fn, buf, deadline):
        remain=int((deadline-time.monotonic())*1000)
        if remain<=0:
            raise TimeoutError('J1 timeout')
        done=event(None,True,False,None)
        if not done:
            raise C.WinError(C.get_last_error())
        op=Overlapped(event=done)
        n=U()
        try:
            if not fn(self.handle,buf,C.sizeof(buf),C.byref(n),C.byref(op)):
                code=C.get_last_error()
                if code!=997:
                    raise C.WinError(code)
                status=wait(done,remain)
                if status!=0:
                    cancel(self.handle,C.byref(op))
                    result(self.handle,C.byref(op),C.byref(n),True)
                    raise TimeoutError('J1 timeout; command not replayed')
                if not result(self.handle,C.byref(op),C.byref(n),False):
                    raise C.WinError(C.get_last_error())
            return n.value
        finally:
            close(done)

    def command(self, op, data=b''):
        for attempt in range(2):
            seq=self.seq
            self.seq=(seq+1)&255
            deadline=time.monotonic()+0.25
            tx=C.create_string_buffer(b'\0'+pack(seq,op,data),65)
            if self.io(write,tx,deadline)!=65:
                raise OSError('short HID write')
            while True:
                rx=C.create_string_buffer(65)
                size=self.io(read,rx,deadline)
                if size!=65 or rx.raw[0]!=0:
                    continue
                value=unpack(rx.raw[1:],seq)
                if value is None:
                    continue
                status,payload=value
                if len(payload)!=4 or payload[:2]!=bytes([op,1]):
                    continue
                if not status:
                    return payload[2:]
                if status!=10 or attempt:
                    raise DeviceRejected(op,status)
                break
