"""Read local multi-station evidence. Never start MCP or submit a task."""

import csv
import json
import re

from station_history import STAMP
from summarize_benchmark import parse_result

FIELDS = {
    "wall_s": "全程秒",
    "combat_s": "战斗调用秒",
    "noncombat_s": "扣除战斗秒",
    "npc_s": "NPC寻路交互秒",
    "transfer_s": "完整换站秒",
    "exit_s": "退站秒",
    "recenter": "贴边回中",
    "stalls": "停滞重搜",
    "crossings": "门标横跳",
    "match_ms": "日志慢匹配毫秒",
    "matches": "慢匹配记录数",
}
SIGNALS = {"recenter": "门标贴边", "stalls": "浮游小姐寻路未推进", "crossings": "门标横跨画面"}


def events(path):
    day = previous = 0
    with path.open(encoding="utf-8-sig", errors="replace") as stream:
        for line in stream:
            stamp = STAMP.match(line)
            if not stamp:
                continue
            h, m, s, ms = map(int, stamp.groups())
            now = ((h * 60 + m) * 60 + s) * 1000 + ms
            if previous - now > 43200000:
                day += 86400000
            previous = now
            yield day + now, line


def read_run(directory):
    status = json.loads((directory / "status.json").read_text(encoding="utf-8-sig"))
    result = parse_result(status.get("result"))
    if (
        status.get("run_id") != directory.name
        or status.get("state") != "succeeded"
        or result.get("exited_to_platform") is not True
    ):
        raise ValueError("successful platform receipt required")
    start = finish = entered = cleared = None
    stations, transfers, teams = [], [], []
    signals, clicks, fallback = {}, [], False
    combat = 0
    for now, line in events(directory / "run.log"):
        if "Task:开始轨外之境" in line:
            if start is not None:
                raise ValueError("multiple journeys")
            start = now
        elif found := re.search(r"Task:进入 限时环线 第(\d+)站", line):
            number = int(found[1])
            if start is None or now < start or finish is not None or entered is not None:
                raise ValueError("unexpected station entry")
            if stations:
                if number != stations[-1] + 1 or now < cleared:
                    raise ValueError("invalid station sequence")
                transfer = {
                    "from": stations[-1],
                    "to": number,
                    "transfer_s": (now - cleared) / 1000,
                    "npc_s": None,
                    "load_s": None,
                    **signals,
                }
                if len(clicks) == 1 and cleared <= clicks[0] <= now and not fallback:
                    transfer.update(
                        npc_s=(clicks[0] - cleared) / 1000, load_s=(now - clicks[0]) / 1000
                    )
                else:
                    transfer["reason"] = "map_fallback" if fallback else "unconfirmed_click"
                transfers.append(transfer)
            entered = now
            stations.append(number)
            presets, calls = {}, []
        elif entered is not None:
            if team := re.search(r"Task:([上下])行线 已套用预设队伍([1-6])\b", line):
                if presets.setdefault(team[1], int(team[2])) != int(team[2]):
                    raise ValueError("preset changed within station")
            elif call := re.search(r"Task:ST123_COMBAT=(\d+\.\d{3})\s*$", line):
                calls.append(int(call[1].replace(".", "")))
            elif done := re.search(r"Task:ST123_CLEAR=(\d+)\s", line):
                if (
                    int(done[1]) != stations[-1]
                    or len(calls) < 2
                    or len(presets) != 2
                    or sum(calls) > now - entered + 100
                ):
                    raise ValueError("incomplete station or combat evidence")
                teams.append(presets)
                combat += sum(calls)
                entered, cleared = None, now
                signals = dict.fromkeys(SIGNALS, 0)
                signals.update(matches=0, match_ms=0)
                clicks, fallback = [], False
        elif "Task:已结束行程, 回到站台" in line:
            if cleared is None or now < cleared or finish is not None:
                raise ValueError("invalid exit")
            finish = now
        elif cleared is not None and finish is None:
            if "NPC 对话: 点击[去下一站]" in line:
                clicks.append(now)
            fallback |= "路线图直选" in line
            for key, marker in SIGNALS.items():
                signals[key] += marker in line
            if slow := re.search(r"trackless_station_door(?:_left)? match (\d+\.\d+)ms", line):
                signals["matches"] += 1
                signals["match_ms"] = round(signals["match_ms"] + float(slow[1]), 3)
    if (
        finish is None
        or entered is not None
        or not transfers
        or stations != result.get("completed")
        or any(t != teams[0] for t in teams)
    ):
        raise ValueError("unconfirmed itinerary, teams or exit")
    totals = {
        k: round(sum(t[k] for t in transfers), 3)
        for k in (*SIGNALS, "matches", "match_ms", "transfer_s")
    }
    if all(t["npc_s"] is not None for t in transfers):
        totals["npc_s"] = round(sum(t["npc_s"] for t in transfers), 3)
    else:
        totals["npc_s"] = None
    return dict(
        run_id=directory.name,
        stations=stations,
        upper=teams[0]["上"],
        lower=teams[0]["下"],
        wall_s=(finish - start) / 1000,
        exit_s=(finish - cleared) / 1000,
        combat_s=combat / 1000,
        noncombat_s=(finish - start - combat) / 1000,
        transfers=transfers,
        **totals,
    )


