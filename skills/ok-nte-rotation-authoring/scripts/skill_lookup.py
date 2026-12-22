"""Read public skill data without executing page scripts. Never sends account data."""

import argparse
import json
import re
import sys
from html import unescape
from http.client import HTTPException
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

BASE = "https://nte.hq1.pro/en/characters"
ALIASES = {
    "妮夏": "nitsa",
    "达芙蒂尔": "daffodill",
    "伊洛伊": "iroi",
    "黑羽": "blackbird",
    "早雾": "sakiri",
    "残虹": "zankou",
    "零": "zero",
    "九原": "jiuyuan",
    "娜娜莉": "nanally",
    "白藏": "baicang",
    "哈妮娅": "haniel",
    "阿德勒": "adler",
    "真红": "shinku",
    "安魂曲": "lacrimosa",
    "薄荷": "mint",
    "小吱": "chiz",
    "翳": "skia",
    "法帝娅": "fadia",
    "浔": "hotori",
}
LABELS = {"a": "Basic Attack", "e": "Redirect Skill", "q": "Ultimate", "support": "Support Skill"}


SKILL_ALIASES = {
    "普攻": "a",
    "普通攻击": "a",
    "变轨": "e",
    "变轨技能": "e",
    "大招": "q",
    "极轨": "q",
    "极轨终结": "q",
    "援护": "support",
    "援护技": "support",
    "被动": "passive",
    "全部": "all",
}
SUFFIX = {"a": "_Melee", "e": "_Skill", "q": "_UltraSkill", "support": "_QTE"}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch(url):
    with build_opener(NoRedirect()).open(url, timeout=12) as response:
        raw = response.read(4_194_305)
    if len(raw) > 4_194_304:
        raise ValueError("page too large")
    return raw.decode("utf-8")


def objects(node):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from objects(value)
    elif isinstance(node, list):
        for item in node:
            yield from objects(item)


def cards(node):
    if isinstance(node, list):
        if (
            len(node) == 4
            and node[:2] == ["$", "div"]
            and str(node[2]).startswith(("GA_", "passive-"))
        ):
            yield node
        else:
            for part in node:
                yield from cards(part)
    elif isinstance(node, dict):
        for part in node.values():
            yield from cards(part)


def decode_page(page):
    chunks = re.findall(r'self\.__next_f\.push\((\[1,\s*".*?"\])\)', page, re.DOTALL)
    payload = "".join(json.loads(chunk)[1] for chunk in chunks)
    rows = {}
    decoder = json.JSONDecoder()
    for match in re.finditer(r'([a-f0-9]+):(?=\["\$")', payload):
        rows[match[1]] = decoder.raw_decode(payload, match.end())[0]
    return rows, payload


def extract(decoded, key, level):
    rows, payload = decoded
    passives = []
    for row in cards(rows):
        if key == "passive":
            if not re.fullmatch(r"passive-\d+", row[2]):
                continue
        elif not row[2].endswith(SUFFIX[key]):
            continue
        nodes = list(objects(row))
        refs = re.findall(r'"\$L([0-9a-f]+)"', json.dumps(row))
        for ref in refs:
            target = rows.get(ref)
            if target and target[2] is None:
                nodes.extend(objects(target))
        name = next(
            (node["alt"][:-5] for node in nodes if node.get("alt", "").endswith(" icon")), None
        )
        mechanics = []
        for node in nodes:
            text = node.get("text")
            if "elementKey" not in node or not isinstance(text, str):
                continue
            if re.fullmatch(r"\$[a-f0-9]+", text):
                start = re.search(rf"(?:^|\n){text[1:]}:T([a-f0-9]+),", payload)
                if not start:
                    continue
                text = payload[start.end() :].encode()[: int(start[1], 16)].decode()
            mechanics.append(unescape(re.sub("<[^>]+>", "", text)))
        if key == "passive":
            title = next(
                (
                    node["children"]
                    for node in nodes
                    if isinstance(node.get("children"), str)
                    and "font-semibold" in node.get("className", "")
                ),
                None,
            )
            if title and mechanics:
                passives.append({"name": title, "mechanics": list(dict.fromkeys(mechanics))})
            continue
        stats = []
        missing = []
        for node in nodes:
            if "valuesByLevel" not in node:
                continue
            values = {
                str(r["level"]): r["value"]
                for r in node["valuesByLevel"]
                if level is None or r["level"] == level
            }
            if not values:
                missing.append(node["desc"])
            else:
                stats.append({"effect": node["desc"], "levels": values})
        if name and stats:
            return {
                "name": name,
                "mechanics": list(dict.fromkeys(mechanics)),
                "stats": stats,
                "missing_effects": missing,
            }
    if passives:
        return {"passives": passives}
    raise ValueError("skill or level missing; verify in game")


def parse_page(page, key, level):
    return extract(decode_page(page), key, level)


