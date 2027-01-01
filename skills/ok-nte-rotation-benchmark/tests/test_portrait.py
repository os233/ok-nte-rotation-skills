import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import portrait
import workflow


class Portrait(unittest.TestCase):
    def test_bind_review_to_identity_and_db(self):
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            image = root / "portrait.png"
            image.write_bytes(b"abc")
            status = root / "status.json"
            status.write_text('{"state":"succeeded"}')
            plan = {"db_hash": "original", "name_hash": "name", "preset": 5}
            raw = json.dumps({"image": portrait.digest(b"abc"), "plan": plan}).encode()
            (root / "portrait.json").write_bytes(raw)
            with patch.object(portrait, "CONFIRM", portrait.digest(raw)):
                self.assertEqual(portrait.review(plan, root), b"abc")
                for key in plan:
                    with self.assertRaises(ValueError):
                        portrait.review({**plan, key: "changed"}, root)
                image.write_bytes(b"bad")
                with self.assertRaises(ValueError):
                    portrait.review(plan, root)
                image.write_bytes(b"abc")
                status.write_text('{"state":"failed"}')
                with self.assertRaises(ValueError):
                    portrait.review(plan, root)

    def test_missing_or_existing(self):
        plan = {"roster": list("abcd"), "slot": 2}
        db = {"characters": {}, "team_presets": []}
        self.assertIsNone(portrait.validate_db(db, plan))
        db["characters"]["id"] = {"name": "b", "feature_ids": []}
        self.assertEqual(portrait.validate_db(db, plan), "id")
        db["characters"]["id"]["feature_ids"] = ["old"]
        with self.assertRaises(ValueError):
            portrait.validate_db(db, plan)
        db.update(characters={}, team_presets=[{"is_fixed": True}])
        with self.assertRaises(ValueError):
            portrait.validate_db(db, plan)

    def test_preview_cli_injects_only_a_bound_scan(self):
        import cv2
        import numpy as np

        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            (root / "configs").mkdir()
            (root / "configs/AutoCombatTask.json").write_text('{"_enabled":false}')
            db = root / "user_data/custom_chars/db.json"
            db.parent.mkdir(parents=True)
            db.write_text('{"team_presets":[], "characters":{}}')
            crop = root / "crop.png"
            crop.write_bytes(cv2.imencode(".png", np.arange(256, dtype=np.uint8).reshape(16, 16))[1])
            command = ["--project", d, "--cli", __file__, "portrait", "--preset", "5",
                       "--active", "5", "--roster", "a", "b", "c", "d", "--slot", "2",
                       "--observed-name", "b", "--name-crop", str(crop), "--expected-pid",
                       "31", "--game-pid", "99", "--expected-latest", "."]
            actions = []

            def call(args, kind, *parts):
                actions.append(kind)
                if kind == "preflight":
                    return {"ready_for_baseline": True, "mcp_reachable": True, "connection": {"pid": 31},
                            "input_permissions": {"ready": True, "target_pid": 99}}
                if kind == "warmup":
                    return {"capture_ready": True, "cached": False, "submitted": False, "pid": 31}
                if kind == "assert-idle":
                    return {"idle": True, "mcp_reachable": True, "connection": {"pid": 31},
                            "latest_run": None}
                self.assertEqual(kind, "run-task")
                self.assertEqual(parts[1:], ("--expected-pid", "31", "--expected-latest", "."))
                code = Path(parts[0]).read_text("utf8")
                self.assertIn("'preset': 5", code)
                self.assertNotIn("from portrait import", code)
                self.assertNotIn("TracklessRealm", code)
                return {"run_id": "aa"}

            with patch.object(workflow, "mcp", call), patch("builtins.print"):
                self.assertEqual(workflow.main(command + ["--confirm-save", "a" * 64]), 2)
                self.assertEqual(workflow.main(command + ["--observed-name", "x"]), 2)
                self.assertEqual(workflow.main(command + ["--active", "4"]), 2)
                self.assertEqual(actions, [])
                self.assertEqual(workflow.main(command), 0)
                self.assertEqual(actions, ["preflight", "warmup", "assert-idle", "run-task"])


    def test_reject_slot_guess_or_wrong_team(self):
        roster = ["a", "b", "c", "d"]
        for names in [roster, ["a", "b", "x", "d"], ["a", None, None, "d"], ["b", "a", None, "d"]]:
            with self.assertRaises(ValueError):
                portrait.check(names, roster, 3)
        portrait.check(["a", "b", None, "d"], roster, 3)

    def test_only_rescan_passes(self):
        roster = ["a", "b", "c", "d"]
        for current, stamp in [(roster, "old"), (roster[::-1], "new"), ([None] * 4, "new")]:
            with self.assertRaises(ValueError):
                portrait.rescan(current, roster, "old", stamp)
        portrait.rescan(roster, roster, "old", "new")
