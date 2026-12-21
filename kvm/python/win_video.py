"""Media Foundation native MJPG camera capture. No decoder or transcoder."""
import ctypes as C
from contextlib import contextmanager
import struct
import sys

from winapi import B, I, P, U, GUID, bind, check, com, release

G=GUID.from_text
SOURCE=G('c60ac5fe-252a-478f-a0ef-bc8fa5f7cad3')
CAPTURE=G('8ac3587a-4ae7-42d8-99e0-0a6013eef90f')
SYMLINK=G('58f0aad8-22bf-4f8a-bb3d-d2c4978c6e2f')
NAME=G('60d0e559-52f8-4fa2-bbce-acdb34a8ec01')
IMF_MEDIA_SOURCE=G('279a808d-aec7-40c8-9c6b-a6b492c78a66')
NOCONVERT=G('98d5b065-1374-4847-8d5d-31520fee7156')
SUBTYPE=G('f7e34c9a-42e8-4714-b74b-cb29d72c35e5')
SIZE=G('1652c33d-d6b2-4012-b834-72030849a37d')
RATE=G('c459a2e8-3d2c-4e44-b132-fee5156c7bb0')
MJPG=G('47504a4d-0000-0010-8000-00aa00389b71')
VIDEO=0xfffffffc

ole=C.WinDLL('ole32')
plat=C.WinDLL('mfplat')
mf=C.WinDLL('mf')
reader_dll=C.WinDLL('mfreadwrite')
init=bind(ole,'CoInitializeEx',I,P,U)
uninit=bind(ole,'CoUninitialize',None)
free=bind(ole,'CoTaskMemFree',None,P)
start=bind(plat,'MFStartup',I,U,U)
shutdown=bind(plat,'MFShutdown',I)
attr=bind(plat,'MFCreateAttributes',I,C.POINTER(P),U)
enum=bind(mf,'MFEnumDeviceSources',I,P,C.POINTER(C.POINTER(P)),C.POINTER(U))
open_reader=bind(reader_dll,'MFCreateSourceReaderFromMediaSource',I,P,P,C.POINTER(P))


@contextmanager
def media():
    check(init(None,0),'初始化 COM')
    try:
        check(start(0x00020070,0),'启动 Media Foundation')
        try:
            yield
        finally:
            shutdown()
    finally:
        uninit()


@contextmanager
def activations():
    opts=P()
    results=C.POINTER(P)()
    n=U()
    check(attr(C.byref(opts),1),'创建采集设备筛选条件')
    try:
        check(com(opts,24,(P,C.byref(SOURCE)),(P,C.byref(CAPTURE))),'设置视频设备类型')
        check(enum(opts,C.byref(results),C.byref(n)),'枚举 Windows 视频设备')
        yield results,n.value
    finally:
        if results:
            for i in range(n.value):
                release(results[i])
            free(C.cast(results,P))
        release(opts)


def attribute_text(obj, key):
    ptr=P()
    n=U()
    check(com(obj,13,(P,C.byref(key)),(P,C.byref(ptr)),(P,C.byref(n))),'读取视频设备名称')
    try:
        return C.wstring_at(ptr,n.value)
    finally:
        free(ptr)


def cameras():
    with media(),activations() as (items,n):
        result=[]
        for i in range(n):
            try:
                result.append((attribute_text(items[i],SYMLINK),attribute_text(items[i],NAME)))
            except OSError:
                continue
        return result


def number(obj, key, default):
    result=C.c_uint64()
    if com(obj,8,(P,C.byref(key)),(P,C.byref(result)))<0:
        return default
    return result.value>>32,result.value&0xffffffff


def set_format(reader, width, height, fps, exact):
    best, score=None,None
    try:
        for i in range(4096):
            current=P()
            if com(reader,5,(U,VIDEO),(U,i),(P,C.byref(current)))<0:
                break
            try:
                subtype=GUID()
                if com(current,10,(P,C.byref(SUBTYPE)),(P,C.byref(subtype)))<0 or bytes(subtype)!=bytes(MJPG):
                    continue
                w,h=number(current,SIZE,(0,0))
                if exact and (w,h)!=(width,height):
                    continue
                num,den=number(current,RATE,(0,1))
                err=(abs(w-width)+abs(h-height),abs(num/max(den,1)-fps))
                if score is not None and err>=score:
                    continue
                release(best)
                best,score=current,err
                current=None
            finally:
                release(current)
        if not best:
            raise OSError('采集卡不支持所选分辨率' if exact else '此视频设备没有原生 MJPEG 档位')
        check(com(reader,7,(U,VIDEO),(P,None),(P,best)),'设定原生 MJPEG 格式')
    finally:
        release(best)


def grab(reader):
    sample=P()
    flags=U()
    check(com(reader,9,(U,VIDEO),(U,0),(P,None),(P,C.byref(flags)),(P,None),(P,C.byref(sample))),
          '读取 MJPEG 帧')
    try:
        if flags.value&3:
            raise OSError('采集设备停止或断开')
        if not sample:
            return
        buf=P()
        check(com(sample,41,(P,C.byref(buf))),'读取 MJPEG 数据')
        try:
            ptr=P()
            used=U()
            check(com(buf,3,(P,C.byref(ptr)),(P,None),(P,C.byref(used))),'映射 MJPEG 数据')
            try:
                if 4<=used.value<=8<<20 and ptr:
                    frame=C.string_at(ptr,used.value).rstrip(b'\0')
                    if frame.startswith(b'\xff\xd8') and frame.endswith(b'\xff\xd9'):
                        return frame
            finally:
                com(buf,4)
        finally:
            release(buf)
    finally:
        release(sample)


def capture_frames(path, width, height, fps, exact):
    with media(),activations() as (items,n):
        for i in range(n):
            try:
                match=(attribute_text(items[i],SYMLINK).casefold()==path.casefold())
            except OSError:
                continue
            if match:
                activate=items[i]
                break
        else:
            raise OSError('所选 Windows 视频设备已断开')
        source,reader,opts=P(),P(),P()
        try:
            check(com(activate,33,(P,C.byref(IMF_MEDIA_SOURCE)),(P,C.byref(source))),'打开 Windows 采集设备')
            check(attr(C.byref(opts),1),'创建 MJPEG 采集参数')
            check(com(opts,21,(P,C.byref(NOCONVERT)),(U,1)),'禁用视频转码')
            check(open_reader(source,opts,C.byref(reader)),'打开 Media Foundation Source Reader')
            check(com(reader,4,(U,0xfffffffe),(I,0)),'清除视频流选择')
            check(com(reader,4,(U,VIDEO),(I,1)),'选择视频流')
            set_format(reader,width,height,fps,exact)
            while True:
                frame=grab(reader)
                if frame is not None:
                    sys.stdout.buffer.write(struct.pack('!I',len(frame))+frame)
                    sys.stdout.buffer.flush()
        finally:
            release(reader)
            release(opts)
            if source:
                com(activate,34)
                release(source)
