"""Offline three-lane planning and receipt review. Never load the game plugin."""

import json
import re

from summarize_benchmark import parse_result, seconds

LANES = ("上行线", "中行线", "下行线")
ENTRY = re.compile(r"^\d{2}:\d{2}:\d{2}\.\d{3} INFO Task:(?:REAL\d+|TERMINAL) (.+)$")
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


def read_run(directory, audit):
    data = json.loads((directory / "status.json").read_text("utf-8-sig"))
    if (not isinstance(data, dict) or data.get("run_id") != directory.name
            or data.get("state") not in ("succeeded", "failed", "cancelled", "running",
                                         "queued", "stopping")
            or audit.get("run_id") != directory.name or audit.get("state") != data.get("state")):
        raise ValueError("terminal receipt changed or mismatched")
    before = after = version = None
    balances, loaded, combat = [], [], []
    requested = False
    with (directory / "run.log").open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            if duration := re.fullmatch(
                r"\d{2}:\d{2}:\d{2}\.\d{3} INFO Task:SEASON_COMBAT=(\d{1,6}(?:\.\d+)?)\s*", line
            ):
                combat.append(float(duration[1]))
            match = ENTRY.match(line)
            if not match:
                continue
            event = match[1]
            if start := re.fullmatch(r"version=(\d+\.\d+\.\d+) before=(\{.*\})", event):
                if before is not None or after is not None:
                    raise ValueError("ambiguous terminal baseline")
                version, before = start[1], parse_result(start[2])
                pending(before)
            elif finish := re.fullmatch(r"after=(\{.*?\})(?: charges=.*)?", event):
                if before is None or after is not None:
                    raise ValueError("ambiguous terminal settlement")
                after = parse_result(finish[1])
                pending(after)
            elif lane := re.match(r"loaded=(上行线|中行线|下行线)(?: |$)", event):
                loaded.append(lane[1])
            elif event.startswith("supply button="):
                requested = True
            elif balance := BALANCE.match(event):
                balances.append(int(balance[1]))
    if before is None:
        raise ValueError("missing terminal baseline; check instrumentation or legacy history")
    result = parse_result(data.get("result"))
    if result.get("version", version) != version:
        raise ValueError("terminal version mismatch")
    if "times" in result:
        pending(result["times"])
        if result["times"] != after:
            raise ValueError("terminal log and receipt disagree")
    if data["state"] == "succeeded" and (after is None or "times" not in result):
        raise ValueError("incomplete terminal settlement")
    changed = [lane for lane in LANES if after and before[lane] != after[lane]]
    eligible = pending(before)
    if any(lane not in eligible for lane in changed + loaded):
        raise ValueError("already qualified lane changed or entered")
    if loaded and not set(changed).issubset(loaded):
        raise ValueError("unexpected lane change")
    drop = None
    if len(balances) >= 2 and all(a >= b for a, b in zip(balances, balances[1:])):
        drop = balances[0] - balances[-1]
    return {
        "run_id": directory.name, "state": data["state"], "plugin_version": version,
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


def review(args, audit):
    if (audit.get("scope") != "local" or audit.get("submitted") is not False
            or [row.get("run_id") for row in audit["runs"]] != args.ids):
        raise ValueError("expected matching local MCP audit")
    rows = [read_run(args.project / "logs/mcp" / row["run_id"], row) for row in audit["runs"]]
    inspect = [row["run_id"] for row in rows
               if row["state"] != "succeeded" or row["pending"] or row["verify_supply"]]
    return {
        "scope": "local", "submitted": False, "runs": rows, "inspect_ids": inspect,
        "same_source": audit.get("same_source"),
    }, 2 if inspect else 0
