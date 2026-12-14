#!/usr/bin/env python3
"""Dev-only macOS ctypes VST3 probe used to verify plugin class IDs and state formats empirically.

Not part of the pazo package (loads third-party plugin binaries). Usage:
  python3 -I tools/vst3_state_probe.py classes  "/Library/Audio/Plug-Ins/VST3/Vital.vst3"
  python3 -I tools/vst3_state_probe.py getstate  <bundle.vst3> out.bin
  python3 -I tools/vst3_state_probe.py roundtrip <bundle.vst3> in_state.bin out_state.bin

roundtrip feeds a Comp-chunk state to IComponent::setState and writes IComponent::getState back,
which is how the Vital / Surge XT VST3 layouts in docs/SPEC.md §2.4 were confirmed.
"""
import ctypes, sys, os, struct, json
from ctypes import (c_void_p, c_int32, c_int64, c_char_p, c_ubyte, c_char, POINTER, CFUNCTYPE,
                    Structure, byref, cast, c_bool, c_long)

def uid(s):
    return bytes.fromhex(s.replace('-', ''))
IID_FUNKNOWN = uid('00000000-0000-0000-C000-000000000046')
IID_IBSTREAM = uid('C3BF6EA2-3099-4752-9B6B-F9901EE33E9B')
IID_ICOMPONENT = uid('E831FF31-F2D5-4301-928E-BBEE25697802')
IID_IEDITCONTROLLER = uid('DCD7BBE3-7742-448D-A874-AACC979C759E')
kResultOk = 0
kNoInterface = -1

cf = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
cf.CFURLCreateFromFileSystemRepresentation.restype = c_void_p
cf.CFURLCreateFromFileSystemRepresentation.argtypes = [c_void_p, c_char_p, c_long, c_bool]
cf.CFBundleCreate.restype = c_void_p
cf.CFBundleCreate.argtypes = [c_void_p, c_void_p]

def vfn(obj, index, restype, *argtypes):
    vtbl = cast(c_void_p(obj), POINTER(POINTER(c_void_p)))[0]
    f = CFUNCTYPE(restype, c_void_p, *argtypes)(vtbl[index])
    return lambda *a: f(obj, *a)

class PClassInfo(Structure):
    _fields_ = [('cid', c_ubyte * 16), ('cardinality', c_int32), ('category', c_char * 32), ('name', c_char * 64)]

# ---- IBStream implemented in Python
QI = CFUNCTYPE(c_int32, c_void_p, c_void_p, POINTER(c_void_p))
REF = CFUNCTYPE(ctypes.c_uint32, c_void_p)
RW = CFUNCTYPE(c_int32, c_void_p, c_void_p, c_int32, POINTER(c_int32))
SEEK = CFUNCTYPE(c_int32, c_void_p, c_int64, c_int32, POINTER(c_int64))
TELL = CFUNCTYPE(c_int32, c_void_p, POINTER(c_int64))

class MemStream:
    def __init__(self, data=b''):
        self.buf = bytearray(data); self.pos = 0
        def qi(this, iid, obj):
            i = ctypes.string_at(iid, 16)
            if i in (IID_FUNKNOWN, IID_IBSTREAM):
                obj[0] = this; return kResultOk
            obj[0] = None; return kNoInterface
        def addref(this): return 1
        def release(this): return 1
        def read(this, buf, n, nread):
            chunk = bytes(self.buf[self.pos:self.pos + n])
            ctypes.memmove(buf, chunk, len(chunk)); self.pos += len(chunk)
            if nread: nread[0] = len(chunk)
            return kResultOk
        def write(this, buf, n, nwritten):
            data = ctypes.string_at(buf, n)
            end = self.pos + n
            if end > len(self.buf): self.buf.extend(b'\0' * (end - len(self.buf)))
            self.buf[self.pos:end] = data; self.pos = end
            if nwritten: nwritten[0] = n
            return kResultOk
        def seek(this, pos, mode, result):
            base = {0: 0, 1: self.pos, 2: len(self.buf)}[mode]
            self.pos = max(0, base + pos)
            if result: result[0] = self.pos
            return kResultOk
        def tell(this, pos):
            if pos: pos[0] = self.pos
            return kResultOk
        self._cbs = [QI(qi), REF(addref), REF(release), RW(read), RW(write), SEEK(seek), TELL(tell)]
        self._vt = (c_void_p * 7)(*[cast(c, c_void_p) for c in self._cbs])
        self._obj = (c_void_p * 1)(cast(self._vt, c_void_p))
    @property
    def ptr(self): return cast(self._obj, c_void_p).value

def load_factory(bundle):
    name = os.path.splitext(os.path.basename(bundle))[0]
    lib = ctypes.CDLL(os.path.join(bundle, 'Contents/MacOS', name))
    url = cf.CFURLCreateFromFileSystemRepresentation(None, bundle.encode(), len(bundle.encode()), True)
    bref = cf.CFBundleCreate(None, url)
    try:
        lib.bundleEntry.restype = c_bool; lib.bundleEntry.argtypes = [c_void_p]; lib.bundleEntry(bref)
    except AttributeError:
        pass
    lib.GetPluginFactory.restype = c_void_p
    return lib, lib.GetPluginFactory()

def classes(fac):
    n = vfn(fac, 4, c_int32)()
    out = []
    for i in range(n):
        ci = PClassInfo(); vfn(fac, 5, c_int32, c_int32, POINTER(PClassInfo))(i, byref(ci))
        out.append((bytes(ci.cid).hex().upper(), ci.category.decode(), ci.name.decode()))
    return out

def create(fac, cid_hex, iid):
    obj = c_void_p()
    cid = ctypes.create_string_buffer(bytes.fromhex(cid_hex), 16)
    iidb = ctypes.create_string_buffer(iid, 16)
    r = vfn(fac, 6, c_int32, c_void_p, c_void_p, POINTER(c_void_p))(cast(cid, c_void_p), cast(iidb, c_void_p), byref(obj))
    return r, obj.value

def comp_get_state(comp):
    s = MemStream(); r = vfn(comp, 13, c_int32, c_void_p)(s.ptr); return r, bytes(s.buf)

def comp_set_state(comp, data):
    s = MemStream(data); r = vfn(comp, 12, c_int32, c_void_p)(s.ptr); return r

def open_component(bundle):
    lib, fac = load_factory(bundle)
    cls = classes(fac)
    audio = [c for c in cls if c[1] == 'Audio Module Class'][0]
    r, comp = create(fac, audio[0], IID_ICOMPONENT)
    assert r == 0 and comp, f'createInstance failed {r}'
    r = vfn(comp, 3, c_int32, c_void_p)(None)
    return lib, fac, cls, comp, r

if __name__ == '__main__':
    cmd, bundle = sys.argv[1], sys.argv[2]
    lib, fac, cls, comp, rinit = open_component(bundle)
    if cmd == 'classes':
        for c in cls: print(*c)
        print('initialize ->', rinit)
    elif cmd == 'getstate':
        r, data = comp_get_state(comp); print('getState ->', r, len(data))
        open(sys.argv[3], 'wb').write(data)
    elif cmd == 'roundtrip':
        data = open(sys.argv[3], 'rb').read()
        r = comp_set_state(comp, data); print('setState ->', r)
        r2, out = comp_get_state(comp); print('getState ->', r2, len(out))
        open(sys.argv[4], 'wb').write(out)
    sys.stdout.flush(); os._exit(0)
