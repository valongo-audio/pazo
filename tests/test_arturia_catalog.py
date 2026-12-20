import plistlib
import sqlite3
from pathlib import Path

from pazo.arturia_catalog import read_arturia_catalog
from pazo.mcp_server import tool_list_catalog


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
        db.executescript('''
        CREATE TABLE Preset_Id(key_id,name,file_path,instrument_version,favorite,rating,hide_in_browser,instrument_key,type_v2,subtype_v2,pack);
        CREATE TABLE Instruments(key_id,name,category_id);
        CREATE TABLE Types_V2(key_id,name);
        CREATE TABLE Subtypes_V2(key_id,name);
        CREATE TABLE Packs(key_id,name,factory);
        CREATE TABLE Characteristics(key_id,name);
        CREATE TABLE Preset_Characteristics(preset_key,characteristic_key);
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
    catalog = read_arturia_catalog(preset_root=root, vst3_dirs=[dirs])
    assert db_path.read_bytes() == before
    assert [i['name'] for i in catalog.instruments] == ['Mini V4', 'Pigments']
    assert [i['authoring_supported'] for i in catalog.instruments] == [True, False]
    assert [p['name'] for p in catalog.presets] == ['Round', 'View']
    assert catalog.presets[0]['characteristics'] == ['Warm']
    monkeypatch.setattr('pazo.mcp_server.read_arturia_catalog', lambda **kwargs: catalog)
    result = tool_list_catalog('arturia_presets', query='warm')
    assert result['counts']['arturia_presets'] == 1
    assert result['installed_counts']['arturia_presets'] == 2
    assert not tool_list_catalog('arturia_presets', trado=True)['ok']


def test_missing_or_invalid_catalog(tmp_path):
    missing = read_arturia_catalog(preset_root=tmp_path, vst3_dirs=[])
    assert not missing.instruments and missing.warning
    (tmp_path / 'db.db3').write_text('invalid')
    broken = read_arturia_catalog(preset_root=tmp_path, vst3_dirs=[])
    assert not broken.presets and 'Cannot read' in broken.warning
