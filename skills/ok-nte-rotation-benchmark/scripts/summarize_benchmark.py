"""Summarize one MCP run without importing the game runtime."""

import argparse
import ast
import hashlib
import json
import re
from collections import Counter, defaultdict
from contextlib import nullcontext
from pathlib import Path

ACTION = re.compile(r"planner action (.+?) -> (.+?), tags \[(.*?)\]")
ROUTE = re.compile(r"strict route (?:deadline )?(locked|fulfilled|expired|failed|target dead)\b")
LEVEL = re.compile(r"^.*?\b(ERROR|WARNING)\b[\s:\]-]*(.*)")
LOG_TIMESTAMP = re.compile(r"^(?:\d{4}-\d{2}-\d{2}[ T])?\d{2}:\d{2}:\d{2}(?:[.,]\d+)?\s")
HUD = re.compile(r"\bhud_(?:timer_)?(first|last)=(\d{1,2}:\d{2})", re.IGNORECASE)
ELAPSED = re.compile(r"\belapsed(?:_sec)?=(\d+(?:\.\d+)?)")
CATEGORIES = ("arc", "skill", "ultimate", "field_time", "other", "total")
HALF = re.compile(
    r"BENCH_(UPPER|LOWER)_(HUD_FIRST|HUD_LAST|HUD_SECONDS|HUD_SAMPLE_COUNT|ELAPSED|SOUND_ACTIONS|LOADED_CHARS)=(.*)"
)


def parse_result(value):
    if isinstance(value, str):
        try:
            value = json.loads(value)
        except ValueError:
            try:
                value = ast.literal_eval(value)
            except (SyntaxError, ValueError):
                return {}
    return value if isinstance(value, dict) else {}


def read_result(directory, status):
    result = parse_result(status.get("result"))
    if "benchmark_sha256" not in result:
        return result
    if status.get("run_id") != directory.name or result.get("run_id") != directory.name:
        raise ValueError("benchmark receipt ID mismatch")
    path = directory / "benchmark.json"
    payload = path.read_bytes()
    if hashlib.sha256(payload).hexdigest() != result["benchmark_sha256"]:
        raise ValueError("benchmark receipt digest mismatch")
    document = json.loads(payload)
    if (not isinstance(document, dict) or document.get("run_id") != directory.name
            or not isinstance(document.get("result"), dict)):
        raise ValueError("invalid benchmark receipt")
    return document["result"]


def seconds(value):
    if isinstance(value, str) and re.fullmatch(r"\d{1,2}:[0-5]\d", value):
        minutes, secs = value.split(":")
        return int(minutes) * 60 + int(secs)
    return None


def hud_duration(first, last, sample_count=None):
    if sample_count is not None and (type(sample_count) is not int or sample_count < 2):
        return None
    start, end = seconds(first), seconds(last)
    return start - end if start is not None and end is not None and 600 >= start >= end else None


def parse_half_value(key, raw):
    if key in ("hud_first", "hud_last"):
        return raw if seconds(raw) is not None else None
    if key == "loaded_chars":
        try:
            return ast.literal_eval(raw)
        except (SyntaxError, ValueError):
            return None
    if key == "elapsed_sec" and re.fullmatch(r"\d+(?:\.\d+)?", raw):
        return float(raw)
    return int(raw) if raw.isdecimal() else None


def summarize_half(record, log):
    half = log.copy()
    half.update({key: value for key, value in record.items() if value is not None})
    first, last = half.get("hud_first"), half.get("hud_last")
    return {
        "hud_first": first,
        "hud_last": last,
        "hud_sample_count": half.get("hud_sample_count"),
        "hud_seconds": hud_duration(first, last, half.get("hud_sample_count")),
        "elapsed_sec": half.get("elapsed_sec"),
        "entry_sec": half.get("entry_sec"),
        "settlement_sec": half.get("settlement_sec"),
        "settlement_hud": half.get("settlement_hud"),
        "sound_actions": half.get("sound_actions"),
        "loaded_chars": half.get("loaded_chars"),
    }


