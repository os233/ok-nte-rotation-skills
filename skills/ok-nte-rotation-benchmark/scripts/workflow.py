"""One JSON document per invocation. Only start may launch MCP. Never retries submissions."""

import argparse
import ast
import hashlib
import importlib.util
import json
import math
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path
from statistics import mean, median

from rotation_guard import (
    LANE_NAMES,
    MissingPortrait,
    RotationResolutionError,
    fingerprint,
    resolve_rotations,
    resolve_unified_rotations,
    rotation_verified,
)
from summarize_benchmark import compare, group_sources, seconds, source_id, summarize

DEFAULT_ROLLBACK_SECONDS = 5


class SubmissionIssue(ValueError):
    """A blocked dispatch or a receipt that needs independent verification."""

    def __init__(self, message, *, blocked=False, candidate=None):
        super().__init__(message)
        self.blocked = blocked
        self.candidate = candidate


def run_id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", value):
        raise ValueError("unconfirmed run ID; inspect MCP records before retrying")
    return value


def mcp(args, *parts, environment=None):
    command = [sys.executable, str(args.cli), "--project", str(args.project), *parts]
    process = subprocess.run(
        command,
        cwd=args.project,
        capture_output=True,
        check=False,
        env={**os.environ, **(environment or {}), "PYTHONIOENCODING": "utf-8"},
    )
    try:
        data = json.loads(process.stdout.decode("utf-8-sig"))
    except ValueError:
        raise ValueError(f"{parts[0]}: no single JSON response; inspect MCP records") from None
    if not isinstance(data, dict):
        raise TypeError("unexpected MCP response")
    if parts[0] == "audit" and process.returncode == 2 and data.get("scope") == "local":
        return data
    if process.returncode == 2 and parts[0] in ("close", "focus-report", "login", "game"):
        return data
    if process.returncode and parts[0] not in ("wait", "start"):
        if parts[0] == "run-task" and getattr(args, "command", None) in ("submit", "lane", "run"):
            if (process.returncode == 2 and data.get("blocked") is True
                    and data.get("submitted") is False and not data.get("run_id")):
                raise SubmissionIssue("submission blocked; check guide and records", blocked=True)
            if data.get("error") == "unconfirmed_submission" and data.get("candidate_run_id"):
                raise SubmissionIssue("verify original record ownership",
                                      candidate=run_id(data["candidate_run_id"]))
        permissions = data.get("input_permissions")
        if permissions and not permissions["ready"]:
            raise ValueError("input permissions unconfirmed: " + permissions.get(
                "reason", "target elevated above service"
            ))
        if data.get("reason") in ("capture_failed", "invalid_or_cached_frame"):
            raise ValueError("capture not ready; no submission; check window and guide")
        if data.get("reason") == "handoff_mismatch":
            raise ValueError("handoff_mismatch: check guide and recover before another submission")
        raise ValueError(f"{parts[0]} failed or busy; inspect MCP records")
    return data


def idle(args, *extra, preflight_latest=None):
    result = mcp(args, "assert-idle", "--check-mcp", *extra)
    if result.get("idle") is not True or result.get("mcp_reachable") is not True:
        raise ValueError("MCP not confirmed idle")
    for expected in (preflight_latest, getattr(args, "expected_latest", None)):
        if expected is not None and latest_id(result) != expected:
            raise ValueError("MCP records changed since handoff; inspect guide before submitting")
    start = getattr(args, "expected_start", None)
    if start is not None and result["connection"].get("process_start_time") != start:
        raise ValueError("MCP instance start changed during idle check")
    return result["connection"]["pid"]


def latest_id(runs):
    if not isinstance(runs, dict) or "latest_run" not in runs:
        raise ValueError("missing latest MCP record evidence")
    latest = runs["latest_run"]
    return "." if latest is None else run_id(latest["run_id"])


def check_team_loader(project):
    """Reject global overrides and return only named per-preset rotations."""
    db = project / "user_data/custom_chars/db.json"
    if not db.is_file():
        raise ValueError("character database missing; cannot verify fixed team status")
    data = json.loads(db.read_text("utf-8-sig"))
    presets = data.get("team_presets") if isinstance(data, dict) else None
    if not isinstance(presets, list) or any(
        not isinstance(team, dict) or team.get("is_fixed") is not False for team in presets
    ):
        raise ValueError("benchmark requires fixed team disabled in the character center")

    config = project / "configs/TracklessRealmTask.json"
    settings = json.loads(config.read_text("utf-8-sig")) if config.is_file() else {}
    if not isinstance(settings, dict):
        raise ValueError("invalid trackless configuration")
    rotations = {}
    for n in range(1, 7):
        key = f"预设队伍{n}战斗轴"
        name = settings.get(key, "未绑定")
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"invalid rotation for preset {n}")
        if name != "未绑定":
            rotations[key] = name

    host = project / "src/combat/BaseCombatTask.py"
    plugin = project / "ok_import/trackless_realm/trackless_realm.py"
    if not (host.is_file() and plugin.is_file()):
        return rotations

    def methods(path):
        try:
            tree = ast.parse(path.read_text("utf-8-sig"), filename=path.name)
        except SyntaxError as exc:
            raise ValueError(f"cannot check installed loader: {path.name}:{exc.lineno}") from exc
        # Compatibility plugins may define the two hooks in conditional class branches.
        names = set()
        for cls in tree.body:
            if not isinstance(cls, ast.ClassDef):
                continue
            statements = list(cls.body)
            while statements:
                node = statements.pop()
                if isinstance(node, ast.If):
                    statements.extend(node.body + node.orelse)
                elif isinstance(node, ast.FunctionDef):
                    names.add(node.name)
        return names

    base, installed = methods(host), methods(plugin)
    if ("_load_team" in base and "_do_load_char" not in base
            and "_do_load_char" in installed and "_load_team" not in installed):
        characters = data.get("characters")
        if (rotations or not config.is_file() or data.get("auto_match_team") is not True
                or not isinstance(characters, dict)
                or not any(isinstance(c, dict) and c.get("feature_ids") for c in characters.values())):
            raise ValueError("installed trackless_realm overrides only _do_load_char; "
                             "host uses _load_team; update plugin for explicit bindings or verify "
                             "unbound presets, auto-match and character features")
    return rotations


def validate_plan(args):
    rotations = check_team_loader(args.project)
    if args.mode == "lane":
        if any(x is not None for x in (args.station, args.upper, args.lower)):
            raise ValueError("lane startup takes no half-station presets")
        lane_plugin(args.project)
        return
    if args.station is None or args.upper is None:
        raise ValueError("half-station mode requires --station and --upper")
    plugin = args.project / "ok_import/trackless_realm/trackless_realm.py"
    if args.station == 12 and plugin.is_file() and re.search(
        r"(?m)^\s*def _run_terminal\(", plugin.read_text("utf-8-sig")
    ):
        raise ValueError("use terminal-plan for three independent lanes; no half run submitted")
    if args.upper == args.lower or (args.mode == "full" and args.lower is None):
        raise ValueError("full needs a lower team; upper and lower must differ")
    if args.mode == "upper":
        config = args.project / "configs/AutoCombatTask.json"
        settings = json.loads(config.read_text("utf-8-sig"))
        if not isinstance(settings, dict) or settings.get("_enabled") is not False:
            raise ValueError("AutoCombatTask must be disabled before single-half testing")
    teams = (args.upper,) if args.mode == "upper" else (args.upper, args.lower)
    keys = {f"预设队伍{n}战斗轴" for n in teams}
    return {key: name for key, name in rotations.items() if key in keys}


def warmup(args, pid=None):
    report = mcp(args, "warmup")
    if (
        report.get("capture_ready") is not True or report.get("cached") is not False
        or not report.get("pid") or (pid is not None and report["pid"] != pid)
        or report.get("submitted") is not False
    ):
        raise ValueError("fresh capture not confirmed on expected MCP instance")
    return report


def require_orchestration(cli):
    files = ("mcp_focus.py", "mcp_close.py", "mcp_config.py")
    if not all(cli.with_name(name).is_file() for name in files):
        raise ValueError("update the MCP skill for focus, config protection and matching close")


