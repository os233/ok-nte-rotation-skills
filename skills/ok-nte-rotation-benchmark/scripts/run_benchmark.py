"""Unified MCP run-task entry for stations 1-12 (two-half and three-lane terminal)."""

import hashlib
import json
from collections import deque
from pathlib import Path

from ok_import.trackless_realm.trackless_realm import (
    FORMATION_AVATAR_X,
    FORMATION_AVATAR_Y,
    FORMATION_SLOT_RADIUS,
    KEEP_SUPPLY,
    PRESET_MAX_TEAM,
    PRESET_MIN_TEAM,
    ROUTE_SPECIAL,
    ROUTE_STATION_COUNT,
    TERMINAL_ROWS,
    RoundAbort,
    TracklessRealmTask,
    formation_slot_has_avatar,
)
from rotation_guard import (
    LANE_NAMES,
    arm_benchmark,
    benchmark_setting,
    capture_rotation,
    rotation_receipt,
)
from src.char.custom.CustomCharManager import CustomCharManager
from src.events import communicate
from src.sound_trigger.SoundCombatContext import SoundCombatContext
from src.tasks.NTEOneTimeTask import NTEOneTimeTask

BENCHMARK_PLAN = None
EXPECTED_ROTATIONS = {}
SIDE_BY_LINE = {value: key for key, value in LANE_NAMES.items()}
LOADOUT_CONFLICT_BOX = (0.20, 0.39, 0.80, 0.49)
LOADOUT_CONFLICT_BUTTONS_BOX = (0.30, 0.62, 0.70, 0.70)


def is_terminal_loadout_conflict(body_text: str, buttons_text: str) -> bool:
    body = "".join(body_text.split())
    buttons = "".join(buttons_text.split())
    has_body = (
        ("弧盘或空幕" in body and "变动" in body)
        or ("已通关阵容" in body and ("弧盘" in body or "空幕" in body))
    )
    has_button = "重置并继续挑战" in buttons or "调整弧盘或空幕" in buttons
    return has_body and has_button


class _Half:
    def __init__(self):
        self.first = None
        self.sample_count = 0
        self.tail = deque(maxlen=6)
        self.elapsed = 0.0
        self.entered_at = None
        self.entry_sec = None
        self.ended_at = None
        self.settlement_sec = None
        self.settlement_hud = None
        self.actions = 0
        self.loaded = []
        self.poll = None
        self.last_valid_sec = None
        self.outlier_sec = None

    def hud_seconds(self):
        last = self.tail[-1] if self.tail else None
        if self.sample_count >= 2 and self.first and last:
            start = int(self.first[:2]) * 60 + int(self.first[3:])
            end = int(last[:2]) * 60 + int(last[3:])
            if start >= end:
                return start - end
        return None

    def result(self):
        last = self.tail[-1] if self.tail else None
        return {
            "hud_first": self.first,
            "hud_sample_count": self.sample_count,
            "hud_last": last,
            "hud_seconds": self.hud_seconds(),
            "elapsed_sec": round(self.elapsed, 2),
            "entry_sec": self.entry_sec,
            "settlement_sec": self.settlement_sec,
            "settlement_hud": self.settlement_hud,
            "sound_actions": self.actions,
            "loaded_chars": self.loaded,
            "hud_samples_tail": list(self.tail),
        }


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