def redact(message):
    message = re.sub(r"(?i)[a-z]:[\\/]+Users[\\/]+[^\\/\s]+", "<USER_DIR>", message)
    message = re.sub(r"(?i)\bBearer\s+\S+", "Bearer <REDACTED>", message)
    message = re.sub(
        r"""(?ix)(?:[\w-]*token|api[_-]?key|password|secret|authorization)"""
        r"""["']?\s*[:=]\s*["']?[^\s,"']+""",
        "<REDACTED>", message,
    )
    return re.sub(r"\b(?:sk-|gh[pousr]_|github_pat_|eyJ)[\w.-]+", "<REDACTED>", message)


def task_log_lines(stream):
    """Skip logging.handleError output, resuming at the next record if truncated."""
    in_error = False
    for line in stream:
        if line.strip() == "--- Logging error ---":
            in_error = True
            continue
        if in_error:
            if line.startswith("Arguments:"):
                in_error = False
                continue
            if not LOG_TIMESTAMP.match(line):
                continue
            in_error = False
        yield line


def collect_diagnostics(line, alerts, switches):
    if "PostMessage failed" in line and "(5," in line:
        alerts["input_access_denied"] += 1
    if "Selected capture method is not supported" in line:
        alerts["capture_unsupported"] += 1
    if ":mark dead" in line:
        if "switch char timeout" in line:
            alerts["switch_timeout"] += 1
        elif "revive confirm is visible" in line:
            alerts["revive_prompt"] += 1
        else:
            alerts["other_death_marker"] += 1
    if "planner switch_next_char" in line:
        if "detected by active health change" in line:
            switches["health_change"] += 1
        elif "detected by char index fallback" in line:
            switches["index_fallback"] += 1


