"""Verify bilingual docs parity (commands, flags, versions) and local anchors."""

import re
import unittest
from pathlib import Path
from urllib.parse import unquote, urlsplit

ROOT = Path(__file__).resolve().parents[1]
INLINE_LINK = re.compile(r"!?\[[^\]\n]*\]\((<[^>\n]+>|[^\s)]+)(?:\s+\"[^\"]*\")?\)")
HTML_ANCHOR = re.compile(r"<a\s+id=[\"']([^\"']+)[\"']\s*>", re.IGNORECASE)
HTML_HREF = re.compile(r'href="([^"]+)"')
HEADING = re.compile(r"^(#{1,6})\s+(.+?)\s*$", re.MULTILINE)


def _github_slug(heading: str) -> str:
    text = re.sub(r"`([^`]*)`", r"\1", heading)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = text.strip().lower()
    # Keep Unicode word chars (including CJK), spaces, and hyphens like GitHub slugs.
    text = re.sub(r"[^\w\s-]", "", text)
    text = re.sub(r"\s+", "-", text)
    return text.strip("-")


def _collect_anchors(path: Path) -> set[str]:
    content = path.read_text(encoding="utf-8")
    anchors = set(HTML_ANCHOR.findall(content))
    fenced = False
    for line in content.splitlines():
        if line.lstrip().startswith(("```", "~~~")):
            fenced = not fenced
            continue
        if fenced:
            continue
        match = HEADING.match(line)
        if match:
            anchors.add(_github_slug(match.group(2)))
    return anchors


def _ps_commands(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if line.strip().startswith("& ([scriptblock]::Create(")
        and "/scripts/bootstrap-install.ps1" in line
    ]


def _sh_commands(path: Path) -> list[str]:
    return [
        line.strip()
        for line in path.read_text(encoding="utf-8").splitlines()
        if "/scripts/bootstrap-install.sh" in line
    ]


class BilingualDocsTests(unittest.TestCase):
    def test_english_docs_exist_with_reciprocal_switchers(self):
        pairs = [
            ("AGENT_INSTALL.md", "AGENT_INSTALL.en.md"),
            ("docs/nas-installation.md", "docs/en/nas-installation.md"),
            ("docs/client-installation.md", "docs/en/client-installation.md"),
            ("docs/proxy-and-network.md", "docs/en/proxy-and-network.md"),
        ]
        for zh_rel, en_rel in pairs:
            zh = (ROOT / zh_rel).read_text(encoding="utf-8")
            en = (ROOT / en_rel).read_text(encoding="utf-8")
            self.assertIn(Path(en_rel).name, zh, zh_rel)
            self.assertIn(Path(zh_rel).name, en, en_rel)
        self.assertTrue((ROOT / "docs/en/troubleshooting.md").is_file())

    def test_install_commands_and_versions_match_across_languages(self):
        readme_en_ps = _ps_commands(ROOT / "README.md")
        readme_zh_ps = _ps_commands(ROOT / "README.zh-CN.md")
        nas_zh_ps = _ps_commands(ROOT / "docs/nas-installation.md")
        nas_en_ps = _ps_commands(ROOT / "docs/en/nas-installation.md")
        self.assertEqual(len(readme_en_ps), 3)
        self.assertEqual(readme_en_ps, readme_zh_ps)
        self.assertEqual(readme_en_ps, nas_zh_ps)
        self.assertEqual(readme_en_ps, nas_en_ps)

        readme_en_sh = _sh_commands(ROOT / "README.md")
        readme_zh_sh = _sh_commands(ROOT / "README.zh-CN.md")
        nas_zh_sh = _sh_commands(ROOT / "docs/nas-installation.md")
        nas_en_sh = _sh_commands(ROOT / "docs/en/nas-installation.md")
        self.assertEqual(len(readme_en_sh), 2)
        self.assertEqual(readme_en_sh, readme_zh_sh)
        self.assertEqual(readme_en_sh, nas_zh_sh)
        self.assertEqual(readme_en_sh, nas_en_sh)

        agent_zh_ps = _ps_commands(ROOT / "AGENT_INSTALL.md")
        agent_en_ps = _ps_commands(ROOT / "AGENT_INSTALL.en.md")
        agent_zh_sh = _sh_commands(ROOT / "AGENT_INSTALL.md")
        agent_en_sh = _sh_commands(ROOT / "AGENT_INSTALL.en.md")
        self.assertEqual(agent_zh_ps, agent_en_ps)
        self.assertEqual(agent_zh_sh, agent_en_sh)

        for rel in ("docs/nas-installation.md", "docs/en/nas-installation.md"):
            self.assertIn("CMH_VERSION=v0.1.30", (ROOT / rel).read_text(encoding="utf-8"), rel)
        for rel in ("AGENT_INSTALL.md", "AGENT_INSTALL.en.md"):
            self.assertIn(
                "cloud-memory-setup repository-key", (ROOT / rel).read_text(encoding="utf-8"), rel
            )

    def test_local_markdown_anchors_resolve(self):
        docs = [
            "README.md",
            "AGENT_INSTALL.md",
            "AGENT_INSTALL.en.md",
            "docs/en/nas-installation.md",
            "docs/en/client-installation.md",
            "docs/en/proxy-and-network.md",
            "docs/en/troubleshooting.md",
        ]
        anchor_cache: dict[Path, set[str]] = {}
        for rel in docs:
            path = ROOT / rel
            text = path.read_text(encoding="utf-8")
            targets: list[str] = []
            fenced = False
            for line in text.splitlines():
                if line.lstrip().startswith(("```", "~~~")):
                    fenced = not fenced
                    continue
                if fenced:
                    continue
                targets.extend(m.group(1).strip("<>") for m in INLINE_LINK.finditer(line))
                targets.extend(HTML_HREF.findall(line))
            for dest in targets:
                parts = urlsplit(dest)
                if parts.scheme or parts.netloc or not parts.fragment:
                    continue
                target_path = (
                    path if not parts.path else (path.parent / unquote(parts.path)).resolve()
                )
                self.assertTrue(target_path.exists(), f"{rel}: missing {dest}")
                if target_path not in anchor_cache:
                    anchor_cache[target_path] = _collect_anchors(target_path)
                fragment = unquote(parts.fragment).lower()
                self.assertIn(
                    fragment,
                    anchor_cache[target_path],
                    f"{rel}: unresolved anchor #{parts.fragment} in {target_path.name}",
                )
