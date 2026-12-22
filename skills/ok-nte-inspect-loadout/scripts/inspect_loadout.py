"""Capture the current NTE party's loadout panels using foreground input."""

import argparse
import json
import math
import sys
import tempfile
import time
from datetime import UTC, datetime
from pathlib import Path

SLOTS = {"1": 118, "2": 196, "3": 276, "4": 356}
TABS = {"info": 145, "arc": 197, "drive": 250, "awakening": 300, "skills": 353}
SKILLS = {"a": (560, 275), "e": (664, 275), "q": (767, 275), "support": (570, 454)}


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--window", default="异环")
    parser.add_argument("--hwnd", type=int)
    parser.add_argument("--slots", default="1,2,3,4")
    parser.add_argument("--tabs", default="arc,drive")
    parser.add_argument("--skill", help="a,e,q,support or all")
    paging = parser.add_mutually_exclusive_group()
    paging.add_argument("--scrolls", type=int, choices=range(9), default=0)
    paging.add_argument("--auto-scroll", action="store_true", help="Stop after two repeated views")
    parser.add_argument("--page-limit", type=int, choices=range(3, 25), default=14, metavar="N")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Show limits without connecting")
    mode.add_argument("--audit", action="store_true", help="Read skill screenshots, no input")
    parser.add_argument("--delay", type=float, default=0.6)
    parser.add_argument("--save-max-size", type=int, default=1600)
    parser.add_argument("--keep-open", action="store_true")
    parser.add_argument("--already-open", action="store_true")
    args = parser.parse_args(argv)
    for name, choices in (("slots", SLOTS), ("tabs", TABS)):
        items = [item.strip() for item in getattr(args, name).split(",")]
        if len(set(items)) != len(items) or not set(items).issubset(choices):
            parser.error(f"--{name} requires unique values from {','.join(choices)}")
        setattr(args, name, items)
    if args.audit and args.skill is None:
        parser.error("--audit requires --tabs skills --skill")
    if args.skill is not None:
        names = {
            "普攻": "a",
            "普通攻击": "a",
            "变轨": "e",
            "变轨技能": "e",
            "大招": "q",
            "极轨": "q",
            "极轨终结": "q",
            "援护": "support",
            "援护技": "support",
        }
        keys = [k.strip().lower() for k in args.skill.replace("\uff0c", ",").split(",")]
        args.skill = (
            list(SKILLS) if keys in (["all"], ["全部"]) else [names.get(k, k) for k in keys]
        )
        if len(set(args.skill)) != len(args.skill) or not set(args.skill) <= SKILLS.keys():
            parser.error("choose unique a,e,q,support or all")
        if args.save_max_size < 1100:
            parser.error("skill detail requires --save-max-size >= 1100")
    if args.skill and args.tabs != ["skills"]:
        parser.error("--skill requires --tabs skills")
    if (args.scrolls or args.auto_scroll) and not args.skill:
        parser.error("scrolling requires --skill")
    if not math.isfinite(args.delay) or args.delay <= 0:
        parser.error("--delay must be finite and positive")
    if args.save_max_size <= 0:
        parser.error("--save-max-size must be positive")
    if args.hwnd is not None and args.hwnd <= 0:
        parser.error("--hwnd must be positive")
    if not args.window.strip():
        parser.error("--window cannot be blank")
    return args


def select_window(windows, args):
    if args.hwnd is not None:
        matches = [w for w in windows if w["hwnd"] == args.hwnd]
    else:
        matches = [w for w in windows if args.window in w["title"]]
    if len(matches) != 1:
        raise RuntimeError("Expected one matching game window, check --window or specify --hwnd")
    window = matches[0]
    if (
        not window["visible"]
        or window["minimized"]
        or window.get("cloaked")
        or not window["controllable"]
    ):
        raise RuntimeError("Game window must be visible, restored and controllable")
    return window["hwnd"]


def page_count(args):
    return args.page_limit if args.auto_scroll else 1 + args.scrolls