def summarize(directory, include_excerpts=False, *, require_id=False):
    status = json.loads((directory / "status.json").read_text(encoding="utf-8-sig"))
    if not isinstance(status, dict) or (require_id and status.get("run_id") != directory.name):
        raise ValueError("invalid status or mismatched run ID")
    result = read_result(directory, status)
    raw_result = status.get("result")
    truncated = not result and isinstance(raw_result, str) and len(raw_result) == 2000
    actions = defaultdict(lambda: dict.fromkeys(CATEGORIES, 0))
    routes = dict.fromkeys(("locked", "fulfilled", "expired", "failed"), 0)
    counts = Counter()
    excerpts = {"ERROR": [], "WARNING": []}
    alerts = Counter()
    switches = Counter()
    diagnostics = Counter()
    heavy = {"started": 0, "ended": 0, "dodges_during_hold": 0}
    team6 = dict.fromkeys((
        "total", "q1", "q1_zero_e", "second_e", "limit", "skip_wait",
        "extended", "extended_with_e", "extended_zero_e",
    ), 0)
    handoff = {"third_age": [], "prehold_wait": [], "steady": 0, "consumed": 0, "timeout": 0}
    cooldown_samples = []
    masked_q_ready = []
    calls = []
    diagnostic = False
    pending_extension = False
    chains = Counter()
    holding = False
    loaded = None
    sound = None
    sound_actions = None
    logs = {"upper": {}, "lower": {}}
    path = directory / "run.log"
    available = path.is_file()
    categories = defaultdict(Counter)
    source = path.open(encoding="utf-8-sig", errors="replace") if available else nullcontext(())
    with source as stream:
        for line in task_log_lines(stream):
            collect_diagnostics(line, alerts, switches)
            if event := re.search(r"HUD_TIMER_(OUTLIER|OUT_OF_RANGE|REANCHOR)=", line):
                diagnostics[event[1].lower()] += 1
            if chain := re.search(
                r"BENCH5 chain end casts=(\d+) reason=(\w+)(?: normals=(\d+))?", line
            ):
                casts = int(chain[1])
                chains["total"] += 1
                chains[chain[2]] += 1
                chains["second_e"] += int(casts >= 2)
                if chain[3] is not None:
                    chains["instrumented"] += 1
                    used_normals = int(chain[3]) > 0
                    chains["with_normals"] += int(used_normals)
                    chains["second_e_after_normals"] += int(used_normals and casts >= 2)
            if event := re.search(
                r"BENCH6 ([0-9.]+) E sent=(True|False) keys=(\d+) "
                r"total=(\d+\.\d+) freeze=(-?\d+\.\d+)\b", line
            ):
                calls.append({
                    "version": event[1], "sent": event[2] == "True", "keys": int(event[3]),
                    "total": float(event[4]), "freeze": float(event[5]),
                })
            if event := re.search(r"BENCH6 cooldown_samples=(\d+)\b", line):
                cooldown_samples.append(int(event[1]))
            elif "BENCH6 third_flash=cooldown" in line:
                handoff["cooldown_flash"] = handoff.get("cooldown_flash", 0) + 1
            elif "BENCH6 no_q tail=confirmed" in line:
                handoff["tail_confirmed"] = handoff.get("tail_confirmed", 0) + 1
            elif event := re.search(r"BENCH6 diagnostic mask Q ready=(True|False|None)\b", line):
                masked_q_ready.append({"True": True, "False": False, "None": None}[event[1]])
            if "BENCH6 diagnostic mask Q" in line or "BENCH_DIAGNOSTIC=True" in line:
                diagnostic = True
            if event := re.search(r"BENCH6 third_age=(\d+\.\d+) prehold_wait=(\d+\.\d+)", line):
                handoff["third_age"].append(float(event[1]))
                handoff["prehold_wait"].append(float(event[2]))
            elif "BENCH6 third=steady" in line:
                handoff["steady"] += 1
            elif event := re.search(r"BENCH6 no_q consumed=(True|False)\b", line):
                handoff["consumed" if event[1] == "True" else "timeout"] += 1
            if "BENCH6 1.0.10 extend initial E wait" in line:
                team6["extended"] += 1
                pending_extension = True
            elif "BENCH6 1.0.9 skip initial E wait for Q" in line:
                team6["skip_wait"] += 1
                pending_extension = False
            elif event := re.search(
                r"BENCH6 chain casts=(\d+) q1=(True|False) limit=(True|False)\b", line
            ):
                casts = int(event[1])
                q1 = event[2] == "True"
                team6["total"] += 1
                team6["q1"] += int(q1)
                team6["q1_zero_e"] += int(q1 and not casts)
                team6["second_e"] += int(casts >= 2)
                team6["limit"] += int(event[3] == "True")
                if pending_extension and q1:
                    team6["extended_with_e" if casts else "extended_zero_e"] += 1
                pending_extension = False
            if "BENCH6 heavy start" in line or "BENCH5 heavy start" in line:
                heavy["started"] += 1
                holding = True
            elif "BENCH6 heavy end" in line or "BENCH5 heavy end" in line:
                heavy["ended"] += 1
                holding = False
            elif holding and "Executing dodge" in line:
                heavy["dodges_during_hold"] += 1
            if route := ROUTE.search(line):
                event = route[1]
                routes["failed" if event == "target dead" else event] += 1
            if issue := LEVEL.match(line):
                level, message = issue.groups()
                counts[level] += 1
                category = next((k for k in ("timeout", "sound", "ocr", "combat")
                                 if k in message.lower()), "other")
                categories[level][category] += 1
                if include_excerpts and len(excerpts[level]) < 3:
                    excerpts[level].append(redact(message)[:160])
                continue
            if match := re.search(r"\bHUD_SAMPLE_COUNT=(\d+)", line):
                result.setdefault("hud_sample_count", int(match[1]))
            if match := HALF.search(line):
                side, field, raw = match.groups()
                key = "elapsed_sec" if field == "ELAPSED" else field.lower()
                value = parse_half_value(key, raw.strip())
                if value is not None:
                    logs[side.lower()][key] = value
            if match := re.search(r"BENCH_SOUND=(listening|disabled)\b", line):
                sound = match[1]
            if match := re.search(r"BENCH_SOUND_ACTIONS=(\d+)", line):
                sound_actions = int(match[1])
            if match := re.search(r"\bLOADED_CHARS=(.+)", line):
                loaded = parse_half_value("loaded_chars", match[1].strip())
            for key, value in HUD.findall(line):
                result.setdefault("hud_" + key.lower(), value)
            if ("REACHED_LOWER_HALF=" in line or "elapsed_sec=" in line) and (
                elapsed := ELAPSED.search(line)
            ):
                result.setdefault("elapsed_sec", float(elapsed[1]))
            if action := ACTION.search(line):
                char, _, tags = action.groups()
                kind = next(
                    (
                        k
                        for k in CATEGORIES[:4]
                        if f"{k}_action" in tags or k == "field_time" and k in tags
                    ),
                    "other",
                )
                actions[char][kind] += 1
                actions[char]["total"] += 1

    first, last = result.get("hud_first"), result.get("hud_last")
    elapsed_sec = result.get("elapsed_sec")
    halves = {}
    for side, log in logs.items():
        record = parse_result(result.get(side))
        if record or log:
            halves[side] = summarize_half(record, log)
    if len(halves) == 2:
        upper, lower = halves["upper"], halves["lower"]
        first, last = upper["hud_first"], lower["hud_last"]
        elapsed_sec = result.get("total_elapsed_sec")
        if elapsed_sec is None and None not in (upper["elapsed_sec"], lower["elapsed_sec"]):
            elapsed_sec = round(upper["elapsed_sec"] + lower["elapsed_sec"], 2)
        if sound_actions is None and None not in (upper["sound_actions"], lower["sound_actions"]):
            sound_actions = upper["sound_actions"] + lower["sound_actions"]
    mode = result.get("mode")
    if not mode:
        if halves or result.get("status") == "station_cleared":
            mode = "full"
        elif result.get("status") == "upper_cleared":
            mode = "upper"
    incomplete = mode in ("full", "station", "full_station") and (
        len(halves) != 2 or result.get("status") != "station_cleared"
    )
    samples = result.get("hud_sample_count")
    duration = hud_duration(first, last, samples)
    if incomplete or any(h["hud_seconds"] is None for h in halves.values()):
        duration = None
    if incomplete:
        elapsed_sec = None
    created, finished = status.get("created_at"), status.get("finished_at")
    wall = None if created is None or finished is None else round(finished - created, 2)
    before = result.get("lower_avatar_slots_before")
    after = result.get("lower_avatar_slots")
    comparable = before is not None and after is not None
    return {
        "run_id": status.get("run_id", directory.name),
        "status": status.get("state", status.get("status")),
        "phase": status.get("phase"),
        "result_status": result.get("status"),
        "result_truncated": truncated,
        "hud_first": first,
        "hud_last": last,
        "hud_seconds": duration,
        "hud_sample_count": samples,
        "mode": mode,
        "station": result.get("station"),
        "upper_team": result.get("upper_team"),
        "lower_team": result.get("lower_team"),
        "lower_avatar_slots_before": before,
        "lower_avatar_slots": after,
        "lower_avatar_slots_changed": before != after if comparable else None,
        "lower_avatar_count_decreased": len(after) < len(before) if comparable else None,
        "poll_interval": result.get("poll_interval"),
        "combat_timeout": result.get("combat_timeout"),
        "exited_to_platform": result.get("exited_to_platform"),
        "sources": result.get("sources"),
        "rotation_id": result.get("rotation_id"),
        "exit_sec": result.get("exit_sec"),
        "hud_diagnostics": dict(diagnostics),
        "team6": team6 if any(team6.values()) else None,
        "diagnostic": diagnostic,
        "handoff": {
            **handoff,
            "cooldown_samples": cooldown_samples or None,
            "masked_q_ready": masked_q_ready or None,
        } if any(handoff.values()) or cooldown_samples or masked_q_ready else None,
        "e_calls": {
            "count": len(calls),
            "failed": sum(not call["sent"] for call in calls),
            "longest": max(calls, key=lambda call: call["total"]),
        } if calls else None,
        "chains": dict(chains) or None,
        "heavy": heavy if heavy["started"] or heavy["ended"] else None,
        "station_incomplete": incomplete,
        "diagnostics": {"alerts": dict(alerts), "switches": dict(switches)},
        "log_available": available,
        "elapsed_sec": elapsed_sec,
        "entry_sec": result.get("entry_sec"),
        **({"halves": halves} if halves else {}),
        "mcp_wall_sec": wall,
        "loaded_chars": result.get("loaded_chars", loaded),
        "sound": result.get("sound", sound),
        "sound_actions": result.get("sound_actions", sound_actions),
        "actions": dict(actions),
        "total_actions": sum(row["total"] for row in actions.values()) if available else None,
        "strict_route": routes if available else dict.fromkeys(routes),
        "issues": {k: {"count": counts[k] if available else None,
                       "categories": dict(categories[k]),
                       **({"excerpts": v} if include_excerpts else {})}
                   for k, v in excerpts.items()},
    }


