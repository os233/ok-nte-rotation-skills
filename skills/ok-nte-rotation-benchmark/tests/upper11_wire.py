"""Explicit offline cross-repository check. Run from the host with ok-script sources first."""

import base64
import json
import os
import shutil
import subprocess
import sys
from contextlib import nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

from ok import OK, og
from ok.util.handler import ExitEvent
from test_skyreach_upper import UpperHandoff

from src.config import config
from src.tasks import upper11_bridge as bridge
from tests.TestUpper11MCP import TestUpper11MCP


def exercise(client):
    host = TestUpper11MCP("test_one_admission_and_status")
    sample = UpperHandoff()
    plugin = (
        Path(bridge.__file__).resolve().parents[2] / "ok_import/trackless_realm/trackless_realm.py"
    )
    host.setUp()
    try:
        sample.setUp()
        root = host.root
        for folder in ("user_data", "configs", "ok_import"):
            shutil.copytree(sample.root / folder, root / folder)
        installed = root / plugin.relative_to(plugin.parents[2])
        shutil.copyfile(plugin, installed)
        sys.path.insert(0, str(root))
        skills = Path.home() / ".agents/skills"
        host.enterContext(patch.dict(os.environ, environment, clear=True))
        app = SimpleNamespace(
            headless_app=None,
            should_init_task_manager_headless=lambda: True,
            task_executor=host.executor,
            exit_event=ExitEvent(),
            screenshot=Mock(screenshot_folder=root),
        )
        app.config = {"mcp": {**config["mcp"], "enabled": True, "port": 0, "retention_days": 0}}
        app._mcp_server = None
        app._mcp_enabled = lambda: OK._mcp_enabled(app)
        host.enterContext(patch.object(og, "task_manager", Mock(task_map={})))

        cli = bridge.load_skill(skills / "ok-use-ok-mcp-orchestration/scripts", "mcp_cli")
        focus = bridge.load_skill(skills / "ok-use-ok-mcp-orchestration/scripts", "mcp_focus")
        host.enterContext(patch.object(focus, "monitor", nullcontext))
        host.enterContext(
            patch.object(cli, "input_permissions", return_value={"ready": True, "target_pid": 53})
        )
        with subprocess.Popen(
            [dotnet, str(client)],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            text=True,
            encoding="utf8",
            env=environment,
        ) as child:
            try:
                public = child.stdout.readline().strip()
                (root / "upper11.fixture").write_text(public)
                host.enterContext(
                    patch.object(bridge, "deployment_key", return_value=base64.b64decode(public))
                )
                OK.start_mcp_server(app)
                try:
                    service = app._mcp_server
                    host.runner = service.runner
                    service.runner.prepare = Mock()
                    service.runner.screenshot = Mock(return_value=host.frame)
                    run(host, service, child, installed)
                finally:
                    OK.stop_mcp_server(app)
            finally:
                if child.poll() is None:
                    child.kill()
    finally:
        sample.doCleanups()
        host.doCleanups()


def run(host, service, child, installed):
    import psutil
    import run_upper_benchmark as entry
    import workflow

    from src.char.core import CharFactory
    from src.char.custom import CustomCharManager as custom
    from src.tasks.NTEOneTimeTask import NTEOneTimeTask

    root = host.root
    task = entry.Task
    base = root / "user_data/custom_chars"
    db = json.loads((base / "db.json").read_bytes())
    manager = Mock()
    manager.get_team_selection.return_value = {"fixed_slots": []}
    manager.get_all_characters.return_value = db["characters"]
    manager.get_team_presets.return_value = db["team_presets"]
    classes = {}
    for impl, name in zip(workflow.UPPER11_IMPL, workflow.UPPER11_CLASSES, strict=True):
        source = base / "external_chars" / (impl.split(":")[1] + ".py")
        spec = bridge.importlib.util.spec_from_file_location(name, source)
        module = bridge.importlib.util.module_from_spec(spec)
        module.BaseChar = object
        sys.modules[name] = module
        spec.loader.exec_module(module)
        classes[impl] = getattr(module, name)
    host.enterContext(patch.object(custom.CustomCharManager, "_instance", manager))
    host.enterContext(patch.object(CharFactory, "get_char_implementation_class", classes.get))
    host.enterContext(patch.object(NTEOneTimeTask, "run"))
    for name in (
        "ensure_capture",
        "on_create",
        "start_rounds",
        "_reset_combat_state",
        "_ensure_sound_ready",
        "read_station_line",
        "ensure_route_panel",
        "select_route",
    ):
        host.enterContext(patch.object(task, name, return_value=None))
    boundary = []

    def floor(self, station):
        caller = sys._getframe(1)
        assert self._benchmark_teams == plan["teams"]
        assert caller.f_code is entry.TracklessRealmTask.run_station.__code__
        assert Path(caller.f_code.co_filename) == installed
        boundary.append((caller.f_locals["route"], station, caller.f_locals["first"]))
        raise RuntimeError("fixture stopped before device input")

    host.enterContext(patch.object(task, "select_floor", floor))
    digest, plan = workflow.upper11_plan(root, os.getpid(), psutil.Process().create_time(), 53, ".")
    print("wire plan", digest[:12], plan["plugin_sha256"][:12], workflow.UPPER11_CLASSES)
    print(
        json.dumps(dict(project=str(root), pid=os.getpid(), plan=digest)),
        file=child.stdin,
        flush=True,
    )
    rid = child.stdout.readline().strip()
    assert len(rid) == 32, "no native run receipt"
    host.executor.submit.assert_called_once()
    service.runner.screenshot.assert_called_once()
    status = host.finish(rid)
    print("runner", rid, status["state"], "installed run_station", boundary)
    assert status["state"] == "failed" and boundary == [(entry.ROUTE_SPECIAL, 11, True)]
    assert "fixture stopped" in str(status["error"])
    print("status", file=child.stdin, flush=True)
    print(child.stdout.readline().strip())
    assert child.wait(timeout=10) == 0
    host.executor.submit.assert_called_once()


if __name__ == "__main__":
    dotnet = shutil.which("dotnet")
    environment = {k: os.environ[k] for k in ("PATH", "SYSTEMROOT", "TEMP", "TMP", "USERPROFILE")}
    exercise(Path(sys.argv[1]).resolve())
