"""Single-lane terminal benchmark. Submitted as a self-contained MCP task."""

import hashlib
import json
import sys
from pathlib import Path

from ok_import.trackless_realm.trackless_realm import (
    KEEP_SUPPLY,
    ROUTE_SPECIAL,
    TERMINAL_ROWS,
    TracklessRealmTask,
)
from src.char.custom.CustomCharManager import CustomCharManager
from src.events import communicate
from src.sound_trigger.SoundCombatContext import SoundCombatContext
from src.tasks.NTEOneTimeTask import NTEOneTimeTask

LANE_PLAN = None


class _CombatExecutorView:
    """Expose the exclusive job's pause state to sound checks on both threads."""

    def __init__(self, executor, job):
        self.executor = executor
        self.job = job

    @property
    def paused(self):
        return (
            self.job.cancel_requested
            or self.executor.current_job is not self.job
            or self.executor.exclusive_owner != self.job.owner
            or not self.job.ignore_pause
        )

    def __getattr__(self, name):
        return getattr(self.executor, name)


def rotation_sources(loaded):
    """Read installed source metadata after combat without importing character code."""
    rows = []
    for name, module in loaded:
        source = getattr(sys.modules.get(module), "__file__", None)
        row = {"class": name, "sha256": None, "version": None}
        rows.append(row)
        if not source:
            continue
        path = Path(source)
        try:
            row["sha256"] = hashlib.sha256(path.read_bytes()).hexdigest()
            manifest = path.with_name("team.json")
            if manifest.is_file():
                data = json.loads(manifest.read_bytes())
                version = data.get("version") if isinstance(data, dict) else None
                if isinstance(version, str) and len(version) <= 48:
                    row["version"] = version
        except (OSError, ValueError):
            row["metadata_error"] = True
    return rows