def start(args):
    validate_plan(args)
    require_orchestration(args.cli)
    if not 0.3 <= args.poll_interval <= 60 or not 1 <= args.combat_timeout <= 600:
        raise ValueError("invalid poll interval or combat timeout")
    settings = {} if args.mode == "lane" else {
        "STATION": args.station,
        "UPPER_TEAM": args.upper,
        "LOWER_TEAM": args.lower or "",
        "POLL_INTERVAL": args.poll_interval,
        "COMBAT_TIMEOUT": args.combat_timeout,
        "ALLOW_LEAVE_STATION": 0,
        "EXIT_AFTER_UPPER": 1,
    }
    result = mcp(
        args, "start", "--target-exe", "HTGame.exe", "--wait-ready", str(args.wait_ready),
        *(["--check-only"] if args.check_only else []),
        *(["--reuse-ok-use"] if not args.check_only and getattr(args, "reuse_ok_use", False) else []),
        environment={"OK_NTE_BENCH_" + k: str(v) for k, v in settings.items()},
    )
    if result.get("submitted") is not False:
        raise ValueError("unexpected start response")
    if result.get("state") == "busy":
        return result, 3
    if result.get("error"):
        return result, 2
    if result.get("via") == "ok-use" and (
        result.get("start_receipt") != "matched" or result.get("started") is not True
        or result.get("launcher_elevated") is not True or not result.get("target_pid")
        or result.get("input_permissions", {}).get("target_pid") != result["target_pid"]
    ):
        return {**result, "error": "start_unconfirmed", "next": "guide"}, 2
    if args.check_only and result.get("state") == "planned":
        return result, 0
    if (result.get("idle") is not True or not result.get("pid")
            or result.get("input_permissions", {}).get("ready") is not True):
        return {**result, "error": "input_permissions_unconfirmed", "next": "guide"}, 2
    if args.check_only:
        return result, 0
    result["settings_applied"] = result["started"] and bool(settings)
    result["mode"] = args.mode
    try:
        result["capture"] = warmup(args, result["pid"])
    except ValueError as exc:
        return {**result, "capture_ready": False, "error": str(exc), "next": "guide"}, 2
    result["capture_ready"] = True
    result["next"] = (
        "verify_window_and_preflight" if result["started"] or args.mode == "lane"
        else "verify_existing_settings"
    )
    return result, 0


class SingleLane(argparse.Action):
    def __call__(self, parser, namespace, values, option_string=None):
        if getattr(namespace, self.dest, None) is not None:
            parser.error(f"choose only one {option_string}")
        setattr(namespace, self.dest, values)


def lane_plugin(project):
    folder = project / "ok_import/trackless_realm"
    source = (folder / "trackless_realm.py").read_bytes()
    version = json.loads((folder / "manifest.json").read_bytes())["version"]
    if (not re.fullmatch(r"\d+\.\d+\.\d+", version)
            or b"def _challenge_terminal_line(" not in source):
        raise ValueError("three-lane plugin required")
    return version, hashlib.sha256(source).hexdigest()


def lane_plan(args):
    check_team_loader(args.project)
    if args.reset_lane is not None and args.reset_lane != args.lane:
        raise ValueError("reset-lane must match the selected lane")
    rotation = getattr(args, "rotation", None)
    if rotation is not None:
        if not isinstance(rotation, str) or not rotation.strip() or rotation.strip() == "未绑定":
            raise ValueError("invalid lane rotation preset")
        rotation = rotation.strip()
    if args.execute and (not args.expected_pid or not args.expected_latest):
        raise ValueError("lane execution requires expected-pid and expected-latest from preflight")
    version, digest = lane_plugin(args.project)
    details = {
        "mode": "lane", "station": 12, "lane": args.lane,
        "reset_lane": args.reset_lane, "plugin_version": version,
        "plugin_sha256": digest,
    }
    if rotation is not None:
        details["lane_rotation"] = rotation
    return details


def station_layout(project, station):
    plugin_dir = project / "ok_import/trackless_realm"
    plugin = plugin_dir / "trackless_realm.py"
    if not plugin.is_file():
        raise ValueError("trackless_realm plugin missing")
    raw = plugin.read_bytes()
    text = raw.decode("utf-8-sig")
    required = (
        b"def _check_station_team(",
        b"def _benchmark_portraits_match(",
        b"def ensure_route_panel(",
        b"def ensure_preset_formation(",
    )
    if not all(marker in raw for marker in required):
        raise ValueError("update plugin for unified benchmark checks")
    match = re.search(r"ROUTE_STATION_COUNT\s*=\s*\{[^}]*ROUTE_SPECIAL\s*:\s*(\d+)", text)
    total = int(match[1]) if match else 12
    if not 1 <= station <= total:
        raise ValueError(f"station must be in 1..{total}")
    has_terminal = bool(
        re.search(r"(?m)^\s*def _run_terminal\(", text)
        and re.search(r"(?m)^\s*def _challenge_terminal_line\(", text)
    )
    digest = hashlib.sha256(raw).hexdigest()
    if station == total and has_terminal:
        manifest = plugin_dir / "manifest.json"
        if not manifest.is_file():
            raise ValueError("three-lane plugin manifest missing")
        version = json.loads(manifest.read_bytes())["version"]
        if not re.fullmatch(r"\d+\.\d+\.\d+", version):
            raise ValueError("three-lane plugin required")
        return {"station_kind": "terminal", "total_stations": total, "plugin_version": version, "plugin_sha256": digest}
    return {"station_kind": "two_half", "total_stations": total, "plugin_version": None, "plugin_sha256": digest}


def _clean_optional_rotation(value):
    if value is None:
        return None
    if not isinstance(value, str) or not value.strip() or value.strip() == "未绑定":
        raise ValueError("invalid rotation preset")
    return value.strip()


def _clean_optional_version(value):
    if value is None:
        return None
    if not re.fullmatch(r"v?\d+(\.\d+){1,3}", value):
        raise ValueError("invalid requested rotation version")
    return value


