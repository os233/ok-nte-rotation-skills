import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import skill_lookup as query


class Lookup(unittest.TestCase):
    def test_level_and_type(self):
        row = [
            "$",
            "div",
            "GA_Example_Skill",
            {
                "children": [
                    {"children": "Redirect Skill"},
                    {"alt": "Example icon"},
                    {"text": "Hold", "elementKey": "A"},
                    {
                        "lines": [
                            {
                                "desc": "DMG",
                                "valuesByLevel": [
                                    {"level": 1, "value": "10%"},
                                    {"level": 8, "value": "50% * 2"},
                                ],
                            }
                        ]
                    },
                ]
            },
        ]
        page = "self.__next_f.push(" + json.dumps([1, "ab:" + json.dumps(row)]) + ")"
        data = query.parse_page(page, "e", 8)
        self.assertEqual(data["stats"][0]["levels"], {"8": "50% * 2"})
        self.assertEqual(data["mechanics"], ["Hold"])
        for key, level in [("a", 8), ("e", 9)]:
            with self.assertRaises(ValueError):
                query.parse_page(page, key, level)

    def test_batch_one_page(self):
        entries = [
            [
                "$",
                "div",
                "GA_Test_Skill",
                {
                    "children": [
                        {"alt": "Example icon"},
                        {"elementKey": "E", "text": "Deal damage"},
                        {"desc": "Hit", "valuesByLevel": [{"level": 8, "value": "101%"}]},
                        {"desc": "Other", "valuesByLevel": [{"level": 7, "value": "102%"}]},
                    ]
                },
            ],
            [
                "$",
                "div",
                "passive-1",
                {
                    "children": [
                        {"className": "font-semibold", "children": "Passive"},
                        {"text": "Boost", "elementKey": "test"},
                    ]
                },
            ],
        ]
        data = "".join(f"{k}:" + json.dumps(row) for k, row in enumerate(entries))
        page = "self.__next_f.push(" + json.dumps([1, data]) + ")"
        levels = query.selection("变轨,Q,被动", 7, "e=8")
        with patch.object(
            query, "fetch", side_effect=['href="/en/characters/iroi-1"', page]
        ) as get:
            results = query.lookup_many("伊洛伊", levels)
        self.assertEqual(get.call_count, 2)
        self.assertTrue(results["e"]["partial"])
        self.assertEqual(results["e"]["missing_effects"], ["Other"])
        self.assertEqual(results["q"]["status"], "unknown")
        self.assertIsNone(results["passive"]["level"])
        self.assertEqual(results["passive"]["passives"][0]["mechanics"], ["Boost"])

    def test_invalid_levels(self):
        for key, mapping in [
            ("e", "a=8"),
            ("all", "q=8,q=9"),
            ("e,E", None),
            ("a", "a=-1"),
            ("all", "passive=1"),
        ]:
            with self.assertRaises(ValueError):
                query.selection(key, 8, mapping)

    def test_ambiguous_and_offline(self):
        index = 'href="/en/characters/zero-1" href="/en/characters/zero-2"'
        with patch.object(query, "fetch", return_value=index):
            self.assertEqual(len(query.lookup("零", "a")["choices"]), 2)
        with patch.object(query, "fetch", side_effect=OSError):
            result = query.lookup("妮夏", "e", 8)
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["game_reference"]["level"], 8)
            self.assertNotIn("game_reference", query.lookup("妮夏", "e", 9))
