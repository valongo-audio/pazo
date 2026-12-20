"""Parity, common-structure, and MCP tool-reference tests across all Pazo skills."""

from __future__ import annotations

import ast
import re
import unittest
from pathlib import Path

from pazo.builders.reza_state import validate_reza_voice_xml, validate_reza_xml
from pazo.builders.vital_state import ROLE_CONTRACT
from pazo.mcp_server import tool_format_guide

REPO_ROOT = Path(__file__).resolve().parents[1]
SKILLS_ROOT = REPO_ROOT / "skills"
VITAL_SKILL = SKILLS_ROOT / "vital-preset/SKILL.md"
SURGE_SKILL = SKILLS_ROOT / "surge-preset/SKILL.md"
DOMAIN_SKILLS = ("trado", "casal", "reza", "vital-preset", "surge-preset", "arturia-preset", "mix")
LIVE_EDIT_SKILLS = ("trado", "casal", "reza")
ALL_SKILLS = ("pazo", *DOMAIN_SKILLS)
COMMON_HEADINGS = ("Prerequisites", "Brief & Questions", "Output Destination", "Validation")
QUICK_MODE_SKILLS = ("vital-preset", "surge-preset", "reza")
QUICK_MODE_SUBSECTIONS = (
    "When",
    "What It Skips",
    "What It Keeps",
    "Safe Levels",
    "Cost",
    "Destination",
    "Closing Line",
)
SYNTH_ROLES = ("bass", "chords", "arpeggio", "melody", "pad")
REZA_NOTE_MAP = (36, 38, 39, 42, 46, 45, 37, 49, 35, 40, 48, 63, 56, 51, 70, 47)
MCP_SERVER_PY = REPO_ROOT / "src/pazo/mcp_server.py"

# Size limits documented in docs/SPEC.md §12.2.
SKILL_MAX_BYTES = {
    "pazo": 8_500,
    "vital-preset": 10_000,
    "surge-preset": 10_000,
    "arturia-preset": 6_000,
    "reza": 8_000,
    "casal": 7_500,
    "trado": 6_000,
    "mix": 5_500,
}
DESCRIPTION_MAX_CHARS = 350

# Pattern matching snake_case tool names like `create_vital_preset(...)` or `validate_audio`
_TOOL_TOKEN_RE = re.compile(
    r"`((?:create|edit|describe|list|select|validate|compare|build|init|read|apply|revert|write|format)_[a-z0-9_]+|doctor)(?:\([^`]*\))?`"
)
_NON_TOOL_FIELD_TOKENS = frozenset({"edit_id", "edit_rev", "format_compatibility"})

_FORBIDDEN_SUBSTRINGS = (
    "vital-mcp",
    "casal-trado",
    "drum-synth",
    "vital-init.vital",
    "vital_check.py",
    "sound_match.py",
    "make vital-presets",
    "validate_vital_audio",
    "validate_surge_audio",
)


def _extract_section_headings(markdown: str) -> list[tuple[int, str]]:
    """Return ordered list of `(level, heading_text)` for all `##`..`######` headings."""
    headings: list[tuple[int, str]] = []
    in_code_block = False
    for line in markdown.splitlines():
        stripped = line.strip()
        if stripped.startswith("```"):
            in_code_block = not in_code_block
            continue
        if in_code_block:
            continue
        m = re.match(r"^(#{2,6})\s+(.+?)\s*$", line)
        if m:
            headings.append((len(m.group(1)), m.group(2)))
    return headings


def _extract_registered_mcp_tools(mcp_server_path: Path) -> set[str]:
    """Parse src/pazo/mcp_server.py via AST to list all `@mcp.tool()` function names."""
    tree = ast.parse(mcp_server_path.read_text(encoding="utf-8"))
    registered: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.FunctionDef) and node.name == "create_mcp_server":
            for stmt in node.body:
                if not isinstance(stmt, ast.FunctionDef):
                    continue
                for dec in stmt.decorator_list:
                    if (
                        isinstance(dec, ast.Call)
                        and isinstance(dec.func, ast.Attribute)
                        and dec.func.attr == "tool"
                    ):
                        registered.add(stmt.name)
    return registered