def _fmt(value):
    return "n/a" if value is None else value


def display(data):
    if not data["log_available"]:
        print("run.log missing, log metrics n/a")
    if data.get("diagnostics", {}).get("alerts"):
        print("alerts:", data["diagnostics"]["alerts"])
    if data["station_incomplete"]:
        print("station incomplete")
    for key in ("run_id", "mode", "station", "status", "result_status"):
        print(f"{key}: {_fmt(data[key])}")
    hud = data["hud_seconds"]
    duration = f"{hud}s" if hud is not None else "n/a"
    print(f"HUD: {_fmt(data['hud_first'])} -> {_fmt(data['hud_last'])} ({duration})")
    print(f"elapsed_sec: {_fmt(data['elapsed_sec'])} / mcp_wall_sec: {_fmt(data['mcp_wall_sec'])}")
    if data.get("exit_sec") is not None:
        print(f"exit_sec: {data['exit_sec']} / exited_to_platform: {data['exited_to_platform']}")
    if data["mode"] == "upper":
        print(
            f"lower slots: {_fmt(data['lower_avatar_slots_before'])} -> "
            f"{_fmt(data['lower_avatar_slots'])}, changed={_fmt(data['lower_avatar_slots_changed'])}, "
            f"count_decreased={_fmt(data['lower_avatar_count_decreased'])}"
        )
    if "halves" not in data:
        print(f"LOADED_CHARS: {_fmt(data['loaded_chars'])}")
        print(f"entry_sec: {_fmt(data.get('entry_sec'))}")
    for side, half in data.get("halves", {}).items():
        hud = half["hud_seconds"]
        elapsed = half["elapsed_sec"]
        duration = f"{hud}s" if hud is not None else "n/a"
        runtime = f"{elapsed}s" if elapsed is not None else "n/a"
        print(
            f"{side}: HUD {_fmt(half['hud_first'])} -> {_fmt(half['hud_last'])} ({duration}) "
            f"/ entry_sec {_fmt(half['entry_sec'])} / elapsed {runtime} "
            f"/ sound {_fmt(half['sound_actions'])}"
        )
        if side == "lower":
            print(f"  settlement_sec: {_fmt(half['settlement_sec'])} "
                  f"/ settlement_hud: {_fmt(half['settlement_hud'])}")
        print(f"  {side} LOADED_CHARS: {_fmt(half['loaded_chars'])}")
    print(f"sound: {_fmt(data['sound'])} / executed: {_fmt(data['sound_actions'])}")
    print(f"planner actions: {_fmt(data['total_actions'])}")
    for char, row in data["actions"].items():
        print(f"  {char}: " + " ".join(f"{k}={v}" for k, v in row.items()))
    print("strict route: " + " / ".join(f"{k}: {_fmt(v)}" for k, v in data["strict_route"].items()))
    for level, issue in data["issues"].items():
        print(f"{level}: {_fmt(issue['count'])} {_fmt(issue['categories'])}")
        for excerpt in issue.get("excerpts", []):
            print(f"  {excerpt}")


