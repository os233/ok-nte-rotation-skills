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

    def test_ambiguous_and_offline(self):
        index = 'href="/en/characters/zero-1" href="/en/characters/zero-2"'
        with patch.object(query, "fetch", return_value=index):
            self.assertEqual(len(query.lookup("零", "a")["choices"]), 2)
        with patch.object(query, "fetch", side_effect=OSError):
            result = query.lookup("妮夏", "e", 8)
            self.assertEqual(result["status"], "unknown")
            self.assertEqual(result["game_reference"]["level"], 8)
            self.assertNotIn("game_reference", query.lookup("妮夏", "e", 9))
