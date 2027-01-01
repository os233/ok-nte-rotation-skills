import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from test_benchmark_entries import load

SCRIPT = Path(__file__).resolve().parents[1] / "scripts/run_terminal_lane.py"
sys.path.insert(0, str(SCRIPT.parent))
import terminal  # noqa: E402
import workflow  # noqa: E402


class LaneTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.folder = self.root / "logs/mcp/run"
        self.folder.mkdir(parents=True)

    def task(self, lane, before, *, reset=False):
        mod = load(SCRIPT)
        task = mod["Task"]()
        task._terminal_line = lane
        task._station_rows = {lane: 354}
        task._combat_executor = Mock()
        task._terminal_records = Mock(return_value=before)
        task._prepare_terminal_line = Mock(return_value=True)
        task._terminal_selected = Mock(return_value=True)
        task._line_is_full = Mock(return_value=True)
        task._ensure_sound_ready = Mock(return_value="disabled")
        task._benchmark_teams = {lane: [{"char_id": c} for c in "ZJHN"]}
        task._benchmark_portraits_match = Mock(return_value=True)
        task._check_bindings = Mock(return_value={c: {"feature_ids": ["f"]} for c in "ZJHN"})
        task._measure.__globals__.update(
            arm_benchmark=Mock(), rotation_receipt=Mock(return_value={})
        )
        task._labels = Mock(return_value=[f"是否重置{lane}？", "取消", "确认"])
        task.operate_click = Mock()
        task.sleep = Mock()
        task.log_info = Mock()
        task._challenge_terminal_line = Mock(return_value={**before, lane: 25})
        task._durations = [43.0]
        task._roster = [("Hero", "hero")] * 4
        task._actions = 1
        task._loaded = lane
        task._reset_requested = reset
        return task

    def test_no_portraits_cannot_reset_even_with_global_team(self):
        before = dict.fromkeys(terminal.LANES, 80)
        task = self.task("中行线", before, reset=True)
        del task._check_bindings
        manager = task._check_bindings.__globals__["CustomCharManager"].return_value
        manager.get_all_characters.return_value = {"a": {"feature_ids": []}}
        task._has_usable_fixed_slot = Mock(return_value=True)
        with self.assertRaisesRegex(RuntimeError, "features"):
            task._measure(before)
        task.operate_click.assert_not_called()
        task._prepare_terminal_line.assert_not_called()
        task._challenge_terminal_line.assert_not_called()
        task._has_usable_fixed_slot.assert_not_called()
        manager.get_all_characters.return_value["a"]["feature_ids"] = ["portrait"]
        task._check_bindings()

    def test_unrelated_portrait_cannot_clear_existing_score(self):
        before = dict.fromkeys(terminal.LANES, 80)
        task = self.task("中行线", before, reset=True)
        del task._check_bindings
        manager = task._check_bindings.__globals__["CustomCharManager"].return_value
        manager.get_all_characters.return_value = {"other": {"feature_ids": ["portrait"]}}
        task._benchmark_teams = {"中行线": [{"char_id": c} for c in "ZJHN"]}
        task._clear_one = Mock(return_value={**before, "中行线": None})
        with self.assertRaises(RuntimeError):
            task._measure(before)
        task._clear_one.assert_not_called()
        task._challenge_terminal_line.assert_not_called()

    def test_only_selected_lane_runs_even_with_two_others_pending(self):
        for lane in terminal.LANES:
            with self.subTest(lane=lane):
                before = dict.fromkeys(terminal.LANES)
                task = self.task(lane, before)
                result = task._measure(before)
                task._challenge_terminal_line.assert_called_once_with(lane, before, 0, 0)
                self.assertEqual(result["times"], {**before, lane: 25})
                task.operate_click.assert_not_called()

    def test_all_features_but_unconfirmed_lineup_preserves_time(self):
        before = dict.fromkeys(terminal.LANES, 41)
        task = self.task("上行线", before, reset=True)
        task._benchmark_portraits_match.return_value = False
        task._clear_one = Mock()
        with self.assertRaisesRegex(RuntimeError, "preserving"):
            task._measure(before)
        task._clear_one.assert_not_called()
        task._challenge_terminal_line.assert_not_called()

    def test_qualified_or_slow_saved_time_skips_before_input(self):
        for seconds in (21, 150, 199):
            before = dict.fromkeys(terminal.LANES, seconds)
            task = self.task("中行线", before)
            self.assertEqual(task._measure(before)["status"], "preserved")
            task._prepare_terminal_line.assert_not_called()
            task.operate_click.assert_not_called()
            task._challenge_terminal_line.assert_not_called()

    def test_reset_requires_matching_dialog_twice_and_only_target_cleared(self):
        before = dict.fromkeys(terminal.LANES, 80)
        for lane in terminal.LANES:
            cleared = {**before, lane: None}
            task = self.task(lane, before, reset=True)
            task._terminal_records.side_effect = [before, before, cleared]
            task._measure(before)
            task._challenge_terminal_line.assert_called_once_with(lane, cleared, 0, 0)
            self.assertEqual(task.operate_click.call_count, 2)
        for invalid in (["是否重置上行线？", "取消", "确认"], ["是否重置中行线？", "确认", "取消"]):
            task = self.task("中行线", before, reset=True)
            task._labels.side_effect = [task._labels.return_value, invalid]
            with self.assertRaises(RuntimeError):
                task._measure(before)
            self.assertEqual(task.operate_click.call_count, 1)
            task._challenge_terminal_line.assert_not_called()
        task = self.task("中行线", before, reset=True)
        task._terminal_records.side_effect = [before, before, dict.fromkeys(terminal.LANES)]
        with self.assertRaises(RuntimeError):
            task._measure(before)
        task._challenge_terminal_line.assert_not_called()

    def test_wrong_selection_or_changed_baseline_never_resets(self):
        before = dict.fromkeys(terminal.LANES, 70)
        for key, value in (("_terminal_selected", False), ("_terminal_records", None),
                           ("_line_is_full", False), ("_prepare_terminal_line", False)):
            task = self.task("下行线", before, reset=True)
            getattr(task, key).return_value = value
            with self.assertRaises(RuntimeError):
                task._measure(before)
            task.operate_click.assert_not_called()
            task._challenge_terminal_line.assert_not_called()

    def test_review_one_lane_independent_of_other_unfinished_lanes(self):
        before = {"上行线": 40, "中行线": 40, "下行线": None}
        cleared = {**before, "中行线": None}
        log = [
            f"version=1.0.13 before={before}", "target=中行线 reset=True",
            f"cleared={cleared}", "loaded=中行线", f"after={before}",
        ]
        data = dict(state="succeeded", run_id="run", result=dict(
            times=before, mode="lane", lane="中行线", status="measured", version="1.0.13",
        ))
        audit = dict(scope="local", submitted=False, runs=[dict(run_id="run", state="succeeded")])
        args = SimpleNamespace(project=self.root, ids=["run"])

        def check(lines):
            content = "".join(f"00:00:00.000 INFO Task:TERMINAL {line}\n" for line in lines)
            content += "00:00:00.000 INFO Task:SEASON_COMBAT=60.001\n"
            (self.folder / "run.log").write_text(content, encoding="utf8")
            (self.folder / "status.json").write_text(json.dumps(data))
            return terminal.review(args, audit)

        sources = [{"class": c, "version": "1.0.0", "sha256": str(i) * 64,
                    "char_id": c, "impl_id": "external:team/" + c.lower()}
                   for i, c in enumerate("ZJHN")]
        from rotation_guard import rotation_id

        data["result"].update(station=12)
        data["result"]["rotation_id"] = rotation_id(data["result"], sources)
        for bad in ([], sources[:3], None, sources[::-1], sources + sources[:1],
                    [dict(sources[0], metadata_error=True), *sources[1:]],
                    [dict(sources[0], sha256="b" * 64), *sources[1:]]):
            with self.subTest(bad=bad):
                data["result"]["sources"] = bad
                result, code = check(log)
                self.assertEqual(code, 2)
                row = result["runs"][0]
                self.assertEqual(row["lane_sec"], 40)
                self.assertFalse(row["rotation_verified"])
        data["result"]["sources"] = sources
        result, code = check(log)
        self.assertEqual(code, 0)
        self.assertEqual(result["runs"][0]["lane_sec"], 40)
        for bad in (log[:2] + log[3:], log[:3] + ["loaded=上行线"] + log[4:],
                    log[:3] + [log[3]] + log[3:],
                    log[:2] + [f"cleared={dict.fromkeys(terminal.LANES)}"] + log[3:]):
            with self.assertRaises(ValueError):
                check(bad)
        check(log)
        args = SimpleNamespace(project=self.root, ids=["run"], run_id="run",
                               lane="middle", timeout=60)
        ready = dict(idle=True, mcp_reachable=True, connection={"pid": 2})
        status = dict(run_id="run", status="succeeded")
        with patch.object(workflow, "mcp", side_effect=[status, ready, audit]) as calls:
            receipt, rc = workflow.resume(args)
            self.assertEqual(rc, 0)
            self.assertTrue(receipt["accepted"])
            self.assertFalse(receipt["focus"]["available"])
            self.assertEqual([c.args[1] for c in calls.call_args_list],
                             ["wait", "assert-idle", "audit"])
        data["result"]["sources"] = []
        check(log)
        with patch.object(workflow, "mcp", side_effect=[status, ready, audit]):
            receipt, rc = workflow.resume(args)
            self.assertEqual((receipt["accepted"], receipt["lane_sec"], rc), (False, 40, 4))
        args.lane = "lower"
        with patch.object(workflow, "mcp", side_effect=[status, ready, audit]):
            with self.assertRaisesRegex(ValueError, "wrong lane"):
                workflow.resume(args)
        data["result"]["lane"] = "上行线"
        with self.assertRaises(ValueError):
            check(log)

    def test_no_implicit_or_ambiguous_lane(self):
        with patch.object(workflow, "mcp") as calls, patch("sys.stderr"):
            for options in ([], ["--lane", "upper", "--lane", "middle"],
                            ["--lane", "middle", "--reset", "middle"]):
                with self.assertRaises(SystemExit):
                    workflow.main(["--project", str(self.root), "lane", *options])
            calls.assert_not_called()

    def test_preserved_is_not_a_sample(self):
        before = dict.fromkeys(terminal.LANES, 42)
        events = [f"version=1.0.13 before={before}", "target=下行线 reset=False", f"after={before}"]
        log = "".join(f"00:00:00.000 INFO Task:TERMINAL {e}\n" for e in events)
        (self.folder / "run.log").write_text(log, encoding="utf8")
        result = dict(mode="lane", lane="下行线", times=before, status="preserved")
        audit = dict(run_id="run", state="succeeded")
        (self.folder / "status.json").write_text(json.dumps(dict(**audit, result=result)))
        row = terminal.read_run(self.folder, audit)
        self.assertEqual(row["outcome"], "preserved")
        self.assertIsNone(row["lane_sec"])

    def test_cli_compiles_one_guarded_submission_and_never_retries(self):
        db = self.root / "user_data/custom_chars/db.json"
        db.parent.mkdir(parents=True)
        db.write_text('{"team_presets":[]}')
        plugin = self.root / "ok_import/trackless_realm"
        plugin.mkdir(parents=True)
        (plugin / "trackless_realm.py").write_text("def _challenge_terminal_line(): pass")
        (plugin / "manifest.json").write_text('{"version":"1.0.13"}')
        for name in ("mcp_focus.py", "mcp_config.py", "mcp_close.py"):
            (self.root / name).touch()
        args = SimpleNamespace(command="lane", project=self.root, lane="middle", reset_lane=None,
                               cli=self.root / "mcp_cli.py",
                               expected_pid=42, expected_latest=".", execute=False)
        ready = dict(pid=42, ready_for_baseline=True, mcp_reachable=True, idle=True,
                     latest_run=None, connection={"pid": 42}, input_permissions={"ready": True},
                     capture_ready=True, cached=False, submitted=False)
        submitted = []

        def fake(_, op, *options):
            if op != "run-task":
                return ready
            self.assertEqual(options[1:], ("--expected-pid", "42", "--expected-latest", "."))
            source = Path(options[0]).read_text("utf8")
            compile(source, "task", "exec")
            submitted.append(source)
            return {"run_id": "run"}

        from rotation_fixture import install_fixture

        install_fixture(self.root)
        args.roster = list("ZJHN")
        with patch.object(workflow, "mcp", side_effect=fake):
            self.assertFalse(workflow.submit(args)["submitted"])
            args.execute = True
            args.reset_lane = "upper"
            with self.assertRaises(ValueError):
                workflow.submit(args)
            args.reset_lane = "middle"
            args.expected_latest = None
            with self.assertRaises(ValueError):
                workflow.submit(args)
            args.expected_latest = "."
            self.assertFalse(submitted)
            args.execute = False
            args.expected_plan = workflow.submit(args)["plan_id"]
            args.execute = True
            result = workflow.submit(args)
            self.assertEqual(result["next"], "resume run --lane middle")
            self.assertTrue(result["focus_monitor"])
            from rotation_guard import rotation_verified

            receipt = {"mode": "lane", "station": 12, "lane": "中行线",
                       "rotation_id": result["rotation_id"], "sources": result["teams"]["中行线"]}
            self.assertTrue(rotation_verified(receipt))
            self.assertFalse(rotation_verified(dict(receipt, lane="上行线")))
            self.assertEqual(len(submitted), 1)
            self.assertIn("中行线", submitted[0])