def unified_plan(args):
    check_team_loader(args.project)
    station = args.station if args.station is not None else 12
    scope = args.scope or "single"
    layout = station_layout(args.project, station)
    kind = layout["station_kind"]
    if not 0.3 <= args.poll_interval <= 60 or not 1 <= args.combat_timeout <= 600:
        raise ValueError("invalid poll interval or combat timeout")

    raw_resets = getattr(args, "reset_lane", None) or ()
    expanded_resets = []
    for item in raw_resets:
        if item == "all":
            expanded_resets.extend(LANE_NAMES)
        else:
            expanded_resets.append(item)
    reset_set = set(expanded_resets)
    if any(r not in LANE_NAMES for r in reset_set):
        raise ValueError("invalid reset-lane")
    reset_lanes = [side for side in LANE_NAMES if side in reset_set]
    formation_policy = getattr(args, "formation_policy", "apply-if-needed")
    if formation_policy == "verify-only" and kind != "terminal":
        raise ValueError("verify-only formation requires a three-lane terminal station")
    if kind == "two_half" and reset_lanes:
        raise ValueError("reset-lane is only supported on three-lane terminal stations")

    if scope == "all":
        if getattr(args, "lane", None) is not None:
            raise ValueError("--scope all does not accept --lane")
        if getattr(args, "preset", None) is not None or getattr(args, "roster", None):
            raise ValueError("--scope all uses per-line preset and roster options")
        if getattr(args, "rotation", None) is not None or getattr(args, "version", None):
            raise ValueError("--scope all uses per-line rotation and version options")
        if kind == "terminal":
            mode = "terminal_all"
            lanes = ["upper", "middle", "lower"]
            presets_by_side = {"upper": args.upper, "middle": args.middle, "lower": args.lower}
            if any(p is None for p in presets_by_side.values()) or len(set(presets_by_side.values())) != 3:
                raise ValueError("three-lane full run requires distinct --upper, --middle and --lower")
            upper_team, middle_team, lower_team = args.upper, args.middle, args.lower
        else:
            mode = "full"
            lanes = ["upper", "lower"]
            if args.middle is not None or args.middle_roster or args.middle_rotation or args.middle_version:
                raise ValueError("two-half station does not accept middle-line options")
            if args.upper is None or args.lower is None or args.upper == args.lower:
                raise ValueError("full requires distinct --upper and --lower")
            presets_by_side = {"upper": args.upper, "lower": args.lower}
            upper_team, middle_team, lower_team = args.upper, None, args.lower
        rosters = {LANE_NAMES[s]: getattr(args, f"{s}_roster", None) for s in lanes}
        requested_rotations = {
            LANE_NAMES[s]: _clean_optional_rotation(getattr(args, f"{s}_rotation", None))
            for s in lanes
            if getattr(args, f"{s}_rotation", None) is not None
        }
        versions = {
            LANE_NAMES[s]: _clean_optional_version(getattr(args, f"{s}_version", None))
            for s in lanes
            if getattr(args, f"{s}_version", None) is not None
        }
        if not set(reset_lanes) <= set(lanes):
            raise ValueError("reset-lane must belong to target lanes")
    else:
        target_side = getattr(args, "lane", None) or "upper"
        if kind == "two_half" and target_side != "upper":
            raise ValueError("two-half single run supports upper lane only")
        line_preset = getattr(args, target_side, None)
        if args.preset is not None and line_preset is not None and args.preset != line_preset:
            raise ValueError("conflicting preset options for selected lane")
        chosen_preset = args.preset if args.preset is not None else line_preset
        if chosen_preset is None:
            raise ValueError("single run requires --preset or lane preset")
        line_roster = getattr(args, f"{target_side}_roster", None)
        if args.roster and line_roster and list(args.roster) != list(line_roster):
            raise ValueError("conflicting roster options for selected lane")
        chosen_roster = args.roster or line_roster
        line_rotation = getattr(args, f"{target_side}_rotation", None)
        if args.rotation is not None and line_rotation is not None and args.rotation != line_rotation:
            raise ValueError("conflicting rotation options for selected lane")
        chosen_rotation = _clean_optional_rotation(args.rotation if args.rotation is not None else line_rotation)
        line_version = getattr(args, f"{target_side}_version", None)
        if args.version is not None and line_version is not None and args.version != line_version:
            raise ValueError("conflicting version options for selected lane")
        chosen_version = _clean_optional_version(args.version if args.version is not None else line_version)
        lanes = [target_side]
        presets_by_side = {target_side: chosen_preset}
        if kind == "terminal":
            mode = "lane"
            upper_team = chosen_preset if target_side == "upper" else None
            middle_team = chosen_preset if target_side == "middle" else None
            lower_team = chosen_preset if target_side == "lower" else None
        else:
            mode = "upper"
            config = args.project / "configs/AutoCombatTask.json"
            settings = json.loads(config.read_text("utf-8-sig"))
            if not isinstance(settings, dict) or settings.get("_enabled") is not False:
                raise ValueError("AutoCombatTask must be disabled before single-half testing")
            upper_team = chosen_preset
            middle_team = None
            lower_team = args.lower
            if lower_team is not None and lower_team == upper_team:
                raise ValueError("lower preset must differ from upper")
        rosters = {LANE_NAMES[target_side]: chosen_roster}
        requested_rotations = {LANE_NAMES[target_side]: chosen_rotation} if chosen_rotation else {}
        versions = {LANE_NAMES[target_side]: chosen_version} if chosen_version else {}

    if formation_policy == "verify-only" and not reset_set <= set(lanes):
        raise ValueError("verify-only formation cannot reset a lane outside the challenge plan")

    if args.execute and (not args.expected_pid or not args.expected_latest):
        raise ValueError("execution requires expected-pid and expected-latest from preflight")

    details = {
        "unified": True,
        "station_kind": kind,
        "scope": scope,
        "mode": mode,
        "station": station,
        "lanes": lanes,
        "lane": lanes[0] if scope == "single" else None,
        "presets": {LANE_NAMES[s]: p for s, p in presets_by_side.items()},
        "upper_team": upper_team,
        "middle_team": middle_team,
        "lower_team": lower_team,
        "reset_lanes": reset_lanes,
        "formation_policy": formation_policy,
        "allow_leave_station": bool(getattr(args, "allow_leave_station", False)),
        "plugin_version": layout["plugin_version"],
        "plugin_sha256": layout["plugin_sha256"],
        "combat_timeout": args.combat_timeout,
        "poll_interval": args.poll_interval,
        "requested_rotations": requested_rotations,
        "versions": versions,
    }
    return {**details, **resolve_unified_rotations(args.project, details, rosters)}


def local_plan(args):
    if getattr(args, "command", None) == "run":
        return unified_plan(args)
    if getattr(args, "command", None) == "lane":
        details = lane_plan(args)
    else:
        rotations = validate_plan(args)
        details = dict(mode=args.mode, station=args.station, upper_team=args.upper,
                       lower_team=args.lower, rotations=rotations)
    plugin = args.project / "ok_import/trackless_realm/trackless_realm.py"
    source = plugin.read_bytes()
    required = (b"def _check_station_team(", b"def _benchmark_portraits_match(")
    if not all(marker in source for marker in required):
        raise ValueError("update plugin for strict four-slot benchmark checks")
    details["plugin_sha256"] = hashlib.sha256(source).hexdigest()
    if details["mode"] == "lane":
        rosters = {LANE_NAMES[args.lane]: getattr(args, "roster", None)}
    else:
        rosters = {"上行线": getattr(args, "upper_roster", None)}
        if args.mode == "full":
            rosters["下行线"] = getattr(args, "lower_roster", None)
    versions = {}
    for line in rosters:
        option = "upper_version" if line == "上行线" else "lower_version"
        if details["mode"] == "lane":
            option = "roster_version"
        if (version := getattr(args, option, None)) is not None:
            if not re.fullmatch(r"v?\d+(\.\d+){1,3}", version):
                raise ValueError("invalid requested rotation version")
            versions[line] = version
    details["versions"] = versions
    return {**details, **resolve_rotations(args.project, details, rosters)}


def preflight(args):
    details = local_plan(args)
    require_orchestration(args.cli)
    ready = mcp(args, "preflight", "--check-mcp", "--target-exe", "HTGame.exe")
    if ready.get("ready_for_baseline") is not True or ready.get("mcp_reachable") is not True:
        raise ValueError("MCP preflight failed")
    permissions = ready.get("input_permissions")
    if not isinstance(permissions, dict) or permissions.get("ready") is not True:
        raise ValueError("target permission check missing or failed")
    latest = latest_id(ready.get("runs"))
    pid = idle(args, preflight_latest=latest)
    if type(pid) is not int or pid <= 0 or pid != ready["connection"]["pid"]:
        raise ValueError("MCP instance changed")
    start = getattr(args, "expected_start", None)
    if start is not None and (not math.isfinite(start) or start <= 0
                              or ready["connection"].get("process_start_time") != start):
        raise ValueError("MCP instance start differs from handoff")
    return {
        "plan_id": fingerprint((pid, latest, details)),
        **({"upper11_tool": ready["upper11_tool"]} if getattr(args, "command", None) == "skyreach-upper"
           and ready.get("upper11_tool") == "submit_upper11" else {}),
        "pid": pid,
        "latest_id": latest,
        "input_permissions": permissions,
        "focus_monitor": True,
        **details,
    }


UPPER11_ROSTER = ("零", "九原", "浔", "娜娜莉")
UPPER11_CLASSES = ("ZeroUpper11", "JiuyuanUpper11", "HotoriUpper11", "NanallyUpper11")
UPPER11_IMPL = tuple("external:zjhn11/" + name.removesuffix("Upper11").lower()
                     for name in UPPER11_CLASSES)
UPPER11_PLUGIN = "5899e87701842f42dbbe6150119184989febb8841027abd397a440699cfe3b69"


def upper11_identity(plan, start, game_pid):
    return fingerprint(("skyreach-upper", plan["plan_id"], start, game_pid))


def upper11_plan(project, pid, start, game_pid, latest):
    """Rebuild the sole native operation from trusted host state, never a client plan."""
    args = argparse.Namespace(project=project, mode="upper", station=11, upper=2, lower=None,
                              upper_roster=UPPER11_ROSTER, upper_version="1.0.0")
    details = local_plan(args)
    rows = details["teams"]["上行线"]
    manifest = project / "ok_import/trackless_realm/manifest.json"
    if (details["plugin_sha256"] != UPPER11_PLUGIN
            or json.loads(manifest.read_bytes())["version"] != "1.0.21"
            or not details["selections"]["上行线"]["binding"]
            or tuple(row["impl_id"] for row in rows) != UPPER11_IMPL
            or tuple(row["class"] for row in rows) != UPPER11_CLASSES):
        raise ValueError("unexpected upper11 plugin or team")
    plan = dict(details, pid=pid, latest_id=latest, plan_id=fingerprint((pid, latest, details)))
    return upper11_identity(plan, start, game_pid), plan


