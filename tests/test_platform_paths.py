"""Where Pazo looks for what the Windows and Linux installers lay out.

The platform is passed in, so these run on any system; they check path resolution, not the installers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pazo import paths
from pazo.diagnostics import sanitize_text
from pazo.link import pazo_link_binary, pazo_midi_binary
from pazo.paths import (
    casal_packaged_surge_presets_dir,
    casal_packaged_vital_presets_dir,
    factory_styles_dir,
    valongo_system_dir,
)
from pazo.setup_env import install_casal_surge_presets, install_casal_vital_presets
from pazo.style_library import installed_styles

HELPERS = [(pazo_link_binary, "pazo-link"), (pazo_midi_binary, "pazo-midi")]


@pytest.fixture
def linux_system(tmp_path, monkeypatch) -> Path:
    root = tmp_path / "usr-local-share"
    monkeypatch.setattr(paths, "_LINUX_SYSTEM_ROOT", root)
    return root


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x")
    return path


def test_system_folder_per_platform():
    assert valongo_system_dir(platform_name="darwin", env={}) == Path("/Library/Application Support/Valongo Audio")
    assert valongo_system_dir(platform_name="win32", env={"PROGRAMDATA": "D:/Data"}) == Path("D:/Data/Valongo Audio")
    assert valongo_system_dir(platform_name="win32", env={}) == Path("C:/ProgramData/Valongo Audio")
    assert valongo_system_dir(platform_name="linux", env={}) == Path("/usr/local/share/valongo-audio")


def test_factory_data_on_windows_is_in_program_data():
    env = {"PROGRAMDATA": "C:/ProgramData"}
    root = Path("C:/ProgramData/Valongo Audio")
    assert factory_styles_dir("trado", platform_name="win32", env=env) == root / "Trado/Styles"
    assert factory_styles_dir("casal", platform_name="win32", env=env) == root / "Casal/Styles"
    assert casal_packaged_vital_presets_dir(platform_name="win32", env=env) == root / "Casal/Presets/Vital"
    assert casal_packaged_surge_presets_dir(platform_name="win32", env=env) == root / "Casal/Presets/Surge XT"


def test_factory_data_on_linux_stays_apart_from_the_users_files(tmp_path, linux_system):
    home = tmp_path / "home"
    factory = home / ".local/share/Valongo Audio/Factory"
    styles = factory_styles_dir("trado", home=home, platform_name="linux", env={})
    assert styles == factory / "Trado/Styles"
    assert not styles.is_relative_to(paths.trado_styles_dir(home, platform_name="linux", env={}))
    assert casal_packaged_vital_presets_dir(home=home, platform_name="linux", env={}) == factory / "Casal/Presets/Vital"
    assert casal_packaged_surge_presets_dir(home=home, platform_name="linux", env={}) == factory / "Casal/Presets/Surge XT"


def test_factory_data_on_linux_honours_xdg_and_falls_back_to_the_system(tmp_path, linux_system):
    env = {"XDG_DATA_HOME": str(tmp_path / "xdg")}
    kw = {"home": tmp_path, "platform_name": "linux", "env": env}
    user = tmp_path / "xdg/Valongo Audio/Factory/Casal/Styles"
    system = linux_system / "Casal/Styles"
    system.mkdir(parents=True)
    assert factory_styles_dir("casal", **kw) == system
    user.mkdir(parents=True)
    assert factory_styles_dir("casal", **kw) == user


def test_overrides_win_on_every_platform(tmp_path):
    env = {
        "PAZO_FACTORY_DIR": str(tmp_path / "factory"),
        "PAZO_CASAL_PRESETS_DIR": str(tmp_path / "vital"),
        "PAZO_CASAL_SURGE_PRESETS_DIR": str(tmp_path / "surge"),
    }
    for platform_name in ("darwin", "win32", "linux"):
        kw = {"platform_name": platform_name, "env": env}
        assert factory_styles_dir("trado", **kw) == tmp_path / "factory/Trado/Styles"
        assert casal_packaged_vital_presets_dir(**kw) == tmp_path / "vital"
        assert casal_packaged_surge_presets_dir(**kw) == tmp_path / "surge"


def test_installed_styles_lists_the_linux_factory_styles_once(tmp_path, linux_system, monkeypatch):
    monkeypatch.setattr(paths.sys, "platform", "linux")
    monkeypatch.delenv("XDG_DATA_HOME", raising=False)
    monkeypatch.delenv("PAZO_FACTORY_DIR", raising=False)
    data = tmp_path / ".local/share/Valongo Audio"
    (data / "Trado/Styles").mkdir(parents=True)
    (data / "Factory/Trado/Styles").mkdir(parents=True)
    (data / "Trado/Styles/mine.json").write_text('{"id": "mine"}', encoding="utf-8")
    (data / "Factory/Trado/Styles/theirs.json").write_text('{"id": "theirs"}', encoding="utf-8")
    styles, _ = installed_styles("trado", tmp_path)
    assert [(style.id, style.origin) for style in styles] == [("mine", "user"), ("theirs", "factory")]


@pytest.mark.parametrize("resolve, name", HELPERS)
def test_helpers_on_windows(tmp_path, resolve, name):
    env = {"APPDATA": str(tmp_path / "roaming"), "PROGRAMDATA": str(tmp_path / "program-data")}
    user = tmp_path / "roaming/Valongo Audio/bin" / f"{name}.exe"
    system = tmp_path / "program-data/Valongo Audio/bin" / f"{name}.exe"
    assert resolve(home=tmp_path, platform_name="win32", env=env) == user
    _touch(system)
    assert resolve(home=tmp_path, platform_name="win32", env=env) == system
    _touch(user)
    assert resolve(home=tmp_path, platform_name="win32", env=env) == user


@pytest.mark.parametrize("resolve, name", HELPERS)
def test_helpers_on_linux(tmp_path, linux_system, resolve, name):
    user = tmp_path / ".local/share/Valongo Audio/bin" / name
    system = linux_system / "bin" / name
    assert resolve(home=tmp_path, platform_name="linux", env={}) == user
    _touch(system)
    assert resolve(home=tmp_path, platform_name="linux", env={}) == system
    _touch(user)
    assert resolve(home=tmp_path, platform_name="linux", env={}) == user


def test_setup_installs_casal_presets_from_program_data(tmp_path):
    env = {"PROGRAMDATA": str(tmp_path / "program-data"), "APPDATA": str(tmp_path / "roaming")}
    root = tmp_path / "program-data/Valongo Audio/Casal/Presets"
    _touch(root / "Vital/Keys.vital")
    _touch(root / "Surge XT/Keys.fxp")
    home = tmp_path / "home"
    vital = install_casal_vital_presets(home=home, platform_name="win32", env=env)
    surge = install_casal_surge_presets(home=home, platform_name="win32", env=env)
    assert (vital / "Keys.vital").is_file()
    assert (surge / "Keys.fxp").is_file()


@pytest.mark.parametrize("text", [
    r"C:\Users\Iria\AppData\Roaming\Valongo Audio",
    "C:/Users/Iria/AppData/Roaming/Valongo Audio",
    r"c:\users\iria\AppData",
    r'"path": "C:\\Users\\Iria\\AppData"',
    r"C:\Users\Iria Pérez\Music\Pazo",
])
def test_diagnostics_redacts_windows_user_names(text):
    clean = sanitize_text(text, home=Path("/home/someone-else"))
    assert "iria" not in clean.lower() and "Pérez" not in clean
    assert "~" in clean
