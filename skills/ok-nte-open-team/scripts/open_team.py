"""Open the NTE team screen and select a preset team by number.

Runs on ok-use's Python (has ok_use + PIL). Only uses visible UI and normal
foreground input. The game window must be controllable and in the same session.
Start from the main world; if the team screen is already open, it selects directly.

Usage:
    python open_team.py --team 2
    python open_team.py --team 3 --enable
    python open_team.py --team 4 --max-wait 30
"""

import argparse
import math
import sys
import tempfile
import time
import traceback
from pathlib import Path

FRAME = 1100

# Coordinates in the 1100x619 screenshot frame (1920x1080 client scaled 0.5729).
HOME_TEAM_BUTTON = (960, 465)
TEAM_SLOT_X = 75
TEAM_SLOT_Y = {1: 165, 2: 214, 3: 264, 4: 314, 5: 365, 6: 415}
QUICK_FORM_BUTTON_REGION = (45, 555, 230, 585)
ENABLE_BUTTON = (346, 576)
ENABLE_BUTTON_REGION = (263, 555, 435, 597)
TEAM_UI_BRIGHT_RATIO = 50.0
ENABLE_READY_BRIGHT_RATIO = 40.0
ENABLE_DONE_BRIGHT_RATIO = 20.0


def log(message):
    print(message, flush=True)


class ScreenError(RuntimeError):
    pass


def select_target_window(windows, query, hwnd=None):
    if hwnd is not None:
        matches = [w for w in windows if w["hwnd"] == hwnd]
    else:
        matches = [w for w in windows if w.get("process") == "HTGame.exe"
                   or (query and query in w.get("title", ""))]
    if len(matches) != 1:
        raise ScreenError("Check the game window or specify a unique --hwnd")
    return matches[0]["hwnd"]


def classify_enable_state(ratio):
    if ratio < ENABLE_DONE_BRIGHT_RATIO:
        return "enabled"
    if ratio >= ENABLE_READY_BRIGHT_RATIO:
        return "ready"
    return "unknown"


def bright_ratio(img, region):
    crop = img.crop(region)
    pixels = list((getattr(crop, "get_flattened_data", None) or crop.getdata)())
    return 100 * sum(min(rgb[:3]) > 180 for rgb in pixels) / len(pixels) if pixels else 0.0


def is_team_ui(img):
    return bright_ratio(img, QUICK_FORM_BUTTON_REGION) >= TEAM_UI_BRIGHT_RATIO


class TeamScreen:
    def __init__(self, ok, hwnd, image, path, deadline):
        self.ok, self.image, self.path = ok, image, path
        self.hwnd, self.deadline = hwnd, deadline
        self.options = dict(window=hwnd, mode="foreground", keep_focus=True)

    def remaining(self):
        left = self.deadline - time.monotonic()
        if left <= 0:
            raise ScreenError("Timed out, check screen before retrying")
        return left

    def wait(self, seconds):
        time.sleep(min(seconds, self.remaining()))
        self.remaining()

    def capture(self):
        self.remaining()
        self.ok.screenshot(window=self.hwnd, max_size=FRAME, path=self.path)
        with self.image.open(self.path) as frame:
            img = frame.convert("RGB")
        self.remaining()
        return img

    def click(self, point):
        self.remaining()
        self.ok.click(x=point[0], y=point[1], **self.options)
        self.wait(1.2)

    def open(self):
        img = self.capture()
        if not is_team_ui(img):
            for key in ("j", "esc", "esc"):
                self.remaining()
                self.ok.key(keys=key, **self.options)
                self.wait(1.2)
            self.capture()
            self.click(HOME_TEAM_BUTTON)
            while not is_team_ui(self.capture()):
                self.wait(0.6)

    def select(self, team, enable):
        self.click((TEAM_SLOT_X, TEAM_SLOT_Y[team]))
        clicked = False
        while True:
            img = self.capture()
            if not is_team_ui(img):
                raise ScreenError("Team screen lost, check the game")
            if not enable:
                return
            state = classify_enable_state(bright_ratio(img, ENABLE_BUTTON_REGION))
            if state == "unknown":
                raise ScreenError("Unclear button, verify manually")
            if state == "enabled":
                return
            if clicked:
                self.wait(0.6)
            else:
                self.click(ENABLE_BUTTON)
                clicked = True


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--team", type=int, choices=[1, 2, 3, 4, 5, 6], default=None)
    parser.add_argument("--enable", action="store_true")
    parser.add_argument("--window", default="异环")
    parser.add_argument("--hwnd", type=int)
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--max-wait", type=float, default=30.0)
    args = parser.parse_args(argv)
    if args.enable and args.team is None:
        parser.error("--enable requires --team")
    if not math.isfinite(args.max_wait) or args.max_wait <= 0:
        parser.error("--max-wait must be finite and positive")

    deadline = time.monotonic() + args.max_wait
    try:
        from ok_use.client import connect
        from PIL import Image

        ok = connect()
        hwnd = select_target_window(ok.list_windows()["windows"], args.window, args.hwnd)
        if args.debug:
            log(f"HWND={hwnd}")
        with tempfile.TemporaryDirectory() as folder:
            screen = TeamScreen(ok, hwnd, Image, str(Path(folder) / "frame.png"), deadline)
            screen.open()
            if args.team is None:
                log("OK: team screen open")
            else:
                screen.select(args.team, args.enable)
                log(f"OK: team screen open, requested team {args.team} (confirm highlight via screenshot)")
                if args.enable:
                    log("OK: enabled button state confirmed")
        return 0
    except Exception as exc:
        if isinstance(exc, ImportError):
            message = "Use Python with ok-use and Pillow installed"
        elif isinstance(exc, ScreenError):
            message = str(exc)
        else:
            message = "Check ok-use connection and game screen, use --debug for details"
        log(f"ERROR: {message}")
        if args.debug:
            traceback.print_exc()
        return 1


if __name__ == "__main__":
    sys.exit(main())
