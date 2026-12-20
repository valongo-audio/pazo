"""Private macOS subprocess for Arturia VST3 state I/O.

Uses the VST3 factory, IComponent, IEditController and IBStream interfaces.
The parent process applies timeouts and never loads native plugin code itself.
"""

from __future__ import annotations

import ctypes as C
import json
import os
import plistlib
import sys
from pathlib import Path


IUnknown = C.c_void_p
Result = C.c_int32
IID_UNKNOWN = bytes.fromhex('0000000000000000C000000000000046')
IID_PF2 = bytes.fromhex('0007B650F24B4C0BA464EDB9F00B2ABB')
IID_STREAM = bytes.fromhex('C3BF6EA2309947529B6BF9901EE33E9B')
IID_COMPONENT = bytes.fromhex('E831FF31F2D54301928EBBEE25697802')
IID_CONTROLLER = bytes.fromhex('DCD7BBE37742448DA874AACC979C759E')


def method(obj, index, result, *arguments):
    table = C.cast(obj, C.POINTER(C.POINTER(IUnknown)))[0]
    function = C.CFUNCTYPE(result, IUnknown, *arguments)(table[index])
    return lambda *args: function(obj, *args)


def checked(result, operation):
    if result != 0:
        raise RuntimeError(f'{operation} returned {result}')


class FactoryInfo(C.Structure):
    _fields_ = [('vendor', C.c_char * 64), ('url', C.c_char * 256),
                ('email', C.c_char * 128), ('flags', Result)]


class ClassInfo(C.Structure):
    _fields_ = [('cid', C.c_ubyte * 16), ('cardinality', Result),
                ('category', C.c_char * 32), ('name', C.c_char * 64)]


class ClassInfo2(C.Structure):
    _fields_ = [('cid', C.c_ubyte * 16), ('cardinality', Result),
                ('category', C.c_char * 32), ('name', C.c_char * 64),
                ('classFlags', C.c_uint32), ('subCategories', C.c_char * 128),
                ('vendor', C.c_char * 64), ('version', C.c_char * 64),
                ('sdkVersion', C.c_char * 64)]


class MemoryStream:
    """An IBStream implementation kept alive for the duration of a native call."""

    def __init__(self, data=b''):
        self.data = bytearray(data)
        self.position = 0

        def query(this, iid, obj):
            if C.string_at(iid, 16) in (IID_UNKNOWN, IID_STREAM):
                obj[0] = this
                return 0
            obj[0] = None
            return -1

        def read(this, buffer, count, actual):
            if count < 0:
                return 2
            chunk = bytes(self.data[self.position:self.position + count])
            if chunk:
                C.memmove(buffer, chunk, len(chunk))
            self.position += len(chunk)
            if actual:
                actual[0] = len(chunk)
            return 0

        def write(this, buffer, count, actual):
            if count < 0:
                return 2
            end = self.position + count
            if end > len(self.data):
                self.data.extend(b'\0' * (end - len(self.data)))
            self.data[self.position:end] = C.string_at(buffer, count)
            self.position = end
            if actual:
                actual[0] = count
            return 0

        def seek(this, offset, mode, actual):
            if mode not in (0, 1, 2):
                return 2
            self.position = max(0, (0, self.position, len(self.data))[mode] + offset)
            if actual:
                actual[0] = self.position
            return 0

        def tell(this, actual):
            if actual:
                actual[0] = self.position
            return 0

        ref = C.CFUNCTYPE(C.c_uint32, IUnknown)
        rw = C.CFUNCTYPE(Result, IUnknown, IUnknown, Result, C.POINTER(Result))
        self.callbacks = [
            C.CFUNCTYPE(Result, IUnknown, IUnknown, C.POINTER(IUnknown))(query),
            ref(lambda _: 1), ref(lambda _: 1), rw(read), rw(write),
            C.CFUNCTYPE(Result, IUnknown, C.c_int64, Result, C.POINTER(C.c_int64))(seek),
            C.CFUNCTYPE(Result, IUnknown, C.POINTER(C.c_int64))(tell),
        ]
        self.table = (IUnknown * len(self.callbacks))(*(C.cast(cb, IUnknown) for cb in self.callbacks))
        self.object = (IUnknown * 1)(C.cast(self.table, IUnknown))
        self.pointer = C.cast(self.object, IUnknown)


def set_state(obj, index, data, operation):
    stream = MemoryStream(data)
    checked(method(obj, index, Result, IUnknown)(stream.pointer), operation)


def get_state(obj, index, operation):
    stream = MemoryStream()
    checked(method(obj, index, Result, IUnknown)(stream.pointer), operation)
    if not stream.data:
        raise RuntimeError(f'{operation} returned an empty stream')
    return bytes(stream.data)