class Task(TracklessRealmTask):
    _sampling = False
    _load_sample = None
    _previous_load_sample = None
    _load_miss_count = 0
    _load_conflict_hits = 0
    _current_records = None
    _allow_leave_station = False
    _current_half = None
    _combat_executor = None
    _lower_team = None
    _station_kind = None
    _mode = None

    @property
    def executor(self):
        return self._combat_executor or super().executor

    def load_config(self):
        """Keep the MCP task's temporary settings in memory."""
        if not EXPECTED_ROTATIONS.keys() <= self.default_config.keys():
            raise RuntimeError("Installed plugin lacks the requested rotation settings")
        self.config = {**self.default_config, **EXPECTED_ROTATIONS}

    def reset_to_start(self):
        pass

    def verify_start_state(self):
        return True

    def _rotation_rows(self):
        if self._terminal_line:
            return (self._terminal_line,)
        if self._mode == "upper":
            return ("上行线",)
        return ("上行线", "下行线")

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

    def _sample_lower_avatar_slots(self):
        self.next_frame()
        y = FORMATION_AVATAR_Y["下行线"] - 8
        return [
            slot for slot, x in enumerate(FORMATION_AVATAR_X, 1)
            if formation_slot_has_avatar(self._avatar_crop(x, y, FORMATION_SLOT_RADIUS))
        ]

    def _line_matches_target_roster(self, line, target_ids):
        if len(target_ids) != 4 or len(set(target_ids)) != 4:
            return False
        manager = CustomCharManager()
        if self._terminal_line == line:
            return bool(self._benchmark_portraits_match(manager, target_ids))
        candidates = [
            key for key, char in manager.get_all_characters().items()
            if char.get("feature_ids")
        ]
        if not candidates:
            return False
        without_hover = getattr(self, "_read_formation_without_hover", None)
        for _ in range(2):
            def read_row():
                y = self._active_rows[line]
                return [
                    self._avatar_crop(x, y, FORMATION_SLOT_RADIUS)
                    for x in self._avatar_xs
                ]

            if callable(without_hover):
                crops = without_hover(read_row, line)
            else:
                self.next_frame()
                crops = read_row()
            for image, expected in zip(crops, target_ids, strict=True):
                matches = [
                    key for key in candidates
                    if manager.match_feature(self, image, target_char=key)[0]
                ]
                if matches != [expected]:
                    return False
        return True

    def _target_ids(self, line):
        return [row["char_id"] for row in self._benchmark_teams.get(line, ())]

    def _select_terminal_line(self):
        if self._terminal_selected():
            return True
        line = self._terminal_line
        self.operate_click(self._row_x / 1920, self._active_rows[line] / 1080, after_sleep=0.7)
        return self._terminal_selected()

    def _prepare_terminal_line(self, *, verify_only=False):
        line = self._terminal_line
        if not verify_only and getattr(self, "_prepared_lane", None) == line:
            return bool(self._terminal_selected() and self._line_is_full(line))
        if not self._select_terminal_line():
            return False
        target_ids = self._target_ids(line)
        if self._line_is_full(line) and self._line_matches_target_roster(line, target_ids):
            self._formation_actions[line] = "matched_existing"
            self._prepared_lane = line
            self.log_info(f"TERMINAL formation={line}:matched_existing")
            return True
        if verify_only:
            raise RuntimeError(f"{line}: current four-slot lineup does not match; verify-only")
        preset = self._preset_team(line)
        self.log_info(f"TERMINAL formation={line}:applying_preset_{preset}")
        if not TracklessRealmTask.ensure_preset_formation(self, lines=(line,)):
            if self._current_records.get(line) is not None and not self._reset_done.get(line):
                raise RuntimeError(
                    f"{line} 未重置且现有阵容与预设队伍{preset}不一致\uff0c尝试换队未通过\uff1b"
                    "可能因未重置被锁定或角色被其他行线占用\uff0c已中止且该行未执行重置"
                )
            raise RuntimeError(f"{line} 套用预设队伍{preset}失败\uff0c已中止")
        if not self._terminal_selected() or not self._line_is_full(line):
            return False
        self._formation_actions[line] = f"applied_preset_{preset}"
        self._prepared_lane = line
        return True

    def ensure_preset_formation(self, *, lines=None):
        if self._terminal_line:
            return super().ensure_preset_formation(lines=lines)
        if self._mode == "upper":
            if self._lower_team is None:
                if lines not in (None, ("上行线",)):
                    raise ValueError("Upper half only")
                self._lower_avatar_slots_before = self._sample_lower_avatar_slots()
                upper_ids = self._target_ids("上行线")
                if (
                    self._lower_avatar_slots_before
                    and self._line_is_full("上行线")
                    and self._line_matches_target_roster("上行线", upper_ids)
                ):
                    self._formation_actions["上行线"] = "matched_existing"
                    self._lower_avatar_slots = list(self._lower_avatar_slots_before)
                    return True
                apply_lines = ("上行线",)
            else:
                if lines not in (None, ("上行线",), ("上行线", "下行线")):
                    raise ValueError("Expected upper line first, optionally followed by lower line")
                to_apply = [
                    line for line in ("上行线", "下行线")
                    if not (
                        self._line_is_full(line)
                        and self._line_matches_target_roster(line, self._target_ids(line))
                    )
                ]
                if not to_apply:
                    self._formation_actions["上行线"] = "matched_existing"
                    self._formation_actions["下行线"] = "matched_existing"
                    return True
                apply_lines = tuple(to_apply)
            if not super().ensure_preset_formation(lines=apply_lines):
                return False
            for line in apply_lines:
                self._formation_actions[line] = f"applied_preset_{self._preset_team(line)}"
            if self._lower_team is not None:
                return True
            for _ in range(2):
                self._lower_avatar_slots = self._sample_lower_avatar_slots()
                if self._lower_avatar_slots:
                    return True
            raise RuntimeError("未识别到下行角色, 请用 --lower 指定与上行不重叠的预设")

        requested = tuple(lines) if lines is not None else ("上行线", "下行线")
        to_apply = [
            line for line in requested
            if not (
                self._line_is_full(line)
                and self._line_matches_target_roster(line, self._target_ids(line))
            )
        ]
        if not to_apply:
            for line in requested:
                self._formation_actions[line] = "matched_existing"
            return True
        if not super().ensure_preset_formation(lines=tuple(to_apply)):
            return False
        for line in to_apply:
            self._formation_actions[line] = f"applied_preset_{self._preset_team(line)}"
        for line in requested:
            if line not in to_apply:
                self._formation_actions[line] = "matched_existing"
        if to_apply == ["上行线"] and "下行线" in requested and not self._line_is_full("下行线"):
            if not super().ensure_preset_formation(lines=("下行线",)):
                return False
            self._formation_actions["下行线"] = f"applied_preset_{self._preset_team('下行线')}"
        return True

    def _open_terminal(self, station):
        self.next_frame()
        prep_open = self.is_prep_open()
        if prep_open and self._labels([(403, 77, 457, 103)]) != ["终点站"]:
            self.leave_station_panels()
            self.next_frame()
            prep_open = self.is_prep_open()
        if not prep_open:
            self.ensure_route_panel(ROUTE_SPECIAL)
            self.select_route(ROUTE_SPECIAL)
            if not self.select_floor(station):
                if not self.goto_station_node(ROUTE_SPECIAL, station):
                    raise RuntimeError("Terminal ticket and node unavailable")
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
        if not any(c.get("feature_ids") for c in characters.values()):
            raise RuntimeError("Terminal lane requires character portrait features")
        return characters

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
        current = int(value[:2]) * 60 + int(value[3:])
        if half.last_valid_sec is not None and not -60 <= current - half.last_valid_sec <= 2:
            prev = half.tail[-1] if half.tail else value
            if half.outlier_sec is None or not -60 <= current - half.outlier_sec <= 2:
                self.log_info(f"HUD_TIMER_OUTLIER={value} prev={prev}")
                half.outlier_sec = current
                return
            self.log_info(f"HUD_TIMER_REANCHOR={value} prev={prev}")
        half.last_valid_sec = current
        half.outlier_sec = None
        if half.first is None:
            half.first = value
            if self._mode == "upper":
                self.log_info(f"HUD_TIMER_FIRST={value}")
        half.sample_count += 1
        half.tail.append(value)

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

    def _enter_lower(self):
        if self._mode == "full" and self._current_half == "upper" and not self._sampling:
            self._current_half = "lower"
            self._halves["lower"].entered_at = self.clock.now()
            self._log_half("upper")

    def info_set(self, key, value):
        if self._mode == "full" and key == "当前半场" and value == "下行线":
            self._enter_lower()
        return super().info_set(key, value)

    def _observe_load(self, key, value, *, complete):
        """Emit changed terminal load checks. Missing fields were short-circuited."""
        if self._load_sample is None:
            return
        self._load_sample[key] = value
        if complete:
            if self._load_sample != self._previous_load_sample:
                self.log_info("STATION_LOAD " + json.dumps(self._load_sample, ensure_ascii=False))
                self._previous_load_sample = self._load_sample
            self._load_sample = {}

    def handle_confirm_dialog(self):
        handled = super().handle_confirm_dialog()
        self._observe_load("handle_confirm_dialog", handled, complete=handled)
        return handled

    def handle_buff_popup(self):
        handled = super().handle_buff_popup()
        self._observe_load("handle_buff_popup", handled, complete=handled)
        return handled

    def _check_terminal_loadout_conflict(self):
        self._load_miss_count += 1
        if self._load_conflict_hits == 0 and (
            self._load_miss_count < 2 or self._load_miss_count % 2 != 0
        ):
            return
        body = self._ocr_text(LOADOUT_CONFLICT_BOX, "loadout_conflict")
        compact = "".join(body.split())
        if not (
            ("弧盘或空幕" in compact and "变动" in compact)
            or ("已通关阵容" in compact and ("弧盘" in compact or "空幕" in compact))
        ):
            self._load_conflict_hits = 0
            return
        buttons = self._ocr_text(LOADOUT_CONFLICT_BUTTONS_BOX, "loadout_conflict_btns")
        if not is_terminal_loadout_conflict(body, buttons):
            self._load_conflict_hits = 0
            return
        self._load_conflict_hits += 1
        if self._load_conflict_hits < 2:
            return
        self.log_info(
            "STATION_LOAD "
            + json.dumps(
                {"loadout_conflict": True, "body": body, "buttons": buttons},
                ensure_ascii=False,
            )
        )
        other_cleared = [
            other for other, sec in (self._current_records or {}).items()
            if other != self._terminal_line and sec is not None
        ]
        target_cleared = (self._current_records or {}).get(self._terminal_line) is not None
        self.log_info(f"TERMINAL loadout_conflict={self._terminal_line}")
        reset_lines = [line for line in TERMINAL_ROWS if getattr(self, "_reset_done", {}).get(line)]
        reset_summary = f"本轮已重置：{'、'.join(reset_lines)}" if reset_lines else "本轮未执行重置"
        actions = f"{reset_summary}。未确认入场, 未点击弹窗重置。"
        if other_cleared:
            self.log_error(
                "终点站开战被弧盘/空幕占用弹窗拦截：检测到已通关阵容"
                f"（含其他路线：{'、'.join(other_cleared)}）的角色/弧盘/空幕变动或占用\uff0c"
                f"请核对占用的角色或装备。{actions}"
            )
        elif target_cleared:
            self.log_error(
                "终点站未重置开战被拦截：检测到已通关阵容的弧盘或空幕发生变动\uff0c"
                f"{actions}"
            )
        else:
            self.log_error(
                "终点站开战被弧盘/空幕占用弹窗拦截：检测到已通关阵容的弧盘或空幕发生变动\uff0c"
                f"{actions}"
            )
        raise RoundAbort("station loadout conflict")

    def is_in_team(self, frame=None):
        team = super().is_in_team(frame=frame)
        if self._load_sample is not None:
            self._observe_load("is_in_team", bool(team), complete=not team)
            if team:
                self._load_miss_count = self._load_conflict_hits = 0
            else:
                self._check_terminal_loadout_conflict()
        return team

    def read_wave(self):
        wave = super().read_wave()
        self._observe_load("read_wave", wave, complete=True)
        return wave

    def read_station_line(self, *, strict=False):
        line = super().read_station_line(strict=strict)
        if self._load_sample is not None:
            self._observe_load("read_station_line", line, complete=line != self._terminal_line)
        if self._mode == "full" and strict and line == "下行线":
            self._enter_lower()
        return line

    def click_start_challenge(self):
        if self._station_kind == "terminal":
            lane = self._terminal_line
            if (
                lane != self._target
                or self._terminal_records() != self._baseline
                or not self._terminal_selected()
                or not self._line_is_full(lane)
            ):
                raise RuntimeError("Refusing to start an unverified lane")
        self.executor.check_enabled(check_pause=False)
        clicked = super().click_start_challenge()
        if clicked and self._station_kind == "terminal":
            self._load_sample = {}
            self._load_miss_count = self._load_conflict_hits = 0
        return clicked

    def start_station(self, *args, **kwargs):
        if self._station_kind == "terminal":
            if self._terminal_line != self._target or self._loaded_lane == self._terminal_line:
                raise RuntimeError("Only one planned terminal lane start at a time")
            try:
                super().start_station(*args, **kwargs)
            finally:
                self._load_sample = self._previous_load_sample = None
                self._load_miss_count = self._load_conflict_hits = 0
            self._loaded_lane = self._terminal_line
            self.log_info(f"TERMINAL loaded={self._loaded_lane}")
            return
        super().start_station(*args, **kwargs)

    def combat_once(self, wait_combat_time=200, max_combat_time=1200, *args, **kwargs):
        if self._station_kind == "terminal":
            side = self._current_half
            lane = LANE_NAMES[side]
            capture_rotation(self, lane)
            half = self._halves[side]
            remaining = self._timeout - half.elapsed
            if remaining <= 0:
                raise RoundAbort(f"{side} combat timeout")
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
            start = self.clock.now()
            if half.entry_sec is None and half.entered_at is not None:
                half.entry_sec = round(start - half.entered_at, 2)
            seq_start = self.sound_action_seq
            self._sampling = True
            try:
                self._sample_timer()
                return super().combat_once(
                    wait_combat_time, min(max_combat_time, remaining), *args, **kwargs
                )
            finally:
                self._combat_executor = None
                self._sampling = False
                now = self.clock.now()
                duration = now - start
                half.ended_at = now
                half.elapsed += duration
                self._durations.append(duration)
                self.log_info(f"SEASON_COMBAT={duration:.3f}")
                delta_actions = self.sound_action_seq - seq_start
                half.actions += delta_actions
                self._actions += delta_actions
                half.loaded = [(type(c).__name__, type(c).__module__) for c in self.chars]
        if self._mode == "upper":
            capture_rotation(self, "上行线")
            half = self._halves["upper"]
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
            half.entry_sec = round(start - half.entered_at, 2)
            try:
                self._sample_timer()
                return super().combat_once(wait_combat_time, max_combat_time, *args, **kwargs)
            finally:
                self._combat_executor = None
                self._sampling = False
                self._watch_line_switch = False
                half.loaded = [(type(c).__name__, type(c).__module__) for c in self.chars]
                self.log_info(f"LOADED_CHARS={half.loaded}")
                self.log_info(f"BENCH_SOUND_ACTIONS={self.sound_action_seq}")
                self.log_info(f"HUD_SAMPLE_COUNT={half.sample_count}")
                self.log_info(f"HUD_TIMER_LAST={half.tail[-1] if half.tail else None}")
                self.log_info(f"HUD_TIMER_TAIL={list(half.tail)}")

        line = "上行线" if self._current_half == "upper" else "下行线"
        capture_rotation(self, line)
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

    def fight_station(self):
        if self._station_kind == "terminal":
            return super().fight_station()
        if self._mode == "full":
            self._halves["upper"].entered_at = self.clock.now()
            super().fight_station()
            lower = self._halves["lower"]
            if lower.ended_at is not None:
                lower.settlement_sec = round(self.clock.now() - lower.ended_at, 2)
                if lower.tail:
                    lower.settlement_hud = self._read_settlement_timer(lower.tail[-1])
            return
        half = self._halves["upper"]
        half.entered_at = self.clock.now()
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
        self._check_station_team()
        self._watch_line_switch = True
        self._line_poll_timer = None
        start = self.clock.now()
        self.combat_once(wait_combat_time=5, max_combat_time=self._timeout)
        if not self._lower_handoff and not self.wait_until(
            lambda: self.read_station_line(strict=True) == "下行线",
            time_out=self.HALF_SWITCH_WAIT,
            raise_if_not_found=False,
        ):
            raise RuntimeError("Upper clearance unconfirmed, no further combat")
        half.elapsed = round(self.clock.now() - start, 2)
        self.log_info(f"REACHED_LOWER_HALF=True elapsed_sec={half.elapsed}")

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
        self._station_quit_ok = super()._esc_quit_station()
        return self._station_quit_ok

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
        if self._allow_leave_station:
            super().leave_station_if_inside()
            if self.read_wave() is not None or self.read_station_line():
                raise RuntimeError("Failed to leave existing station")
            return
        if self.read_wave() is not None or self.read_station_line():
            raise RuntimeError("Already inside station. Obtain user authorization for --allow-leave-station")

    def _load_team(self, count: int):
        overrides = (getattr(self, "_benchmark_overrides", None) or {}).get(self._rotation_line)
        if not overrides:
            return super()._load_team(count)
        manager = CustomCharManager()
        if manager.get_team_selection()["fixed_slots"]:
            raise RuntimeError("fixed team changed")
        from ok import safe_get
        from src.char.core.CharFactory import get_char_by_id, get_char_feature_by_pos, identify_char

        frame = self.frame
        members = []
        for index in range(count):
            crop, _, _ = get_char_feature_by_pos(self, index, frame=frame, scale_box=1.1)
            char_id, confidence = identify_char(self, manager, crop, safe_get(self.chars, index))
            members.append((char_id, confidence))
        expected_order = [
            row["char_id"]
            for row in (getattr(self, "_benchmark_teams", None) or {}).get(self._rotation_line, ())
        ]
        identified = [cid for cid, _ in members]
        if (
            count != len(overrides)
            or len(set(identified)) != len(overrides)
            or set(identified) != set(overrides)
            or (expected_order and identified != expected_order)
        ):
            raise RuntimeError("in-game lineup differs from in-memory rotation plan")
        return [
            get_char_by_id(self, index, char_id, confidence, impl_id=overrides[char_id])
            for index, (char_id, confidence) in enumerate(members)
        ]

    def _run_terminal_plan(self, plan, sound):
        station = plan["station"]
        version = plan["plugin_version"]
        reset_lanes = set(plan.get("reset_lanes") or ())
        reset_order = [side for side in LANE_NAMES if side in reset_lanes]
        lane_keys = list(plan["lanes"])
        presets = plan["presets"]

        before = self._open_terminal(station)
        current = dict(before)
        self._current_records = current
        self.log_info(f"TERMINAL version={version} before={before}")
        if plan["mode"] == "lane":
            lane = LANE_NAMES[lane_keys[0]]
            reset_flag = lane_keys[0] in reset_lanes
            extra = (
                f" reset_lanes={[LANE_NAMES[k] for k in reset_order]}"
                if reset_order
                else ""
            )
            self.log_info(
                f"TERMINAL target={lane} reset={reset_flag} allow_no_reset=True preset={presets[lane]}{extra}"
            )
        else:
            self.log_info(
                f"TERMINAL mode=terminal_all targets={[LANE_NAMES[k] for k in lane_keys]} "
                f"reset_lanes={[LANE_NAMES[k] for k in reset_order]} "
                "allow_no_reset=True"
            )

        characters = self._check_bindings()
        for side in lane_keys:
            lane = LANE_NAMES[side]
            ids = self._target_ids(lane)
            if (
                len(ids) != 4
                or len(set(ids)) != 4
                or not all(characters.get(key, {}).get("feature_ids") for key in ids)
            ):
                raise RuntimeError("Terminal lane missing target portrait features")

        verify_only = plan.get("formation_policy") == "verify-only"
        if verify_only and not reset_lanes <= set(lane_keys):
            raise RuntimeError("verify-only formation cannot reset a lane outside the challenge plan")
        if verify_only and any(current[LANE_NAMES[side]] is not None for side in reset_order):
            for side in lane_keys:
                lane = self._terminal_line = LANE_NAMES[side]
                self._station_rows = {lane: TERMINAL_ROWS[lane]}
                if not self._prepare_terminal_line(verify_only=True):
                    raise RuntimeError("Lane or lineup unconfirmed before reset")

        reset_performed = {side: False for side in dict.fromkeys((*lane_keys, *reset_order))}
        for side in reset_order:
            lane = LANE_NAMES[side]
            if current[lane] is None:
                self._reset_done[lane] = False
                continue
            self._terminal_line = lane
            self._station_rows = {lane: TERMINAL_ROWS[lane]}
            if not self._select_terminal_line():
                raise RuntimeError(f"Target lane not selected before reset: {lane}")
            if verify_only and not self._prepare_terminal_line(verify_only=True):
                raise RuntimeError("Lane or lineup unconfirmed before reset")
            if self._terminal_records() != current:
                raise RuntimeError("Lane or records changed before reset")
            current = self._clear_one(current)
            self._current_records = current
            self._reset_done[lane] = True
            reset_performed[side] = True

        for side in lane_keys:
            lane = LANE_NAMES[side]
            self._current_half = side
            self._halves[side].entered_at = self.clock.now()
            self._target = self._terminal_line = lane
            self._station_rows = {lane: TERMINAL_ROWS[lane]}
            self._loaded_lane = None
            self._prepared_lane = None
            self._reset_done.setdefault(lane, False)
            prepared = (
                self._prepare_terminal_line(verify_only=True) if verify_only
                else self._prepare_terminal_line()
            )
            if not prepared:
                raise RuntimeError("Lane, lineup or records changed before challenge")
            if self._terminal_records() != current or not self._terminal_selected() or not self._line_is_full(lane):
                raise RuntimeError("Lane, lineup or records changed before challenge")
            self._baseline = current
            updated = self._challenge_terminal_line(lane, current, 0, 0)
            if (
                self._loaded_lane != lane
                or not self._halves[side].loaded
                or updated[lane] is None
                or any(updated[other] != current[other] for other in TERMINAL_ROWS if other != lane)
            ):
                raise RuntimeError("Challenge or lane settlement unconfirmed")
            current = updated
            self._current_records = current
            self._log_half(side)

        self.log_info(f"TERMINAL after={current}")
        exit_sec = self._exit_to_platform()
        self._exit_sec = exit_sec
        if plan["mode"] == "lane":
            side = lane_keys[0]
            lane = LANE_NAMES[side]
            half = self._halves[side]
            result = half.result()
            no_reset = bool(before[lane] is not None and not reset_performed[side])
            return {
                "status": "measured",
                "mode": "lane",
                "scope": "single",
                "station": station,
                "lane": lane,
                "upper_team": plan["upper_team"],
                "middle_team": plan["middle_team"],
                "lower_team": plan["lower_team"],
                "preset": presets[lane],
                "version": version,
                "no_reset": no_reset,
                "reset_performed": any(reset_performed.values()),
                "reset_lanes": list(reset_order),
                "reset_lanes_performed": [k for k in reset_order if reset_performed.get(k)],
                "exited_to_platform": True,
                "exit_sec": exit_sec,
                "formation_action": self._formation_actions.get(lane),
                "before": before,
                "times": current,
                "combat_timeout": self._timeout,
                "poll_interval": self._interval,
                "sound": sound,
                "sound_actions": half.actions,
                "loaded_chars": result["loaded_chars"],
                "hud_first": result["hud_first"],
                "hud_last": result["hud_last"],
                "hud_sample_count": result["hud_sample_count"],
                "hud_seconds": result["hud_seconds"],
                "hud_samples_tail": result["hud_samples_tail"],
                "elapsed_sec": result["elapsed_sec"],
                "entry_sec": result["entry_sec"],
                **rotation_receipt(self, plan),
            }

        lanes_report = {
            side: {
                **self._halves[side].result(),
                "lane": LANE_NAMES[side],
                "preset": presets[LANE_NAMES[side]],
                "saved_before": before[LANE_NAMES[side]],
                "saved_after": current[LANE_NAMES[side]],
                "no_reset": bool(before[LANE_NAMES[side]] is not None and not reset_performed[side]),
                "reset_performed": reset_performed[side],
                "formation_action": self._formation_actions.get(LANE_NAMES[side]),
            }
            for side in lane_keys
        }
        return {
            "status": "terminal_cleared",
            "mode": "terminal_all",
            "scope": "all",
            "station": station,
            "upper_team": plan["upper_team"],
            "middle_team": plan["middle_team"],
            "lower_team": plan["lower_team"],
            "presets": presets,
            "version": version,
            "before": before,
            "times": current,
            "lanes": lanes_report,
            "formation_actions": dict(self._formation_actions),
            "reset_performed": {side: reset_performed[side] for side in lane_keys},
            "exited_to_platform": True,
            "exit_sec": exit_sec,
            "combat_timeout": self._timeout,
            "poll_interval": self._interval,
            "sound": sound,
            "sound_actions": self._actions,
            **rotation_receipt(self, plan),
        }

    def run(self):
        plan = BENCHMARK_PLAN
        if not isinstance(plan, dict) or not plan.get("unified"):
            raise RuntimeError("Use workflow.py run with a confirmed preflight")
        station = plan["station"]
        station_kind = plan["station_kind"]
        mode = plan["mode"]
        plugin = Path("ok_import/trackless_realm")
        source = plugin / "trackless_realm.py"
        if hashlib.sha256(source.read_bytes()).hexdigest() != plan["plugin_sha256"]:
            raise RuntimeError("benchmark plugin changed")
        if station_kind == "terminal":
            if not hasattr(TracklessRealmTask, "_run_terminal"):
                raise RuntimeError("three-lane plugin required")
            if json.loads((plugin / "manifest.json").read_bytes())["version"] != plan["plugin_version"]:
                raise RuntimeError("terminal plugin version changed")
        job = self.executor.current_job
        if (
            job is None
            or not (job.owner or "").startswith("mcp:")
            or self.executor.exclusive_owner != job.owner
        ):
            raise RuntimeError("Exclusive MCP job required")

        self._timeout = int(plan.get("combat_timeout", 360))
        self._interval = float(plan.get("poll_interval", 2.0))
        self._mode = mode
        self._station_kind = station_kind
        self._formation_actions = {}
        self._reset_done = {}
        self._current_records = {}
        self._durations = []
        self._actions = 0
        self._exit_sec = None
        self._station_quit_ok = False
        self._allow_leave_station = plan.get("allow_leave_station") is True
        self._lower_avatar_slots_before = None
        self._lower_avatar_slots = None
        self._exit_after_upper = mode == "upper"
        self._loaded_lane = None
        self._target = None

        original = self.config
        temporary_keys = (
            "_timeout", "_interval", "_current_half", "_halves", "_confirm_dialog_stuck",
            "_preset_baselines", "_watch_line_switch", "_lower_handoff", "_line_poll_timer",
            "_sampling", "_combat_executor", "_lower_team", "_station_rows", "_terminal_line",
            "_smart_enemies", "_smart_casualties", "_benchmark_overrides", "STATION_MAX_SECONDS",
            "_allow_leave_station", "_settlement_verified",
        )
        previous = {key: vars(self)[key] for key in temporary_keys if key in vars(self)}
        try:
            arm_benchmark(self, plan)
            self._halves = {side: _Half() for side in ("upper", "middle", "lower")}
            self._current_half = "upper"
            self._confirm_dialog_stuck = 0
            self._preset_baselines = {}
            self._watch_line_switch = False
            self._lower_handoff = False
            self._line_poll_timer = None
            self._sampling = False
            self._combat_executor = None
            self._smart_enemies = {}
            self._smart_casualties = set()
            self._supply_active_line = None
            self._settlement_verified = False

            if station_kind == "terminal":
                presets = plan["presets"]
                self.config = {
                    **self.default_config,
                    **EXPECTED_ROTATIONS,
                    self.CONF_ROUTE: ROUTE_SPECIAL,
                    self.CONF_CLAIM_REWARD: False,
                    self.CONF_KEEP_TERMINAL: False,
                    self.CONF_SUPPLY_BUDGET: 0,
                    self.CONF_TERMINAL_RETRIES: 0,
                    **{f"{line}补给": KEEP_SUPPLY for line in TERMINAL_ROWS},
                    self.CONF_UPPER_TEAM: presets.get("上行线", self.default_config.get(self.CONF_UPPER_TEAM, 2)),
                    self.CONF_MIDDLE_TEAM: presets.get("中行线", self.default_config.get(self.CONF_MIDDLE_TEAM, 4)),
                    self.CONF_LOWER_TEAM: presets.get("下行线", self.default_config.get(self.CONF_LOWER_TEAM, 3)),
                }
                NTEOneTimeTask.run(self)
                self.leave_station_if_inside()
                sound = self._ensure_sound_ready()
                self.start_rounds()
                self._reset_combat_state()
                return self._run_terminal_plan(plan, sound)

            upper_team = plan["upper_team"]
            lower_team = plan.get("lower_team")
            if upper_team == lower_team or (mode == "full" and lower_team is None):
                raise ValueError("full requires distinct upper and lower teams")
            self._lower_team = lower_team
            self._station_rows = None
            self._terminal_line = None
            if mode == "full":
                self.STATION_MAX_SECONDS = max(self.STATION_MAX_SECONDS, self._timeout * 2 + 120)
            self.config = {
                **original,
                **EXPECTED_ROTATIONS,
                self.CONF_ROUTE: ROUTE_SPECIAL,
                self.CONF_UPPER_TEAM: upper_team,
            }
            if lower_team is not None:
                self.config[self.CONF_LOWER_TEAM] = lower_team
            NTEOneTimeTask.run(self)
            self.leave_station_if_inside()
            sound = self._ensure_sound_ready()
            self.start_rounds()
            self._reset_combat_state()
            self.next_frame()
            if self.is_prep_open():
                self.leave_station_panels()
            self.ensure_route_panel(ROUTE_SPECIAL)
            self.select_route(ROUTE_SPECIAL)
            self.run_station(ROUTE_SPECIAL, station, first=True)

            if mode == "upper":
                half = self._halves["upper"]
                result = half.result()
                return {
                    "status": "upper_cleared",
                    "exited_to_platform": self._exit_after_upper and self._station_quit_ok,
                    "mode": "upper",
                    "station": station,
                    "upper_team": upper_team,
                    "lower_team": lower_team,
                    "lower_avatar_slots_before": self._lower_avatar_slots_before,
                    "lower_avatar_slots": self._lower_avatar_slots,
                    "formation_action": self._formation_actions.get("上行线"),
                    "combat_timeout": self._timeout,
                    "poll_interval": self._interval,
                    "loaded_chars": result["loaded_chars"],
                    **rotation_receipt(self, plan),
                    "exit_sec": self._exit_sec,
                    "sound": sound,
                    "sound_actions": self.sound_action_seq,
                    "hud_sample_count": result["hud_sample_count"],
                    "elapsed_sec": half.elapsed,
                    "entry_sec": result["entry_sec"],
                    "hud_first": result["hud_first"],
                    "hud_last": result["hud_last"],
                    "hud_samples_tail": result["hud_samples_tail"],
                }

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
                "combat_timeout": self._timeout,
                "poll_interval": self._interval,
                "sound": sound,
                "sound_actions": upper.actions + lower.actions,
                "station": station,
                "upper_team": upper_team,
                "lower_team": lower_team,
                "formation_actions": dict(self._formation_actions),
                "total_elapsed_sec": round(upper.elapsed + lower.elapsed, 2),
                **rotation_receipt(self, plan),
                "upper": upper.result(),
                "lower": lower.result(),
            }
        finally:
            self.config = original
            self._mode = self._station_kind = self._target = None
            for key in temporary_keys:
                vars(self).pop(key, None)
            vars(self).update(previous)
            self._reset_combat_state()
