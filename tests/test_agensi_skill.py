"""Compliance tests for the self-contained Agensi SKILL.md Lite and LISTING.md."""

import pathlib
import re
import unittest

REPO_ROOT = pathlib.Path(__file__).resolve().parents[1]
AGENSI_DIR = REPO_ROOT / "adapters" / "agensi"
SKILL_PATH = AGENSI_DIR / "quota-router-lite" / "SKILL.md"
LISTING_MD = AGENSI_DIR / "LISTING.md"
STANDARD_FRONTMATTER_FIELDS: frozenset[str] = frozenset(
    {"name", "description", "license", "compatibility", "metadata", "allowed-tools"}
)

UNIX_ABSOLUTE_PATH_RE = re.compile(
    r"""(?:^|(?<=[\s`'"(\[<=:,]))/(?:(?:bin|boot|dev|etc|home|lib|lib64|mnt|opt|proc|root|run|sbin|srv|sys|tmp|usr|var|Users|Volumes|Applications|Library)(?:/[^\s`'"),;:]*)?(?=$|[\s`'"),;:.])|[A-Za-z0-9._-]+/[A-Za-z0-9._/-]+)"""
)
WINDOWS_ABSOLUTE_PATH_RE = re.compile(
    r"""(?<![A-Za-z0-9_])[A-Za-z]:[\\/](?:[^\s`'"),;:]*)?"""
)

FORBIDDEN_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("external URL (http/https)", re.compile(r"https?://", re.IGNORECASE)),
    ("external URL (www.)", re.compile(r"\bwww\.", re.IGNORECASE)),
    ("github.com reference", re.compile(r"github\.com", re.IGNORECASE)),
    ("install.sh reference", re.compile(r"\binstall\.sh\b", re.IGNORECASE)),
    ("{{PLUGIN_DIR}} placeholder", re.compile(r"\{\{\s*PLUGIN_DIR\s*\}\}")),
    ("absolute Unix path", UNIX_ABSOLUTE_PATH_RE),
    ("absolute Windows path", WINDOWS_ABSOLUTE_PATH_RE),
    ("unverified 60-80% claim", re.compile(r"60\s*[-\u2013\u2014]\s*80\s*%")),
    ("network fetch command (curl )", re.compile(r"\bcurl\s+", re.IGNORECASE)),
    ("network fetch command (wget )", re.compile(r"\bwget\s+", re.IGNORECASE)),
    ("destructive rm -rf command", re.compile(r"\brm\s+-rf\b", re.IGNORECASE)),
)


def unquote_yaml_scalar(raw_value: str) -> str:
    """Strip matching surrounding quotes or reject unclosed/mismatched quotes."""
    value = raw_value.strip()
    if not value:
        return value
    starts_with_quote = value[0] in ("'", '"')
    ends_with_quote = value[-1] in ("'", '"')
    if starts_with_quote or ends_with_quote:
        if len(value) >= 2 and value[0] == value[-1]:
            return value[1:-1]
        raise ValueError(f"Unclosed or mismatched quotes in frontmatter value: {raw_value!r}")
    return value


