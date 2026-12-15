"""Tests for `pazo diagnostics` zero-telemetry local support bundle."""

from __future__ import annotations

import json
import os
import stat
import sys
import zipfile
from pathlib import Path

from pazo import __version__
from pazo.cli import main
from pazo.diagnostics import MAX_LOG_FILE_BYTES, build_diagnostics_bundle, sanitize_obj, sanitize_text
from pazo.paths import pazo_logs_dir, valongo_bin_dir, trado_logs_dir, trado_songs_dir


def _make_executable_script(path: Path, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body, encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)


def test_sanitize_text_replaces_home_and_redacts_secrets(tmp_path: Path) -> None:
    fake_home = tmp_path / "secretuser"
    raw = (
        f"path={fake_home}/Library/Application Support/Valongo Audio/Trado/Logs/trado.log "
        f'bare="{fake_home}" '
        "OPENAI_API_KEY=sk-proj-1234567890abcdefghijklmnop "
        "Authorization: Bearer super_secret_token_value_123456 "
        "MY_SECRET_KEY=verysecretvalue"
    )
    cleaned = sanitize_text(raw, home=fake_home)
    assert str(fake_home) not in cleaned
    assert "~/Library/Application Support/Valongo Audio/Trado/Logs/trado.log" in cleaned
    assert 'bare="~"' in cleaned
    assert "sk-proj-1234567890abcdefghijklmnop" not in cleaned
    assert "super_secret_token_value_123456" not in cleaned
    assert "verysecretvalue" not in cleaned

    # Must not corrupt sibling username sharing the same prefix.
    sibling_raw = f"sibling={fake_home}2/keep.txt"
    assert sanitize_text(sibling_raw, home=fake_home) == sibling_raw
    quoted = (
        f'owner={fake_home.name} file=/Users/other_mac_user/song.tradosong '
        '{"api_key": "short key with spaces", "PATH": "/custom/private/path"}\n'
        'MY_SECRET_KEY=unquoted secret with spaces\n'
    )
    cleaned = sanitize_text(quoted, home=fake_home)
    for private in (fake_home.name, "other_mac_user", "short key with spaces", "PATH", "/custom/private/path",
                    "MY_SECRET_KEY", "unquoted secret with spaces"):
        assert private not in cleaned


