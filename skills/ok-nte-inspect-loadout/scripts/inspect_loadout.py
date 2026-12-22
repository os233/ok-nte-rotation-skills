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


PANELS = {
    "info": {"attributes_1": (865, 442)},
    "drive": {"bonus_1": (857, 274)},
    "skills": {
        "trait_1": (451, 220),
        "city_1": (322, 316),
        "city_2": (394, 322),
        "passive_1": (643, 442),
        "passive_2": (700, 440),
    },
    "awakening": {
        "node_1": (418, 136),
        "node_2": (326, 165),
        "node_3": (261, 241),
        "node_4": (238, 333),
        "node_5": (275, 421),
        "node_6": (347, 489),
    },
}


EFFECTS = [(x, y) for y in (180, 238) for x in (846, 933, 1020)]


def check_gear_tab(frame, modules=False):
    from PIL import ImageStat

    gray = frame.convert("L")
    left = ImageStat.Stat(gray.crop((60, 126, 95, 137))).mean[0]
    right = ImageStat.Stat(gray.crop((205, 125, 224, 134))).mean[0]
    selected, other = (right, left) if modules else (left, right)
    if selected < 120 or other > 90:
        raise RuntimeError("Equipment browser tab not confirmed")


MODULE_CELLS = [(x, y) for y in (183, 263) for x in (54, 126, 198, 270)]


def owned_module(frame, reference, x, y):
    from PIL import ImageChops, ImageStat

    for dx in range(25, 29):
        for dy in range(-21, -18):
            badge = frame.crop((x + dx - 7, y + dy - 7, x + dx + 7, y + dy + 7))
            if sum(ImageStat.Stat(ImageChops.difference(badge, reference)).mean) < 90:
                return True
    return False


def module_selected(frame, x, y):
    return pink_count(frame.crop((x - 34, y - 33, x + 34, y + 33))) >= 140


def check_node(frame, x, y):
    pixels = frame.load()
    x -= 171
    selected = sum(
        1
        for i in range(x - 27, x + 27)
        for j in range(y - 27, y + 27)
        for r, g, b in (pixels[i, j],)
        if r > 180 and g > 170 and b < 115
    )
    if selected < 120:
        raise RuntimeError("Awakening node highlight not confirmed")


def selected_effect(frame):
    scores = [
        pink_count(frame.crop((x - 28, y - 28, x + 28, y + 28)), min_red=220) for x, y in EFFECTS
    ]
    first, second = sorted(scores, reverse=True)[:2]
    if first < 180 or second > first * 0.55:
        raise RuntimeError(f"Unconfirmed awakening effect: {scores}")
    return scores.index(max(scores)) + 1


