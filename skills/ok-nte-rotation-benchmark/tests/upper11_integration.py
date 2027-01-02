"""Explicit cross-repository test. Run only with the host and both skills on sys.path."""

import hashlib
import importlib
import io
import json
import os
import shutil
import sys
import unittest
from contextlib import redirect_stdout
from unittest.mock import Mock, patch

import mcp_cli
import workflow
from mcp.server.mcpserver.exceptions import ToolError
from ok import BaseTask
from summarize_benchmark import read_result
from test_skyreach_upper import UpperHandoff

from tests import TestUpper11MCP as host

PLUGIN = """
class TracklessRealmTask(BaseTask):
    COMBAT_MAX_TIME = 600
    CONF_ROUTE, CONF_UPPER_TEAM = "route", "team"
    _terminal_line = None
    _station_rows = {"上行线": 1, "下行线": 2}
    sound_config = {"Enable Sound Trigger": False}
    sound_action_seq = 0
    def __init__(self, **kwargs):
        super().__init__(**kwargs)
        self.default_config = {"预设队伍2战斗轴": "未绑定"}
    def _check_station_team(self): pass
    def _benchmark_portraits_match(self): pass
    def start_station(self): self.click_start_challenge()
    def run_station(self, route, station, first):
        self.executor.station(route, station, first, self.config["team"])
        self.start_station()
        self._rotation_line, self.chars = "上行线", chars
        capture_rotation(self, "上行线")
        self._station_quit_ok = True
        self._loaded, self._exit_sec, self._elapsed, self._entry_sec = [], 1, 2, 3
    def operate_click(self, *args, **kwargs): self.executor.click()
    def _ocr_text(self, *args): return self.executor.station_text
    def _ui_match(self, *args, **kwargs): return object()
    def is_prep_open(self): return True
    def next_frame(self): pass
    def ensure_capture(self): pass
    def read_station_line(self): pass
    def start_rounds(self): pass
    def _reset_combat_state(self): pass
    def ensure_route_panel(self, route): pass
    def select_route(self, route): pass
"""


def fixture_module(name, path, **values):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    vars(module).update(values)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