def test_diagnostics_bundle_includes_logs_versions_doctor_and_excludes_secrets_and_songs(
    tmp_path: Path, monkeypatch
) -> None:
    fake_home = tmp_path / "alice_private_user"
    fake_home.mkdir()

    # Create fake Trado logs (active + rotated) and a Pazo log containing raw $HOME and secret patterns.
    t_logs = trado_logs_dir(fake_home, platform_name="darwin")
    t_logs.mkdir(parents=True)
    (t_logs / "trado.log").write_text(
        f"2026-12-13T14:00:00Z INFO startup path={fake_home}/Library/Application Support/Valongo Audio/Trado\n"
        "2026-12-13T14:01:00Z WARN state.load rejected reason=\"malformed XML\"\n",
        encoding="utf-8",
    )
    (t_logs / "trado.log.1").write_text(
        f"2026-12-12T10:00:00Z WARN kit.load dir={fake_home}/Library/Application Support/Valongo Audio/Trado/Kits\n",
        encoding="utf-8",
    )
    # Unrelated file inside Logs dir and user .tradosong project must NEVER be included.
    (t_logs / "unreleased_track.tradosong").write_text('{"type":"song","name":"TopSecretHit"}', encoding="utf-8")
    (t_logs / "trado.log.backup.tradosong").write_text('{"type":"song","name":"TopSecretHit"}', encoding="utf-8")
    songs_dir = trado_songs_dir(fake_home, platform_name="darwin")
    songs_dir.mkdir(parents=True)
    (songs_dir / "my_song.tradosong").write_text('{"type":"song","name":"PrivateSong"}', encoding="utf-8")

    p_logs = pazo_logs_dir(fake_home, platform_name="darwin")
    p_logs.mkdir(parents=True)
    (p_logs / "pazo.log").write_text(
        f"2026-12-13T14:02:00Z INFO run home={fake_home} OPENAI_API_KEY=sk-live-abcdefghijklmnopqrstuvwxyz1234\n",
        encoding="utf-8",
    )

    # Create fake pazo-midi and pazo-link helpers in fake_home's Valongo Audio/bin.
    bin_dir = valongo_bin_dir(fake_home, platform_name="darwin")
    _make_executable_script(
        bin_dir / "pazo-midi",
        f"#!{sys.executable}\nimport json\nprint(json.dumps({{'name': 'pazo-midi', 'contract': 1, 'version': '1.0.0-test'}}))\n",
    )
    _make_executable_script(
        bin_dir / "pazo-link",
        f"""#!{sys.executable}
import json
print(json.dumps({{"name": "pazo-link", "contract": 1, "version": "another-revision"}}))
""",
    )

    # Inject a sentinel secret into process env to verify env vars are never dumped.
    monkeypatch.setenv("PAZO_TEST_SENTINEL_SECRET", "ULTRA_SECRET_ENV_VALUE_987654321")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "sk-ant-secret-key-should-never-appear-anywhere")

    out_zip = tmp_path / "out" / "bundle.zip"
    env = {"HOME": str(fake_home)}
    result = build_diagnostics_bundle(
        out_path=out_zip,
        profile="trado",
        home=fake_home,
        platform_name="darwin",
        env=env,
    )

    assert result.out_path == out_zip.resolve()
    assert out_zip.is_file()

    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
        assert names == {"versions.json", "doctor.json", "logs/trado.log", "logs/trado.log.1", "logs/pazo.log"}

        # Never include .tradosong projects, raw home username, or env secrets anywhere in the archive.
        for name in names:
            content = zf.read(name).decode("utf-8")
            assert "alice_private_user" not in content, f"Raw username leaked in {name}"
            assert str(fake_home) not in content, f"Raw $HOME leaked in {name}"
            assert "ULTRA_SECRET_ENV_VALUE_987654321" not in content, f"Env var leaked in {name}"
            assert "sk-ant-secret-key-should-never-appear-anywhere" not in content, f"API key leaked in {name}"
            assert "sk-live-abcdefghijklmnopqrstuvwxyz1234" not in content, f"Log API key leaked in {name}"
            assert "TopSecretHit" not in content, f"User song leaked in {name}"
            assert "PrivateSong" not in content, f"User song leaked in {name}"

        versions = json.loads(zf.read("versions.json").decode("utf-8"))
        assert versions["profile"] == "trado"
        assert versions["pazo_version"] == __version__
        assert versions["python"]["version"]
        assert versions["os"]["system"]
        assert versions["os"]["machine"]
        assert versions["helpers"]["pazo_midi"]["version"] == "1.0.0-test"
        assert versions["helpers"]["pazo_midi"]["contract"] == 1
        assert versions["helpers"]["pazo_midi"]["path"].startswith("~/")
        assert versions["helpers"]["pazo_link"]["installed"] is True
        assert versions["helpers"]["pazo_link"]["executable"] is True
        assert versions["helpers"]["pazo_link"]["version"] == "another-revision"
        assert versions["helpers"]["pazo_link"]["path"].startswith("~/")
        assert versions["helpers"]["pazo_link"]["contract"] == 1
        assert versions["helpers"]["version_skew"] is True  # "1.0.0-test" vs "another-revision"

        doctor = json.loads(zf.read("doctor.json").decode("utf-8"))
        assert doctor["profile"] == "trado"
        assert doctor["version"] == __version__
        for prereq in doctor["prerequisites"]:
            assert "alice_private_user" not in prereq["path"]

        trado_log = zf.read("logs/trado.log").decode("utf-8")
        assert "~/Library/Application Support/Valongo Audio/Trado" in trado_log
        pazo_log = zf.read("logs/pazo.log").decode("utf-8")
        assert "home=~" in pazo_log
        assert "[REDACTED" in pazo_log


