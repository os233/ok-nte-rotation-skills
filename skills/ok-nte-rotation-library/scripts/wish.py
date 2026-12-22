"""Resolve a Chinese request to local team cards and ordered steps. No execution."""

import argparse
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NUMBERS = str.maketrans("一二三四五六七八九", "123456789")


def plan(goal):
    cards = [json.loads(f.read_text("utf8")) for f in sorted((ROOT / "teams").glob("*.json"))]
    text = re.sub(r"\s+", "", goal).translate(NUMBERS)
    ids = {int(x) for x in re.findall(r"(?:队伍|预设|编队)(\d+)", text)}
    ids.update(int(x) for x in re.findall(r"(\d+)队(?!伍)", text))
    for group in re.findall(r"(?:队伍|预设|编队)(\d+(?:[、,和与及/]\d+)+)", text):
        ids.update(map(int, re.findall(r"\d+", group)))
    names = sorted({c for card in cards for c in card["slots"] if c in goal})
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
    passive = bool(
        re.search(
            "暂停|停止|不测|不跑|不动|不要|只写|只读|离线|别动|别跑|不实机|不进游戏|先别", text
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
    if re.search(r"队伍|编队|预设", text) and not re.search(
        "查|机制|技能|倍率|普攻|重击|援护|大招", text
    ):
        skill = None
    level = re.search(r"(?:LV\.?|等级)(\d+)|(\d+)级", text.upper())
    if not ids and not names and not tags and not re.search("列表|全部|所有|分类|有哪些", goal):
        matches = []
    if passive:
        steps.append("禁止提交和游戏输入")
    if re.search("复盘|日志|历史|对比|上次|继续|迭代", text):
        routes.append("ok-nte-rotation-benchmark/scripts/workflow.py review")
        steps.append("按原运行 ID 复核终态和证据。跨阵容只并列展示")
    writing = bool(re.search("写|编轴|优化|迭代|改轴", text)) and not re.search(
        "暂停|只读|停止|不要写|别写|不写", text
    )
    if not passive and re.search("继续|续查|上次那局", text):
        routes.append("ok-use-ok-mcp-orchestration/scripts/mcp_cli.py guide")
        steps.append("先找原任务 ID 并核对所属实例。原任务未确认前禁止提交")
    profile = bool(re.search("角色档案|角色页|采集|卡带|觉醒节点|被动技能|角色特性", text))
    if profile:
        if not passive and re.search("采集|实机|游戏内|当前|实装", text):
            routes.append("ok-nte-inspect-loadout/scripts/inspect_loadout.py --full --plan")
            steps.append("先确认角色、窗口与空闲状态, 在已授权范围内采集全页并复核")
        routes.append("ok-nte-inspect-loadout/scripts/character_profile.py")
        steps.append("按槽建档或检索本地档案, 逐项读图核对后再复用")
    if (skill or writing or re.search("倍率|机制|技能|配装", text)) and "离线" not in text:
        routes.append("ok-nte-rotation-authoring/scripts/skill_lookup.py")
        if not profile and not passive and re.search("我|实装|当前|游戏内|配装", text):
            routes.append("ok-nte-inspect-loadout/scripts/inspect_loadout.py")
        steps.append("写轴技能查公开分级数据。需要实装值时核对同角色同等级的异能描述与属性")
    if writing:
        routes.append("ok-nte-rotation-authoring/scripts/validate_package.py")
        steps.append("确认四槽与父版本, 只改一项, 静态验包和字节比对")
    if (
        re.search("测轴|验轴|迭代|复跑" if profile else "实机|测轴|验轴|迭代|复跑", text)
        and not passive
        and not re.search("续查|刚才那局|上次那局", text)
    ):
        routes.extend(
            [
                "ok-use-ok-mcp-orchestration/scripts/mcp_cli.py guide",
                "ok-nte-rotation-benchmark/scripts/workflow.py submit",
            ]
        )
        steps.append("授权范围内先 guide 与现场核对, 再预检。已有 ID 只续查, 不重投")
        steps.append("核对每局退站、HUD、分支和声音打断。按阈值选版并还原临时设置")
    if not steps:
        steps.append("只读查询队伍卡与经验")
    return {
        "mode": "plan_only",
        "submitted": False,
        "missing_ids": missing,
        "confirm_slots": bool(missing) or len(matches) != 1 or len(ids) > 1,
        "routes": list(dict.fromkeys(routes)),
        "characters": names,
        "skill": skill,
        "level": int(level[1] or level[2]) if level else None,
        "steps": steps,
        "teams": matches,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("goal", help="例如 只读复盘队伍5 或 查黯星队")
    print(json.dumps(plan(parser.parse_args().goal), ensure_ascii=False, indent=2))
