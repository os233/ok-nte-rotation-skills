import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import ast
import os
import runpy
from types import SimpleNamespace
from unittest.mock import Mock, patch

ENTRIES = [
    ROOT / "scripts/run_full_station_benchmark.py",
    ROOT / "scripts/run_upper_benchmark.py",
]


class Host:
    executor = SimpleNamespace(paused=False, current_job=None)
    leave_station_if_inside = Mock()


def load(path):
    modules = {name: Mock() for name in (
        "src.char.custom.CustomCharManager",
        "src.events", "src.sound_trigger.SoundCombatContext", "src.tasks.NTEOneTimeTask",
        "ok_import.trackless_realm.trackless_realm")}
    realm = modules["ok_import.trackless_realm.trackless_realm"]
    realm.TracklessRealmTask = Host
    realm.PRESET_MIN_TEAM, realm.PRESET_MAX_TEAM = 1, 6
    realm.ROUTE_SPECIAL = "special"
    realm.ROUTE_STATION_COUNT = {"special": 12}
    with patch.dict(sys.modules, modules):
        result = runpy.run_path(str(path))
    # Timing tests stub the host's loader and class registry.
    if path in ENTRIES:
        result["Task"].run.__globals__.update(
            arm_benchmark=Mock(), rotation_receipt=Mock(return_value={}),
            capture_rotation=Mock(),
        )
    return result


