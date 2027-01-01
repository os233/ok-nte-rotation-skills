"""Offline upper and full-station timeline. Keep raw log lines and local paths out of reports."""

import csv
import json
import math
import re
from statistics import median

from rotation_guard import rotation_verified
from summarize_benchmark import (
    compare,
    group_sources,
    read_result,
    source_id,
    summarize,
)

STAMP = re.compile(r"^([01]\d|2[0-3]):([0-5]\d):([0-5]\d)\.(\d{3})\s")
BRANCHES = {
    "上行索敌时队伍界面不可见": "hidden_first",
    "上行末波复核期间队伍界面消失": "hud_faded",
    "上行末波连续两帧": "early_exit",
    "上行末波后站点与队伍界面消失": "hud_faded",
    "上行末波无敌人指示": "final_wave",
    "直走新帧波次": "fresh_wave",
    "直走确认零波": "zero_continue",
    "直走恢复导航标记": "marker_resumed",
    "寻路波次分数非法": "invalid_wave",
    "跳过战后切人": "skip_switch",
    "检测到下行线, 结束旧战斗": "direct_handoff",
    "触发点边缘": "edge", "触发点场内": "field", "反转停步": "reversal",
    "Target lost for 1s": "rotate_search",
}
FIELDS = {
    "navigation_s": "进站导航秒", "formation_s": "站点选择与编队秒", "load_s": "载入至首个场景信号秒",
    "searches": "列车寻路次数", "misses": "交互超时次数", "teleports": "站台传送次数",
    "upper_walks": "上行寻路次数", "lower_walks": "下行寻路次数",
    "upper_entry_s": "上行进场秒", "lower_entry_s": "下行进场秒",
    "upper_load_s": "上行至加载秒", "lower_load_s": "下行至加载秒",
    "upper_fight_s": "上行实战秒", "lower_fight_s": "下行实战秒",
    "fight_s": "实战合计秒", "upper_hud_s": "上行倒计时跨度秒",
    "lower_hud_s": "下行倒计时跨度秒", "hud_s": "本轮倒计时跨度秒",
    "recheck_s": "上行复核至退出秒", "post_combat_s": "退出至下行秒",
    "handoff_s": "复核至下行秒", "lower_recoveries": "下行全区找回次数",
    "lower_timeouts": "下行跟踪超时次数", "lower_reversals": "下行反转停步次数",
    "wave_stops": "上行波次停步次数", "target_failures": "上行索敌失败记录",
    "click_decision_s": "确认弹窗至决策秒", "first_click_s": "确认弹窗至点击秒",
    "clicks": "成绩点击次数", "settlement_s": "清站确认秒",
    "remaining_s": "结算剩余秒", "exit_s": "退站秒", "wall_s": "任务全程秒",
}


