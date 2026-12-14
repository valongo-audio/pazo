"""Offline unit tests for opt-in cross-platform Surge XT Additional Content installer."""

from __future__ import annotations

import stat
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest import mock

from pazo.cli import main as cli_main
from pazo.paths import (
    surge_additional_content_manifest_path,
    surge_user_data_dir,
    surge_user_presets_root,
    surge_user_wavetables_dir,
)
from pazo.setup_env import run_setup
from pazo.surge_content import (
    SURGE_ADDITIONAL_CONTENT_PACKS,
    UnsafeArchiveError,
    detect_7z_extractor,
    inspect_surge_additional_content,
    install_surge_additional_content,
    resolve_pack_selection,
    safe_extract_7z,
    safe_extract_zip,
)


def _make_zip(path: Path, entries: dict[str, bytes]) -> None:
    with zipfile.ZipFile(path, "w") as zf:
        for name, data in entries.items():
            zf.writestr(name, data)


class SurgeAdditionalContentTests(unittest.TestCase):
    def test_catalog_urls_are_direct_https_raw_links(self) -> None:
        self.assertGreaterEqual(len(SURGE_ADDITIONAL_CONTENT_PACKS), 8)
        for pack in SURGE_ADDITIONAL_CONTENT_PACKS:
            self.assertTrue(pack.url.startswith("https://"), f"{pack.id}: {pack.url}")
            self.assertIn("/raw/main/", pack.url, f"{pack.id} must use raw download URL, not /blob/")
            self.assertNotIn("/blob/", pack.url)
            self.assertIn(pack.kind, ("wavetables", "patches"))
            self.assertIn(pack.archive_format, ("zip", "7z"))

    def test_cross_platform_surge_user_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(
                surge_user_data_dir(home, platform_name="darwin"),
                home / "Documents/Surge XT",
            )
            self.assertEqual(
                surge_user_wavetables_dir(home, platform_name="darwin"),
                home / "Documents/Surge XT/Wavetables",
            )
            self.assertEqual(
                surge_user_data_dir(home, platform_name="win32"),
                home / "Documents/Surge XT",
            )
            self.assertEqual(
                surge_user_wavetables_dir(home, platform_name="win32"),
                home / "Documents/Surge XT/Wavetables",
            )
            self.assertEqual(
                surge_user_data_dir(home, platform_name="linux", env={}),
                home / ".local/share/surge-xt",
            )
            self.assertEqual(
                surge_user_wavetables_dir(home, platform_name="linux", env={}),
                home / ".local/share/surge-xt/wavetables",
            )
            custom_xdg = str(home / "custom-xdg")
            self.assertEqual(
                surge_user_data_dir(home, platform_name="linux", env={"XDG_DATA_HOME": custom_xdg}),
                home / "custom-xdg/surge-xt",
            )
            self.assertEqual(
                surge_user_wavetables_dir(home, platform_name="linux", env={"XDG_DATA_HOME": custom_xdg}),
                home / "custom-xdg/surge-xt/wavetables",
            )

    def test_safe_extract_zip_blocks_zip_slip_and_symlinks(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dest = root / "out"

            for bad_name in (
                "../escape.wt",
                "sub/../../escape.wt",
                "/etc/passwd",
                "C:\\evil\\file.wt",
                "..\\windows_escape.wt",
            ):
                bad_zip = root / "bad.zip"
                _make_zip(bad_zip, {bad_name: b"evil"})
                with self.assertRaises(UnsafeArchiveError, msg=f"Failed to reject {bad_name!r}"):
                    safe_extract_zip(bad_zip, dest)
                self.assertFalse((root / "escape.wt").exists())

            # Symlink inside zip must be rejected
            sym_zip = root / "symlink.zip"
            with zipfile.ZipFile(sym_zip, "w") as zf:
                zi = zipfile.ZipInfo("evil_link")
                zi.create_system = 3
                zi.external_attr = (stat.S_IFLNK | 0o777) << 16
                zf.writestr(zi, "/etc/passwd")
            with self.assertRaises(UnsafeArchiveError):
                safe_extract_zip(sym_zip, dest)

            # Clean zip skips __MACOSX and .DS_Store
            good_zip = root / "good.zip"
            _make_zip(
                good_zip,
                {
                    "__MACOSX/._foo.wt": b"junk",
                    "Bank/.DS_Store": b"junk",
                    "Bank/TableA.wt": b"vawtdata",
                },
            )
            count = safe_extract_zip(good_zip, dest)
            self.assertEqual(count, 1)
            self.assertTrue((dest / "Bank/TableA.wt").is_file())
            self.assertFalse((dest / "__MACOSX").exists())

    def test_idempotent_install_force_and_uninstall_across_platforms(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fixtures = root / "fixtures"
            fixtures.mkdir()
            wt_zip = fixtures / "akwf.zip"
            patch_zip = fixtures / "favre.zip"
            _make_zip(wt_zip, {"AKWF/Sine.wt": b"vawt-dummy"})
            _make_zip(patch_zip, {"Favre/Warm.fxp": b"CcnK-dummy"})

            for plat in ("darwin", "linux", "win32"):
                home = root / plat
                home.mkdir()
                calls: list[str] = []

                def fake_download(url: str, dest: Path) -> None:
                    calls.append(url)
                    src = wt_zip if "AKWF-WT-512" in url else patch_zip
                    dest.write_bytes(src.read_bytes())

                # Dry-run writes nothing
                dry = install_surge_additional_content(
                    packs="akwf-wt-512,philippe-favre-2024",
                    home=home,
                    platform_name=plat,
                    env={},
                    dry_run=True,
                    downloader=fake_download,
                )
                self.assertTrue(dry["ok"])
                self.assertEqual(calls, [])
                self.assertFalse(surge_additional_content_manifest_path(home, platform_name=plat, env={}).exists())

                # First install downloads both packs into OS-appropriate Surge XT user folders
                res1 = install_surge_additional_content(
                    packs="akwf-wt-512,philippe-favre-2024",
                    home=home,
                    platform_name=plat,
                    env={},
                    downloader=fake_download,
                )
                self.assertTrue(res1["ok"], res1)
                self.assertEqual(len(calls), 2)

                wt_dir = surge_user_wavetables_dir(home, platform_name=plat, env={}) / "Additional Content/AKWF-WT-512"
                p_dir = surge_user_presets_root(home, platform_name=plat, env={}) / "Additional Content/Philippe Favre Patches 2024"
                self.assertTrue((wt_dir / "AKWF/Sine.wt").is_file())
                self.assertTrue((p_dir / "Favre/Warm.fxp").is_file())

                info = inspect_surge_additional_content(home=home, platform_name=plat, env={})
                self.assertTrue(info["installed"])
                self.assertEqual(sorted(info["installed_packs"]), ["akwf-wt-512", "philippe-favre-2024"])
                self.assertEqual(info["wavetable_files"], 1)
                self.assertEqual(info["patch_files"], 1)

                # Second install is idempotent (0 downloads)
                res2 = install_surge_additional_content(
                    packs="akwf-wt-512,philippe-favre-2024",
                    home=home,
                    platform_name=plat,
                    env={},
                    downloader=fake_download,
                )
                self.assertTrue(res2["ok"])
                self.assertEqual(len(calls), 2)
                self.assertTrue(all(r["status"] == "ok" for r in res2["results"]))

                # Force re-downloads
                res_force = install_surge_additional_content(
                    packs="akwf-wt-512",
                    home=home,
                    platform_name=plat,
                    env={},
                    force=True,
                    downloader=fake_download,
                )
                self.assertTrue(res_force["ok"])
                self.assertEqual(len(calls), 3)

                # Create an unmanaged sibling folder that uninstall must NOT touch
                unmanaged = surge_user_wavetables_dir(home, platform_name=plat, env={}) / "Additional Content/AKWF-64"
                unmanaged.mkdir(parents=True, exist_ok=True)
                (unmanaged / "UserTable.wt").write_bytes(b"user")

                un = install_surge_additional_content(
                    packs="akwf-wt-512,philippe-favre-2024,akwf-64",
                    home=home,
                    platform_name=plat,
                    env={},
                    uninstall=True,
                )
                self.assertTrue(un["ok"])
                self.assertFalse(wt_dir.exists())
                self.assertFalse(p_dir.exists())
                self.assertTrue((unmanaged / "UserTable.wt").is_file())

    def test_missing_7z_extractor_warns_and_continues_with_zip_packs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            home = root / "home"
            home.mkdir()
            wt_zip = root / "akwf.zip"
            _make_zip(wt_zip, {"Sine.wt": b"vawt-dummy"})

            def fake_download(url: str, dest: Path) -> None:
                dest.write_bytes(wt_zip.read_bytes())

            for plat, expected_hint in (
                ("darwin", "brew install sevenzip"),
                ("linux", "apt install 7zip"),
                ("win32", "winget install 7zip.7zip"),
            ):
                p_home = home / plat
                p_home.mkdir()
                res = install_surge_additional_content(
                    packs="akwf-wt-512,psiome-album",
                    home=p_home,
                    platform_name=plat,
                    env={},
                    downloader=fake_download,
                    sevenzip_extractor=None,
                )
                self.assertTrue(res["ok"], f"{plat}: {res}")
                by_id = {r["id"]: r for r in res["results"]}
                self.assertEqual(by_id["akwf-wt-512"]["status"], "installed")
                self.assertEqual(by_id["psiome-album"]["status"], "skipped_no_7z_extractor")
                self.assertIn(expected_hint, by_id["psiome-album"]["hint"])
                self.assertTrue(res["warnings"])

    def test_detect_7z_extractor_priority_and_cli_traversal_guard(self) -> None:
        self.assertEqual(
            detect_7z_extractor(which=lambda b: "/usr/bin/7z" if b == "7z" else None, find_spec=lambda _: None),
            ("7z", "/usr/bin/7z"),
        )
        self.assertEqual(
            detect_7z_extractor(which=lambda b: None, find_spec=lambda n: object() if n == "py7zr" else None),
            ("py7zr", "py7zr"),
        )
        self.assertIsNone(detect_7z_extractor(which=lambda _: None, find_spec=lambda _: None))

        # Mocked 7z listing returning a path-traversal member must be rejected before extraction
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_7z = root / "evil.7z"
            fake_7z.write_bytes(b"7z")
            fake_proc = mock.Mock(returncode=0, stdout="----------\nPath = ../evil.fxp\n", stderr="")
            with mock.patch("pazo.surge_content.subprocess.run", return_value=fake_proc) as run_mock:
                with self.assertRaises(UnsafeArchiveError):
                    safe_extract_7z(fake_7z, root / "dest", extractor=("7z", "/usr/bin/7z"))
                # Must only have called list ('l'), never extract ('x')
                self.assertEqual(run_mock.call_count, 1)

    def test_setup_opt_in_boundary_and_cli_list(self) -> None:
        self.assertGreaterEqual(len(resolve_pack_selection("recommended")), 5)
        self.assertEqual(len(resolve_pack_selection("all")), len(SURGE_ADDITIONAL_CONTENT_PACKS))
        with self.assertRaises(ValueError):
            resolve_pack_selection("nonexistent-pack")

        # Plain run_setup never downloads additional content
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            with mock.patch("pazo.setup_env.install_surge_additional_content") as ac_mock:
                rc = run_setup(home=home, dry_run=True, skip_mcp=True, clients="vscode", platform_name="linux")
                self.assertEqual(rc, 0)
                ac_mock.assert_not_called()

            # Opt-in --surge-extra-content invokes installer in dry-run cleanly
            with mock.patch("pazo.setup_env.install_surge_additional_content", return_value={"ok": True, "results": []}) as ac_mock:
                rc2 = run_setup(
                    home=home,
                    dry_run=True,
                    skip_mcp=True,
                    clients="vscode",
                    surge_extra_content=True,
                    surge_packs="akwf-wt-512",
                    platform_name="linux",
                )
                self.assertEqual(rc2, 0)
                ac_mock.assert_called_once()

        # CLI --list works offline
        self.assertEqual(cli_main(["install-surge-content", "--list"]), 0)


if __name__ == "__main__":
    unittest.main()
