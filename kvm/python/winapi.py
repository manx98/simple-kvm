"""Common Win32 ctypes declarations, only imported on native Windows."""
import ctypes as C
import uuid

P, U, I, B, H = C.c_void_p, C.c_uint32, C.c_int32, C.c_ubyte, C.c_uint16


class GUID(C.Structure):
    _fields_ = [('data1', U), ('data2', H), ('data3', H), ('data4', B*8)]

    @classmethod
    def from_text(cls, text):
        return cls.from_buffer_copy(uuid.UUID(text).bytes_le)


def bind(lib, name, result, *args):
    fn = getattr(lib,name)
    fn.restype, fn.argtypes = result,args
    return fn


def com(obj, index, *args, result=I):
    address = C.cast(obj,C.POINTER(C.POINTER(P))).contents[index]
    types = tuple(t for t,_ in args)
    return C.WINFUNCTYPE(result,P,*types)(address)(obj,*(v for _,v in args))


def release(obj):
    if obj:
        com(obj,2,result=U)


def check(status, phase):
    if status < 0:
        raise OSError('{} (HRESULT 0x{:08X})'.format(phase,status&0xffffffff))