class Entries(unittest.TestCase):
    def test_two_half_entries_refuse_three_lane_terminal_before_game_input(self):
        with patch.object(Host, "_run_terminal", create=True), patch.dict(os.environ, clear=True):
            for path in ENTRIES:
                with self.subTest(path=path), self.assertRaisesRegex(ValueError, "terminal"):
                    load(path)["Task"]().run()

    def test_loaded_module_code_cannot_be_replaced_under_same_name(self):
        import tempfile
        from contextlib import chdir
        from importlib.util import module_from_spec, spec_from_file_location

        from rotation_fixture import install_fixture
        from rotation_guard import _implementation, _loaded_source

        with tempfile.TemporaryDirectory() as tmp, chdir(tmp):
            install_fixture(Path(tmp))
            path, row = _implementation(Path(tmp), "external:team/h")
            spec = spec_from_file_location("test_rotation", path)
            mod = module_from_spec(spec)
            mod.BaseChar = object
            spec.loader.exec_module(mod)
            with patch.dict(sys.modules, {mod.__name__: mod}):
                target = dict(row, char_id="H")
                self.assertEqual(_loaded_source(mod.H, target), row)
                path.write_bytes(path.read_bytes().replace(b"return 1", b"return 2"))
                with self.assertRaises(RuntimeError):
                    _loaded_source(mod.H, target)
                _, new = _implementation(Path(tmp), target["impl_id"])
                with self.assertRaises(RuntimeError):
                    _loaded_source(mod.H, dict(new, char_id="H"))

    def test_local_task(self):
        self.assertEqual(len(ENTRIES), 2)
        for path in ENTRIES:
            tree = ast.parse(path.read_text("utf8"))
            self.assertTrue(any(isinstance(node, ast.ClassDef) and node.name == "Task"
                                and ast.unparse(node.bases[0]) == "TracklessRealmTask"
                                for node in tree.body))

    def test_pause(self):
        for path in ENTRIES:
            job = SimpleNamespace(cancel_requested=False, owner="mcp:test", ignore_pause=True)
            executor = SimpleNamespace(current_job=job, exclusive_owner=job.owner)
            view = load(path)["_CombatExecutorView"](executor, job)
            self.assertFalse(view.paused)
            for obj, change in [(job, {"cancel_requested": True}), (job, {"ignore_pause": False}),
                                (executor, {"current_job": None}), (executor, {"exclusive_owner": "other"})]:
                with patch.dict(vars(obj), change):
                    self.assertTrue(view.paused)

    def test_guard(self):
        for path in ENTRIES:
            task = load(path)["Task"]()
            Host.leave_station_if_inside.reset_mock()
            task.read_station_line = Mock(return_value="upper")
            with patch.dict(os.environ, clear=True):
                with self.assertRaisesRegex(RuntimeError, "upper.*ALLOW_LEAVE_STATION=1"):
                    task.leave_station_if_inside()
                Host.leave_station_if_inside.assert_not_called()
                os.environ["OK_NTE_BENCH_ALLOW_LEAVE_STATION"] = "1"
                task.leave_station_if_inside()
                Host.leave_station_if_inside.assert_called_once()

    def test_full_timing_separates_entry_and_settlement(self):
        module = load(ENTRIES[0])
        task = module["Task"]()
        task.clock = Mock()
        task.clock.now.side_effect = [10, 14, 30, 32, 41, 50, 53]
        task._halves = {side: module["_Half"]() for side in ("upper", "lower")}
        task._current_half = "upper"
        task._timeout = 360
        task._lower_handoff = False
        task.sound_action_seq = 0
        task.chars = []
        task.log_info = Mock()
        task._sample_timer = Mock()
        task.next_frame = Mock()
        task.read_station_timer = Mock(side_effect=["06:57", "06:57"])

        def fight():
            task.combat_once()
            task._enter_lower()
            task.combat_once()
            task._halves["lower"].tail = ["06:59"]

        with patch.object(Host, "fight_station", create=True, side_effect=fight), patch.object(
            Host, "combat_once", create=True
        ):
            task.fight_station()
        self.assertEqual(task._halves["upper"].result()["entry_sec"], 4)
        lower = task._halves["lower"].result()
        self.assertEqual((lower["entry_sec"], lower["elapsed_sec"]), (9, 9))
        self.assertEqual(lower["settlement_sec"], 3)
        self.assertEqual(lower["hud_last"], "06:59")
        self.assertEqual(lower["settlement_hud"], "06:57")

    def test_unstable_settlement_is_unknown(self):
        task = load(ENTRIES[0])["Task"]()
        task.next_frame = Mock()
        for pair in [("06:58", "06:57"), ("01:16", "01:16"), ("06:70", "06:70")]:
            task.read_station_timer = Mock(side_effect=pair)
            self.assertIsNone(task._read_settlement_timer("06:59"))

    def test_samples(self):
        half = load(ENTRIES[0])["_Half"]()
        half.first = "10:00"
        half.tail.append(half.first)
        half.sample_count = 1
        self.assertIsNone(half.result()["hud_seconds"])
        half.tail.append("09:45")
        half.sample_count = 2
        self.assertEqual(half.result()["hud_seconds"], 15)

    def test_station_exit_requires_platform_after_loading(self):
        task = load(ENTRIES[0])["Task"]()
        task.clock = Mock()
        task.clock.now.side_effect = [21, 29, 40]
        task.exit_run = Mock()
        task.read_wave = Mock(return_value=None)
        task.read_station_line = Mock(return_value=None)
        task.is_in_team = Mock(side_effect=[False, True, True])
        task.is_route_panel_open = Mock(return_value=False)
        task.is_prep_open = Mock(return_value=False)
        task.wait_until = lambda condition, **kw: any(condition() for _ in range(3))
        task.log_info = Mock()
        self.assertEqual(task._exit_to_platform(), 8)
        task.exit_run.assert_called_once_with()
        task.is_in_team = Mock(return_value=True)
        task.read_station_line.return_value = "下行线"
        with self.assertRaisesRegex(RuntimeError, "platform"):
            task._exit_to_platform()

    def test_lower_failure(self):
        task = load(ENTRIES[0])["Task"]()
        task.clock = Mock()
        task.config = original = {"keep": True}
        task.STATION_MAX_SECONDS = 600
        task.CONF_ROUTE, task.CONF_UPPER_TEAM, task.CONF_LOWER_TEAM = "route", "upper", "lower"
        task.read_station_line = Mock(return_value=None)
        task._ensure_sound_ready = Mock(return_value="disabled")
        task.start_rounds = Mock()
        task._reset_combat_state = Mock()
        task.ensure_route_panel = Mock()
        task.select_route = Mock()
        task.log_info = Mock()

        def station(*args, **kwargs):
            task._halves["upper"].elapsed = 12
            task._enter_lower()
            raise RuntimeError("lower failed")

        task.run_station = station
        with patch.dict(os.environ, clear=True), self.assertRaisesRegex(RuntimeError, "lower failed"):
            task.run()
        task.log_info.assert_any_call("BENCH_UPPER_ELAPSED=12")
        self.assertIs(task.config, original)
        self.assertEqual(task.STATION_MAX_SECONDS, 600)
        self.assertNotIn("_halves", vars(task))

    def upper_task(self, lower="下行线"):
        task = load(ROOT / "scripts" / "run_upper_benchmark.py")["Task"]()
        task.COMBAT_MAX_TIME, task.HALF_SWITCH_WAIT = 600, 10
        task.config = {}
        task.CONF_ROUTE, task.CONF_UPPER_TEAM = "route", "upper"
        task._lower_handoff = False
        task.sound_action_seq = 0
        task.chars = [SimpleNamespace(char_id=c) for c in "ZJHN"]
        task._check_station_team = Mock()
        task.clock = Mock()
        task.clock.now.side_effect = [0, 3, 15, 15, 20]
        task.read_station_line = Mock(side_effect=[None, "上行线", "上行线", lower])
        task.wait_until = lambda predicate, **kwargs: predicate()
        task.run_station = Mock(side_effect=lambda *args, **kwargs: task.fight_station())
        for name in ("_reset_combat_state", "_ensure_sound_ready", "start_rounds",
                     "ensure_route_panel", "select_route", "in_combat", "_sample_timer",
                     "combat_once", "log_info", "log_error"):
            setattr(task, name, Mock(return_value=True))
        return task

    @patch.dict(os.environ, OK_NTE_BENCH_EXIT_AFTER_UPPER="0", clear=True)
    def test_partial_team_never_enters_upper_combat(self):
        task = self.upper_task()
        from rotation_guard import capture_rotation

        task.chars = [SimpleNamespace(char_id=c, impl_id=c) for c in ("Z", *["unknown"] * 3)]
        task._rotation_line = "上行线"
        task._benchmark_teams = {"上行线": [{"char_id": c, "impl_id": c} for c in "ZJHN"]}
        task.run.__globals__["capture_rotation"] = capture_rotation
        with (patch("rotation_guard._loaded_source", return_value={}),
              self.assertRaisesRegex(RuntimeError, "wrong character")):
            task.run()
        task.combat_once.assert_not_called()

    @patch.dict(os.environ, OK_NTE_BENCH_EXIT_AFTER_UPPER="0", clear=True)
    def test_upper_timer_samples(self):
        from contextlib import nullcontext

        for readings, expected in (
            (["00:01"], ["00:01"]),
            (["06:10", "06:07", "05:37", "04:37"], ["06:10", "06:07", "05:37", "04:37"]),
            (["06:03", "00:01", "05:59"], ["06:03", "05:59"]),
            (["06:03", "00:01"], ["06:03"]),
            (["06:03", "06:05", "06:08"], ["06:03", "06:05"]),
            (["08:36", "08:24", "08:32", "08:30", "08:28"], ["08:36", "08:24", "08:30", "08:28"]),
            (["06:03", "00:01", "05:59", "00:00"], ["06:03", "05:59"]),
        ):
            with self.subTest(readings=readings):
                task = self.upper_task()
                del task._sample_timer
                task._last_valid_sec = 100
                task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
                task.read_station_timer = Mock(side_effect=readings)
                task.clock.timer.return_value.expired.return_value = True

                def combat(task=task, readings=readings, **kwargs):
                    for _ in readings[1:]:
                        task._sample_timer()

                task.combat_once.side_effect = combat
                result = task.run()
                self.assertEqual(result["entry_sec"], 3)
                self.assertEqual(result["hud_first"], expected[0])
                self.assertEqual(result["hud_last"], expected[-1])
                self.assertEqual(result["hud_samples_tail"], expected)
                self.assertEqual(result["hud_sample_count"], len(expected))
                if readings == ["06:03", "00:01"]:
                    task.log_info.assert_any_call("HUD_TIMER_OUTLIER=00:01 prev=06:03")
                if readings[0] == "08:36":
                    task.log_info.assert_any_call("HUD_TIMER_OUTLIER=08:32 prev=08:24")
                    task.log_info.assert_any_call("HUD_TIMER_REANCHOR=08:30 prev=08:24")

    def test_upper_exit_setting(self):
        for value in ("", "01", " 1", "true", "2"):
            with (
                self.subTest(value=value), patch.dict(os.environ, OK_NTE_BENCH_EXIT_AFTER_UPPER=value, clear=True),
                self.assertRaisesRegex(ValueError, "OK_NTE_BENCH_EXIT_AFTER_UPPER"),
            ):
                self.upper_task().run()

    @patch.dict(os.environ, clear=True)
    def test_upper_exit_default(self):
        task = self.upper_task()

        def leave(current):
            current.read_station_line.assert_called_with(strict=True)
            current.log_info.assert_called_with("REACHED_LOWER_HALF=True elapsed_sec=12")
            current._esc_quit_station()

        with (
            patch.object(Host, "leave_station_if_inside", side_effect=leave) as exit_station,
            patch.object(Host, "_esc_quit_station", return_value=True, create=True),
        ):
            result = task.run()
        exit_station.assert_called_once_with(task)
        task.log_info.assert_any_call("EXITED_TO_PLATFORM=True")
        self.assertIs(result["exited_to_platform"], True)

    @patch.dict(os.environ, OK_NTE_BENCH_EXIT_AFTER_UPPER="0", clear=True)
    def test_upper_exit_disabled(self):
        with patch.object(Host, "leave_station_if_inside") as leave:
            self.assertIs(self.upper_task().run()["exited_to_platform"], False)
            leave.assert_not_called()

    @patch.dict(os.environ, OK_NTE_BENCH_ALLOW_LEAVE_STATION="0", clear=True)
    def test_upper_start_guard(self):
        task = self.upper_task()
        task.read_station_line = Mock(return_value="下行线")
        with patch.object(Host, "leave_station_if_inside") as leave:
            with self.assertRaisesRegex(RuntimeError, "ALLOW_LEAVE_STATION=1"):
                task.run()
            leave.assert_not_called()
            task.run_station.assert_not_called()

    @patch.dict(os.environ, clear=True)
    def test_upper_unconfirmed(self):
        with patch.object(Host, "leave_station_if_inside") as leave:
            with self.assertRaisesRegex(RuntimeError, "clearance unconfirmed"):
                self.upper_task(lower=None).run()
            leave.assert_not_called()

    @patch.dict(os.environ, clear=True)
    def test_upper_exit_failure(self):
        for error in (None, RuntimeError("exit failed")):
            task = self.upper_task()
            with patch.object(Host, "leave_station_if_inside", side_effect=error):
                with self.assertRaisesRegex(RuntimeError, "exit failed|exit unconfirmed"):
                    task.run()
                task.log_error.assert_called_once()

    def test_upper_default_timeout(self):
        task = load(ROOT / "scripts" / "run_upper_benchmark.py")["Task"]()
        task.COMBAT_MAX_TIME = 600
        task.config = {}
        task.CONF_ROUTE, task.CONF_UPPER_TEAM = "route", "upper"
        task._reset_combat_state = Mock()
        task.leave_station_if_inside = Mock(side_effect=RuntimeError("stop before combat"))
        with patch.dict(os.environ, clear=True), self.assertRaisesRegex(RuntimeError, "stop before combat"):
            task.run()
        self.assertEqual(task._timeout, 360)

    def test_bad_setting(self):
        for path in ENTRIES:
            task = load(path)["Task"]()
            with (
                patch.dict(os.environ, {"OK_NTE_BENCH_STATION": "oops"}, clear=True),
                self.assertRaisesRegex(ValueError, "OK_NTE_BENCH_STATION.*1, 12"),
            ):
                task.run()

    def test_upper_requires_a_remaining_lower_character(self):
        """上行抢走下行最后一个角色时必须在开始挑战前停止。"""
        task = load(ENTRIES[1])["Task"]()
        task.next_frame = Mock()
        task._avatar_crop = lambda x, y, radius: (x, y) == (1243, 790) and visible()
        with (
            patch.object(Host, "ensure_preset_formation", create=True, return_value=True),
            patch.dict(task.ensure_preset_formation.__globals__, {
                "FORMATION_AVATAR_X": (967, 1102, 1243, 1378),
                "FORMATION_AVATAR_Y": {"下行线": 798},
                "formation_slot_has_avatar": bool,
            }),
        ):
            for frames in ((False, False), (True,), (False, True)):
                with self.subTest(frames=frames):
                    visible = Mock(side_effect=(True, *frames))
                    if any(frames):
                        self.assertTrue(task.ensure_preset_formation())
                        self.assertEqual(task._lower_avatar_slots, [3])
                    else:
                        with self.assertRaisesRegex(RuntimeError, "--lower"):
                            task.ensure_preset_formation()

    def test_partial_lower_evidence_is_returned_without_selecting_another_preset(self):
        task = self.upper_task()
        task.next_frame = Mock()
        task._avatar_crop = lambda x, y, radius: not select.called or x != 1243
        task.run_station.side_effect = lambda *args, **kwargs: (
            task.ensure_preset_formation(), task.fight_station())
        with (
            patch.dict(os.environ, {}, clear=True),
            patch.object(Host, "leave_station_if_inside", side_effect=lambda t: t._esc_quit_station()),
            patch.object(Host, "_esc_quit_station", return_value=True, create=True),
            patch.object(Host, "ensure_preset_formation", create=True, return_value=True) as select,
            patch.dict(task.ensure_preset_formation.__globals__, {
                "FORMATION_AVATAR_X": (967, 1102, 1243, 1378),
                "FORMATION_AVATAR_Y": {"下行线": 798}, "formation_slot_has_avatar": bool,
            }),
        ):
            result = task.run()
        self.assertEqual(result["lower_avatar_slots_before"], [1, 2, 3, 4])
        self.assertEqual(result["lower_avatar_slots"], [1, 2, 4])
        self.assertEqual(task.next_frame.call_count, 2)
        self.assertIsNone(result["lower_team"])
        select.assert_called_once_with(lines=("上行线",))

    def test_upper_preserves_failed_formation_check(self):
        """已有的预设核验失败时不能继续进站。"""
        task = load(ENTRIES[1])["Task"]()
        task.next_frame = Mock()
        task._avatar_crop = Mock(return_value=False)
        with (
            patch.object(Host, "ensure_preset_formation", create=True, return_value=False),
            patch.dict(task.ensure_preset_formation.__globals__, {
                "FORMATION_AVATAR_X": (967, 1102, 1243, 1378),
                "FORMATION_AVATAR_Y": {"下行线": 798}, "formation_slot_has_avatar": bool,
            }),
        ):
            for task._lower_team in (None, 2):
                self.assertFalse(task.ensure_preset_formation())
        task.next_frame.assert_called_once()
        self.assertEqual(task._avatar_crop.call_count, 4)
        self.assertEqual(task._lower_avatar_slots_before, [])

    def test_preset_range(self):
        for path in ENTRIES:
            task = load(path)['Task']()
            task.COMBAT_MAX_TIME = task.STATION_MAX_SECONDS = 600
            task.config = {}
            task.CONF_ROUTE, task.CONF_UPPER_TEAM, task.CONF_LOWER_TEAM = 'route', 'upper', 'lower'
            task._reset_combat_state = Mock()
            task.leave_station_if_inside = Mock(side_effect=RuntimeError('before combat'))
            with patch.dict(os.environ, OK_NTE_BENCH_UPPER_TEAM='5',
                            OK_NTE_BENCH_LOWER_TEAM='6', clear=True):
                with self.assertRaisesRegex(RuntimeError, 'before combat'):
                    task.run()
                for invalid in ('0', '5', '7'):
                    os.environ['OK_NTE_BENCH_LOWER_TEAM'] = invalid
                    with self.assertRaisesRegex(ValueError, 'LOWER_TEAM'):
                        task.run()

    def test_gui_service_uses_each_submitted_plan_before_game_input(self):
        for path in ENTRIES:
            mode = "upper" if "upper" in path.name else "full"
            for station, upper, lower in [(11, 2, 3), (7, 5, 1), (8, 4, None)]:
                if lower is None and mode == "full":
                    continue
                task = load(path)["Task"]()
                task.COMBAT_MAX_TIME = 600
                plan = dict(mode=mode, station=station, upper_team=upper, lower_team=lower)
                with (self.subTest(mode=mode, plan=plan), patch.dict(os.environ, clear=True),
                      patch.object(Host, "_run_terminal", create=True),
                      patch.dict(task.run.__globals__, EXPECTED_PRESETS=(station, upper, lower),
                                 BENCHMARK_PLAN=plan)):
                    guard = task.run.__globals__["arm_benchmark"]
                    guard.side_effect = RuntimeError("reached four-slot guard")
                    with self.assertRaisesRegex(RuntimeError, "reached four-slot guard"):
                        task.run()
                    guard.assert_called_once_with(task, plan)
                    self.assertNotIn("OK_NTE_BENCH_STATION", os.environ)

    def test_conflicting_service_settings_stop_before_four_slot_guard(self):
        for path in ENTRIES:
            mode = "upper" if "upper" in path.name else "full"
            plan = dict(mode=mode, station=11, upper_team=2, lower_team=3)
            for key, value in [("STATION", "9"), ("UPPER_TEAM", "4"), ("LOWER_TEAM", "5"),
                               ("LOWER_TEAM", ""), ("ALLOW_LEAVE_STATION", "1")]:
                task = load(path)["Task"]()
                task.COMBAT_MAX_TIME = 600
                with (self.subTest(mode=mode, key=key, value=value),
                      patch.dict(os.environ, {"OK_NTE_BENCH_" + key: value}, clear=True),
                      patch.dict(task.run.__globals__, EXPECTED_PRESETS=(11, 2, 3),
                                 BENCHMARK_PLAN=plan), self.assertRaises(ValueError)):
                    task.run()
                task.run.__globals__["arm_benchmark"].assert_not_called()

    def test_embedded_plan_rejects_invalid_or_conflicting_targets(self):
        for path, mode in zip(ENTRIES, ("full", "upper"), strict=True):
            task = load(path)["Task"]()
            task.COMBAT_MAX_TIME = 600
            namespace = task.run.__globals__
            for station, upper, lower in [(0, 2, 3), (13, 2, 3), (11, 7, 3),
                                          (11, 2, 2), (11, 2, 0), (12, 2, 3)]:
                plan = {"mode": mode, "station": station, "upper_team": upper, "lower_team": lower}
                with (self.subTest(plan=plan), patch.object(Host, "_run_terminal", create=True),
                      patch.dict(os.environ, clear=True), patch.dict(
                          namespace, EXPECTED_PRESETS=(station, upper, lower), BENCHMARK_PLAN=plan
                      ), self.assertRaises(ValueError)):
                    task.run()
            plan = {"mode": mode, "station": 11, "upper_team": 2, "lower_team": None}
            for changes, env in [
                ({"mode": "full" if mode == "upper" else "upper"}, {}),
                ({"station": 9}, {}),
                ({}, {"OK_NTE_BENCH_LOWER_TEAM": "4"}),
                ({}, {"OK_NTE_BENCH_EXIT_AFTER_UPPER": "0"}),
            ]:
                with (self.subTest(mode=mode, changes=changes, env=env),
                      patch.dict(os.environ, env, clear=True), patch.dict(
                          namespace, EXPECTED_PRESETS=(11, 2, None), BENCHMARK_PLAN=plan | changes
                      ), self.assertRaises(ValueError)):
                    task.run()
            namespace["arm_benchmark"].assert_not_called()

    def test_matching_explicit_service_settings_remain_supported(self):
        for path, mode, lower in [(ENTRIES[0], "full", 3), (ENTRIES[1], "upper", None)]:
            task = load(path)["Task"]()
            task.COMBAT_MAX_TIME = 600
            plan = {"mode": mode, "station": 11, "upper_team": 2, "lower_team": lower}
            guard = task.run.__globals__["arm_benchmark"]
            guard.side_effect = RuntimeError("reached guard")
            with (patch.dict(os.environ, clear=True, OK_NTE_BENCH_STATION="11",
                             OK_NTE_BENCH_UPPER_TEAM="2", OK_NTE_BENCH_LOWER_TEAM=str(lower or ""),
                             OK_NTE_BENCH_ALLOW_LEAVE_STATION="0", OK_NTE_BENCH_EXIT_AFTER_UPPER="1"),
                  patch.dict(task.run.__globals__, EXPECTED_PRESETS=(11, 2, lower), BENCHMARK_PLAN=plan),
                  self.assertRaisesRegex(RuntimeError, "reached guard")):
                task.run()
            guard.assert_called_once_with(task, plan)

    def test_expected_presets_before_game_input(self):
        for path in ENTRIES:
            task = load(path)["Task"]()
            task.COMBAT_MAX_TIME = 600
            task.leave_station_if_inside = Mock()
            with patch.dict(os.environ, clear=True), patch.dict(
                task.run.__globals__, EXPECTED_PRESETS=(12, 6, None)
            ), self.assertRaisesRegex(ValueError, "submitted plan"):
                task.run()
            task.leave_station_if_inside.assert_not_called()

    def test_full_sampler_outlier_per_half(self):
        from contextlib import nullcontext

        module = load(ENTRIES[0])
        task = module["Task"]()
        task._halves = {side: module["_Half"]() for side in ("upper", "lower")}
        task._interval = 2
        task.clock = Mock()
        task.clock.timer.return_value.expired.return_value = True
        task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
        task.log_info = Mock()
        task.read_station_timer = Mock(side_effect=["09:59", "00:01", "09:55", "08:30", "08:24"])
        for side in ("upper", "upper", "upper", "lower", "lower"):
            task._current_half = side
            task._sample_timer()
        self.assertEqual(task._halves["upper"].tail, ["09:59", "09:55"])
        self.assertEqual(task._halves["lower"].result()["hud_seconds"], 6)