def _delta(base, cand, *, precision=2):
    if base is None or cand is None:
        return None
    diff = cand - base
    return round(diff, precision) if isinstance(diff, float) else diff


def source_id(run):
    """Identify ordered source snapshots, including both teams for a full station."""
    parts = ([run] if run["mode"] == "upper" else
             [run["halves"][side] for side in ("upper", "lower")])
    classes = [name for part in parts for name, _ in part["loaded_chars"]]
    sources = run["sources"]
    if not isinstance(sources, list) or len(sources) != len(classes):
        return None
    identity = []
    for name, item in zip(classes, sources):
        if not isinstance(item, dict) or item.get("class") != name or item.get("metadata_error"):
            return None
        digest, version = item.get("sha256"), item.get("version")
        if not isinstance(digest, str) or not re.fullmatch("[0-9a-fA-F]{64}", digest):
            return None
        if version is not None and (not isinstance(version, str) or len(version) > 48):
            return None
        identity.append((name, digest.lower(), version))
    return hashlib.sha256(json.dumps(identity, separators=(",", ":")).encode()).hexdigest()


def group_sources(rows, *, legacy):
    """Keep legacy reports readable. Never attribute incomplete rows to known code."""
    groups = defaultdict(list)
    for row in rows:
        key = row["source_id"]
        if key is None and not legacy:
            key = ("unknown", row["run_id"])
        groups[key].append(row)
    for members in groups.values():
        first = members[0]
        versions = []
        if first["source_id"]:
            versions = list(dict.fromkeys(item["version"] for item in first["sources"]
                                          if item.get("version")))
        yield {"source_id": first["source_id"], "versions": versions,
               "run_ids": [row["run_id"] for row in members]}, members


