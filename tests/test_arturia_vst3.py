"""The parts of the Arturia VST3 host that differ on Windows, checked without loading a plug-in."""

from __future__ import annotations

import ctypes
import sys
from types import SimpleNamespace

import pytest

from pazo import _arturia_vst3 as host
from pazo import arturia_catalog
from pazo.au_render import arturia_au_installed


def test_class_ids_swap_byte_order_on_windows():
    canonical, native = '41727475415649534D494E3450726F63', '75747241564153494D494E3450726F63'
    assert host._tuid(canonical, com=True).hex().upper() == native
    assert host._cid_to_fuid_hex(bytes.fromhex(native), com=True) == canonical
    assert host._tuid(canonical, com=False).hex().upper() == canonical
    assert host._cid_to_fuid_hex(bytes.fromhex(canonical), com=False) == canonical


@pytest.mark.parametrize(('canonical', 'windows'), [
    ('0000000000000000C000000000000046', '0000000000000000C000000000000046'),  # FUnknown
    ('0007B650F24B4C0BA464EDB9F00B2ABB', '50B607004BF20B4CA464EDB9F00B2ABB'),  # IPluginFactory2
    ('C3BF6EA2309947529B6BF9901EE33E9B', 'A26EBFC3993052479B6BF9901EE33E9B'),  # IBStream
    ('E831FF31F2D54301928EBBEE25697802', '31FF31E8D5F20143928EBBEE25697802'),  # IComponent
    ('DCD7BBE37742448DA874AACC979C759E', 'E3BBD7DC42778D44A874AACC979C759E'),  # IEditController
])
def test_interface_ids_in_the_native_layout(canonical, windows):
    assert host._tuid(canonical, com=True).hex().upper() == windows


def test_windows_dll_of_a_flat_file_or_a_bundle(tmp_path):
    flat = tmp_path / 'Mini V4.vst3'
    flat.write_bytes(b'MZ')
    bundle = tmp_path / 'Jun-6 V.vst3'
    inside = bundle / 'Contents/x86_64-win/Jun-6 V.vst3'
    inside.parent.mkdir(parents=True)
    inside.write_bytes(b'MZ')
    assert host.resolve_windows_vst3_dll(flat) == flat
    assert host.resolve_windows_vst3_dll(bundle) == inside
    with pytest.raises(RuntimeError, match='No Windows x64 VST3 binary'):
        host.resolve_windows_vst3_dll(tmp_path / 'Absent.vst3')


def test_windows_never_loads_a_plugin_from_another_vendor(tmp_path, monkeypatch):
    dll = tmp_path / 'Other.vst3'
    dll.write_bytes(b'MZ')
    monkeypatch.setattr(host, 'IS_WIN', True)
    monkeypatch.setattr(sys, 'path', list(sys.path))
    monkeypatch.setattr(arturia_catalog, '_read_windows_pe_version_info', lambda _: ('Somebody Else', '1.0.0.0'))
    monkeypatch.setattr(host.C, 'WinDLL', lambda *a: pytest.fail('loaded a DLL'), raising=False)
    with pytest.raises(RuntimeError, match='Expected an Arturia'):
        host.open_factory(dll)


def test_windows_ends_the_host_without_teardown(monkeypatch):
    calls = []

    def current():
        return 7

    def terminate(handle, code):
        calls.append((handle, code))

    kernel32 = SimpleNamespace(GetCurrentProcess=current, TerminateProcess=terminate)
    monkeypatch.setattr(host, 'IS_WIN', True)
    monkeypatch.setattr(host.C, 'WinDLL', lambda name: kernel32, raising=False)
    monkeypatch.setattr(host.os, '_exit', lambda _: pytest.fail('os._exit deadlocks in DllMain on Windows'))
    host._hard_exit(1)
    assert calls == [(7, 1)]


def test_there_are_no_audio_units_off_macos(tmp_path):
    (tmp_path / 'Library/Audio/Plug-Ins/Components/Mini V4.component').mkdir(parents=True)
    assert arturia_au_installed('Mini V4', home=tmp_path, platform_name='darwin')
    assert not arturia_au_installed('Mini V4', home=tmp_path, platform_name='win32')


def test_parameter_info_matches_the_sdk_layout():
    info = host.ParameterInfo
    assert (info.stepCount.offset, info.defaultNormalizedValue.offset, info.flags.offset) == (772, 776, 788)
    assert ctypes.sizeof(info) == 792
