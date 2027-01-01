import sys
import unittest
from pathlib import Path
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import open_team as team


class Background(unittest.TestCase):
    def test_no_blind_click_or_focus(self):
        screen = team.TeamScreen(Mock(), 1, None, "", float("inf"))
        screen.capture = Mock()
        screen.wait = Mock()
        read = Mock(return_value={"商城": [(400, 250)]})
        with self.assertRaises(team.ScreenError):
            screen.background(read)
        screen.ok.click.assert_not_called()
        screen.ok.mouse_down.assert_not_called()
        screen.ok.key.assert_not_called()

    def test_ambiguous_or_moving_button(self):
        for points in [[], [(950, 480)] * 2, [(200, 140)]]:
            with self.assertRaises(team.ScreenError):
                team.phone_target({"活动": [(600, 400)], "编队": points})
        screen = team.TeamScreen(Mock(), 1, None, "", float("inf"))
        screen.capture = Mock()
        screen.wait = Mock()
        pages = [{"活动": [(600, 400)], "编队": [(x, 480)]} for x in (928, 960)]
        with self.assertRaises(team.ScreenError):
            screen.background(Mock(side_effect=pages))
        screen.ok.mouse_down.assert_not_called()

    def test_delayed_page_or_lost_click(self):
        phone = {"编队": [(960, 480)], "商城": [(600, 200)]}
        for success in (True, False):
            screen = team.TeamScreen(Mock(), 1, None, "", float("inf"))
            screen.capture = Mock()
            screen.wait = Mock()
            pages = [phone, phone, phone]
            def read(_, pages=pages, success=success):
                return pages.pop(0) if pages else ({"快速编队": [(100, 570)], "启用": [(340, 575)]}
                                                   if success else phone)
            if success:
                screen.background(read)
            else:
                with self.assertRaises(team.ScreenError):
                    screen.background(read)
            screen.ok.mouse_down.assert_called_once()
            screen.ok.mouse_up.assert_called_once_with(**screen.ok.mouse_down.call_args.kwargs)
            screen.ok.click.assert_not_called()
            self.assertEqual(screen.ok.mouse_down.call_args.kwargs["mode"], "background")
            screen.ok.key.assert_not_called()