def skyreach_upper(args):
    """Read-only diagnosis. A reported connection or approval grants no execution rights."""
    plan = preflight(args)
    if plan["pid"] != args.expected_pid or args.connected_pid not in (None, plan["pid"]):
        raise ValueError("MCP instance differs from guide or Skyreach connection")
    if args.game_pid <= 0 or plan["input_permissions"].get("target_pid") != args.game_pid:
        raise ValueError("game PID differs from handoff")
    rows = plan["teams"]["上行线"]
    binding = plan["selections"]["上行线"]["binding"]
    if not binding or [row["impl_id"] for row in rows] != args.expected_impl:
        raise ValueError("verify explicit upper binding and four implementations in slot order")

    # Keep this fingerprint separate from submit's confirmation after a fresh frame.
    digest = upper11_identity(plan, args.expected_start, args.game_pid)
    missing = ["guarded_upper_submission"]
    offer = {}
    if plan.get("upper11_tool") == "submit_upper11":
        expected, _ = upper11_plan(args.project, plan["pid"], args.expected_start,
                                   args.game_pid, plan["latest_id"])
        if expected != digest:
            raise ValueError("native upper11 requires the exact station, roster and version")
        missing = ["trusted_single_call_approval"]
        offer = {"native_tool": "submit_upper11", "next": "stop"}
        if args.native_call != "denied":
            if args.connected_pid is None:
                offer["next"] = "inspect_current_session_connections"
            else:
                offer["next"] = "verify_native_scope_and_confirmation"
                # Only the main session can resolve prior decisions and pending receipts.
                offer["business_review"] = {
                    "if_needed_once_per_plan": digest,
                    "summary": (
                        f"限时第11站上行, 站内套用预设2（{'、'.join(UPPER11_ROSTER)}）, "
                        "external:zjhn11/ 1.0.0, 仅1次, 转下行立即退站, "
                        "不连站、不重置、不消耗、不领奖。套队可能移走下行同名角色"
                    ),
                }
    if args.connected_pid is None:
        missing.append("skyreach_connection_evidence")
    if not offer and args.native_call != "approved":
        missing.append("native_call_approval")
    return {
        "state": "blocked", "next": "stop_no_guarded_native_submission",
        "submitted": False, "executable": False, "missing": missing,
        "service_online": True, "idle": True, "pid": plan["pid"],
        "process_start_time": args.expected_start, "game_pid": args.game_pid,
        "reported_connected_pid": args.connected_pid, "reported_native_call": args.native_call,
        "latest_id": plan["latest_id"], "diagnostic_id": digest, "plan_valid": True,
        "mode": "upper", "station": plan["station"], "upper_team": plan["upper_team"],
        "binding": binding, "plugin_sha256": plan["plugin_sha256"],
        "rotation_id": plan["rotation_id"], "sources": rows, "portraits": plan["portraits"],
        **offer,
    }


def submit_portrait(args):
    from portrait import digest, validate_db

    if (len(set(args.roster)) != 4 or any(not n.strip() or n.casefold() == "unknown" for n in args.roster)
            or args.observed_name != args.roster[args.slot - 1] or args.active != args.preset):
        raise ValueError("verify active preset and independent character name")
    if (args.preview is None) != (args.confirm_save is None):
        raise ValueError("save requires both preview run ID and confirmed review ID")
    if args.preview is not None and (run_id(args.preview) != args.expected_latest
                                     or not re.fullmatch("[0-9a-f]{64}", args.confirm_save)):
        raise ValueError("latest run must be the reviewed preview")
    import cv2
    import numpy as np

    evidence = args.name_crop.read_bytes()
    name_img = cv2.imdecode(np.frombuffer(evidence, np.uint8), cv2.IMREAD_COLOR)
    if name_img is None or name_img.std() < 8:
        raise ValueError("missing character name crop")
    db = args.project / "user_data/custom_chars/db.json"
    raw = db.read_bytes()
    plan = {"pid": args.expected_pid, "preset": args.preset, "roster": args.roster,
            "slot": args.slot, "observed_name": args.observed_name, "name_hash": digest(evidence),
            "db": str(db), "db_hash": digest(raw)}
    validate_db(json.loads(raw), plan)
    config = args.project / "configs/AutoCombatTask.json"
    if json.loads(config.read_bytes())["_enabled"] is not False:
        raise ValueError("disable persistent AutoCombatTask in the isolated test profile")
    if args.preview:
        directory = args.project / "logs/mcp" / args.preview
        if ((directory / "save.attempt").exists()
                or digest((directory / "portrait.json").read_bytes()) != args.confirm_save):
            raise ValueError("preview changed or already used")
    ready = mcp(args, "preflight", "--check-mcp", "--target-exe", "HTGame.exe")
    if (ready.get("ready_for_baseline") is not True or ready.get("mcp_reachable") is not True
            or ready["connection"]["pid"] != args.expected_pid
            or ready["input_permissions"]["ready"] is not True
            or ready["input_permissions"]["target_pid"] != args.game_pid):
        raise ValueError("unverified game or MCP instance")
    plan["game_pid"] = args.game_pid
    warmup(args, args.expected_pid)
    logic = Path(__file__).with_name("portrait.py").read_text("utf8")
    adapter = Path(__file__).with_name("run_portrait.py").read_text("utf8")
    bound = (f"{logic}\nPLAN = {plan!r}\nPREVIEW = {args.preview!r}\n"
             f"CONFIRM = {args.confirm_save!r}\n")
    source = adapter.replace("from portrait import PLAN, execute", bound)
    compile(source, "run_portrait.py", "exec")
    with tempfile.TemporaryDirectory() as tmp:
        script = Path(tmp) / "portrait_task.py"
        script.write_text(source, encoding="utf8")
        if idle(args) != args.expected_pid or db.read_bytes() != raw:
            raise ValueError("profile or service changed")
        result = mcp(args, "run-task", str(script), "--expected-pid", str(args.expected_pid),
                     "--expected-latest", args.expected_latest)
    rid = run_id(result.get("run_id"))
    return {"run_id": rid, "submitted": True, "challenge": False,
            "action": "associate_and_rescan" if args.preview else "preview",
            "next": "check_run", "evidence": str(args.project / "logs/mcp" / rid)}


def monitored_entry(source, cli):
    marker = "    def run(self):"
    if source.count(marker) != 1:
        raise ValueError("expected a single benchmark run method")
    module = cli.with_name("mcp_focus.py")
    digest = hashlib.sha256(module.read_bytes()).hexdigest()
    wrapper = f"""    def run(self):
        import hashlib
        import runpy
        from pathlib import Path

        observer = Path({str(module)!r})
        if hashlib.sha256(observer.read_bytes()).hexdigest() != {digest!r}:
            raise RuntimeError("MCP focus module changed")
        with runpy.run_path(str(observer))["monitor"](self):
            result = self._benchmark_body()
            if not isinstance(result, dict) or len(repr(result)) <= 2000:
                return result
            import json
            rid = self.executor.current_job.owner.removeprefix("mcp:")
            path = Path("logs/mcp") / rid / "benchmark.json"
            payload = json.dumps(dict(run_id=rid, result=result), allow_nan=False).encode()
            with path.open("xb") as stream:
                stream.write(payload)
            return dict(benchmark_sha256=hashlib.sha256(payload).hexdigest(), run_id=rid)

    def _benchmark_body(self):"""
    return source.replace(marker, wrapper)


