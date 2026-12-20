import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import contextlib
import io
from unittest.mock import Mock, patch

import open_team as ot


class OpenTeam(unittest.TestCase):
    def test_windows(self):
        game = {"process": "HTGame.exe", "hwnd": 1}
        title = {"title": "Example Game", "process": "other", "hwnd": 2}
        for windows in ([], [game, title]):
            with self.assertRaises(RuntimeError):
                ot.select_target_window(windows, "Game")
        self.assertEqual(ot.select_target_window([game], "Game"), 1)
        self.assertEqual(ot.select_target_window([title], "Game"), 2)
        self.assertEqual(ot.select_target_window([game, title], "other", 2), 2)
        with self.assertRaises(RuntimeError):
            ot.select_target_window([game], "Game", 2)

    def test_states(self):
        self.assertEqual(list(map(ot.classify_enable_state, [0, 19.9, 20, 30, 40, 67])),
                         ["enabled", "enabled", "unknown", "unknown", "ready", "ready"])

    def test_pixels(self):
        for method in ("getdata", "get_flattened_data"):
            image = Mock()
            crop = Mock(spec=[method])
            image.crop.return_value = crop
            getattr(crop, method).return_value = [(181,) * 3, (180,) * 3]
            self.assertEqual(ot.bright_ratio(image, (0, 0, 1, 2)), 50)
            getattr(crop, method).return_value = []
            self.assertEqual(ot.bright_ratio(image, (0, 0, 0, 0)), 0)

    def test_cli(self):
        for cmd in ["--enable", "--team 0", "--team 7"] + [
                "--max-wait " + v for v in ("0", "-1", "nan", "inf")]:
            with self.subTest(cmd=cmd), contextlib.redirect_stderr(io.StringIO()):
                with self.assertRaises(SystemExit) as error:
                    ot.main(cmd.split())
                self.assertEqual(error.exception.code, 2)

    def test_guard(self):
        screen = ot.TeamScreen(Mock(), 1, None, "", 0)
        with self.assertRaises(RuntimeError):
            screen.click((0, 0))
        screen.ok.click.assert_not_called()
        for ratios in ([0], [60, 25], [60, 60, 0]):
            screen.click = Mock()
            screen.capture = Mock()
            with patch.object(ot, "bright_ratio", side_effect=ratios), self.assertRaises(RuntimeError):
                screen.select(1, True)
            self.assertEqual(screen.click.call_count, 2 if len(ratios) == 3 else 1)


    def test_connection_failure_private(self):
        client = Mock()
        client.connect.side_effect = RuntimeError("private diagnostic")
        with patch.dict(sys.modules, {"ok_use.client": client, "PIL": Mock()}), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ot.main([]), 1)
        self.assertIn("ERROR:", out.getvalue())
        self.assertNotIn("private diagnostic", out.getvalue())

    def test_open_only(self):
        client = Mock()
        ok = client.connect.return_value
        ok.list_windows.return_value = {"windows": [{"process": "HTGame.exe", "hwnd": 12345}]}
        import tempfile
        from unittest.mock import MagicMock

        with patch.dict(sys.modules, {"ok_use.client": client, "PIL": MagicMock()}), \
                patch.object(tempfile, "tempdir", str(ROOT)), \
                patch.object(ot, "is_team_ui", return_value=True), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            self.assertEqual(ot.main([]), 0)
        ok.click.assert_not_called()
        ok.key.assert_not_called()
        self.assertNotIn("12345", out.getvalue())
        self.assertFalse(Path(ok.screenshot.call_args.kwargs["path"]).parent.exists())
