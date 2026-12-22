import re
import sys
import unittest
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parents[1]
SKILLS = ROOT / "skills"
AUTHOR = SKILLS / "ok-nte-rotation-authoring"
sys.path.insert(0, str(AUTHOR / "scripts"))
from validate_package import validate_package


class Layout(unittest.TestCase):
    def test_frontmatter(self):
        for name in ("ok-nte-open-team", "ok-nte-inspect-loadout", "ok-nte-rotation-library",
                     "ok-nte-rotation-authoring", "ok-nte-rotation-benchmark"):
            text = (SKILLS / name / "SKILL.md").read_text("utf8")
            header = re.match(r"\A---\n(.+?)\n---\n", text, re.S)
            self.assertIsNotNone(header)
            self.assertRegex(header[1], rf"(?m)^name: {name}$")
            self.assertRegex(header[1], r"(?m)^description: [^\s#].*$")

    def test_paths_and_links(self):
        private = re.compile(r"(?i)(?<![\w])(?:[a-z]:[\\/]+(?:users|project|documents and settings)[\\/]|[a-z]:[\\/]+[\w.-]+[\\/])|/(?:home|Users)/[^/\s]+/")
        for p in ROOT.rglob("*"):
            if ".git" in p.parts or p.suffix.lower() not in (".py", ".md", ".json"):
                continue
            text = p.read_text("utf8")
            self.assertNotRegex(text, private, str(p.relative_to(ROOT)))
            if p.suffix == ".py":
                self.assertNotRegex(text, r"[\uff0c\uff1b]")
            if p.suffix == ".md":
                for link in re.findall(r"\[[^\]]*\]\(([^)]+)\)", text):
                    target = unquote(link.split("#")[0].strip("<>"))
                    if target and not re.match(r"\w+:|//", target):
                        self.assertTrue((p.parent / target).exists(), f"{p.name} -> {target}")

    def test_assets(self):
        self.assertEqual(validate_package(AUTHOR / "assets")["format_version"], 1)