def submit(args):
    plan = preflight(args)
    expected_pid = getattr(args, "expected_pid", None)
    if expected_pid is not None and plan["pid"] != expected_pid:
        raise ValueError("MCP instance changed since handoff")
    if not args.execute:
        capture = warmup(args, plan["pid"])
        return {**plan, "state": "ready", "submitted": False, "capture": capture}
    if (not expected_pid or getattr(args, "expected_latest", None) != plan["latest_id"]
            or getattr(args, "expected_plan", None) != plan["plan_id"]):
        raise ValueError("missing or changed preflight plan, PID or latest record")
    if plan.get("unified"):
        name = "run_benchmark.py"
        source = Path(__file__).with_name(name).read_text("utf8")
        marker = "EXPECTED_ROTATIONS = {}"
        if source.count(marker) != 1:
            raise ValueError("entry has no unique rotation guard")
        source = source.replace(marker, f"EXPECTED_ROTATIONS = {plan['rotations']!r}")
    elif plan["mode"] == "lane":
        name = "run_terminal_lane.py"
        key = "LANE_PLAN"
        expected = (LANE_NAMES[args.lane], args.reset_lane is not None,
                    plan["plugin_version"], plan["plugin_sha256"])
        source = Path(__file__).with_name(name).read_text("utf8")
        marker = f"{key} = None"
        if source.count(marker) != 1:
            raise ValueError("entry has no unique plan guard")
        source = source.replace(marker, f"{key} = {expected!r}")
    else:
        name = "run_upper_benchmark.py" if plan["mode"] == "upper" else "run_full_station_benchmark.py"
        key = "EXPECTED_PRESETS"
        expected = (plan["station"], plan["upper_team"], plan["lower_team"])
        source = Path(__file__).with_name(name).read_text("utf8")
        marker = f"{key} = None"
        if source.count(marker) != 1:
            raise ValueError("entry has no unique plan guard")
        source = source.replace(marker, f"{key} = {expected!r}")
        marker = "EXPECTED_ROTATIONS = {}"
        if source.count(marker) != 1:
            raise ValueError("entry has no unique rotation guard")
        source = source.replace(marker, f"EXPECTED_ROTATIONS = {plan['rotations']!r}")
    guard = Path(__file__).with_name("rotation_guard.py").read_text("utf8")
    imports = [node for node in ast.parse(source).body
               if isinstance(node, ast.ImportFrom) and node.module == "rotation_guard"]
    if len(imports) != 1 or source.count("BENCHMARK_PLAN = None") != 1:
        raise ValueError("entry missing four-slot guard")
    lines = source.splitlines(keepends=True)
    lines[imports[0].lineno - 1:imports[0].end_lineno] = [guard + "\n"]
    source = "".join(lines)
    source = source.replace("BENCHMARK_PLAN = None", f"BENCHMARK_PLAN = {plan!r}")
    source = monitored_entry(source, args.cli)
    compile(source, name, "exec")
    # The host reads the entire file synchronously before returning the run ID.
    with tempfile.TemporaryDirectory() as tmp:
        task = Path(tmp) / name
        task.write_text(source, encoding="utf8")
        if idle(args) != plan["pid"]:
            raise ValueError("MCP instance changed before submission")
        if fingerprint((plan["pid"], plan["latest_id"], local_plan(args))) != plan["plan_id"]:
            raise ValueError("rotation plan changed immediately before submission")
        try:
            response = mcp(
                args, "run-task", str(task),
                "--expected-pid", str(plan["pid"]), "--expected-latest", plan["latest_id"],
            )
            rid = run_id(response.get("run_id"))
            if (rid == plan["latest_id"] or response.get("submitted", True) is not True
                    or response.get("operation", "run_task") != "run_task"
                    or response.get("blocked") or response.get("error")):
                raise ValueError("conflicting submission receipt")
        except SubmissionIssue:
            raise
        except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError) as exc:
            raise SubmissionIssue("unconfirmed submission; inspect original records") from exc
    option = f" --lane {plan['lane']}" if plan["mode"] == "lane" and plan.get("lane") else ""
    return {**plan, "submitted": True, "run_id": rid, "next": f"resume {rid}{option}"}


def reasons(data):
    if data.get("result_truncated"):
        return ["truncated MCP result; verify original log and screen evidence"]
    issues = []
    mode = data["mode"]
    full = mode in ("full", "full_station", "station")
    if data["status"] not in ("succeeded", "completed", "success"):
        issues.append("run not successful")
    if not full and mode != "upper":
        issues.append("unknown mode")
    if data["result_status"] != ("station_cleared" if full else "upper_cleared"):
        issues.append("clearance unconfirmed")
    if not full and data.get("halves"):
        issues.append("unexpected station halves")
    legacy_full = full and data["exited_to_platform"] is None and data.get("exit_sec") is None
    if not legacy_full and data["exited_to_platform"] is not True:
        issues.append("exit unconfirmed")
    if not data["log_available"] or not data["total_actions"]:
        issues.append("missing Planner evidence")
    if data["hud_diagnostics"].get("reanchor"):
        issues.append("HUD reanchored; inspect timeline")
    if data["sound"] not in ("listening", "disabled"):
        issues.append("unknown sound state")
    for key, maximum in (("station", 12), ("upper_team", 6), ("lower_team", 6)):
        value = data[key]
        if key == "lower_team" and not full and value is None:
            continue
        if type(value) is not int or not 1 <= value <= maximum:
            issues.append(f"invalid {key}")
    if data["upper_team"] == data["lower_team"]:
        issues.append("identical presets")
    for key, low, high in (("poll_interval", 0.3, 60), ("combat_timeout", 1, 600)):
        if type(data[key]) not in (int, float) or not low <= data[key] <= high:
            issues.append(f"invalid {key}")
    if not data["hud_seconds"] or data["hud_seconds"] < 0:
        issues.append("missing HUD duration")
    for side in ("upper", "lower") if full else ("upper",):
        half = data.get("halves", {}).get(side, {}) if full else data
        count = half.get("hud_sample_count")
        if (
            type(half.get("elapsed_sec")) not in (int, float)
            or not math.isfinite(half["elapsed_sec"])
            or half["elapsed_sec"] <= 0
        ):
            issues.append(f"{side} missing elapsed time")
        if type(half.get("sound_actions")) is not int or half["sound_actions"] < 0:
            issues.append(f"{side} missing sound count")
        if (
            type(count) is not int
            or count < 2
            or not half.get("hud_seconds")
            or (seconds(half.get("hud_first")) or 0) > 600
        ):
            issues.append(f"{side} invalid HUD evidence")
        roster = half.get("loaded_chars")
        if (
            not isinstance(roster, (list, tuple))
            or len(roster) != 4
            or not all(
                isinstance(row, (list, tuple))
                and len(row) == 2
                and all(isinstance(x, str) and x.strip() for x in row)
                and row[0] not in ("BaseChar", "Unknown")
                for row in roster
            )
        ):
            issues.append(f"{side} incomplete roster")
    if full and len(data.get("halves", {})) == 2:
        upper, lower = (data["halves"][s] for s in ("upper", "lower"))
        if (seconds(lower["hud_first"]) or 0) > (seconds(upper["hud_last"]) or 0):
            issues.append("HUD increased at handoff")
    return issues


def _group_recommendation(group, baseline, inspect_ids, legacy):
    if group["rollback_ids"]:
        return "rollback"
    unverified = not group["source_id"] or not baseline["source_id"]
    if (baseline["run_id"] in inspect_ids or inspect_ids.intersection(group["run_ids"])
            or (not legacy and unverified)):
        return "inspect"
    if group["source_id"] and group["source_id"] == baseline["source_id"]:
        return "same_source"
    difference = group["median_delta_seconds"]
    if group["hud"]["count"] < 2 or abs(difference) <= baseline["poll_interval"]:
        return "repeat"
    return "candidate" if difference < 0 else "keep_baseline"


