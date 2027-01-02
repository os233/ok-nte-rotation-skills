"""Offline three-lane planning and receipt review. Never load the game plugin."""

import ast
import json
import math
import re

from rotation_guard import LANE_NAMES, rotation_verified
from summarize_benchmark import hud_duration, parse_result, read_result, seconds, task_log_lines

LANES = tuple(LANE_NAMES.values())
ENTRY = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3} INFO Task:(?:REAL\d+|TERMINAL) (.+)$")
BASELINE = re.compile(r"version=(\d+\.\d+\.\d+) before=(\{.*\})")
BALANCE = re.compile(r"(?:current|after action)=SupplyPanel\(name='[^']+', balance=(\d{1,6}),")


def pending(times):
    if not isinstance(times, dict) or times.keys() != set(LANES) or any(
        t is not None and (type(t) is not int or not 0 <= t < 300) for t in times.values()
    ):
        raise ValueError("invalid terminal times")
    return [lane for lane in LANES if times[lane] is None or times[lane] >= 150]


def plan(args):
    path = args.project / "configs/TracklessRealmTask.json"
    cfg = json.loads(path.read_text("utf-8-sig")) if path.exists() else {}
    if not isinstance(cfg, dict):
        raise ValueError("invalid terminal config")
    times = {}
    for lane, value in zip(LANES, args.times or ["-"] * 3):
        times[lane] = seconds(value)
        if value != "-" and times[lane] is None:
            raise ValueError("expected MM:SS or - for uncleared")
    todo = pending(times)
    keep = cfg.get("终点站沿用已有编队", False)
    overrides = (args.upper, args.middle, args.lower)
    if type(keep) is not bool or (keep and any(overrides)):
        raise ValueError("check existing lineup mode before selecting presets")
    presets = {
        lane: override if override is not None else cfg.get(lane + "预设队伍", default)
        for lane, override, default in zip(LANES, overrides, (2, 3, 4))
    }
    selected = [] if keep else [presets[lane] for lane in todo]
    if any(type(n) is not int or not 1 <= n <= 6 for n in selected):
        raise ValueError("pending presets must be 1-6")
    conflicts = [lane for lane in todo if selected.count(presets[lane]) > 1]
    return {
        "scope": "local", "submitted": False, "config_found": path.exists(),
        "all_pending_assumed": args.times is None, "pending": todo, "keep_lineup": keep,
        "presets": {} if keep else presets, "conflicts": conflicts,
        "next": "check_presets" if conflicts else "verify_four_slots" if todo else "skip",
    }, 2 if conflicts else 0


def rotation_evidence(result):
    rows = []
    sources = result.get("sources", [])
    if not isinstance(sources, list) or len(sources) > 12:
        return []
    for item in sources:
        if not isinstance(item, dict):
            return []
        row = {}
        for key, pattern in (("class", r"\w{1,100}"), ("version", r"v?\d+(\.\d+){1,3}"),
                             ("sha256", r"[0-9a-f]{64}")):
            value = item.get(key)
            row[key] = value if isinstance(value, str) and re.fullmatch(pattern, value) else None
        rows.append(row)
    return rows


def _parse_reset_lanes(raw):
    try:
        parsed = ast.literal_eval(raw)
    except (SyntaxError, ValueError):
        return None
    if not isinstance(parsed, list) or not set(parsed) <= set(LANES):
        return None
    return set(parsed)


def has_terminal_baseline(directory):
    path = directory / "run.log"
    if not path.is_file():
        return False
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        return any(
            (event := ENTRY.match(line)) and BASELINE.fullmatch(event[1])
            for line in task_log_lines(stream)
        )


def measured_hud_seconds(result):
    count = result.get("hud_sample_count")
    if type(count) is not int or count < 2:
        return None
    duration = hud_duration(result.get("hud_first"), result.get("hud_last"), count)
    if "hud_seconds" in result and result["hud_seconds"] != duration:
        return None
    return duration


