import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import json
import io
import tempfile
from contextlib import redirect_stdout
from unittest.mock import patch

import summarize_benchmark as sb


class Summary(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=ROOT)
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)
        self.log = self.folder / "run.log"
        self.status = self.folder / "status.json"
        self.status.write_text(json.dumps(dict(state="completed", result=dict(
            status="upper_cleared", station=1, mode="upper", hud_first="09:59",
            hud_last="09:12", hud_sample_count=2))), encoding="utf8")

    def test_logging_error_blocks_do_not_replay_events_or_hide_real_issues(self):
        self.status.write_text('{"result": {"mode": "upper"}}', encoding="utf8")
        action = "planner action A -> skill, tags ['skill_action']"
        switch = "planner switch_next_char detected by active health change"
        normal = (
            f"08:00:00.000 INFO {action}\n08:00:01.001 INFO {switch}\n"
            "08:00:02.002 INFO strict route locked: A\n"
        )
        warning = "WARNING actual combat warning\n"
        error = "08:00:03.003 ERROR actual timeout\n"
        self.log.write_text(normal + warning + error)
        expected = sb.summarize(self.folder, include_excerpts=True)
        self.log.write_text(
            normal + "--- Logging error ---\nTraceback (most recent call last):\n"
            '    logger.info("strict route locked: A")\n'
            f"Message: '{action} {switch}'\n"
            "Arguments: ('WARNING',)\n" + warning
            + "--- Logging error ---\n"
            "    logger.error('ERROR PostMessage failed (5, denied)')\n"
            "Message: 'HUD_FIRST=09:30 BENCH_DIAGNOSTIC=True BENCH_UPPER_ELAPSED=8'\n"
            + error
        )
        data = sb.summarize(self.folder, include_excerpts=True)
        self.assertEqual(data, expected)
        self.assertEqual(data["total_actions"], 1)
        self.assertEqual(data["strict_route"]["locked"], 1)
        self.assertEqual(data["diagnostics"]["switches"], {"health_change": 1})
        self.assertEqual(data["issues"]["ERROR"]["count"], 1)
        self.assertEqual(data["issues"]["WARNING"]["count"], 1)

    def test_lower_occupancy_change_and_count_are_separate(self):
        for before, after, changed, decreased in (
            (None, [1], None, None), ([1], None, None, None),
            ([], [1], True, False), ([1, 2], [1, 2], False, False),
            ([1, 2], [1, 3], True, False), ([1, 2], [2], True, True),
        ):
            with self.subTest(before=before, after=after):
                result = {"lower_avatar_slots": after}
                if before is not None:
                    result["lower_avatar_slots_before"] = before
                self.status.write_text(json.dumps({"result": result}))
                data = sb.summarize(self.folder)
                self.assertEqual(data["lower_avatar_slots_before"], before)
                self.assertEqual(data["lower_avatar_slots"], after)
                self.assertIs(data["lower_avatar_slots_changed"], changed)
                self.assertIs(data["lower_avatar_count_decreased"], decreased)

    def test_team6_windows_and_truncated_extension(self):
        self.log.write_text(
            "BENCH5 chain end casts=2 reason=limit normals=1\n"
            "BENCH6 1.0.10 extend initial E wait\n"
            "BENCH6 chain casts=0 q1=True limit=False\n"
            "BENCH6 1.0.10 extend initial E wait\n"
            "BENCH6 chain casts=1 q1=True limit=False\n"
            "BENCH6 chain casts=2 q1=True limit=True\n"
            "BENCH6 1.0.9 skip initial E wait for Q\n"
            "BENCH6 chain casts=0 q1=False limit=False\n"
            "BENCH6 1.0.10 extend initial E wait\n"
        )
        data = sb.summarize(self.folder)
        self.assertEqual(data["chains"]["total"], 1)
        self.assertEqual(data["team6"], {
            "total": 4, "q1": 3, "q1_zero_e": 1, "second_e": 1, "limit": 1,
            "skip_wait": 1, "extended": 3, "extended_with_e": 1, "extended_zero_e": 1,
        })

    def test_missing_team6_evidence_is_unknown(self):
        self.log.write_text("BENCH6 heavy start casts=2\nBENCH6 heavy end\n")
        self.assertIsNone(sb.summarize(self.folder)["team6"])

    def test_parse(self):
        for raw in ('{"ok":true}', "{'ok': True}"):
            self.assertEqual(sb.parse_result(raw), {"ok": True})

    def test_duration(self):
        self.assertEqual(sb.hud_duration("10:00", "09:01"), 59)
        self.assertIsNone(sb.hud_duration("10:00", "10:00", 1))
        self.assertIsNone(sb.hud_duration("09:01", "10:00", 2))

    def test_missing(self):
        data = sb.summarize(self.folder)
        self.assertFalse(data["log_available"])
        self.assertEqual(data["hud_seconds"], 47)
        self.assertIsNone(data["total_actions"])

    def test_incomplete(self):
        self.status.write_text('{"state":"failed"}')
        self.log.write_text("BENCH_UPPER_HUD_FIRST=09:59\nBENCH_UPPER_HUD_LAST=09:40\n"
                            "BENCH_UPPER_HUD_SAMPLE_COUNT=3\n")
        data = sb.summarize(self.folder)
        self.assertTrue(data["station_incomplete"])
        self.assertEqual(data["halves"]["upper"]["hud_seconds"], 19)
        self.assertIsNone(data["hud_seconds"])

    def test_route_events_and_issue_counts(self):
        self.log.write_text(
            "INFO planner:strict route locked: A\n"
            "WARNING planner:strict route deadline expired, route unlocked: A\n"
            "ERROR planner:strict route failed: B\n",
            encoding="utf8",
        )
        data = sb.summarize(self.folder)
        self.assertEqual(data["strict_route"]["locked"], 1)
        self.assertEqual(data["strict_route"]["expired"], 1)
        self.assertEqual(data["strict_route"]["failed"], 1)
        self.assertEqual(data["issues"]["WARNING"]["count"], 1)
        self.assertEqual(data["issues"]["ERROR"]["count"], 1)

    def test_private_cli(self):
        fake = "X:" + "\\Users\\" + "example\\file"
        self.log.write_text(f"WARNING private {fake} token=hidden\nERROR Bearer hidden\n")
        for options in ([], ["--include-excerpts"]):
            args = ["summary", self.folder.name, "--log-root", str(ROOT), "--json", *options]
            with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as out:
                sb.main()
            text = out.getvalue()
            self.assertNotIn("example", text)
            self.assertNotIn("hidden", text)
            self.assertEqual("private" in text, bool(options))
            self.assertEqual("<USER_DIR>" in text, bool(options))
            self.assertEqual(json.loads(text)["issues"]["WARNING"]["count"], 1)

    def test_compare(self):
        self.log.touch()
        data = sb.summarize(self.folder)
        self.assertTrue(sb.compare(data, data)["comparable"])
        for change in (dict(mode="full"), dict(station=2), dict(status="failed"), dict(hud_seconds=None)):
            result = sb.compare(data, dict(data, **change))
            self.assertFalse(result["comparable"])
            self.assertIsNone(result["delta"])
            with redirect_stdout(io.StringIO()) as out:
                sb.display_comparison(result)
            self.assertIn("n/a", out.getvalue())
            self.assertNotIn("Nones", out.getvalue())

    def test_full(self):
        half = {"hud_first": "09:59", "hud_last": "09:40", "hud_sample_count": 2}
        result = dict(station=1, status="station_cleared", upper=half,
                      lower=dict(half, hud_first="09:30", hud_last="09:10",
                                 entry_sec=8, settlement_sec=3, settlement_hud="09:09"))
        self.status.write_text(json.dumps(dict(state="completed", result=result)))
        self.log.touch()
        data = sb.summarize(self.folder)
        self.assertEqual(data["hud_seconds"], 49)
        lower = data["halves"]["lower"]
        self.assertEqual((lower["entry_sec"], lower["settlement_sec"]), (8, 3))
        self.assertEqual(lower["settlement_hud"], "09:09")
        self.assertEqual(sb.compare(data, data)["delta"]["halves"]["upper"]["hud_seconds"], 0)
        self.assertFalse(sb.compare(data, dict(data, station=None))["comparable"])
        self.assertEqual(sb._resolve_dir(Path("id"), project=ROOT), ROOT / "logs/mcp/id")