def review(root, ids, baseline=None, threshold=DEFAULT_ROLLBACK_SECONDS, *, diagnostic=False):
    if len(set(ids + ([baseline] if baseline else []))) != len(ids) + bool(baseline):
        raise ValueError("duplicate run ID")
    runs = []
    failures = {}
    reference = None
    for rid in ([baseline] if baseline else []) + ids:
        data = summarize(root / "logs/mcp" / run_id(rid), require_id=True)
        if diagnostic and rid != baseline:
            data["diagnostic"] = True
        problems = reasons(data)
        data["rotation_verified"] = False
        if data["diagnostic"] and rid == baseline:
            problems.append("diagnostic baseline")
        if not data["diagnostic"]:
            if reference is None:
                reference = data
            else:
                problems.extend(compare(reference, data)["reasons"])
        if problems:
            failures[rid] = sorted(set(problems))
        runs.append(data)
    report = {"accepted": not failures, "reasons": failures, "runs": runs}
    upper_runs = [r for r in runs if r["mode"] == "upper"]
    report["formation_review_ids"] = [r["run_id"] for r in upper_runs]
    if upper_runs:
        report["formation_review"] = {
            "changed_ids": [r["run_id"] for r in upper_runs if r["lower_avatar_slots_changed"]],
            "decreased_ids": [r["run_id"] for r in upper_runs if r["lower_avatar_count_decreased"]],
            "unknown_ids": [
                r["run_id"] for r in upper_runs if r["lower_avatar_slots_changed"] is None
            ],
            "post_exit_identity": "unverified",
            "reopen_requires_authorization": True,
        }
    report["diagnostic_ids"] = [r["run_id"] for r in runs if r["diagnostic"]]
    report["inspect_ids"] = [
        run["run_id"]
        for run in runs
        if run["issues"]["ERROR"]["count"]
        or run["hud_diagnostics"]
        or run["diagnostics"]["alerts"]
        or run["strict_route"]["failed"]
        or run["strict_route"]["expired"]
        or (run["heavy"] and run["heavy"]["started"] != run["heavy"]["ended"])
    ]
    if failures:
        return report
    for run in runs:
        run["source_id"] = source_id(run) if rotation_verified(run) else None
        run["rotation_verified"] = bool(run["source_id"])
    report["unverified_source_ids"] = [r["run_id"] for r in runs if not r["source_id"]]
    if report["unverified_source_ids"]:
        report["accepted"] = False
        for rid in report["unverified_source_ids"]:
            failures[rid] = ["unverified rotation"]
    samples = [r for r in runs if r["run_id"] != baseline and not r["diagnostic"]]
    if not samples:
        report["recommendation"] = "diagnostic_only"
        return report
    if baseline:
        deltas = [compare(runs[0], run)["delta"] for run in samples]
        report["delta"] = deltas
        report["rollback_ids"] = [
            run["run_id"] for run, delta in zip(samples, deltas)
            if delta["hud_seconds"] >= threshold
        ]
        report["threshold_seconds"] = threshold
        rollback_ids = set(report["rollback_ids"])
    groups = []
    inspect_ids = set(report["inspect_ids"])
    legacy = False
    for group, members in group_sources(samples, legacy=legacy):
        times = [run["hud_seconds"] for run in members]
        group["hud"] = {
            "count": len(times), "minimum": min(times), "maximum": max(times),
            "mean": round(mean(times), 2), "median": median(times),
        }
        if baseline:
            group["rollback_ids"] = [rid for rid in group["run_ids"] if rid in rollback_ids]
            group["median_delta_seconds"] = group["hud"]["median"] - runs[0]["hud_seconds"]
            group["recommendation"] = _group_recommendation(group, runs[0], inspect_ids, legacy)
        groups.append(group)
    report["source_groups"] = groups
    if not report["accepted"]:
        report["recommendation"] = "inspect"
        for group in groups:
            group["recommendation"] = "inspect"
    elif len(groups) == 1:
        report["hud"] = groups[0]["hud"]
        if baseline:
            report["recommendation"] = groups[0]["recommendation"]
    elif baseline:
        report["recommendation"] = "per_source"
    return report


def focus_report(args, rid):
    directory = args.project / "logs/mcp" / run_id(rid)
    if not (directory / "focus").is_dir():
        return {"available": False, "reason": "no_focus_record"}
    result = mcp(args, "focus-report", str(directory))
    rows = result.get("rows", [])
    if (result.get("scope") != "local" or result.get("submitted") is not False
            or result.get("invalid") or len(rows) != 1 or rows[0]["run_id"] != rid):
        return {"available": False, "reason": "unconfirmed_focus_record"}
    return {**rows[0], "available": True}


def close_session(args):
    if args.expected_pid <= 0:
        raise ValueError("expected a positive service PID")
    if args.expected_latest != ".":
        run_id(args.expected_latest)
    receipt = args.project / "logs/mcp/.started.json"
    protected = {}
    if receipt.is_file():
        owner = json.loads(receipt.read_bytes())
        if "config_guard" in owner:
            protected = owner["config_guard"]["files"]
            if not isinstance(protected, dict) or not protected:
                raise ValueError("invalid config receipt")
    result = mcp(args, "close", "--expected-pid", str(args.expected_pid),
                 "--expected-latest", args.expected_latest)
    if result.get("closed") is not True:
        return {**result, "next": "guide"}, 2
    if (result.get("pid") != args.expected_pid or result.get("submitted") is not False
            or type(result.get("launcher_elevated")) is not bool
            or result["launcher_elevated"] is not result.get("closer_elevated")):
        return {**result, "error": "unconfirmed_close_receipt", "next": "guide"}, 2
    configs = result.get("configs", {})
    if result.get("error"):
        return {**result, "next": "verify_config"}, 2
    if (not isinstance(configs, dict) or protected.keys() - configs.keys()
            or any(state not in ("restored", "unchanged") for state in configs.values())):
        return {**result, "error": "unconfirmed_configs", "next": "verify_config"}, 2
    return result, 0


def resume(args):
    rid = run_id(args.run_id)
    result = mcp(args, "wait", rid, "--timeout", str(args.timeout))
    if result.get("run_id") != rid:
        raise ValueError("wait returned mismatched ID")
    if result.get("timed_out") or result.get("stalled"):
        option = f" --lane {args.lane}" if getattr(args, "lane", None) else ""
        return {"run_id": rid, "state": "unconfirmed", "next": f"resume {rid}{option}"}, 3
    if result.get("status") not in ("succeeded", "failed", "cancelled"):
        raise ValueError("unconfirmed wait state")
    pid = idle(args, "--run-id", rid)
    focus = focus_report(args, rid)
    detected_mode = None
    if not getattr(args, "lane", None):
        status_path = args.project / "logs/mcp" / rid / "status.json"
        if status_path.is_file():
            from summarize_benchmark import read_result

            try:
                status_data = json.loads(status_path.read_text("utf-8-sig"))
                if isinstance(status_data, dict):
                    detected_mode = read_result(status_path.parent, status_data).get("mode")
            except (OSError, ValueError):
                detected_mode = None
    from terminal import evidence_accepted, has_terminal_baseline, read_run

    failed_terminal = (
        result["status"] != "succeeded"
        and has_terminal_baseline(args.project / "logs/mcp" / rid)
    )
    if getattr(args, "lane", None) or detected_mode in ("lane", "terminal_all") or failed_terminal:

        audit = mcp(args, "audit", rid)
        if (audit.get("scope") != "local" or audit.get("submitted") is not False
                or len(audit["runs"]) != 1 or audit["runs"][0].get("state") != result["status"]):
            raise ValueError("lane audit does not match wait receipt")
        row = read_run(args.project / "logs/mcp" / rid, audit["runs"][0])
        if getattr(args, "lane", None) and row["lane"] != LANE_NAMES[args.lane]:
            raise ValueError("wrong lane receipt")
        accepted = evidence_accepted(row)
        return {**row, "idle": True, "pid": pid, "accepted": accepted,
                "focus": focus}, 0 if accepted else 4
    if result.get("status") != "succeeded":
        return {
            "run_id": rid,
            "state": result.get("status"),
            "phase": result.get("phase"),
            "focus": focus,
            "idle": True,
            "pid": pid,
            "accepted": False,
        }, 4
    data = review(args.project, [rid])
    return {**data, "idle": True, "pid": pid, "run_id": rid,
            "focus": focus}, 0 if data["accepted"] else 4