def parse_args(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--window", default="异环")
    parser.add_argument("--hwnd", type=int)
    parser.add_argument("--slots", default="1,2,3,4")
    parser.add_argument("--tabs")
    parser.add_argument(
        "--full", action="store_true", help="Overview, details and all active skills"
    )
    parser.add_argument("--panels", action="store_true", help="Overview and extended panels only")
    parser.add_argument("--skill", help="a,e,q,support or all")
    paging = parser.add_mutually_exclusive_group()
    paging.add_argument("--scrolls", type=int, choices=range(9), default=0)
    paging.add_argument("--auto-scroll", action="store_true", help="Stop after two repeated views")
    parser.add_argument("--page-limit", type=int, choices=range(3, 25), metavar="N")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--plan", action="store_true", help="Show limits without connecting")
    mode.add_argument("--audit", action="store_true", help="Read skill screenshots, no input")
    parser.add_argument("--delay", type=float, default=0.6)
    parser.add_argument("--save-max-size", type=int, default=1600)
    parser.add_argument("--keep-open", action="store_true")
    parser.add_argument("--already-open", action="store_true")
    args = parser.parse_args(argv)
    if args.page_limit is None:
        args.page_limit = 24 if args.full else 14
    if args.full or args.panels:
        if (args.full and args.panels) or args.tabs or args.skill or args.scrolls or args.audit:
            parser.error("use --full or --panels alone, audit active skills separately")
        args.tabs = "info,arc,skills,awakening,drive"
        if args.save_max_size < 1100:
            parser.error("panel capture requires --save-max-size >= 1100")
        if args.full:
            args.skill = "all"
            args.auto_scroll = True
    if args.tabs is None:
        args.tabs = "arc,drive"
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
    if args.skill and not args.full and args.tabs != ["skills"]:
        parser.error("--skill requires --tabs skills")
    args.arc_detail = args.auto_scroll and args.tabs in (["arc"], ["info", "arc"])
    if (args.scrolls or args.auto_scroll) and not (args.skill or args.arc_detail):
        parser.error("scrolling requires --skill or --tabs arc --auto-scroll")
    if args.arc_detail and args.save_max_size < 1100:
        parser.error("arc detail requires --save-max-size >= 1100")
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


def max_level(frame):
    rgb = frame.load()
    return (
        sum(
            1
            for x in range(780, 1050)
            for y in range(551, 588)
            for r, g, b in (rgb[x, y],)
            if r < 80 and g > 130 and b > 130
        )
        > 220
    )


def inactive_icons(frame):
    gray = frame.convert("L")
    return [
        key
        for key, (x, y) in PANELS["skills"].items()
        if gray.crop((x - 16, y - 14, x + 16, y + 14)).getextrema()[1] < 120
    ]


def arc_position(frame):
    gray = frame.convert("L")
    thumb = [
        y
        for y in range(325, 478)
        if gray.getpixel((1006, y)) > 135
        and gray.getpixel((1002, y)) < 100
        and gray.getpixel((1009, y)) < 100
    ]
    if len(thumb) < 12 or thumb[-1] - thumb[0] + 1 > len(thumb) + 2:
        return None
    if thumb[0] <= 327:
        return "top"
    return "bottom" if thumb[-1] >= 473 else "middle"


def scroll_position(frame, bottom=303):
    thumb = [y for y in range(170, bottom + 1) if frame.getpixel((1073, y)) > 155]
    if len(thumb) < 8 or thumb[-1] - thumb[0] + 1 != len(thumb):
        return "unknown"
    if thumb[0] <= 172:
        return "top" if thumb[-1] < bottom - 2 else "unknown"
    return "bottom" if thumb[-1] >= bottom - 2 else "middle"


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
    pink = pink_count(pixels)
    if pink < 86:
        raise RuntimeError(f"Skill {key} selection not confirmed")
    left = light((779, 133, 803, 146))
    right = light((934, 132, 959, 146))
    if section is not None:
        selected, other = (left, right) if section == "description" else (right, left)
        if selected < 150 or other > 85:
            raise RuntimeError(f"Skill {key} {section} not confirmed")
    gray = frame.convert("L")
    bottom = 530 if max_level(frame) else 303
    return gray.crop((765, 161, 1060, bottom + 5)), scroll_position(gray, bottom)


def same_view(previous, current):
    from PIL import ImageChops

    return sum(ImageChops.difference(previous, current).histogram()[50:]) < 30


def panel_unchanged(previous, current, effect):
    if effect:
        return same_view(previous, current)
    from PIL import ImageChops

    return sum(ImageChops.difference(previous, current).histogram()[50:]) < 900


def pink_count(image, min_red=150):
    rgb = image.load()
    return sum(
        1
        for x in range(image.width)
        for y in range(image.height)
        for r, g, b in (rgb[x, y],)
        if r > min_red and g < 112 and b > 63 and r - g > 93
    )


def check_tab(frame, tab):
    def count(y):
        return pink_count(frame.crop((8, y - 25, 95, y + 25)))

    scores = {k: count(y) for k, y in TABS.items()}
    if scores[tab] < 24 or scores[tab] != max(scores.values()):
        raise RuntimeError(f"Page not confirmed: {tab}")


def capture(ok, args):
    hwnd = select_window(ok.list_windows()["windows"], args)
    options = {"window": hwnd, "mode": "foreground", "keep_focus": True}
    args.out.mkdir(parents=True, exist_ok=True)
    records = []
    extended = args.full or args.panels or args.arc_detail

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
        tmp = args.out / "manifest.partial" if args.skill or extended else dest
        tmp.write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")
        if tmp != dest:
            for attempt in range(6):
                try:
                    tmp.replace(dest)
                    break
                except PermissionError as exc:
                    if getattr(exc, "winerror", None) not in (5, 32) or attempt == 5:
                        raise
                    time.sleep(0.1)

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
            if extended and key is None:
                if tab in TABS:
                    from PIL import Image

                    with Image.open(path) as image:
                        check_tab(image.convert("RGB").resize((1100, 619)), tab)
                    if tab == "skills":
                        skill_frame(path)
                break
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

    def current():
        from PIL import Image

        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "frame.png"
            shot = ok.screenshot(window=hwnd, max_size=1100, path=str(path))
            if shot["image_size"] != [1100, 619] or shot["real_size"] != [1920, 1080]:
                raise RuntimeError("Window changed during capture")
            with Image.open(path) as im:
                return im.convert("RGB")

    def confirmed_effect(slot, expected=None):
        for attempt in range(4):
            frame = current()
            try:
                active = selected_effect(frame)
                if expected is not None and expected != active:
                    raise RuntimeError(f"Expected effect {expected}, got {active}")
                return frame, active
            except RuntimeError:
                if attempt == 3:
                    frame.save(args.out / f"review_effect_{slot}_{expected or 0}.png")
                    raise
                time.sleep(0.25)

    def paged_panel(slot, name, effect=None):
        previous = None
        for page in range(args.page_limit):
            prepare_input()
            ok.scroll(
                x=952 if effect else 795,
                y=363,
                direction="down" if page else "up",
                amount=4 if page else 20,
                **options,
            )
            time.sleep(args.delay)
            frame = confirmed_effect(slot, effect)[0] if effect else current()
            box = (790, 320, 1072, 414) if effect else (210, 90, 430, 530)
            view = frame.convert("L").crop(box)
            if previous is not None and panel_unchanged(previous, view, effect):
                records[-1]["stop"] = "unchanged"
                break
            save(slot, f"{name}_{page}")
            checkpoint()
            previous = view
        else:
            records[-1]["stop"] = "limit"
        checkpoint()

    def effect_pages(slot):
        for n, (x, y) in enumerate(EFFECTS, 1):
            if confirmed_effect(slot)[1] != n:
                click(x, y)
                confirmed_effect(slot, n)
            paged_panel(slot, f"effect_{n}", n)

    def equipment(slot):
        from PIL import ImageStat

        frame = current()
        check_tab(frame, "drive")
        gray = frame.convert("L")
        if ImageStat.Stat(gray.crop((865, 562, 911, 577))).mean[0] < 165:
            raise RuntimeError("Equipment browser button not confirmed")
        click(930, 568)
        card = current()
        check_gear_tab(card)
        reference = card.crop((73, 156, 87, 170))
        if module_selected(card, 54, 183) and max(ImageStat.Stat(reference).stddev) > 25:
            save(slot, "cartridge_1")
            checkpoint()
            click(226, 132)
            for n, (x, y) in enumerate(MODULE_CELLS, 1):
                frame = current()
                check_gear_tab(frame, True)
                if not owned_module(frame, reference, x, y):
                    continue
                if not module_selected(frame, x, y):
                    click(x, y)
                    frame = current()
                    check_gear_tab(frame, True)
                if not module_selected(frame, x, y) or not owned_module(frame, reference, x, y):
                    raise RuntimeError("Drive module selection changed")
                save(slot, f"modules_{n}")
                checkpoint()
        prepare_input()
        ok.key(keys="esc", **options)
        time.sleep(args.delay)
        check_tab(current(), "drive")

    def arc_pages(slot):
        position = arc_position(current())
        if not position:
            return
        if position != "top":
            raise RuntimeError("Arc effect first page not confirmed")
        for page in range(1, args.page_limit):
            prepare_input()
            ok.scroll(x=895, y=391, direction="down", amount=3, **options)
            time.sleep(args.delay)
            frame = current()
            check_tab(frame, "arc")
            position = arc_position(frame)
            save(slot, f"arc_{page}")
            records[-1]["position"] = position
            checkpoint()
            if position in ("bottom", None):
                records[-1]["stop"] = position or "unconfirmed"
                break
        else:
            records[-1]["stop"] = "limit"
        checkpoint()

    def panels(slot, tab):
        from PIL import ImageChops, ImageStat

        for name, (x, y) in PANELS.get(tab, {}).items():
            before = current()
            check_tab(before, tab)
            if tab == "skills" and name in inactive_icons(before):
                overview = next(row for row in reversed(records) if row["tab"] == "skills")
                overview.setdefault("inactive_icons", []).append(name)
                checkpoint()
                continue
            click(x, y)
            after = current()
            delta = ImageChops.difference(before, after).convert("L")
            if ImageStat.Stat(delta.crop((720, 62, 1000, 486))).mean[0] < 10:
                raise RuntimeError(f"No panel change for {name}")
            if tab == "awakening":
                check_node(after, x, y)
            if tab == "skills":
                region = after.crop((x - 181, y - 39, x - 105, y + 39))
                if pink_count(region) < 90:
                    raise RuntimeError(f"Unconfirmed passive or trait: {name}")
            if name in ("attributes_1", "bonus_1"):
                paged_panel(slot, name)
            else:
                save(slot, name)
                checkpoint()
            if name == "node_1":
                effect_pages(slot)
            click(1050, 35)
            check_tab(current(), tab)

    if (extended or args.skill) and any(args.out.iterdir()):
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
                if extended:
                    checkpoint()
                if tab == "skills":
                    for key in args.skill or ():
                        detail(slot, key)
                if extended:
                    if tab == "arc":
                        arc_pages(slot)
                    if not args.arc_detail:
                        panels(slot, tab)
                    if tab == "drive":
                        equipment(slot)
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
        if args.full or args.panels or args.arc_detail:
            limit += len(args.slots) * (args.page_limit - 1)
        if args.full or args.panels:
            limit += len(args.slots) * (
                sum(len(items) for items in PANELS.values())
                + len(EFFECTS) * args.page_limit
                + 2 * args.page_limit
                + len(MODULE_CELLS)
                - 1
            )
        print(
            json.dumps(
                {
                    "panels": list(PANELS) if args.full or args.panels else [],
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
        if args.skill or args.panels or args.arc_detail:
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