def timeline(path, *, upper_only=False):
    times = {}
    searches = misses = teleports = 0
    observed = set()
    walks = {"upper": 0, "lower": 0}
    side = None
    previous = day = 0
    recoveries = timeouts = reversals = clicks = failures = stops = 0
    tracked = directions = wave_logging = False
    ambiguous = False
    rechecking = fighting = False
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            match = STAMP.match(line)
            if not match:
                continue
            hour, minute, second, ms = map(int, match.groups())
            now = ((hour * 60 + minute) * 60 + second) * 1000 + ms
            if previous - now > 43200000:
                day += 86400000
            previous = now
            now += day
            if "Task:开始轨外之境" in line:
                times["navigation"] = now
            if "navigation" in times and "station" not in times:
                searches += "寻找幽灵号列车交互点" in line
                misses += "wait_until timeout" in line and "BaseNTETask.find_interac" in line
                teleports += "已点击传送, 等待到达轨外之境站台" in line
                if "站台连续无交互且画面停滞" in line:
                    observed.add("stalled")
            if re.search(r"Task:进入 .*环线 第[0-9]+站", line):
                times.setdefault("station", now)
            if "已点击开始挑战" in line:
                times.setdefault("challenge", now)
            if "challenge" in times and ("走向波次触发点" in line or "检测到 buff 介绍" in line):
                times.setdefault("scene", now)
            if "REACHED_LOWER_HALF=True" in line:
                times["handoff"] = now
            if "EXITED_TO_PLATFORM=True" in line:
                times["exit"] = now
            if "转向搜敌回调复核转场" in line:
                observed.add("turn_callback")
            if upper_only and "已点击开始挑战" in line:
                side = "upper"
                times["upper"] = now
            if upper_only and "REACHED_LOWER_HALF=True" in line:
                times["lower"] = now
                side = None
            if "Task:进入半场: " in line and not upper_only:
                previous_side = side
                side = "upper" if "上行线" in line else "lower" if "下行线" in line else None
                if side in times:
                    if side != previous_side or fighting or not rechecking:
                        ambiguous = True
                else:
                    times[side] = now
                    fighting = False
                rechecking = False
            if not side:
                continue
            if "Task:检测到 buff 介绍弹窗" in line or "Task:停止寻路: 波次复核" in line:
                rechecking = True
            if "combat session started" in line or "combat first engage" in line:
                fighting = True
            if "已点击开始挑战" in line or "Task:进入 " in line:
                rechecking = False
            for token, name in BRANCHES.items():
                if token in line:
                    observed.add(name)
            loaded = side + "_load"
            if "Task:load char success " in line:
                times.setdefault(loaded, now)
            if loaded not in times:
                walks[side] += int("走向波次触发点" in line)
                if side == "upper":
                    wave_logging |= "停止寻路:" in line
                    stops += int("停止寻路: 波次复核" in line)
                else:
                    if found := re.search(r"导航跟踪.*全区找回=(\d+)", line):
                        tracked = True
                        recoveries += int(found[1])
                        timeouts += int("导航跟踪超时" in line)
                    if "触发点边缘" in line or "触发点场内" in line:
                        directions = True
                        reversals += int("反转停步" in line)
            if side == "upper":
                if any(t in line for t in (
                    "CombatCheck:targeting enemy for", "上行末波无敌人指示",
                    "上行索敌时队伍界面不可见",
                )):
                    times["start"] = now
                failures += int("target_enemy failed" in line)
                if "combat_once out of combat break" in line:
                    times["end"] = now
            elif "索敌期间确认成绩弹窗" in line:
                times.setdefault("dialog", now)
            elif "检测到覆盖成绩确认弹窗, 点击[确认]" in line:
                times.setdefault("decision", now)
            elif "Task:left_click 确认 " in line and "decision" in times:
                clicks += 1
                times.setdefault("click", now)

    def span(a, b):
        if not ambiguous and a in times and b in times and times[a] <= times[b]:
            return (times[b] - times[a]) / 1000
        return None

    row = {
        "navigation_s": span("navigation", "station"),
        "formation_s": span("station", "challenge"), "load_s": span("challenge", "scene"),
        "exit_s": span("handoff", "exit"),
        "searches": searches if "navigation" in times else None,
        "misses": misses if "navigation" in times else None,
        "teleports": teleports if "navigation" in times else None,
        "observed": sorted(observed), "ambiguous": ambiguous,
        "recheck_s": span("start", "end"), "post_combat_s": span("end", "lower"),
        "handoff_s": span("start", "lower") if span("start", "end") is not None else None,
        "click_decision_s": span("dialog", "decision"), "first_click_s": span("dialog", "click"),
        "clicks": clicks if "decision" in times else None,
        "wave_stops": stops if wave_logging else None,
        "target_failures": failures if "upper" in times else None,
        "lower_timeouts": timeouts if tracked else None,
        "lower_recoveries": recoveries if tracked else None,
        "lower_reversals": reversals if directions else None,
    }
    for half in walks:
        delay = span(half, half + "_load")
        row[half + "_load_s"] = delay
        row[half + "_walks"] = walks[half] if delay is not None else None
    return row


def metrics(data, path):
    from summarize_benchmark import seconds

    row = timeline(path, upper_only=data["mode"] == "upper")
    row["sources"] = data["sources"]
    row["source_id"] = source_id(data) if rotation_verified(data) else None
    row["rotation_verified"] = bool(row["source_id"])
    halves = data.get("halves", {"upper": data})
    for side, half in halves.items():
        row[side + "_entry_s"] = half.get("entry_sec")
        row[side + "_fight_s"] = half["elapsed_sec"]
        row[side + "_hud_s"] = half["hud_seconds"]
    lower = halves.get("lower", {})
    row.update(
        settlement_s=lower.get("settlement_sec"), remaining_s=seconds(lower.get("settlement_hud")),
        fight_s=data["elapsed_sec"], wall_s=data["mcp_wall_sec"],
        exit_s=data["exit_sec"] if data["exit_sec"] is not None else row["exit_s"],
        hud_s=data["hud_seconds"],
    )
    for key in FIELDS:
        value = row.get(key)
        if type(value) not in (float, int) or not math.isfinite(value) or value < 0:
            row[key] = None
    return row


