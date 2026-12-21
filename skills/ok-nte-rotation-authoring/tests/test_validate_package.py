import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import io
import json
import tempfile
import zipfile
from contextlib import redirect_stdout
from unittest.mock import patch

import validate_package as vp


class Package(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "package.zip"
        self.meta = json.loads((ROOT / "assets/team.json").read_text("utf8"))
        self.slot = self.meta["slots"][0]

    def build(self, code="raise SystemExit\nclass ExampleRotation: pass", prefix="", extra=False):
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(prefix + "team.json", json.dumps(self.meta))
            if code is not None:
                z.writestr(prefix + "rotation_template.py", code)
            if extra:
                z.writestr("common.py", "")
        return vp.validate_package(self.path)

    def test_valid(self):
        self.assertEqual(self.build(), vp.validate_package(ROOT / "assets"))
        with redirect_stdout(io.StringIO()) as output:
            self.assertEqual(vp.main([str(self.path), "--json"]), 0)
        self.assertTrue(json.loads(output.getvalue())["ok"])

    def test_members(self):
        for kwargs in ({"prefix": "codes/"}, {"extra": True}, {"code": "class Other: pass"},
                       {"code": "class :"}, {"code": "x" * 524289}, {"code": None}):
            with self.subTest(kwargs=list(kwargs)), self.assertRaises((ValueError, SyntaxError)):
                self.build(**kwargs)

    def test_manifest(self):
        for key, bad in [("version", "01.2.3"), ("format_version", 2)]:
            with patch.dict(self.meta, {key: bad}), self.assertRaises(ValueError):
                self.build()
        for change in ({"index": 4}, {"class_name": "not valid"}, {"file": "../a.py"}):
            with patch.dict(self.slot, change), self.assertRaises(ValueError):
                self.build()
        self.meta["slots"].append(dict(self.slot, index=1))
        with self.assertRaisesRegex(ValueError, "unique external"):
            self.build()

    def test_builtin(self):
        self.meta["slots"] = [{"kind": "builtin", "index": 0, "impl_id": "invalid"}]
        with self.assertRaisesRegex(ValueError, "builtin:"):
            self.build(None)
        self.meta["slots"][0]["impl_id"] = "builtin:example"
        self.build(None)

    def test_compile_without_import_or_cache(self):
        with self.assertRaises(SyntaxError):
            self.build("return\nclass ExampleRotation: pass")
        self.build("raise RuntimeError\nclass ExampleRotation: pass")
        self.assertFalse((self.path.parent / "__pycache__").exists())

    def test_hooks_opt_in(self):
        self.build("class ExampleRotation:\n    def combat_plan(self, context): pass")
        with self.assertRaisesRegex(ValueError, "combat_plan"):
            vp.validate_package(self.path, check_hooks=True)

    def test_archive_parity(self):
        self.build()
        with redirect_stdout(io.StringIO()):
            self.assertEqual(vp.main([str(self.path), "--against", str(ROOT / "assets")]), 1)
            self.assertEqual(vp.main([str(self.path), "--against", str(self.path)]), 0)
