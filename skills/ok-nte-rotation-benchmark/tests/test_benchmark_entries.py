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

ENTRIES = sorted((ROOT / "scripts").glob("run_*benchmark.py"))


class Host:
    leave_station_if_inside = Mock()


def load(path):
    modules = {name: Mock() for name in (
        "src.events", "src.sound_trigger.SoundCombatContext", "src.tasks.NTEOneTimeTask",
        "src.tasks.onetime.TracklessRealmTask")}
    realm = modules["src.tasks.onetime.TracklessRealmTask"]
    realm.TracklessRealmTask = Host
    realm.ROUTE_SPECIAL = "special"
    realm.ROUTE_STATION_COUNT = {"special": 12}
    with patch.dict(sys.modules, modules):
        return runpy.run_path(str(path))


class Entries(unittest.TestCase):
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
            for obj, change in [(job, dict(cancel_requested=True)), (job, dict(ignore_pause=False)),
                                (executor, dict(current_job=None)), (executor, dict(exclusive_owner="other"))]:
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

    def test_samples(self):
        half = load(ENTRIES[0])["_Half"]()
        half.first = "10:00"
        half.tail.append(half.first)
        half.sample_count = 1
        self.assertIsNone(half.result()["hud_seconds"])
        half.tail.append("09:45")
        half.sample_count = 2
        self.assertEqual(half.result()["hud_seconds"], 15)

    def test_lower_failure(self):
        task = load(ENTRIES[0])["Task"]()
        task.config = original = {"keep": True}
        task.STATION_MAX_SECONDS = 600
        task.CONF_ROUTE, task.CONF_UPPER_TEAM, task.CONF_LOWER_TEAM = "route", "upper", "lower"
        task.read_station_line = Mock(return_value=None)
        task._ensure_sound_ready = Mock(return_value="disabled")
        task.start_rounds = Mock()
        task._reset_combat_state = Mock()
        task.is_route_panel_open = Mock(return_value=True)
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
            with patch.dict(os.environ, {"OK_NTE_BENCH_STATION": "oops"}, clear=True):
                with self.assertRaisesRegex(ValueError, "OK_NTE_BENCH_STATION.*1, 12"):
                    task.run()