def open_factory(bundle: Path):
    info = plistlib.loads((bundle / 'Contents/Info.plist').read_bytes())
    if not info['CFBundleIdentifier'].lower().startswith('com.arturia.'):
        raise RuntimeError('Expected an Arturia VST3 bundle')
    library = C.CDLL(str(bundle / 'Contents/MacOS' / info['CFBundleExecutable']))
    cf = C.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
    cf.CFURLCreateFromFileSystemRepresentation.restype = IUnknown
    cf.CFURLCreateFromFileSystemRepresentation.argtypes = [IUnknown, C.c_char_p, C.c_long, C.c_bool]
    cf.CFBundleCreate.restype = IUnknown
    cf.CFBundleCreate.argtypes = [IUnknown, IUnknown]
    path = os.fsencode(bundle)
    url = cf.CFURLCreateFromFileSystemRepresentation(None, path, len(path), True)
    reference = cf.CFBundleCreate(None, url)
    library.bundleEntry.argtypes = [IUnknown]
    library.bundleEntry.restype = C.c_bool
    if not library.bundleEntry(reference):
        raise RuntimeError('VST3 bundle entry failed')
    library.GetPluginFactory.restype = IUnknown
    factory = library.GetPluginFactory()
    if not factory:
        raise RuntimeError('VST3 factory unavailable')
    return library, factory


def inspect_bundle(bundle: Path) -> dict:
    library, factory = open_factory(bundle)
    factory_info = FactoryInfo()
    vendor = ''
    if method(factory, 3, Result, C.POINTER(FactoryInfo))(C.byref(factory_info)) == 0:
        vendor = factory_info.vendor.decode('utf-8', errors='replace').strip()
    pf2 = IUnknown()
    has_pf2 = method(factory, 0, Result, C.c_char_p, C.POINTER(IUnknown))(IID_PF2, C.byref(pf2)) == 0 and bool(pf2)
    classes = []
    count = method(pf2 if has_pf2 else factory, 4, Result)()
    for index in range(count):
        if has_pf2:
            info = ClassInfo2()
            checked(method(pf2, 7, Result, Result, C.POINTER(ClassInfo2))(index, C.byref(info)), 'getClassInfo2')
            if info.category != b'Audio Module Class':
                continue
            sub_raw = info.subCategories.decode('utf-8', errors='replace').strip()
            subs = [part.strip() for part in sub_raw.split('|') if part.strip()]
            cls_vendor = info.vendor.decode('utf-8', errors='replace').strip() or vendor
            classes.append({
                'class_id': bytes(info.cid).hex().upper(),
                'name': info.name.decode('utf-8', errors='replace').strip() or bundle.stem,
                'vendor': cls_vendor,
                'sub_categories': subs,
                'is_instrument': 'Instrument' in subs if subs else True,
            })
        else:
            info = ClassInfo()
            checked(method(factory, 5, Result, Result, C.POINTER(ClassInfo))(index, C.byref(info)), 'getClassInfo')
            if info.category != b'Audio Module Class':
                continue
            classes.append({
                'class_id': bytes(info.cid).hex().upper(),
                'name': info.name.decode('utf-8', errors='replace').strip() or bundle.stem,
                'vendor': vendor,
                'sub_categories': [],
                'is_instrument': True,
            })
    return {'bundle': bundle.name, 'vendor': vendor, 'classes': classes}


def open_component(bundle: Path):
    library, factory = open_factory(bundle)
    classes = []
    for index in range(method(factory, 4, Result)()):
        info = ClassInfo()
        checked(method(factory, 5, Result, Result, C.POINTER(ClassInfo))(index, C.byref(info)), 'getClassInfo')
        if info.category == b'Audio Module Class':
            classes.append(bytes(info.cid))
    if len(classes) != 1:
        raise RuntimeError('Expected exactly one audio component class')
    cid = classes[0]
    component = IUnknown()
    checked(method(factory, 6, Result, C.c_char_p, C.c_char_p, C.POINTER(IUnknown))(
        cid, IID_COMPONENT, C.byref(component)), 'createInstance')
    if not component:
        raise RuntimeError('No component returned')
    checked(method(component, 3, Result, IUnknown)(None), 'initialize')
    controller = IUnknown()
    checked(method(component, 0, Result, C.c_char_p, C.POINTER(IUnknown))(
        IID_CONTROLLER, C.byref(controller)), 'queryInterface(IEditController)')
    if not controller:
        raise RuntimeError('No edit controller returned')
    return library, cid.hex().upper(), component, controller


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--inspect':
        payload = inspect_bundle(Path(sys.argv[2]))
        sys.stdout.write(json.dumps(payload))
        sys.stdout.flush()
        sys.stderr.flush()
        os._exit(0)
    bundle, comp_input, cont_input, result_dir = map(Path, sys.argv[1:])
    library, cid, component, controller = open_component(bundle)
    comp = comp_input.read_bytes()
    cont = cont_input.read_bytes()
    set_state(component, 12, comp, 'IComponent::setState')
    set_state(controller, 5, comp, 'IEditController::setComponentState')
    set_state(controller, 6, cont, 'IEditController::setState')
    (result_dir / 'component').write_bytes(get_state(component, 13, 'IComponent::getState'))
    (result_dir / 'controller').write_bytes(get_state(controller, 7, 'IEditController::getState'))
    (result_dir / 'info.json').write_text(json.dumps({'class_id': cid}), encoding='utf-8')
    # The isolated process owns the native runtime. Some builds abort during
    # global C++ teardown; all state I/O has completed before this exit.
    sys.stdout.flush()
    sys.stderr.flush()
    os._exit(0)


if __name__ == '__main__':
    main()
