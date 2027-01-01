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

    def test_explicit_hotori_does_not_select_historical_iroi(self):
        for name in ("浔", "Hotori"):
            result = wish.plan(f"队伍2(零、九原、{name}、娜娜莉)11层上行测轴")
            self.assertEqual(result["teams"], [])
            self.assertIn("浔", result["characters"])
            self.assertTrue(result["confirm_slots"])
            self.assertFalse(any(r.endswith(" submit") for r in result["routes"]))
        self.assertIn("伊洛伊", wish.plan("查队伍2历史")["teams"][0]["slots"])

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

    def test_scope_and_delegation(self):
        goal = "暂停改轴, 派CodeBuddy用现有队伍六第12站上行实跑一局, 不推送"
        intent = wish.plan(goal)["intent"]
        self.assertFalse(intent["write_rotation"])
        self.assertEqual(intent["station"], 12)
        self.assertEqual(intent["delegate"], "CodeBuddy")
        self.assertEqual(intent["execution"], "preflight_only")
        result = wish.plan("继续迭代队伍6, 以1.0.13为基线, 不要改宿主, 派codebuddy实机验轴")
        self.assertTrue(result["intent"]["write_rotation"])
        self.assertEqual(result["intent"]["baseline_version"], "1.0.13")
        self.assertTrue(any(r.endswith(" submit") for r in result["routes"]))
        self.assertFalse(result["submitted"])
        self.assertEqual(wish.plan("继续刚才那局验轴")["intent"]["execution"], "resume_only")

    def test_no_implicit_execution(self):
        for goal in (
            "仅复盘队伍6上次实机验轴失败, 不提交",
            "暂停自动轴, 只读复盘队伍6",
            "队伍6继续迭代",
            "队伍6不要验轴",
            "队伍6和5实机验轴",
            "第13站队伍6验轴",
            "队伍99实机验轴",
            "队伍6别让CodeBuddy验轴",
            "队伍6只预检不提交",
            "暂停改轴, 队伍6实机验轴但不进游戏",
            "只写队伍6不跑",
        ):
            with self.subTest(goal=goal):
                result = wish.plan(goal)
                self.assertFalse(any(r.endswith(" submit") for r in result["routes"]))
        self.assertIsNone(wish.plan("别派CodeBuddy验轴")["intent"]["delegate"])

    def test_brief_separates_baseline_and_latest(self):
        result = wish.brief(wish.plan("第12站上行队伍6以1.0.13为基线"))
        card = result["teams"][0]
        self.assertEqual(result["intent"]["mode"], "upper")
        self.assertEqual(card["baseline_record"]["version"], "1.0.13")
        self.assertNotIn("trials", card)
        self.assertIsNone(wish.brief(wish.plan("队伍6基线9.9.9"))["teams"][0]["baseline_record"])

    def test_plain_language_station_and_review(self):
        result = wish.plan("暂停改轴, 用队伍六第十二站上行跑一遍")
        self.assertEqual(result["intent"]["station"], 12)
        self.assertEqual(result["intent"]["execution"], "preflight_only")
        for goal in (
            "复盘队伍6上次验轴失败",
            "队伍6别验轴",
            "队伍6禁止实机验证",
            "第十三站队伍6验轴",
        ):
            self.assertEqual(wish.plan(goal)["intent"]["execution"], "no_submit")

    def test_maintenance_and_lost_receipt(self):
        goal = "暂停优化轴。升级ok-nte-rotation-skills和ok-use-ok-mcp-orchestration, 沉淀经验"
        plan = wish.plan(goal)
        self.assertTrue(plan["intent"]["maintenance"])
        self.assertFalse(plan["confirm_slots"])
        self.assertFalse(wish.plan("继续升级ok-nte-rotation-skills")["intent"]["write_rotation"])
        self.assertFalse(any(
            r.endswith(" guide") for r in wish.plan("继续升级ok-nte-rotation-skills")["routes"]
        ))
        live = wish.plan("暂停改轴, 升级skills后派CodeBuddy用现有队伍6实跑一局")
        self.assertEqual(live["intent"]["execution"], "preflight_only")
        self.assertFalse(live["intent"]["write_rotation"])
        self.assertEqual(plan["intent"]["execution"], "no_submit")
        self.assertFalse(plan["intent"]["write_rotation"])
        self.assertFalse(any("lookup" in r or "guide" in r for r in plan["routes"]))
        for goal in ("队伍6验轴回执丢了", "更新中断后继续队伍6实机验轴", "只读恢复刚才那局"):
            with self.subTest(goal=goal):
                plan = wish.plan(goal)
                self.assertTrue(any(r.endswith(" recover") for r in plan["routes"]))
                self.assertFalse(any(r.endswith(" submit") for r in plan["routes"]))
                self.assertFalse(plan["submitted"])
        card = wish.brief(wish.plan("队伍6基线1.0.16"))["teams"][0]
        self.assertEqual(card["latest_trial"]["decision"], "rollback")
        self.assertEqual(card["retained_version"], "1.0.16")

    def test_short_team_and_distinct_half_presets(self):
        goal = "优化队3, 工坊版本核对, 第12站上行预设3下行预设2, 实机交给CodeBuddy"
        result = wish.brief(wish.plan(goal))
        self.assertEqual([c["id"] for c in result["teams"]], [3])
        self.assertEqual(result["intent"]["presets"], {"upper": 3, "lower": 2})
        self.assertEqual(result["intent"]["execution"], "preflight_only")
        self.assertEqual(result["intent"]["delegate"], "CodeBuddy")
        self.assertEqual(result["teams"][0]["workshop"]["version"], "1.0.0")
        for goal in ("队三上行预设3下行预设3验轴", "队3下行预设7实跑", "队3上行预设1上行预设2验轴",
                     "队3不要实机交给CodeBuddy", "队3和6验轴", "队3禁止实机交给CodeBuddy"):
            with self.subTest(goal=goal):
                self.assertEqual(wish.plan(goal)["intent"]["execution"], "no_submit")
        self.assertEqual([t["id"] for t in wish.plan("队三和六")["teams"]], [3, 6])
        self.assertEqual(wish.plan("队3第12站")["teams"][0]["id"], 3)
        self.assertFalse(wish.plan("队伍列表")["submitted"])

    def test_workshop_and_candidate_evidence_are_separate(self):
        card = wish.brief(wish.plan("队3以1.0.0为基线"))["teams"][0]
        self.assertEqual(card["baseline_record"]["hud"], [])
        self.assertEqual(card["candidate_version"], "1.0.2")
        self.assertEqual(card["latest_trial"]["decision"], "inconclusive")
        self.assertIsNone(card["retained_version"])
        self.assertEqual(wish.plan("队3别实机交给CodeBuddy")["intent"]["execution"], "no_submit")
        self.assertEqual(wish.plan("队3实机交给CodeBuddy")["intent"]["execution"], "preflight_only")

    def test_terminal_distinguishes_lane_presets_from_roster(self):
        for station in ("第十二层", "12站", "终点站"):
            result = wish.plan(f"队3 {station}上行预设2中行线编队3下行预设4 全站实跑")
            self.assertEqual([c["id"] for c in result["teams"]], [3])
            self.assertEqual(result["intent"]["station"], 12)
            self.assertEqual(result["intent"]["mode"], "terminal")
            self.assertEqual(result["intent"]["presets"], {"upper": 2, "middle": 3, "lower": 4})
            self.assertFalse(any(r.endswith(" submit") for r in result["routes"]))
        duplicate = wish.plan("第12层上行预设2中行预设2下行预设4 队3验轴")
        self.assertTrue(duplicate["confirm_slots"])
        self.assertEqual(duplicate["intent"]["execution"], "no_submit")
        result = wish.plan("只读复盘12层三队中行线")
        self.assertFalse(result["teams"])
        self.assertTrue(any(r.endswith(" terminal") for r in result["routes"]))
        self.assertFalse(any(r.endswith((" guide", " submit")) for r in result["routes"]))
        self.assertFalse(wish.plan("轨外之境三队复盘")["teams"])
        self.assertEqual(wish.plan("第12层第3队复盘")["teams"][0]["id"], 3)
        self.assertEqual(wish.plan("第11站队3上行测轴")["intent"]["mode"], "upper")

    def test_single_terminal_lane_is_an_explicit_plan_only(self):
        for goal, lane in (("第12层只测上行", "upper"), ("中行单路测轴", "middle"),
                           ("单独测上路", "upper"), ("终点站中路测轴", "middle"),
                           ("下行线单独验轴", "lower"), ("终点站下行测轴不重置", "lower")):
            with self.subTest(goal=goal):
                plan = wish.plan(goal)
                self.assertEqual(plan["intent"]["lane"], lane)
                self.assertEqual(plan["intent"]["station"], 12)
                self.assertIn("ok-nte-rotation-benchmark/scripts/workflow.py lane --lane " + lane,
                              plan["routes"])
                self.assertEqual(plan["intent"]["execution"], "preflight_only")
                self.assertFalse(plan["submitted"])
        for goal in ("第12层上中下行测轴", "只读复盘12层下行测轴", "终点站中行测轴回执丢了",
                     "12层上行下行测轴",
                     "第11站上行测轴", "暂停终点站中行实跑", "继续迭代技能库, 加入三路测轴"):
            with self.subTest(goal=goal):
                plan = wish.plan(goal)
                self.assertFalse(any(" lane --lane " in r for r in plan["routes"]))
        self.assertFalse(any("--reset" in r for r in wish.plan("重置终点站中行测轴")["routes"]))

    def test_cards(self):
        cards = wish.plan("队伍列表")["teams"]
        self.assertEqual(len({c["id"] for c in cards}), len(cards))
        for card in cards:
            self.assertEqual(len(set(card["slots"])), 4)
            for trial in card.get("trials", []):
                self.assertEqual(len(trial["hud"]), len(trial["heavy"]))
