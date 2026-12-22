"""Capture the current NTE party's loadout panels using foreground input."""

import argparse
import json
import math
import sys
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
    parser.add_argument("--skill", choices=SKILLS, help="One active skill on the skills tab")
    parser.add_argument("--scrolls", type=int, choices=range(9), default=0)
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
    if args.skill and args.tabs != ["skills"]:
        parser.error("--skill requires --tabs skills")
    if args.scrolls and not args.skill:
        parser.error("--scrolls requires --skill")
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
    if not window["visible"] or window["minimized"] or window.get("cloaked") or not window["controllable"]:
        raise RuntimeError("Game window must be visible, restored and controllable")
    return window["hwnd"]


def capture(ok, args):
    hwnd = select_window(ok.list_windows()["windows"], args)
    options = dict(window=hwnd, mode="foreground", keep_focus=True)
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

    def save(slot, tab):
        filename = f"slot{slot}_{tab}.png"
        shot = ok.screenshot(window=hwnd, max_size=args.save_max_size, path=str(args.out / filename))
        width, height = shot["image_size"]
        records.append({
            "file": filename, "slot": int(slot), "tab": tab, "width": width, "height": height,
            "captured_at": datetime.now(UTC).isoformat(),
        })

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
                if args.skill:
                    click(*SKILLS[args.skill])
                    for section, x in (("description", 835), ("attributes", 988)):
                        click(x, 140)
                        for page in range(args.scrolls + 1):
                            if page:
                                prepare_input()
                                ok.scroll(x=962, y=245, direction="down", amount=5, **options)
                                time.sleep(args.delay)
                            save(slot, f"skills_{args.skill}_{section}_{page}")
                    click(1050, 35)
        (args.out / "manifest.json").write_text(json.dumps(records, indent=2) + "\n", encoding="utf8")
    finally:
        if not args.keep_open:
            ok.key(keys="esc", **options)
    return len(records)


def main(argv=None):
    args = parse_args(argv)
    try:
        from ok_use.client import connect

        count = capture(connect(), args)
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(f"OK: captured {count} screenshots to {args.out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
