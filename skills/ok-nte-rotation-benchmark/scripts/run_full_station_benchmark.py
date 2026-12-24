"""MCP run-task entry for both halves, starting on the route map."""

import hashlib
import json
import os
import sys
from pathlib import Path

from src.events import communicate
from src.sound_trigger.SoundCombatContext import SoundCombatContext
from src.tasks.NTEOneTimeTask import NTEOneTimeTask
from ok_import.trackless_realm.trackless_realm import (
    PRESET_MAX_TEAM,
    PRESET_MIN_TEAM,
    ROUTE_SPECIAL,
    ROUTE_STATION_COUNT,
    RoundAbort,
    TracklessRealmTask,
)

EXPECTED_PRESETS = None


class _Half:
    def __init__(self):
        self.first = None
        self.sample_count = 0
        self.tail = []
        self.elapsed = 0.0
        self.entered_at = None
        self.entry_sec = None
        self.ended_at = None
        self.settlement_sec = None
        self.settlement_hud = None
        self.actions = 0
        self.loaded = []
        self.poll = None
        self.outlier = None

    def result(self):
        last = self.tail[-1] if self.tail else None
        seconds = None
        if self.sample_count >= 2 and self.first and last:
            start = int(self.first[:2]) * 60 + int(self.first[3:])
            end = int(last[:2]) * 60 + int(last[3:])
            if start >= end:
                seconds = start - end
        return {
            "hud_first": self.first,
            "hud_sample_count": self.sample_count,
            "hud_last": last,
            "hud_seconds": seconds,
            "elapsed_sec": round(self.elapsed, 2),
            "entry_sec": self.entry_sec,
            "settlement_sec": self.settlement_sec,
            "settlement_hud": self.settlement_hud,
            "sound_actions": self.actions,
            "loaded_chars": self.loaded,
            "hud_samples_tail": self.tail,
        }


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
    _current_half = None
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

    def sleep_check(self):
        super().sleep_check()
        if self._sampling and not self._lower_handoff and not self.sleep_check_skip.check_combat:
            self._sample_timer()

    def _sample_timer(self):
        half = self._halves[self._current_half]
        if half.poll is not None and not half.poll.expired():
            return
        half.poll = self.clock.timer(timeout=self._interval)
        with self.skip_sleep_checks() as skip:
            skip.check_combat = True
            value = self.read_station_timer()
        if value is None:
            return
        if value > "10:00" or value[-2:] > "59":
            self.log_info(f"HUD_TIMER_OUT_OF_RANGE={value}")
            return
        if half.tail:
            prev = half.tail[-1]
            current = int(value[:2]) * 60 + int(value[3:])
            last = int(prev[:2]) * 60 + int(prev[3:])
            if not -60 <= current - last <= 2:
                if half.outlier is None or not -60 <= current - half.outlier <= 2:
                    half.outlier = current
                    self.log_info(f"HUD_TIMER_OUTLIER={value} prev={prev}")
                    return
                self.log_info(f"HUD_TIMER_REANCHOR={value} prev={prev}")
        half.outlier = None
        half.sample_count += 1
        if half.first is None:
            half.first = value
        half.tail.append(value)
        del half.tail[:-6]

    def _log_half(self, name):
        for key, value in self._halves[name].result().items():
            if key != "hud_samples_tail":
                label = "ELAPSED" if key == "elapsed_sec" else key.upper()
                self.log_info(f"BENCH_{name.upper()}_{label}={value}")

    def _read_settlement_timer(self, last):
        if not last:
            return None
        value = self.read_station_timer()
        if not value or value[-2:] > "59":
            return None
        delta = (int(last[:2]) - int(value[:2])) * 60 + int(last[3:]) - int(value[3:])
        if not 0 <= delta <= 10:
            return None
        self.next_frame()
        return value if self.read_station_timer() == value else None

    def fight_station(self):
        self._halves["upper"].entered_at = self.clock.now()
        super().fight_station()
        lower = self._halves["lower"]
        if lower.ended_at is not None:
            lower.settlement_sec = round(self.clock.now() - lower.ended_at, 2)
            if lower.tail:
                lower.settlement_hud = self._read_settlement_timer(lower.tail[-1])

    def _enter_lower(self):
        if self._current_half == "upper" and not self._sampling:
            self._current_half = "lower"
            self._halves["lower"].entered_at = self.clock.now()
            self._log_half("upper")

    def info_set(self, key, value):
        if key == "当前半场" and value == "下行线":
            self._enter_lower()
        return super().info_set(key, value)

    def read_station_line(self, *, strict=False):
        line = super().read_station_line(strict=strict)
        if strict and line == "下行线":
            self._enter_lower()
        return line

    def combat_once(self, wait_combat_time=200, max_combat_time=1200, *args, **kwargs):
        half = self._halves[self._current_half]
        remaining = self._timeout - half.elapsed
        if remaining <= 0:
            raise RoundAbort(f"{self._current_half} combat timeout")
        start = self.clock.now()
        if half.entry_sec is None and half.entered_at is not None:
            half.entry_sec = round(start - half.entered_at, 2)
        seq_start = self.sound_action_seq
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
        try:
            self._sample_timer()
            result = super().combat_once(
                wait_combat_time, min(max_combat_time, remaining), *args, **kwargs
            )
        finally:
            self._combat_executor = None
            self._sampling = False
            half.ended_at = self.clock.now()
            half.elapsed += half.ended_at - start
            half.actions += self.sound_action_seq - seq_start
            half.loaded = [(type(c).__name__, type(c).__module__) for c in self.chars]
            if self._lower_handoff:
                self._enter_lower()
        if half.elapsed >= self._timeout:
            raise RoundAbort("Half combat timeout")
        return result

    def _exit_to_platform(self):
        start = self.clock.now()
        self.exit_run()
        stable = 0

        def at_platform():
            nonlocal stable
            visible = (
                self.is_in_team() and not self.is_route_panel_open() and not self.is_prep_open()
                and not self.read_station_line() and self.read_wave() is None
            )
            stable = stable + 1 if visible else 0
            return stable >= 2

        if not self.wait_until(at_platform, time_out=10, raise_if_not_found=False):
            self.log_info("EXITED_TO_PLATFORM=False")
            raise RuntimeError("Return to platform unconfirmed after station clearance")
        elapsed = round(self.clock.now() - start, 2)
        self.log_info(f"EXITED_TO_PLATFORM=True exit_sec={elapsed}")
        return elapsed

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
        station = _setting("STATION", 12, 1, ROUTE_STATION_COUNT[ROUTE_SPECIAL])
        if station == 12 and hasattr(TracklessRealmTask, "_run_terminal"):
            raise ValueError("Three-lane terminal requires independent records, not a half run")
        team = _setting("UPPER_TEAM", 3, PRESET_MIN_TEAM, PRESET_MAX_TEAM)
        lower_team = _setting("LOWER_TEAM", 2, PRESET_MIN_TEAM, PRESET_MAX_TEAM)
        timeout = _setting("COMBAT_TIMEOUT", 360, 1, 600)
        interval = _setting("POLL_INTERVAL", 2.0, 0.3, 60, float)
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
        original = self.config
        temporary = {
            "_timeout": timeout,
            "_interval": interval,
            "_current_half": "upper",
            "_halves": {"upper": _Half(), "lower": _Half()},
            "_confirm_dialog_stuck": 0,
            "_preset_baselines": {},
            "_watch_line_switch": False,
            "_lower_handoff": False,
            "_line_poll_timer": None,
            "_sampling": False,
            "_combat_executor": None,
            "STATION_MAX_SECONDS": max(self.STATION_MAX_SECONDS, timeout * 2 + 120),
        }
        previous = {key: vars(self)[key] for key in temporary if key in vars(self)}
        try:
            vars(self).update(temporary)
            self.config = {
                **original,
                self.CONF_ROUTE: ROUTE_SPECIAL,
                self.CONF_UPPER_TEAM: team,
                self.CONF_LOWER_TEAM: lower_team,
            }
            NTEOneTimeTask.run(self)
            self.leave_station_if_inside()
            sound = self._ensure_sound_ready()
            self.start_rounds()
            self._reset_combat_state()
            self.ensure_route_panel(ROUTE_SPECIAL)
            self.select_route(ROUTE_SPECIAL)
            self.run_station(ROUTE_SPECIAL, station, first=True)
            upper, lower = self._halves["upper"], self._halves["lower"]
            if not upper.loaded or not lower.loaded:
                raise RoundAbort("Missing combat data for one or both halves")
            self._log_half("lower")
            self.log_info(f"BENCH_SOUND_ACTIONS={upper.actions + lower.actions}")
            exit_sec = self._exit_to_platform()
            return {
                "status": "station_cleared",
                "exited_to_platform": True,
                "exit_sec": exit_sec,
                "mode": "full",
                "combat_timeout": timeout,
                "poll_interval": interval,
                "sound": sound,
                "sound_actions": upper.actions + lower.actions,
                "station": station,
                "upper_team": team,
                "lower_team": lower_team,
                "total_elapsed_sec": round(upper.elapsed + lower.elapsed, 2),
                "sources": rotation_sources(upper.loaded + lower.loaded),
                "upper": upper.result(),
                "lower": lower.result(),
            }
        finally:
            self.config = original
            for key in temporary:
                vars(self).pop(key, None)
            vars(self).update(previous)
            self._reset_combat_state()
