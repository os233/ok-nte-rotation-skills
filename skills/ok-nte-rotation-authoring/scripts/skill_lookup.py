"""Read public skill data without executing page scripts. Never sends account data."""

import argparse
import json
import re
import sys
from html import unescape
from urllib.error import URLError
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
}
LABELS = {"a": "Basic Attack", "e": "Redirect Skill", "q": "Ultimate", "support": "Support Skill"}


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
        if len(node) == 4 and node[:2] == ["$", "div"] and str(node[2]).startswith("GA_"):
            yield node
        else:
            for part in node:
                yield from cards(part)
    elif isinstance(node, dict):
        for part in node.values():
            yield from cards(part)


def parse_page(page, key, level):
    chunks = re.findall(r'self\.__next_f\.push\((\[1,\s*".*?"\])\)', page, re.DOTALL)
    payload = "".join(json.loads(chunk)[1] for chunk in chunks)
    rows = {}
    decoder = json.JSONDecoder()
    for match in re.finditer(r'([a-f0-9]+):(?=\["\$")', payload):
        rows[match[1]] = decoder.raw_decode(payload, match.end())[0]
    suffix = {"a": "_Melee", "e": "_Skill", "q": "_UltraSkill", "support": "_QTE"}[key]
    for row in cards(rows):
        if not row[2].endswith(suffix):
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
        stats = []
        for node in nodes:
            if "valuesByLevel" not in node:
                continue
            values = {
                str(r["level"]): r["value"]
                for r in node["valuesByLevel"]
                if level is None or r["level"] == level
            }
            if values:
                stats.append({"effect": node["desc"], "levels": values})
        if name and stats:
            return {"name": name, "mechanics": list(dict.fromkeys(mechanics)), "stats": stats}
    raise ValueError("skill or level missing; verify in game")


def lookup(character, key, level=None, slug=None):
    alias = ALIASES.get(character, character.casefold())
    result = {
        "character": character,
        "skill": key,
        "level": level,
        "status": "unknown",
        "wiki": "https://wiki.biligame.com/yh/" + quote(character, safe=""),
        "source": BASE,
        "next": f"--tabs skills --skill {key}",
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
    try:
        index = fetch(BASE)
    except (URLError, OSError, ValueError) as exc:
        return {**result, "reason": type(exc).__name__}
    paths = sorted(set(re.findall(r'href="/en/characters/([a-z0-9-]+-\d+)"', index)))
    matches = [path for path in paths if path.rsplit("-", 1)[0] == alias]
    if slug:
        matches = [p for p in matches if p == slug]
    if len(matches) != 1:
        result["choices"] = matches
        result["reason"] = "ambiguous or missing character; verify name or use in-game panel"
        return result
    result["source"] += "/" + matches[0]
    try:
        data = parse_page(fetch(result["source"]), key, level)
    except (OSError, KeyError, ValueError, TypeError, IndexError, AttributeError, RecursionError):
        result["reason"] = "unrecognized page or missing skill level"
        return result
    return {**result, **data, "status": "public_unverified"}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("character", help="Chinese alias or English character name")
    parser.add_argument("skill", type=str.lower, choices=LABELS)
    parser.add_argument("--level", type=int)
    parser.add_argument("--slug", help="disambiguate using a returned choice")
    args = parser.parse_args()
    if args.level is not None and args.level <= 0:
        parser.error("positive level required")
    try:
        report = lookup(args.character, args.skill, args.level, args.slug)
    except (URLError, OSError, ValueError) as exc:
        report = {
            "status": "unknown",
            "reason": type(exc).__name__,
            "source": BASE,
            "next": f"--tabs skills --skill {args.skill}",
        }
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report["status"] == "public_unverified" else 2


if __name__ == "__main__":
    sys.exit(main())