class Integrated(unittest.IsolatedAsyncioTestCase):
    queue = host.TestUpper11MCP.queue
    finish = host.TestUpper11MCP.finish
    register = host.TestUpper11MCP.register

    def setUp(self):
        host.TestUpper11MCP.setUp(self)
        self.enterContext(patch.dict(sys.modules))
        self.enterContext(patch.dict(os.environ, clear=True))
        sample = UpperHandoff()
        self.addCleanup(sample.doCleanups)
        sample.setUp()
        for name in ("user_data", "configs", "ok_import"):
            shutil.copytree(sample.root / name, self.root / name)
        self.base = self.root / "user_data/custom_chars"
        db = json.loads((self.base / "db.json").read_bytes())
        manager = Mock()
        manager.get_team_selection.return_value = {"fixed_slots": []}
        manager.get_all_characters.return_value = db["characters"]
        manager.get_team_presets.return_value = db["team_presets"]
        chars = []
        classes = {}
        for key, impl, name in zip("ZJHN", sample.impl, workflow.UPPER11_CLASSES, strict=True):
            source = self.base / "external_chars" / (impl.split(":")[1] + ".py")
            cls = getattr(fixture_module(name, source, BaseChar=object), name)
            classes[impl] = cls
            char = cls()
            char.char_id, char.impl_id = key, impl
            chars.append(char)
        plugin = self.root / "ok_import/trackless_realm/trackless_realm.py"
        plugin.write_text(PLUGIN, encoding="utf8")
        self.enterContext(patch.object(workflow, "UPPER11_PLUGIN",
                                       hashlib.sha256(plugin.read_bytes()).hexdigest()))
        import rotation_guard

        realm = fixture_module("ok_import.trackless_realm.trackless_realm", plugin,
                               BaseTask=BaseTask, chars=chars, capture_rotation=rotation_guard.capture_rotation)
        realm.ROUTE_SPECIAL = "timed"
        realm.ROUTE_STATION_COUNT = {"timed": 12}
        realm.PRESET_MIN_TEAM, realm.PRESET_MAX_TEAM = 1, 6
        realm.FORMATION_AVATAR_X = realm.FORMATION_AVATAR_Y = realm.FORMATION_SLOT_RADIUS = None
        realm.formation_slot_has_avatar = Mock()
        sys.modules.update({
            "src.char.custom.CustomCharManager": Mock(CustomCharManager=lambda: manager),
            "src.char.core.CharFactory": Mock(get_char_implementation_class=classes.get),
            "src.events": Mock(), "src.sound_trigger.SoundCombatContext": Mock(),
            "src.tasks.NTEOneTimeTask": Mock(),
        })
        self.entry = importlib.import_module("run_upper_benchmark")
        self.executor.station_text = "第11站"
        self.flow, self.cli = workflow, mcp_cli
        self.enterContext(patch.object(mcp_cli, "input_permissions", return_value={"ready": True, "target_pid": 53}))
        self.register()
        sample.options[1] = str(self.root)
        self.sample = sample

    async def asyncSetUp(self):
        sample = self.sample
        start = host.dispatch.psutil.Process().create_time()
        connection = {"pid": os.getpid(), "process_start_time": start, "pid_alive": True,
                      "url": "http://localhost"}
        client = Mock(connection=connection)
        client.tools.return_value = ["get_run_status"] + [t.name for t in await self.server.list_tools()]
        self.enterContext(patch.object(mcp_cli, "load_mcpx", return_value=client))
        self.enterContext(patch.object(mcp_cli, "read_connection_info", return_value=connection))
        self.enterContext(patch.object(mcp_cli, "detect_git_baseline", return_value={}))
        for field, arguments in (("ready", ["preflight", "--check-mcp", "--target-exe", "HTGame.exe"]),
                                 ("idle", ["assert-idle", "--check-mcp"])):
            with redirect_stdout(io.StringIO()) as output:
                rc = mcp_cli.main(["--project", str(self.root), *arguments])
            self.assertEqual(rc, 0)
            setattr(sample, field, json.loads(output.getvalue()))
        client.call.assert_not_called()
        self.client = client
        args = sample.check[:sample.check.index("--expected-pid")] + [
            "--expected-pid", str(os.getpid()), "--expected-start", str(start),
            "--expected-latest", ".", "--game-pid", "53", "--native-call", "approved",
            "--connected-pid", str(os.getpid())]
        data = sample.invoke(args, 3)
        self.assertFalse(data["submitted"] or data["executable"])
        self.assertEqual(sample.operations, ["preflight", "assert-idle"])
        self.assertEqual(data["native_tool"], host.dispatch.TOOL)
        self.assertEqual(data["missing"], ["trusted_single_call_approval"])
        self.request = {"diagnostic_id": data["diagnostic_id"]}

    async def dispatch_once(self):
        tool, = await self.server.list_tools()
        result = await self.server.call_tool(tool.name, self.request)
        return result.structured_content["run_id"]

    async def test_boundary(self):
        rid = await self.dispatch_once()
        status = self.finish(rid)
        self.assertEqual(status["state"], "succeeded", status["error"])
        self.executor.station.assert_called_once_with("timed", 11, True, 2)
        self.executor.click.assert_called_once()
        report = read_result(self.runner.artifact_directory / rid, self.runner.get_run_status(rid))
        self.assertEqual(tuple(row["impl_id"] for row in report["sources"]), workflow.UPPER11_IMPL)
        self.assertTrue(report["exited_to_platform"])
        self.client.call.side_effect = lambda op, args: self.runner.get_run_status(args["run_id"])
        with redirect_stdout(io.StringIO()) as output:
            rc = mcp_cli.main(["--project", str(self.root), "guide", "--skyreach", "--run-id", rid])
        self.assertEqual(rc, 0)
        self.assertEqual(json.loads(output.getvalue())["skyreach_handoff"]["verified_run_id"], rid)
        self.client.call.assert_called_once_with("get_run_status", {"run_id": rid})
        with self.assertRaises(ToolError):
            await self.dispatch_once()
        self.executor.submit.assert_called_once()

    async def test_wrong_station(self):
        self.executor.station_text = "第10站"
        self.assertEqual(self.finish(await self.dispatch_once())["state"], "failed")
        self.executor.click.assert_not_called()

    async def test_portrait_changes_while_queued(self):
        rid = await self.dispatch_once()
        (self.base / "features/H.png").write_bytes(b"changed")
        self.assertEqual(self.finish(rid)["state"], "failed")
        self.executor.station.assert_not_called()

    async def test_latest_changes_during_capture(self):
        def capture():
            file = self.runner.artifact_directory / "another/status.json"
            file.parent.mkdir()
            file.write_text('{"run_id":"another","state":"failed"}')
            return self.frame
        self.runner.screenshot.side_effect = capture
        with self.assertRaises(ToolError):
            await self.dispatch_once()
        self.executor.submit.assert_not_called()

    async def test_changed_source(self):
        (self.base / "external_chars/zjhn11/hotori.py").write_bytes(b"changed")
        with self.assertRaises(ToolError):
            await self.dispatch_once()
        self.runner.screenshot.assert_not_called()
        self.executor.submit.assert_not_called()

    async def test_stale_process_and_game(self):
        with patch.object(host.dispatch.psutil, "Process") as process:
            process.return_value.create_time.return_value = 1.0
            with self.assertRaises(ToolError):
                await self.dispatch_once()
        with (
            patch.object(host.dispatch, "window_pid", return_value=56),
            patch.object(mcp_cli, "input_permissions", return_value={"ready": True, "target_pid": 56}),
            self.assertRaises(ToolError),
        ):
            await self.dispatch_once()
        self.authority.consume.assert_not_called()
        self.runner.screenshot.assert_not_called()

    async def test_stale_plugin_method(self):
        with patch.object(self.entry.TracklessRealmTask, "run_station", lambda self: None), self.assertRaises(ToolError):
            await self.dispatch_once()
        self.runner.screenshot.assert_not_called()

    async def test_slot_binding_drift(self):
        path = self.base / "db.json"
        data = json.loads(path.read_bytes())
        slots = data["team_presets"][0]["slots"]
        slots[2], slots[3] = slots[3], slots[2]
        path.write_text(json.dumps(data))
        with self.assertRaises(ToolError):
            await self.dispatch_once()
        self.executor.submit.assert_not_called()
