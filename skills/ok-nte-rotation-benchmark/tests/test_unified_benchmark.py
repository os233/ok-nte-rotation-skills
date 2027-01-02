import hashlib
import io
import json
import runpy
import sys
import tempfile
import unittest
from contextlib import chdir, nullcontext, redirect_stdout
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import rotation_guard  # noqa: E402
import terminal  # noqa: E402
import workflow  # noqa: E402

SCRIPT = ROOT / "scripts/run_benchmark.py"


class UnifiedBenchmarkTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.base = self.root / "user_data/custom_chars"
        (self.base / "features").mkdir(parents=True, exist_ok=True)
        self.ext = self.base / "external_chars"
        self.ext.mkdir(parents=True, exist_ok=True)
        self.cfg_dir = self.root / "configs"
        self.cfg_dir.mkdir(parents=True, exist_ok=True)
        (self.cfg_dir / "AutoCombatTask.json").write_text('{"_enabled": false}', encoding="utf8")
        self.plugin_dir = self.root / "ok_import/trackless_realm"
        self.plugin_dir.mkdir(parents=True, exist_ok=True)
        self._write_plugin(three_lane=True)
        self.cli = self.root / "mcp_cli.py"
        self.cli.touch()
        for name in ("mcp_focus.py", "mcp_config.py", "mcp_close.py"):
            (self.root / name).touch()
        char_dir = self.root / "src/char"
        char_dir.mkdir(parents=True, exist_ok=True)
        self.roster_specs = [
            ("cid_z", "零", "Zero"),
            ("cid_j", "九原", "Jiuyuan"),
            ("cid_h", "浔", "Hotori"),
            ("cid_n", "娜娜莉", "Nanally"),
            ("cid_a", "残虹", "Zankou"),
            ("cid_d", "达芙蒂尔", "Daffodill"),
            ("cid_b", "黑羽", "Blackbird"),
            ("cid_s", "早雾", "Sakiri"),
            ("cid_ni", "妮夏", "Nitsa"),
            ("cid_e", "曳尔沐", "Elyms"),
            ("cid_ha", "哈妮娅", "Haniel"),
            ("cid_ad", "阿德勒", "Adler"),
        ]
        self.db = {"auto_match_team": False, "characters": {}, "team_presets": []}
        self.workshop = {"installs": []}
        for cid, cn, cls in self.roster_specs:
            (char_dir / f"{cls}.py").write_text(f'class {cls}:\n    cn_name = "{cn}"\n', encoding="utf8")
            fid = f"f_{cid}"
            (self.base / "features" / f"{fid}.png").write_bytes(fid.encode())
            self.db["characters"][cid] = {"name": cn, "impl_id": "", "feature_ids": [fid]}

        self._install_pack(
            "zjhn11", "1.0.0",
            [("zero.py", "ZeroUpper11", "Zero"), ("jiuyuan.py", "JiuyuanUpper11", "Jiuyuan"),
             ("hotori.py", "HotoriUpper11", "Hotori"), ("nanally.py", "NanallyUpper11", "Nanally")],
        )
        self._install_pack(
            "team_mid", "1.0.0",
            [("zankou.py", "ZankouMid", "Zankou"), ("daffodill.py", "DaffMid", "Daffodill"),
             ("blackbird.py", "BlackbirdMid", "Blackbird"), ("sakiri.py", "SakiriMid", "Sakiri")],
        )
        self._install_pack(
            "team_low", "1.0.0",
            [("nitsa.py", "NitsaLow", "Nitsa"), ("elyms.py", "ElymsLow", "Elyms"),
             ("haniel.py", "HanielLow", "Haniel"), ("adler.py", "AdlerLow", "Adler")],
        )
        self.db["team_presets"] = [
            {
                "id": "p_zjhn",
                "name": "轨外11上行 零九浔娜",
                "is_fixed": False,
                "slots": [
                    {"char_id": "", "impl_id": "external:zjhn11/hotori"},
                    {"char_id": "", "impl_id": "external:zjhn11/zero"},
                    {"char_id": "", "impl_id": "external:zjhn11/nanally"},
                    {"char_id": "", "impl_id": "external:zjhn11/jiuyuan"},
                ],
            },
            {
                "id": "p_mid",
                "name": "残虹达芙黑羽早雾自动轴",
                "is_fixed": False,
                "slots": [
                    {"char_id": "cid_a", "impl_id": "external:team_mid/zankou"},
                    {"char_id": "cid_d", "impl_id": "external:team_mid/daffodill"},
                    {"char_id": "cid_b", "impl_id": "external:team_mid/blackbird"},
                    {"char_id": "cid_s", "impl_id": "external:team_mid/sakiri"},
                ],
            },
            {
                "id": "p_low",
                "name": "妮夏曳尔沐双输出协同轴",
                "is_fixed": False,
                "slots": [
                    {"char_id": "", "impl_id": "external:team_low/nitsa"},
                    {"char_id": "", "impl_id": "external:team_low/elyms"},
                    {"char_id": "", "impl_id": "external:team_low/haniel"},
                    {"char_id": "", "impl_id": "external:team_low/adler"},
                ],
            },
        ]
        self._write_db()

    def _write_plugin(self, *, three_lane):
        (self.plugin_dir / "manifest.json").write_text('{"version":"1.0.21"}', encoding="utf8")
        terminal_defs = (
            "    def _run_terminal(self): pass\n    def _challenge_terminal_line(self): pass\n"
            if three_lane else ""
        )
        (self.plugin_dir / "trackless_realm.py").write_text(
            "ROUTE_STATION_COUNT = {ROUTE_SPECIAL: 12}\n"
            "class TracklessRealmTask:\n"
            "    def _check_station_team(self): pass\n"
            "    def _benchmark_portraits_match(self): pass\n"
            "    def ensure_route_panel(self): pass\n"
            "    def ensure_preset_formation(self): pass\n"
            + terminal_defs,
            encoding="utf8",
        )

    def _install_pack(self, directory, version, specs):
        pack_dir = self.ext / directory
        pack_dir.mkdir(parents=True, exist_ok=True)
        files, hashes = {}, {}
        for filename, cls_name, base_name in specs:
            code = f"class {cls_name}({base_name}):\n    def act(self): return 1\n".encode("utf8")
            (pack_dir / filename).write_bytes(code)
            files[filename] = filename
            hashes[filename] = hashlib.sha256(code).hexdigest()
        self.workshop["installs"].append({
            "directory": directory, "version": version, "files": files, "hashes": hashes,
        })
        (self.ext / "workshop_installs.json").write_text(
            json.dumps(self.workshop, ensure_ascii=False), encoding="utf8"
        )

    def _write_db(self):
        (self.base / "db.json").write_text(
            json.dumps(self.db, ensure_ascii=False), encoding="utf8"
        )

    def _run_args(self, **overrides):
        base = dict(
            command="run",
            project=self.root,
            cli=self.cli,
            station=12,
            scope="single",
            lane=None,
            preset=2,
            upper=None,
            middle=None,
            lower=None,
            roster=["零", "九原", "浔", "娜娜莉"],
            upper_roster=None,
            middle_roster=None,
            lower_roster=None,
            rotation=None,
            upper_rotation=None,
            middle_rotation=None,
            lower_rotation=None,
            version=None,
            upper_version=None,
            middle_version=None,
            lower_version=None,
            reset_lane=[],
            combat_timeout=360,
            poll_interval=2.0,
            execute=False,
            expected_pid=None,
            expected_latest=None,
            expected_plan=None,
        )
        base.update(overrides)
        return SimpleNamespace(**base)

    def _ready(self):
        return dict(
            pid=42, ready_for_baseline=True, mcp_reachable=True, idle=True,
            latest_run=None, runs={"latest_run": None},
            connection={"pid": 42}, input_permissions={"ready": True},
            capture_ready=True, cached=False, submitted=False,
        )

    def _load_runtime(self, script_path=SCRIPT, host_cls=None):
        if host_cls is None:
            class Host:
                executor = SimpleNamespace(paused=False, current_job=None, exclusive_owner=None)
                default_config = {
                    "目标路线": "限时环线", "满星后自动领取奖励": True, "终点站沿用已有编队": False,
                    "终点站羽毛预算": 0, "终点站每路补打次数": 0,
                    "上行线补给": "保持现状", "中行线补给": "保持现状", "下行线补给": "保持现状",
                    "上行线预设队伍": 2, "中行线预设队伍": 4, "下行线预设队伍": 3,
                    "预设队伍2战斗轴": "未绑定", "预设队伍3战斗轴": "未绑定", "预设队伍4战斗轴": "未绑定",
                }
                CONF_ROUTE = "目标路线"
                CONF_CLAIM_REWARD = "满星后自动领取奖励"
                CONF_KEEP_TERMINAL = "终点站沿用已有编队"
                CONF_SUPPLY_BUDGET = "终点站羽毛预算"
                CONF_TERMINAL_RETRIES = "终点站每路补打次数"
                CONF_UPPER_TEAM = "上行线预设队伍"
                CONF_MIDDLE_TEAM = "中行线预设队伍"
                CONF_LOWER_TEAM = "下行线预设队伍"
                STATION_MAX_SECONDS = 600
                HALF_SWITCH_WAIT = 10

                def ensure_main(self, *args, **kwargs):
                    return True

                def ensure_preset_formation(self, *, lines=None):
                    return True

                def start_station(self, *args, **kwargs):
                    return None

                def click_start_challenge(self):
                    return True

                def combat_once(self, *args, **kwargs):
                    return None

                def fight_station(self):
                    self.combat_once()

                def _load_team(self, count):
                    return [("super", count)]

                def leave_station_if_inside(self):
                    return None

                def _esc_quit_station(self):
                    return True

                def read_station_line(self, *, strict=False):
                    return None

                def info_set(self, key, value):
                    return None

                def sleep_check(self):
                    return None

                def _ocr_text(self, region, name):
                    return ""

            host_cls = Host

        realm = Mock()
        realm.TracklessRealmTask = host_cls
        realm.FORMATION_AVATAR_X = (967, 1102, 1243, 1378)
        realm.FORMATION_AVATAR_Y = {"上行线": 623, "下行线": 798}
        realm.FORMATION_SLOT_RADIUS = 50
        realm.KEEP_SUPPLY = "保持现状"
        realm.PRESET_MIN_TEAM, realm.PRESET_MAX_TEAM = 1, 6
        realm.ROUTE_SPECIAL = "限时环线"
        realm.ROUTE_STATION_COUNT = {"限时环线": 12}
        realm.TERMINAL_ROWS = {"上行线": 354, "中行线": 574, "下行线": 794}
        realm.RoundAbort = RuntimeError
        realm.formation_slot_has_avatar = Mock(return_value=True)
        modules = {
            "src.char.custom.CustomCharManager": Mock(),
            "src.events": Mock(),
            "src.sound_trigger.SoundCombatContext": Mock(),
            "src.tasks.NTEOneTimeTask": Mock(),
            "ok_import.trackless_realm.trackless_realm": realm,
        }
        with patch.dict(sys.modules, modules):
            ns = runpy.run_path(str(script_path))
        return ns, host_cls, realm

    def test_station_layout_and_defaults(self):
        self.assertEqual(workflow.station_layout(self.root, 10)["station_kind"], "two_half")
        self.assertEqual(workflow.station_layout(self.root, 11)["station_kind"], "two_half")
        self.assertEqual(workflow.station_layout(self.root, 12)["station_kind"], "terminal")
        plan = workflow.local_plan(self._run_args())
        self.assertEqual((plan["station"], plan["scope"], plan["lane"], plan["mode"]), (12, "single", "upper", "lane"))
        self.assertEqual(plan["presets"], {"上行线": 2})
        self.assertEqual(plan["selections"]["上行线"]["resolution"], "auto_preset_match")
        self.assertTrue(plan["selections"]["上行线"]["in_memory"])
        self.assertEqual(plan["rotations"], {"预设队伍2战斗轴": "未绑定"})

        plan11 = workflow.local_plan(self._run_args(station=11, preset=2))
        self.assertEqual((plan11["station_kind"], plan11["mode"], plan11["upper_team"]), ("two_half", "upper", 2))
        self.assertEqual(plan11["selections"]["上行线"]["resolution"], "auto_preset_match")

        self._write_plugin(three_lane=False)
        self.assertEqual(workflow.station_layout(self.root, 12)["station_kind"], "two_half")

    def test_missing_portrait_routes_to_prepare_and_prepare_supports_station12(self):
        self.db["characters"]["cid_h"]["feature_ids"] = []
        self._write_db()
        out = io.StringIO()
        with patch.object(workflow, "mcp", side_effect=AssertionError), redirect_stdout(out):
            code = workflow.main([
                "--project", str(self.root), "--cli", str(self.cli),
                "run", "--preset", "2", "--roster", "零", "九原", "浔", "娜娜莉",
            ])
        payload = json.loads(out.getvalue())
        self.assertEqual(code, 2)
        self.assertFalse(payload["submitted"])
        self.assertEqual(payload["next"], "prepare")
        self.assertEqual(payload["preset"], 2)
        self.assertEqual(payload["missing_slots"][0]["target"], "浔")

        out = io.StringIO()
        with redirect_stdout(out):
            code = workflow.main([
                "--project", str(self.root), "prepare",
                "--preset", "2", "--roster", "零", "九原", "浔", "娜娜莉", "--active", "1",
            ])
        prep = json.loads(out.getvalue())
        self.assertEqual(code, 3)
        self.assertEqual(prep["next"], "prepare_teams")
        self.assertEqual(prep["visits"][0]["scan_slots"], [3])

        out = io.StringIO()
        with redirect_stdout(out):
            code = workflow.main([
                "--project", str(self.root), "prepare",
                "--scope", "all",
                "--upper", "2", "--upper-roster", "零", "九原", "浔", "娜娜莉",
                "--middle", "4", "--middle-roster", "残虹", "达芙蒂尔", "黑羽", "早雾",
                "--lower", "3", "--lower-roster", "妮夏", "曳尔沐", "哈妮娅", "阿德勒",
                "--active", "2",
            ])
        prep_all = json.loads(out.getvalue())
        self.assertEqual(code, 3)
        self.assertEqual(len(prep_all["teams"]), 3)
        self.assertEqual(prep_all["visits"][0]["preset"], 2)

    def test_rotation_resolution_priority_and_conflicts_without_editing_db(self):
        before_bytes = (self.base / "db.json").read_bytes()
        # Give personal default impls to prove whole-team preset wins over stale defaults.
        self._install_pack(
            "old_def", "1.0.0",
            [("zero.py", "ZeroOld", "Zero"), ("jiuyuan.py", "JiuyuanOld", "Jiuyuan"),
             ("hotori.py", "HotoriOld", "Hotori"), ("nanally.py", "NanallyOld", "Nanally")],
        )
        for cid, stem in (("cid_z", "zero"), ("cid_j", "jiuyuan"), ("cid_h", "hotori"), ("cid_n", "nanally")):
            self.db["characters"][cid]["impl_id"] = f"external:old_def/{stem}"
        self._write_db()

        # Priority 4: auto_preset_match wins over old personal defaults even with auto_match_team=False.
        plan = workflow.local_plan(self._run_args())
        self.assertEqual(plan["selections"]["上行线"]["resolution"], "auto_preset_match")
        self.assertEqual(plan["selections"]["上行线"]["binding"], "轨外11上行 零九浔娜")

        # Priority 2 (empty char_id in config binding): in_memory=True and sets native binding to 未绑定.
        cfg = self.cfg_dir / "TracklessRealmTask.json"
        cfg.write_text(json.dumps({"预设队伍2战斗轴": "轨外11上行 零九浔娜"}, ensure_ascii=False), encoding="utf8")
        plan = workflow.local_plan(self._run_args())
        self.assertEqual(plan["selections"]["上行线"]["resolution"], "configured_preset_binding")
        self.assertTrue(plan["selections"]["上行线"]["in_memory"])
        self.assertEqual(plan["rotations"], {"预设队伍2战斗轴": "未绑定"})

        # Priority 2 (exact char_id order in config binding): native binding reused.
        cfg.write_text(json.dumps({"预设队伍4战斗轴": "残虹达芙黑羽早雾自动轴"}, ensure_ascii=False), encoding="utf8")
        plan_exact = workflow.local_plan(self._run_args(
            lane="middle", preset=4, roster=["残虹", "达芙蒂尔", "黑羽", "早雾"]
        ))
        self.assertEqual(plan_exact["selections"]["中行线"]["resolution"], "configured_preset_binding")
        self.assertFalse(plan_exact["selections"]["中行线"]["in_memory"])
        self.assertEqual(plan_exact["rotations"], {"预设队伍4战斗轴": "残虹达芙黑羽早雾自动轴"})

        # Priority 2 mismatch raises rather than silently picking wrong binding.
        cfg.write_text(json.dumps({"预设队伍2战斗轴": "妮夏曳尔沐双输出协同轴"}, ensure_ascii=False), encoding="utf8")
        with self.assertRaises(rotation_guard.RotationResolutionError):
            workflow.local_plan(self._run_args())

        # Multiple candidates raise structured candidates error.
        cfg.unlink()
        self._install_pack(
            "alt_zjhn", "1.0.0",
            [("zero.py", "ZeroAlt", "Zero"), ("jiuyuan.py", "JiuyuanAlt", "Jiuyuan"),
             ("hotori.py", "HotoriAlt", "Hotori"), ("nanally.py", "NanallyAlt", "Nanally")],
        )
        self.db["team_presets"].append({
            "id": "p_alt",
            "name": "备选 零九浔娜",
            "is_fixed": False,
            "slots": [
                {"char_id": "", "impl_id": "external:alt_zjhn/zero"},
                {"char_id": "", "impl_id": "external:alt_zjhn/jiuyuan"},
                {"char_id": "", "impl_id": "external:alt_zjhn/hotori"},
                {"char_id": "", "impl_id": "external:alt_zjhn/nanally"},
            ],
        })
        self._write_db()
        with self.assertRaises(rotation_guard.RotationResolutionError) as caught:
            workflow.local_plan(self._run_args())
        self.assertEqual(caught.exception.details["candidates"], ["轨外11上行 零九浔娜", "备选 零九浔娜"])

        # Priority 1: explicit --rotation resolves conflict in memory.
        plan_exp = workflow.local_plan(self._run_args(rotation="备选 零九浔娜"))
        self.assertEqual(plan_exp["selections"]["上行线"]["resolution"], "explicit_rotation")
        self.assertEqual(plan_exp["selections"]["上行线"]["binding"], "备选 零九浔娜")

        # Priority 5: zero整队方案 falls back to character defaults.
        self.db["team_presets"] = []
        self._write_db()
        plan_def = workflow.local_plan(self._run_args())
        self.assertEqual(plan_def["selections"]["上行线"]["resolution"], "character_defaults")
        # Restore and confirm our test didn't mutate the fixture unexpectedly via workflow.
        self.assertNotEqual(before_bytes, b"")

    def test_station_load_trace_preserves_short_circuit_and_abort(self):
        class Host:
            executor = SimpleNamespace(check_enabled=Mock())
            click_start_challenge = Mock(return_value=True)
            handle_confirm_dialog = Mock(side_effect=[True] + [False] * 6)
            handle_buff_popup = Mock(side_effect=[True] + [False] * 5)
            is_in_team = Mock(side_effect=[None, None, object(), object(), object(), None])
            read_station_line = Mock(side_effect=["中行线", "上行线", "上行线"])
            read_wave = Mock(side_effect=[None, (0, 2)])
            _ocr_text = Mock(return_value="")

            def start_station(self, station):
                if not self.click_start_challenge():
                    raise RuntimeError("start challenge")
                for _ in range(6):
                    if self.handle_confirm_dialog() or self.handle_buff_popup():
                        continue
                    if (self.is_in_team() and self.read_station_line() == self._terminal_line
                            and self.read_wave() is not None):
                        return
                raise RuntimeError("station load")

        ns, _, _ = self._load_runtime(host_cls=Host)
        task = ns["Task"]()
        task._station_kind = "terminal"
        task._target = task._terminal_line = "上行线"
        task._loaded_lane = None
        task._baseline = {"上行线": 51, "中行线": 139, "下行线": 33}
        task._terminal_records = Mock(return_value=task._baseline)
        task._terminal_selected = task._line_is_full = Mock(return_value=True)
        traces = []

        def collect(message):
            if message.startswith("STATION_LOAD "):
                traces.append(json.loads(message.removeprefix("STATION_LOAD ")))

        task.log_info = collect
        with self.assertRaisesRegex(RuntimeError, "^station load$"):
            task.start_station(12)
        self.assertIsNone(task._loaded_lane)
        self.assertEqual(Host.click_start_challenge.call_count, 1)
        self.assertEqual(Host.read_wave.call_count, 1)
        self.assertEqual(len(traces), 5)
        self.assertTrue(traces[0]["handle_confirm_dialog"])
        self.assertNotIn("handle_buff_popup", traces[0])
        self.assertTrue(traces[1]["handle_buff_popup"])
        self.assertNotIn("is_in_team", traces[1])
        self.assertFalse(traces[2]["is_in_team"])
        self.assertNotIn("read_station_line", traces[2])
        self.assertEqual(traces[3]["read_station_line"], "中行线")
        self.assertNotIn("read_wave", traces[3])
        self.assertTrue(traces[4]["is_in_team"])
        self.assertIsNone(traces[4]["read_wave"])

        task.start_station(12)
        self.assertEqual(task._loaded_lane, "上行线")
        self.assertEqual(traces[-1]["read_wave"], [0, 2])
        task.is_in_team()
        self.assertEqual(len(traces), 6)

    def test_terminal_loadout_conflict_aborts_fast_without_reset(self):
        body_full = "检测到已通关阵容的弧盘或空幕发生变动\uff0c需进行调整角色或重置该关。"
        btns_full = "调整弧盘或空幕重置并继续挑战"

        class Host:
            executor = SimpleNamespace(check_enabled=Mock())
            click_start_challenge = Mock(return_value=True)
            operate_click = Mock()
            handle_confirm_dialog = Mock(return_value=False)
            handle_buff_popup = Mock(return_value=False)
            is_in_team = Mock(return_value=None)
            read_station_line = Mock(return_value=None)
            read_wave = Mock(return_value=None)
            _ocr_text = Mock(return_value="")

            def start_station(self, station):
                if not self.click_start_challenge():
                    raise RuntimeError("start challenge")
                for _ in range(12):
                    if self.handle_confirm_dialog() or self.handle_buff_popup():
                        continue
                    if (self.is_in_team() and self.read_station_line() == self._terminal_line
                            and self.read_wave() is not None):
                        return
                raise RuntimeError("station load")

        ns, _, _ = self._load_runtime(host_cls=Host)
        check = ns["is_terminal_loadout_conflict"]
        self.assertTrue(check(body_full, btns_full))
        self.assertTrue(check("检测到 已通关阵容 的 弧盘 变动", "调整弧盘或空幕"))
        self.assertTrue(check("已通关阵容空幕发生变动", "重置并继续挑战"))
        self.assertFalse(check("提示", btns_full))
        self.assertFalse(check(body_full, "确认取消"))
        self.assertFalse(check("确认覆盖当前记录", "确认"))

        def make_task(ocr_seq):
            Host._ocr_text = Mock(side_effect=ocr_seq)
            Host.operate_click.reset_mock()
            Host.is_in_team.reset_mock()
            task = ns["Task"]()
            task._station_kind = "terminal"
            task._target = task._terminal_line = "上行线"
            task._loaded_lane = None
            task._baseline = {"上行线": 51, "中行线": 139, "下行线": 33}
            task._terminal_records = Mock(return_value=task._baseline)
            task._terminal_selected = task._line_is_full = Mock(return_value=True)
            traces, errors = [], []
            task.log_info = lambda msg: (
                traces.append(json.loads(msg.removeprefix("STATION_LOAD ")))
                if msg.startswith("STATION_LOAD ") else None
            )
            task.log_error = errors.append
            return task, traces, errors

        # Transient single hit resets cleanly and does not false-abort.
        task, traces, errors = make_task([
            body_full, btns_full,
            "",
            "",
            "",
            "",
            "",
            "",
        ])
        with self.assertRaisesRegex(RuntimeError, "^station load$"):
            task.start_station(12)
        self.assertEqual(errors, [])
        self.assertEqual((task._load_miss_count, task._load_conflict_hits), (0, 0))
        self.assertEqual(Host.operate_click.call_count, 0)

        # Two consecutive hits abort immediately without clicking reset or running full loop.
        task, traces, errors = make_task([
            body_full, btns_full,
            body_full, btns_full,
        ])
        with self.assertRaisesRegex(RuntimeError, "^station loadout conflict$"):
            task.start_station(12)
        self.assertEqual(Host.is_in_team.call_count, 3)
        self.assertEqual(Host.operate_click.call_count, 0)
        self.assertIsNone(task._loaded_lane)
        self.assertEqual((task._load_miss_count, task._load_conflict_hits), (0, 0))
        self.assertTrue(any(row.get("loadout_conflict") is True for row in traces))
        self.assertEqual(len(errors), 1)
        self.assertIn("未执行重置", errors[0])

    def test_terminal_no_reset_direct_run_hud_sampling_and_conductor_entry(self):
        plan = workflow.local_plan(self._run_args())
        plan["unified"] = True
        ns, host_cls, realm = self._load_runtime()
        # Verify ensure_main is NOT stubbed on unified Task.
        self.assertNotIn("ensure_main", ns["Task"].__dict__)
        host_cls._run_terminal = lambda self, records: None

        task = ns["Task"]()
        task.config = {}
        task.frame = object()
        task.sound_config = {"Enable Sound Trigger": False}
        task.sound_action_seq = 0
        task.clock = Mock()
        task.clock.now.side_effect = [10.0, 12.0, 50.0, 52.0, 55.0]
        task.clock.timer.return_value.expired.return_value = True
        task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
        task.chars = [SimpleNamespace(char_id=r["char_id"], impl_id=r["impl_id"]) for r in plan["teams"]["上行线"]]
        host_cls.executor = SimpleNamespace(
            current_job=SimpleNamespace(owner="mcp:j1", ignore_pause=True, cancel_requested=False),
            exclusive_owner="mcp:j1", current_task=task, paused=False,
            check_enabled=Mock(),
        )
        task.next_frame = Mock()
        task.is_prep_open = Mock(return_value=False)
        task.ensure_route_panel = Mock()
        task.select_route = Mock()
        task.select_floor = Mock(return_value=False)
        task.goto_station_node = Mock(return_value=True)
        task._labels = Mock(return_value=["终点站"])
        before = {"上行线": 80, "中行线": 90, "下行线": None}
        after = {"上行线": 80, "中行线": 90, "下行线": None}
        task._terminal_records = Mock(return_value=before)
        task._terminal_selected = Mock(return_value=True)
        task._line_is_full = Mock(return_value=True)
        task._benchmark_portraits_match = Mock(return_value=True)
        task._preset_team = Mock(return_value=2)
        task.start_rounds = Mock()
        task._reset_combat_state = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.log_error = Mock()
        task.read_station_timer = Mock(side_effect=["04:58", "04:10", "03:40"])
        task.operate_click = Mock()
        task.sleep = Mock()
        task.leave_station_panels = Mock()
        task.leave_station_if_inside = Mock()
        task.exit_run = Mock()
        task.is_in_team = Mock(return_value=True)
        task.is_route_panel_open = Mock(return_value=False)
        task.read_station_line = Mock(return_value=None)
        task.read_wave = Mock(return_value=None)
        task.wait_until = Mock(side_effect=lambda cond, **kw: any(cond() for _ in range(2)))

        def fake_challenge(lane, baseline, attempt, retries):
            self.assertEqual(lane, "上行线")
            self.assertEqual(baseline, before)
            self.assertTrue(task._prepare_terminal_line())
            task.start_station(12)
            task.combat_once()
            task._sample_timer()
            task._sample_timer()
            return after

        task._challenge_terminal_line = Mock(side_effect=fake_challenge)
        manager = Mock()
        manager.get_all_characters.return_value = self.db["characters"]
        manager_cls = Mock(return_value=manager)
        overrides = {
            "BENCHMARK_PLAN": plan,
            "EXPECTED_ROTATIONS": plan["rotations"],
            "CustomCharManager": manager_cls,
            "arm_benchmark": Mock(side_effect=lambda t, p: setattr(t, "_benchmark_teams", p["teams"])),
            "capture_rotation": Mock(),
            "rotation_receipt": Mock(return_value={
                "sources": plan["teams"]["上行线"], "rotation_id": plan["rotation_id"],
            }),
        }
        with chdir(self.root), patch.dict(task.run.__globals__, overrides):
            with patch.object(host_cls, "ensure_preset_formation") as preset_apply:
                result = task.run()
        task.ensure_route_panel.assert_called_once_with("限时环线")
        task.select_route.assert_called_once_with("限时环线")
        task.select_floor.assert_called_once_with(12)
        task.goto_station_node.assert_called_once_with("限时环线", 12)
        preset_apply.assert_not_called()
        self.assertEqual(result["status"], "measured")
        self.assertTrue(result["no_reset"])
        self.assertFalse(result["reset_performed"])
        self.assertEqual(result["formation_action"], "matched_existing")
        self.assertEqual(result["hud_seconds"], 78)
        self.assertEqual(result["times"], after)

    def test_verify_only_checks_lineup_before_reset_and_before_challenge(self):
        plan = workflow.local_plan(self._run_args(
            formation_policy="verify-only", reset_lane=["upper"],
        ))
        applying = workflow.local_plan(self._run_args(reset_lane=["upper"]))
        self.assertNotEqual(workflow.fingerprint(plan), workflow.fingerprint(applying))
        with self.assertRaisesRegex(ValueError, "outside the challenge plan"):
            workflow.local_plan(self._run_args(
                formation_policy="verify-only", reset_lane=["all"],
            ))

        ns, host, _ = self._load_runtime()
        before = {"上行线": 80, "中行线": 90, "下行线": None}
        cleared = {**before, "上行线": None}
        for matches, reset, fight in (
            ([False], False, False),
            ([True, False], False, False),
            ([True, True, False], True, False),
            ([True, True, True], True, True),
        ):
            with self.subTest(matches=matches):
                task = ns["Task"]()
                task._open_terminal = Mock(return_value=before)
                task._check_bindings = Mock(return_value=self.db["characters"])
                task._benchmark_teams = plan["teams"]
                task._terminal_selected = Mock(return_value=True)
                task._terminal_records = Mock(side_effect=[before, cleared])
                task._line_is_full = Mock(return_value=True)
                task._benchmark_portraits_match = Mock(side_effect=matches)
                task._clear_one = Mock(return_value=cleared)
                task._challenge_terminal_line = Mock(side_effect=RuntimeError("challenge stub"))
                task._formation_actions = {}
                task._reset_done = {}
                task._halves = {"upper": SimpleNamespace()}
                task.clock = Mock()
                task.log_info = Mock()
                with patch.object(host, "ensure_preset_formation") as apply, self.assertRaisesRegex(
                    RuntimeError, "challenge stub" if fight else "verify-only",
                ):
                    task._run_terminal_plan(plan, sound=False)
                apply.assert_not_called()
                self.assertEqual(task._clear_one.call_count, int(reset))
                self.assertEqual(task._challenge_terminal_line.call_count, int(fight))
                if fight:
                    task._challenge_terminal_line.assert_called_once_with("上行线", cleared, 0, 0)

    def test_terminal_explicit_reset_clears_before_applying_preset(self):
        plan = workflow.local_plan(self._run_args(reset_lane=["upper"]))
        plan["unified"] = True
        ns, host_cls, _ = self._load_runtime()
        host_cls._run_terminal = lambda self, records: None
        task = ns["Task"]()
        task.config = {}
        task.frame = object()
        task.sound_config = {"Enable Sound Trigger": False}
        task.sound_action_seq = 0
        task.clock = Mock()
        task.clock.now.side_effect = [10.0, 12.0, 48.0, 50.0, 55.5]
        task.clock.timer.return_value.expired.return_value = True
        task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
        task.chars = [SimpleNamespace(char_id=r["char_id"], impl_id=r["impl_id"]) for r in plan["teams"]["上行线"]]
        host_cls.executor = SimpleNamespace(
            current_job=SimpleNamespace(owner="mcp:j1", ignore_pause=True, cancel_requested=False),
            exclusive_owner="mcp:j1", current_task=task, paused=False,
            check_enabled=Mock(),
        )
        before = {"上行线": 80, "中行线": 90, "下行线": None}
        cleared = {"上行线": None, "中行线": 90, "下行线": None}
        after = {"上行线": 55, "中行线": 90, "下行线": None}
        task.next_frame = Mock()
        task._row_x = 818
        task._active_rows = {"上行线": 354, "中行线": 574, "下行线": 794}
        task.is_prep_open = Mock(return_value=True)
        task._labels = Mock(side_effect=[
            ["终点站"],
            ["终点站"],
            ["是否重置上行线？", "取消", "确认"],
            ["是否重置上行线？", "取消", "确认"],
        ])
        task._terminal_records = Mock(side_effect=[before, before, cleared, cleared, cleared])
        task._terminal_selected = Mock(return_value=True)
        task._line_is_full = Mock(return_value=False)
        task._benchmark_portraits_match = Mock(return_value=False)
        task._preset_team = Mock(return_value=2)
        task.start_rounds = Mock()
        task._reset_combat_state = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.log_error = Mock()
        task.read_station_timer = Mock(side_effect=["04:58", "04:03"])
        task.operate_click = Mock()
        task.sleep = Mock()
        task.leave_station_if_inside = Mock()
        task.exit_run = Mock(side_effect=lambda: setattr(task.is_prep_open, "return_value", False))
        task.is_in_team = Mock(return_value=True)
        task.is_route_panel_open = Mock(return_value=False)
        task.read_station_line = Mock(return_value=None)
        task.read_wave = Mock(return_value=None)
        task.wait_until = Mock(side_effect=lambda cond, **kw: any(cond() for _ in range(2)))
        call_order = []

        def fake_apply(self_obj, *, lines=None):
            call_order.append(("apply_preset", lines))
            task._line_is_full.return_value = True
            return True

        def fake_challenge(lane, baseline, attempt, retries):
            call_order.append(("challenge", baseline))
            task.start_station(12)
            task.combat_once()
            return after

        task._challenge_terminal_line = Mock(side_effect=fake_challenge)
        manager = Mock()
        manager.get_all_characters.return_value = self.db["characters"]
        overrides = {
            "BENCHMARK_PLAN": plan,
            "EXPECTED_ROTATIONS": plan["rotations"],
            "CustomCharManager": Mock(return_value=manager),
            "arm_benchmark": Mock(side_effect=lambda t, p: setattr(t, "_benchmark_teams", p["teams"])),
            "capture_rotation": Mock(),
            "rotation_receipt": Mock(return_value={
                "sources": plan["teams"]["上行线"], "rotation_id": plan["rotation_id"],
            }),
        }
        with chdir(self.root), patch.dict(task.run.__globals__, overrides):
            with patch.object(host_cls, "ensure_preset_formation", fake_apply):
                result = task.run()
        self.assertEqual(call_order[0], ("apply_preset", ("上行线",)))
        self.assertEqual(call_order[1], ("challenge", cleared))
        self.assertTrue(result["reset_performed"])
        self.assertFalse(result["no_reset"])
        self.assertEqual(result["formation_action"], "applied_preset_2")
        self.assertEqual(result["times"], after)

    def test_two_half_single_scans_before_applying_preset(self):
        plan = workflow.local_plan(self._run_args(station=11, preset=2))
        ns, host_cls, _ = self._load_runtime()
        task = ns["Task"]()
        task._mode = "upper"
        task._terminal_line = None
        task._lower_team = None
        task._benchmark_teams = plan["teams"]
        task._formation_actions = {}
        task._avatar_xs = (967, 1102, 1243, 1378)
        task._active_rows = {"上行线": 623, "下行线": 798}
        task._avatar_crop = Mock(side_effect=lambda x, y, r: (x, y))
        task._sample_lower_avatar_slots = Mock(return_value=[1, 2, 3, 4])
        task._line_is_full = Mock(return_value=True)
        task._preset_team = Mock(return_value=2)
        task.next_frame = Mock()

        expected_ids = [row["char_id"] for row in plan["teams"]["上行线"]]
        manager = Mock()
        manager.get_all_characters.return_value = self.db["characters"]
        slot_by_x = {x: cid for x, cid in zip(task._avatar_xs, expected_ids, strict=True)}
        manager.match_feature.side_effect = lambda t, img, target_char=None: (
            slot_by_x[img[0]] == target_char, target_char, 0.99
        )
        with patch.dict(task.ensure_preset_formation.__globals__, CustomCharManager=Mock(return_value=manager)):
            with patch.object(host_cls, "ensure_preset_formation") as apply_mock:
                self.assertTrue(task.ensure_preset_formation(lines=("上行线",)))
        apply_mock.assert_not_called()
        self.assertEqual(task._formation_actions["上行线"], "matched_existing")
        self.assertEqual(task._lower_avatar_slots_before, [1, 2, 3, 4])
        self.assertEqual(task._lower_avatar_slots, [1, 2, 3, 4])

        # Mismatch forces preset application and rechecks lower slots.
        task._formation_actions = {}
        task._sample_lower_avatar_slots = Mock(side_effect=[[1, 2, 3, 4], [1, 2, 4]])
        mismatch_by_x = {x: cid for x, cid in zip(task._avatar_xs, reversed(expected_ids), strict=True)}
        manager.match_feature.side_effect = lambda t, img, target_char=None: (
            mismatch_by_x[img[0]] == target_char, target_char, 0.99
        )
        with patch.dict(task.ensure_preset_formation.__globals__, CustomCharManager=Mock(return_value=manager)):
            with patch.object(host_cls, "ensure_preset_formation", return_value=True) as apply_mock:
                self.assertTrue(task.ensure_preset_formation(lines=("上行线",)))
        apply_mock.assert_called_once_with(lines=("上行线",))
        self.assertEqual(task._formation_actions["上行线"], "applied_preset_2")
        self.assertEqual(task._lower_avatar_slots_before, [1, 2, 3, 4])
        self.assertEqual(task._lower_avatar_slots, [1, 2, 4])

    def test_terminal_mismatch_applies_preset_and_locked_failure_never_resets(self):
        plan = workflow.local_plan(self._run_args())
        ns, host_cls, _ = self._load_runtime()
        task = ns["Task"]()
        task._terminal_line = "上行线"
        task._benchmark_teams = plan["teams"]
        task._formation_actions = {}
        task._current_records = {"上行线": 80, "中行线": None, "下行线": None}
        task._reset_done = {"上行线": False}
        task._preset_team = Mock(return_value=2)
        task._terminal_selected = Mock(return_value=True)
        task._line_is_full = Mock(return_value=True)
        task._benchmark_portraits_match = Mock(return_value=False)
        task._clear_one = Mock()
        task.log_info = Mock()
        ns["CustomCharManager"].return_value.get_all_characters.return_value = self.db["characters"]

        with patch.object(host_cls, "ensure_preset_formation", return_value=False) as apply_mock:
            with self.assertRaisesRegex(RuntimeError, "未执行重置"):
                task._prepare_terminal_line()
        apply_mock.assert_called_once_with(task, lines=("上行线",))
        task._clear_one.assert_not_called()

        with patch.object(host_cls, "ensure_preset_formation", return_value=True) as apply_mock:
            self.assertTrue(task._prepare_terminal_line())
        apply_mock.assert_called_once_with(task, lines=("上行线",))
        self.assertEqual(task._formation_actions["上行线"], "applied_preset_2")

    def test_terminal_all_plan_and_review_receipts(self):
        plan_all = workflow.local_plan(self._run_args(
            scope="all", preset=None, roster=None,
            upper=2, upper_roster=["零", "九原", "浔", "娜娜莉"],
            middle=4, middle_roster=["残虹", "达芙蒂尔", "黑羽", "早雾"],
            lower=3, lower_roster=["妮夏", "曳尔沐", "哈妮娅", "阿德勒"],
        ))
        self.assertEqual(plan_all["mode"], "terminal_all")
        self.assertEqual(len(plan_all["teams"]), 3)
        sources = [row for team in plan_all["teams"].values() for row in team]
        self.assertEqual(len(sources), 12)
        self.assertTrue(rotation_guard.rotation_verified({
            **plan_all, "sources": sources, "rotation_id": plan_all["rotation_id"],
        }))

        # Single-lane no-reset receipt review.
        folder = self.root / "logs/mcp/nr1"
        folder.mkdir(parents=True)
        before = {"上行线": 60, "中行线": 90, "下行线": None}
        plan_one = workflow.local_plan(self._run_args())
        result = {
            "status": "measured", "mode": "lane", "station": 12, "lane": "上行线",
            "upper_team": 2, "middle_team": None, "lower_team": None,
            "version": "1.0.21", "times": before, "hud_first": "04:58", "hud_last": "03:30",
            "hud_sample_count": 10, "sound_actions": 4, "formation_action": "matched_existing",
            "preset": 2, "sources": plan_one["teams"]["上行线"], "rotation_id": plan_one["rotation_id"],
        }
        (folder / "status.json").write_text(
            json.dumps({"run_id": "nr1", "state": "succeeded", "result": result}), encoding="utf8"
        )
        (folder / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=False allow_no_reset=True preset=2\n"
            "00:00:02.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:00:50.000 INFO Task:SEASON_COMBAT=48.000\n"
            f"00:00:51.000 INFO Task:TERMINAL after={before}\n",
            encoding="utf8",
        )
        row = terminal.read_run(folder, {"run_id": "nr1", "state": "succeeded"})
        self.assertTrue(row["no_reset"])
        self.assertEqual(row["lane_sec"], 88)
        self.assertEqual(row["saved_before"], 60)
        self.assertFalse(row["record_updated"])
        self.assertTrue(row["rotation_verified"])
        self.assertTrue(row["qualified"])

        # Auto resume detection without passing --lane.
        resume_args = SimpleNamespace(project=self.root, cli=self.cli, run_id="nr1", lane=None, timeout=60)
        audit = {"scope": "local", "submitted": False, "runs": [{"run_id": "nr1", "state": "succeeded"}]}
        ready = {"idle": True, "mcp_reachable": True, "connection": {"pid": 42}}
        with patch.object(workflow, "mcp", side_effect=[{"run_id": "nr1", "status": "succeeded"}, ready, audit]):
            receipt, rc = workflow.resume(resume_args)
        self.assertEqual(rc, 0)
        self.assertTrue(receipt["accepted"])

        # Reject unexpected change on another lane.
        bad_after = {"上行线": 60, "中行线": 95, "下行线": None}
        result["times"] = bad_after
        (folder / "status.json").write_text(
            json.dumps({"run_id": "nr1", "state": "succeeded", "result": result}), encoding="utf8"
        )
        (folder / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=False allow_no_reset=True preset=2\n"
            "00:00:02.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:00:50.000 INFO Task:SEASON_COMBAT=48.000\n"
            f"00:00:51.000 INFO Task:TERMINAL after={bad_after}\n",
            encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "unexpected lane activity"):
            terminal.read_run(folder, {"run_id": "nr1", "state": "succeeded"})

        # Full three-lane terminal_all receipt review and auto resume detection.
        folder_all = self.root / "logs/mcp/ta1"
        folder_all.mkdir(parents=True)
        after_all = {"上行线": 60, "中行线": 90, "下行线": 110}
        result_all = {
            "status": "terminal_cleared", "mode": "terminal_all", "scope": "all",
            "station": 12, "upper_team": 2, "middle_team": 4, "lower_team": 3,
            "version": "1.0.21", "before": before, "times": after_all,
            "sound_actions": 12, "sources": sources, "rotation_id": plan_all["rotation_id"],
            "lanes": {
                "upper": {"hud_first": "05:00", "hud_last": "03:58",
                          "hud_sample_count": 10, "hud_seconds": 62, "no_reset": True},
                "middle": {"hud_first": "05:00", "hud_last": "03:32",
                           "hud_sample_count": 10, "hud_seconds": 88, "no_reset": True},
                "lower": {"hud_seconds": 110, "no_reset": False},
            },
            "formation_actions": {"上行线": "matched_existing", "中行线": "matched_existing", "下行线": "applied_preset_3"},
            "reset_performed": {"upper": False, "middle": False, "lower": False},
        }
        (folder_all / "status.json").write_text(
            json.dumps({"run_id": "ta1", "state": "succeeded", "result": result_all}), encoding="utf8"
        )
        (folder_all / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
            "00:00:01.000 INFO Task:TERMINAL mode=terminal_all targets=['上行线', '中行线', '下行线'] reset_lanes=[] allow_no_reset=True\n"
            "00:00:02.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:00:50.000 INFO Task:SEASON_COMBAT=48.000\n"
            "00:00:52.000 INFO Task:TERMINAL loaded=中行线\n"
            "00:01:40.000 INFO Task:SEASON_COMBAT=48.000\n"
            "00:01:42.000 INFO Task:TERMINAL loaded=下行线\n"
            "00:02:30.000 INFO Task:SEASON_COMBAT=48.000\n"
            f"00:02:31.000 INFO Task:TERMINAL after={after_all}\n",
            encoding="utf8",
        )
        row_all = terminal.read_run(folder_all, {"run_id": "ta1", "state": "succeeded"})
        self.assertEqual(row_all["mode"], "terminal_all")
        self.assertEqual(row_all["loaded"], ["上行线", "中行线", "下行线"])
        self.assertTrue(row_all["rotation_verified"])
        self.assertTrue(row_all["qualified"])
        self.assertEqual(len(row_all["sources"]), 12)
        resume_all = SimpleNamespace(project=self.root, cli=self.cli, run_id="ta1", lane=None, timeout=60)
        audit_all = {"scope": "local", "submitted": False, "runs": [{"run_id": "ta1", "state": "succeeded"}]}
        with patch.object(workflow, "mcp", side_effect=[{"run_id": "ta1", "status": "succeeded"}, ready, audit_all]):
            receipt_all, rc_all = workflow.resume(resume_all)
        self.assertEqual(rc_all, 0)
        self.assertTrue(receipt_all["accepted"])

        review_args = SimpleNamespace(project=self.root, ids=["ta1"])
        for mutation in ("rotation_id", "impl_id", "missing_hud", "forged_no_reset", "over_time"):
            with self.subTest(mutation=mutation):
                changed = json.loads(json.dumps(result_all))
                if mutation == "rotation_id":
                    changed["rotation_id"] = "0" * 64
                elif mutation == "impl_id":
                    changed["sources"][0]["impl_id"] = "builtin:Wrong"
                elif mutation == "missing_hud":
                    del changed["lanes"]["upper"]["hud_last"]
                elif mutation == "forged_no_reset":
                    changed["lanes"]["upper"] = {"no_reset": False}
                else:
                    changed["lanes"]["upper"].update(hud_last="02:25", hud_seconds=155)
                (folder_all / "status.json").write_text(json.dumps({
                    "run_id": "ta1", "state": "succeeded", "result": changed,
                }), encoding="utf8")

                report, review_rc = terminal.review(review_args, audit_all)
                with patch.object(workflow, "mcp", side_effect=[
                    {"run_id": "ta1", "status": "succeeded"}, ready, audit_all,
                ]):
                    receipt, resume_rc = workflow.resume(resume_all)
                if mutation == "over_time":
                    self.assertEqual((review_rc, resume_rc, receipt["accepted"]), (0, 0, True))
                    self.assertIs(receipt["qualified"], False)
                else:
                    self.assertEqual(report["inspect_ids"], ["ta1"])
                    self.assertEqual((review_rc, resume_rc, receipt["accepted"]), (2, 4, False))

    def test_workflow_run_compiles_single_unified_script_and_monitored_entry(self):
        (self.root / "mcp_focus.py").write_text(
            "from contextlib import nullcontext\ndef monitor(task): return nullcontext()\n",
            encoding="utf8",
        )
        source = SCRIPT.read_text("utf8")
        compile(workflow.monitored_entry(source, self.cli), "run_benchmark.py", "exec")
        args = self._run_args()
        args.expected_pid = 42
        args.expected_latest = "."
        submitted = []

        def fake(_, op, *options):
            if op != "run-task":
                return self._ready()
            text = Path(options[0]).read_text("utf8")
            compile(text, "run_benchmark_bound.py", "exec")
            submitted.append(text)
            return {"run_id": "u123"}

        with patch.object(workflow, "mcp", side_effect=fake):
            preview = workflow.submit(args)
            self.assertFalse(preview["submitted"])
            args.expected_plan = preview["plan_id"]
            args.execute = True
            done = workflow.submit(args)
        self.assertEqual(len(submitted), 1)
        self.assertIn("'unified': True", submitted[0])
        self.assertEqual(done["next"], "resume u123 --lane upper")

    def test_reset_lane_all_and_canonical_order_in_unified_plan(self):
        plan_all_single = workflow.local_plan(self._run_args(reset_lane=["all"]))
        self.assertEqual(plan_all_single["reset_lanes"], ["upper", "middle", "lower"])

        plan_dedup = workflow.local_plan(self._run_args(reset_lane=["lower", "middle", "lower"]))
        self.assertEqual(plan_dedup["reset_lanes"], ["middle", "lower"])

        plan_all_scope = workflow.local_plan(self._run_args(
            scope="all", preset=None, roster=None,
            upper=2, upper_roster=["零", "九原", "浔", "娜娜莉"],
            middle=4, middle_roster=["残虹", "达芙蒂尔", "黑羽", "早雾"],
            lower=3, lower_roster=["妮夏", "曳尔沐", "哈妮娅", "阿德勒"],
            reset_lane=["all"],
        ))
        self.assertEqual(plan_all_scope["reset_lanes"], ["upper", "middle", "lower"])

        with self.assertRaisesRegex(ValueError, "only supported on three-lane"):
            workflow.local_plan(self._run_args(station=11, reset_lane=["all"]))

        with self.assertRaisesRegex(ValueError, "only supported on three-lane"):
            workflow.local_plan(self._run_args(station=11, reset_lane=["upper"]))

    def test_single_lane_upfront_resets_other_lanes_before_challenging(self):
        plan = workflow.local_plan(self._run_args(reset_lane=["all"]))
        plan["unified"] = True
        ns, host_cls, _ = self._load_runtime()
        host_cls._run_terminal = lambda self, records: None
        task = ns["Task"]()
        task.config = {}
        task.frame = object()
        task.sound_config = {"Enable Sound Trigger": False}
        task.sound_action_seq = 0
        task.clock = Mock()
        task.clock.now.side_effect = [10.0, 12.0, 48.0, 50.0, 55.5]
        task.clock.timer.return_value.expired.return_value = True
        task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
        task.chars = [SimpleNamespace(char_id=r["char_id"], impl_id=r["impl_id"]) for r in plan["teams"]["上行线"]]
        host_cls.executor = SimpleNamespace(
            current_job=SimpleNamespace(owner="mcp:j1", ignore_pause=True, cancel_requested=False),
            exclusive_owner="mcp:j1", current_task=task, paused=False,
            check_enabled=Mock(),
        )
        before = {"上行线": None, "中行线": 139, "下行线": 33}
        after_mid = {"上行线": None, "中行线": None, "下行线": 33}
        after_low = {"上行线": None, "中行线": None, "下行线": None}
        after_done = {"上行线": 48, "中行线": None, "下行线": None}
        selected_lane = ["上行线"]
        records_now = [dict(before)]
        call_order = []

        def fake_click(x, y, after_sleep=0):
            # Map row clicks (x=818/1920) to selected lane; ignore reset/confirm clicks.
            if abs(x - 818 / 1920) < 0.01:
                for name, row_y in (("上行线", 354), ("中行线", 574), ("下行线", 794)):
                    if abs(y - row_y / 1080) < 0.01:
                        selected_lane[0] = name
                        call_order.append(("select", name))
                        return
            call_order.append(("click", round(x, 3), round(y, 3)))

        def fake_labels(regions):
            if regions == [(403, 77, 457, 103)]:
                return ["终点站"]
            return [f"是否重置{selected_lane[0]}？", "取消", "确认"]

        def fake_records():
            return dict(records_now[0])

        def fake_clear_one(cur):
            lane = selected_lane[0]
            call_order.append(("clear", lane))
            nxt = after_mid if lane == "中行线" else after_low
            records_now[0] = dict(nxt)
            return dict(nxt)

        def fake_apply(self_obj, *, lines=None):
            call_order.append(("apply_preset", lines))
            task._line_is_full.return_value = True
            return True

        def fake_challenge(lane, baseline, attempt, retries):
            call_order.append(("challenge", lane, dict(baseline)))
            task.start_station(12)
            task.combat_once()
            records_now[0] = dict(after_done)
            return dict(after_done)

        def fake_exit_run():
            self.assertFalse(task._settlement_verified)
            self.assertEqual(task._terminal_line, "上行线")
            call_order.append(("exit_run",))
            task.is_prep_open.return_value = False

        task.next_frame = Mock()
        task._row_x = 818
        task._active_rows = {"上行线": 354, "中行线": 574, "下行线": 794}
        task.is_prep_open = Mock(return_value=True)
        task.is_in_team = Mock(return_value=True)
        task.is_route_panel_open = Mock(return_value=False)
        task.read_station_line = Mock(return_value=None)
        task.read_wave = Mock(return_value=None)
        task.wait_until = Mock(side_effect=lambda cond, **kw: any(cond() for _ in range(2)))
        task.exit_run = Mock(side_effect=fake_exit_run)
        task._settlement_verified = True
        task._labels = Mock(side_effect=fake_labels)
        task._terminal_records = Mock(side_effect=fake_records)
        task._terminal_selected = Mock(side_effect=lambda: selected_lane[0] == task._terminal_line)
        task._line_is_full = Mock(return_value=False)
        task._benchmark_portraits_match = Mock(return_value=False)
        task._preset_team = Mock(return_value=2)
        task.start_rounds = Mock()
        task._reset_combat_state = Mock()
        task.log_info = Mock()
        task.log_warning = Mock()
        task.log_error = Mock()
        task.read_station_timer = Mock(side_effect=["04:58", "04:10"])
        task.operate_click = Mock(side_effect=fake_click)
        task._clear_one = Mock(side_effect=fake_clear_one)
        task.sleep = Mock()
        task.leave_station_if_inside = Mock()
        task._challenge_terminal_line = Mock(side_effect=fake_challenge)

        manager = Mock()
        manager.get_all_characters.return_value = self.db["characters"]
        overrides = {
            "BENCHMARK_PLAN": plan,
            "EXPECTED_ROTATIONS": plan["rotations"],
            "CustomCharManager": Mock(return_value=manager),
            "arm_benchmark": Mock(side_effect=lambda t, p: setattr(t, "_benchmark_teams", p["teams"])),
            "capture_rotation": Mock(),
            "rotation_receipt": Mock(return_value={
                "sources": plan["teams"]["上行线"], "rotation_id": plan["rotation_id"],
            }),
        }
        with chdir(self.root), patch.dict(task.run.__globals__, overrides):
            with patch.object(host_cls, "ensure_preset_formation", fake_apply):
                result = task.run()

        self.assertEqual(
            call_order,
            [
                ("select", "中行线"),
                ("clear", "中行线"),
                ("select", "下行线"),
                ("clear", "下行线"),
                ("select", "上行线"),
                ("apply_preset", ("上行线",)),
                ("challenge", "上行线", after_low),
                ("exit_run",),
            ],
        )
        self.assertTrue(result["reset_performed"])
        self.assertFalse(result["no_reset"])
        self.assertEqual(result["reset_lanes"], ["upper", "middle", "lower"])
        self.assertEqual(result["reset_lanes_performed"], ["middle", "lower"])
        self.assertEqual(result["times"], after_done)
        self.assertIs(result["exited_to_platform"], True)
        self.assertEqual(result["exit_sec"], 5.5)
        self.assertTrue(task._settlement_verified)

    def test_loadout_conflict_message_distinguishes_cross_lane_vs_unreset_target(self):
        body_full = "检测到已通关阵容的弧盘或空幕发生变动\uff0c需进行调整角色或重置该关。"
        btns_full = "调整弧盘或空幕重置并继续挑战"

        class Host:
            _ocr_text = Mock(side_effect=[body_full, btns_full, body_full, btns_full])
            operate_click = Mock()

        ns, _, _ = self._load_runtime(host_cls=Host)

        def trigger(records, reset_done=None):
            Host._ocr_text = Mock(side_effect=[body_full, btns_full, body_full, btns_full])
            Host.operate_click.reset_mock()
            task = ns["Task"]()
            task._terminal_line = "上行线"
            task._current_records = records
            task._reset_done = reset_done or {}
            task._load_miss_count = 1
            task._load_conflict_hits = 0
            errors = []
            task.log_info = Mock()
            task.log_error = errors.append
            task._check_terminal_loadout_conflict()
            with self.assertRaisesRegex(RuntimeError, "^station loadout conflict$"):
                task._check_terminal_loadout_conflict()
            self.assertEqual(Host.operate_click.call_count, 0)
            return errors[0]

        cross_msg = trigger({"上行线": None, "中行线": 139, "下行线": 33})
        self.assertIn("其他路线：中行线、下行线", cross_msg)
        self.assertIn("未点击弹窗重置", cross_msg)
        self.assertIn("未执行重置", cross_msg)

        target_msg = trigger({"上行线": 51, "中行线": None, "下行线": None})
        self.assertIn("终点站未重置开战被拦截", target_msg)
        self.assertIn("未执行重置", target_msg)

        cleared_msg = trigger({"上行线": None, "中行线": None, "下行线": None})
        self.assertNotIn("其他路线", cleared_msg)
        self.assertNotIn("未重置开战被拦截", cleared_msg)
        self.assertIn("未执行重置", cleared_msg)

        already_reset = trigger(
            {"上行线": None, "中行线": 139, "下行线": 33}, {"上行线": True},
        )
        self.assertIn("本轮已重置：上行线", already_reset)
        self.assertIn("未点击弹窗重置", already_reset)
        self.assertNotIn("未执行重置", already_reset)

    def test_terminal_review_reports_actions_before_failed_challenge(self):
        rid = "conflict-after-reset"
        folder = self.root / "logs/mcp" / rid
        folder.mkdir(parents=True)
        before = {"上行线": 51, "中行线": 139, "下行线": None}
        cleared = {**before, "上行线": None}
        (folder / "status.json").write_text(json.dumps({
            "state": "failed", "run_id": rid, "result": None,
        }), encoding="utf8")
        (folder / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=True allow_no_reset=True preset=2\n"
            f"00:00:02.000 INFO Task:TERMINAL cleared={cleared}\n"
            "00:00:03.000 INFO Task:TERMINAL formation=上行线:applying_preset_2\n"
            "00:00:04.000 INFO Task:TERMINAL loadout_conflict=上行线\n",
            encoding="utf8",
        )
        audit = {"scope": "local", "submitted": False, "runs": [{"run_id": rid, "state": "failed"}]}
        args = SimpleNamespace(project=self.root, ids=[rid])
        report, code = terminal.review(args, audit)
        self.assertEqual((code, report["inspect_ids"]), (2, [rid]))
        row = report["runs"][0]
        self.assertEqual(row["cleared_lanes"], ["上行线"])
        self.assertEqual(row["formation_action"], "applying_preset_2")
        self.assertEqual(row["loadout_conflict_lane"], "上行线")
        self.assertEqual(row["loaded"], [])

        resume_args = SimpleNamespace(project=self.root, cli=self.cli, run_id=rid, lane=None, timeout=60)
        ready = {"idle": True, "mcp_reachable": True, "connection": {"pid": 42}}
        with patch.object(workflow, "mcp", side_effect=[
            {"run_id": rid, "status": "failed"}, ready, audit,
        ]):
            resumed, resume_code = workflow.resume(resume_args)
        self.assertEqual((resume_code, resumed["accepted"]), (4, False))
        self.assertEqual(resumed["cleared_lanes"], row["cleared_lanes"])
        self.assertEqual(resumed["loadout_conflict_lane"], row["loadout_conflict_lane"])

    def test_terminal_read_run_supports_upfront_multi_lane_resets(self):
        plan_one = workflow.local_plan(self._run_args(reset_lane=["all"]))
        folder1 = self.root / "logs/mcp/mr1"
        folder1.mkdir(parents=True)
        before1 = {"上行线": None, "中行线": 139, "下行线": 33}
        cleared1 = {"上行线": None, "中行线": None, "下行线": 33}
        cleared2 = {"上行线": None, "中行线": None, "下行线": None}
        after1 = {"上行线": 48, "中行线": None, "下行线": None}
        result1 = {
            "status": "measured", "mode": "lane", "station": 12, "lane": "上行线",
            "upper_team": 2, "middle_team": None, "lower_team": None,
            "version": "1.0.21", "times": after1, "hud_first": "04:58", "hud_last": "04:10",
            "hud_sample_count": 6, "sound_actions": 2, "formation_action": "applied_preset_2",
            "preset": 2, "sources": plan_one["teams"]["上行线"], "rotation_id": plan_one["rotation_id"],
        }
        (folder1 / "status.json").write_text(
            json.dumps({"run_id": "mr1", "state": "succeeded", "result": result1}), encoding="utf8"
        )
        (folder1 / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before1}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=True allow_no_reset=True preset=2 reset_lanes=['上行线', '中行线', '下行线']\n"
            f"00:00:02.000 INFO Task:TERMINAL cleared={cleared1}\n"
            f"00:00:04.000 INFO Task:TERMINAL cleared={cleared2}\n"
            "00:00:06.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:00:54.000 INFO Task:SEASON_COMBAT=48.000\n"
            f"00:00:55.000 INFO Task:TERMINAL after={after1}\n",
            encoding="utf8",
        )
        row1 = terminal.read_run(folder1, {"run_id": "mr1", "state": "succeeded"})
        self.assertEqual(row1["lane_sec"], 48)
        self.assertFalse(row1["no_reset"])
        self.assertEqual(row1["cleared_lanes"], ["中行线", "下行线"])
        self.assertTrue(row1["rotation_verified"])

        # Keep target score (51s) while resetting conflicting middle & lower lanes.
        folder2 = self.root / "logs/mcp/mr2"
        folder2.mkdir(parents=True)
        before2 = {"上行线": 51, "中行线": 139, "下行线": 33}
        cleared2_a = {"上行线": 51, "中行线": None, "下行线": 33}
        cleared2_b = {"上行线": 51, "中行线": None, "下行线": None}
        after2 = {"上行线": 51, "中行线": None, "下行线": None}
        result2 = {
            **result1, "times": after2, "hud_first": "04:58", "hud_last": "04:00",
        }
        (folder2 / "status.json").write_text(
            json.dumps({"run_id": "mr2", "state": "succeeded", "result": result2}), encoding="utf8"
        )
        (folder2 / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before2}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=False allow_no_reset=True preset=2 reset_lanes=['中行线', '下行线']\n"
            f"00:00:02.000 INFO Task:TERMINAL cleared={cleared2_a}\n"
            f"00:00:04.000 INFO Task:TERMINAL cleared={cleared2_b}\n"
            "00:00:06.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:01:04.000 INFO Task:SEASON_COMBAT=58.000\n"
            f"00:01:05.000 INFO Task:TERMINAL after={after2}\n",
            encoding="utf8",
        )
        row2 = terminal.read_run(folder2, {"run_id": "mr2", "state": "succeeded"})
        self.assertTrue(row2["no_reset"])
        self.assertEqual(row2["lane_sec"], 58)
        self.assertEqual(row2["cleared_lanes"], ["中行线", "下行线"])

        # Reject unauthorized reset of another lane.
        folder3 = self.root / "logs/mcp/mr3"
        folder3.mkdir(parents=True)
        (folder3 / "status.json").write_text(
            json.dumps({"run_id": "mr3", "state": "succeeded", "result": result2}), encoding="utf8"
        )
        (folder3 / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before2}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=False allow_no_reset=True preset=2 reset_lanes=['下行线']\n"
            f"00:00:02.000 INFO Task:TERMINAL cleared={cleared2_a}\n"
            f"00:00:04.000 INFO Task:TERMINAL cleared={cleared2_b}\n"
            "00:00:06.000 INFO Task:TERMINAL loaded=上行线\n"
            f"00:01:05.000 INFO Task:TERMINAL after={after2}\n",
            encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "reset affected unexpected lane"):
            terminal.read_run(folder3, {"run_id": "mr3", "state": "succeeded"})

        # Reject unexpected post-reset change on another lane.
        folder4 = self.root / "logs/mcp/mr4"
        folder4.mkdir(parents=True)
        bad_after = {"上行线": 48, "中行线": 99, "下行线": None}
        result4 = {**result1, "times": bad_after}
        (folder4 / "status.json").write_text(
            json.dumps({"run_id": "mr4", "state": "succeeded", "result": result4}), encoding="utf8"
        )
        (folder4 / "run.log").write_text(
            f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before1}\n"
            "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=True allow_no_reset=True preset=2 reset_lanes=['上行线', '中行线', '下行线']\n"
            f"00:00:02.000 INFO Task:TERMINAL cleared={cleared1}\n"
            f"00:00:04.000 INFO Task:TERMINAL cleared={cleared2}\n"
            "00:00:06.000 INFO Task:TERMINAL loaded=上行线\n"
            "00:00:54.000 INFO Task:SEASON_COMBAT=48.000\n"
            f"00:00:55.000 INFO Task:TERMINAL after={bad_after}\n",
            encoding="utf8",
        )
        with self.assertRaisesRegex(ValueError, "unexpected lane activity"):
            terminal.read_run(folder4, {"run_id": "mr4", "state": "succeeded"})

    def test_allow_leave_station_option_and_guard(self):
        plan_default = workflow.local_plan(self._run_args())
        plan_allow = workflow.local_plan(self._run_args(allow_leave_station=True))
        self.assertFalse(plan_default["allow_leave_station"])
        self.assertTrue(plan_allow["allow_leave_station"])
        self.assertNotEqual(
            workflow.fingerprint((42, ".", plan_default)),
            workflow.fingerprint((42, ".", plan_allow)),
        )

        class Host:
            leave_station_if_inside = Mock()

        ns, _, _ = self._load_runtime(host_cls=Host)
        task = ns["Task"]()
        task.read_station_line = Mock(return_value="上行线")
        task.read_wave = Mock(return_value=(1, 1))
        with patch.dict("os.environ", {"OK_NTE_BENCH_ALLOW_LEAVE_STATION": "1"}, clear=False):
            for line, wave in (("上行线", None), (None, (1, 1))):
                with self.subTest(line=line, wave=wave):
                    task.read_station_line.return_value = line
                    task.read_wave.return_value = wave
                    with self.assertRaisesRegex(RuntimeError, "--allow-leave-station"):
                        task.leave_station_if_inside()
                    Host.leave_station_if_inside.assert_not_called()

            task._allow_leave_station = True
            # Still inside station after exit attempt -> fail fast.
            with self.assertRaisesRegex(RuntimeError, "Failed to leave existing station"):
                task.leave_station_if_inside()
            Host.leave_station_if_inside.assert_called_once()

            # Station HUD cleared -> succeeds.
            Host.leave_station_if_inside.reset_mock()
            task.read_station_line.return_value = None
            task.read_wave.return_value = None
            task.leave_station_if_inside()
            Host.leave_station_if_inside.assert_called_once()

    def test_terminal_single_and_all_exit_to_platform_and_fail_fast(self):
        def make_task(plan, clock_vals, *, still_inside=False):
            ns, host_cls, _ = self._load_runtime()
            host_cls._run_terminal = lambda self, records: None
            task = ns["Task"]()
            task.config = {}
            task.frame = object()
            task.sound_config = {"Enable Sound Trigger": False}
            task.sound_action_seq = 0
            task._settlement_verified = True
            task.clock = Mock()
            task.clock.now.side_effect = clock_vals
            task.clock.timer.return_value.expired.return_value = True
            task.skip_sleep_checks = lambda: nullcontext(SimpleNamespace())
            host_cls.executor = SimpleNamespace(
                current_job=SimpleNamespace(owner="mcp:j1", ignore_pause=True, cancel_requested=False),
                exclusive_owner="mcp:j1", current_task=task, paused=False,
                check_enabled=Mock(),
            )
            events = []
            records_now = [{"上行线": None, "中行线": None, "下行线": None}]
            lane_secs = {"上行线": 48, "中行线": 60, "下行线": 52}
            task.next_frame = Mock()
            task._row_x = 818
            task._active_rows = {"上行线": 354, "中行线": 574, "下行线": 794}
            task.is_prep_open = Mock(return_value=True)
            task.is_in_team = Mock(return_value=True)
            task.is_route_panel_open = Mock(return_value=False)
            task.read_station_line = Mock(return_value="上行线" if still_inside else None)
            task.read_wave = Mock(return_value=(1, 1) if still_inside else None)
            task.wait_until = Mock(side_effect=lambda cond, **kw: any(cond() for _ in range(2)))
            task._labels = Mock(return_value=["终点站"])
            task._terminal_records = Mock(side_effect=lambda: dict(records_now[0]))
            task._terminal_selected = Mock(return_value=True)
            task._line_is_full = Mock(return_value=True)
            task._benchmark_portraits_match = Mock(return_value=True)
            task._preset_team = Mock(return_value=2)
            task.start_rounds = Mock()
            task._reset_combat_state = Mock()
            task.log_info = Mock(side_effect=events.append)
            task.log_warning = Mock()
            task.log_error = Mock()
            task.read_station_timer = Mock(return_value="04:50")
            task.leave_station_if_inside = Mock()

            def fake_challenge(lane, baseline, attempt, retries):
                task.chars = [
                    SimpleNamespace(char_id=r["char_id"], impl_id=r["impl_id"])
                    for r in plan["teams"][lane]
                ]
                task.start_station(12)
                task.combat_once()
                nxt = {**records_now[0], lane: lane_secs[lane]}
                records_now[0] = nxt
                return dict(nxt)

            def fake_exit_run():
                self.assertFalse(task._settlement_verified)
                events.append(f"exit_run:{task._terminal_line}")
                if not still_inside:
                    task.is_prep_open.return_value = False

            task._challenge_terminal_line = Mock(side_effect=fake_challenge)
            task.exit_run = Mock(side_effect=fake_exit_run)

            manager = Mock()
            manager.get_all_characters.return_value = self.db["characters"]
            sources = [row for team in plan["teams"].values() for row in team]
            overrides = {
                "BENCHMARK_PLAN": plan,
                "EXPECTED_ROTATIONS": plan["rotations"],
                "CustomCharManager": Mock(return_value=manager),
                "arm_benchmark": Mock(side_effect=lambda t, p: setattr(t, "_benchmark_teams", p["teams"])),
                "capture_rotation": Mock(),
                "rotation_receipt": Mock(return_value={
                    "sources": sources, "rotation_id": plan["rotation_id"],
                }),
            }
            return task, events, overrides

        plan_one = workflow.local_plan(self._run_args())
        plan_one["unified"] = True
        task1, events1, ov1 = make_task(plan_one, [10.0, 12.0, 50.0, 60.0, 64.25])
        with chdir(self.root), patch.dict(task1.run.__globals__, ov1):
            res1 = task1.run()
        self.assertIs(res1["exited_to_platform"], True)
        self.assertEqual(res1["exit_sec"], 4.25)
        self.assertTrue(task1._settlement_verified)
        after_idx = next(i for i, e in enumerate(events1) if e.startswith("TERMINAL after="))
        exit_idx = events1.index("exit_run:上行线")
        self.assertLess(after_idx, exit_idx)
        self.assertIn("EXITED_TO_PLATFORM=True exit_sec=4.25", events1)

        plan_all = workflow.local_plan(self._run_args(
            scope="all", preset=None, roster=None,
            upper=2, upper_roster=["零", "九原", "浔", "娜娜莉"],
            middle=4, middle_roster=["残虹", "达芙蒂尔", "黑羽", "早雾"],
            lower=3, lower_roster=["妮夏", "曳尔沐", "哈妮娅", "阿德勒"],
        ))
        plan_all["unified"] = True
        task_all, events_all, ov_all = make_task(
            plan_all,
            [1.0, 2.0, 40.0, 45.0, 46.0, 90.0, 95.0, 96.0, 140.0, 150.0, 156.5],
        )
        with chdir(self.root), patch.dict(task_all.run.__globals__, ov_all):
            res_all = task_all.run()
        self.assertIs(res_all["exited_to_platform"], True)
        self.assertEqual(res_all["exit_sec"], 6.5)
        self.assertTrue(task_all._settlement_verified)
        self.assertEqual(events_all.count("exit_run:下行线"), 1)
        self.assertLess(
            next(i for i, e in enumerate(events_all) if e.startswith("TERMINAL after=")),
            events_all.index("exit_run:下行线"),
        )

        # Fail-fast when platform HUD is not restored after exit_run().
        task_fail, events_fail, ov_fail = make_task(
            plan_one, [10.0, 12.0, 50.0, 60.0], still_inside=True
        )
        with chdir(self.root), patch.dict(task_fail.run.__globals__, ov_fail):
            with self.assertRaisesRegex(
                RuntimeError, "Return to platform unconfirmed after station clearance"
            ):
                task_fail.run()
        self.assertIn("EXITED_TO_PLATFORM=False", events_fail)
        self.assertTrue(task_fail._settlement_verified)

    def test_terminal_receipt_exited_to_platform_validation(self):
        plan_one = workflow.local_plan(self._run_args())
        plan_all = workflow.local_plan(self._run_args(
            scope="all", preset=None, roster=None,
            upper=2, upper_roster=["零", "九原", "浔", "娜娜莉"],
            middle=4, middle_roster=["残虹", "达芙蒂尔", "黑羽", "早雾"],
            lower=3, lower_roster=["妮夏", "曳尔沐", "哈妮娅", "阿德勒"],
        ))
        sources_all = [row for team in plan_all["teams"].values() for row in team]
        before = {"上行线": None, "中行线": None, "下行线": None}
        after_one = {"上行线": 48, "中行线": None, "下行线": None}
        after_all = {"上行线": 48, "中行线": 60, "下行线": 52}
        ready = {"idle": True, "mcp_reachable": True, "connection": {"pid": 42}}

        def write_lane(rid, extra_result):
            folder = self.root / "logs/mcp" / rid
            folder.mkdir(parents=True, exist_ok=True)
            result = {
                "status": "measured", "mode": "lane", "station": 12, "lane": "上行线",
                "upper_team": 2, "middle_team": None, "lower_team": None,
                "version": "1.0.21", "times": after_one, "hud_first": "04:58", "hud_last": "04:10",
                "hud_sample_count": 6, "sound_actions": 2, "formation_action": "applied_preset_2",
                "preset": 2, "sources": plan_one["teams"]["上行线"], "rotation_id": plan_one["rotation_id"],
                **extra_result,
            }
            (folder / "status.json").write_text(
                json.dumps({"run_id": rid, "state": "succeeded", "result": result}), encoding="utf8"
            )
            (folder / "run.log").write_text(
                f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
                "00:00:01.000 INFO Task:TERMINAL target=上行线 reset=False allow_no_reset=True preset=2\n"
                "00:00:02.000 INFO Task:TERMINAL loaded=上行线\n"
                "00:00:50.000 INFO Task:SEASON_COMBAT=48.000\n"
                f"00:00:51.000 INFO Task:TERMINAL after={after_one}\n",
                encoding="utf8",
            )
            return folder

        def write_all(rid, extra_result):
            folder = self.root / "logs/mcp" / rid
            folder.mkdir(parents=True, exist_ok=True)
            result = {
                "status": "terminal_cleared", "mode": "terminal_all", "scope": "all",
                "station": 12, "upper_team": 2, "middle_team": 4, "lower_team": 3,
                "version": "1.0.21", "before": before, "times": after_all,
                "sound_actions": 6, "sources": sources_all, "rotation_id": plan_all["rotation_id"],
                "lanes": {
                    "upper": {"hud_seconds": 48, "no_reset": False},
                    "middle": {"hud_seconds": 60, "no_reset": False},
                    "lower": {"hud_seconds": 52, "no_reset": False},
                },
                "formation_actions": {"上行线": "applied_preset_2", "中行线": "applied_preset_4", "下行线": "applied_preset_3"},
                "reset_performed": {"upper": False, "middle": False, "lower": False},
                **extra_result,
            }
            (folder / "status.json").write_text(
                json.dumps({"run_id": rid, "state": "succeeded", "result": result}), encoding="utf8"
            )
            (folder / "run.log").write_text(
                f"00:00:00.000 INFO Task:TERMINAL version=1.0.21 before={before}\n"
                "00:00:01.000 INFO Task:TERMINAL mode=terminal_all targets=['上行线', '中行线', '下行线'] reset_lanes=[] allow_no_reset=True\n"
                "00:00:02.000 INFO Task:TERMINAL loaded=上行线\n"
                "00:00:50.000 INFO Task:SEASON_COMBAT=48.000\n"
                "00:00:52.000 INFO Task:TERMINAL loaded=中行线\n"
                "00:01:52.000 INFO Task:SEASON_COMBAT=60.000\n"
                "00:01:54.000 INFO Task:TERMINAL loaded=下行线\n"
                "00:02:46.000 INFO Task:SEASON_COMBAT=52.000\n"
                f"00:02:47.000 INFO Task:TERMINAL after={after_all}\n",
                encoding="utf8",
            )
            return folder

        def check_run(rid, expected_rc_review, expected_rc_resume, expected_accepted):
            audit = {"scope": "local", "submitted": False, "runs": [{"run_id": rid, "state": "succeeded"}]}
            rev_args = SimpleNamespace(project=self.root, ids=[rid])
            report, rev_rc = terminal.review(rev_args, audit)
            self.assertEqual(rev_rc, expected_rc_review)
            self.assertEqual(report["inspect_ids"], [] if expected_rc_review == 0 else [rid])
            res_args = SimpleNamespace(project=self.root, cli=self.cli, run_id=rid, lane=None, timeout=60)
            with patch.object(workflow, "mcp", side_effect=[{"run_id": rid, "status": "succeeded"}, ready, audit]):
                receipt, res_rc = workflow.resume(res_args)
            self.assertEqual(res_rc, expected_rc_resume)
            self.assertIs(receipt["accepted"], expected_accepted)
            return receipt

        # exited_to_platform=True -> accepted.
        write_lane("ex_ok", {"exited_to_platform": True, "exit_sec": 5.5})
        rec_ok = check_run("ex_ok", 0, 0, True)
        self.assertIs(rec_ok["exited_to_platform"], True)
        self.assertEqual(rec_ok["exit_sec"], 5.5)

        # Legacy None/None -> accepted for backward compatibility.
        write_lane("ex_legacy", {})
        rec_leg = check_run("ex_legacy", 0, 0, True)
        self.assertIsNone(rec_leg["exited_to_platform"])
        self.assertIsNone(rec_leg["exit_sec"])

        # Single-lane False -> inspect (rc=2) & not accepted (rc=4).
        write_lane("ex_false", {"exited_to_platform": False, "exit_sec": 10.0})
        check_run("ex_false", 2, 4, False)

        # terminal_all False -> inspect (rc=2) & not accepted (rc=4).
        write_all("ex_all_false", {"exited_to_platform": False, "exit_sec": 10.0})
        check_run("ex_all_false", 2, 4, False)

        # Invalid exit receipt types -> ValueError.
        for bad_idx, bad_payload in enumerate((
            {"exited_to_platform": "yes"},
            {"exit_sec": -1},
            {"exit_sec": True},
            {"exit_sec": float("nan")},
        )):
            rid = f"ex_bad_{bad_idx}"
            folder = write_lane(rid, bad_payload)
            with self.assertRaisesRegex(ValueError, "invalid terminal exit receipt"):
                terminal.read_run(folder, {"run_id": rid, "state": "succeeded"})


if __name__ == "__main__":
    unittest.main()
