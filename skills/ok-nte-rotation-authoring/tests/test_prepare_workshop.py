import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import prepare_workshop as stage


class Release(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.source = ROOT / "assets"
        self.out = self.tmp / "stage"

    def run_cli(self, *opts, success=True):
        with redirect_stdout(io.StringIO()) as stream:
            rc = stage.main([str(self.source), *map(str, opts)])
        data = json.loads(stream.getvalue())
        self.assertEqual(
            (rc, data["ok"], data["submitted"]),
            (int(not success), success, False),
            data,
        )
        return data

    def test_preview_stage_and_repackage(self):
        opts = ("--author", "tester", "--name", "测试轴", "--display", "浔=Hotori")
        preview = self.run_cli(*opts)
        self.assertFalse(preview["staged"])
        self.assertTrue(preview["group_changed"])
        self.assertFalse(self.out.exists())
        release = self.run_cli(*opts, "--out", self.out)
        self.assertEqual(preview["sha256"], release["sha256"])
        self.assertEqual(release["archive"], "codes/Hotori_tester_1.0.0.zip")
        path = self.out / release["archive"]
        before, after = stage._members(self.source), stage._members(path)
        self.assertNotEqual(before.pop("team.json"), after.pop("team.json"))
        self.assertEqual(before, after)
        self.assertEqual(release["pr_body"], (self.out / "pr.md").read_text("utf8"))
        self.source = path
        self.assertEqual(release["sha256"], self.run_cli()["sha256"])
        for body in (release["pr_body"], release["metadata"]["description"]):
            self.assertEqual(body.count(stage.SKILL), 1)
            self.assertEqual(body.count("写轴工具与教程 "), 1)
        self.run_cli("--out", self.out, success=False)
        self.assertEqual(release["sha256"], self.run_cli()["sha256"])

    def test_catalog_and_rename(self):
        catalog = self.tmp / "teams.json"
        preview = self.run_cli()
        item = dict(preview["metadata"], filename=Path(preview["archive"]).name)
        catalog.write_text(
            json.dumps({"format_version": 1, "packages": [item]}), "utf8"
        )
        opts = ("--catalog", catalog)
        self.assertIn(
            "duplicate",
            self.run_cli(*opts, "--filename", "new.zip", success=False)["error"],
        )
        self.assertIn(
            "filename", self.run_cli(*opts, "--name", "另一个", success=False)["error"]
        )
        bump = self.run_cli(*opts, "--version", "1.0.1")
        self.assertEqual(bump["catalog"], "existing_group")
        self.assertFalse(bump["group_changed"])
        self.assertEqual(
            self.run_cli(*opts, "--name", "新轴", "--filename", "new.zip")["catalog"],
            "new_group",
        )

    def test_reject_before_write(self):
        for opts in (
            ("--name", " "),
            ("--display", "missing"),
            ("--version", "1.0.01"),
            ("--filename", "../x.zip"),
            ("--filename", "NUL.zip"),
            ("--filename", "a" * 147 + ".zip"),
            ("--author", "a/b"),
            ("--display", "a=b", "--display", "c=d"),
        ):
            self.run_cli(*opts, "--out", self.out, success=False)
            self.assertFalse(self.out.exists())

    def test_description_limit_and_link_policy(self):
        desc = self.tmp / "public.txt"
        desc.write_text("轴" * 1999, "utf8")
        opts = ("--description-file", desc)
        self.run_cli(*opts, success=False)
        self.assertNotIn(stage.SKILL, self.run_cli(*opts, "--no-links")["pr_body"])
        desc.write_text(f"[技能]({stage.SKILL})", "utf8")
        body = self.run_cli(*opts)["pr_body"]
        self.assertEqual(body.count(stage.SKILL), 1)
        self.assertIn("写轴工具与教程 ", body)
