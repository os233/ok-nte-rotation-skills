"""Build a local four-slot database and source tree without importing the host."""

import json


def install_fixture(root):
    base = root / "user_data/custom_chars"
    (base / "features").mkdir(parents=True, exist_ok=True)
    db = {"team_presets": [], "characters": {}, "auto_match_team": False}
    for name, ids in (("A", "ZJHN"), ("B", "ABCD"), ("创生队 零九伊娜自动轴", "ZJIN")):
        slots = []
        for c in ids:
            impl = "external:team/" + c.lower()
            source = base / "external_chars/team" / (c.lower() + ".py")
            source.parent.mkdir(parents=True, exist_ok=True)
            source.write_text(f"class {c}(BaseChar):\n    def act(self): return 1\n")
            source.with_name("team.json").write_text('{"version":"1.0.0"}')
            (base / "features" / (c + ".png")).write_bytes(c.encode())
            db["characters"][c] = {"name": c, "impl_id": impl, "feature_ids": [c]}
            slots.append({"char_id": c, "impl_id": impl})
        db["team_presets"].append({"name": name, "slots": slots, "is_fixed": False})
    (base / "db.json").write_text(json.dumps(db))
    plugin = root / "ok_import/trackless_realm"
    plugin.mkdir(parents=True, exist_ok=True)
    (plugin / "manifest.json").write_text('{"version":"1.0.21"}')
    (plugin / "trackless_realm.py").write_text(
        "class Plugin:\n    def _challenge_terminal_line(self): pass\n"
        "    def _check_station_team(self): pass\n"
        "    def _benchmark_portraits_match(self): pass\n"
    )
    return db