def test_diagnostics_bundle_clean_when_logs_absent(tmp_path: Path) -> None:
    fake_home = tmp_path / "clean_user_no_logs"
    fake_home.mkdir()
    out_zip = tmp_path / "absent.zip"

    result = build_diagnostics_bundle(
        out_path=out_zip,
        profile="trado",
        home=fake_home,
        platform_name="darwin",
        env={"HOME": str(fake_home)},
    )

    assert out_zip.is_file()
    assert result.included_logs == []
    assert "logs/trado.log*" in result.absent_logs
    assert "logs/pazo.log" in result.absent_logs

    with zipfile.ZipFile(out_zip, "r") as zf:
        names = set(zf.namelist())
        assert names == {"versions.json", "doctor.json"}
        for name in names:
            content = zf.read(name).decode("utf-8")
            assert "clean_user_no_logs" not in content


def test_diagnostics_bundle_omits_incomplete_line_at_log_tail_boundary(tmp_path: Path) -> None:
    logs = pazo_logs_dir(tmp_path, platform_name="darwin")
    logs.mkdir(parents=True)
    (logs / "pazo.log").write_bytes(
        b"API_KEY=" + b"x" * MAX_LOG_FILE_BYTES + b"private_suffix\nINFO safe next line\n"
    )
    result = build_diagnostics_bundle(
        out_path=tmp_path / "bundle.zip", profile="trado", home=tmp_path, platform_name="darwin"
    )
    with zipfile.ZipFile(result.out_path) as zf:
        log = zf.read("logs/pazo.log").decode("utf-8")
    assert log.startswith("[truncated to last ")
    assert "private_suffix" not in log
    assert log.endswith("INFO safe next line\n")


def test_cli_diagnostics_both_profile_positions_and_full_profile(tmp_path: Path, monkeypatch, capsys) -> None:
    fake_home = tmp_path / "cli_user_home"
    fake_home.mkdir()
    monkeypatch.setenv("HOME", str(fake_home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: fake_home))

    out1 = tmp_path / "diag1.zip"
    rc1 = main(["diagnostics", "--profile", "trado", "--out", str(out1)])
    assert rc1 == 0
    assert out1.is_file()
    stdout1 = capsys.readouterr().out
    assert str(out1.resolve()) in stdout1
    assert "doctor.json" in stdout1
    assert "versions.json" in stdout1
    assert "Zero telemetry" in stdout1

    assert main(["--profile", "trado", "doctor"]) in (0, 1)
    report = json.loads(capsys.readouterr().out)
    with zipfile.ZipFile(out1) as zf:
        assert json.loads(zf.read("doctor.json")) == sanitize_obj(report, home=fake_home)

    out2 = tmp_path / "diag2.zip"
    rc2 = main(["--profile", "trado", "diagnostics", "--out", str(out2)])
    assert rc2 == 0
    assert out2.is_file()
    capsys.readouterr()

    out3 = tmp_path / "diag3.zip"
    rc3 = main(["diagnostics", "--profile", "full", "--out", str(out3)])
    assert rc3 == 0
    assert out3.is_file()
    with zipfile.ZipFile(out3, "r") as zf:
        versions = json.loads(zf.read("versions.json").decode("utf-8"))
        doctor = json.loads(zf.read("doctor.json").decode("utf-8"))
        assert versions["profile"] == "full"
        assert "prerequisites" in doctor
        assert "cli_user_home" not in zf.read("doctor.json").decode("utf-8")

    capsys.readouterr()
    assert main(["--profile", "full", "doctor"]) in (0, 1)
    assert f"pazo {__version__} — environment check" in capsys.readouterr().out


def test_full_diagnostics_bundle_has_no_reza(tmp_path: Path) -> None:
    result = build_diagnostics_bundle(
        out_path=tmp_path / "bundle.zip", profile="full", home=tmp_path, platform_name="darwin", env={}
    )
    assert result.profile == "full"
    with zipfile.ZipFile(result.out_path) as zf:
        assert "reza" not in zf.read("doctor.json").decode("utf-8").lower()
