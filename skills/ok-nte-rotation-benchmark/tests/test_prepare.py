import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workflow as wf


class Preparation(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.project = Path(temp.name)
        self.library = self.project / "profiles"
        self.library.mkdir()
        self.db = self.project / "user_data/custom_chars/db.json"
        self.features = self.db.parent / "features"
        self.features.mkdir(parents=True)
        self.chars = {}
        self.upper = ["--mode", "upper", "--upper", "5", "--upper-roster", "A", "B", "C", "D"]
        for name in "ABCDEFGH":
            self.chars["id" + name] = {"name": name, "feature_ids": [name]}
            (self.features / (name + ".png")).write_bytes(b"sample")

    def check(self, *args, code=0):
        self.db.write_text(json.dumps({"team_presets": [], "characters": self.chars}))
        before = self.db.read_bytes()
        with patch.object(wf, "mcp", side_effect=AssertionError), redirect_stdout(io.StringIO()) as out:
            result = wf.main(["--project", str(self.project), "prepare", *args])
        data = json.loads(out.getvalue())
        self.assertEqual(result, code, data)
        self.assertEqual(self.db.read_bytes(), before)
        return data

    def test_existing_axis_skips_desktop(self):
        data = self.check(*self.upper, "--lower", "3")
        self.assertFalse(data["submitted"])
        self.assertEqual(data["next"], "preflight")
        self.assertEqual(data["visits"], [])

    def test_both_gaps_share_one_visit(self):
        del self.chars["idB"]
        data = self.check(*self.upper, "--active", "6", "--field", "skills.e.level",
                          "--for-character", "B", code=3)
        visit, = data["visits"]
        self.assertEqual(visit["preset"], 5)
        self.assertEqual(visit["scan_slots"], [2])
        self.assertEqual(visit["inspect_slots"], [2])
        self.assertEqual(visit["actions"], ["enable", "verify_active", "scan", "confirm_identity",
                                            "rescan_four", "inspect_loadout"])
        self.assertEqual(data["restore_to"], 6)
        self.assertEqual(data["finish"], ["restore_active", "verify_restored", "recheck"])

    def test_full_uses_each_roster_and_skips_unneeded_switch(self):
        self.chars["idA"]["feature_ids"] = []
        del self.chars["idH"]
        data = self.check("--mode", "full", *self.upper[2:], "--lower", "1",
                          "--lower-roster", *"EFGH", "--active", "1", code=3)
        self.assertEqual([(v["preset"], v["scan_slots"]) for v in data["visits"]],
                         [(1, [4]), (5, [1])])
        self.assertNotIn("enable", data["visits"][0]["actions"])
        self.assertEqual(data["restore_to"], 1)

    def test_only_profile_missing(self):
        data = self.check(*self.upper, "--field", "arc", "--for-character", "D", code=3)
        self.assertEqual(data["next"], "record_active")
        self.assertEqual(data["teams"][0]["inspect_slots"], [4])
        self.assertEqual(data["visits"], [])
        current = self.check(*self.upper, "--active", "5", "--field", "arc",
                             "--for-character", "D", code=3)
        self.assertEqual(current["visits"][0]["actions"], ["verify_active", "inspect_loadout"])
        self.assertEqual(current["finish"], ["verify_restored", "recheck"])

    def test_profile_requires_verified_evidence_and_current_selection(self):
        args = [*self.upper, "--field", "arc", "--for-character", "A",
                "--profiles", str(self.library)]
        profile = self.library / "a.json"
        record = {"schema": 1, "character": "A", "pages": {"arc": {"file": "arc.png"}},
                  "verified": {"arc": {"value": "one", "evidence": ["missing"]}}}
        profile.write_text(json.dumps(record))
        self.assertEqual(self.check(*args, code=3)["next"], "record_active")
        record["verified"]["arc"]["evidence"] = ["arc"]
        profile.write_text(json.dumps(record))
        self.assertEqual(self.check(*args, code=3)["next"], "review_profiles")
        self.assertEqual(self.check(*args, "--current-profile", "a.json")["visits"], [])
        self.assertEqual(self.check(*args, "--refresh", "A", code=3)["next"], "record_active")

    def test_complete_scan_replans_without_a_second_switch(self):
        original = self.chars.pop("idA")
        data = self.check(*self.upper, "--active", "3", code=3)
        self.assertEqual(data["visits"][0]["scan_slots"], [1])
        self.chars["idA"] = original
        self.assertEqual(self.check(*self.upper)["next"], "preflight")
        (self.features / "A.png").unlink()
        self.check(*self.upper, code=2)

    def test_missing_portrait_routes_preview_only_to_prepare(self):
        from rotation_fixture import install_fixture

        db = install_fixture(self.project)
        settings = self.project / "configs"
        settings.mkdir()
        (settings / "AutoCombatTask.json").write_text('{"_enabled":false}')
        args = ["--project", str(self.project), "--cli", __file__, "submit",
                "--station", "11", "--upper", "4", "--mode", "upper", "--upper-roster", *"ZJHN"]
        db["characters"]["H"]["feature_ids"] = []
        for missing_record in (False, True):
            if missing_record:
                del db["characters"]["H"]
            self.db.write_text(json.dumps(db))
            for execute in (False, True):
                with patch.object(wf, "mcp", side_effect=AssertionError), redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(wf.main(args + (["--execute"] if execute else [])), 2)
                data = json.loads(out.getvalue())
                if execute:
                    self.assertIn("never resubmit", data["next"])
                else:
                    self.assertFalse(data["submitted"])
                    self.assertEqual(data["next"], "prepare")

    def test_fixed_team_blocks_preparation(self):
        self.db.write_text('{"team_presets":[{"is_fixed":true}],"characters":{}}')
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(["--project", str(self.project), "prepare", *self.upper]), 2)
        self.assertIn("fixed team", out.getvalue())

    def test_never_guess_or_repair_ambiguous_data(self):
        for extra in (["--lower-roster", *"EFGH"], ["--field", "arc", "--for-character", "X"],
                      ["--current-profile", "missing.json"]):
            self.check(*self.upper, *extra, code=2)
        self.check("--mode", "full", *self.upper[2:], code=2)
        self.check("--mode", "full", *self.upper[2:], "--lower", "5",
                   "--lower-roster", *"EFGH", code=2)
        self.check("--mode", "upper", "--upper", "4", "--upper-roster", "A", "idA", "C", "D", code=2)
        self.chars["other"] = self.chars["idA"]
        self.check(*self.upper, code=2)
