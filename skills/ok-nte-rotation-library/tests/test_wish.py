import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import wish


class Wishes(unittest.TestCase):
    def test_roster_and_ambiguity(self):
        result = wish.plan("只读复盘队伍五")
        self.assertEqual(result["teams"][0]["slots"][-1], "伊洛伊")
        self.assertFalse(result["submitted"])
        self.assertFalse(wish.plan("队伍5和早雾")["teams"])
        self.assertTrue(wish.plan("妮夏黑羽")["confirm_slots"])
        self.assertEqual([t["id"] for t in wish.plan("查创生队")["teams"]], [2])
        self.assertEqual(wish.plan("队伍12")["missing_ids"], [12])

    def test_request(self):
        result = wish.plan("查我的妮夏8级E倍率")
        self.assertEqual((result["skill"], result["level"]), ("e", 8))
        self.assertTrue(any("inspect_loadout" in item for item in result["routes"]))
        result = wish.plan("暂停迭代, 只读复盘队伍5和6")
        self.assertEqual([card["id"] for card in result["teams"]], [5, 6])
        self.assertFalse(any("submit" in item or "guide" in item for item in result["routes"]))

    def test_pause_and_resume(self):
        paused = wish.plan("暂停迭代, 只读复盘队伍5")
        self.assertEqual(len(paused["routes"]), 1)
        resumed = wish.plan("继续刚才那局实机验轴")
        self.assertTrue(any(item.endswith("guide") for item in resumed["routes"]))
        self.assertFalse(any(item.endswith("submit") for item in resumed["routes"]))

    def test_profile_does_not_submit_benchmark(self):
        routes = wish.plan("实机采集妮夏角色页")["routes"]
        self.assertTrue(any("--full --plan" in route for route in routes))
        self.assertFalse(any("submit" in route for route in routes))
        offline = wish.plan("离线查角色档案")["routes"]
        self.assertEqual(offline, ["ok-nte-inspect-loadout/scripts/character_profile.py"])

    def test_cards(self):
        cards = wish.plan("队伍列表")["teams"]
        self.assertEqual(len({c["id"] for c in cards}), len(cards))
        for card in cards:
            self.assertEqual(len(set(card["slots"])), 4)
            for trial in card.get("trials", []):
                self.assertEqual(len(trial["hud"]), len(trial["heavy"]))
