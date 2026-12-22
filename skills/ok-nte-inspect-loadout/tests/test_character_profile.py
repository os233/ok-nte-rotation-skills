import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import character_profile as profile
import inspect_loadout as capture


class ProfileTests(unittest.TestCase):
    def setUp(self):
        self.enterContext(contextlib.redirect_stdout(io.StringIO()))
        self.enterContext(contextlib.redirect_stderr(io.StringIO()))
        self.folder = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.tag = "skills_e_attributes_0"
        self.filename = "slot1_" + self.tag + ".png"
        (self.folder / self.filename).touch()
        self.manifest = self.folder / "manifest.json"
        self.manifest.write_text(
            json.dumps([{"slot": 1, "tab": self.tag, "file": self.filename}]), "utf8"
        )

    def test_current_level_and_numeric_labels(self):
        lines = [
            {"text": t, "x": x, "y": y}
            for t, x, y in [
                ("技能名", 768, 65),
                ("Lv.8", 766, 103),
                ("Lv.9", 988, 103),
                ("伤害倍率", 785, 175),
                ("80%+90%", 779, 195),
            ]
        ]
        result = profile.build(self.folder, 1, "角色", lambda *_: lines)
        self.assertEqual(result["skills"]["e"]["level"], 8)
        self.assertEqual(
            result["skills"]["e"]["stats"], [{"label": "伤害倍率", "value": "80%+90%"}]
        )
        self.assertIn("e.description", result["missing"])
        self.assertIn("e.attributes", result["review"])
        self.assertEqual(result["verified"], {})

    def test_distinguish_effect_from_node_and_city(self):
        rows = []
        for tag in ("node_2", "effect_1_0", "city_1", "info"):
            name = f"slot1_{tag}.png"
            (self.folder / name).touch()
            rows.append({"slot": 1, "tab": tag, "file": name})
        self.manifest.write_text(json.dumps(rows), "utf8")

        def read(path, active):
            if "info" in path.name:
                return [{"text": "另一角色", "x": 753, "y": 115}]
            return [
                {"text": "2级觉醒", "x": 789, "y": 72},
                {"text": "效果内容", "x": 800, "y": 331},
            ]

        result = profile.build(self.folder, 1, "妮夏", read)
        self.assertEqual(result["details"]["node_2"]["text"], ["2级觉醒"])
        self.assertEqual(result["details"]["effect_1"]["text"], ["效果内容"])
        self.assertIn("character", result["review"])
        self.assertNotIn("city_1", result["missing"])

    def test_missing_or_forged_evidence(self):
        with self.assertRaises(ValueError):
            list(profile.read_pages(self.folder, 2))
        self.manifest.write_text(
            json.dumps([{"slot": 1, "tab": self.tag, "file": "../bad.png"}]), "utf8"
        )
        with self.assertRaises(ValueError):
            list(profile.read_pages(self.folder, 1))

    def test_import_query_and_review(self):
        draft = self.folder / "draft.json"
        checked = self.folder / "checked.json"
        values = self.folder / "samples.json"
        self.assertEqual(
            profile.main(
                [
                    "build",
                    str(self.folder),
                    "--slot",
                    "1",
                    "--character",
                    "妮夏",
                    "--out",
                    str(draft),
                ]
            ),
            3,
        )
        verify = ["verify", str(draft), str(values), "--out", str(checked)]
        values.write_text(json.dumps({"e.level": {"value": 8, "evidence": ["missing"]}}), "utf8")
        with self.assertRaises(ValueError):
            profile.main(verify)
        values.write_text(json.dumps({"e.level": {"value": 8, "evidence": [self.tag]}}), "utf8")
        for key, value in [("skills.q.level", 8), ("skills.e.level", 0)]:
            invalid = self.folder / "invalid.json"
            invalid.write_text(json.dumps({key: {"value": value, "evidence": [self.tag]}}), "utf8")
            with self.assertRaises(ValueError):
                profile.main(["verify", str(draft), str(invalid), "--out", str(checked)])
        self.assertEqual(profile.main(verify), 3)
        self.assertEqual(
            profile.main(["find", str(self.folder), "e.level", "--section", "skills_e"]), 0
        )
        self.assertEqual(
            profile.main(["find", str(self.folder), "妮夏", "--section", "skills_a"]), 3
        )
        with self.assertRaises(ValueError):
            profile.main(verify)

    def test_node_highlight_must_match_requested_node(self):
        class Frame:
            def load(self):
                return self

            def __getitem__(self, point):
                x, y = point
                return (255, 240, 20) if abs(x - 175) < 15 and abs(y - 489) < 15 else (0, 0, 0)

        capture.check_node(Frame(), 347, 489)
        with self.assertRaises(RuntimeError):
            capture.check_node(Frame(), 238, 333)

    def test_gear_ownership_and_stats(self):
        rows = []
        for tag in ("cartridge_1", "modules_1"):
            name = f"slot1_{tag}.png"
            (self.folder / name).touch()
            rows.append({"slot": 1, "tab": tag, "file": name})
        self.manifest.write_text(json.dumps(rows), "utf8")

        def read(path, active):
            owner = "其他角色" if "modules" in path.name else "妮夏"
            return [
                {"text": t, "x": 801, "y": y}
                for t, y in [
                    ("名称 +20", 91),
                    ("主属性", 106),
                    ("副属性", 165),
                    ("△", 255),
                    ("暴击率", 145),
                    ("30%", 145),
                    ("攻击力增加80", 250),
                    (owner + "装备中", 520),
                ]
            ]

        result = profile.build(self.folder, 1, "妮夏", read)
        self.assertEqual(result["details"]["cartridge_1"]["name"], ["名称 +20"])
        self.assertEqual(result["details"]["cartridge_1"]["main"], ["暴击率", "30%"])
        self.assertEqual(result["details"]["modules_1"]["sub"], ["攻击力增加80"])
        self.assertIn("modules_1", result["review"])
        self.assertNotIn("cartridge_1", result["review"])
        self.assertIn("modules_8", result["missing"])
        self.assertNotIn("cartridge_2", result["missing"])

    def test_resume_only_reuses_matching_pixels_and_page(self):
        with patch.object(profile, "local_reader") as engine:
            read = engine.return_value
            read.return_value = [{"text": "示例", "x": 1, "y": 2}]
            folder = self.folder / "cache"
            file = self.folder / self.filename
            profile.cached_reader(folder)(file, True)
            self.assertEqual(profile.cached_reader(folder)(file, True), read.return_value)
            self.assertEqual(read.call_count, 1)
            file.write_bytes(b"changed")
            profile.cached_reader(folder)(file, True)
            other = self.folder / "slot1_arc.png"
            other.write_bytes(b"changed")
            profile.cached_reader(folder)(other, False)
            self.assertEqual(read.call_count, 3)

    def test_full_plan(self):
        args = capture.parse_args(["--full", "--out", "sample", "--slots", "1"])
        self.assertTrue(args.auto_scroll)
        self.assertEqual(args.page_limit, 24)
        self.assertEqual(capture.parse_args(["--out", "sample"]).page_limit, 14)
        self.assertEqual(args.skill, list(capture.SKILLS))
        self.assertCountEqual(args.tabs, list(capture.TABS))
        self.assertEqual(capture.main(["--out", "sample", "--panels", "--plan"]), 0)
        with self.assertRaises(SystemExit):
            capture.parse_args(["--out", "sample", "--panels", "--tabs", "info"])
