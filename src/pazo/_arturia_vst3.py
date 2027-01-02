"""Private macOS and Windows subprocess for Arturia VST3 state I/O.

Uses the VST3 factory, IComponent, IEditController and IBStream interfaces.
The parent process applies timeouts and never loads native plugin code itself.
"""

from __future__ import annotations

import ctypes as C
import json
import os
import plistlib
import struct
import sys
import traceback
from pathlib import Path


IS_WIN = sys.platform == 'win32'
FUNCTYPE = C.WINFUNCTYPE if IS_WIN else C.CFUNCTYPE
IUnknown = C.c_void_p
Result = C.c_int32
# The SDK builds Windows plug-ins COM_COMPATIBLE: other TUID byte order and HRESULT codes.
K_NO_INTERFACE = -2147467262 if IS_WIN else -1
K_INVALID_ARGUMENT = -2147024809 if IS_WIN else 2


def _swap_guid(raw16: bytes, source: str, target: str) -> bytes:
    return struct.pack(target + 'IHH8s', *struct.unpack(source + 'IHH8s', raw16))


def _tuid(hex32: str, com: bool = IS_WIN) -> bytes:
    """Native TUID bytes of a class or interface ID written as `FUID::toString()` does."""
    raw = bytes.fromhex(hex32)
    return _swap_guid(raw, '>', '<') if com else raw


def _cid_to_fuid_hex(raw16: bytes, com: bool = IS_WIN) -> str:
    """The canonical hex form, as stored in `.vstpreset` files, of native TUID bytes."""
    return (_swap_guid(raw16, '<', '>') if com else raw16).hex().upper()


IID_UNKNOWN = _tuid('0000000000000000C000000000000046')
IID_PF2 = _tuid('0007B650F24B4C0BA464EDB9F00B2ABB')
IID_STREAM = _tuid('C3BF6EA2309947529B6BF9901EE33E9B')
IID_COMPONENT = _tuid('E831FF31F2D54301928EBBEE25697802')
IID_CONTROLLER = _tuid('DCD7BBE37742448DA874AACC979C759E')


def method(obj, index, result, *arguments):
    table = C.cast(obj, C.POINTER(C.POINTER(IUnknown)))[0]
    function = FUNCTYPE(result, IUnknown, *arguments)(table[index])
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


class ParameterInfo(C.Structure):
    _fields_ = [('id', C.c_uint32), ('title', C.c_uint16 * 128), ('shortTitle', C.c_uint16 * 128),
                ('units', C.c_uint16 * 128), ('stepCount', C.c_int32), ('defaultNormalizedValue', C.c_double),
                ('unitId', C.c_int32), ('flags', C.c_int32)]


