import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import io
import json
import tempfile
import zipfile
from contextlib import redirect_stdout, redirect_stderr
from unittest.mock import patch

import classify_plan as cp


class Classification(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / "plan.zip"

    def archive(self, code="", manifest="{}", count=0):
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr("plan.py", code)
            if manifest is not None:
                z.writestr("team.json", manifest)
            for i in range(count):
                z.writestr(str(i), "")

    def test_styles(self):
        new = "self.register_arc(plan)"
        old = "self.click_skill_action()"
        for code, expected in [(new, (1, 0, 0)), (old, (0, 1, 0)),
                               (new + "\n" + old + "\ntask._switch()", (1, 1, 1)),
                               ('"""plan.register()"""\n# task._x\nx="ActionIntent"', (0, 0, 0))]:
            self.archive(code)
            row = cp.classify(self.path)
            self.assertEqual(tuple(row[k] for k in ("new_api", "legacy_api", "internal_access")), expected)

    def test_fallback(self):
        self.archive(b"plan.register(\xff")
        row = cp.classify(self.path)
        self.assertTrue(row["new_api"] and row["parse_error"])
        self.assertEqual(row["decode_errors"], ["plan.py"])

    def test_manifest(self):
        for raw, status in [(None, "missing"), ("[]", "invalid"), ("{}", "ok")]:
            self.archive(manifest=raw)
            self.assertEqual(cp.classify(self.path)["manifest_status"], status)

    def cli(self, *paths):
        with patch.object(sys, "argv", ["classify", *map(str, paths)]), \
                redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()):
            return cp.main()

    def test_exit(self):
        with self.assertRaises(SystemExit) as error:
            self.cli()
        self.assertEqual(error.exception.code, 2)
        bad = self.path.with_name("bad.zip")
        bad.write_bytes(b"bad")
        self.assertEqual(self.cli(bad), 1)
        self.archive()
        self.assertEqual(self.cli(self.path, bad, "--json"), 3)
        self.assertEqual(self.cli(self.path), 0)

    def test_limits(self):
        for kwargs in ({"code": "x" * 524289}, {"count": 49}):
            self.archive(**kwargs)
            self.assertEqual(self.cli(self.path), 1)
        self.archive()
        data = bytearray(self.path.read_bytes())
        data[data.index(b"PK\x01\x02") + 8] |= 1
        self.path.write_bytes(data)
        self.assertEqual(self.cli(self.path), 1)

    def test_duplicate_and_total(self):
        with zipfile.ZipFile(self.path, "w") as z:
            z.writestr("a.py", "")
            with self.assertWarns(UserWarning):
                z.writestr("a.py", "")
        with self.assertRaisesRegex(ValueError, "duplicate"):
            cp.classify(self.path)
        with zipfile.ZipFile(self.path, "w", zipfile.ZIP_DEFLATED) as z:
            for i in range(5):
                z.writestr(str(i), bytes(524288))
        with self.assertRaisesRegex(ValueError, "expanded"):
            cp.classify(self.path)
        self.path.write_bytes(bytes(2097153))
        with self.assertRaisesRegex(ValueError, "2 MiB"):
            cp.classify(self.path)
