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
        self.window = dict(hwnd=42, title="异环", visible=True, controllable=True, minimized=False)
        self.ok = Mock()
        self.ok.list_windows.return_value = {"windows": [self.window]}
        self.ok.screenshot.side_effect = self.screenshot
        client = Mock()
        client.connect.return_value = self.ok
        self.enterContext(patch.dict(sys.modules, {"ok_use": Mock(), "ok_use.client": client}))
        self.enterContext(patch.object(script.time, "sleep"))
        self.enterContext(patch("sys.stderr", new=io.StringIO()))
        self.stdout = self.enterContext(patch("sys.stdout", new=io.StringIO()))

    def screenshot(self, window, max_size, path=None):
        if path:
            Path(path).write_bytes(b"mock")
        return {"image_size": [max_size, round(max_size * 9 / 16)], "real_size": [1920, 1080]}

    def test_skill_pages(self):
        args = self.args + ["--slots", "1", "--tabs", "skills", "--skill", "e", "--scrolls", "1"]
        self.assertEqual(script.main(args), 0)
        pages = json.loads((self.out / "manifest.json").read_text())
        self.assertEqual([row["tab"] for row in pages], [
            "skills", "skills_e_description_0", "skills_e_description_1",
            "skills_e_attributes_0", "skills_e_attributes_1",
        ])
        self.assertEqual(self.ok.scroll.call_count, 2)
        self.assertTrue(all(c.kwargs["y"] < 480 for c in self.ok.click.call_args_list))
        self.ok.reset_mock()
        self.assertEqual(script.main(args), 1)
        self.ok.click.assert_not_called()

    def test_invalid_arguments(self):
        for flag, value in [("--slots", "0"), ("--slots", "1,5"), ("--tabs", "arc,bad"),
                            ("--tabs", "drive,drive"), ("--delay", "0"), ("--delay", "-1"),
                            ("--delay", "nan"), ("--delay", "inf"), ("--save-max-size", "0")]:
            with self.subTest(value=value), self.assertRaises(SystemExit) as error:
                script.main(self.args + [flag, value])
            self.assertEqual(error.exception.code, 2)
        self.assertFalse(self.ok.mock_calls)

    def test_sequence_and_manifest(self):
        self.assertEqual(script.main(self.args + ["--slots", "1,2", "--tabs", "arc,drive"]), 0)
        opts = dict(window=42, mode="foreground", keep_focus=True)
        frame = call.screenshot(window=42, max_size=1100)
        expected = [call.list_windows(), frame, call.key(keys="c", **opts)]
        records = json.loads((self.out / "manifest.json").read_text("utf8"))
        self.assertEqual(len(records), 4)
        for slot, y in [(1, 118), (2, 196)]:
            expected.extend([frame, call.click(x=1055, y=y, **opts)])
            for tab, ty in [("arc", 197), ("drive", 250)]:
                name = f"slot{slot}_{tab}.png"
                expected.extend([frame, call.click(x=55, y=ty, **opts),
                                 call.screenshot(window=42, max_size=1600, path=str(self.out / name))])
                record = records.pop(0)
                self.assertIsNotNone(datetime.fromisoformat(record.pop("captured_at")).tzinfo)
                self.assertEqual(record, dict(file=name, slot=slot, tab=tab, width=1600, height=900))
                self.assertTrue((self.out / name).is_file())
        expected.append(call.key(keys="esc", **opts))
        self.assertEqual(self.ok.mock_calls, expected)
        self.assertEqual(self.stdout.getvalue(), f"OK: captured 4 screenshots to {self.out}\n")

    def test_already_open_keep_open_and_hwnd(self):
        self.ok.list_windows.return_value["windows"].append(dict(self.window, hwnd=43))
        self.assertEqual(script.main(self.args + ["--hwnd", "43", "--already-open", "--keep-open",
                                                  "--tabs", "info,awakening", "--save-max-size", "1100"]), 0)
        self.ok.key.assert_not_called()
        self.assertEqual(self.ok.click.call_args_list[-3:], [
            call(window=43, mode="foreground", keep_focus=True, x=x, y=y)
            for x, y in [(1055, 356), (55, 145), (55, 300)]])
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
        for change in [dict(minimized=True), dict(visible=False), dict(controllable=False), dict(cloaked=2)]:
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
