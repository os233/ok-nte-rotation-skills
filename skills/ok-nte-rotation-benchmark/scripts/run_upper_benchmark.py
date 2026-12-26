"""MCP run-task entry for one upper half, starting on the route map."""

import hashlib
import json
import os
import sys
from collections import deque
from pathlib import Path

from src.events import communicate
from src.sound_trigger.SoundCombatContext import SoundCombatContext
from src.tasks.NTEOneTimeTask import NTEOneTimeTask
from ok_import.trackless_realm.trackless_realm import (
    FORMATION_AVATAR_X,
    FORMATION_AVATAR_Y,
    FORMATION_SLOT_RADIUS,
    PRESET_MAX_TEAM,
    PRESET_MIN_TEAM,
    ROUTE_SPECIAL,
    ROUTE_STATION_COUNT,
    TracklessRealmTask,
    formation_slot_has_avatar,
)

EXPECTED_PRESETS = None


def _setting(key, default, low, high, convert=int):
    name = "OK_NTE_BENCH_" + key
    raw = os.getenv(name, str(default))
    message = f"{name} must be {convert.__name__} in [{low}, {high}]"
    try:
        value = convert(raw)
    except ValueError:
        raise ValueError(message) from None
    if not low <= value <= high:
        raise ValueError(message)
    return value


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
    _sampling = False
    _lower_team = None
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

    def ensure_preset_formation(self, *, lines=("上行线",)):
        if self._lower_team is None:
            if lines != ("上行线",):
                raise ValueError("Upper half only")
        else:
            if lines not in (("上行线",), ("上行线", "下行线")):
                raise ValueError("Expected upper line first, optionally followed by lower line")
            lines = ("上行线", "下行线")
        if not super().ensure_preset_formation(lines=lines):
            return False
        if self._lower_team is not None:
            return True
        y = FORMATION_AVATAR_Y["下行线"] - 8
        for _ in range(2):
            self.next_frame()
            self._lower_avatar_slots = [
                slot for slot, x in enumerate(FORMATION_AVATAR_X, 1)
                if formation_slot_has_avatar(self._avatar_crop(x, y, FORMATION_SLOT_RADIUS))
            ]
            if self._lower_avatar_slots:
                return True
        raise RuntimeError("未识别到下行角色, 请用 --lower 指定与上行不重叠的预设")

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

    def sleep_check(self):
        super().sleep_check()
        if self._sampling and not self._lower_handoff and not self.sleep_check_skip.check_combat:
            self._sample_timer()

    def _sample_timer(self):
        if self._poll is not None and not self._poll.expired():
            return
        self._poll = self.clock.timer(timeout=self._interval)
        with self.skip_sleep_checks() as skip:
            skip.check_combat = True
            value = self.read_station_timer()
        if value is not None and (value > "10:00" or value[-2:] > "59"):
            self.log_info(f"HUD_TIMER_OUT_OF_RANGE={value}")
            return
        if value is not None:
            minutes, seconds = map(int, value.split(":"))
            current = minutes * 60 + seconds
            if self._last_valid_sec is not None and not -60 <= current - self._last_valid_sec <= 2:
                if self._outlier_sec is None or not -60 <= current - self._outlier_sec <= 2:
                    self.log_info(f"HUD_TIMER_OUTLIER={value} prev={self._tail[-1]}")
                    self._outlier_sec = current
                    return
                self.log_info(f"HUD_TIMER_REANCHOR={value} prev={self._tail[-1]}")
            self._last_valid_sec = current
            self._outlier_sec = None
            if self._first is None:
                self._first = value
                self.log_info(f"HUD_TIMER_FIRST={value}")
            self._sample_count += 1
            self._tail.append(value)

    def fight_station(self):
        entered_at = self.clock.now()
        if not self.wait_until(
            lambda: self.read_station_line() == "上行线",
            time_out=self.HALF_SWITCH_WAIT,
            raise_if_not_found=False,
        ):
            raise RuntimeError("Upper half not confirmed")
        trigger_timer = self.clock.timer(timeout=45)
        while not self.in_combat() and not trigger_timer.expired():
            if self.handle_buff_popup():
                self.sleep(0.3)
                continue
            self.walk_to_trigger()
            self.sleep(0.5)
        if self.read_station_line() != "上行线" or not self.in_combat():
            raise RuntimeError("Upper combat not confirmed")
        if not any(char.char_id != "unknown" for char in self.chars):
            self._abort_unknown_team()

        self._watch_line_switch = True
        self._line_poll_timer = None
        executor = self.executor
        job = executor.current_job
        if (
            executor.paused
            and executor.current_task is self
            and job is not None
            and job.ignore_pause
            and job.owner == executor.exclusive_owner
            and (job.owner or "").startswith("mcp:")
        ):
            self._combat_executor = _CombatExecutorView(executor, job)
        self._sampling = True
        start = self.clock.now()
        self._entry_sec = round(start - entered_at, 2)
        try:
            self._sample_timer()
            self.combat_once(wait_combat_time=5, max_combat_time=self._timeout)
        finally:
            self._combat_executor = None
            self._sampling = False
            self._watch_line_switch = False
            self._loaded = [(type(c).__name__, type(c).__module__) for c in self.chars]
            self.log_info(f"LOADED_CHARS={self._loaded}")
            self.log_info(f"BENCH_SOUND_ACTIONS={self.sound_action_seq}")
            self.log_info(f"HUD_SAMPLE_COUNT={self._sample_count}")
            self.log_info(f"HUD_TIMER_LAST={self._tail[-1] if self._tail else None}")
            self.log_info(f"HUD_TIMER_TAIL={list(self._tail)}")

        if not self._lower_handoff and not self.wait_until(
            lambda: self.read_station_line(strict=True) == "下行线",
            time_out=self.HALF_SWITCH_WAIT,
            raise_if_not_found=False,
        ):
            raise RuntimeError("Upper clearance unconfirmed, no further combat")
        self._elapsed = round(self.clock.now() - start, 2)
        self.log_info(f"REACHED_LOWER_HALF=True elapsed_sec={self._elapsed}")

        exit_start = self.clock.now()
        self._exit_sec = None
        if self._exit_after_upper:
            self._station_quit_ok = False
            try:
                TracklessRealmTask.leave_station_if_inside(self)
                if not self._station_quit_ok:
                    raise RuntimeError("Station exit unconfirmed after upper clearance")
            except Exception as exc:
                self.log_error("EXITED_TO_PLATFORM=False", exc)
                raise
            self._exit_sec = round(self.clock.now() - exit_start, 2)
            self.log_info("EXITED_TO_PLATFORM=True")

    def _esc_quit_station(self):
        # The host's leave_station_if_inside only warns on failure and returns None.
        self._station_quit_ok = super()._esc_quit_station()
        return self._station_quit_ok

    def leave_station_if_inside(self):
        # The host can also call this hook during navigation recovery.
        if os.getenv("OK_NTE_BENCH_ALLOW_LEAVE_STATION", "0") == "1":
            return super().leave_station_if_inside()
        line = self.read_station_line()
        if line:
            raise RuntimeError(
                f"Already inside station ({line}). Obtain user authorization before setting "
                "OK_NTE_BENCH_ALLOW_LEAVE_STATION=1"
            )

    def run(self):
        if os.getenv("OK_NTE_BENCH_ALLOW_LEAVE_STATION", "0") not in ("0", "1"):
            raise ValueError("OK_NTE_BENCH_ALLOW_LEAVE_STATION must be 0 or 1")
        exit_after_upper = os.getenv("OK_NTE_BENCH_EXIT_AFTER_UPPER", "1")
        if exit_after_upper not in ("0", "1"):
            raise ValueError("OK_NTE_BENCH_EXIT_AFTER_UPPER must be 0 or 1")
        station = _setting("STATION", 12, 1, ROUTE_STATION_COUNT[ROUTE_SPECIAL])
        if station == 12 and hasattr(TracklessRealmTask, "_run_terminal"):
            raise ValueError("Three-lane terminal requires independent records, not a half run")
        team = _setting("UPPER_TEAM", 1, PRESET_MIN_TEAM, PRESET_MAX_TEAM)
        lower_team = None
        if os.getenv("OK_NTE_BENCH_LOWER_TEAM", "").strip():
            lower_team = _setting("LOWER_TEAM", 2, PRESET_MIN_TEAM, PRESET_MAX_TEAM)
        self._timeout = _setting("COMBAT_TIMEOUT", 360, 1, self.COMBAT_MAX_TIME)
        self._interval = _setting("POLL_INTERVAL", 2.0, 0.3, 60, float)
        if lower_team == team:
            raise ValueError(
                f"OK_NTE_BENCH_LOWER_TEAM must be {PRESET_MIN_TEAM}-{PRESET_MAX_TEAM} "
                "and different from upper"
            )

        if EXPECTED_PRESETS is not None:
            if EXPECTED_PRESETS != (station, team, lower_team):
                raise ValueError("MCP station or team differs from submitted plan")
            if os.getenv("OK_NTE_BENCH_ALLOW_LEAVE_STATION", "0") != "0":
                raise ValueError("Guarded submission cannot abandon an existing challenge")
            if exit_after_upper != "1":
                raise ValueError("Guarded submission requires automatic exit")
        original = self.config
        self._confirm_dialog_stuck = 0
        self._preset_baselines = {}
        self._first = self._poll = None
        self._exit_after_upper = exit_after_upper == "1"
        self._last_valid_sec = None
        self._outlier_sec = None
        self._sample_count = 0
        self._tail = deque(maxlen=6)
        try:
            self.config = {**original, self.CONF_ROUTE: ROUTE_SPECIAL, self.CONF_UPPER_TEAM: team}
            self._lower_team = lower_team
            self._lower_avatar_slots = None
            if lower_team is not None:
                self.config[self.CONF_LOWER_TEAM] = lower_team
            NTEOneTimeTask.run(self)
            self.leave_station_if_inside()
            sound = self._ensure_sound_ready()
            self.start_rounds()
            self._reset_combat_state()
            self.ensure_route_panel(ROUTE_SPECIAL)
            self.select_route(ROUTE_SPECIAL)
            self.run_station(ROUTE_SPECIAL, station, first=True)
            return {
                "status": "upper_cleared",
                "exited_to_platform": self._exit_after_upper and self._station_quit_ok,
                "mode": "upper",
                "station": station,
                "upper_team": team,
                "lower_team": lower_team,
                "lower_avatar_slots": self._lower_avatar_slots,
                "combat_timeout": self._timeout,
                "poll_interval": self._interval,
                "loaded_chars": self._loaded,
                "sources": rotation_sources(self._loaded),
                "exit_sec": self._exit_sec,
                "sound": sound,
                "sound_actions": self.sound_action_seq,
                "hud_sample_count": self._sample_count,
                "elapsed_sec": self._elapsed,
                "entry_sec": self._entry_sec,
                "hud_first": self._first,
                "hud_last": self._tail[-1] if self._tail else None,
                "hud_samples_tail": list(self._tail),
            }
        finally:
            self._lower_team = None
            self.config = original
            self._sampling = self._watch_line_switch = self._lower_handoff = False
            self._line_poll_timer = self._poll = None
            self._reset_combat_state()
