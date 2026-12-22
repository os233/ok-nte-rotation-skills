import io
import json
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import Mock, call, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import inspect_loadout as script


class InspectLoadout(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.out = Path(folder.name) / "shots"
        self.args = ["--out", str(self.out)]
        self.window = {
            "hwnd": 42,
            "title": "异环",
            "visible": True,
            "controllable": True,
            "minimized": False,
        }
        self.ok = Mock()
        self.ok.list_windows.return_value = {"windows": [self.window]}
        self.ok.screenshot.side_effect = self.screenshot
        client = Mock()
        client.connect.return_value = self.ok
        self.enterContext(
            patch.dict(
                sys.modules,
                {"ok_use": Mock(), "ok_use.client": client, "PIL": Mock(), "PIL.Image": Mock()},
            )
        )
        self.enterContext(patch.object(script.time, "sleep"))
        self.enterContext(patch("sys.stderr", new=io.StringIO()))
        self.stdout = self.enterContext(patch("sys.stdout", new=io.StringIO()))

    def test_awakening_glow_is_not_selection(self):
        class Patch:
            width = height = 56

            def __init__(self, red):
                self.red = red

            def load(self):
                return self

            def __getitem__(self, point):
                return self.red, 55, 104

        frame = Mock()
        frame.crop.side_effect = [Patch(185), Patch(240)] + [Patch(178)] * 4
        self.assertEqual(script.selected_effect(frame), 2)
        frame.crop.side_effect = [Patch(235)] * 6
        with self.assertRaises(RuntimeError):
            script.selected_effect(frame)

    def test_awakening_requires_dominant_ring(self):
        with patch.object(script, "pink_count", side_effect=[210, 500, 0, 0, 0, 0]):
            self.assertEqual(script.selected_effect(Mock()), 2)
        with patch.object(script, "pink_count", side_effect=[390, 500, 0, 0, 0, 0]):
            with self.assertRaises(RuntimeError):
                script.selected_effect(Mock())

    def test_arc_detail_requires_a_narrow_scrollbar(self):
        frame = Mock()
        gray = frame.convert.return_value
        for start, end, expected in [(325, 424, "top"), (376, 475, "bottom"), (325, 326, None)]:
            gray.getpixel.side_effect = lambda point, a=start, b=end: (
                168 if point[0] == 1006 and a <= point[1] <= b else 20
            )
            self.assertEqual(script.arc_position(frame), expected)
        gray.getpixel.side_effect = lambda point: 178
        self.assertIsNone(script.arc_position(frame))
        self.assertTrue(
            script.parse_args(self.args + ["--tabs", "info,arc", "--auto-scroll"]).arc_detail
        )

    def test_full_height_bar_does_not_stop_halfway(self):
        frame = Mock()
        frame.getpixel.side_effect = lambda point: 255 if 221 <= point[1] <= 435 else 0
        self.assertEqual(script.scroll_position(frame, 530), "middle")
        frame.getpixel.side_effect = lambda point: 255 if 315 <= point[1] <= 530 else 0
        self.assertEqual(script.scroll_position(frame, 530), "bottom")

    def test_empty_skill_icon_is_skipped(self):
        frame = Mock()
        frame.convert.return_value.crop.return_value.getextrema.side_effect = [
            (10, 96),
            (10, 255),
            (10, 57),
            (10, 245),
            (10, 245),
        ]
        self.assertEqual(script.inactive_icons(frame), ["trait_1", "city_2"])

    def test_scrollbar_positions(self):
        frame = Mock()
        for start, end, expected in [
            (170, 201, "top"),
            (190, 220, "middle"),
            (270, 303, "bottom"),
            (170, 303, "unknown"),
            (190, 191, "unknown"),
        ]:
            with self.subTest(expected=expected):
                frame.getpixel.side_effect = lambda point, lo=start, hi=end: (
                    255 if point[0] == 1073 and lo <= point[1] <= hi else 0
                )
                self.assertEqual(script.scroll_position(frame), expected)

    def screenshot(self, window, max_size, path=None):
        if path:
            Path(path).write_bytes(b"mock")
        return {"image_size": [max_size, round(max_size * 9 / 16)], "real_size": [1920, 1080]}

    def test_panels_stop_on_wrong_tab(self):
        from PIL import Image

        Image.open.return_value.__enter__ = Mock(return_value=Mock())
        Image.open.return_value.__exit__ = Mock(return_value=False)
        with patch.object(script, "check_tab", side_effect=RuntimeError("wrong tab")):
            self.assertEqual(script.main(self.args + ["--slots", "1", "--panels"]), 1)
        self.assertEqual(self.ok.click.call_count, 2)
        self.assertFalse((self.out / "manifest.json").exists())

    def test_transient_windows_manifest_lock(self):
        replace = Path.replace
        locked = PermissionError()
        locked.winerror = 5

        def temporary_lock(path, dest):
            if not dest.exists() and not getattr(temporary_lock, "retried", False):
                temporary_lock.retried = True
                raise locked
            return replace(path, dest)

        with (
            patch.object(Path, "replace", temporary_lock),
            patch.object(script, "skill_frame", return_value=(None, "top")),
        ):
            self.assertEqual(
                script.main(self.args + ["--slots", "1", "--tabs", "skills", "--skill", "e"]), 0
            )
        self.assertEqual(len(json.loads((self.out / "manifest.json").read_text())), 3)

    def test_skill_pages(self):
        args = self.args + ["--slots", "1", "--tabs", "skills", "--skill", "e", "--scrolls", "1"]
        with patch.object(script, "skill_frame", return_value=(None, "top")):
            self.assertEqual(script.main(args), 0)
        pages = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual(
            [row["tab"] for row in pages],
            [
                "skills",
                "skills_e_description_0",
                "skills_e_description_1",
                "skills_e_attributes_0",
                "skills_e_attributes_1",
            ],
        )
        self.assertEqual(self.ok.scroll.call_count, 2)
        self.assertTrue(all(c.kwargs["y"] < 480 for c in self.ok.click.call_args_list))
        self.ok.reset_mock()
        self.assertEqual(script.main(args), 1)
        self.ok.click.assert_not_called()

    def test_plan_does_not_touch_game_or_files(self):
        code = script.main(
            self.args
            + ["--plan", "--slots", "2", "--tabs", "skills", "--skill", "普攻,E", "--scrolls", "1"]
        )
        self.assertEqual(code, 0)
        self.assertEqual(json.loads(self.stdout.getvalue())["max_images"], 9)
        self.assertFalse(self.out.exists())
        self.assertFalse(self.ok.mock_calls)

    def test_multiple_skills_and_stale_view(self):
        with (
            patch.object(script, "skill_frame", return_value=(object(), "unknown")),
            patch.object(script, "same_view", return_value=True),
        ):
            code = script.main(
                self.args + ["--slots", "1", "--tabs", "skills", "--skill", "E,Q", "--auto-scroll"]
            )
        self.assertEqual(code, 0)
        pages = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual(len(pages), 13)
        self.assertEqual(sum(r.get("stop") == "unchanged" for r in pages), 4)
        self.assertEqual(pages[-1]["tab"], "skills_q_attributes_2")

    def test_reset_inherited_scroll_and_detect_bottom(self):
        pages = iter(["bottom", "middle", "top", "bottom", "top", "bottom"])

        def frame(path, key=None, section=None):
            return (object(), next(pages)) if section else None

        with patch.object(script, "skill_frame", side_effect=frame):
            code = script.main(
                self.args + ["--slots", "1", "--tabs", "skills", "--skill", "q", "--auto-scroll"]
            )
        self.assertEqual(code, 0)
        rows = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual([r["position"] for r in rows[1:]], ["top", "bottom"] * 2)
        self.assertEqual(sum(row.get("stop") == "bottom" for row in rows), 2)
        self.assertEqual(
            [c.kwargs["direction"] for c in self.ok.scroll.call_args_list],
            ["up", "up", "down", "down"],
        )

    def test_reject_wrong_tab_and_checkpoint(self):
        with patch.object(
            script, "skill_frame", side_effect=[None, None, RuntimeError("wrong tab")]
        ):
            code = script.main(self.args + ["--slots", "1", "--tabs", "skills", "--skill", "e,q"])
        self.assertEqual(code, 1)
        self.assertEqual(len(json.loads((self.out / "manifest.json").read_text())), 1)
        self.assertEqual(self.ok.click.call_count, 4)

    def test_read_only_audit(self):
        args = self.args + ["--slots", "1", "--tabs", "skills", "--skill", "e", "--scrolls", "1"]
        with patch.object(script, "skill_frame", return_value=(None, "top")):
            self.assertEqual(script.main(args), 0)
        self.ok.reset_mock()
        (self.out / "slot1_skills_e_attributes_0.png").unlink()
        with patch.object(script, "skill_frame", side_effect=[(None, "top"), (None, "bottom")]):
            report = script.audit(script.parse_args(args + ["--audit"]))
        self.assertEqual(report["needs_review"], 1)
        self.assertIsNone(report["sections"][0]["review"])
        self.assertEqual(report["sections"][1]["review"], "missing_or_misordered")
        self.assertFalse(self.ok.mock_calls)

    def test_invalid_skill_options(self):
        for extra in [
            ["--skill", "e,E"],
            ["--skill", "a,b"],
            ["--skill", "q", "--auto-scroll", "--scrolls", "2"],
            ["--auto-scroll"],
        ]:
            with self.assertRaises(SystemExit):
                script.parse_args(self.args + ["--tabs", "skills", *extra])
        self.assertFalse(self.ok.mock_calls)

    def test_invalid_arguments(self):
        for flag, value in [
            ("--slots", "0"),
            ("--slots", "1,5"),
            ("--tabs", "arc,bad"),
            ("--tabs", "drive,drive"),
            ("--delay", "0"),
            ("--delay", "-1"),
            ("--delay", "nan"),
            ("--delay", "inf"),
            ("--save-max-size", "0"),
        ]:
            with self.subTest(value=value), self.assertRaises(SystemExit) as error:
                script.main(self.args + [flag, value])
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.ok.mock_calls)

    def test_sequence_and_manifest(self):
        self.assertEqual(script.main(self.args + ["--slots", "1,2", "--tabs", "arc,drive"]), 0)
        opts = {"window": 42, "mode": "foreground", "keep_focus": True}
        frame = call.screenshot(window=42, max_size=1100)
        expected = [call.list_windows(), frame, call.key(keys="c", **opts)]
        records = json.loads((self.out / "manifest.json").read_text("utf8"))
        self.assertEqual(len(records), 4)
        for slot, y in [(1, 118), (2, 196)]:
            expected.extend([frame, call.click(x=1055, y=y, **opts)])
            for tab, ty in [("arc", 197), ("drive", 250)]:
                name = f"slot{slot}_{tab}.png"
                expected.extend(
                    [
                        frame,
                        call.click(x=55, y=ty, **opts),
                        call.screenshot(window=42, max_size=1600, path=str(self.out / name)),
                    ]
                )
                record = records.pop(0)
                self.assertIsNotNone(datetime.fromisoformat(record.pop("captured_at")).tzinfo)
                self.assertEqual(
                    record, {"file": name, "slot": slot, "tab": tab, "width": 1600, "height": 900}
                )
                self.assertTrue((self.out / name).is_file())
        expected.append(call.key(keys="esc", **opts))
        self.assertEqual(self.ok.mock_calls, expected)
        self.assertEqual(self.stdout.getvalue(), f"OK: captured 4 screenshots to {self.out}\n")

    def test_already_open_keep_open_and_hwnd(self):
        self.ok.list_windows.return_value["windows"].append(dict(self.window, hwnd=43))
        self.assertEqual(
            script.main(
                self.args
                + [
                    "--hwnd",
                    "43",
                    "--already-open",
                    "--keep-open",
                    "--tabs",
                    "info,awakening",
                    "--save-max-size",
                    "1100",
                ]
            ),
            0,
        )
        self.ok.key.assert_not_called()
        self.assertEqual(
            self.ok.click.call_args_list[-3:],
            [
                call(window=43, mode="foreground", keep_focus=True, x=x, y=y)
                for x, y in [(1055, 356), (55, 145), (55, 300)]
            ],
        )
        self.assertEqual(len(list(self.out.glob("*.png"))), 8)
        self.assertEqual(self.ok.screenshot.call_args.kwargs["max_size"], 1100)

    def test_keep_open_after_c(self):
        self.assertEqual(script.main(self.args + ["--keep-open"]), 0)
        self.ok.key.assert_called_once_with(keys="c", window=42, mode="foreground", keep_focus=True)

    def test_cleanup_on_failure(self):
        self.ok.click.side_effect = RuntimeError("input failed")
        self.assertEqual(script.main(self.args), 1)
        self.assertEqual(self.ok.key.call_args.kwargs["keys"], "esc")

    def test_unsafe_windows_and_frame_rejected_before_input(self):
        for change in [
            {"minimized": True},
            {"visible": False},
            {"controllable": False},
            {"cloaked": 2},
        ]:
            self.ok.list_windows.return_value = {"windows": [dict(self.window, **change)]}
            self.assertEqual(script.main(self.args), 1)
        self.ok.list_windows.return_value = {"windows": [self.window, dict(self.window, hwnd=43)]}
        self.assertEqual(script.main(self.args), 1)
        self.ok.list_windows.return_value = {"windows": [self.window]}
        self.ok.screenshot.side_effect = None
        self.ok.screenshot.return_value = {"image_size": [1100, 700]}
        self.assertEqual(script.main(self.args), 1)
        self.ok.key.assert_not_called()
        self.ok.click.assert_not_called()