def _extract_tool_functions(mcp_server_path: Path) -> set[str]:
    """Parse src/pazo/mcp_server.py via AST to list all `tool_*` helper function names."""
    tree = ast.parse(mcp_server_path.read_text(encoding="utf-8"))
    return {
        node.name[len("tool_") :]
        for node in tree.body
        if isinstance(node, ast.FunctionDef) and node.name.startswith("tool_")
    }


def _quick_mode(skill_name: str) -> str:
    """Return the full Quick Mode text of a skill (`references/QUICK-MODE.md`)."""
    return (SKILLS_ROOT / skill_name / "references/QUICK-MODE.md").read_text(encoding="utf-8")


def _quick_mode_stub(skill_name: str) -> str:
    """Return the short `## Quick Mode` section of a skill's `SKILL.md` (it is the last section)."""
    text = (SKILLS_ROOT / skill_name / "SKILL.md").read_text(encoding="utf-8")
    return text[text.index("\n## Quick Mode\n") :]


def _table_rows(section: str) -> list[list[str]]:
    """Data rows of the Safe Levels table, as lists of cells without backticks."""
    levels = section.split("## Safe Levels", 1)[1].split("\n## ", 1)[0]
    lines = [line for line in levels.splitlines() if line.startswith("|")]
    return [[cell.strip().strip("`") for cell in line.strip("|").split("|")] for line in lines[2:]]


class QuickModeTests(unittest.TestCase):
    def test_quick_mode_has_identical_subsections_in_all_three_skills(self) -> None:
        for skill_name in QUICK_MODE_SKILLS:
            section = _quick_mode(skill_name)
            expected = [(2, name) for name in QUICK_MODE_SUBSECTIONS]
            self.assertEqual(_extract_section_headings(section), expected, skill_name)
            for phrase in ("mode=quick", "Never** inside a `pazo` skill session", "audio was not checked"):
                self.assertIn(phrase, section, f"{skill_name} Quick Mode lacks {phrase!r}")
            self.assertLessEqual(len(_table_rows(section)), 8, skill_name)

    def test_skill_md_keeps_a_short_quick_mode_pointer(self) -> None:
        for skill_name in QUICK_MODE_SKILLS:
            stub = _quick_mode_stub(skill_name)
            self.assertEqual(_extract_section_headings(stub), [(2, "Quick Mode")], skill_name)
            for phrase in ("mode=quick", "never inside a `pazo` skill session", "references/QUICK-MODE.md"):
                self.assertIn(phrase, stub, f"{skill_name} Quick Mode stub lacks {phrase!r}")
            self.assertLess(len(stub), 900, skill_name)

    def test_synth_safe_level_tables_cover_every_role(self) -> None:
        for skill_name in ("vital-preset", "surge-preset"):
            rows = _table_rows(_quick_mode(skill_name))
            self.assertEqual([row[0] for row in rows], list(SYNTH_ROLES), skill_name)
            for role, volume, unison, resonance, drive in rows:
                self.assertLess(float(volume), 0.0, f"{skill_name} {role} volume")
                self.assertLessEqual(int(unison), ROLE_CONTRACT[role]["unison_sum"], f"{skill_name} {role} unison")
                self.assertTrue(resonance.endswith("%") and drive.endswith("dB"), f"{skill_name} {role}")

    def test_pazo_routes_single_assets_without_the_intake_interview(self) -> None:
        text = (SKILLS_ROOT / "pazo/SKILL.md").read_text(encoding="utf-8")
        line = next(line for line in text.splitlines() if line.startswith("**Single asset, not a song:**"))
        for phrase in ("vital-preset", "surge-preset", "reza", "Quick Mode only if", "never used"):
            self.assertIn(phrase, line)

    def test_reza_quick_templates_pass_the_schema(self) -> None:
        section = _quick_mode("reza")
        kit_block, voice_block = re.findall(r"```xml\n(.*?)```", section, flags=re.DOTALL)
        master, voice = kit_block.strip().splitlines()
        voices = [
            voice.replace('index="0"', f'index="{i}"')
            .replace('midiNote="36"', f'midiNote="{note}"')
            .replace('chokeGroup="0"', f'chokeGroup="{1 if i in (3, 4) else 0}"')
            for i, note in enumerate(REZA_NOTE_MAP)
        ]
        kit = "\n".join(
            ['<REZA version="1">', '<GLOBAL midiChannel="0" kitName="Quick" ccvoice="0"/>', master, *voices, "</REZA>"]
        )
        self.assertEqual(validate_reza_xml(kit), [])
        self.assertEqual(validate_reza_voice_xml(voice_block), [])