def itinerary(args, audit):
    records = audit.get("runs", [])
    if (
        audit.get("scope") != "local"
        or audit.get("submitted") is not False
        or [r["run_id"] for r in records] != args.ids
        or any(r["state"] != "succeeded" or r.get("counts") is None for r in records)
    ):
        raise ValueError("local audit and complete successful records required")
    if len(args.ids) > 1 and audit.get("same_source") is not True:
        raise ValueError("matching script evidence required")
    rows = []
    for record in records:
        row = read_run(args.project / "logs/mcp" / record["run_id"])
        row["audit_next"] = record["next"]
        row["alert_counts"] = record["counts"]
        row["alert_windows"] = record.get("alert_windows", {})
        if rows:
            base = rows[0]
            if any(row[k] != base[k] for k in ("stations", "upper", "lower")):
                raise ValueError("different station range or teams")
            row["delta"] = {
                k: None if None in (row[k], base[k]) else round(row[k] - base[k], 3) for k in FIELDS
            }
        rows.append(row)
    if args.output:
        export(args.output, rows)
    return {
        "scope": "local",
        "submitted": False,
        "versions_verified": False,
        "runs": rows,
        "baseline": rows[0]["run_id"],
        "same_source": audit.get("same_source"),
    }


def export(directory, rows):
    directory.mkdir(parents=True, exist_ok=False)
    lines = [
        "# 连站复盘",
        "",
        "首行为对照。版本需另核实。空白表示缺证据。完整换站包含 NPC 时间。",
        "",
        "|运行 ID|" + "|".join(FIELDS.values()) + "|",
        "|---|" + "---:|" * len(FIELDS),
    ]
    with (directory / "itinerary.csv").open("x", encoding="utf-8-sig", newline="") as stream:
        writer = csv.writer(stream)
        keys = [
            "from",
            "to",
            "npc_s",
            "load_s",
            "transfer_s",
            *SIGNALS,
            "matches",
            "match_ms",
            "reason",
        ]
        writer.writerow(["run_id", *keys])
        for row in rows:
            values = [str(row[k]) if row[k] is not None else "" for k in FIELDS]
            lines.append("|" + row["run_id"] + "|" + "|".join(values) + "|")
            if "delta" in row:
                deltas = [
                    str(row["delta"][k]) if row["delta"][k] is not None else "" for k in FIELDS
                ]
                lines.append("|较首轮变化|" + "|".join(deltas) + "|")
            for trip in row["transfers"]:
                writer.writerow([row["run_id"], *(trip.get(k) for k in keys)])
    lines.extend(["", "## 换站详情", ""])
    for row in rows:
        lines.append(f"### {row['run_id']} · 上行 {row['upper']} / 下行 {row['lower']}")
        counts = row["alert_counts"]
        lines.append(
            f"- 审计警告 {counts.get('WARNING', 0)} 条, 错误 {counts.get('ERROR', 0)} 条, "
            f"截图读回停顿 {counts.get('capture_stall', 0)} 次。分类可能重叠。"
        )
        for trip in row["transfers"]:
            npc = (
                "缺少唯一点击或已切换路线图"
                if trip["npc_s"] is None
                else f"NPC {trip['npc_s']} 秒, 加载 {trip['load_s']} 秒"
            )
            lines.append(
                f"- {trip['from']} → {trip['to']} 站共 {trip['transfer_s']} 秒, "
                f"{npc}, 停滞重搜 {trip['stalls']} 次。"
            )
        lines.append("")
    (directory / "itinerary.md").write_text("\n".join(lines) + "\n", encoding="utf8")
