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
                     latest_run=None, runs={"latest_run": None},
                     connection={"pid": 42}, input_permissions={"ready": True},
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


class InMemoryLaneRotationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / "user_data/custom_chars"
        (self.base / "features").mkdir(parents=True, exist_ok=True)
        plugin = self.root / "ok_import/trackless_realm"
        plugin.mkdir(parents=True, exist_ok=True)
        (plugin / "manifest.json").write_text('{"version":"1.0.21"}', encoding="utf8")
        (plugin / "trackless_realm.py").write_text(
            "class Plugin:\n"
            "    def _challenge_terminal_line(self): pass\n"
            "    def _check_station_team(self): pass\n"
            "    def _benchmark_portraits_match(self): pass\n",
            encoding="utf8",
        )
        char_dir = self.root / "src/char"
        char_dir.mkdir(parents=True, exist_ok=True)
        for cls_name, cn_name in (
            ("Zero", "零"),
            ("Jiuyuan", "九原"),
            ("Hotori", "浔"),
            ("Nanally", "娜娜莉"),
            ("Nitsa", "妮夏"),
        ):
            (char_dir / f"{cls_name}.py").write_text(
                f'class {cls_name}:\n    cn_name = "{cn_name}"\n',
                encoding="utf8",
            )
        self.ext = self.base / "external_chars"
        self.ext.mkdir(parents=True, exist_ok=True)
        self.workshop = {"installs": []}
        self.db = {
            "auto_match_team": False,
            "characters": {
                "cid_z": {"name": "零", "impl_id": "external:old/zero", "feature_ids": ["z"]},
                "cid_j": {"name": "九原", "impl_id": "external:old/jiuyuan", "feature_ids": ["j"]},
                "cid_h": {"name": "浔", "impl_id": "", "feature_ids": ["h"]},
                "cid_n": {"name": "娜娜莉", "impl_id": "external:old/nanally", "feature_ids": ["n"]},
                "cid_ni": {"name": "妮夏", "impl_id": "external:other/nitsa", "feature_ids": ["ni"]},
            },
            "team_presets": [],
        }
        for fid in ("z", "j", "h", "n", "ni"):
            (self.base / "features" / f"{fid}.png").write_bytes(fid.encode())
        self._install_pack(
            "old",
            "1.0.0",
            [
                ("zero.py", "ZeroOld", "Zero"),
                ("jiuyuan.py", "JiuyuanOld", "Jiuyuan"),
                ("nanally.py", "NanallyOld", "Nanally"),
            ],
        )
        self._install_pack(
            "zjhn11",
            "1.0.0",
            [
                ("zero.py", "ZeroUpper11", "Zero"),
                ("jiuyuan.py", "JiuyuanUpper11", "Jiuyuan"),
                ("hotori.py", "HotoriUpper11", "Hotori"),
                ("nanally.py", "NanallyUpper11", "Nanally"),
            ],
        )
        self._install_pack(
            "alt_zjhn",
            "1.0.0",
            [
                ("zero.py", "ZeroAlt", "Zero"),
                ("jiuyuan.py", "JiuyuanAlt", "Jiuyuan"),
                ("hotori.py", "HotoriAlt", "Hotori"),
                ("nanally.py", "NanallyAlt", "Nanally"),
            ],
        )
        self._install_pack(
            "other_pack",
            "1.0.0",
            [
                ("zero.py", "ZeroOther", "Zero"),
                ("jiuyuan.py", "JiuyuanOther", "Jiuyuan"),
                ("nitsa.py", "NitsaOther", "Nitsa"),
                ("nanally.py", "NanallyOther", "Nanally"),
            ],
        )
        self.db["team_presets"].append({
            "id": "preset_zjhn_reordered",
            "name": "轨外11上行 零九浔娜",
            "is_fixed": False,
            # Intentionally different slot order from ["零", "九原", "浔", "娜娜莉"].
            "slots": [
                {"char_id": "", "impl_id": "external:zjhn11/hotori"},
                {"char_id": "", "impl_id": "external:zjhn11/zero"},
                {"char_id": "", "impl_id": "external:zjhn11/nanally"},
                {"char_id": "", "impl_id": "external:zjhn11/jiuyuan"},
            ],
        })
        self._write_db()

    def _install_pack(self, directory, version, specs):
        import hashlib

        pack_dir = self.ext / directory
        pack_dir.mkdir(parents=True, exist_ok=True)
        files, hashes = {}, {}
        for filename, cls_name, base_name in specs:
            code = f"class {cls_name}({base_name}):\n    def act(self): return 1\n".encode("utf8")
            (pack_dir / filename).write_bytes(code)
            files[filename] = filename
            hashes[filename] = hashlib.sha256(code).hexdigest()
        self.workshop["installs"].append({
            "directory": directory,
            "version": version,
            "files": files,
            "hashes": hashes,
        })
        (self.ext / "workshop_installs.json").write_text(
            json.dumps(self.workshop, ensure_ascii=False), encoding="utf8"
        )

    def _write_db(self):
        (self.base / "db.json").write_text(
            json.dumps(self.db, ensure_ascii=False), encoding="utf8"
        )

    def _lane_args(self, *, rotation=None, roster_version="1.0.0"):
        return SimpleNamespace(
            command="lane",
            project=self.root,
            lane="upper",
            reset_lane=None,
            roster=["零", "九原", "浔", "娜娜莉"],
            roster_version=roster_version,
            rotation=rotation,
            execute=False,
            expected_pid=None,
            expected_latest=None,
            expected_plan=None,
        )

    def test_auto_in_memory_preset_match_handles_reordered_empty_char_ids(self):
        from rotation_guard import rotation_verified

        before_bytes = (self.base / "db.json").read_bytes()
        for version in ("1.0.0", None):
            with self.subTest(version=version):
                plan = workflow.local_plan(self._lane_args(roster_version=version))
                sel = plan["selections"]["上行线"]
                self.assertTrue(sel["in_memory"])
                self.assertEqual(sel["resolution"], "auto_preset_match")
                self.assertEqual(sel["binding"], "轨外11上行 零九浔娜")
                self.assertFalse(sel["auto"])
                self.assertEqual(
                    sel["overrides"],
                    {
                        "cid_z": "external:zjhn11/zero",
                        "cid_j": "external:zjhn11/jiuyuan",
                        "cid_h": "external:zjhn11/hotori",
                        "cid_n": "external:zjhn11/nanally",
                    },
                )
                self.assertEqual(
                    [row["impl_id"] for row in plan["teams"]["上行线"]],
                    [
                        "external:zjhn11/zero",
                        "external:zjhn11/jiuyuan",
                        "external:zjhn11/hotori",
                        "external:zjhn11/nanally",
                    ],
                )
                self.assertTrue(
                    rotation_verified({
                        "mode": "lane",
                        "station": 12,
                        "lane": "上行线",
                        "rotation_id": plan["rotation_id"],
                        "sources": plan["teams"]["上行线"],
                    })
                )
        self.assertEqual((self.base / "db.json").read_bytes(), before_bytes)

    def test_multiple_candidates_report_structured_error_and_config_disambiguates(self):
        import io
        from contextlib import redirect_stdout
        from rotation_guard import RotationResolutionError

        self.db["team_presets"].append({
            "id": "preset_alt",
            "name": "备选 零九浔娜",
            "is_fixed": False,
            "slots": [
                {"char_id": "", "impl_id": "external:alt_zjhn/zero"},
                {"char_id": "", "impl_id": "external:alt_zjhn/jiuyuan"},
                {"char_id": "", "impl_id": "external:alt_zjhn/hotori"},
                {"char_id": "", "impl_id": "external:alt_zjhn/nanally"},
            ],
        })
        self._write_db()
        with self.assertRaises(RotationResolutionError) as caught:
            workflow.local_plan(self._lane_args())
        self.assertEqual(
            caught.exception.details["candidates"],
            ["轨外11上行 零九浔娜", "备选 零九浔娜"],
        )
        self.assertFalse(caught.exception.details["auto_match_team"])

        cli = self.root / "mcp_cli.py"
        cli.touch()
        for name in ("mcp_focus.py", "mcp_config.py", "mcp_close.py"):
            (self.root / name).touch()
        buf = io.StringIO()
        with redirect_stdout(buf):
            code = workflow.main([
                "--project", str(self.root), "--cli", str(cli),
                "lane", "--lane", "upper",
                "--roster", "零", "九原", "浔", "娜娜莉",
                "--roster-version", "1.0.0",
            ])
        self.assertEqual(code, 2)
        payload = json.loads(buf.getvalue())
        self.assertEqual(payload["candidates"], ["轨外11上行 零九浔娜", "备选 零九浔娜"])
        self.assertIn("hint", payload)

        cfg = self.root / "configs/TracklessRealmTask.json"
        cfg.parent.mkdir(parents=True, exist_ok=True)
        cfg.write_text(
            json.dumps({"上行线预设队伍": 2, "预设队伍2战斗轴": "备选 零九浔娜"}, ensure_ascii=False),
            encoding="utf8",
        )
        plan = workflow.local_plan(self._lane_args())
        sel = plan["selections"]["上行线"]
        self.assertEqual(sel["binding"], "备选 零九浔娜")
        self.assertEqual(sel["resolution"], "auto_configured_lane_preset")
        self.assertTrue(sel["in_memory"])

    def test_zero_match_reports_missing_defaults(self):
        from rotation_guard import RotationResolutionError

        self.db["team_presets"] = []
        self._write_db()
        with self.assertRaises(RotationResolutionError) as caught:
            workflow.local_plan(self._lane_args(roster_version=None))
        self.assertIn("missing implementation", str(caught.exception))
        self.assertEqual(caught.exception.details["candidates"], [])
        self.assertEqual(caught.exception.details["missing_defaults"], ["cid_h"])

    def test_explicit_rotation_validates_target_and_name(self):
        from rotation_guard import RotationResolutionError

        self.db["team_presets"].append({
            "id": "preset_other",
            "name": "错误队伍",
            "is_fixed": False,
            "slots": [
                {"char_id": "", "impl_id": "external:other_pack/zero"},
                {"char_id": "", "impl_id": "external:other_pack/jiuyuan"},
                {"char_id": "", "impl_id": "external:other_pack/nitsa"},
                {"char_id": "", "impl_id": "external:other_pack/nanally"},
            ],
        })
        self._write_db()
        plan = workflow.local_plan(self._lane_args(rotation="轨外11上行 零九浔娜"))
        self.assertEqual(plan["selections"]["上行线"]["resolution"], "explicit_rotation")
        self.assertTrue(plan["selections"]["上行线"]["in_memory"])
        with self.assertRaises(RotationResolutionError):
            workflow.local_plan(self._lane_args(rotation="错误队伍"))
        for bad in ("", "  ", "未绑定"):
            with self.assertRaises(ValueError):
                workflow.lane_plan(self._lane_args(rotation=bad))
        with self.assertRaisesRegex(ValueError, "binding must name one complete preset"):
            workflow.local_plan(self._lane_args(rotation="不存在的方案"))

    def test_embedded_arm_benchmark_and_runtime_load_team(self):
        from contextlib import chdir
        from importlib.util import module_from_spec, spec_from_file_location

        cli = self.root / "mcp_cli.py"
        cli.touch()
        for name in ("mcp_focus.py", "mcp_config.py", "mcp_close.py"):
            (self.root / name).touch()
        args = self._lane_args()
        args.cli = cli
        args.expected_pid = 42
        args.expected_latest = "."
        ready = dict(
            pid=42, ready_for_baseline=True, mcp_reachable=True, idle=True,
            latest_run=None, runs={"latest_run": None},
            connection={"pid": 42}, input_permissions={"ready": True},
            capture_ready=True, cached=False, submitted=False,
        )
        submitted = []

        def fake(_, op, *options):
            if op != "run-task":
                return ready
            submitted.append(Path(options[0]).read_text("utf8"))
            return {"run_id": "run123"}

        with patch.object(workflow, "mcp", side_effect=fake):
            args.expected_plan = workflow.submit(args)["plan_id"]
            args.execute = True
            plan = workflow.submit(args)

        tmp_script = self.root / "compiled_lane.py"
        tmp_script.write_text(submitted[0], encoding="utf8")

        class BaseHost:
            executor = SimpleNamespace(paused=False, current_job=None)
            def _load_team(self, count):
                return [("super", count)]
            def _check_station_team(self):
                return True

        manager = Mock()
        manager.get_team_selection.return_value = {"fixed_slots": [], "auto_match": False}
        manager.get_team_presets.return_value = self.db["team_presets"]
        manager.get_all_characters.return_value = self.db["characters"]
        impl_classes = {}
        char_modules = {}
        for base_name in ("Zero", "Jiuyuan", "Hotori", "Nanally"):
            mod_name = f"src.char.{base_name}"
            base_mod = SimpleNamespace(**{base_name: type(base_name, (), {})})
            char_modules[mod_name] = base_mod
        for row in plan["teams"]["上行线"]:
            stem = row["impl_id"].split("/", 1)[1]
            path = self.ext / "zjhn11" / f"{stem}.py"
            spec = spec_from_file_location(f"fixture_zjhn11_{stem}", path)
            mod = module_from_spec(spec)
            for base_name in ("Zero", "Jiuyuan", "Hotori", "Nanally"):
                setattr(mod, base_name, getattr(char_modules[f"src.char.{base_name}"], base_name))
            spec.loader.exec_module(mod)
            char_modules[spec.name] = mod
            impl_classes[row["impl_id"]] = getattr(mod, row["class"])

        identified_seq = [("cid_z", 0.99), ("cid_j", 0.99), ("cid_h", 0.99), ("cid_n", 0.99)]
        factory = SimpleNamespace(
            get_char_implementation_class=impl_classes.get,
            get_char_feature_by_pos=lambda task, index, frame=None, scale_box=1.1: (index, None, None),
            identify_char=lambda task, mgr, crop, prev: identified_seq[crop],
            get_char_by_id=lambda task, index, cid, conf, impl_id=None: (index, cid, conf, impl_id),
        )
        realm = Mock()
        realm.TracklessRealmTask = BaseHost
        realm.KEEP_SUPPLY = "保持现状"
        realm.ROUTE_SPECIAL = "限时环线"
        realm.TERMINAL_ROWS = {"上行线": 300}
        modules = {
            **char_modules,
            "ok": SimpleNamespace(safe_get=lambda seq, idx: seq[idx] if 0 <= idx < len(seq) else None),
            "src.char.core.CharFactory": factory,
            "src.char.custom.CustomCharManager": SimpleNamespace(CustomCharManager=lambda: manager),
            "src.events": Mock(),
            "src.sound_trigger.SoundCombatContext": Mock(),
            "src.tasks.NTEOneTimeTask": Mock(),
            "ok_import.trackless_realm.trackless_realm": realm,
        }
        import runpy

        with chdir(self.root), patch.dict(sys.modules, modules):
            ns = runpy.run_path(str(tmp_script))
            task = ns["Task"]()
            task.frame = object()
            task.chars = []
            task._target = task._rotation_line = "上行线"
            ns["arm_benchmark"](task, ns["BENCHMARK_PLAN"])
            self.assertEqual(
                task._benchmark_overrides["上行线"],
                plan["selections"]["上行线"]["overrides"],
            )
            loaded = task._load_team(4)
            self.assertEqual(
                loaded,
                [
                    (0, "cid_z", 0.99, "external:zjhn11/zero"),
                    (1, "cid_j", 0.99, "external:zjhn11/jiuyuan"),
                    (2, "cid_h", 0.99, "external:zjhn11/hotori"),
                    (3, "cid_n", 0.99, "external:zjhn11/nanally"),
                ],
            )
            identified_seq = [("cid_j", 0.99), ("cid_z", 0.99), ("cid_h", 0.99), ("cid_n", 0.99)]
            with self.assertRaisesRegex(RuntimeError, "in-game lane roster"):
                task._load_team(4)
            identified_seq = [("cid_z", 0.99), ("cid_j", 0.99), ("cid_h", 0.99), ("cid_ni", 0.99)]
            with self.assertRaisesRegex(RuntimeError, "in-game lane roster"):
                task._load_team(4)
            identified_seq = [("cid_z", 0.99), ("cid_j", 0.99), ("cid_h", 0.99), ("cid_n", 0.99)]
            manager.get_team_selection.return_value = {"fixed_slots": [{"char_id": "cid_z"}], "auto_match": False}
            with self.assertRaisesRegex(RuntimeError, "fixed team"):
                task._load_team(4)
            manager.get_team_selection.return_value = {"fixed_slots": [], "auto_match": False}
            task._benchmark_overrides = {}
            self.assertEqual(task._load_team(4), [("super", 4)])