def scroll_position(frame):
    thumb = [y for y in range(170, 304) if frame.getpixel((1073, y)) > 155]
    if len(thumb) < 8 or thumb[-1] - thumb[0] + 1 != len(thumb):
        return "unknown"
    if thumb[0] <= 172:
        return "top" if thumb[-1] < 301 else "unknown"
    return "bottom" if thumb[-1] >= 301 else "middle"


def skill_frame(path, key=None, section=None):
    """Check the selected tab and return the text viewport and scroll position."""
    from PIL import Image, ImageStat

    with Image.open(path) as image:
        if abs(image.width / image.height - 16 / 9) > 0.01:
            raise RuntimeError("Unexpected skill frame dimensions")
        frame = image.convert("RGB").resize((1100, 619))

    def light(box):
        return ImageStat.Stat(frame.crop(box).convert("L")).mean[0]

    if key is None:
        if not (
            light((493, 244, 513, 291)) > 145
            and light((800, 245, 820, 292)) > 120
            and light((859, 244, 915, 292)) < 105
        ):
            raise RuntimeError("Skill overview not confirmed")
        return None
    x, y = SKILLS[key]
    x -= 143
    pixels = frame.crop((x - 40, y - 40, x + 40, y + 40)).resize((40, 40))
    pink = sum(
        1
        for r, g, b in (pixels.getpixel((u, v)) for u in range(40) for v in range(40))
        if r > 150 and g < 112 and b > 63 and r - g > 93
    )
    if pink < 86:
        raise RuntimeError(f"Skill {key} selection not confirmed")
    left = light((779, 133, 803, 146))
    right = light((934, 132, 959, 146))
    if section is not None:
        selected, other = (left, right) if section == "description" else (right, left)
        if selected < 150 or other > 85:
            raise RuntimeError(f"Skill {key} {section} not confirmed")
    gray = frame.convert("L")
    return gray.crop((765, 161, 1060, 308)), scroll_position(gray)


def same_view(previous, current):
    from PIL import ImageChops

    return sum(ImageChops.difference(previous, current).histogram()[50:]) < 30


def capture(ok, args):
    hwnd = select_window(ok.list_windows()["windows"], args)
    options = {"window": hwnd, "mode": "foreground", "keep_focus": True}
    args.out.mkdir(parents=True, exist_ok=True)
    records = []

    def prepare_input():
        frame = ok.screenshot(window=hwnd, max_size=1100)
        if frame["image_size"] != [1100, 619] or frame["real_size"] != [1920, 1080]:
            raise RuntimeError("Expected a 1920x1080 client and 1100x619 input frame")

    def click(x, y):
        prepare_input()
        ok.click(x=x, y=y, **options)
        time.sleep(args.delay)

    def checkpoint():
        dest = args.out / "manifest.json"
        tmp = args.out / "manifest.partial" if args.skill else dest
        tmp.write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")
        if args.skill:
            tmp.replace(dest)

    def scroll(direction, amount):
        prepare_input()
        ok.scroll(x=962, y=245, direction=direction, amount=amount, **options)
        time.sleep(args.delay)

    def save(slot, tab, key=None, section=None, first=False):
        filename = f"slot{slot}_{tab}.png"
        view = None
        position = None
        for attempt in range(13):
            path = args.out / filename
            shot = ok.screenshot(window=hwnd, max_size=args.save_max_size, path=str(path))
            width, height = shot["image_size"]
            if not args.skill:
                break
            checked = skill_frame(path, key, section)
            if key is None:
                break
            view, position = checked
            if not first or position in ("top", "unknown"):
                break
            if attempt == 12:
                raise RuntimeError("Could not return to first page")
            scroll("up", 10)
        records.append(
            {
                "file": filename,
                "slot": int(slot),
                "tab": tab,
                "width": width,
                "height": height,
                "captured_at": datetime.now(UTC).isoformat(),
            }
        )

        if position:
            records[-1]["position"] = position
        if args.skill:
            checkpoint()
        return view

    def verify(key=None):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "check.png"
            ok.screenshot(window=hwnd, max_size=1100, path=str(path))
            skill_frame(path, key)

    def detail(slot, key):
        click(*SKILLS[key])
        verify(key)
        for section, x in (("description", 835), ("attributes", 988)):
            click(x, 140)
            previous = None
            repeats = 0
            for page in range(page_count(args)):
                if page:
                    scroll("down", 5)
                view = save(slot, f"skills_{key}_{section}_{page}", key, section, first=page == 0)
                if args.auto_scroll and records[-1]["position"] == "bottom":
                    records[-1]["stop"] = "bottom"
                    break
                if args.auto_scroll and previous is not None:
                    repeats = repeats + 1 if same_view(previous, view) else 0
                previous = view
                if repeats >= 2:
                    records[-1]["stop"] = "unchanged"
                    break
            else:
                records[-1]["stop"] = "limit" if args.auto_scroll else "fixed"
            checkpoint()
        click(1050, 35)
        verify()

    if args.skill and any(args.out.iterdir()):
        raise RuntimeError("Use an empty directory for skill evidence")
    if not args.already_open:
        prepare_input()
        ok.key(keys="c", **options)
    try:
        if not args.already_open:
            time.sleep(args.delay)
        for slot in args.slots:
            click(1055, SLOTS[slot])
            for tab in args.tabs:
                click(55, TABS[tab])
                save(slot, tab)
                for key in args.skill or ():
                    detail(slot, key)
        checkpoint()
    finally:
        if not args.keep_open:
            ok.key(keys="esc", **options)
    return len(records)


