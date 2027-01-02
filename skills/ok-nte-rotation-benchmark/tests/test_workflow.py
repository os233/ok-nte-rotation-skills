import io
import json
import os
import runpy
import sys
import tempfile
import unittest
from contextlib import chdir, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import workflow as wf  # noqa: E402


class Workflow(unittest.TestCase):
    def test_fixed_team_blocks_every_mode_before_mcp(self):
        self.db.write_text('{"team_presets":[{"is_fixed":true}]}')
        self.args.reset_lane = None
        with (patch.object(wf, "mcp") as mcp,
              patch.object(wf, "lane_plugin", return_value=("1.0.20", "sha"))):
            for mode in ("upper", "full", "lane"):
                self.args.mode = mode
                self.args.station = 11 if mode != "lane" else None
                self.args.upper = 2 if mode != "lane" else None
                self.args.lower = 3 if mode == "full" else None
                with self.subTest(mode=mode), self.assertRaisesRegex(ValueError, "fixed team"):
                    wf.validate_plan(self.args)
            self.args.lane = "upper"
            with self.assertRaisesRegex(ValueError, "fixed team"):
                wf.lane_plan(self.args)
            mcp.assert_not_called()

    def test_no_fixed_team_status_or_invalid_binding_stops_before_mcp(self):
        with patch.object(wf, "mcp") as mcp:
            self.db.unlink()
            with self.assertRaisesRegex(ValueError, "database"):
                wf.validate_plan(self.args)
            self.db.write_text('{"team_presets":[{}]}')
            with self.assertRaisesRegex(ValueError, "fixed team"):
                wf.validate_plan(self.args)
            self.db.write_text('{"team_presets":[]}')
            cfg = self.root / "configs/TracklessRealmTask.json"
            cfg.write_text(json.dumps({"预设队伍6战斗轴": None}))
            with self.assertRaisesRegex(ValueError, "rotation"):
                wf.validate_plan(self.args)
            mcp.assert_not_called()

    def test_submission_keeps_only_selected_rotation_bindings(self):
        self.setup_plan()
        from test_benchmark_entries import load

        self.args.station, self.args.upper, self.args.lower = 11, 2, 3
        self.args.execute = True
        cfg = self.root / "configs/TracklessRealmTask.json"
        upper, lower = "预设队伍2战斗轴", "预设队伍3战斗轴"
        cfg.write_text(json.dumps({upper: "A", lower: "B", "预设队伍1战斗轴": "C",
                                   "领取奖励": True, "补给": 200}))
        original = cfg.read_bytes()
        entries = []

        def submit(args, op, *options):
            if op != "run-task":
                return self.ready
            entries.append(load(Path(options[0]))["Task"]())
            return {"run_id": "abc"}

        with patch.object(wf, "mcp", side_effect=submit):
            for mode in ("upper", "full"):
                self.args.mode = mode
                self.confirm()
                self.assertTrue(wf.submit(self.args)["submitted"])
                task = entries[-1]
                if mode == "upper":
                    self.assertEqual(tuple(task._rotation_rows()), ("上行线",))
                defaults = {upper: "未绑定", lower: "未绑定", "预设队伍1战斗轴": "未绑定",
                            "领取奖励": False, "补给": 0}
                task.default_config = defaults.copy()
                task.load_config()
                self.assertEqual(task.config, {**defaults, upper: "A",
                                               lower: "B" if mode == "full" else "未绑定"})
                self.assertEqual(task.default_config, defaults)
                task.default_config = {}
                with self.assertRaisesRegex(RuntimeError, "rotation"):
                    task.load_config()
        self.assertEqual(cfg.read_bytes(), original)

    def test_gui_submissions_run_with_their_own_plan_on_one_service(self):
        from importlib.util import module_from_spec, spec_from_file_location

        from rotation_fixture import install_fixture
        from test_benchmark_entries import Host, load

        db = install_fixture(self.root)
        self.args.cli.with_name("mcp_focus.py").write_text(
            "from contextlib import nullcontext\ndef monitor(task): return nullcontext()\n"
        )
        self.ready.update(latest_run=None, runs={"latest_run": None})
        manager = Mock()
        manager.get_team_selection.return_value = {"fixed_slots": [], "auto_match": False}
        manager.get_team_presets.return_value = db["team_presets"]
        manager.get_all_characters.return_value = db["characters"]
        implementations = {}
        modules = {
            "src.char.custom.CustomCharManager": SimpleNamespace(CustomCharManager=lambda: manager),
            "src.char.core.CharFactory": SimpleNamespace(get_char_implementation_class=implementations.get),
        }
        for path in (self.db.parent / "external_chars/team").glob("*.py"):
            spec = spec_from_file_location("fixture_" + path.stem, path)
            module = module_from_spec(spec)
            module.BaseChar = object
            modules[spec.name] = module
            spec.loader.exec_module(module)
            implementations["external:team/" + path.stem] = getattr(module, path.stem.upper())

        entries = []

        def service(args, op, *options):
            if op != "run-task":
                return self.ready
            self.assertEqual(options[1:], ("--expected-pid", "4", "--expected-latest",
                                           wf.latest_id(self.ready)))
            entries.append(load(Path(options[0]))["Task"]())
            latest = {"run_id": f"job{len(entries)}", "status": "succeeded"}
            self.ready["latest_run"] = self.ready["runs"]["latest_run"] = latest
            return latest

        class ReachedStation(Exception):
            pass

        with (chdir(self.root), patch.dict(os.environ, clear=True), patch.dict(sys.modules, modules),
              patch.object(wf, "mcp", side_effect=service), patch.object(Host, "_run_terminal", create=True)):
            for mode, station, upper, lower in (
                ("upper", 11, 2, None), ("upper", 7, 5, 1), ("full", 8, 4, 6),
            ):
                args = self.args
                args.mode, args.station, args.upper, args.lower = mode, station, upper, lower
                cfg = {f"预设队伍{upper}战斗轴": "A"}
                if mode == "full":
                    cfg[f"预设队伍{lower}战斗轴"] = "B"
                (self.root / "configs/TracklessRealmTask.json").write_text(json.dumps(cfg))
                args.expected_latest = None
                self.confirm()
                submitted = wf.submit(args)
                self.assertEqual(submitted["plan_id"], args.expected_plan)
                task = entries[-1]
                task.config = {}
                task.CONF_ROUTE, task.CONF_UPPER_TEAM, task.CONF_LOWER_TEAM = "route", "upper", "lower"
                task.COMBAT_MAX_TIME = task.STATION_MAX_SECONDS = 600
                for name in ("_check_station_team", "leave_station_if_inside", "_ensure_sound_ready",
                             "start_rounds", "_reset_combat_state", "ensure_route_panel", "select_route"):
                    setattr(task, name, Mock())

                observed = []

                def station_call(route, number, first, current=task, captured=observed):
                    captured.append((route, number, first, current.config.copy()))
                    raise ReachedStation

                task.run_station = station_call
                with self.assertRaises(ReachedStation):
                    task.run()
                config = {"route": "special", "upper": upper}
                if lower is not None:
                    config["lower"] = lower
                self.assertEqual(observed, [("special", station, True, config)])
                self.assertEqual(task._benchmark_teams, submitted["teams"])
                self.assertEqual(task.config, {})
                self.assertFalse(os.environ)
                with patch.dict(os.environ, OK_NTE_BENCH_STATION="9"), self.assertRaises(ValueError):
                    task.run()
                task.leave_station_if_inside.assert_called_once()
                with self.assertRaisesRegex(ValueError, "records changed"):
                    wf.submit(args)
            self.assertEqual(len(entries), 3)

    def test_incompatible_installed_loader_blocks_before_mcp(self):
        self.args.station = 11
        host = self.root / "src/combat/BaseCombatTask.py"
        plugin = self.root / "ok_import/trackless_realm/trackless_realm.py"
        for path in (host, plugin):
            path.parent.mkdir(parents=True)
        host.write_text("class BaseCombatTask:\n    def _load_team(self, count): pass\n")
        plugin.write_text("class Task:\n    def _do_load_char(self, index, fixed): pass\n"
                          "    # def _load_team(self, count): pass\n"
                          "    def helper(self):\n        def _load_team(self, count): pass\n")
        with self.assertRaisesRegex(ValueError, "_load_team"):
            wf.validate_plan(self.args)
        plugin.write_text("class Task:\n    def _load_team(self, count): pass\n")
        wf.validate_plan(self.args)
        plugin.write_text("class Task(")
        with self.assertRaisesRegex(ValueError, "cannot check installed loader"):
            wf.validate_plan(self.args)

    def test_legacy_loader_with_unbound_automatic_team(self):
        self.args.station = 11
        host = self.root / "src/combat/BaseCombatTask.py"
        plugin = self.root / "ok_import/trackless_realm/trackless_realm.py"
        db = self.root / "user_data/custom_chars/db.json"
        config = self.root / "configs/TracklessRealmTask.json"
        for path in (host, plugin):
            path.parent.mkdir(parents=True)
        host.write_text("class BaseCombatTask:\n    def _load_team(self, count): pass\n")
        plugin.write_text("class Task:\n    def _do_load_char(self, index, fixed): pass\n")
        settings = {"auto_match_team": True, "team_presets": [{"is_fixed": False}],
                    "characters": {"a": {"feature_ids": [1]}}}
        db.write_text(json.dumps(settings))
        config.write_text(json.dumps({"预设队伍2战斗轴": "未绑定"}))
        wf.validate_plan(self.args)
        for edits in ({"auto_match_team": False}, {"team_presets": [{"is_fixed": True}]},
                      {"characters": {}}, {"auto_match_team": "true"}):
            db.write_text(json.dumps({**settings, **edits}))
            error = "fixed team" if "team_presets" in edits else "_load_team"
            with self.assertRaisesRegex(ValueError, error):
                wf.validate_plan(self.args)
        db.write_text(json.dumps(settings))
        config.write_text(json.dumps({"预设队伍2战斗轴": "方案2"}))
        with self.assertRaisesRegex(ValueError, "_load_team"):
            wf.validate_plan(self.args)
        plugin.write_text("class Task:\n    if True:\n        def _load_team(self, count): pass\n"
                          "    else:\n        def _do_load_char(self, index, slots): pass\n")
        wf.validate_plan(self.args)

    def test_login_forwards_authorization_only_explicitly_and_checks_restore(self):
        args = ["--project", str(self.root), "--cli", str(self.root / "mcp_cli.py"),
                "login", "--launch-dir", str(self.root), "--ok-use-pid", "42"]
        for allow, borrowed, restored, code in ((False, False, True, 0), (False, True, True, 2),
                                                (True, True, True, 0), (True, True, False, 2)):
            reply = {"phase": "login", "next": "verify_hud", "submitted": False,
                     "borrowed": borrowed, "restored": restored}
            with (patch.object(wf, "mcp", return_value=reply) as call,
                  redirect_stdout(io.StringIO())):
                self.assertEqual(wf.main(args + (["--allow-foreground"] if allow else [])), code)
                self.assertEqual(call.call_count, 1)
                self.assertEqual(call.call_args.args[1], "login")
                self.assertEqual("--allow-foreground" in call.call_args.args, allow)

    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        for name in ("mcp_cli.py", "mcp_focus.py", "mcp_config.py", "mcp_close.py"):
            (self.root / name).touch()
        self.args = SimpleNamespace(
            project=self.root,
            cli=self.root / "mcp_cli.py",
            mode="upper",
            station=12,
            upper=6,
            lower=None,
            execute=False,
            check_only=False,
            run_id="one",
            timeout=10,
        )
        (self.root / "configs").mkdir()
        self.db = self.root / "user_data/custom_chars/db.json"
        self.db.parent.mkdir(parents=True)
        self.db.write_text('{"team_presets":[]}')
        self.auto = self.root / "configs/AutoCombatTask.json"
        self.auto.write_text('{"_enabled":false}')
        self.ready = {
            "mcp_reachable": True,
            "ready_for_baseline": True,
            "input_permissions": {"ready": True},
            "runs": {"latest_run": None},
            "idle": True,
            "connection": {"pid": 4},
            "capture_ready": True, "pid": 4, "cached": False, "submitted": False,
        }

    def test_team2_handoff_rejects_new_binding_and_same_name_code_change(self):
        from rotation_fixture import install_fixture

        args = self.args
        db = install_fixture(self.root)
        args.upper, args.station = 2, 11
        cfg = self.root / "configs/TracklessRealmTask.json"
        key = "预设队伍2战斗轴"
        cfg.write_text(json.dumps({key: "A"}))
        self.ready["latest_run"] = None
        submitted = []

        def fake(_, op, *options):
            if op == "run-task":
                submitted.append(Path(options[0]).read_text("utf8"))
                return {"run_id": "abc"}
            return self.ready

        with patch.object(wf, "mcp", side_effect=fake):
            check = wf.submit(args)
            args.execute = True
            args.expected_pid, args.expected_latest = check["pid"], check["latest_id"]
            args.expected_plan = check.get("plan_id")
            cfg.write_text(json.dumps({key: "创生队 零九伊娜自动轴"}))
            with self.assertRaises(ValueError):
                wf.submit(args)
            cfg.write_text(json.dumps({key: "A"}))
            source = self.db.parent / "external_chars/team/h.py"
            original = source.read_bytes()
            source.write_bytes(original.replace(b"return 1", b"return 2"))
            with self.assertRaises(ValueError):
                wf.submit(args)
            source.write_bytes(original)
            for changes in ({"station": 10}, {"upper": 3}, {"mode": "full", "lower": 3},
                            {"expected_plan": None}, {"expected_pid": None},
                            {"expected_latest": None}):
                with patch.dict(vars(args), changes), self.assertRaises(ValueError):
                    wf.submit(args)
            db["team_presets"][0]["slots"][2]["impl_id"] = "external:team/i"
            self.db.write_text(json.dumps(db))
            with self.assertRaises(ValueError):
                wf.submit(args)
            self.assertFalse(submitted)
            install_fixture(self.root)
            self.assertTrue(wf.submit(args)["submitted"])
            self.assertEqual(len(submitted), 1)
            self.assertIn("external:team/h", submitted[0])

    def test_lower_rotation_changes_only_block_full_handoff(self):
        self.setup_plan()
        args = self.args
        args.station, args.upper, args.lower = 11, 2, 3
        cfg = self.root / "configs/TracklessRealmTask.json"
        cfg.write_text(json.dumps({"预设队伍2战斗轴": "A", "预设队伍3战斗轴": "B"}))
        lower = self.db.parent / "external_chars/team/a.py"
        before = lower.read_bytes()
        submitted = []

        def fake(_, op, *options):
            if op == "run-task":
                submitted.append(op)
                return {"run_id": "abc"}
            return self.ready

        with patch.object(wf, "mcp", side_effect=fake):
            args.mode = "full"
            self.confirm()
            lower.write_bytes(before + b"\n")
            with self.assertRaisesRegex(ValueError, "changed preflight"):
                wf.submit(args)
            self.assertFalse(submitted)
            args.mode = "upper"
            self.confirm()
            lower.write_bytes(before)
            self.assertEqual(list(wf.submit(args)["teams"]), ["上行线"])
            self.assertEqual(submitted, ["run-task"])

    def test_unbound_auto_default_and_missing_evidence(self):
        self.setup_plan()
        args = self.args
        args.upper, args.station = 2, 11
        plan = wf.local_plan(args)
        self.assertFalse(plan["selections"]["上行线"]["overrides"])
        args.upper_version = "1.0.0"
        with self.assertRaisesRegex(ValueError, "non-default"):
            wf.local_plan(args)
        db = json.loads(self.db.read_bytes())
        db["auto_match_team"] = True
        db["team_presets"][0]["slots"].reverse()
        self.db.write_text(json.dumps(db))
        auto = wf.local_plan(args)
        self.assertEqual([r["char_id"] for r in auto["teams"]["上行线"]], list("ZJHN"))
        self.assertEqual(len(auto["selections"]["上行线"]["overrides"]), 4)
        args.upper_version = "1.0.1"
        with self.assertRaises(ValueError):
            wf.local_plan(args)
        args.upper_version = None
        for target in (None, list("ZJNN"), list("ZJ#N")):
            with patch.dict(vars(args), upper_roster=target), self.assertRaises(ValueError):
                wf.local_plan(args)
        (self.db.parent / "features/H.png").unlink()
        with self.assertRaisesRegex(ValueError, "portrait"):
            wf.local_plan(args)

    def test_explicit_binding_needs_targets_for_empty_character_ids(self):
        self.setup_plan()
        args = self.args
        args.station, args.upper = 11, 2
        db = json.loads(self.db.read_bytes())
        for slot in db["team_presets"][0]["slots"]:
            slot["char_id"] = ""
        self.db.write_text(json.dumps(db))
        cfg = self.root / "configs/TracklessRealmTask.json"
        cfg.write_text(json.dumps({"预设队伍2战斗轴": "A"}))
        self.assertEqual(len(wf.local_plan(args)["teams"]["上行线"]), 4)
        args.upper_roster = None
        with self.assertRaises(ValueError):
            wf.local_plan(args)

    def test_unverified_half_score_is_not_accepted(self):
        for rows in (None, [], self.sources("1.0.0")[:3]):
            with self.subTest(rows=rows):
                self.run_data(sources=rows)
                self.assertFalse(wf.review(self.root, ["one"])["accepted"])

    def setup_plan(self):
        from rotation_fixture import install_fixture

        install_fixture(self.root)
        self.ready["latest_run"] = None
        self.args.upper_roster = list("ZJHN")

    def confirm(self):
        self.args.execute = False
        check = wf.submit(self.args)
        self.args.expected_latest = check["latest_id"]
        self.args.expected_pid = check["pid"]
        self.args.expected_plan = check["plan_id"]
        self.args.execute = True

    def test_three_lanes_block_half_submission_before_mcp(self):
        path = self.root / "ok_import/trackless_realm/trackless_realm.py"
        path.parent.mkdir(parents=True)
        path.write_text("def _run_terminal(self, records): raise RuntimeError")
        with patch.object(wf, "mcp") as call:
            for operation in (wf.start, wf.submit):
                with self.assertRaisesRegex(ValueError, "terminal-plan"):
                    operation(self.args)
            call.assert_not_called()

    def test_terminal_review_requires_matching_audit_and_unique_ids(self):
        args = ["--project", str(self.root), "--cli", __file__, "terminal", "one"]
        invalid = {"scope": "local", "submitted": False, "runs": [{"run_id": "other"}]}
        with patch.object(wf, "mcp", return_value=invalid) as call, redirect_stdout(io.StringIO()):
            self.assertEqual(wf.main(args + ["one"]), 2)
            self.assertEqual(wf.main(args + ["../two"]), 2)
            call.assert_not_called()
            self.assertEqual(wf.main(args), 2)
            self.assertEqual(call.call_args.args[1:], ("audit", "one"))

    def test_terminal_plan_uses_only_pending_presets(self):
        cfg = self.root / "configs/TracklessRealmTask.json"
        cfg.write_text(json.dumps({"上行线预设队伍": 3, "下行线预设队伍": 2}))
        original = cfg.read_bytes()
        with patch.object(wf, "mcp") as call:
            def plan(*options):
                with redirect_stdout(io.StringIO()) as out:
                    rc = wf.main(["--project", str(self.root), "terminal-plan", *options])
                return rc, json.loads(out.getvalue())
            self.assertEqual(plan()[0], 2)
            self.assertEqual(plan("--upper", "4")[0], 0)
            rc, data = plan("--times", "00:44", "02:30", "-")
            self.assertEqual(rc, 0)
            self.assertEqual(data["pending"], ["中行线", "下行线"])
            self.assertEqual(data["presets"], {"上行线": 3, "中行线": 3, "下行线": 2})
            self.assertFalse(data["submitted"])
            self.assertEqual(plan("--times", "00:44", "02:60", "-")[0], 2)
            self.assertEqual(cfg.read_bytes(), original)
            cfg.write_text(json.dumps({"终点站沿用已有编队": True}))
            self.assertEqual(plan()[1]["presets"], {})
            self.assertEqual(plan("--middle", "1")[0], 2)
            self.assertEqual(plan("--times", "00:44", "02:13", "00:24")[1]["next"], "skip")
            call.assert_not_called()

    def test_terminal_replay_separates_attempt_from_saved_time_and_charge(self):
        from terminal import read_run

        d = self.root / "logs/mcp/demo"
        d.mkdir(parents=True)
        before = {"上行线": 44, "中行线": 133, "下行线": None}
        after = {**before, "下行线": 24}
        status = dict(run_id="demo", state="failed", result=None)
        audit = dict(run_id="demo", state="failed", wall_sec=99)
        log = "01:01:01.001 INFO Task:REAL12 version=1.0.12 before=" + str(before) + "\n"
        log += "01:01:02.001 INFO Task:REAL12 current="
        log += "SupplyPanel(name='a', balance=800, action='兑换')\n"
        log += "01:01:03.001 INFO Task:REAL12 supply button=790 reserved={'下行线': 200}\n"

        def check():
            (d / "status.json").write_text(json.dumps(status))
            (d / "run.log").write_text(log, encoding="utf8")
            return read_run(d, audit)

        self.assertIsNone(check()["balance_drop"])
        log += "01:01:04.001 INFO Task:REAL12 after action="
        log += "SupplyPanel(name='a', balance=600, action='使用')\n"
        self.assertEqual(check()["balance_drop"], 200)
        self.assertIsNone(check()["after"])
        log += "01:01:05.001 INFO Task:REAL12 loaded=下行线 active=下行线\n"
        log += "01:01:06.001 INFO Task:SEASON_COMBAT=51.313\n"
        log += "01:01:07.001 INFO Task:REAL12 after=" + str(after) + " charges={}\n"
        status.update(state="succeeded", result=str({"times": after}))
        audit.update(state="succeeded")
        row = check()
        self.assertEqual(row["after"]["下行线"], 24)
        self.assertEqual(row["combat_calls_sec"], [51.313])
        self.assertEqual(row["remaining_sec"], {"上行线": 256, "中行线": 167, "下行线": 276})
        self.assertEqual(row["wall_sec"], 99)
        self.assertEqual(row["changed"], ["下行线"])
        self.assertEqual(row["pending"], [])
        status["result"] = str({"times": before})
        with self.assertRaises(ValueError):
            check()
        status["result"] = str({"times": after})
        log = log.replace("'上行线': 44", "'上行线': 42", 1)
        with self.assertRaises(ValueError):
            check()
        status["run_id"] = "other"
        with self.assertRaises(ValueError):
            check()

    def test_itinerary_combines_local_audit_and_midnight_transfers(self):
        import subprocess

        def put(name, *, click=True, team=3, exited=True):
            d = self.root / "logs/mcp" / name
            d.mkdir(parents=True, exist_ok=True)
            status = {"run_id": name, "state": "succeeded",
                      "result": str({"completed": [1, 2], "exited_to_platform": exited})}
            (d / "status.json").write_text(json.dumps(status))
            log = [
                "23:59:40.000 INFO Task:开始轨外之境, 共 1 轮",
                "23:59:42.000 INFO Task:进入 限时环线 第1站",
                f"23:59:43.000 INFO Task:上行线 已套用预设队伍{team} (头像相似度)",
                "23:59:44.000 INFO Task:下行线 已套用预设队伍2 (头像相似度)",
                "23:59:46.000 INFO Task:ST123_COMBAT=2.000",
                "23:59:49.000 INFO Task:ST123_COMBAT=3.000",
                "23:59:50.000 INFO Task:ST123_CLEAR=1 sec=8.000",
                "23:59:51.000 INFO Task:浮游小姐寻路未推进, 短移重居中搜索",
                "23:59:52.000 INFO Task:门标贴边, 短移 a 回中后重新定位",
                "23:59:53.000 INFO FeatureSet:trackless_station_door_left match 210.00ms",
                "00:00:00.000 INFO Task:NPC 对话: 点击[去下一站]" if click else "private",
                "00:00:05.000 INFO Task:进入 限时环线 第2站",
                f"00:00:06.000 INFO Task:上行线 已套用预设队伍{team} (头像相似度)",
                "00:00:07.000 INFO Task:下行线 已套用预设队伍2 (头像相似度)",
                "00:00:08.000 INFO Task:ST123_COMBAT=1.000",
                "00:00:09.000 INFO Task:ST123_COMBAT=1.000",
                "00:00:10.000 INFO Task:ST123_CLEAR=2 sec=5.000",
                "00:00:15.100 INFO Task:已结束行程, 回到站台",
            ]
            (d / "run.log").write_text("\n".join(log), encoding="utf8")

        dest = self.root / "out"

        def compare(*extra, same=True):
            audit = {"scope": "local", "submitted": False, "same_source": same,
                     "runs": [{"run_id": n, "state": "succeeded", "counts": {"WARNING": 1},
                               "next": "inspect_alerts"} for n in ("one", "two")]}
            response = subprocess.CompletedProcess([], 2, json.dumps(audit).encode())
            with patch("workflow.subprocess.run", return_value=response) as call, \
                    redirect_stdout(io.StringIO()) as out:
                rc = wf.main(["--project", str(self.root), "--cli", __file__,
                              "itinerary", "one", "two", *extra])
            self.assertEqual(call.call_args.args[0][-3:], ["audit", "one", "two"])
            self.assertNotIn("private", out.getvalue())
            return rc, json.loads(out.getvalue())

        put("one")
        put("two", click=False)
        rc, data = compare("--output", str(dest))
        self.assertEqual(rc, 0)
        self.assertFalse(data["submitted"])
        self.assertFalse(data["versions_verified"])
        one, two = data["runs"]
        self.assertEqual(one["alert_counts"], {"WARNING": 1})
        self.assertEqual((one["wall_s"], one["combat_s"], one["npc_s"]), (35.1, 7, 10))
        self.assertEqual(one["transfers"][0]["load_s"], 5)
        self.assertEqual((one["recenter"], one["stalls"], one["match_ms"]), (1, 1, 210))
        self.assertEqual(two["transfer_s"], 15)
        self.assertIsNone(two["npc_s"])
        self.assertIsNone(two["delta"]["npc_s"])
        self.assertTrue((dest / "itinerary.csv").exists())
        self.assertTrue((dest / "itinerary.md").exists())
        self.assertNotEqual(compare("--output", str(dest))[0], 0)
        self.assertNotEqual(compare(same=False)[0], 0)
        self.assertNotEqual(compare(same=None)[0], 0)
        put("two")
        log = self.root / "logs/mcp/two/run.log"
        content = log.read_text(encoding="utf8")
        log.write_text(content.replace("23:59:51.000", "23:59:50.500 INFO Task:改用路线图直选下一站\n23:59:51.000"), encoding="utf8")
        self.assertEqual(compare()[1]["runs"][1]["transfers"][0]["reason"], "map_fallback")
        log.write_text(content.replace("ST123_CLEAR=1", "ST123_CLEAR=2"), encoding="utf8")
        self.assertNotEqual(compare()[0], 0)
        put("two", team=4)
        self.assertNotEqual(compare()[0], 0)
        put("two", exited=False)
        self.assertNotEqual(compare()[0], 0)

    def test_doctor_isolates_interpreters(self):
        for mode, modules, missing in (
            ("desktop", {"ok_use"}, ["Pillow"]),
            ("desktop", {"ok_use", "PIL"}, []),
            ("ocr", {"cv2", "numpy", "openvino"}, ["onnxocr-ppocrv6"]),
        ):
            with (
                patch("importlib.util.find_spec", side_effect=modules.__contains__),
                patch.object(wf, "mcp") as call,
                redirect_stdout(io.StringIO()) as out,
            ):
                rc = wf.main(["--project", str(self.root), "doctor", mode])
            self.assertEqual(rc, 2 if missing else 0)
            self.assertEqual(json.loads(out.getvalue())["missing"], missing)
            call.assert_not_called()

    def test_live_doctor_reports_missing_cli_and_host(self):
        with redirect_stdout(io.StringIO()) as out, patch.object(wf, "mcp") as call:
            rc = wf.main(["--project", str(self.root), "--cli", str(self.root / "absent"),
                          "doctor", "live"])
        self.assertEqual(rc, 2)
        data = json.loads(out.getvalue())
        self.assertIn("ok-use-ok-mcp-orchestration", data["missing"])
        self.assertIn("ok-nte", data["missing"])
        self.assertTrue(data["hints"])
        call.assert_not_called()

    def run_data(self, name="one", **overrides):
        folder = self.root / "logs/mcp" / name
        folder.mkdir(parents=True, exist_ok=True)
        data = {
            "mode": "upper",
            "status": "upper_cleared",
            "station": 12,
            "upper_team": 6,
            "exited_to_platform": True,
            "sound": "listening",
            "sound_actions": 2,
            "combat_timeout": 360,
            "poll_interval": 2,
            "elapsed_sec": 99,
            "hud_first": "09:59",
            "hud_last": "08:59",
            "hud_sample_count": 30,
            "loaded_chars": [[x, "rotation"] for x in "ABCD"],
        }
        from rotation_guard import rotation_id

        data.update(overrides)
        default = self.sources("1.0.0", "b" if name == "base" else "a")
        if data["mode"] == "full":
            default += self.sources("1.0.0")
        data.setdefault("sources", default)
        for i, row in enumerate(data["sources"] or []):
            row.update(char_id=str(i), impl_id="external:team/" + str(i))
        data["rotation_id"] = rotation_id(data, data["sources"])
        record = {"run_id": name, "state": "succeeded", "result": data}
        (folder / "status.json").write_text(json.dumps(record))
        (folder / "run.log").write_text(
            "INFO planner:planner action A -> A_skill, tags ['skill_action']\n"
            "INFO BENCH6 heavy start casts=2\nINFO Executing dodge\nINFO BENCH6 heavy end\n"
        )
        return folder

    def test_history_orders_filters_and_refuses_duplicate_or_mixed_runs(self):
        half = dict(hud_sample_count=9, sound_actions=2, elapsed_sec=21,
                    hud_first="09:59", hud_last="09:30",
                    loaded_chars=[[x, "rotation"] for x in "ABCD"])
        for name, stamp, team in [("b", 3, 2), ("other", 2, 1), ("a", 1, 2)]:
            folder = self.run_data(
                name, mode="full", status="station_cleared", upper_team=team, lower_team=6,
                upper=half, lower=dict(half, hud_first="09:29", hud_last="08:00"), exit_sec=10,
            )
            status = folder / "status.json"
            data = json.loads(status.read_text())
            data.update(created_at=stamp, finished_at=stamp + 50 + stamp)
            status.write_text(json.dumps(data))

        def invoke(*args):
            with redirect_stdout(io.StringIO()) as buf, patch.object(wf, "mcp") as call:
                rc = wf.main(["--project", str(self.root), "history", *args])
                call.assert_not_called()
            return rc, json.loads(buf.getvalue())

        dest = self.root / "out"
        rc, data = invoke("--latest", "2", "--station", "12", "--upper", "2", "--lower", "6",
                          "--output", str(dest))
        self.assertEqual(rc, 0, data)
        self.assertEqual([row["run_id"] for row in data["runs"]], ["a", "b"])
        self.assertEqual(data["runs"][1]["delta"]["wall_s"], 2)
        self.assertNotIn("upper_walks", data["stats"])
        self.assertFalse(data["versions_verified"])
        self.assertTrue((dest / "history.csv").exists())
        self.assertEqual(invoke("a", "--output", str(dest))[0], 2)
        self.assertEqual(invoke("a", "a")[0], 2)
        self.assertEqual(invoke("../bad")[0], 2)
        rc, mixed = invoke("a", "other", "absent")
        self.assertEqual(rc, 4)
        self.assertEqual(set(mixed["excluded"]), {"other", "absent"})
        self.assertEqual(mixed["stats"]["wall_s"]["n"], 1)
        rc, blocked = invoke("absent", "a", "b", "--vs-first")
        self.assertEqual(rc, 4)
        self.assertEqual(blocked["runs"], [])

    def test_upper_history_recovers_navigation_across_midnight(self):
        folder = self.run_data(lower_team=2)
        with (folder / "run.log").open("a", encoding="utf8") as log:
            log.write("""23:59:59.000 INFO Task:开始轨外之境
00:00:01.000 INFO Task:寻找幽灵号列车交互点
00:00:02.000 INFO wait_until timeout BaseNTETask.find_interac
00:00:03.000 INFO Task:已点击传送, 等待到达轨外之境站台
00:00:09.000 INFO Task:进入 限时环线 第12站
00:00:19.000 INFO Task:已点击开始挑战
00:00:25.000 INFO Task:走向波次触发点
00:00:26.000 INFO Task:load char success Hero
00:01:40.000 INFO Task:上行索敌时队伍界面不可见
00:01:42.000 ERROR CombatCheck:target_enemy failed
00:01:42.000 INFO BaseCombatTask:combat_once out of combat break
00:01:44.000 INFO Task:REACHED_LOWER_HALF=True
""")
        with redirect_stdout(io.StringIO()) as buf:
            rc = wf.main(["--project", str(self.root), "history", "one"])
        report = json.loads(buf.getvalue())
        self.assertEqual(rc, 0, report)
        row, = report["runs"]
        self.assertEqual((row["navigation_s"], row["formation_s"], row["load_s"]), (10, 10, 6))
        self.assertEqual((row["misses"], row["teleports"]), (1, 1))
        self.assertIn("hidden_first", row["observed"])
        self.assertEqual((row["recheck_s"], row["handoff_s"], row["target_failures"]), (2, 4, 1))
        self.assertIsNone(row["lower_fight_s"])
        self.assertTrue(row["notes"])

    def test_station_timeline_separates_recheck_from_handoff(self):
        from station_history import timeline

        folder = self.run_data()
        log = folder / "run.log"
        log.write_text(
            "23:59:58.000 INFO Task:进入半场: 上行线\n"
            "23:59:59.000 INFO Task:上行末波无敌人指示, 原地复核转场\n"
            "23:59:59.780 INFO BaseCombatTask:combat_once out of combat break 提前复核\n"
            "00:00:03.801 INFO Task:进入半场: 下行线\n"
            "00:00:04.000 INFO Task:走向波次触发点\n"
            "00:00:06.000 INFO Task:load char success Nitsa\n"
            "00:00:07.000 INFO Task:走向波次触发点\n"
            "00:00:08.000 INFO BaseCombatTask:索敌期间确认成绩弹窗\n"
            "00:00:08.150 INFO Task:检测到覆盖成绩确认弹窗, 点击[确认]\n"
            "00:00:08.300 INFO Task:left_click 确认 (1, 2)\n", encoding="utf8"
        )
        row = timeline(log)
        self.assertEqual(row["recheck_s"], 0.78)
        self.assertEqual(row["handoff_s"], 4.801)
        self.assertEqual(row["post_combat_s"], 4.021)
        self.assertEqual(row["lower_walks"], 1)
        self.assertEqual(row["first_click_s"], 0.3)
        self.assertIsNone(row["lower_recoveries"])
        self.assertNotIn("hidden_first", row["observed"])

    def test_history_recognizes_same_half_navigation_rechecks_only_before_combat(self):
        from station_history import timeline

        log = self.root / "run.log"
        start = "12:00:01.000 INFO Task:进入半场: 上行线\n"
        popup = "12:00:02.000 INFO Task:检测到 buff 介绍弹窗\n"
        again = "12:00:03.000 INFO Task:进入半场: 上行线\n"
        loaded = "12:00:04.000 INFO Task:load char success A\n"
        wave = "12:00:05.000 INFO Task:停止寻路: 波次复核\n"
        marker = "12:00:06.000 INFO Task:进入半场: 上行线\n"
        log.write_text(start + popup + again + loaded + wave + marker, encoding="utf8")
        row = timeline(log)
        self.assertFalse(row["ambiguous"])
        self.assertEqual(row["upper_load_s"], 3.0)
        combat = "12:00:04.500 INFO BaseCombatTask:combat session started\n"
        for repeated in (start + again, start + combat + wave + marker,
                         start + again.replace("上行线", "下行线") + wave + marker):
            log.write_text(repeated, encoding="utf8")
            self.assertTrue(timeline(log)["ambiguous"])

    def test_monitor_wraps_all_temporary_entries_and_restores_on_failure(self):
        monitor = self.root / "mcp_focus.py"
        monitor.write_text(
            "from contextlib import contextmanager\n@contextmanager\n"
            "def monitor(task):\n    task.active = True\n    try: yield\n"
            "    finally: task.active = False\n"
        )
        for name in ("run_terminal_lane.py", "run_upper_benchmark.py",
                     "run_full_station_benchmark.py"):
            source = (ROOT / "scripts" / name).read_text(encoding="utf8")
            compile(wf.monitored_entry(source, self.args.cli), name, "exec")
        source = ("from pathlib import Path\nimport hashlib\nclass Task:\n"
                  "    def run(self):\n        assert self.active\n"
                  "        raise RuntimeError('test failure')\n")
        entry = self.root / "monitored.py"
        entry.write_text(wf.monitored_entry(source, self.args.cli), encoding="utf-8")
        scope = runpy.run_path(str(entry))
        task = scope["Task"]()
        with self.assertRaisesRegex(RuntimeError, "test failure"):
            task.run()
        self.assertFalse(task.active)
        monitor.write_text("")
        with self.assertRaisesRegex(RuntimeError, "module changed"):
            task.run()

    def test_long_result_survives_host_limit_and_rejects_wrong_evidence(self):
        folder = self.run_data(padding="x" * 3000)
        record = json.loads((folder / "status.json").read_bytes())
        (self.root / "mcp_focus.py").write_text(
            "from contextlib import nullcontext\ndef monitor(task): return nullcontext()"
        )
        source = ("from pathlib import Path\nimport hashlib\nclass Task:\n"
                  "    def run(self):\n        return self.result\n")
        entry = self.root / "entry.py"
        entry.write_text(wf.monitored_entry(source, self.args.cli), encoding="utf8")
        task = runpy.run_path(str(entry))["Task"]()
        task.executor = SimpleNamespace(current_job=SimpleNamespace(owner="mcp:one"))
        task.result = record["result"]
        with chdir(self.root):
            receipt = task.run()
        self.assertLess(len(repr(receipt)), 2000)
        record["result"] = repr(task.result)[:2000]
        (folder / "status.json").write_text(json.dumps(record))
        truncated = wf.review(self.root, ["one"])
        self.assertFalse(truncated["accepted"])
        self.assertTrue(truncated["runs"][0]["result_truncated"])
        record["result"] = repr(receipt)[:2000]
        (folder / "status.json").write_text(json.dumps(record))
        self.assertTrue(wf.review(self.root, ["one"])["accepted"])
        self.assertEqual(wf.summarize(folder)["sources"], task.result["sources"])
        record["result"] = repr({**receipt, "run_id": "other"})
        (folder / "status.json").write_text(json.dumps(record))
        with self.assertRaisesRegex(ValueError, "ID mismatch"):
            wf.summarize(folder)
        record["result"] = repr(receipt)
        (folder / "status.json").write_text(json.dumps(record))
        (folder / "benchmark.json").write_bytes(b"{}")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            wf.summarize(folder)
        (folder / "benchmark.json").unlink()
        with self.assertRaises(FileNotFoundError):
            wf.summarize(folder)

    def test_lane_start_keeps_protection_and_does_not_pass_half_presets(self):
        args = ["--project", str(self.root), "--cli", str(self.args.cli),
                "start", "--mode", "lane"]
        response = {**self.ready, "state": "idle", "started": True,
                    "protected_configs": ["devices.json"]}
        with (patch.object(wf, "lane_plugin", return_value=("1.0.17", "sha")),
              patch.object(wf, "mcp", side_effect=[response, self.ready]) as call,
              redirect_stdout(io.StringIO()) as out):
            self.assertEqual(wf.main(args), 0)
            data = json.loads(out.getvalue())
            self.assertFalse(data["settings_applied"])
            self.assertEqual(data["protected_configs"], ["devices.json"])
            self.assertEqual(call.call_args_list[0].kwargs["environment"], {})
            self.assertEqual([c.args[1] for c in call.call_args_list], ["start", "warmup"])
        with patch.object(wf, "mcp") as call, redirect_stdout(io.StringIO()):
            self.assertEqual(wf.main([*args, "--upper", "1"]), 2)
            call.assert_not_called()

    def test_close_checks_handoff_and_preserves_config_errors(self):
        self.args.expected_pid = 4
        self.args.expected_latest = "job"
        ok = {"closed": True, "submitted": False, "pid": 4, "via": "ok-use",
              "launcher_elevated": True, "closer_elevated": True,
              "configs": {"devices.json": "restored"}}
        for receipt, code in [(ok, 0), (dict(ok, pid=5), 2), (dict(ok, closer_elevated=False), 2),
                              (dict(ok, configs={"devices.json": "conflict"}), 2),
                              ({"closed": None, "reason": "close_unconfirmed"}, 2)]:
            with patch.object(wf, "mcp", return_value=receipt) as call:
                result, rc = wf.close_session(self.args)
                self.assertEqual(rc, code)
                self.assertEqual(result["closed"], receipt["closed"])
                call.assert_called_once_with(self.args, "close", "--expected-pid", "4",
                                             "--expected-latest", "job")

    def test_close_requires_a_result_for_each_protected_file(self):
        self.args.expected_pid = 4
        self.args.expected_latest = "one"
        directory = self.root / "logs/mcp"
        directory.mkdir(parents=True)
        files = {"devices.json": {}, "TracklessRealmTask.json": {}}
        (directory / ".started.json").write_text(json.dumps(
            {"pid": 4, "config_guard": {"files": files}}
        ))
        receipt = {"closed": True, "submitted": False, "pid": 4, "launcher_elevated": False,
                   "closer_elevated": False, "configs": {"devices.json": "unchanged"}}
        with patch.object(wf, "mcp", return_value=receipt):
            result, code = wf.close_session(self.args)
            self.assertEqual(code, 2)
            self.assertTrue(result["closed"])
            self.assertEqual(result["next"], "verify_config")
            receipt["configs"]["TracklessRealmTask.json"] = "restored"
            self.assertEqual(wf.close_session(self.args)[1], 0)

    def test_focus_only_reads_the_requested_run(self):
        self.run_data()
        with patch.object(wf, "mcp") as call:
            self.assertFalse(wf.focus_report(self.args, "one")["available"])
            call.assert_not_called()
        folder = self.root / "logs/mcp/one"
        (folder / "focus").mkdir()
        for rid in ("one", "other"):
            report = {"scope": "local", "submitted": False,
                      "rows": [{"run_id": rid, "activations": 2}]}
            with patch.object(wf, "mcp", return_value=report) as call:
                self.assertEqual(wf.focus_report(self.args, "one")["available"], rid == "one")
                call.assert_called_once_with(self.args, "focus-report", str(folder))

    def test_resume_reports_event_only_even_when_battle_fails(self):
        self.run_data()
        (self.root / "logs/mcp/one/focus").mkdir()
        row = {"run_id": "one", "game_events": 1, "game_samples": 0, "event_only": True}
        report = {"scope": "local", "submitted": False, "rows": [row]}
        wait = {"run_id": "one", "status": "failed"}
        with patch.object(wf, "mcp", side_effect=[wait, self.ready, report]):
            result, code = wf.resume(self.args)
        self.assertEqual(code, 4)
        self.assertTrue(result["focus"]["event_only"])
        self.assertFalse(result["accepted"])

    def test_start_checks_target_before_warmup(self):
        self.args.wait_ready = 45
        self.args.poll_interval = 2
        self.args.combat_timeout = 360
        denied = {"submitted": False, "started": False, "error": "launcher_permission_mismatch",
                  "next": "use_authorized_elevated_launcher"}
        planned = {"submitted": False, "started": False, "state": "planned", "next": "start_here"}
        online = {"submitted": False, "idle": True, "pid": 12, "started": False}
        for check_only, result, code in (
            (True, planned, 0), (False, denied, 2), (True, denied, 2),
            (True, {**online, "input_permissions": {"ready": True}}, 0),
            (False, online, 2), (False, {**online, "input_permissions": {"ready": False}}, 2),
        ):
            self.args.check_only = check_only
            with self.subTest(result=result), patch.object(wf, "mcp", return_value=result) as call:
                data, rc = wf.start(self.args)
                self.assertEqual(rc, code)
                self.assertFalse(data["submitted"])
                call.assert_called_once()
                command = call.call_args.args
                self.assertEqual(command[command.index("--target-exe") + 1], "HTGame.exe")
                self.assertEqual("--check-only" in command, check_only)
                if "next" in result:
                    self.assertEqual(data["next"], result["next"])

    def test_authorized_reuse_only_on_real_start(self):
        args = ["--project", str(self.root), "--cli", str(self.args.cli), "start",
                "--mode", "upper", "--station", "10", "--upper", "5", "--reuse-ok-use"]
        denied = {"submitted": False, "started": False, "error": "authorized_ok_use_unavailable"}
        for preview in (True, False):
            with patch.object(wf, "mcp", return_value=denied) as call, redirect_stdout(io.StringIO()):
                self.assertEqual(wf.main(args + (["--check-only"] if preview else [])), 2)
                call.assert_called_once()
                self.assertEqual("--reuse-ok-use" in call.call_args.args, not preview)
                self.assertEqual(call.call_args.kwargs["environment"]["OK_NTE_BENCH_UPPER_TEAM"], "5")
        ready = {**self.ready, "state": "idle", "started": True, "via": "ok-use",
                 "start_receipt": "matched", "target_pid": 55, "launcher_elevated": True,
                 "input_permissions": {"ready": True, "target_pid": 55}}
        for changed in ({"start_receipt": "missing"}, {"target_pid": 56}, {"launcher_elevated": False}):
            with (patch.object(wf, "mcp", return_value={**ready, **changed}) as call,
                  redirect_stdout(io.StringIO()) as out):
                self.assertEqual(wf.main(args), 2)
                self.assertEqual(json.loads(out.getvalue())["next"], "guide")
                call.assert_called_once()
        with patch.object(wf, "mcp", side_effect=[ready, self.ready]) as call, redirect_stdout(io.StringIO()):
            self.assertEqual(wf.main(args), 0)
            self.assertEqual([c.args[1] for c in call.call_args_list], ["start", "warmup"])
            self.assertNotIn("--reuse-ok-use", call.call_args.args)

    def test_service_environment_only_for_start(self):
        self.args.wait_ready = 45
        self.args.poll_interval = 2
        self.args.combat_timeout = 360
        for launched in (True, False):
            ready = {"pid": 12, "started": launched, "idle": True, "submitted": False,
                     "state": "idle", "input_permissions": {"ready": True}}
            frame = dict(self.ready, pid=12)
            with patch.object(wf, "mcp", side_effect=[ready, frame]) as call:
                data, rc = wf.start(self.args)
                self.assertEqual(rc, 0)
                self.assertIs(data["settings_applied"], launched)
                self.assertFalse(data["submitted"])
                self.assertTrue(data["capture_ready"])
                self.assertEqual(call.call_args.args[1], "warmup")
                env = call.call_args_list[0].kwargs["environment"]
                self.assertEqual(env["OK_NTE_BENCH_UPPER_TEAM"], "6")
                self.assertEqual(env["OK_NTE_BENCH_LOWER_TEAM"], "")
                self.assertEqual(env["OK_NTE_BENCH_ALLOW_LEAVE_STATION"], "0")
        self.auto.write_text('{"_enabled":true}')
        with patch.object(wf, "mcp") as call, self.assertRaises(ValueError):
            wf.start(self.args)
        call.assert_not_called()

    def test_distinguish_timeout_revive_and_device_failures(self):
        path = self.run_data() / "run.log"
        with path.open("a") as stream:
            stream.write(
                "INFO Nitsa:mark dead switch char timeout 10s\n"
                "INFO planner switch_next_char (x) detected by active health change\n"
                "INFO planner switch_next_char (x) detected by char index fallback\n"
            )
        report = wf.review(self.root, ["one"])
        self.assertEqual(report["inspect_ids"], ["one"])
        details = report["runs"][0]["diagnostics"]
        self.assertEqual(details["alerts"], {"switch_timeout": 1})
        self.assertEqual(details["switches"], {"health_change": 1, "index_fallback": 1})
        with path.open("a") as stream:
            stream.write(
                "INFO A:mark dead not in team while revive confirm is visible\n"
                "ERROR PostMessage failed for message 0x100: (5, 'PostMessage')\n"
                "RuntimeError: Selected capture method is not supported by the game\n"
            )
        alerts = wf.review(self.root, ["one"])["runs"][0]["diagnostics"]["alerts"]
        for key in ("revive_prompt", "input_access_denied", "capture_unsupported"):
            self.assertEqual(alerts[key], 1)

    def test_team5_evidence(self):
        folder = self.run_data(upper_team=5)
        (folder / "run.log").write_text(
            "BENCH5 chain end casts=1 reason=gap_timeout normals=6 q1=True\n"
            "BENCH5 chain end casts=3 reason=chain_timeout normals=5 q1=True\n"
            "BENCH5 heavy start casts=3\nExecuting dodge\nBENCH5 heavy end\nExecuting dodge\n"
            "BENCH5 chain end casts=2 reason=chain_timeout\n"
        )
        data = wf.summarize(folder)
        self.assertEqual(data["heavy"]["dodges_during_hold"], 1)
        self.assertEqual(data["chains"]["second_e"], 2)
        self.assertEqual(data["chains"]["instrumented"], 2)
        self.assertEqual(data["chains"]["with_normals"], 2)
        self.assertEqual(data["chains"]["second_e_after_normals"], 1)

    def test_diagnostic_never_votes_on_speed(self):
        self.run_data("base")
        self.run_data("normal")
        folder = self.run_data("probe", hud_last="08:44")
        with (folder / "run.log").open("a") as stream:
            stream.write("BENCH6 third_age=0.281 prehold_wait=0.519\n")
            stream.write("BENCH6 diagnostic mask Q ready=None\n")
            stream.write("BENCH6 no_q consumed=True\nBENCH6 no_q consumed=False\n")
        report = wf.review(self.root, ["normal", "probe"], "base")
        self.assertEqual(report["diagnostic_ids"], ["probe"])
        self.assertEqual(report["hud"]["count"], 1)
        self.assertEqual(report["rollback_ids"], [])
        self.assertEqual(report["recommendation"], "repeat")
        evidence = report["runs"][-1]["handoff"]
        self.assertEqual(evidence["prehold_wait"], [0.519])
        self.assertEqual((evidence["consumed"], evidence["timeout"]), (1, 1))
        self.assertIsNone(report["runs"][0]["handoff"])
        self.run_data("other", upper_team=5)
        mixed = wf.review(self.root, ["probe", "other"])
        self.assertTrue(mixed["accepted"])
        self.assertEqual(mixed["hud"]["count"], 1)
        only = wf.review(self.root, ["probe"], "base")
        self.assertEqual(only["recommendation"], "diagnostic_only")
        self.assertNotIn("hud", only)
        self.assertFalse(wf.review(self.root, ["normal"], "probe")["accepted"])

    def test_explicit_diagnostic_and_pid_guard(self):
        self.run_data()
        self.assertEqual(wf.review(self.root, ["one"], diagnostic=True)["diagnostic_ids"], ["one"])
        self.args.execute = True
        self.args.expected_pid = 42
        with patch.object(wf, "preflight", return_value={"pid": 43}), patch.object(wf, "mcp") as m:
            with self.assertRaisesRegex(ValueError, "instance"):
                wf.submit(self.args)
            m.assert_not_called()

    def test_cli_handoff_rejection_is_not_retried(self):
        self.args.cli = self.root / "mcp_cli.py"
        with patch.object(wf.subprocess, "run") as run:
            run.return_value.returncode = 2
            run.return_value.stdout = b'{"reason":"handoff_mismatch","submitted":false}'
            with self.assertRaisesRegex(ValueError, "handoff_mismatch"):
                wf.mcp(self.args, "run-task", "task.py")
            run.assert_called_once()

    def test_new_terminal_record_blocks_reused_handoff(self):
        self.setup_plan()
        self.args.execute = True
        self.args.expected_latest = "old"
        current = dict(self.ready, latest_run={"run_id": "new", "status": "succeeded"})
        with patch.object(wf, "mcp", return_value=current) as call:
            with self.assertRaisesRegex(ValueError, "records changed"):
                wf.submit(self.args)
            self.assertNotIn("run-task", [c.args[1] for c in call.call_args_list])

    def test_cooldown_and_tail_evidence(self):
        path = self.run_data() / "run.log"
        path.write_text(
            "BENCH6 cooldown_samples=0\nBENCH6 cooldown_samples=6\n"
            "BENCH6 third_flash=cooldown\n"
            "BENCH6 1.0.19 E sent=True keys=18 total=6.734 freeze=0.000\n"
            "BENCH6 1.0.19 E sent=False keys=0 total=0.250 freeze=0.125\n"
            "BENCH6 diagnostic mask Q ready=True\nBENCH6 no_q tail=confirmed\n"
            "BENCH6 diagnostic mask Q ready=None\nBENCH6 no_q consumed=False\n"
        )
        data = wf.summarize(path.parent)
        evidence = data["handoff"]
        self.assertEqual(evidence["cooldown_samples"], [0, 6])
        self.assertEqual(evidence["cooldown_flash"], 1)
        self.assertEqual(evidence.get("tail_confirmed", 0), 1)
        self.assertEqual(evidence["timeout"], 1)
        self.assertEqual(evidence["masked_q_ready"], [True, None])
        self.assertEqual(data["e_calls"]["count"], 2)
        self.assertEqual(data["e_calls"]["longest"]["keys"], 18)
        self.assertEqual(data["e_calls"]["longest"]["total"], 6.734)
        self.assertEqual(data["e_calls"]["longest"]["freeze"], 0)
        self.assertEqual(data["e_calls"]["failed"], 1)
        path.write_text("BENCH6 no_q tail=confirmed\n")
        data = wf.summarize(path.parent)
        self.assertIsNone(data["e_calls"])
        self.assertIsNone(data["handoff"]["cooldown_samples"])
        self.assertFalse(data["diagnostic"])

    @staticmethod
    def sources(version, digest="a", chars="ABCD"):
        return [{"class": name, "version": version, "sha256": digest * 64} for name in chars]

    def test_review_separates_equal_version_different_code_and_repeated_code(self):
        self.run_data("base", sources=self.sources("1.0.0"))
        self.run_data("first", sources=self.sources("1.0.1"), hud_last="09:05")
        self.run_data("repeat", sources=self.sources("1.0.1"), hud_last="09:03")
        self.run_data("slow", sources=self.sources("1.0.1", "b"), hud_last="08:54")
        self.run_data("probe", sources=self.sources("1.0.2"))
        with (self.root / "logs/mcp/probe/run.log").open("a") as stream:
            stream.write("BENCH_DIAGNOSTIC=True\n")
        report = wf.review(self.root, ["first", "slow", "repeat", "probe"], "base")
        self.assertTrue(report["accepted"])
        self.assertNotIn("hud", report)
        self.assertEqual(report["rollback_ids"], ["slow"])
        self.assertEqual(report["recommendation"], "per_source")
        quick, slow = report["source_groups"]
        self.assertEqual(quick["run_ids"], ["first", "repeat"])
        self.assertEqual(quick["hud"]["median"], 55)
        self.assertEqual(quick["recommendation"], "candidate")
        self.assertEqual(slow["recommendation"], "rollback")
        self.assertNotEqual(quick["source_id"], slow["source_id"])

    def test_missing_or_inconsistent_sources_are_never_attached_to_known_group(self):
        self.run_data("known", sources=self.sources("1.0.0"))
        for index, value in enumerate([None, [], self.sources("1", "z"),
                                       self.sources("1", chars="ACBD"), self.sources("1")[:-1]]):
            self.run_data(f"bad{index}", sources=value)
        ids = [f"bad{i}" for i in range(5)]
        report = wf.review(self.root, ["known", *ids])
        self.assertNotIn("hud", report)
        self.assertEqual(report["unverified_source_ids"], ids)
        self.assertEqual(len(report["source_groups"]), 6)
        self.assertEqual(report["source_groups"][0]["hud"]["count"], 1)

    def test_full_history_and_review_include_lower_sources(self):
        half = {
            "hud_first": "09:59", "hud_last": "09:00", "hud_sample_count": 3,
            "elapsed_sec": 90, "loaded_chars": [[x, "rotation"] for x in "ABCD"],
            "sound_actions": 1,
        }
        for name in ("a", "b"):
            self.run_data(name, mode="full", status="station_cleared", lower_team=2,
                          upper=half, lower=dict(half, hud_first="08:56", hud_last="08:00"),
                          sources=self.sources("1.0.0") + self.sources("2.0.0", name))
        review = wf.review(self.root, ["a", "b"])
        self.assertEqual(len(review["source_groups"]), 2)
        dest = self.root / "report"
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(["--project", str(self.root), "history", "a", "b",
                                      "--output", str(dest)]), 0)
        history = json.loads(out.getvalue())
        self.assertFalse(history["stats"])
        self.assertEqual([g["stats"]["hud_s"]["n"] for g in history["source_groups"]], [1, 1])
        self.assertEqual([g["source_id"] for g in history["source_groups"]],
                         [g["source_id"] for g in review["source_groups"]])
        for group in history["source_groups"]:
            self.assertIn(group["source_id"], (dest / "history.csv").read_text("utf-8-sig"))

    def test_formation_review_never_infers_restoration_from_occupancy(self):
        self.run_data("lost", lower_avatar_slots_before=[1, 2], lower_avatar_slots=[1])
        self.run_data("moved", lower_avatar_slots_before=[1], lower_avatar_slots=[2])
        self.run_data("same", lower_avatar_slots_before=[1], lower_avatar_slots=[1])
        self.run_data("legacy", lower_avatar_slots=[1])
        ids = ["lost", "moved", "same", "legacy"]
        report = wf.review(self.root, ids)
        self.assertEqual(report["formation_review_ids"], ids)
        review = report["formation_review"]
        self.assertEqual(review["changed_ids"], ["lost", "moved"])
        self.assertEqual(review["decreased_ids"], ["lost"])
        self.assertEqual(review["unknown_ids"], ["legacy"])
        self.assertEqual(review["post_exit_identity"], "unverified")
        self.assertTrue(review["reopen_requires_authorization"])

    def test_optional_focus_review_is_local_and_does_not_vote(self):
        (self.run_data("first", lower_avatar_slots=[1, 2, 4]) / "focus").mkdir()
        self.run_data("unknown")
        answer = {"scope": "local", "submitted": False, "rows": [
            {"run_id": "first", "foreground_evidence": "sample_only"}]}
        argv = ["--project", str(self.root), "--cli", __file__, "review", "first", "unknown"]
        with patch.object(wf, "mcp", return_value=answer) as call, redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(argv + ["--with-focus"]), 0)
        call.assert_called_once()
        self.assertEqual(call.call_args.args[1], "focus-report")
        data = json.loads(out.getvalue())
        self.assertEqual(data["focus_ids"], {"sample_only": ["first"], "unknown": ["unknown"]})
        self.assertEqual(data["formation_review_ids"], ["first", "unknown"])
        self.assertEqual(data["runs"][0]["lower_avatar_slots"], [1, 2, 4])
        self.assertIsNone(data["runs"][1]["lower_avatar_slots"])
        self.assertEqual(data["inspect_ids"], [])
        self.assertTrue(data["accepted"])

    def test_source_repeat_cannot_be_recommended_as_new_candidate(self):
        self.run_data("base", sources=self.sources("1.0.0"))
        self.run_data("first", hud_last="09:06", sources=self.sources("1.0.0"))
        self.run_data("second", hud_last="09:08", sources=self.sources("1.0.0"))
        self.assertEqual(wf.review(self.root, ["first", "second"], "base")["recommendation"],
                         "same_source")
        self.run_data("first", sources=None)
        self.run_data("second", sources=None)
        result = wf.review(self.root, ["first", "second"], "base")
        self.assertNotIn("hud", result)
        self.assertEqual([g["recommendation"] for g in result["source_groups"]],
                         ["inspect", "inspect"])

    def test_single_json_review(self):
        self.run_data("base", hud_last="08:56")
        self.run_data()
        self.run_data("two", hud_last="08:58")
        with redirect_stdout(io.StringIO()) as out:
            rc = wf.main(
                ["--project", str(self.root), "review", "one", "two", "--baseline", "base"]
            )
        report = json.loads(out.getvalue())
        self.assertEqual(rc, 0)
        self.assertEqual(report["hud"]["median"], 60.5)
        self.assertEqual(report["recommendation"], "candidate")
        self.assertEqual(report["runs"][1]["heavy"]["dodges_during_hold"], 1)

    def test_no_selection_with_invalid_evidence(self):
        self.run_data("base")
        for change in (
            {"upper_team": 5},
            {"sound": "disabled"},
            {"hud_sample_count": None},
            {"poll_interval": 3},
            {"loaded_chars": []},
            {"exited_to_platform": False},
            {"hud_first": "63:19"},
            {"combat_timeout": 300},
            {"loaded_chars": [[x, "rotation"] for x in "ABDC"]},
        ):
            with self.subTest(change=change):
                self.run_data(**change)
                report = wf.review(self.root, ["one"], "base")
                self.assertFalse(report["accepted"])
                self.assertNotIn("delta", report)
        with self.assertRaises(ValueError):
            wf.review(self.root, ["one", "one"])

    def test_unconfirmed_status_identity(self):
        status = self.run_data() / "status.json"
        record = json.loads(status.read_text())
        del record["run_id"]
        for bad in [record, dict(record, run_id="other"), []]:
            status.write_text(json.dumps(bad))
            with self.assertRaisesRegex(ValueError, "run ID"):
                wf.review(self.root, ["one"])

    def test_terminal_state_and_diagnostics(self):
        folder = self.run_data()
        status = folder / "status.json"
        record = json.loads(status.read_text())
        record["state"] = "queued"
        status.write_text(json.dumps(record))
        self.assertFalse(wf.review(self.root, ["one"])["accepted"])
        self.run_data()
        with (folder / "run.log").open("a") as log:
            log.write("HUD_TIMER_REANCHOR=08:42\n")
        report = wf.review(self.root, ["one"])
        self.assertFalse(report["accepted"])
        self.assertEqual(report["inspect_ids"], ["one"])

    def test_rollback_not_hidden_by_average(self):
        self.run_data("base")
        self.run_data("slow", hud_last="08:54")
        self.run_data("fast", hud_last="09:08")
        report = wf.review(self.root, ["fast", "slow"], "base")
        self.assertEqual(report["recommendation"], "rollback")
        self.assertEqual(report["rollback_ids"], ["slow"])

    def test_rollback_threshold_override(self):
        self.run_data("base")
        self.run_data("four", hud_last="08:55")
        self.assertEqual(wf.review(self.root, ["four"], "base")["rollback_ids"], [])
        for options, expected in [([], []), (["--rollback-seconds", "4"], ["four"])]:
            argv = ["--project", str(self.root), "review", "four", "--baseline", "base"]
            with redirect_stdout(io.StringIO()) as out:
                self.assertEqual(wf.main(argv + options), 0)
            self.assertEqual(json.loads(out.getvalue())["rollback_ids"], expected)

    def test_full_station(self):
        half = {
            "hud_first": "09:59",
            "hud_last": "09:00",
            "hud_sample_count": 3,
            "elapsed_sec": 90,
            "loaded_chars": [[x, "rotation"] for x in "ABCD"],
            "sound_actions": 1,
        }
        full = {"mode": "full", "status": "station_cleared", "lower_team": 2, "upper": half}
        self.run_data(**full)
        self.assertFalse(wf.review(self.root, ["one"])["accepted"])
        self.run_data(**full, lower=dict(half, hud_first="09:03", hud_last="08:00"))
        self.assertFalse(wf.review(self.root, ["one"])["accepted"])
        self.run_data(**full, lower=dict(half, hud_first="08:56", hud_last="08:00"))
        report = wf.review(self.root, ["one"])
        self.assertTrue(report["accepted"])
        self.assertEqual(report["hud"]["mean"], 119)
        self.run_data(**full, lower=dict(half, hud_first="08:56", hud_last="08:00"),
                      exited_to_platform=None)
        self.assertTrue(wf.review(self.root, ["one"])["accepted"])
        self.run_data(**full, lower=dict(half, hud_first="08:56", hud_last="08:00"),
                      exited_to_platform=False, exit_sec=10)
        self.assertFalse(wf.review(self.root, ["one"])["accepted"])

    def test_missing_permission_report_blocks_execute(self):
        self.setup_plan()
        self.args.execute = True
        ready = self.ready.copy()
        del ready["input_permissions"]
        with patch.object(wf, "mcp", return_value=ready) as call:
            with self.assertRaisesRegex(ValueError, "permission"):
                wf.submit(self.args)
            self.assertEqual(call.call_count, 1)

    def test_preflight_only_and_guards(self):
        self.setup_plan()
        with patch.object(wf, "mcp", return_value=self.ready) as call:
            self.assertFalse(wf.submit(self.args)["submitted"])
            self.assertNotIn("run-task", [c.args[1] for c in call.call_args_list])
        self.args.execute = True
        with (
            patch.object(wf, "mcp", side_effect=[self.ready, dict(self.ready, idle=False)]),
            self.assertRaises(ValueError),
        ):
            wf.submit(self.args)
        self.auto.write_text('{"_enabled":true}')
        with self.assertRaisesRegex(ValueError, "AutoCombatTask"):
            wf.submit(self.args)
        self.args.mode = "full"
        self.args.lower = 3
        self.db.write_text('{"team_presets":[{"is_fixed":true}]}')
        with self.assertRaisesRegex(ValueError, "fixed team"):
            wf.submit(self.args)

    def test_lost_submission_response_never_retries(self):
        self.setup_plan()
        sent = []

        def call(args, op, *options):
            if op != "run-task":
                return self.ready
            self.assertEqual(options[1:], ("--expected-pid", "4", "--expected-latest", "."))
            sent.append(Path(options[0]).read_text("utf8"))
            return {}

        self.args.execute = True
        with patch.object(wf, "mcp", side_effect=call), self.assertRaises(ValueError):
            self.confirm()
            wf.submit(self.args)
        self.assertEqual(len(sent), 1)
        self.assertIn("EXPECTED_PRESETS = (12, 6, None)", sent[0])

    def test_resume_never_submits(self):
        self.run_data()
        for result, code in [
            ({"timed_out": True}, 3),
            ({"stalled": True}, 3),
            ({"status": "failed"}, 4),
            ({"status": "succeeded"}, 0),
        ]:
            with patch.object(
                wf, "mcp", side_effect=[dict(result, run_id="one"), self.ready]
            ) as call:
                report, rc = wf.resume(self.args)
                self.assertEqual(rc, code)
                self.assertEqual(report["run_id"], "one")
                self.assertNotIn("run-task", [c.args[1] for c in call.call_args_list])
                if code == 3:
                    self.assertNotIn("idle", report)
        with (
            patch.object(wf, "mcp", return_value={"run_id": "wrong"}),
            self.assertRaises(ValueError),
        ):
            wf.resume(self.args)

    def test_capture_guard(self):
        self.setup_plan()
        for change in (dict(cached=True), dict(pid=9), dict(capture_ready=False)):
            with self.subTest(change=change), patch.object(
                wf, "mcp", side_effect=[self.ready, self.ready, dict(self.ready, **change)]
            ) as calls, self.assertRaises(ValueError):
                wf.submit(self.args)
            self.assertNotIn("run-task", [c.args[1] for c in calls.call_args_list])

    def test_start_cli_round_trip(self):
        cli = self.root / "fake_cli.py"
        cli.write_text(
            """import json
import os
import sys
if sys.argv[3] == "warmup":
    print(json.dumps(dict(pid=42, capture_ready=True, cached=False, submitted=False)))
    sys.exit()
assert sys.argv[3] == "start"
assert os.environ["OK_NTE_BENCH_STATION"] == "11"
assert os.environ["OK_NTE_BENCH_UPPER_TEAM"] == "6"
assert os.environ["OK_NTE_BENCH_LOWER_TEAM"] == ""
assert os.environ["OK_NTE_BENCH_ALLOW_LEAVE_STATION"] == "0"
assert os.environ["OK_NTE_BENCH_EXIT_AFTER_UPPER"] == "1"
print(json.dumps(dict(pid=42, started=True, submitted=False, idle=True, state="idle",
                      input_permissions={"ready": True})))
"""
        )
        args = ["--project", str(self.root), "--cli", str(cli)]
        with redirect_stdout(io.StringIO()) as out:
            rc = wf.main(args + ["start", "--mode", "upper", "--station", "11", "--upper", "6"])
        self.assertEqual(rc, 0)
        data = json.loads(out.getvalue())
        self.assertTrue(data["settings_applied"])
        self.assertFalse(data["submitted"])

    def test_cli_round_trip(self):
        self.setup_plan()
        self.run_data()
        cli = self.root / "fake_cli.py"
        cli.write_text(
            """import json
import sys
from pathlib import Path

operation = sys.argv[3]
with Path("operations").open("a") as calls:
    print(operation, file=calls)
if operation == "run-task":
    source = Path(sys.argv[4]).read_text("utf8")
    assert "EXPECTED_PRESETS = (12, 6, None)" in source
    compile(source, "task", "exec")
    print(json.dumps({"run_id":"one"}))
elif operation == "wait":
    assert sys.argv[4] == "one"
    print(json.dumps({"run_id":"one","status":"succeeded"}))
else:
    assert operation in ("assert-idle", "preflight", "warmup")
    print(json.dumps({"connection":{"pid":42},"idle":True,"latest_run":None,
                      "runs":{"latest_run":None},
                      "pid":42, "capture_ready":True, "cached":False, "submitted":False,
                      "input_permissions":{"ready":True},
                      "ready_for_baseline":True,"mcp_reachable":True}))
""",
            encoding="utf8",
        )
        options = ["--project", str(self.root), "--cli", str(cli)]
        submit = ["submit", "--mode", "upper", "--station", "12", "--upper", "6",
                  "--upper-roster", *"ZJHN"]
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(options + submit), 0)
        submit.extend(["--execute", "--expected-pid", "42", "--expected-latest", ".",
                       "--expected-plan", json.loads(out.getvalue())["plan_id"]])
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(options + submit), 0)
        job = json.loads(out.getvalue())
        with redirect_stdout(io.StringIO()) as out:
            self.assertEqual(wf.main(options + ["resume", job["run_id"]]), 0)
        self.assertTrue(json.loads(out.getvalue())["accepted"])
        self.assertEqual((self.root / "operations").read_text().splitlines().count("run-task"), 1)