def diagnose(row, delta):
    notes = []
    if row["misses"]:
        notes.append("站台交互超时, 检查初始朝向和重复前进")
    if row["teleports"] and row["misses"] and row["navigation_s"] is not None:
        notes.append("交互失败后传送恢复, 单独核对进站时间")
    for side, label in (("upper", "上行"), ("lower", "下行")):
        if (row[side + "_walks"] or 0) > 1:
            notes.append(label + "重复寻路, 分查波次停步和丢标")
    if row["wave_stops"] and row["wave_stops"] > 1:
        notes.append("波次多次停步, 核对新帧和数字区, 不能由停步反推误读")
    if row["lower_timeouts"] or row["lower_reversals"] or "rotate_search" in row["observed"]:
        notes.append("核对边缘方向、反转松键和旋转搜索, 全区找回次数不等于反转次数")
    if row["target_failures"]:
        if row["handoff_s"] is not None:
            notes.append("上行索敌失败后已确认换线, 核对转场等待")
        else:
            notes.append("上行索敌失败, 核对后续下行加载与敌人信号")
    if (row["first_click_s"] or 0) >= 5:
        notes.append("首次点击延迟, 核对收尾角色、战后切人和队伍遮挡")
    if (row["clicks"] or 0) > 1:
        notes.append("确认多次点击, 检查按钮重识别和弹窗消失证据")
    if (delta.get("recheck_s") or 0) <= -0.2 and (delta.get("post_combat_s") or 0) >= 0.2:
        notes.append("等待移至战后, 用复核至下行全段评估收益")
    if (delta.get("wall_s") or 0) < 0 and (delta.get("fight_s") or 0) < 0:
        notes.append("战斗也缩短, 不将全程变化全部归因于任务")
    if "fresh_wave" in row["observed"] and "zero_continue" not in row["observed"]:
        notes.append("已换帧, 未证明零波续走")
    if "hud_faded" in row["observed"] and "hidden_first" not in row["observed"]:
        notes.append("复核中 HUD 消失, 首帧隐藏未命中")
    if row["hud_diagnostics"]:
        notes.append("核对 HUD 异常采样和结算双帧")
    if row["inspect"]:
        notes.append("核对告警、路线及动作完整性")
    return notes


def select_runs(root, args):
    if args.latest is None:
        if not args.ids or any(v is not None for v in (args.station, args.upper, args.lower)):
            raise ValueError("supply ordered IDs or --latest N --station S --upper U --lower L")
        return args.ids
    if args.ids or args.latest < 1 or None in (args.station, args.upper, args.lower):
        raise ValueError("--latest requires station and both teams, without IDs")
    found = []
    for path in root.glob("*/status.json"):
        try:
            status = json.loads(path.read_text("utf-8-sig"))
            if not isinstance(status, dict):
                continue
            result = read_result(path.parent, status)
        except (OSError, ValueError):
            continue
        created = status.get("created_at")
        if (
            result.get("station") == args.station
            and result.get("upper_team") == args.upper
            and result.get("lower_team") == args.lower
            and result.get("mode") in (
                ("upper",) if args.mode == "upper" else ("full", "station", "full_station")
            )
            and type(created) in (float, int) and math.isfinite(created)
        ):
            found.append((created, path.parent.name))
    return [rid for _, rid in sorted(found)[-args.latest:]]


def history(args, validate_id, reasons):
    root = args.project / "logs/mcp"
    ids = [validate_id(rid) for rid in select_runs(root, args)]
    if not ids or len(set(ids)) != len(ids):
        raise ValueError("no matching runs or duplicate run ID")
    rows, excluded = [], {}
    reference = None
    for rid in ids:
        if args.vs_first and ids[0] in excluded:
            excluded[rid] = ["requested baseline unavailable"]
            continue
        folder = root / rid
        try:
            data = summarize(folder, require_id=True)
            problems = reasons(data)
            if data["diagnostic"] or data["station_incomplete"]:
                problems.append("requires complete timing run")
            if args.mode and (args.mode == "upper") != (data["mode"] == "upper"):
                problems.append("mode mismatch")
            if data["exited_to_platform"] is not True:
                problems.append("exit unconfirmed")
            if reference and not problems:
                problems.extend(compare(reference, data)["reasons"])
            if problems:
                excluded[rid] = sorted(set(problems))
                continue
            row = metrics(data, folder / "run.log")
        except (ValueError, OSError, TypeError, KeyError, AttributeError, OverflowError) as exc:
            excluded[rid] = ["invalid record: " + type(exc).__name__]
            continue
        if row["ambiguous"]:
            excluded[rid] = ["repeated half markers"]
            continue
        reference = reference or data
        route = data["strict_route"]
        row.update(
            run_id=rid, hud_diagnostics=data["hud_diagnostics"],
            inspect=bool(data["issues"]["ERROR"]["count"] or data["issues"]["WARNING"]["count"]
                         or data["diagnostics"]["alerts"] or route["failed"] or route["expired"]),
        )
        base = rows[0 if args.vs_first else -1] if rows else None
        row["baseline"] = base["run_id"] if base else None
        row["delta"] = {
            k: round(row[k] - base[k], 3) for k in FIELDS
            if base and row[k] is not None and base[k] is not None
        }
        row["notes"] = diagnose(row, row["delta"])
        rows.append(row)
    groups = []
    for group, members in group_sources(rows, legacy=all(r["sources"] is None for r in rows)):
        stats = {}
        for key in FIELDS:
            values = [r[key] for r in members if r[key] is not None]
            if values:
                stats[key] = {"n": len(values), "median": round(median(values), 3),
                              "min": min(values), "max": max(values)}
        groups.append({**group, "stats": stats})
    scope = {k: reference[k] for k in ("station", "upper_team", "lower_team")} if reference else {}
    result = {
        "mode": reference["mode"] if reference else None,
        "submitted": False, "scope": scope, "versions_verified": False,
        "runs": rows, "excluded": excluded, "source_groups": groups,
        "stats": groups[0]["stats"] if len(groups) == 1 else {},
        "unverified_source_ids": [r["run_id"] for r in rows if not r["source_id"]],
        "inspect_ids": [r["run_id"] for r in rows if r["inspect"] or r["hud_diagnostics"]],
        "unobserved": sorted((set(BRANCHES.values()) | {"stalled", "turn_callback"}) - {x for r in rows for x in r["observed"]}),
        "requested": args.latest or len(ids),
        "comparison": "first" if args.vs_first else "previous",
        "next": "inspect_exclusions" if excluded or (args.latest and len(rows) < args.latest)
        else "verify_versions_and_evidence",
    }
    if args.output and rows:
        export(args.output, result)
    return result, 0 if not excluded and len(rows) == result["requested"] else 4