def audit(args):
    records = json.loads((args.out / "manifest.json").read_text("utf8"))
    if not isinstance(records, list) or not all(isinstance(row, dict) for row in records):
        raise ValueError("Invalid manifest")
    results = []
    for slot in args.slots:
        for key in args.skill:
            for section in ("description", "attributes"):
                prefix = f"skills_{key}_{section}_"
                matches = [
                    row
                    for row in records
                    if row.get("slot") == int(slot) and str(row.get("tab")).startswith(prefix)
                ]
                views = []
                issue = None
                for page, row in enumerate(matches):
                    tag = f"{prefix}{page}"
                    filename = f"slot{slot}_{tag}.png"
                    path = args.out / filename
                    if (
                        row.get("tab") != tag
                        or row.get("file") != filename
                        or path.resolve().parent != args.out.resolve()
                        or not path.is_file()
                    ):
                        issue = "missing_or_misordered"
                        break
                    try:
                        _, position = skill_frame(path, key, section)
                    except (OSError, RuntimeError, ValueError):
                        issue = "invalid_frame"
                        break
                    views.append(position)
                if not views:
                    issue = issue or "missing"
                elif views[0] != "top":
                    issue = issue or "start_unconfirmed"
                elif views[-1] != "bottom":
                    issue = issue or "end_unconfirmed"
                results.append(
                    {
                        "slot": int(slot),
                        "skill": key,
                        "section": section,
                        "checked": len(views),
                        "review": issue,
                        "stop": matches[-1].get("stop") if matches else None,
                    }
                )
    return {
        "input_sent": False,
        "sections": results,
        "needs_review": sum(bool(item["review"]) for item in results),
    }


def main(argv=None):
    args = parse_args(argv)
    if args.plan:
        limit = len(args.slots) * (len(args.tabs) + 2 * len(args.skill or []) * page_count(args))
        print(
            json.dumps(
                {
                    "slots": args.slots,
                    "tabs": args.tabs,
                    "skills": args.skill,
                    "max_images": limit,
                    "input_sent": False,
                }
            )
        )
        return 0
    try:
        if args.audit:
            report = audit(args)
            print(json.dumps(report, indent=2))
            return 3 if report["needs_review"] else 0
        if args.skill:
            import PIL.Image  # noqa: F401
        from ok_use.client import connect

        count = capture(connect(), args)
    except (ImportError, OSError, RuntimeError, KeyError, ValueError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: captured {count} screenshots to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
