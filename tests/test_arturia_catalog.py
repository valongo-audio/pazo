import ctypes
import plistlib
import sqlite3
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from pazo import arturia_catalog
from pazo.arturia_catalog import arturia_preset_root, arturia_vst3_bundles, read_arturia_catalog
from pazo.external_plugins import default_vst3_dirs
from pazo.mcp_server import tool_list_catalog

_SCHEMA = """
CREATE TABLE Preset_Id(key_id,name,file_path,instrument_version,favorite,rating,hide_in_browser,instrument_key,type_v2,subtype_v2,pack);
CREATE TABLE Instruments(key_id,name,category_id);
CREATE TABLE Types_V2(key_id,name);
CREATE TABLE Subtypes_V2(key_id,name);
CREATE TABLE Packs(key_id,name,factory);
CREATE TABLE Characteristics(key_id,name);
CREATE TABLE Preset_Characteristics(preset_key,characteristic_key);
"""


def test_catalog_only_installed_visible_instrument_presets(tmp_path, monkeypatch):
    root = tmp_path / 'Presets'
    root.mkdir()
    dirs = tmp_path / 'VST3'
    dirs.mkdir()
    for name in ('Mini V4', 'Delay', 'Pigments'):
        contents = dirs / f'{name}.vst3/Contents'
        (contents / 'MacOS').mkdir(parents=True)
        (contents / 'MacOS' / name).touch()
        (contents / 'Info.plist').write_bytes(plistlib.dumps({
            'CFBundleIdentifier': f'com.Arturia.{name}.vst3', 'CFBundleExecutable': name,
            'CFBundleShortVersionString': '4.0.4.6366',
        }))
    db_path = root / 'db.db3'
    with sqlite3.connect(db_path) as db:
        db.executescript(_SCHEMA + '''
        INSERT INTO Instruments VALUES (1,'Mini',1),(2,'Delay',9),(3,'Pigments',2),(4,'Other',1);
        INSERT INTO Types_V2 VALUES (1,'Bass');
        INSERT INTO Subtypes_V2 VALUES (1,'Soft Bass');
        INSERT INTO Packs VALUES (1,'Factory',1);
        INSERT INTO Characteristics VALUES (1,'Warm');
        INSERT INTO Preset_Characteristics VALUES (1,1);
        ''')
        for key, name, product, instrument, hidden, exists in (
            (1, 'Round', 'Mini V4', 1, 0, True), (2, 'Hidden', 'Mini V4', 1, 1, True),
            (3, 'Missing', 'Mini V4', 1, 0, False), (4, 'FX', 'Delay', 2, 0, True),
            (5, 'View', 'Pigments', 3, 0, True), (6, 'Other', 'Other', 4, 0, True),
        ):
            path = root / product / 'Factory/Factory' / name
            if exists:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            db.execute('INSERT INTO Preset_Id VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (key, name, str(path), '1', 1, 3, hidden, instrument, 1, 1, 1))
    before = db_path.read_bytes()
    catalog = read_arturia_catalog(preset_root=root, vst3_dirs=[dirs], platform_name='darwin')
    assert db_path.read_bytes() == before
    assert [i['name'] for i in catalog.instruments] == ['Mini V4', 'Pigments']
    assert [i['authoring_supported'] for i in catalog.instruments] == [True, False]
    assert [p['name'] for p in catalog.presets] == ['Round', 'View']
    assert catalog.presets[0]['characteristics'] == ['Warm']
    monkeypatch.setattr('pazo.mcp_server.read_arturia_catalog', lambda **kwargs: catalog)
    result = tool_list_catalog('arturia_presets', query='warm')
    assert result['counts']['arturia_presets'] == 1
    assert result['installed_counts']['arturia_presets'] == 2


def test_missing_or_invalid_catalog(tmp_path):
    missing = read_arturia_catalog(preset_root=tmp_path, vst3_dirs=[])
    assert not missing.instruments and missing.warning
    (tmp_path / 'db.db3').write_text('invalid')
    broken = read_arturia_catalog(preset_root=tmp_path, vst3_dirs=[])
    assert not broken.presets and 'Cannot read' in broken.warning


def test_windows_paths(tmp_path, monkeypatch):
    assert arturia_preset_root('win32', env={'PROGRAMDATA': str(tmp_path)}) == tmp_path / 'Arturia/Presets'
    assert arturia_preset_root('win32', env={}) == Path(r'C:\ProgramData') / 'Arturia/Presets'
    assert arturia_preset_root('linux') is None
    common = default_vst3_dirs(tmp_path, platform_name='win32', env={'COMMONPROGRAMFILES': ' '})[0]
    assert common == Path(r'C:\Program Files\Common Files') / 'VST3'


class _Key:
    def __init__(self, value):
        self.value = value

    def __enter__(self):
        return self.value

    def __exit__(self, *_):
        return False


def test_a_moved_library_is_found_through_the_registry(tmp_path, monkeypatch):
    moved = tmp_path / 'Moved/Arturia'
    (moved / 'Presets').mkdir(parents=True)
    (moved / 'Presets/db.db3').touch()
    products = {'ASC': {}, 'Mini V4': {'installdir': str(moved / 'Resources')}}

    def open_key(parent, name):
        return _Key(products if parent == 'HKLM' else parent[name])

    def query_value(key, name):
        if name not in key:
            raise OSError(name)
        return key[name], 1

    monkeypatch.setitem(sys.modules, 'winreg', SimpleNamespace(
        HKEY_LOCAL_MACHINE='HKLM', OpenKey=open_key, QueryValueEx=query_value,
        QueryInfoKey=lambda key: (len(key), 0, 0), EnumKey=lambda key, i: list(key)[i],
    ))
    monkeypatch.setattr(sys, 'platform', 'win32')
    assert arturia_preset_root('win32', env={'PROGRAMDATA': str(tmp_path / 'empty')}) == moved / 'Presets'


def _fake_version_api(strings: dict[str, str], fixed: tuple[int, int, int, int] | None):
    """`version.dll` for one binary: a translation table, its strings and `VS_FIXEDFILEINFO`."""
    keep = []
    values = {'\\VarFileInfo\\Translation': (ctypes.c_uint16 * 2)(0x0409, 0x04B0)}
    for name, text in strings.items():
        values[f'\\StringFileInfo\\040904b0\\{name}'] = ctypes.create_unicode_buffer(text)
    if fixed:
        a, b, c, d = fixed
        values['\\'] = (ctypes.c_uint32 * 13)(0xFEEF04BD, 0x00010000, a << 16 | b, c << 16 | d)

    def size(path, handle):
        return 16

    def info(path, handle, length, block):
        return 1

    def query(block, key, value, length):
        if key not in values:
            return 0
        keep.append(values[key])
        value._obj.value = ctypes.addressof(values[key])
        length._obj.value = ctypes.sizeof(values[key])
        return 1

    return SimpleNamespace(GetFileVersionInfoSizeW=size, GetFileVersionInfoW=info, VerQueryValueW=query)


@pytest.mark.parametrize(('fixed', 'file_version'), [((4, 0, 4, 6366), '4.0.4.6366'), (None, '4.0.4.6366')])
def test_the_full_file_version_is_read_never_the_truncated_product_version(monkeypatch, fixed, file_version):
    api = _fake_version_api({'CompanyName': 'Arturia', 'ProductVersion': '4.0', 'FileVersion': file_version}, fixed)
    monkeypatch.setattr(sys, 'platform', 'win32')
    monkeypatch.setattr(ctypes, 'WinDLL', lambda name: api, raising=False)
    assert arturia_catalog._read_windows_pe_version_info(Path('Mini V4.vst3')) == ('Arturia', '4.0.4.6366')


def _windows_plugin(folder: Path, name: str, *, bundle: bool = False) -> Path:
    entry = folder / f'{name}.vst3'
    binary = entry / 'Contents/x86_64-win' / entry.name if bundle else entry
    binary.parent.mkdir(parents=True, exist_ok=True)
    binary.write_bytes(b'MZ')
    return entry


def _fake_pe(monkeypatch) -> None:
    def read(binary: Path):
        if binary.stem == 'Broken':
            raise OSError('unreadable')
        return ('Somebody Else' if binary.stem == 'Other' else 'Arturia', '4.0.4.6366')

    monkeypatch.setattr(arturia_catalog, '_read_windows_pe_version_info', read)


def test_windows_plugins_are_flat_dlls_or_bundles_of_arturia(tmp_path, monkeypatch):
    _fake_pe(monkeypatch)
    vst3 = tmp_path / 'VST3'
    flat = _windows_plugin(vst3, 'Mini V4')
    bundle = _windows_plugin(vst3, 'Jun-6 V', bundle=True)
    grouped = _windows_plugin(vst3 / 'Arturia', 'Prophet-5 V')
    _windows_plugin(vst3, 'Other')
    _windows_plugin(vst3, 'Broken')
    found = arturia_vst3_bundles([vst3, tmp_path / 'absent'], platform_name='win32')
    assert {name: item['path'] for name, item in found.items()} == {
        'Jun-6 V': str(bundle), 'Mini V4': str(flat), 'Prophet-5 V': str(grouped),
    }
    assert found['Mini V4']['version'] == '4.0.4.6366'


def test_windows_catalog_reads_forward_slash_paths_in_any_case(tmp_path, monkeypatch):
    _fake_pe(monkeypatch)
    vst3 = tmp_path / 'VST3'
    _windows_plugin(vst3, 'Mini V4')
    root = tmp_path / 'ProgramData/Arturia/Presets'
    root.mkdir(parents=True)
    presets = [root / 'Mini V4/Factory/Factory/Round', root / 'MINI V4/factory/factory/Loud']
    with sqlite3.connect(root / 'db.db3') as db:
        db.executescript(_SCHEMA + "INSERT INTO Instruments VALUES (1,'Mini',1);")
        for key, path in enumerate(presets, 1):
            path.parent.mkdir(parents=True, exist_ok=True)
            path.touch()
            db.execute('INSERT INTO Preset_Id VALUES (?,?,?,?,?,?,?,?,?,?,?)',
                       (key, path.name, path.as_posix(), '1', 0, 0, 0, 1, None, None, None))
    catalog = read_arturia_catalog(preset_root=root, vst3_dirs=[vst3], platform_name='win32')
    assert catalog.warning is None
    assert [(p['name'], p['instrument'], p['origin']) for p in catalog.presets] == [
        ('Loud', 'Mini V4', 'factory'), ('Round', 'Mini V4', 'factory'),
    ]
    assert catalog.instruments[0]['authoring_supported']