def export(directory, result):
    directory.mkdir(parents=True, exist_ok=False)
    rows = result["runs"]
    with (directory / "history.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        writer.writerow(["运行ID", "对照ID", "源码组", *FIELDS.values(),
                         *("差值-" + label for label in FIELDS.values()), "命中分支", "排查建议"])
        for row in rows:
            writer.writerow([row["run_id"], row["baseline"], row["source_id"],
                             *(row[k] for k in FIELDS),
                             *(row["delta"].get(k) for k in FIELDS),
                             " ".join(row["observed"]), " / ".join(row["notes"])])
    labels = {
        "stalled": "站台停滞", "turn_callback": "转向搜敌回调",
        "hidden_first": "首帧隐藏", "hud_faded": "复核中界面消失",
        "early_exit": "提前退出", "final_wave": "末波复核", "fresh_wave": "波次换帧",
        "zero_continue": "零波续走", "marker_resumed": "直走找回标记",
        "invalid_wave": "非法分数", "skip_switch": "跳过战后切人",
        "direct_handoff": "直接交接", "edge": "边缘方向", "field": "场内方向",
        "reversal": "反转松键", "rotate_search": "丢标旋转搜索",
    }
    scope = result["scope"]
    last_id = rows[-1]["run_id"]
    base_id = rows[-1]["baseline"] or "无"
    lines = [
        f"# {'单上行' if result['mode'] == 'upper' else '全站'} · 第 {scope['station']} 站复盘 · 上行队 {scope['upper_team']} "
        f"/ 下行队 {scope['lower_team']}",
        "",
        f"有效 {len(rows)} / 请求 {result['requested']}。未核实包版本。空白代表缺证据。",
        "差值为本次减对照。复核与交接时间有重叠, 不与战斗时间重复相加。", "",
        f"本次 {last_id}, 对照 {base_id}。",
        "",
        "|指标|本次|对照|差值|本组中位数|样本数|", "|---|---:|---:|---:|---:|---:|",
    ]
    last = rows[-1]
    last_group = next(g for g in result["source_groups"] if last_id in g["run_ids"])
    base = next((r for r in rows if r["run_id"] == last["baseline"]), {})
    for key, label in FIELDS.items():
        stats = last_group["stats"].get(key, {})
        cells = (label, last[key], base.get(key), last["delta"].get(key),
                 stats.get("median"), stats.get("n", 0))
        lines.append("|" + "|".join("" if v is None else str(v) for v in cells) + "|")
    lines.extend(["", "## 按源码分组", ""])
    for group in result["source_groups"]:
        label = group["source_id"][:12] if group["source_id"] else "源码未核实"
        hud = group["stats"]["hud_s"]
        lines.append(f"- {label} · {', '.join(group['run_ids'])} · HUD 中位数 {hud['median']} 秒"
                     f"（{hud['min']}–{hud['max']} 秒）")
    lines.extend(["", "## 各轮证据"])
    for row in rows:
        lines.append(f"- {row['run_id']} 对照 {row['baseline'] or '无'}。"
                     + "、".join(labels[x] for x in row["observed"])
                     + " " + "。".join(row["notes"]))
    if result["unobserved"]:
        lines.extend(["", "未观察到 " + "、".join(labels[x] for x in result["unobserved"])])
    for rid, problems in result["excluded"].items():
        lines.append(f"- 排除 {rid} " + " / ".join(problems))
    (directory / "review.md").write_text("\n".join(lines) + "\n", encoding="utf8")
