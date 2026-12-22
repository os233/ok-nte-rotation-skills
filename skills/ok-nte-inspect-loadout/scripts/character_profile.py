"""Build a local, evidence-linked character profile from an inspect_loadout run."""

import argparse
import hashlib
import json
import re
import sys
import tempfile
from pathlib import Path

ACTIVE = ("a", "e", "q", "support")
BASE = ("info", "arc", "drive", "awakening", "skills")
DETAILS = {
    "attributes": 1,
    "bonus": 1,
    "trait": 1,
    "city": 2,
    "passive": 2,
    "node": 6,
    "effect": 6,
    "cartridge": 1,
    "modules": 8,
}
TAG = re.compile(
    r"(?:skills_(a|e|q|support)_(description|attributes)_\d+|(arc|attributes|bonus|trait|city|passive|node|effect|cartridge|modules)_(\d+)(?:_\d+)?)"
)


def read_pages(folder, slot):
    rows = json.loads((folder / "manifest.json").read_text("utf8"))
    if not isinstance(rows, list) or not all(isinstance(r, dict) for r in rows):
        raise ValueError("invalid manifest")
    seen = set()
    for row in rows:
        if row.get("slot") != slot:
            continue
        tag = row["tab"]
        name = f"slot{slot}_{tag}.png"
        path = folder / name
        if (tag not in BASE and not TAG.fullmatch(tag)) or row["file"] != name or name in seen:
            raise ValueError("invalid or duplicate evidence")
        if path.resolve().parent != folder.resolve() or not path.is_file():
            raise ValueError(f"missing or unsafe evidence {name}")
        seen.add(name)
        yield row, path
    if not seen:
        raise ValueError("no evidence for slot")


def cached_reader(folder):
    folder.mkdir(parents=True, exist_ok=True)
    reader = None

    def read(path, active):
        nonlocal reader
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        version = "v2" if active else "v1"
        cache = folder / f"{version}-{path.stem}-{digest}.json"
        if cache.is_file():
            lines = json.loads(cache.read_text("utf8"))
            if not isinstance(lines, list) or not all(
                isinstance(item, dict)
                and isinstance(item.get("text"), str)
                and isinstance(item.get("x"), int)
                and isinstance(item.get("y"), int)
                for item in lines
            ):
                raise ValueError("Invalid OCR cache entry")
            return lines
        if reader is None:
            reader = local_reader()
        lines = reader(path, active)
        with tempfile.NamedTemporaryFile(
            mode="w", encoding="utf8", dir=folder, delete=False
        ) as stream:
            json.dump(lines, stream, ensure_ascii=False)
        Path(stream.name).replace(cache)
        return lines

    return read


def local_reader():
    import cv2
    import numpy as np
    from onnxocr.onnx_paddleocr import ONNXPaddleOcr

    engine = ONNXPaddleOcr(use_openvino=True, use_npu=False)

    def read(path, active):
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None or abs(img.shape[1] / img.shape[0] - 16 / 9) > 0.01:
            raise ValueError(f"invalid frame {path.name}")
        group = path.stem.split("_")[1]
        if active:
            footer = cv2.resize(img, (1100, 619))[551:588, 780:1050]
            b, g, r = cv2.split(footer)
            full = np.count_nonzero((r < 80) & (g > 130) & (b > 130)) > 220
            x, y, w, h = 755, 55, 1089, 535 if full else 310
        elif group in {"city", "trait", "passive", "node", "effect"}:
            x, y, w, h = 756, 57, 1090, 593 if group in {"trait", "city", "passive"} else 543
        elif group in {"cartridge", "modules"}:
            x, y, w, h = 755, 77, 1080, 549
        elif group in {"arc", "info", "drive"}:
            x, y, w, h = 698, 57, 1016, 534
        else:
            x, y, w, h = 125, 57, 1030, 558
        sx, sy = img.shape[1] / 1100, img.shape[0] / 619
        roi = img[round(y * sy) : round(h * sy), round(x * sx) : round(w * sx)]
        detected = engine.ocr(roi, cls=False)
        lines = []
        for box, (text, score) in (detected[0] or []) if detected else []:
            if re.search(r"(?i)uid|\d{9,}", text):
                continue
            lines.append(
                {
                    "x": round(box[0][0] / sx + x),
                    "y": round(box[0][1] / sy + y),
                    "text": text,
                    "confidence": round(float(score), 3),
                }
            )
        return lines

    return read


def summarize(lines):
    pairs = []
    for line in lines:
        text = line["text"]
        if re.search(r"\d", text):
            labels = [p for p in lines if abs(p["y"] - line["y"]) <= 6 and p["x"] < line["x"]]
            label = max(labels, key=lambda p: p["x"])["text"] if labels else None
            if not label:
                above = [
                    p
                    for p in lines
                    if 9 <= line["y"] - p["y"] <= 29 and abs(line["x"] - p["x"]) < 22
                ]
                if above:
                    label = max(above, key=lambda p: p["y"])["text"]
            pairs.append({"label": label, "value": text})
    return pairs