def compare(baseline, candidate):
    reasons = [key for key in ("mode", "station", "status", "result_status")
               if baseline.get(key) is None or baseline.get(key) != candidate.get(key)]
    for key in ("upper_team", "lower_team", "poll_interval", "combat_timeout", "sound"):
        if baseline.get(key) != candidate.get(key):
            reasons.append(key)
    def roster(run, side):
        part = run.get("halves", {}).get(side, run if side == "upper" else {})
        value = part.get("loaded_chars")
        return json.dumps(value, sort_keys=True)

    for side in ("upper", "lower"):
        if roster(baseline, side) != roster(candidate, side):
            reasons.append(f"{side} loaded_chars")
    for run in (baseline, candidate):
        if str(run.get("status")).lower() not in ("succeeded", "completed", "success"):
            reasons.append("unsuccessful run")
        if run.get("mode") not in ("upper", "full", "full_station", "station"):
            reasons.append("unknown mode")
        elif (run["mode"] == "upper") != (run.get("result_status") == "upper_cleared"):
            reasons.append("mode/result mismatch")
        if run.get("station_incomplete"):
            reasons.append("station incomplete")
        if run.get("hud_seconds") is None or (run.get("hud_sample_count") in (0, 1)):
            reasons.append("missing HUD samples")
        if run.get("log_available") is False:
            reasons.append("missing run.log")
        if run.get("result_status") not in ("station_cleared", "upper_cleared"):
            reasons.append("clearance unconfirmed")
    eligibility = {"comparable": not reasons, "reasons": sorted(set(reasons))}
    if reasons:
        return {**eligibility, "baseline": baseline, "candidate": candidate, "delta": None}
    chars = sorted(set(baseline["actions"]) | set(candidate["actions"]))
    per_char = {
        char: _delta(
            baseline["actions"].get(char, {}).get("total", 0),
            candidate["actions"].get(char, {}).get("total", 0),
        )
        for char in chars
    }
    routes = {
        key: _delta(baseline["strict_route"].get(key, 0), candidate["strict_route"].get(key, 0))
        for key in ("locked", "fulfilled", "expired", "failed")
    }
    comparison = {
        **eligibility,
        "baseline": baseline,
        "candidate": candidate,
        "delta": {
            "hud_seconds": _delta(baseline["hud_seconds"], candidate["hud_seconds"]),
            "elapsed_sec": _delta(baseline["elapsed_sec"], candidate["elapsed_sec"]),
            "mcp_wall_sec": _delta(baseline["mcp_wall_sec"], candidate["mcp_wall_sec"]),
            "sound_actions": _delta(baseline["sound_actions"], candidate["sound_actions"]),
            "total_actions": _delta(baseline["total_actions"], candidate["total_actions"]),
            "strict_route": routes,
            "actions_by_char": per_char,
        },
    }
    if "halves" in baseline and "halves" in candidate:
        comparison["delta"]["halves"] = {
            side: {
                key: _delta(baseline["halves"][side][key], candidate["halves"][side][key])
                for key in ("hud_seconds", "elapsed_sec", "sound_actions")
            }
            for side in ("upper", "lower")
        }
    return comparison