def find_forbidden_patterns(text: str) -> list[str]:
    """Return labels for any forbidden pattern matched in text."""
    return [label for label, pattern in FORBIDDEN_PATTERNS if pattern.search(text)]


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
            cast_list.append(unquote_yaml_scalar(list_item.group(1)))
            continue

        kv_match = re.match(r"^([A-Za-z0-9_-]+):\s*(.*)$", line)
        if not kv_match:
            raise AssertionError(f"Invalid YAML frontmatter line: {raw_line!r}")
        key, value = kv_match.group(1), kv_match.group(2).strip()
        if value == "":
            data[key] = []
            current_list_key = key
        else:
            data[key] = unquote_yaml_scalar(value)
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
        self.assertFalse(
            (AGENSI_DIR / "SKILL.md").exists(),
            "Legacy adapters/agensi/SKILL.md should be removed in favor of quota-router-lite/SKILL.md",
        )
        for path in (SKILL_PATH, LISTING_MD):
            self.assertTrue(path.is_file(), f"Missing required file: {path}")
            content = path.read_text(encoding="utf-8")
            self.assertTrue(content.strip(), f"File must not be empty: {path}")

    def test_skill_frontmatter_is_valid(self) -> None:
        content = SKILL_PATH.read_text(encoding="utf-8")
        fm = parse_frontmatter(content)

        self.assertEqual(fm.get("name"), "quota-router-lite")
        self.assertEqual(SKILL_PATH.parent.name, fm.get("name"))
        self.assertLessEqual(set(fm.keys()), STANDARD_FRONTMATTER_FIELDS)
        self.assertNotIn("category", fm)
        self.assertNotIn("tags", fm)

        description = fm.get("description")
        self.assertIsInstance(description, str)
        assert isinstance(description, str)
        self.assertTrue(description.strip(), "Frontmatter description must be non-empty.")
        self.assertLessEqual(
            len(description),
            160,
            f"Frontmatter description exceeds 160 chars ({len(description)}): {description!r}",
        )

    def test_skill_contains_required_routing_and_security_sections(self) -> None:
        content = SKILL_PATH.read_text(encoding="utf-8")
        lowered = content.lower()

        for term in ("lightweight", "standard", "heavy"):
            self.assertIn(term, lowered, f"Missing routing tier: {term}")

        for blocked in ("auth", "security", "audit", "crypto", "payment"):
            self.assertIn(blocked, lowered, f"Missing security blocklist term: {blocked}")

        for phase in ("Search", "Plan", "Edit", "Test", "Review"):
            self.assertIn(phase, content, f"Missing workflow phase: {phase}")

        for phase_num in (1, 2, 3, 5):
            phase_match = re.search(
                rf"^###\s+Phase\s+{phase_num}\b.*?(?=^###\s+|^##\s+|\Z)",
                content,
                re.MULTILINE | re.DOTALL,
            )
            self.assertIsNotNone(phase_match, f"Missing Phase {phase_num} section")
            assert phase_match is not None
            phase_lower = phase_match.group(0).lower()
            self.assertIn("heavy", phase_lower, f"Phase {phase_num} must mention Heavy tier")
            self.assertIn(
                "security blocklist",
                phase_lower,
                f"Phase {phase_num} must preserve Heavy tier for security blocklist tasks",
            )

        self.assertIn("Scope & Permissions", content)
        self.assertIn("zero network", lowered)
        self.assertIn("zero telemetry", lowered)

    def test_no_forbidden_urls_paths_claims_or_commands(self) -> None:
        for path in (SKILL_PATH, LISTING_MD):
            text = path.read_text(encoding="utf-8")
            matches = find_forbidden_patterns(text)
            self.assertEqual(
                matches,
                [],
                f"Forbidden patterns found in {path.relative_to(REPO_ROOT)}: {matches}",
            )

    def test_absolute_path_detector_catches_paths_without_false_positives(self) -> None:
        for bad_sample in (
            "/tmp/quota-router-cache",
            "Read `/etc/passwd` or /var/log/syslog",
            "Install into /opt/quota-router",
            r"D:\workspace",
            r"C:\Users\dev\project",
            "C:/Users/dev/project",
        ):
            with self.subTest(bad_sample=bad_sample):
                matches = find_forbidden_patterns(bad_sample)
                self.assertTrue(
                    any("absolute" in label for label in matches),
                    f"Expected absolute path match for {bad_sample!r}, got {matches}",
                )

        for safe_sample in (
            "70%/30% split",
            "70% creator / 30% Agensi",
            "Lightweight / Standard / Heavy",
            "session/token validation",
            "Search -> Plan -> Edit -> Test -> Review",
            "adapters/agensi/quota-router-lite/SKILL.md",
        ):
            with self.subTest(safe_sample=safe_sample):
                self.assertEqual(find_forbidden_patterns(safe_sample), [])

    def test_parse_frontmatter_quote_validation(self) -> None:
        parsed = parse_frontmatter(
            '---\nname: "quota-router-lite"\ndescription: \'Valid desc.\'\n---\n'
        )
        self.assertEqual(parsed, {"name": "quota-router-lite", "description": "Valid desc."})

        invalid_samples = (
            '---\nname: "quota-router-lite\ndescription: Valid desc.\n---\n',
            "---\nname: 'quota-router-lite\ndescription: Valid desc.\n---\n",
            '---\nname: quota-router-lite"\ndescription: Valid desc.\n---\n',
            '---\nname: "quota-router-lite\'\ndescription: Valid desc.\n---\n',
            '---\nname: quota-router-lite\ntags:\n  - "unclosed\n---\n',
        )
        for sample in invalid_samples:
            with self.subTest(sample=sample), self.assertRaises(ValueError):
                parse_frontmatter(sample)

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

        tags_section = extract_listing_section(listing, "Tags")
        self.assertTrue(tags_section)
        for expected_tag in (
            "llm-routing",
            "token-optimization",
            "prompt-cache",
            "multi-agent",
            "workflow",
        ):
            self.assertIn(expected_tag, tags_section)

        lowered = listing.lower()
        for provider in ("google", "anthropic", "openai"):
            self.assertIn(provider, lowered, f"Missing non-affiliation reference to {provider}")
        self.assertIn("not affiliated", lowered)

        self.assertIn("70%", listing)
        self.assertIn("30%", listing)
        self.assertIn("80%", listing)
        self.assertIn("6.3b", listing)
