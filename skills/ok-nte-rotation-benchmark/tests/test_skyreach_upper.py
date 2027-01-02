"""No server, window, capture or native tool is used in these handoff checks."""

import hashlib
import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

from rotation_fixture import install_fixture

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import workflow as wf


class UpperHandoff(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.root = root
        for name in ("mcp_cli", "mcp_config", "mcp_focus", "mcp_close"):
            (root / (name + ".py")).touch()
        db = install_fixture(root)
        roster = ["零", "九原", "浔", "娜娜莉"]
        base = root / "user_data/custom_chars"
        package = base / "external_chars/zjhn11"
        package.mkdir()
        names = ["Zero", "Jiuyuan", "Hotori", "Nanally"]
        self.impl = ["external:zjhn11/" + n.lower() for n in names]
        hashes = {}
        slots = db["team_presets"][0]["slots"]
        for cid, name, cls, slot, impl in zip("ZJHN", roster, names, slots, self.impl, strict=True):
            db["characters"][cid]["name"] = name
            slot.update(char_id="", impl_id=impl)
            source = f"class {cls}Upper11(BaseChar): pass\n"
            file = cls.lower() + ".py"
            (package / file).write_text(source)
            hashes[file] = hashlib.sha256(source.encode()).hexdigest()
        install = {"directory": "zjhn11", "version": "1.0.0", "hashes": hashes,
                   "files": {file: file for file in hashes}}
        (package.parent / "workshop_installs.json").write_text(json.dumps({"installs": [install]}))
        (base / "db.json").write_text(json.dumps(db))
        (root / "configs").mkdir()
        (root / "configs/AutoCombatTask.json").write_text('{"_enabled":false}')
        (root / "configs/TracklessRealmTask.json").write_text(json.dumps({"预设队伍2战斗轴": "A"}))
        self.options = ["--project", str(root), "--cli", str(root / "mcp_cli.py")]
        target = ["--station", "11", "--upper", "2", "--upper-roster", *roster,
                  "--upper-version", "1.0.0"]
        self.submit = ["submit", "--mode", "upper", *target]
        self.check = ["skyreach-upper", *target, "--expected-impl", *self.impl,
                      "--expected-pid", "47", "--expected-start", "123.5",
                      "--expected-latest", "old", "--game-pid", "77"]
        self.ready = {
            "mcp_reachable": True, "ready_for_baseline": True,
            "connection": {"pid": 47, "process_start_time": 123.5},
            "input_permissions": {"ready": True, "target_pid": 77},
            "runs": {"latest_run": {"run_id": "old"}},
        }
        self.idle = {
            "mcp_reachable": True, "idle": True, "connection": self.ready["connection"].copy(),
            "latest_run": {"run_id": "old"},
        }
        self.operations = []
        self.sent = []
        self.reply = {"run_id": "new", "operation": "run_task", "state": "queued"}
        self.cli_call = wf.mcp
        self.enterContext(patch.object(wf, "mcp", side_effect=self.service))

    def service(self, args, op, *options):
        self.operations.append(op)
        if op == "preflight":
            self.assertEqual(options, ("--check-mcp", "--target-exe", "HTGame.exe"))
            return self.ready
        if op == "assert-idle":
            self.assertEqual(options, ("--check-mcp",))
            return self.idle
        if op == "warmup":
            return {"capture_ready": True, "cached": False, "pid": 47, "submitted": False}
        if op == "run-task":
            self.assertEqual(options[1:], ("--expected-pid", "47", "--expected-latest", "old"))
            self.sent.append(Path(options[0]).read_text("utf8"))
            if self.reply is None:
                return self.cli_call(args, op, *options)
            return self.reply
        if op == "wait":
            self.assertEqual(options[0], "new")
            return {"run_id": "new", "timed_out": True}
        raise AssertionError(op)

    def invoke(self, command, expected):
        with redirect_stdout(io.StringIO()) as out:
            rc = wf.main(self.options + command)
        self.assertEqual(rc, expected, out.getvalue())
        return json.loads(out.getvalue())

    def execute(self, digest):
        return self.submit + ["--execute", "--expected-pid", "47", "--expected-latest", "old",
                              "--expected-plan", digest]

    def test_connected_and_approved_still_cannot_submit_a_file(self):
        for status in ("unknown", "denied", "approved"):
            with self.subTest(status=status), patch.object(
                wf.tempfile, "TemporaryDirectory", side_effect=AssertionError("task file")
            ):
                self.operations.clear()
                data = self.invoke(self.check + ["--connected-pid", "47", "--native-call", status], 3)
                self.assertEqual(self.operations, ["preflight", "assert-idle"])
                self.assertTrue(data["service_online"] and data["plan_valid"])
                self.assertEqual(data["reported_connected_pid"], 47)
                self.assertEqual(data["reported_native_call"], status)
                self.assertIn("guarded_upper_submission", data["missing"])
                self.assertEqual("native_call_approval" in data["missing"], status != "approved")
                self.assertFalse(data["executable"] or data["submitted"])
                self.assertNotIn("plan_id", data)
                self.assertEqual([r["impl_id"] for r in data["sources"]], self.impl)
                self.assertEqual([r["class"] for r in data["sources"]],
                                 ["ZeroUpper11", "JiuyuanUpper11", "HotoriUpper11", "NanallyUpper11"])
                self.assertEqual(len(data["portraits"]), 4)
        data = self.invoke(self.check, 3)
        self.assertIn("skyreach_connection_evidence", data["missing"])
        self.invoke(self.execute(data["diagnostic_id"]), 2)
        self.assertFalse(self.sent)

    def test_native_discovery_cannot_grant_approval_or_change_scope(self):
        self.ready["upper11_tool"] = "submit_upper11"
        self.invoke(self.check, 2)  # Unpinned fixture plugin.
        plugin = self.root / "ok_import/trackless_realm/trackless_realm.py"
        with patch.object(wf, "UPPER11_PLUGIN", hashlib.sha256(plugin.read_bytes()).hexdigest()):
            for status in ("denied", "unknown", "approved"):
                data = self.invoke(self.check + ["--connected-pid", "47", "--native-call", status], 3)
                self.assertIn("trusted_single_call_approval", data["missing"])
                self.assertFalse(data["submitted"] or data["executable"])
                if status == "denied":
                    self.assertEqual(data["next"], "stop")
            self.invoke(self.check + ["--station", "10"], 2)
        self.assertLessEqual(set(self.operations), {"preflight", "assert-idle"})

    def test_business_review_is_one_conditional_summary_not_an_approval(self):
        self.assertNotIn("business_review", self.invoke(self.check, 3))
        self.ready["upper11_tool"] = "submit_upper11"
        plugin = self.root / "ok_import/trackless_realm/trackless_realm.py"
        with patch.object(wf, "UPPER11_PLUGIN", hashlib.sha256(plugin.read_bytes()).hexdigest()):
            offline = self.invoke(self.check, 3)
            self.assertNotIn("business_review", offline)
            self.assertEqual(offline["next"], "inspect_current_session_connections")
            connected = self.check + ["--connected-pid", "47"]
            denied = self.invoke(connected + ["--native-call", "denied"], 3)
            self.assertNotIn("business_review", denied)
            self.assertEqual(denied["next"], "stop")
            reviews = []
            for status in ("unknown", "unknown", "approved"):
                data = self.invoke(connected + ["--native-call", status], 3)
                self.assertEqual(data["missing"], ["trusted_single_call_approval"])
                self.assertFalse(data["executable"] or data["submitted"])
                review = data["business_review"]
                self.assertEqual(review["if_needed_once_per_plan"], data["diagnostic_id"])
                reviews.append(review)
            self.assertEqual(reviews, [reviews[0]] * 3)
            # A new baseline must not share a pending review with the original plan.
            new_check = ["changed" if arg == "old" else arg for arg in connected]
            with patch.dict(self.ready["runs"]["latest_run"], run_id="changed"), \
                    patch.dict(self.idle["latest_run"], run_id="changed"):
                changed = self.invoke(new_check, 3)
            self.assertNotEqual(changed["business_review"], reviews[0])
            self.assertFalse(changed["submitted"] or changed["executable"])
            for detail in ("限时第11站上行", "站内套用预设2", "下行同名角色", "零、九原、浔、娜娜莉", "zjhn11/ 1.0.0",
                           "仅1次", "转下行立即退站", "不连站、不重置、不消耗、不领奖"):
                self.assertIn(detail, reviews[0]["summary"])
        self.assertFalse(self.sent)
        self.assertLessEqual(set(self.operations), {"preflight", "assert-idle"})

    def test_reject_execution_full_station_and_lower(self):
        for extra in (["--execute"], ["--mode", "full"], ["--lower", "3"]):
            with self.subTest(extra=extra), redirect_stderr(io.StringIO()), self.assertRaises(SystemExit):
                wf.main(self.options + self.check + extra)
        self.assertFalse(self.operations)

    def test_mismatched_or_missing_evidence_stops_before_capture(self):
        for obj, changes in (
            (self.ready, {"mcp_reachable": False}),
            (self.ready, {"input_permissions": {"ready": False}}),
            (self.ready, {"input_permissions": None}),
            (self.ready, {"input_permissions": {"ready": True, "target_pid": 78}}),
            (self.ready, {"runs": {}}),
            (self.ready, {"runs": {"latest_run": {"run_id": "another"}}}),
            (self.idle, {"idle": False}),
            (self.idle, {"connection": {"pid": 48, "process_start_time": 123.5}}),
            (self.idle, {"connection": {"pid": 47, "process_start_time": 124.0}}),
            (self.idle, {"latest_run": {"run_id": "new"}}),
        ):
            with self.subTest(changes=changes), patch.dict(obj, changes):
                data = self.invoke(self.check, 2)
                self.assertFalse(data["plan_valid"] or data["submitted"])
        self.invoke(self.check + ["--connected-pid", "99"], 2)
        self.invoke(self.check + ["--expected-latest", "stale"], 2)
        self.invoke(self.check + ["--expected-pid", "99"], 2)
        self.invoke(self.check + ["--expected-impl", *reversed(self.impl)], 2)
        self.invoke(self.check + ["--upper-version", "1.1.0"], 2)
        self.assertLessEqual(set(self.operations), {"preflight", "assert-idle"})

    def test_source_drift_and_missing_portrait_fail_locally(self):
        base = self.root / "user_data/custom_chars"
        source = base / "external_chars/zjhn11/hotori.py"
        original = source.read_bytes()
        source.write_bytes(original + b"\n")
        self.invoke(self.check, 2)
        source.write_bytes(original)
        (base / "features/H.png").write_bytes(b"")
        self.invoke(self.check, 2)
        self.assertFalse(self.operations)

    def test_record_change_during_preview_and_portrait_change_after_preview(self):
        with patch.dict(self.idle, latest_run={"run_id": "new"}):
            self.invoke(self.submit, 2)
        self.assertNotIn("warmup", self.operations)
        preview = self.invoke(self.submit, 0)
        (self.root / "user_data/custom_chars/features/H.png").write_bytes(b"changed")
        self.invoke(self.execute(preview["plan_id"]), 2)
        self.assertFalse(self.sent)

    def test_protected_upper_once_then_resume_only(self):
        preview = self.invoke(self.submit, 0)
        command = self.execute(preview["plan_id"])
        job = self.invoke(command, 0)
        self.assertTrue(job["submitted"])
        self.assertEqual(job["next"], "resume new")
        self.ready["runs"]["latest_run"] = self.idle["latest_run"] = {"run_id": "new"}
        self.invoke(command, 2)
        self.assertEqual(self.invoke(["resume", "new"], 3)["next"], "resume new")
        self.assertEqual(len(self.sent), 1)
        self.assertIn("EXPECTED_PRESETS = (11, 2, None)", self.sent[0])
        self.assertIn("def _benchmark_body(self)", self.sent[0])
        self.assertIn(preview["plan_id"], self.sent[0])

    def test_missing_conflicting_or_replayed_receipt_stays_unknown(self):
        for reply in ({}, {"run_id": "old"}, {"run_id": "new", "submitted": False},
                      {"run_id": "new", "operation": "run_code"}):
            with self.subTest(reply=reply):
                self.sent.clear()
                self.reply = reply
                preview = self.invoke(self.submit, 0)
                result = self.invoke(self.execute(preview["plan_id"]), 2)
                self.assertIsNone(result["submitted"])
                self.assertEqual(result["previous_latest"], "old")
                self.assertEqual(result["next"], "recover_without_resubmitting")
                self.assertEqual(len(self.sent), 1)

    def test_cli_block_and_candidate_are_distinct_and_never_retried(self):
        self.reply = None
        command = self.execute(self.invoke(self.submit, 0)["plan_id"])
        with patch.object(wf.subprocess, "run") as run:
            run.return_value.returncode = 2
            run.return_value.stdout = b'{"blocked":true,"submitted":false,"reason":"handoff_mismatch"}'
            blocked = self.invoke(command, 2)
            self.assertIs(blocked["submitted"], False)
            self.assertEqual(blocked["state"], "blocked")
            run.assert_called_once()
        with patch.object(wf.subprocess, "run") as run:
            run.return_value.returncode = 1
            run.return_value.stdout = (b'{"error":"unconfirmed_submission","submitted":null,'
                                       b'"candidate_run_id":"candidate"}')
            unknown = self.invoke(command, 2)
            self.assertIsNone(unknown["submitted"])
            self.assertEqual(unknown["candidate_run_id"], "candidate")
            self.assertNotIn("run_id", unknown)
            self.assertEqual(unknown["next"], "recover_without_resubmitting")
            run.assert_called_once()
