"""Resolve a Chinese request to local team cards and ordered steps. No execution."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUMBERS = str.maketrans("一二三四五六七八九", "123456789")


def plan(goal):
    cards = [json.loads(f.read_text("utf8")) for f in sorted((ROOT / "teams").glob("*.json"))]
    text = re.sub(r"(?<=\d)\s+(?=\d+[站层])", "第", goal.translate(NUMBERS))
    text = re.sub(r"\s+", "", text)
    text = re.sub(r"十([1-9]?)(?=[站层])", lambda m: "1" + (m[1] or "0"), text)
    lanes = {"上行": "upper", "中行": "middle", "下行": "lower"}
    pattern = r"(上行|中行|下行)线?(?:预设(?:队伍)?|编队)(\d+)"
    presets = {}
    conflict = False
    for side, preset in re.findall(pattern, text):
        n = int(preset)
        key = lanes[side]
        conflict |= not 1 <= n <= 6 or presets.get(key, n) != n
        presets[key] = n
    conflict |= len(set(presets.values())) != len(presets)
    station = re.search(r"第?(\d+)[站层]", text)
    number = int(station[1]) if station else 12 if "终点站" in text else None
    three_lanes = any(word in text for word in ("终点站", "中行", "三路", "3队站")) or (
        "轨外" in text and "3队" in text and "第3队" not in text
    )
    sides = [value for key, value in lanes.items() if key in text or key[0] + "路" in text]
    grouped = bool(re.search(r"[上中下][、/和与及]?[上中下](?:[、/和与及]?[上中下])?[行路]", text))
    single = bool(re.search("单路|单独|只测|单测", text))
    terminal = number == 12 or three_lanes or (number is None and single and bool(sides))
    lane = None
    if (terminal and len(sides) == 1 and number in (None, 12)
            and "全站" not in text and not grouped):
        lane = sides[0]
    if lane:
        number = 12
    roster = re.sub(pattern, " ", text)
    if terminal:
        roster = re.sub(r"(?<![第\d])3队(?!伍)", " ", roster)
    ids = {int(x) for x in re.findall(r"(\d+)队(?!伍|\d)", roster)}
    for group in re.findall(r"(?:队伍?|预设|编队)(\d+(?:[、,\uFF0C和与及/]\d+)*)", roster):
        ids.update(map(int, re.findall(r"\d+", group)))
    # Historical cards need not cover every playable character.
    known = {c for card in cards for c in card["slots"]} | {"浔"}
    requested = re.sub(r"(?<![a-z])Hotori(?![a-z])", "浔", goal, flags=re.IGNORECASE)
    names = sorted(c for c in known if c in requested)
    tags = sorted(
        {tag for tag in ("黯星", "增攻", "护盾", "创生", "爆发", "双输出") if tag in goal}
    )
    matches = [
        c
        for c in cards
        if (not ids or c["id"] in ids)
        and set(names).issubset(c["slots"])
        and (ids or all(t in c["category"] for t in tags))
    ]
    missing = sorted(ids - {c["id"] for c in matches})
    steps = []
    routes = []
    baseline = re.search(
        r"(?:基线|基于|从|以)[:：]?v?(\d+\.\d+\.\d+)|v?(\d+\.\d+\.\d+)(?:为|作|当)基线", text, re.I
    )
    delegate = bool(re.search(r"(?:派|交给|让|用)codebuddy", text, re.I)) and not re.search(
        r"(?:别|不|不要|禁止)(?:实机)?(?:派|交给|让|用)codebuddy", text, re.I
    )
    scope = re.sub(r"(?:不要|别|不)(?:改宿主|推送|改轴|改代码|改配置)", "", text)
    if lane:
        scope = re.sub("(?:不要|别|不)重置", "", scope)
    if re.search("实跑|验轴|测轴|实机验证|跑1局|跑1遍", text):
        scope = scope.replace("暂停改轴", "")
    review_only = bool(re.search("仅复盘|只复盘|只分析|仅分析|仅查看|只看", text)) or (
        "复盘" in text and not re.search("再跑|复跑|重新验轴|改完|跑完|验轴后", text)
    )
    maintenance = bool(
        re.search("升级|改进|更新|维护|沉淀", text)
        and re.search("skills?|技能库|编排工具|ok-use-ok-mcp-orchestration", text, re.I)
    )
    interrupted = bool(re.search("回执丢|丢失回执|中断|更新后继续|重启后继续|没收到回执", text))
    resume = interrupted or bool(re.search("续查|刚才那局|上次那局|继续等待", text))
    passive = review_only or bool(
        re.search(
            "暂停|停止|不测|不跑|不动|不要|只写|只读|离线|别动|别跑|不实机|不进游戏|先别"
            "|不提交|禁止提交|不执行|不启动|别测|别提交|别派|别让|不派|不让|仅预检|只预检|不验轴|别验轴|禁止验轴|禁止实机|禁止运行",
            scope,
        )
    )
    skill_text = re.sub(r"[a-zA-Z]{2,}", "", text).upper()
    skill = next(
        (
            k
            for k, words in {
                "support": "援护",
                "q": "极轨|大招|Q",
                "e": "变轨|E",
                "a": "普攻|重击|A",
            }.items()
            if re.search(words, skill_text)
        ),
        None,
    )
    if (ids or re.search(r"队伍|编队|预设", text)) and not re.search(
        "查|机制|技能|倍率|普攻|重击|援护|大招", text
    ):
        skill = None
    level = re.search(r"(?:LV\.?|等级)(\d+)|(\d+)级", text.upper())
    if not ids and not names and not tags and not re.search("列表|全部|所有|分类|有哪些", goal):
        matches = []
    if passive:
        steps.append("禁止提交和游戏输入")
    if re.search("复盘|日志|历史|对比|上次|迭代|失败", text) or (
        "继续" in text and not maintenance
    ):
        routes.append("ok-nte-rotation-benchmark/scripts/workflow.py review")
        steps.append("按原运行 ID 复核终态和证据。跨阵容只并列展示")
    writing = bool(re.search("写|编轴|优化|迭代|改轴", text)) and not re.search(
        "暂停|只读|停止|不要写|别写|不写|不改轴|不要改轴|别改轴|不改代码|不要改代码|别改代码", text
    )
    if maintenance:
        steps.append("复核技能版本和失败证据, 用离线回放与测试沉淀经验, 保留自动轴")
    writing = writing and not review_only and not resume and not maintenance
    if resume:
        routes.insert(0, "ok-use-ok-mcp-orchestration/scripts/mcp_cli.py recover")
        steps.insert(0, "已知 ID 只查原记录, 回执丢失按提交前 ID 找候选, 未确认归属不重投")
    if not passive and (resume or ("继续" in text and not writing and not maintenance)):
        routes.append("ok-use-ok-mcp-orchestration/scripts/mcp_cli.py guide")
        steps.append("先找原任务 ID 并核对所属实例。原任务未确认前禁止提交")
    profile = bool(re.search("角色档案|角色页|采集|卡带|觉醒节点|被动技能|角色特性", text))
    if profile:
        if not passive and re.search("采集|实机|游戏内|当前|实装", text):
            routes.append("ok-nte-inspect-loadout/scripts/inspect_loadout.py --full --plan")
            steps.append("先确认角色、窗口与空闲状态, 在已授权范围内采集全页并复核")
        routes.append("ok-nte-inspect-loadout/scripts/character_profile.py")
        steps.append("按槽建档或检索本地档案, 逐项读图核对后再复用")
    if (skill or writing or re.search("倍率|机制|技能|配装", text)) and not (
        "离线" in text or review_only or resume or maintenance
    ):
        routes.append("ok-nte-rotation-authoring/scripts/skill_lookup.py")
        if not profile and not passive and re.search("我|实装|当前|游戏内|配装", text):
            routes.append("ok-nte-inspect-loadout/scripts/inspect_loadout.py")
        steps.append("写轴技能查公开分级数据。需要实装值时核对同角色同等级的异能描述与属性")
    if writing:
        steps.append("先读目标宿主 BaseChar.py 和 combat-planner.md, 再核对绑定实现与候选父版")
        routes.append("ok-nte-rotation-authoring/scripts/validate_package.py")
        steps.append("确认四槽与父版本, 只改一项, 静态验包和字节比对")
    if terminal:
        if review_only or resume or any(r.endswith(" review") for r in routes):
            routes = [r for r in routes if not r.endswith(" review")]
            routes.append("ok-nte-rotation-benchmark/scripts/workflow.py terminal")
        elif not maintenance and (presets or not passive):
            routes.append("ok-nte-rotation-benchmark/scripts/workflow.py terminal-plan")
        steps.append("分路复核三队成绩和本轮操作记录, 不向双半场入口提交终点站")
    if conflict:
        steps.append("核对各行线预设编号, 各为 1-6 且不能相同")
    delegated_live = (
        delegate and not profile and bool(re.search("实机(?:还是)?交给codebuddy", text, re.I))
    )
    live_check = not maintenance or bool(
        re.search("实跑|实机验证|实机验收|实机验轴|跑1局|跑1遍", text)
    )
    live_requested = (
        (delegated_live or re.search(
            "测轴|验轴|复跑"
            if profile
            else "实机验证|实机跑|实机测试|实跑|测轴|验轴|只测|单测|单独测|复跑"
            "|跑1局|跑1遍|实机验收",
            text,
        ))
        and not conflict
        and not passive
        and not resume
        and live_check
        and not missing
        and (len(matches) == 1 or (lane is not None and not ids and not matches))
        and not (number is not None and not 1 <= number <= 12)
    )
    if live_requested and lane and not maintenance:
        routes.append(f"ok-nte-rotation-benchmark/scripts/workflow.py lane --lane {lane}")
        steps.append("仅核对目标行现有四槽和绑定, 不自动套队。已有成绩默认保留, 重置需单独明确授权")
    if live_requested and not terminal:
        routes.extend(
            [
                "ok-nte-rotation-benchmark/scripts/workflow.py doctor live",
                "ok-use-ok-mcp-orchestration/scripts/mcp_cli.py guide",
                "ok-nte-rotation-benchmark/scripts/workflow.py submit",
            ]
        )
        steps.append("授权范围内先 guide 与现场核对, 再预检。已有 ID 只续查, 不重投")
        steps.append("核对每局退站、HUD、分支和声音打断。按阈值选版并还原临时设置")
    if delegate and any(r.endswith(" submit") for r in routes):
        steps.append("若获执行授权由 CodeBuddy 单独提交一次, 父 Agent 按 ID 只读复核")
    if missing or len(matches) > 1:
        steps.append("先核对编号和槽位冲突, 不自动选队")
    if number is not None and not 1 <= number <= 12:
        steps.append("站点超出 1-12, 核对站点")
    if not steps:
        steps.append("只读查询队伍卡与经验")
    return {
        "mode": "plan_only",
        "submitted": False,
        "intent": {
            "maintenance": maintenance,
            "write_rotation": writing,
            "baseline_version": (baseline[1] or baseline[2]) if baseline else None,
            "station": number,
            "mode": "lane" if lane and live_requested
            else "terminal" if terminal and (three_lanes or "上行" not in text or "全站" in text)
            else "full" if "全站" in text else "upper" if "上行" in text else None,
            "lane": lane,
            "presets": presets,
            "delegate": "CodeBuddy" if delegate else None,
            "execution": (
                "resume_only"
                if resume and not passive
                else "preflight_only"
                if live_requested
                else "no_submit"
            ),
        },
        "missing_ids": missing,
        "confirm_slots": conflict
        or bool(missing)
        or (live_check and not resume and (len(matches) != 1 or len(ids) > 1)),
        "routes": list(dict.fromkeys(routes)),
        "characters": names,
        "skill": skill,
        "level": int(level[1] or level[2]) if level else None,
        "steps": steps,
        "teams": matches,
    }


def brief(result):
    """Show the requested trial and latest finding without dumping every past run."""
    version = result["intent"]["baseline_version"]
    teams = []
    for team in result["teams"]:
        trials = team.get("trials", [])
        summary = {k: team[k] for k in ("id", "slots", "version", "route")}
        for key in ("workshop", "station_samples", "observations", "candidate_version"):
            if key in team:
                summary[key] = team[key]
        summary["latest_trial"] = trials[-1] if trials else None
        summary["retained_version"] = team.get("retained_version")
        if version:
            source = next((t for t in trials if t["version"] == version), None)
            if source is None and team["version"] == version:
                source = {"version": version, "hud": team["hud_seconds"]}
            if source is None and team.get("workshop", {}).get("version") == version:
                source = {**team["workshop"], "hud": []}
            summary["baseline_record"] = source
        teams.append(summary)
    return {**result, "teams": teams}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal", help="例如 只读复盘队伍5 或 查黯星队")
    parser.add_argument("--brief", action="store_true", help="仅保留指定基线及最新实验")
    args = parser.parse_args()
    result = plan(args.goal)
    print(json.dumps(brief(result) if args.brief else result, ensure_ascii=False, indent=2))
