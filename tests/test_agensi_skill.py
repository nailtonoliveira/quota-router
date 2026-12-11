"""Compliance tests for the self-contained Agensi SKILL.md Lite and LISTING.md."""

import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
AGENSI_DIR = REPO_ROOT / "adapters" / "agensi"
SKILL_MD = AGENSI_DIR / "SKILL.md"
LISTING_MD = AGENSI_DIR / "LISTING.md"

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("external URL (http/https)", re.compile(r"https?://", re.IGNORECASE)),
    ("external URL (www.)", re.compile(r"\bwww\.", re.IGNORECASE)),
    ("github.com reference", re.compile(r"github\.com", re.IGNORECASE)),
    ("install.sh reference", re.compile(r"\binstall\.sh\b", re.IGNORECASE)),
    ("{{PLUGIN_DIR}} placeholder", re.compile(r"\{\{\s*PLUGIN_DIR\s*\}\}")),
    ("absolute Unix /home/ path", re.compile(r"/home/")),
    ("absolute macOS /Users/ path", re.compile(r"/Users/")),
    ("absolute Windows C:\\ path", re.compile(r"C:\\")),
    ("unverified 60-80% claim", re.compile(r"60\s*[-\u2013\u2014]\s*80\s*%")),
    ("network fetch command (curl )", re.compile(r"\bcurl\s+", re.IGNORECASE)),
    ("network fetch command (wget )", re.compile(r"\bwget\s+", re.IGNORECASE)),
    ("destructive rm -rf command", re.compile(r"\brm\s+-rf\b", re.IGNORECASE)),
)


def parse_frontmatter(markdown_text: str) -> dict[str, str | list[str]]:
    """Parse simple YAML frontmatter delimited by --- lines using stdlib only."""
    match = re.match(r"\A---\r?\n(.*?)\r?\n---\r?\n", markdown_text, re.DOTALL)
    if not match:
        raise AssertionError("SKILL.md must start with valid YAML frontmatter delimited by '---'.")

    data: dict[str, str | list[str]] = {}
    current_list_key: str | None = None
    for raw_line in match.group(1).splitlines():
        line = raw_line.rstrip()
        if not line or line.lstrip().startswith("#"):
            continue
        list_item = re.match(r"^\s*-\s+(.+?)\s*$", line)
        if list_item:
            if current_list_key is None or not isinstance(data.get(current_list_key), list):
                raise AssertionError(f"Unexpected YAML list item without key: {raw_line!r}")
            cast_list = data[current_list_key]
            assert isinstance(cast_list, list)
            cast_list.append(list_item.group(1).strip("'\""))
            continue

        kv_match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not kv_match:
            raise AssertionError(f"Invalid YAML frontmatter line: {raw_line!r}")
        key, value = kv_match.group(1), kv_match.group(2).strip()
        if value == "":
            data[key] = []
            current_list_key = key
        else:
            data[key] = value.strip("'\"")
            current_list_key = None
    return data


def extract_listing_section(listing_text: str, heading: str) -> str:
    """Extract the body immediately under a level-2 markdown heading."""
    pattern = re.compile(
        rf"^##\s+{re.escape(heading)}\s*\r?\n+(.*?)(?=^##\s+|\Z)",
        re.MULTILINE | re.DOTALL,
    )
    match = pattern.search(listing_text)
    if not match:
        raise AssertionError(f"Missing section '## {heading}' in LISTING.md")
    return match.group(1).strip()


class TestAgensiSkillPackage(unittest.TestCase):
    def test_files_exist_and_are_utf8_readable(self) -> None:
        for path in (SKILL_MD, LISTING_MD):
            self.assertTrue(path.is_file(), f"Missing required file: {path}")
            content = path.read_text(encoding="utf-8")
            self.assertTrue(content.strip(), f"File must not be empty: {path}")

    def test_skill_frontmatter_is_valid(self) -> None:
        content = SKILL_MD.read_text(encoding="utf-8")
        fm = parse_frontmatter(content)

        self.assertEqual(fm.get("name"), "quota-router-lite")

        description = fm.get("description")
        self.assertIsInstance(description, str)
        assert isinstance(description, str)
        self.assertTrue(description.strip(), "Frontmatter description must be non-empty.")
        self.assertLessEqual(
            len(description),
            160,
            f"Frontmatter description exceeds 160 chars ({len(description)}): {description!r}",
        )

        self.assertEqual(fm.get("category"), "Agents & Orchestration")

        tags = fm.get("tags")
        self.assertIsInstance(tags, list, "Frontmatter tags must be a YAML list.")
        assert isinstance(tags, list)
        self.assertGreater(len(tags), 0, "Frontmatter tags must not be empty.")
        self.assertTrue(all(isinstance(tag, str) and tag.strip() for tag in tags))

    def test_skill_contains_required_routing_and_security_sections(self) -> None:
        content = SKILL_MD.read_text(encoding="utf-8")
        lowered = content.lower()

        for term in ("lightweight", "standard", "heavy"):
            self.assertIn(term, lowered, f"Missing routing tier: {term}")

        for blocked in ("auth", "security", "crypto", "payment"):
            self.assertIn(blocked, lowered, f"Missing security blocklist term: {blocked}")

        for phase in ("Search", "Plan", "Edit", "Test", "Review"):
            self.assertIn(phase, content, f"Missing workflow phase: {phase}")

        self.assertIn("Scope & Permissions", content)
        self.assertIn("zero network", lowered)
        self.assertIn("zero telemetry", lowered)

    def test_no_forbidden_urls_paths_claims_or_commands(self) -> None:
        for path in (SKILL_MD, LISTING_MD):
            text = path.read_text(encoding="utf-8")
            for label, pattern in FORBIDDEN_PATTERNS:
                self.assertIsNone(
                    pattern.search(text),
                    f"Forbidden {label} found in {path.relative_to(REPO_ROOT)}",
                )

    def test_listing_metadata_disclaimers_and_creator_notes(self) -> None:
        listing = LISTING_MD.read_text(encoding="utf-8")
        short_desc = extract_listing_section(listing, "Short Description")
        self.assertTrue(short_desc)
        self.assertLessEqual(
            len(short_desc),
            160,
            f"LISTING.md Short Description exceeds 160 chars ({len(short_desc)}): {short_desc!r}",
        )

        category = extract_listing_section(listing, "Category")
        self.assertEqual(category, "Agents & Orchestration")

        lowered = listing.lower()
        for provider in ("google", "anthropic", "openai"):
            self.assertIn(provider, lowered, f"Missing non-affiliation reference to {provider}")
        self.assertIn("not affiliated", lowered)

        self.assertIn("70%", listing)
        self.assertIn("30%", listing)
        self.assertIn("80%", listing)
        self.assertIn("6.3b", listing)