def reference(character, alias, key, level):
    result = {
        "character": character,
        "skill": key,
        "level": level,
        "status": "unknown",
        "wiki": "https://wiki.biligame.com/yh/" + quote(character, safe=""),
        "source": BASE,
        "next": "--tabs skills" if key == "passive" else f"--tabs skills --skill {key}",
    }
    if alias == "nitsa":
        result["alternate"] = "https://everness.info/en/espers/1078"
    if alias == "nitsa" and key == "e" and level in (None, 8):
        result["game_reference"] = {
            "level": 8,
            "scope": "in_game_sample_partial",
            "name": "诱发恐惧",
            "effect": "命中获得逸散思绪, 超共感消耗全部思绪并切换形态",
            "ratios": ["102.7%", "86.2%", "106.8%", "217.8%"],
            "gain": 30,
            "cooldown_seconds": 16,
            "cycle": 10,
            "enhanced": {"超共感": "83.8% × 2", "心灵": "145.7%"},
        }
    return result


def index_paths():
    page = fetch(BASE)
    return sorted(set(re.findall(r'href="/en/characters/([a-z0-9-]+-\d+)"', page)))


def failure(exc):
    if isinstance(exc, HTTPError):
        return f"HTTP {exc.code}"
    if isinstance(exc, (HTTPException, OSError)):
        return type(exc).__name__
    return "unrecognized page or missing skill level"


def lookup_many(character, levels, slug=None):
    character = character.strip()
    alias = ALIASES.get(character, character.casefold())
    reports = {key: reference(character, alias, key, lvl) for key, lvl in levels.items()}
    try:
        paths = index_paths()
        matches = [p for p in paths if p.rsplit("-", 1)[0] == alias]
        if (slug is None and len(matches) != 1) or (slug is not None and slug not in matches):
            for report in reports.values():
                report.update(choices=matches, reason="confirm character or form")
            return reports
        url = BASE + "/" + (slug or matches[0])
        for report in reports.values():
            report["source"] = url
        decoded = decode_page(fetch(url))
    except (OSError, HTTPException, ValueError, IndexError, TypeError, RecursionError) as exc:
        for report in reports.values():
            report["reason"] = failure(exc)
        return reports
    for key, report in reports.items():
        try:
            data = extract(decoded, key, levels[key])
        except (KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError) as exc:
            report["reason"] = failure(exc)
            continue
        incomplete = data.get("missing_effects") or (key != "passive" and not data["mechanics"])
        report.update(data, status="public_unverified", partial=bool(incomplete))
    return reports


def lookup(character, key, level=None, slug=None):
    return lookup_many(character, {key: level}, slug)[key]


def selection(raw, level=None, mapping=None):
    def canonical(text):
        item = text.strip().lower()
        return SKILL_ALIASES.get(item, item)

    keys = [canonical(k) for k in raw.replace("\uff0c", ",").split(",")]
    if keys == ["all"]:
        keys = [*LABELS, "passive"]
    if len(set(keys)) != len(keys) or not set(keys) <= {*LABELS, "passive"}:
        raise ValueError("choose unique a,e,q,support,passive or all")
    if level is not None and (level < 1 or keys == ["passive"]):
        raise ValueError("use a positive level for active skills")
    levels = {k: None if k == "passive" else level for k in keys}
    if mapping is not None:
        overrides = {}
        for pair in mapping.replace("\uff0c", ",").split(","):
            name, _, number = pair.partition("=")
            key = canonical(name)
            if key in overrides or key not in levels or key == "passive":
                raise ValueError("level overrides must match unique selected active skills")
            if not number.strip().isdecimal() or int(number) < 1:
                raise ValueError("invalid level")
            overrides[key] = int(number)
        levels.update(overrides)
    return levels


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("character", nargs="?", help="Chinese alias or English character name")
    parser.add_argument("skill", nargs="?", default="all", help="a,e,q,support,passive or all")
    parser.add_argument("--level", type=int)
    parser.add_argument("--levels", help="per-skill overrides, e.g. a=6,e=8,q=9,support=5")
    parser.add_argument("--slug", help="disambiguate using a returned choice")
    parser.add_argument("--list", action="store_true", help="list public character identifiers")
    args = parser.parse_args(argv)
    if args.list:
        try:
            paths = index_paths()
        except (OSError, HTTPException, ValueError) as exc:
            print(json.dumps({"source": BASE, "status": "unknown", "reason": failure(exc)}))
            return 2
        print(json.dumps({"source": BASE, "choices": paths}))
        return 0 if paths else 2
    if not args.character or not args.character.strip():
        parser.error("provide a character or --list")
    try:
        levels = selection(args.skill, args.level, args.levels)
    except ValueError as exc:
        parser.error(str(exc))
    results = lookup_many(args.character, levels, args.slug)
    valid = sum(row["status"] == "public_unverified" for row in results.values())
    partial = [key for key, row in results.items() if row.get("partial")]
    if len(results) == 1:
        output = next(iter(results.values()))
    else:
        output = {
            "character": args.character,
            "results": results,
            "found": valid,
            "partial": partial,
            "missing": [key for key, row in results.items() if row["status"] == "unknown"],
        }
    print(json.dumps(output, ensure_ascii=False, indent=2))
    if not valid:
        return 2
    return 3 if valid != len(results) or partial else 0


if __name__ == "__main__":
    sys.exit(main())