class Task(TracklessRealmTask):
    _combat_executor = None

    @property
    def executor(self):
        return self._combat_executor or super().executor

    def load_config(self):
        """Keep the MCP task's temporary settings in memory."""
        self.config = self.default_config.copy()

    def reset_to_start(self):
        pass

    def verify_start_state(self):
        return True

    def _ensure_sound_ready(self):
        if not self.sound_config.get("Enable Sound Trigger", True):
            self.log_info("BENCH_SOUND=disabled")
            return "disabled"
        context = SoundCombatContext()
        if not context.is_active:
            communicate.start_success.emit()

        def listening():
            listener = context.listener
            return listener is not None and listener.is_running

        if not self.wait_until(listening, time_out=20, raise_if_not_found=False):
            raise RuntimeError("Sound trigger enabled but listener unavailable")
        self.log_info("BENCH_SOUND=listening")
        return "listening"

    def _labels(self, regions):
        self.next_frame()
        boxes = [
            self.box_of_screen(x / 960, y / 540, r / 960, b / 540, name=f"lane_{i}")
            for i, (x, y, r, b) in enumerate(regions)
        ]
        return [
            "".join(box.name.split()).replace("?", "？") if box else ""
            for box in self.ocr_batch(boxes, frame=self.frame, threshold=0.90)
        ]

    def _open_terminal(self):
        self.next_frame()
        if not self.is_prep_open():
            if not self.is_route_panel_open():
                raise RuntimeError("Open the route map or terminal preparation page first")
            self.select_route(ROUTE_SPECIAL)
            if not self.select_floor(12):
                raise RuntimeError("Terminal ticket unavailable")
        if self._labels([(403, 77, 457, 103)]) != ["终点站"]:
            raise RuntimeError("Terminal heading unconfirmed")
        before = self._terminal_records()
        if before is None:
            raise RuntimeError("Three-lane baseline unconfirmed")
        return before

    def _clear_one(self, before):
        lane = self._terminal_line
        self.executor.check_enabled(check_pause=False)
        self.operate_click(705 / 960, 89 / 540, after_sleep=0.7)
        regions = [(390, 246, 566, 298), (340, 342, 418, 370), (544, 342, 615, 370)]
        expected = [f"是否重置{lane}？", "取消", "确认"]
        for _ in range(2):
            self.sleep(0.15)
            if self._labels(regions) != expected:
                raise RuntimeError("Reset dialog mismatch; no confirmation sent")
        self.executor.check_enabled(check_pause=False)
        self.log_info("MCP_EFFECT=requested")
        self.operate_click(579 / 960, 356 / 540, after_sleep=1)
        cleared = self._terminal_records()
        if cleared != {**before, lane: None}:
            raise RuntimeError("Reset result uncertain; inspect before any new attempt")
        self.log_info("MCP_EFFECT=observed")
        self.log_info(f"TERMINAL cleared={cleared}")
        return cleared

    def _check_bindings(self):
        manager = CustomCharManager()
        characters = manager.get_all_characters()
        if not any(c["feature_ids"] for c in characters.values()) and not (
            self._has_usable_fixed_slot(manager, characters)
        ):
            raise RuntimeError("Check character features or fixed rotation bindings")

    def _measure(self, before):
        lane = self._terminal_line
        if before[lane] is not None and not self._reset_requested:
            return {"status": "preserved", "times": before}
        self._check_bindings()
        sound = self._ensure_sound_ready()
        if (not self._prepare_terminal_line() or self._terminal_records() != before
                or not self._terminal_selected() or not self._line_is_full(lane)):
            raise RuntimeError("Lane, lineup or records changed before challenge")
        baseline = self._clear_one(before) if before[lane] is not None else before
        self._baseline = baseline
        after = self._challenge_terminal_line(lane, baseline, 0, 0)
        if (self._loaded != lane or not self._durations or after[lane] is None
                or after != {**baseline, lane: after[lane]}):
            raise RuntimeError("Challenge or lane settlement unconfirmed")
        return {
            "status": "measured", "times": after, "sound": sound, "sound_actions": self._actions,
            "sources": rotation_sources(self._roster),
        }

    def click_start_challenge(self):
        lane = self._terminal_line
        if (lane != self._target or self._terminal_records() != self._baseline
                or not self._terminal_selected() or not self._line_is_full(lane)):
            raise RuntimeError("Refusing to start an unverified lane")
        self.executor.check_enabled(check_pause=False)
        return super().click_start_challenge()

    def start_station(self, *args, **kwargs):
        if self._terminal_line != self._target or self._loaded is not None:
            raise RuntimeError("Only one selected lane may start")
        super().start_station(*args, **kwargs)
        self._loaded = self._terminal_line
        self.log_info(f"TERMINAL loaded={self._loaded}")

    def combat_once(self, *args, **kwargs):
        executor = self.executor
        job = executor.current_job
        if (executor.paused and executor.current_task is self and job is not None
                and job.ignore_pause and job.owner == executor.exclusive_owner
                and (job.owner or "").startswith("mcp:")):
            self._combat_executor = _CombatExecutorView(executor, job)
        start = self.clock.now()
        seq = self.sound_action_seq
        try:
            return super().combat_once(*args, **kwargs)
        finally:
            self._combat_executor = None
            self._durations.append(self.clock.now() - start)
            self.log_info(f"SEASON_COMBAT={self._durations[-1]:.3f}")
            self._actions += self.sound_action_seq - seq
            self._roster = [(type(c).__name__, type(c).__module__) for c in self.chars]

    def ensure_main(self, *args, **kwargs):
        return True

    def run(self):
        if LANE_PLAN is None:
            raise RuntimeError("Use workflow.py lane to select a single lane")
        lane, reset, version, digest = LANE_PLAN
        plugin = Path("ok_import/trackless_realm")
        source = plugin / "trackless_realm.py"
        if (lane not in TERMINAL_ROWS or type(reset) is not bool
                or hashlib.sha256(source.read_bytes()).hexdigest() != digest
                or json.loads((plugin / "manifest.json").read_bytes())["version"] != version):
            raise RuntimeError("Lane plan or plugin changed")
        job = self.executor.current_job
        if (job is None or not (job.owner or "").startswith("mcp:")
                or self.executor.exclusive_owner != job.owner):
            raise RuntimeError("Exclusive MCP job required")
        original = self.config
        try:
            self.config = {
                **self.default_config, self.CONF_ROUTE: ROUTE_SPECIAL,
                self.CONF_CLAIM_REWARD: False, self.CONF_KEEP_TERMINAL: True,
                self.CONF_SUPPLY_BUDGET: 0, self.CONF_TERMINAL_RETRIES: 0,
                **{f"{line}补给": KEEP_SUPPLY for line in TERMINAL_ROWS},
            }
            self._target = self._terminal_line = lane
            self._reset_requested = reset
            self._station_rows = {lane: TERMINAL_ROWS[lane]}
            self._confirm_dialog_stuck = self._actions = 0
            self._preset_baselines = {}
            self._lower_handoff = self._watch_line_switch = False
            self._line_poll_timer = self._loaded = self._supply_active_line = None
            self._smart_enemies = {}
            self._smart_casualties = set()
            self._durations = []
            self._roster = []
            NTEOneTimeTask.run(self)
            self.start_rounds()
            before = self._open_terminal()
            self.log_info(f"TERMINAL version={version} before={before}")
            self.log_info(f"TERMINAL target={lane} reset={reset}")
            result = self._measure(before)
            self.log_info(f"TERMINAL after={result['times']}")
            return {**result, "mode": "lane", "lane": lane, "version": version, "station": 12}
        finally:
            self.config = original
            self._terminal_line = self._station_rows = self._combat_executor = None