def _fmt_delta(value, unit=""):
    if value is None:
        return "n/a"
    sign = "+" if value > 0 else ""
    return f"{sign}{value}{unit}"


def display_comparison(data):
    if not data["comparable"]:
        print("not comparable, delta n/a: " + ", ".join(data["reasons"]))
        display(data["baseline"])
        display(data["candidate"])
        return
    print("comparable")
    base, cand, delta = data["baseline"], data["candidate"], data["delta"]
    print(f"baseline:  {_fmt(base['run_id'])} ({_fmt(base['result_status'])})")
    print(f"candidate: {_fmt(cand['run_id'])} ({_fmt(cand['result_status'])})")
    print(
        f"HUD: {_fmt(base['hud_seconds'])}s -> {_fmt(cand['hud_seconds'])}s "
        f"({_fmt_delta(delta['hud_seconds'], 's')})"
    )
    print(
        f"elapsed_sec: {_fmt(base['elapsed_sec'])} -> {_fmt(cand['elapsed_sec'])} "
        f"({_fmt_delta(delta['elapsed_sec'], 's')})"
    )
    print(
        f"mcp_wall_sec: {_fmt(base['mcp_wall_sec'])} -> {_fmt(cand['mcp_wall_sec'])} "
        f"({_fmt_delta(delta['mcp_wall_sec'], 's')})"
    )
    print(
        f"sound_actions: {_fmt(base['sound_actions'])} -> {_fmt(cand['sound_actions'])} "
        f"({_fmt_delta(delta['sound_actions'])})"
    )
    print(
        f"total_actions: {_fmt(base['total_actions'])} -> {_fmt(cand['total_actions'])} "
        f"({_fmt_delta(delta['total_actions'])})"
    )
    print(
        "strict route delta: "
        + " / ".join(f"{k}: {_fmt_delta(v)}" for k, v in delta["strict_route"].items())
    )
    for side, diff in delta.get("halves", {}).items():
        print(
            f"{side}: HUD {_fmt_delta(diff['hud_seconds'], 's')} "
            f"/ elapsed {_fmt_delta(diff['elapsed_sec'], 's')} "
            f"/ sound {_fmt_delta(diff['sound_actions'])}"
        )
    for char, diff in delta["actions_by_char"].items():
        b_total = base["actions"].get(char, {}).get("total", 0)
        c_total = cand["actions"].get(char, {}).get("total", 0)
        print(f"  {char}: {b_total} -> {c_total} ({_fmt_delta(diff)})")


def _resolve_dir(run_path, log_root=None, project=None):
    if len(run_path.parts) != 1 or (not log_root and not project and run_path.is_dir()):
        return run_path
    return (log_root or (project or Path(".")) / "logs/mcp") / run_path


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path, help="MCP run ID or artifact directory")
    parser.add_argument("--baseline", type=Path, help="Baseline run ID or directory for A/B diff")
    parser.add_argument("--json", action="store_true")
    roots = parser.add_mutually_exclusive_group()
    roots.add_argument("--log-root", type=Path)
    roots.add_argument("--project", type=Path)
    parser.add_argument("--include-excerpts", action="store_true")
    args = parser.parse_args()

    def load(path):
        return summarize(_resolve_dir(path, args.log_root, args.project), args.include_excerpts)

    try:
        data = load(args.run)
        if args.baseline is not None:
            data = compare(load(args.baseline), data)
    except (OSError, ValueError) as error:
        parser.error(str(error))
    if args.json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    elif args.baseline is not None:
        display_comparison(data)
    else:
        display(data)


if __name__ == "__main__":
    main()