def attributes(pages, tag):
    stats = {}
    labels = ("生命值", "攻击力", "防御力", "暴击率", "暴击伤害", "通用伤害增强")
    for pair in pages.get(tag, {}).get("numeric_candidates", []):
        label = pair["label"] or ""
        for field in labels:
            if label.endswith(field) and re.fullmatch(r"[+]?\d+(?:\.\d+)?%?", pair["value"]):
                stats.setdefault(field, []).append(pair["value"])
    return stats


def build(folder, slot, character, read):
    pages = {}
    groups = {key: [] for key in BASE}
    groups.update({f"{k}_{n}": [] for k, size in DETAILS.items() for n in range(1, size + 1)})
    skills = {
        key: {"description": [], "attributes": [], "names": [], "levels": []} for key in ACTIVE
    }
    review = []
    inactive = []
    for row, path in read_pages(folder, slot):
        tag = row["tab"]
        if tag == "skills":
            inactive = row.get("inactive_icons", [])
            review.extend(inactive)
        match = TAG.fullmatch(tag)
        active = match and match[1]
        lines = read(path, bool(active))
        if tag.startswith(("cartridge_", "modules_")) and not any(
            character + "装备中" in line["text"].replace(" ", "") for line in lines
        ):
            review.append(tag)
        if tag.startswith("arc_"):
            lines = [line for line in lines if 316 <= line["y"] <= 485]
            if row.get("stop") in ("unconfirmed", "limit"):
                review.append(tag)
        if tag.startswith("node_"):
            lines = [line for line in lines if line["y"] < 105]
            if not any(tag.split("_")[1] + "级觉醒" in line["text"] for line in lines):
                review.append(tag)
        if tag.startswith(("bonus_", "attributes_")):
            top = 75 if tag.startswith("attributes_") else 108
            lines = [line for line in lines if top <= line["y"] <= 528]
            if row.get("stop") == "limit":
                review.append(tag)
        if tag.startswith("effect_"):
            lines = [line for line in lines if 780 <= line["x"] and 287 <= line["y"] < 421]
            if row.get("stop") == "limit":
                review.append(tag)
        if not lines or any(line.get("confidence", 1) < 0.85 for line in lines):
            review.append(tag)
        pages[tag] = {
            "file": path.name,
            "captured_at": row.get("captured_at"),
            "lines": lines,
            "numeric_candidates": summarize(lines),
            "stop": row.get("stop"),
            "position": row.get("position"),
        }
        if active:
            skill = skills[active]
            section = match[2]
            skill[section].append(tag)
            for line in lines:
                text = line["text"]
                if line["y"] < 92 and text not in skill["names"]:
                    skill["names"].append(text)
                level = re.fullmatch(r"(?i)lv[. ]*(\d{1,2})", text)
                if (
                    level
                    and line["x"] < 910
                    and 92 <= line["y"] < 125
                    and int(level[1]) not in skill["levels"]
                ):
                    skill["levels"].append(int(level[1]))
        else:
            group = f"{match[3]}_{match[4]}" if match else tag
            groups.setdefault("arc" if tag.startswith("arc_") else group, []).append(tag)
    missing = [key for key, tags in groups.items() if not tags]
    for key, skill in skills.items():
        for section in ("description", "attributes"):
            tags = skill[section]
            if not tags:
                missing.append(f"{key}.{section}")
            elif (
                pages[tags[0]]["position"] != "top"
                or pages[tags[-1]]["stop"] != "bottom"
                or tags != [f"skills_{key}_{section}_{i}" for i in range(len(tags))]
            ):
                review.append(f"{key}.{section}")
        levels = skill["levels"]
        skill["level"] = levels[0] if len(levels) == 1 else None
        if not skill["level"] or len(skill["names"]) != 1:
            review.append(key)
        skill["mechanics"] = [
            line["text"]
            for tag in skill["description"]
            for line in pages[tag]["lines"]
            if line["y"] >= 155
        ]
        skill["stats"] = []
        for tag in skill["attributes"]:
            for pair in summarize([line for line in pages[tag]["lines"] if line["y"] >= 155]):
                if pair not in skill["stats"]:
                    skill["stats"].append(pair)
    details = {}
    info_names = [
        line["text"]
        for line in pages.get("info", {}).get("lines", [])
        if 715 <= line["x"] < 900 and 88 <= line["y"] <= 141
    ]
    if character not in info_names:
        review.append("character")
    for key, tags in groups.items():
        if tags:
            if key.startswith(("bonus_", "attributes_", "effect_")) and (
                tags != [f"{key}_{j}" for j in range(len(tags))]
                or pages[tags[-1]]["stop"] != "unchanged"
            ):
                review.append(key)
            details[key] = {
                "evidence": tags,
                "text": [line["text"] for tag in tags for line in pages[tag]["lines"]],
                "values": [pair for tag in tags for pair in pages[tag]["numeric_candidates"]],
            }
            if key.startswith(("city_", "passive_", "trait_", "node_", "effect_")):
                header = pages[tags[0]]["lines"]
                if key.startswith("effect_"):
                    header = [line for line in header if line["y"] < 320]
                else:
                    header = [line for line in header if line["y"] < 99 and line["x"] < 980]
                details[key]["title_candidates"] = [line["text"] for line in header]
                details[key]["state_candidates"] = [
                    t
                    for t in details[key]["text"]
                    if t in {"未激活", "已激活", "已解锁", "未解锁", "技能已达最大等级"}
                ]
    for key, page in pages.items():
        if key.startswith(("cartridge_", "modules_")):
            card = [r for r in page["lines"] if r["text"] not in {"主属性", "副属性"}]
            main_end, sub_start, sub_end = (
                (170, 193, 306) if key == "cartridge_1" else (195, 220, 335)
            )
            details[key].update(
                name=[r["text"] for r in card if r["y"] < 111],
                main=[r["text"] for r in card if 129 <= r["y"] < main_end],
                sub=[
                    r["text"] for r in card if sub_start <= r["y"] < sub_end and len(r["text"]) > 1
                ],
                equipped=[r["text"] for r in card if r["y"] >= 510],
            )
            if not all(details[key][field] for field in ("name", "main", "sub", "equipped")):
                review.append(key)
    return {
        "schema": 1,
        "character": character,
        "identity_candidates": info_names,
        "slot": slot,
        "status": "unverified",
        "attributes": attributes(pages, "info"),
        "drive_bonus": attributes(pages, "drive"),
        "details": details,
        "missing": missing,
        "inactive_icons": inactive,
        "review": list(dict.fromkeys(review)),
        "groups": groups,
        "skills": skills,
        "pages": pages,
        "verified": {},
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    create = sub.add_parser("build")
    create.add_argument("folder", type=Path)
    create.add_argument("--slot", type=int, choices=range(1, 5), required=True)
    create.add_argument("--character", required=True)
    create.add_argument("--ocr", action="store_true")
    create.add_argument("--cache", type=Path, help="Private directory for resumable local OCR")
    create.add_argument("--out", type=Path, required=True)
    find = sub.add_parser("find")
    find.add_argument("folder", type=Path)
    find.add_argument("query")
    find.add_argument("--section")
    verify = sub.add_parser("verify")
    verify.add_argument("profile", type=Path)
    verify.add_argument("readings", type=Path)
    verify.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    if args.action == "find":
        matches = []
        for path in sorted(args.folder.glob("*.json")):
            data = json.loads(path.read_text("utf8"))
            if not isinstance(data, dict) or data.get("schema") != 1 or "pages" not in data:
                continue
            for tag, page in data["pages"].items():
                if args.section and tag != args.section and not tag.startswith(args.section + "_"):
                    continue
                checked = {
                    k: r["value"] for k, r in data["verified"].items() if tag in r["evidence"]
                }
                text = " ".join(line["text"] for line in page["lines"])
                fields = [data["character"], tag, text, json.dumps(checked, ensure_ascii=False)]
                if any(args.query.casefold() in s.casefold() for s in fields):
                    matches.append(
                        {
                            "profile": path.name,
                            "character": data["character"],
                            "tag": tag,
                            "file": page["file"],
                            "unverified": text,
                            "verified": checked,
                        }
                    )
        print(json.dumps(matches, ensure_ascii=False, indent=2))
        return 0 if matches else 3
    if args.out.exists():
        raise ValueError("use a new profile filename")
    if args.action == "build":
        if args.cache and not args.ocr:
            parser.error("--cache requires --ocr")
        if args.ocr:
            read = cached_reader(args.cache) if args.cache else local_reader()
        else:

            def read(path, active):
                return []

        data = build(args.folder, args.slot, args.character, read)
    else:
        data = json.loads(args.profile.read_text("utf8"))
        if (
            not isinstance(data, dict)
            or data.get("schema") != 1
            or not isinstance(data.get("verified"), dict)
        ):
            raise ValueError("expected a v1 character profile")
        values = json.loads(args.readings.read_text("utf8"))
        if not isinstance(values, dict) or not values:
            raise ValueError("expected field readings")
        for field, item in values.items():
            if (
                not isinstance(item, dict)
                or not isinstance(item.get("evidence"), list)
                or not item["evidence"]
                or not set(item["evidence"]) <= data["pages"].keys()
                or item.get("value") in (None, "")
            ):
                raise ValueError(f"missing value or evidence for {field}")
            skill = re.fullmatch(r"skills\.(a|e|q|support)\.(.+)", field)
            if skill:
                if not any(key.startswith(f"skills_{skill[1]}_") for key in item["evidence"]):
                    raise ValueError("skill field requires matching evidence")
                if skill[2] == "level" and (type(item["value"]) is not int or item["value"] < 1):
                    raise ValueError("skill level must be a positive integer")
            data["verified"][field] = {"value": item["value"], "evidence": item["evidence"]}
        data["status"] = "partially_verified"
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(data, stream, ensure_ascii=False, indent=2)
    print(json.dumps({k: data[k] for k in ("status", "missing", "review")}))
    return 3 if data["missing"] or data["review"] else 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except (ImportError, OSError, ValueError, KeyError, TypeError) as error:
        sys.exit(f"ERROR: {error}")
