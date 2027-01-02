"""Offline checks for planner hooks in standalone and workflow-embedded guards."""

import sys
import tempfile
import unittest
from contextlib import chdir
from functools import wraps
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import rotation_guard as guard
import workflow

HOST = "src.combat.planner.compatibility"
ADAPTER = """
from functools import wraps
from inspect import signature

def legacy_context_hook(method):
    parameters = signature(method)
    @wraps(method)
    def invoke(owner, *args):
        parameters.bind(owner, *args)
        return method(owner, *args)
    return invoke

def adapt_character_hooks(cls):
    def adapt(original):
        modern_parameters = signature(original).replace(
            parameters=list(signature(original).parameters.values())[:1])
        @wraps(original)
        def invoke(owner):
            modern_parameters.bind(owner)
            return original(owner, owner.combat_context)
        return invoke
    cls.combat_plan = legacy_context_hook(cls.combat_plan)
    cls.combat_policies = adapt(cls.combat_policies)
    cls.switch_in_guard = legacy_context_hook(cls.switch_in_guard)
"""
SOURCE = """
class H(object):
    def combat_plan(self): return 1
    def combat_policies(self, context): return context
    def switch_in_guard(self, a, b): return a
    def act(self): return 2
    @staticmethod
    def helper(): return 3
    @property
    def ready(self): return True
"""


def module_at(name, path, source):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(source, encoding="utf8")
    spec = spec_from_file_location(name, path)
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def embedded_upper(root, plan):
    """Capture the generated entry without contacting any service."""
    from test_benchmark_entries import load

    cli = root / "cli.py"
    cli.with_name("mcp_focus.py").touch()
    local = {"mode": "upper"}
    digest = guard.fingerprint((4, "previous", local))
    args = SimpleNamespace(cli=cli, execute=True, expected_pid=4, expected_latest="previous",
                           expected_plan=digest)
    pinned = dict(plan, pid=4, latest_id="previous", plan_id=digest)
    entry = {}

    def capture(args, operation, path, *options):
        if operation != "run-task":
            raise AssertionError(operation)
        entry.update(load(Path(path)))
        return {"run_id": "offline"}

    with (patch.object(workflow, "preflight", return_value=pinned),
          patch.object(workflow, "idle", return_value=4),
          patch.object(workflow, "local_plan", return_value=local),
          patch.object(workflow, "mcp", side_effect=capture)):
        workflow.submit(args)
    return entry["Task"]._benchmark_body.__globals__


class HookGuard(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(chdir(root))
        self.host = module_at(HOST, root / "src/combat/planner/compatibility.py", ADAPTER)
        self.path = root / "user_data/custom_chars/external_chars/team/h.py"
        self.module = module_at("fixture_h", self.path, SOURCE)
        self.enterContext(patch.dict(sys.modules, {HOST: self.host, "fixture_h": self.module}))
        self.cls = self.module.H
        self.host.adapt_character_hooks(self.cls)
        self.live = self.cls.combat_plan
        self.original = self.live.__wrapped__
        _, self.row = guard._implementation(root, "external:team/h")
        self.target = dict(self.row, char_id="H")

    def reject(self, check=guard._loaded_source):
        with self.assertRaises(RuntimeError):
            check(self.cls, self.target)

    def test_standalone_and_embedded_check_actual_target(self):
        plan = {"mode": "upper", "station": 11, "upper_team": 2, "lower_team": None, "rotations": {}}
        embedded = embedded_upper(Path.cwd(), plan)["_loaded_source"]
        self.assertIsNot(embedded, guard._loaded_source)
        for check in (guard._loaded_source, embedded):
            with self.subTest(module=check.__module__):
                self.assertEqual(check(self.cls, self.target), self.row)
                fake = self.host.legacy_context_hook(self.cls.act)
                fake.__wrapped__ = self.original
                with patch.object(self.cls, "combat_plan", fake):
                    self.reject(check)
                with patch.object(self.cls.combat_policies, "__wrapped__", self.original):
                    self.reject(check)

    def test_reject_forged_replaced_or_missing_methods(self):
        @wraps(self.original)
        def impostor(owner):
            return 99

        for replacement in (impostor, self.cls.act, self.host.legacy_context_hook(self.cls.act),
                            staticmethod(self.original), property(self.original)):
            with self.subTest(replacement=replacement), patch.object(
                self.cls, "combat_plan", replacement
            ):
                self.reject()
        with patch.object(self.cls, "act", self.host.legacy_context_hook(self.cls.act)):
            self.reject()
        del self.cls.combat_plan
        self.reject()

    def test_reject_wrong_provenance(self):
        with patch.dict(sys.modules, {HOST: None}):
            self.reject()
        with patch.object(self.host, "__file__", str(self.path)):
            self.reject()
        with patch.object(self.module, "__file__", self.host.__file__):
            self.reject()
        with patch.object(self.original, "__module__", "other"):
            self.reject()
        with patch.object(self.host, "legacy_context_hook", None):
            self.reject()
        with patch.dict(self.target, impl_id="external:team/missing"), self.assertRaises(ValueError):
            guard._loaded_source(self.cls, self.target)
        original_code = self.original.__code__
        for code in (self.cls.act.__code__, original_code.replace(co_filename="other.py")):
            self.original.__code__ = code
            self.reject()
        self.original.__code__ = original_code
        self.live.__code__ = self.live.__code__.replace()
        self.reject()

    def test_reject_stale_adapter_and_rotation_even_with_refreshed_hash(self):
        adapter = Path(self.host.__file__)
        adapter.write_text(ADAPTER.replace("return method(owner, *args)", "return 0"))
        self.reject()
        adapter.write_text(ADAPTER)
        self.path.write_text(SOURCE.replace("return 1", "return 9"))
        self.reject()
        _, row = guard._implementation(Path.cwd(), self.target["impl_id"])
        self.target.update(row)
        self.reject()
