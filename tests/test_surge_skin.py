"""Tests for Pazo.surge-skin XML validity, asset integrity, and cross-platform install."""

from __future__ import annotations

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from pazo.doctor import run_doctor
from pazo.paths import surge_pazo_skin_dir, surge_user_skins_dir
from pazo.setup_env import bundled_surge_skin_dir, install_surge_skin


class PazoSurgeSkinTests(unittest.TestCase):
    def test_skin_xml_and_all_referenced_resources_exist(self) -> None:
        skin_dir = bundled_surge_skin_dir()
        skin_xml = skin_dir / "skin.xml"
        self.assertTrue(skin_xml.is_file(), f"Missing {skin_xml}")

        root = ET.fromstring(skin_xml.read_text(encoding="utf-8"))
        self.assertEqual(root.tag, "surge-skin")
        self.assertEqual(root.attrib.get("version"), "2")
        self.assertEqual(root.attrib.get("name"), "Pazo")
        self.assertEqual(root.attrib.get("author"), "Valongo Audio")

        globals_el = root.find("globals")
        classes_el = root.find("component-classes")
        controls_el = root.find("controls")
        self.assertIsNotNone(globals_el)
        self.assertIsNotNone(classes_el)
        self.assertIsNotNone(controls_el)

        # Window size must be valid positive integers
        ws = globals_el.find("window-size")
        self.assertIsNotNone(ws)
        self.assertGreater(int(ws.attrib["x"]), 900)
        self.assertGreater(int(ws.attrib["y"]), 560)

        # Default image directory exists
        default_img = globals_el.find("defaultimage")
        self.assertIsNotNone(default_img)
        default_img_dir = skin_dir / default_img.attrib["directory"]
        self.assertTrue(default_img_dir.is_dir(), f"Missing defaultimage dir {default_img_dir}")

        # Every <image resource="..."> resolves to a real file
        image_ids: set[str] = set()
        for img_el in globals_el.findall("image"):
            img_id = img_el.attrib["id"]
            res = img_el.attrib["resource"]
            res_path = skin_dir / res
            self.assertTrue(res_path.is_file(), f"Missing image resource {res} for id={img_id}")
            image_ids.add(img_id)

        # Background image ID is declared
        bg_el = globals_el.find("background")
        self.assertIsNotNone(bg_el)
        self.assertIn(bg_el.attrib["image"], image_ids)

        # Bundled OFL fonts exist for every referenced family + OFL license file
        fonts_dir = skin_dir / "fonts"
        self.assertTrue((fonts_dir / "OFL.txt").is_file(), "Missing fonts/OFL.txt license")
        available_fonts = {p.stem for p in fonts_dir.glob("*.ttf")}
        self.assertTrue(available_fonts, "No .ttf fonts bundled in fonts/")

        default_font = globals_el.find("default-font")
        self.assertIsNotNone(default_font)
        self.assertIn(default_font.attrib["family"], available_fonts)

        for font_el in globals_el.findall("font"):
            self.assertIn(font_el.attrib["family"], available_fonts)

        # Validate component classes reference existing image IDs and fonts
        class_names: set[str] = set()
        for cls_el in classes_el.findall("class"):
            class_names.add(cls_el.attrib["name"])
            for attr in ("handle_image", "handle_hover_image", "handle_temposync_image", "image", "hover_image"):
                if attr in cls_el.attrib:
                    self.assertIn(cls_el.attrib[attr], image_ids, f"Unknown image ID {cls_el.attrib[attr]}")
            if "font_family" in cls_el.attrib:
                self.assertIn(cls_el.attrib["font_family"], available_fonts)

        # Validate controls: zero hidden controls (class="none"), valid image/class refs
        controls = controls_el.findall("control")
        self.assertGreater(len(controls), 80)
        for ctrl in controls:
            cls = ctrl.attrib.get("class")
            self.assertNotEqual((cls or "").lower(), "none", f"Hidden control not allowed: {ctrl.attrib}")
            if cls is not None:
                self.assertIn(cls, class_names, f"Undefined class {cls} on {ctrl.attrib.get('ui_identifier')}")
            for attr in ("image", "hover_image", "handle_image", "handle_hover_image"):
                if attr in ctrl.attrib:
                    self.assertIn(ctrl.attrib[attr], image_ids, f"Unknown image ID {ctrl.attrib[attr]}")

    def test_all_svgs_are_valid_xml_path_only_and_brand_clean(self) -> None:
        skin_dir = bundled_surge_skin_dir()
        svg_dir = skin_dir / "SVG"
        svg_files = sorted(svg_dir.glob("*.svg"))
        self.assertGreaterEqual(len(svg_files), 40)

        # Ensure LFO shape grid, browser icons, and MSEG controls never fall back to Classic light assets
        for required_bmp in (
            "bmp00166.svg",
            "bmp00186.svg",
            "bmp00187.svg",
            "bmp00301.svg",
            "bmp00302.svg",
            "bmp00303.svg",
            "bmp00304.svg",
            "bmp00305.svg",
            "bmp00306.svg",
            "bmp00307.svg",
        ):
            self.assertTrue((svg_dir / required_bmp).is_file(), f"Missing dark override {required_bmp}")

        forbidden_terms = ("pigments", "arturia", "serum", "xfer", "phase plant", "kilohearts")
        skin_xml_lower = (skin_dir / "skin.xml").read_text(encoding="utf-8").lower()
        for term in forbidden_terms:
            self.assertNotIn(term, skin_xml_lower)

        for svg in svg_files:
            raw = svg.read_text(encoding="utf-8")
            root = ET.fromstring(raw.encode("utf-8"))
            self.assertTrue(root.tag.endswith("svg"), f"Bad root tag in {svg.name}")
            # Surge XT's NanoSVG renderer does not reliably render <text>; require baked paths
            self.assertNotIn("<text", raw, f"Unbaked <text> found in {svg.name}")
            low = raw.lower()
            for term in forbidden_terms:
                self.assertNotIn(term, low, f"Forbidden term {term!r} in {svg.name}")

    def test_cross_platform_skin_paths(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            self.assertEqual(
                surge_user_skins_dir(home, platform_name="darwin"),
                home / "Documents/Surge XT/Skins",
            )
            self.assertEqual(
                surge_user_skins_dir(home, platform_name="win32"),
                home / "Documents/Surge XT/Skins",
            )
            self.assertEqual(
                surge_user_skins_dir(home, platform_name="linux", env={"XDG_DATA_HOME": str(home / "xdg")}),
                home / "xdg/surge-xt/skins",
            )
            self.assertEqual(
                surge_pazo_skin_dir(home, platform_name="darwin"),
                home / "Documents/Surge XT/Skins/Pazo.surge-skin",
            )

    def test_install_idempotency_uninstall_and_doctor_reporting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            home = Path(tmp)
            for plat in ("darwin", "win32", "linux"):
                sub_home = home / plat
                sub_home.mkdir()

                # Before install: doctor reports surge_pazo_skin missing
                before = run_doctor(home=sub_home, platform_name=plat, env={})
                prereqs_before = {p["id"]: p for p in before["prerequisites"]}
                self.assertEqual(prereqs_before["surge_pazo_skin"]["status"], "missing")
                self.assertFalse(before["surge_skin"]["installed"])

                # Dry-run writes nothing
                dst = install_surge_skin(home=sub_home, platform_name=plat, env={}, dry_run=True)
                self.assertFalse(dst.exists())

                # Real install copies full bundle
                dst = install_surge_skin(home=sub_home, platform_name=plat, env={})
                self.assertTrue((dst / "skin.xml").is_file())
                self.assertTrue((dst / "SVG/bg_pazo_modular.svg").is_file())
                self.assertTrue((dst / "fonts/Inter-Regular.ttf").is_file())
                self.assertTrue((dst / "fonts/OFL.txt").is_file())

                # Doctor now reports OK
                after = run_doctor(home=sub_home, platform_name=plat, env={})
                prereqs_after = {p["id"]: p for p in after["prerequisites"]}
                self.assertEqual(prereqs_after["surge_pazo_skin"]["status"], "ok")
                self.assertTrue(after["surge_skin"]["installed"])

                # Second install is idempotent
                dst2 = install_surge_skin(home=sub_home, platform_name=plat, env={})
                self.assertEqual(dst, dst2)

                # Uninstall removes Pazo-managed skin cleanly
                install_surge_skin(home=sub_home, platform_name=plat, env={}, uninstall=True)
                self.assertFalse(dst.exists())

            # Safety: uninstall must not remove an unrelated user skin at Pazo.surge-skin
            foreign_home = home / "foreign"
            foreign_dst = surge_pazo_skin_dir(foreign_home, platform_name="darwin")
            foreign_dst.mkdir(parents=True)
            (foreign_dst / "skin.xml").write_text('<surge-skin name="Custom" author="someone-else" version="2"/>', encoding="utf-8")
            install_surge_skin(home=foreign_home, platform_name="darwin", uninstall=True)
            self.assertTrue((foreign_dst / "skin.xml").is_file())


if __name__ == "__main__":
    unittest.main()