def read_run(directory, audit):
    data = json.loads((directory / "status.json").read_text("utf-8-sig"))
    if (not isinstance(data, dict) or data.get("run_id") != directory.name
            or data.get("state") not in ("succeeded", "failed", "cancelled", "running",
                                         "queued", "stopping")
            or audit.get("run_id") != directory.name or audit.get("state") != data.get("state")):
        raise ValueError("terminal receipt changed or mismatched")
    before = after = version = None
    target = reset = cleared = None
    authorized_resets = None
    cleared_lanes = []
    formations = {}
    conflict_lane = None
    reset_state = None
    allow_no_reset = False
    is_terminal_all = False
    preset = None
    balances, loaded, combat = [], [], []
    requested = False
    with (directory / "run.log").open(encoding="utf-8-sig", errors="replace") as stream:
        for line in task_log_lines(stream):
            if duration := re.fullmatch(
                r"\d{2}:\d{2}:\d{2}\.\d{3} INFO Task:SEASON_COMBAT=(\d{1,6}(?:\.\d+)?)\s*", line
            ):
                combat.append(float(duration[1]))
            match = ENTRY.match(line)
            if not match:
                continue
            event = match[1]
            if start := BASELINE.fullmatch(event):
                if before is not None or after is not None:
                    raise ValueError("ambiguous terminal baseline")
                version, before = start[1], parse_result(start[2])
                pending(before)
                reset_state = dict(before)
            elif all_match := re.fullmatch(
                r"mode=terminal_all targets=\[.*\] reset_lanes=(\[.*\])(?: allow_no_reset=True)?",
                event,
            ):
                if before is None or target or is_terminal_all or after or loaded:
                    raise ValueError("ambiguous terminal_all target")
                parsed_resets = _parse_reset_lanes(all_match[1])
                if parsed_resets is None:
                    raise ValueError("invalid terminal_all reset_lanes")
                authorized_resets = parsed_resets
                is_terminal_all = True
                allow_no_reset = "allow_no_reset=True" in all_match[0]
            elif selected := re.fullmatch(
                r"target=(上行线|中行线|下行线) reset=(True|False)( allow_no_reset=True)?(?: preset=(\d))?(?: reset_lanes=(\[.*\]))?",
                event,
            ):
                if before is None or target or is_terminal_all or after or loaded:
                    raise ValueError("ambiguous lane target")
                target = selected[1]
                reset = selected[2] == "True"
                allow_no_reset = bool(selected[3])
                preset = int(selected[4]) if selected[4] else None
                if selected[5] is not None:
                    parsed_resets = _parse_reset_lanes(selected[5])
                    if parsed_resets is None:
                        raise ValueError("invalid lane reset_lanes")
                    authorized_resets = parsed_resets
                    if (target in authorized_resets) != reset:
                        raise ValueError("lane reset flag disagrees with reset_lanes")
                else:
                    authorized_resets = {target} if reset else set()
            elif event.startswith("cleared="):
                if (
                    before is None
                    or authorized_resets is None
                    or after
                    or (not is_terminal_all and loaded)
                ):
                    raise ValueError("unexpected reset")
                next_cleared = parse_result(event.removeprefix("cleared="))
                pending(next_cleared)
                diff = [k for k in LANES if next_cleared[k] != reset_state[k]]
                if (
                    len(diff) != 1
                    or diff[0] not in authorized_resets
                    or reset_state[diff[0]] is None
                    or next_cleared[diff[0]] is not None
                ):
                    raise ValueError("reset affected unexpected lane")
                reset_state = next_cleared
                cleared = next_cleared
                cleared_lanes.append(diff[0])
            elif finish := re.fullmatch(r"after=(\{.*?\})(?: charges=.*)?", event):
                if before is None or after is not None:
                    raise ValueError("ambiguous terminal settlement")
                after = parse_result(finish[1])
                pending(after)
            elif lane := re.match(r"loaded=(上行线|中行线|下行线)(?: |$)", event):
                if target and (
                    after or (before[target] is not None and target not in cleared_lanes and not allow_no_reset)
                ):
                    raise ValueError("lane load without verified baseline")
                loaded.append(lane[1])
            elif formation := re.fullmatch(
                r"formation=(上行线|中行线|下行线):(matched_existing|applying_preset_[1-6])", event
            ):
                formations[formation[1]] = formation[2]
            elif conflict := re.fullmatch(r"loadout_conflict=(上行线|中行线|下行线)", event):
                conflict_lane = conflict[1]
            elif event.startswith("supply button="):
                requested = True
            elif balance := BALANCE.match(event):
                balances.append(int(balance[1]))
    if before is None:
        raise ValueError("missing terminal baseline; check instrumentation or legacy history")
    result = read_result(directory, data)
    exited_to_platform = result.get("exited_to_platform")
    exit_sec = result.get("exit_sec")
    if (
        (exited_to_platform is not None and type(exited_to_platform) is not bool)
        or (
            exit_sec is not None
            and (type(exit_sec) not in (int, float) or not math.isfinite(exit_sec) or exit_sec < 0)
        )
    ):
        raise ValueError("invalid terminal exit receipt")
    if result.get("version", version) != version:
        raise ValueError("terminal version mismatch")
    if "times" in result:
        pending(result["times"])
        if result["times"] != after:
            raise ValueError("terminal log and receipt disagree")
    if data["state"] == "succeeded" and (after is None or "times" not in result):
        raise ValueError("incomplete terminal settlement")
    baseline = cleared or before
    changed = [lane for lane in LANES if after and before[lane] != after[lane]]
    post_reset_changed = [lane for lane in LANES if after and baseline[lane] != after[lane]]
    lane_sec = None
    outcome = None
    hud_sec = measured_hud_seconds(result)
    no_reset_rerun = False
    if is_terminal_all or result.get("mode") == "terminal_all":
        if not is_terminal_all or result.get("mode", "terminal_all") != "terminal_all":
            raise ValueError("terminal_all receipt mismatch")
        if data["state"] == "succeeded":
            if (
                result.get("mode") != "terminal_all"
                or result.get("status") != "terminal_cleared"
                or loaded != list(LANES)
                or len(combat) < 3
            ):
                raise ValueError("incomplete terminal_all evidence")
        drop = None
        if len(balances) >= 2 and all(a >= b for a, b in zip(balances, balances[1:])):
            drop = balances[0] - balances[-1]
        verified = (
            data["state"] == "succeeded"
            and result.get("station") == 12
            and rotation_verified(result)
        )
        lanes_data = result.get("lanes") or {}
        lane_seconds = {}
        if after is not None and isinstance(lanes_data, dict):
            for side, lane_name in LANE_NAMES.items():
                lane_result = lanes_data.get(side)
                if not isinstance(lane_result, dict) or after[lane_name] is None:
                    continue
                if baseline[lane_name] is None:
                    lane_seconds[lane_name] = after[lane_name]
                elif allow_no_reset:
                    lane_seconds[lane_name] = measured_hud_seconds(lane_result)
        timing_complete = all(lane_seconds.get(lane) is not None for lane in LANES)
        qualified = all(sec < 150 for sec in lane_seconds.values()) if timing_complete else None
        return {
            "run_id": directory.name, "state": data["state"], "mode": "terminal_all",
            "plugin_version": version, "lane": None, "lane_sec": None,
            "outcome": result.get("status"), "cleared": cleared,
            "cleared_lanes": cleared_lanes,
            "sound_actions": result.get("sound_actions"),
            "sources": rotation_evidence(result),
            "rotation_verified": verified,
            "qualified": qualified,
            "timing_complete": timing_complete,
            "lanes": lanes_data,
            "formation_actions": result.get("formation_actions", formations),
            "loadout_conflict_lane": conflict_lane,
            "reset_performed": result.get("reset_performed"),
            "exited_to_platform": exited_to_platform,
            "exit_sec": exit_sec,
            "before": before, "after": after, "changed": changed if after else None, "loaded": loaded,
            "remaining_sec": {
                lane: 300 - value if value is not None else None for lane, value in after.items()
            } if after else None,
            "pending": pending(after) if after else None,
            "wall_sec": audit.get("wall_sec"), "combat_calls_sec": combat or None,
            "balance_drop": drop, "supply_requested": requested,
            "verify_supply": requested or bool(drop),
            "action_evidence": audit.get("action_evidence"), "audit_next": audit.get("next"),
        }
    if target or result.get("mode") == "lane":
        if (
            not target
            or loaded not in ([], [target])
            or any(k != target for k in post_reset_changed)
            or any(k != target and (k not in cleared_lanes or after[k] is not None) for k in changed)
        ):
            raise ValueError("unexpected lane activity")
        if data["state"] == "succeeded":
            if result.get("mode") != "lane" or result.get("lane") != target:
                raise ValueError("lane receipt mismatch")
            if type(result.get("sound_actions", 0)) is not int:
                raise ValueError("invalid sound action count")
            outcome = result.get("status")
            if outcome == "preserved":
                if reset or cleared_lanes or before[target] is None or changed or loaded or combat:
                    raise ValueError("invalid preserved record")
            elif outcome == "measured" and loaded and combat and after[target] is not None:
                if before[target] is None or target in cleared_lanes:
                    lane_sec = after[target]
                elif allow_no_reset and not reset:
                    no_reset_rerun = True
                    lane_sec = hud_sec
                else:
                    raise ValueError("incomplete lane evidence")
            else:
                raise ValueError("incomplete lane evidence")
    eligible = pending(baseline)
    if not (allow_no_reset and target and not reset) and any(
        lane not in eligible for lane in post_reset_changed + loaded
    ):
        raise ValueError("already qualified lane changed or entered")
    if loaded and not set(post_reset_changed).issubset(loaded):
        raise ValueError("unexpected lane change")
    drop = None
    if len(balances) >= 2 and all(a >= b for a, b in zip(balances, balances[1:])):
        drop = balances[0] - balances[-1]
    return {
        "run_id": directory.name, "state": data["state"], "plugin_version": version,
        "lane": target, "lane_sec": lane_sec, "outcome": outcome, "cleared": cleared,
        "cleared_lanes": cleared_lanes,
        "hud_seconds": hud_sec, "no_reset": no_reset_rerun,
        "saved_before": before[target] if target else None,
        "saved_after": after[target] if target and after else None,
        "record_updated": (after[target] != before[target]) if target and after else None,
        "formation_action": result.get("formation_action", formations.get(target)),
        "loadout_conflict_lane": conflict_lane,
        "preset": result.get("preset", preset),
        "exited_to_platform": exited_to_platform,
        "exit_sec": exit_sec,
        "sound_actions": result.get("sound_actions") if lane_sec is not None else None,
        "sources": rotation_evidence(result) if lane_sec is not None else [],
        "rotation_verified": (lane_sec is not None and result.get("station") == 12
                              and rotation_verified(result)),
        "qualified": lane_sec < 150 if lane_sec is not None else None,
        "before": before, "after": after, "changed": changed if after else None, "loaded": loaded,
        "remaining_sec": {
            lane: 300 - value if value is not None else None for lane, value in after.items()
        } if after else None,
        "pending": pending(after) if after else None,
        "wall_sec": audit.get("wall_sec"), "combat_calls_sec": combat or None,
        "balance_drop": drop, "supply_requested": requested,
        "verify_supply": requested or bool(drop),
        "action_evidence": audit.get("action_evidence"), "audit_next": audit.get("next"),
    }


def evidence_accepted(row):
    if row["state"] != "succeeded" or row["verify_supply"] or row["loadout_conflict_lane"]:
        return False
    if row["exited_to_platform"] is not True and (
        row["exited_to_platform"] is not None or row["exit_sec"] is not None
    ):
        return False
    if row.get("mode") == "terminal_all":
        return row["rotation_verified"] and row["timing_complete"]
    if row["lane"]:
        return row["rotation_verified"] and row["lane_sec"] is not None
    return not row["pending"]


def review(args, audit):
    if (audit.get("scope") != "local" or audit.get("submitted") is not False
            or [row.get("run_id") for row in audit["runs"]] != args.ids):
        raise ValueError("expected matching local MCP audit")
    rows = [read_run(args.project / "logs/mcp" / row["run_id"], row) for row in audit["runs"]]
    inspect = [row["run_id"] for row in rows if not evidence_accepted(row)]
    return {
        "scope": "local", "submitted": False, "runs": rows, "inspect_ids": inspect,
        "same_source": audit.get("same_source"),
    }, 2 if inspect else 0