class SkillsParityTests(unittest.TestCase):
    def test_exact_skill_directory_set_has_no_master_skill(self) -> None:
        actual = sorted(p.name for p in SKILLS_ROOT.iterdir() if p.is_dir() and (p / "SKILL.md").is_file())
        self.assertEqual(actual, sorted(ALL_SKILLS))
        self.assertFalse((SKILLS_ROOT / "master").exists())

    def test_skill_md_files_stay_within_size_caps(self) -> None:
        self.assertEqual(sorted(SKILL_MAX_BYTES), sorted(ALL_SKILLS))
        for skill_name, cap in SKILL_MAX_BYTES.items():
            data = (SKILLS_ROOT / skill_name / "SKILL.md").read_bytes()
            self.assertLessEqual(len(data), cap, f"{skill_name}/SKILL.md is {len(data)} bytes (cap {cap})")
            frontmatter = data.decode("utf-8").split("---\n", 2)[1]
            match = re.search(r"^description:\s*(.+?)\s*$", frontmatter, flags=re.MULTILINE)
            self.assertIsNotNone(match, f"{skill_name}/SKILL.md has no description")
            description = match.group(1)
            self.assertLessEqual(
                len(description),
                DESCRIPTION_MAX_CHARS,
                f"{skill_name} description is {len(description)} characters (cap {DESCRIPTION_MAX_CHARS})",
            )

    def test_vital_and_surge_skills_have_identical_headings_in_same_order(self) -> None:
        vital_headings = _extract_section_headings(VITAL_SKILL.read_text(encoding="utf-8"))
        surge_headings = _extract_section_headings(SURGE_SKILL.read_text(encoding="utf-8"))
        self.assertGreaterEqual(len(vital_headings), 10)
        self.assertEqual(
            vital_headings,
            surge_headings,
            f"Heading mismatch between vital-preset and surge-preset:\n"
            f"  vital: {vital_headings}\n"
            f"  surge: {surge_headings}",
        )

    def test_all_domain_skills_share_common_ordered_headings(self) -> None:
        for skill_name in DOMAIN_SKILLS:
            path = SKILLS_ROOT / skill_name / "SKILL.md"
            h2 = [text for level, text in _extract_section_headings(path.read_text(encoding="utf-8")) if level == 2]
            expected = list(COMMON_HEADINGS) + (["Live Editing"] if skill_name in LIVE_EDIT_SKILLS else [])
            for heading in expected:
                self.assertIn(heading, h2, f"{skill_name}/SKILL.md missing required heading '## {heading}' (found {h2})")
            positions = [h2.index(h) for h in expected]
            self.assertEqual(
                positions,
                sorted(positions),
                f"{skill_name}/SKILL.md common headings out of order: expected {expected}, found {h2}",
            )

        # Mix skill must contain merged Master Pass section
        mix_h2 = [
            text for level, text in _extract_section_headings((SKILLS_ROOT / "mix/SKILL.md").read_text(encoding="utf-8"))
            if level == 2
        ]
        self.assertIn("Master Pass", mix_h2)

    def test_all_cited_tools_exist_in_pazo_mcp(self) -> None:
        registered = _extract_registered_mcp_tools(MCP_SERVER_PY)
        helpers = _extract_tool_functions(MCP_SERVER_PY)
        self.assertGreaterEqual(len(registered), 16)
        self.assertTrue(registered.issubset(helpers))
        self.assertIn("validate_audio", registered)
        self.assertNotIn("validate_vital_audio", registered)
        self.assertNotIn("validate_surge_audio", registered)

        for skill_name in ALL_SKILLS:
            skill_path = SKILLS_ROOT / skill_name / "SKILL.md"
            text = skill_path.read_text(encoding="utf-8")
            cited = sorted(set(_TOOL_TOKEN_RE.findall(text)) - _NON_TOOL_FIELD_TOKENS)
            self.assertGreaterEqual(len(cited), 2, f"Expected >=2 MCP tools cited in {skill_name}, got {cited}")
            missing = [tool for tool in cited if tool not in registered]
            self.assertEqual(
                missing,
                [],
                f"{skill_name}/SKILL.md cites unknown pazo-mcp tool(s): {missing} (registered: {sorted(registered)})",
            )

    def test_both_synth_skills_have_matching_references_and_guides(self) -> None:
        for skill_dir in (VITAL_SKILL.parent, SURGE_SKILL.parent):
            refs = sorted(p.name for p in (skill_dir / "references").glob("*.md"))
            self.assertEqual(refs, ["AUTHORING.md", "CONTRACT.md", "QUICK-MODE.md", "REFERENCE-MATCHING.md"], f"Unexpected refs in {skill_dir}")

        for kind in ("vital", "surge", "arturia", "reza", "mix"):
            guide = tool_format_guide(kind)
            self.assertTrue(guide["ok"], f"format_guide({kind!r}) failed: {guide}")
            self.assertGreater(guide["bytes"], 1000)
            self.assertLess(guide["bytes"], 30_000)

    def test_no_legacy_or_suite_repo_references_in_skills(self) -> None:
        files = [
            *(SKILLS_ROOT / name / "SKILL.md" for name in ALL_SKILLS),
            *(SKILLS_ROOT / "pazo" / "references").glob("*.md"),
            *(VITAL_SKILL.parent / "references").glob("*.md"),
            *(SURGE_SKILL.parent / "references").glob("*.md"),
        ]
        for path in files:
            content = path.read_text(encoding="utf-8").lower()
            for forbidden in _FORBIDDEN_SUBSTRINGS:
                self.assertNotIn(
                    forbidden.lower(),
                    content,
                    f"Forbidden legacy reference {forbidden!r} found in {path.relative_to(REPO_ROOT)}",
                )

    def test_two_path_delivery_and_template_guide_parity(self) -> None:
        pazo_skill = (SKILLS_ROOT / "pazo/SKILL.md").read_text(encoding="utf-8")
        template_guide = (SKILLS_ROOT / "pazo/references/TEMPLATE-GUIDE.md").read_text(encoding="utf-8")
        rules_md = (REPO_ROOT / "rules/AGENTS.md").read_text(encoding="utf-8")

        for doc_name, text in (
            ("skills/pazo/SKILL.md", pazo_skill),
            ("rules/AGENTS.md", rules_md),
        ):
            for required in ("Path 1", "Path 2", "Bitwig", "REAPER", "MorningDAW", "init_live_session", "TEMPLATE-GUIDE.md"):
                self.assertIn(required, text, f"{doc_name} missing {required!r}")

        for tool_name in ("build_dawproject", "build_reaper_project", "build_morningdaw_project", "init_live_session", "read_live_session", "apply_live_edit", "revert_live_edit"):
            self.assertIn(tool_name, pazo_skill)
            self.assertIn(tool_name, rules_md)

        for track_name in ("Drums", "Bass", "Chords", "Arp", "Lead", "Pad"):
            self.assertIn(track_name, pazo_skill)
            self.assertIn(track_name, template_guide)

        for daw_name in ("Studio Pro 8", "Cubase", "Logic Pro", "Ableton Live", "MorningDAW"):
            self.assertIn(daw_name, template_guide)

        self.assertIn("Trado MIDI", template_guide)
        self.assertIn("Casal MIDI", template_guide)
        self.assertIn("Duplicate Track", template_guide)


if __name__ == "__main__":
    unittest.main()