def _text(buffer) -> str:
    return bytes(buffer).decode('utf-16-le', errors='replace').split('\0')[0].strip()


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
            return K_NO_INTERFACE

        def read(this, buffer, count, actual):
            if count < 0:
                return K_INVALID_ARGUMENT
            chunk = bytes(self.data[self.position:self.position + count])
            if chunk:
                C.memmove(buffer, chunk, len(chunk))
            self.position += len(chunk)
            if actual:
                actual[0] = len(chunk)
            return 0

        def write(this, buffer, count, actual):
            if count < 0:
                return K_INVALID_ARGUMENT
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
                return K_INVALID_ARGUMENT
            self.position = max(0, (0, self.position, len(self.data))[mode] + offset)
            if actual:
                actual[0] = self.position
            return 0

        def tell(this, actual):
            if actual:
                actual[0] = self.position
            return 0

        ref = FUNCTYPE(C.c_uint32, IUnknown)
        rw = FUNCTYPE(Result, IUnknown, IUnknown, Result, C.POINTER(Result))
        self.callbacks = [
            FUNCTYPE(Result, IUnknown, IUnknown, C.POINTER(IUnknown))(query),
            ref(lambda _: 1), ref(lambda _: 1), rw(read), rw(write),
            FUNCTYPE(Result, IUnknown, C.c_int64, Result, C.POINTER(C.c_int64))(seek),
            FUNCTYPE(Result, IUnknown, C.POINTER(C.c_int64))(tell),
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


def resolve_windows_vst3_dll(bundle: Path) -> Path:
    """The DLL of a Windows VST3: the file itself, or the one inside a bundle folder."""
    if bundle.is_file():
        return bundle
    inside = bundle / 'Contents/x86_64-win' / bundle.name
    if inside.is_file():
        return inside
    raise RuntimeError(f'No Windows x64 VST3 binary in {bundle}')


def _open_windows_factory(bundle: Path):
    dll = resolve_windows_vst3_dll(bundle)
    # This file runs as a script: make the package that holds it importable.
    sys.path.append(str(Path(__file__).resolve().parents[1]))
    from pazo.arturia_catalog import _read_windows_pe_version_info

    info = _read_windows_pe_version_info(dll)
    if not info or not info[0].casefold().startswith('arturia'):
        raise RuntimeError('Expected an Arturia VST3 plugin')
    ole32 = C.WinDLL('ole32')
    ole32.CoInitializeEx.argtypes = [C.c_void_p, C.c_uint32]
    ole32.CoInitializeEx.restype = Result
    started = ole32.CoInitializeEx(None, 2)
    if started not in (0, 1, -2147417850):  # done, already done, or done in another apartment mode
        raise RuntimeError(f'CoInitializeEx returned {started}')
    directory = os.add_dll_directory(str(dll.parent))
    library = C.WinDLL(str(dll))
    library._pazo_dll_directory = directory  # keep the search path alive as long as the DLL
    init = getattr(library, 'InitDll', None)
    if init is not None:
        init.argtypes = []
        init.restype = C.c_bool
        if not init():
            raise RuntimeError('VST3 InitDll failed')
    library.GetPluginFactory.argtypes = []
    library.GetPluginFactory.restype = IUnknown
    factory = library.GetPluginFactory()
    if not factory:
        raise RuntimeError('VST3 factory unavailable')
    return library, factory


def open_factory(bundle: Path):
    if IS_WIN:
        return _open_windows_factory(bundle)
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
                'class_id': _cid_to_fuid_hex(bytes(info.cid)),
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
                'class_id': _cid_to_fuid_hex(bytes(info.cid)),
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
    return library, _cid_to_fuid_hex(cid), component, controller


def describe_parameters(bundle: Path, state: bytes, steps: dict[str, int | None]) -> tuple[dict, bytes]:
    """What the plug-in itself says of the parameters in `steps`, with `state` loaded.

    `text` is the value it displays at every position of a switch, or at 0, 1/4, 1/2, 3/4 and 1. The state comes back as
    the plug-in saves it.
    """
    _library, _cid, component, controller = open_component(bundle)
    set_state(component, 12, state, 'IComponent::setState')
    set_state(controller, 5, state, 'IEditController::setComponentState')
    read_info = method(controller, 9, Result, C.c_int32, C.POINTER(ParameterInfo))
    to_text = method(controller, 10, Result, C.c_uint32, C.c_double, C.POINTER(C.c_uint16 * 128))
    value_of = method(controller, 14, C.c_double, C.c_uint32)
    found = {}
    for index in range(method(controller, 8, C.c_int32)()):
        info = ParameterInfo()
        if read_info(index, C.byref(info)) != 0 or str(info.id) not in steps:
            continue
        count = steps[str(info.id)] or 4
        shown = []
        for position in range(count + 1):
            buffer = (C.c_uint16 * 128)()
            shown.append(_text(buffer) if to_text(info.id, position / count, C.byref(buffer)) == 0 else '')
        found[str(info.id)] = {'label': _text(info.title), 'unit': _text(info.units), 'value': value_of(info.id),
                               'steps': info.stepCount, 'text': shown}
    return found, get_state(component, 13, 'IComponent::getState')


def _hard_exit(code: int = 0):
    """End the process without global teardown: it aborts on macOS and deadlocks in DllMain on Windows."""
    sys.stdout.flush()
    sys.stderr.flush()
    if IS_WIN:
        kernel32 = C.WinDLL('kernel32')
        kernel32.GetCurrentProcess.restype = C.c_void_p
        kernel32.TerminateProcess.argtypes = [C.c_void_p, C.c_uint32]
        kernel32.TerminateProcess(kernel32.GetCurrentProcess(), code)
    else:
        os._exit(code)


def main():
    if len(sys.argv) == 3 and sys.argv[1] == '--inspect':
        payload = inspect_bundle(Path(sys.argv[2]))
        sys.stdout.write(json.dumps(payload))
        _hard_exit()
    if len(sys.argv) == 6 and sys.argv[1] == '--parameters':
        bundle, state, request, output = map(Path, sys.argv[2:])
        found, saved = describe_parameters(bundle, state.read_bytes(), json.loads(request.read_text(encoding='utf-8')))
        output.write_text(json.dumps(found), encoding='utf-8')
        output.with_suffix('.state').write_bytes(saved)
        _hard_exit()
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
    # The isolated process owns the native runtime, and all state I/O is complete.
    _hard_exit()


if __name__ == '__main__':
    try:
        main()
    except Exception:  # a normal exit after a failure would hang or abort the same way
        traceback.print_exc()
        _hard_exit(1)