def dependency_report(args):
    packages = {
        "live": {"ok": "ok-script", "psutil": "psutil"},
        "desktop": {"ok_use": "ok-use", "PIL": "Pillow"},
        "ocr": {
            "cv2": "opencv-python", "numpy": "numpy",
            "onnxocr": "onnxocr-ppocrv6", "openvino": "openvino",
        },
    }[args.mode]
    missing = [pkg for name, pkg in packages.items() if not importlib.util.find_spec(name)]
    hints = []
    if args.mode == "live":
        if not args.cli or not args.cli.is_file():
            missing.append("ok-use-ok-mcp-orchestration")
            hints.append(
                "Install https://github.com/os233/ok-use-ok-mcp-orchestration "
                "and pass --cli <skill>/scripts/mcp_cli.py before doctor."
            )
        else:
            try:
                require_orchestration(args.cli)
            except ValueError as exc:
                missing.append("mcp-focus-config-close")
                hints.append(str(exc))
        files = (
            "src/config.py",
            "src/sound_trigger/SoundCombatContext.py",
        )
        if not all((args.project / path).is_file() for path in files):
            missing.append("ok-nte")
            hints.append("Set --project to the ok-nte source root.")
        if not (args.project / "ok_import/trackless_realm/trackless_realm.py").is_file():
            missing.append("trackless_realm")
            hints.append("Import the Trackless Realm .okscript in ok-nte before live benchmarks.")
    if args.mode == "desktop" and missing:
        hints.append("Use ok-use Python. New environment: uv tool install --with Pillow ok-use")
    elif any(pkg in missing for pkg in packages.values()):
        hints.append(
            "Use ok-nte Python. Restore dependencies in the host root with uv sync --locked."
        )
    return {"mode": args.mode, "missing": missing, "hints": hints, "submitted": False}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--cli", type=Path, help="trusted mcp_cli.py")
    commands = parser.add_subparsers(dest="command", required=True)
    doctor = commands.add_parser("doctor", help="Check local dependencies without starting MCP")
    doctor.add_argument("mode", choices=("live", "desktop", "ocr"))
    commands.add_parser("warmup", help="verify fresh idle frame without a task")
    game = commands.add_parser("game", allow_abbrev=False, help="one authorized CN launcher attempt")
    game.add_argument("--launch-dir", type=Path, required=True)
    game.add_argument("--ok-use-pid", type=int, required=True)
    game.add_argument("--allow-launch-focus", action="store_true", required=True)
    login = commands.add_parser("login", allow_abbrev=False, help="NTE login before MCP startup")
    login.add_argument("--launch-dir", type=Path, required=True)
    login.add_argument("--ok-use-pid", type=int, required=True)
    login.add_argument("--allow-foreground", action="store_true")
    focus = commands.add_parser("focus", help="read focus evidence for a single local run")
    focus.add_argument("run_id")
    close = commands.add_parser("close", allow_abbrev=False, help="close one owned idle service")
    close.add_argument("--expected-pid", type=int, required=True)
    close.add_argument("--expected-latest", required=True)
    prepare = commands.add_parser(
        "prepare", allow_abbrev=False, help="offline portrait and loadout plan; no window input"
    )
    prepare.add_argument("--active", type=int, choices=range(1, 7), help="confirmed active preset")
    prepare.add_argument("--profiles", type=Path, help="local character_profile library")
    prepare.add_argument("--field", action="append", default=[], help="required verified field")
    prepare.add_argument("--for-character", action="append", default=[], help="limit loadout checks")
    prepare.add_argument("--current-profile", action="append", default=[], help="checked basename")
    prepare.add_argument("--refresh", action="append", default=[], help="rescan named loadout")
    portrait = commands.add_parser("portrait", allow_abbrev=False, help="scan or confirm one missing portrait")
    portrait.add_argument("--expected-pid", type=int, required=True)
    portrait.add_argument("--expected-latest", required=True)
    portrait.add_argument("--game-pid", type=int, required=True)
    portrait.add_argument("--active", type=int, choices=range(1, 7), required=True)
    portrait.add_argument("--preset", type=int, choices=range(1, 7), required=True)
    portrait.add_argument("--roster", nargs=4, required=True)
    portrait.add_argument("--slot", type=int, choices=range(1, 5), required=True)
    portrait.add_argument("--observed-name", required=True)
    portrait.add_argument("--name-crop", type=Path, required=True)
    portrait.add_argument("--preview", help="reviewed preview run ID")
    portrait.add_argument("--confirm-save", help="review ID only after explicit user consent")
    handoff = commands.add_parser(
        "skyreach-upper", allow_abbrev=False,
        help="read-only upper handoff diagnosis; no capture, task file or submission",
    )
    handoff.set_defaults(mode="upper", lower=None)
    handoff.add_argument("--station", type=int, choices=range(1, 13), required=True)
    handoff.add_argument("--upper", type=int, choices=range(1, 7), required=True)
    handoff.add_argument("--upper-roster", nargs=4, required=True)
    handoff.add_argument("--upper-version", required=True)
    handoff.add_argument("--expected-impl", nargs=4, required=True)
    handoff.add_argument("--expected-pid", type=int, required=True)
    handoff.add_argument("--expected-start", type=float, required=True)
    handoff.add_argument("--expected-latest", required=True)
    handoff.add_argument("--game-pid", type=int, required=True)
    handoff.add_argument("--connected-pid", type=int, help="reported Skyreach connection only")
    handoff.add_argument("--native-call", choices=("unknown", "denied", "approved"),
                         default="unknown", help="reported status only; never grants permission")
    plan = commands.add_parser("submit", help="online preflight only unless --execute")
    launch = commands.add_parser("start", help="start service only, never submit")
    launch.add_argument("--check-only", action="store_true",
                        help="check launch permissions without starting MCP or capturing")
    launch.add_argument(
        "--wait-ready", type=int, choices=range(1, 121), default=45, metavar="SECONDS"
    )
    launch.add_argument("--reuse-ok-use", action="store_true",
                        help="allow an already authorized ok-use launcher for this start only")
    launch.add_argument("--poll-interval", type=float, default=2.0)
    launch.add_argument("--combat-timeout", type=int, default=360)
    for command in (plan, launch, prepare):
        if command is prepare:
            command.add_argument("--mode", choices=("upper", "full", "lane", "terminal_all"))
            command.add_argument("--station", type=int, choices=range(1, 13), default=12)
            command.add_argument("--scope", choices=("single", "all"))
            command.add_argument("--lane", action=SingleLane, choices=LANE_NAMES)
            command.add_argument("--preset", type=int, choices=range(1, 7))
            command.add_argument("--middle", type=int, choices=range(1, 7))
            command.add_argument("--roster", nargs=4, metavar="CHAR")
            command.add_argument("--middle-roster", nargs=4, metavar="CHAR")
            command.add_argument("--upper", type=int, choices=range(1, 7))
        else:
            modes = ("upper", "full", "lane") if command is launch else ("upper", "full")
            command.add_argument("--mode", choices=modes, required=True)
            command.add_argument("--station", type=int, choices=range(1, 13), required=command is plan)
            command.add_argument("--upper", type=int, choices=range(1, 7), required=command is not launch)
        command.add_argument("--lower", type=int, choices=range(1, 7))
    unified = commands.add_parser(
        "run", allow_abbrev=False,
        help="unified station 1-12 benchmark (default station 12 upper single lane); preflight only unless --execute",
    )
    unified.add_argument("--station", type=int, choices=range(1, 13), default=12)
    unified.add_argument("--scope", choices=("single", "all"), default="single")
    unified.add_argument("--lane", action=SingleLane, choices=LANE_NAMES)
    unified.add_argument("--preset", type=int, choices=range(1, 7))
    unified.add_argument("--upper", type=int, choices=range(1, 7))
    unified.add_argument("--middle", type=int, choices=range(1, 7))
    unified.add_argument("--lower", type=int, choices=range(1, 7))
    unified.add_argument("--roster", nargs=4, metavar="CHAR")
    unified.add_argument("--upper-roster", nargs=4, metavar="CHAR")
    unified.add_argument("--middle-roster", nargs=4, metavar="CHAR")
    unified.add_argument("--lower-roster", nargs=4, metavar="CHAR")
    unified.add_argument("--rotation")
    unified.add_argument("--upper-rotation")
    unified.add_argument("--middle-rotation")
    unified.add_argument("--lower-rotation")
    unified.add_argument("--version")
    unified.add_argument("--upper-version")
    unified.add_argument("--middle-version")
    unified.add_argument("--lower-version")
    unified.add_argument(
        "--formation-policy", choices=("apply-if-needed", "verify-only"), default="apply-if-needed",
        help="verify-only: require the existing four-slot lineup at the three-lane terminal",
    )
    unified.add_argument("--reset-lane", action="append", choices=(*LANE_NAMES, "all"), default=[])
    unified.add_argument(
        "--allow-leave-station",
        action="store_true",
        help="leave an existing in-station screen before starting with explicit authorization",
    )
    unified.add_argument("--combat-timeout", type=int, default=360)
    unified.add_argument("--poll-interval", type=float, default=2.0)
    lane = commands.add_parser(
        "lane", allow_abbrev=False, help="one terminal lane, preflight only unless --execute"
    )
    lane.add_argument("--lane", action=SingleLane, required=True, choices=LANE_NAMES)
    lane.add_argument("--reset-lane", action=SingleLane, choices=LANE_NAMES,
                      help="reset only this lane with explicit authorization")
    for command in (plan, prepare):
        command.add_argument("--upper-roster", nargs=4, metavar="CHAR")
        command.add_argument("--lower-roster", nargs=4, metavar="CHAR")
    lane.add_argument("--roster", nargs=4, metavar="CHAR")
    lane.add_argument(
        "--rotation",
        help="in-memory rotation preset name for this lane; does not edit db.json",
    )
    plan.add_argument("--upper-version")
    plan.add_argument("--lower-version")
    lane.add_argument("--roster-version")
    for command in (plan, lane, unified):
        command.add_argument("--expected-plan", help="plan_id from the confirmed preflight")
        command.add_argument("--execute", action="store_true")
        command.add_argument("--expected-latest", help="last record from preflight or .")
        command.add_argument("--expected-pid", type=int, help="reject a changed MCP instance")
    wait = commands.add_parser("resume")
    wait.add_argument("--lane", action=SingleLane, choices=LANE_NAMES)
    wait.add_argument("run_id")
    wait.add_argument("--timeout", type=int, default=1200)
    report = commands.add_parser("review")
    report.add_argument("--with-focus", action="store_true",
                        help="include per-run local focus evidence using --cli")
    report.add_argument("ids", nargs="+")
    report.add_argument("--baseline")
    report.add_argument("--diagnostic", action="store_true", help="evidence only, no speed vote")
    report.add_argument("--rollback-seconds", type=float, default=DEFAULT_ROLLBACK_SECONDS)
    check = commands.add_parser("terminal-plan", help="offline pending lanes and preset conflicts")
    check.add_argument("--times", nargs=3, metavar=("UPPER", "MIDDLE", "LOWER"))
    for lane in ("upper", "middle", "lower"):
        check.add_argument("--" + lane, type=int, choices=range(1, 7))
    terminal = commands.add_parser("terminal", help="offline three-lane receipt review")
    terminal.add_argument("ids", nargs="+")
    trip = commands.add_parser("itinerary", help="offline multi-station audit and comparison")
    trip.add_argument("ids", nargs="+")
    trip.add_argument("--output", type=Path, help="new directory for CSV and Markdown")
    past = commands.add_parser("history", help="offline station timeline and comparison")
    past.add_argument("--mode", choices=("full", "upper"))
    past.add_argument("ids", nargs="*")
    past.add_argument("--latest", type=int)
    past.add_argument("--station", type=int, choices=range(1, 13))
    past.add_argument("--upper", type=int, choices=range(1, 7))
    past.add_argument("--lower", type=int, choices=range(1, 7))
    past.add_argument("--vs-first", action="store_true")
    past.add_argument("--output", type=Path, help="new directory for CSV and Markdown")
    args = parser.parse_args(argv)
    args.project = args.project.resolve()
    if args.command == "doctor":
        check = dependency_report(args)
        print(json.dumps(check, indent=2))
        return 2 if check["missing"] else 0
    if (args.command not in ("review", "history", "terminal-plan", "prepare")
            or getattr(args, "with_focus", False)) and not args.cli:
        parser.error("supply --cli for this command")
    try:
        if args.cli:
            args.cli = args.cli.resolve(strict=True)
        if args.command == "prepare":
            from preparation import prepare_teams

            data = prepare_teams(args)
            code = 0 if data["next"] == "preflight" else 3
        elif args.command == "portrait":
            data, code = submit_portrait(args), 0
        elif args.command == "terminal-plan":
            from terminal import plan as terminal_plan

            data, code = terminal_plan(args)
        elif args.command in ("itinerary", "terminal"):

            if len(set(args.ids)) != len(args.ids):
                raise ValueError("duplicate run ID")
            for rid in args.ids:
                run_id(rid)
            audit = mcp(args, "audit", *args.ids)
            if args.command == "terminal":
                from terminal import review as terminal_review

                data, code = terminal_review(args, audit)
            else:
                from itinerary import itinerary

                data, code = itinerary(args, audit), 0
        elif args.command == "history":
            from station_history import history

            data, code = history(args, run_id, reasons)
        elif args.command == "game":
            data = mcp(args, "game", "--launch-dir", str(args.launch_dir.resolve()),
                       "--ok-use-pid", str(args.ok_use_pid), "--allow-launch-focus")
            code = 0 if (data.get("phase") == "game" and data.get("submitted") is False
                         and data.get("pid") and data.get("hwnd")
                         and data.get("next") in ("login", "verify_hud")) else 2
        elif args.command == "login":
            options = ["--launch-dir", str(args.launch_dir.resolve()), "--ok-use-pid",
                       str(args.ok_use_pid)]
            if args.allow_foreground:
                options.append("--allow-foreground")
            data = mcp(args, "login", *options)
            code = 0 if (data.get("phase") == "login" and data.get("next") == "verify_hud"
                         and data.get("submitted") is False and data.get("restored") is True
                         and (args.allow_foreground or data.get("borrowed") is False)) else 2
        elif args.command == "warmup":
            data, code = warmup(args), 0
        elif args.command == "close":
            require_orchestration(args.cli)
            data, code = close_session(args)
        elif args.command == "focus":
            data = focus_report(args, args.run_id)
            code = 0 if data["available"] else 2
        elif args.command == "start":
            data, code = start(args)
        elif args.command == "skyreach-upper":
            data, code = skyreach_upper(args), 3
        elif args.command in ("submit", "lane", "run"):
            data, code = submit(args), 0
        elif args.command == "resume":
            if args.timeout < 1:
                raise ValueError("positive timeout required")
            data, code = resume(args)
        else:
            if not math.isfinite(args.rollback_seconds) or args.rollback_seconds <= 0:
                raise ValueError("positive rollback threshold required")
            data = review(
                args.project, args.ids, args.baseline, args.rollback_seconds,
                diagnostic=args.diagnostic,
            )
            if args.with_focus:
                data["focus_ids"] = {}
                for row in data["runs"]:
                    row["focus"] = focus_report(args, row["run_id"])
                    evidence = row["focus"].get("foreground_evidence", "unknown")
                    data["focus_ids"].setdefault(evidence, []).append(row["run_id"])
            code = 0 if data["accepted"] else 4
    except SubmissionIssue as exc:
        data = {"error": str(exc), "previous_latest": args.expected_latest}
        if exc.blocked:
            data.update(state="blocked", submitted=False, next="inspect_handoff")
        else:
            data.update(state="unconfirmed", submitted=None, next="recover_without_resubmitting")
            if exc.candidate and exc.candidate != args.expected_latest:
                data["candidate_run_id"] = exc.candidate
        code = 2
    except (OSError, ValueError, KeyError, TypeError) as exc:
        data = {"error": str(exc) if type(exc) is ValueError else type(exc).__name__}
        if args.command == "start":
            data.update(submitted=False, next="guide")
        if args.command == "close":
            data.update(closed=None, submitted=False, next="guide")
        if args.command == "resume":
            data["run_id"] = args.run_id
        if args.command == "skyreach-upper":
            data.update(state="unconfirmed", submitted=False, executable=False,
                        plan_valid=False, next="inspect_handoff")
        if isinstance(exc, RotationResolutionError):
            data["error"] = str(exc)
            data.update(exc.details)
        if isinstance(exc, MissingPortrait):
            data["error"] = str(exc)
            if exc.details:
                data.update(exc.details)
            if args.command in ("submit", "run") and not args.execute:
                data.update(submitted=False, next="prepare")
        if args.command == "portrait" or (args.command in ("submit", "lane", "run") and args.execute):
            data["next"] = "inspect MCP records; never resubmit on unknown status"
        code = 2
    print(json.dumps(data, ensure_ascii=False, indent=2))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
