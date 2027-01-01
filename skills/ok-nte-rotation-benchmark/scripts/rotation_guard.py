"""Offline rotation planning and runtime verification, embedded in each submitted task."""

import ast
import hashlib
import json
import re
import sys
from pathlib import Path
from types import CodeType

LANE_NAMES = {"upper": "上行线", "middle": "中行线", "lower": "下行线"}


class MissingPortrait(ValueError):
    """A known target has no character record or saved portrait yet."""


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def rotation_id(plan, sources):
    lane = plan.get("lane")
    target = [plan.get(k) for k in ("mode", "station", "upper_team", "lower_team")]
    return fingerprint((target, LANE_NAMES.get(lane, lane), sources))


def rotation_verified(result):
    rows = result.get("sources")
    count = 8 if result.get("mode") == "full" else 4
    if not isinstance(rows, list) or len(rows) != count:
        return False
    for row in rows:
        if not isinstance(row, dict) or row.get("metadata_error"):
            return False
        for field in ("char_id", "impl_id", "class", "sha256"):
            value = row.get(field)
            if not isinstance(value, str) or value.strip().lower() in ("", "unknown", "basechar"):
                return False
        version = row.get("version")
        if (not row["class"].isidentifier() or not re.fullmatch("[0-9a-f]{64}", row["sha256"])
                or not re.fullmatch(r"(?:builtin|external):[^:\\]+", row["impl_id"])
                or (version is not None and not (
                    isinstance(version, str) and re.fullmatch(r"v?\d+(\.\d+){1,3}", version)
                ))):
            return False
    return (len({row["char_id"] for row in rows}) == count
            and result.get("rotation_id") == rotation_id(result, rows))


def _local_file(root, name):
    path = (root / name).resolve()
    if not path.is_relative_to(root.resolve()) or not path.is_file():
        raise ValueError("missing or unsafe rotation source or portrait")
    return path


def _implementation(project, impl):
    kind, _, stem = impl.partition(":")
    if kind == "builtin" and re.fullmatch(r"\w+", stem):
        root = project / "src/char"
    elif kind == "external" and re.fullmatch(r"(?:[^./:\\]+/)?[^./:\\]+", stem):
        root = project / "user_data/custom_chars/external_chars"
    else:
        raise ValueError("strict benchmark requires a verifiable implementation per slot")
    path = _local_file(root, stem + ".py")
    code = path.read_bytes()
    try:
        tree = ast.parse(code)
    except SyntaxError as error:
        raise ValueError("invalid rotation source") from error
    classes = [node.name for node in tree.body if isinstance(node, ast.ClassDef) and node.bases]
    if len(classes) != 1 or classes[0].lower() in ("basechar", "unknown"):
        raise ValueError("ambiguous or missing rotation class")
    version = None
    manifest = path.with_name("team.json")
    workshop = root / "workshop_installs.json"
    if manifest.is_file():
        version = json.loads(manifest.read_bytes())["version"]
    elif kind == "external" and workshop.is_file():
        for package in json.loads(workshop.read_bytes())["installs"]:
            if package["directory"].lower() != path.parent.name.lower():
                continue
            for original, name in package["files"].items():
                if name.lower() == path.name.lower():
                    digest = hashlib.sha256(code.replace(b"\r\n", b"\n")).hexdigest()
                    if digest != package["hashes"][original]:
                        raise ValueError("workshop source differs from installed version")
                    version = package["version"]
    return path, {"impl_id": impl, "class": classes[0], "version": version,
                  "sha256": hashlib.sha256(code).hexdigest()}


def _portraits(project, character):
    features = character.get("feature_ids")
    if features is None or features == []:
        raise MissingPortrait("missing target portrait features")
    if not isinstance(features, list):
        raise TypeError("invalid target portrait features")
    root = project / "user_data/custom_chars/features"
    hashes = []
    for key in features:
        raw = _local_file(root, key + ".png").read_bytes()
        if not raw:
            raise ValueError("empty portrait feature")
        hashes.append((key, hashlib.sha256(raw).hexdigest()))
    return fingerprint(hashes)


def _select(presets, characters, binding, requested, auto):
    slots = []
    if binding:
        matches = [p["slots"] for p in presets if p["name"] == binding]
        if len(matches) != 1 or len(matches[0]) != 4:
            raise ValueError("binding must name one complete preset")
        slots = matches[0]
    ids = []
    for value in requested or [slot.get("char_id") for slot in slots]:
        found = [c for c, row in characters.items() if value and value in (c, row.get("name"))]
        if requested and value and not found:
            raise MissingPortrait("target character missing; check roster before scanning")
        if len(found) != 1:
            raise ValueError("supply four unambiguous target names or IDs in HUD order")
        ids.append(found[0])
    if len(set(ids)) != 4 or len(ids) != 4:
        raise ValueError("four distinct target characters required; supply roster")
    overrides = {}
    if binding:
        for key, slot in zip(ids, slots, strict=True):
            if slot.get("char_id") and slot["char_id"] != key:
                raise ValueError("bound character differs from target roster")
            if slot.get("impl_id"):
                overrides[key] = slot["impl_id"]
    elif auto:
        # Same exact membership, maximum coverage and first tie as match_team_preset.
        for preset in presets:
            group = preset["slots"]
            if len(group) == 4 and {s["char_id"] for s in group} == set(ids):
                candidate = {s["char_id"]: s["impl_id"] for s in group if s["impl_id"]}
                if len(candidate) > len(overrides):
                    overrides = candidate
    return ids, overrides


def resolve_rotations(project, plan, rosters):
    db = json.loads((project / "user_data/custom_chars/db.json").read_bytes())
    presets, characters = db["team_presets"], db.get("characters", {})
    if any(p.get("is_fixed") is not False for p in presets):
        raise ValueError("fixed team enabled")
    teams, selections, portraits = {}, {}, {}
    for line, requested in rosters.items():
        side = "upper_team" if line == "上行线" else "lower_team"
        key = f"预设队伍{plan.get(side)}战斗轴"
        binding = plan.get("rotations", {}).get(key)
        auto = not binding and db.get("auto_match_team", False)
        if type(auto) is not bool:
            raise ValueError("invalid auto-match setting")
        ids, overrides = _select(presets, characters, binding, requested, auto)
        selections[line] = {"binding": binding, "auto": auto, "overrides": overrides}
        if binding:
            preset = next(p for p in presets if p["name"] == binding)
            selections[line]["preset_id"] = preset.get("id")
            selections[line]["slots"] = preset["slots"]
        teams[line] = []
        for cid in ids:
            char = characters[cid]
            portraits[cid] = _portraits(project, char)
            impl = overrides.get(cid) or char.get("impl_id")
            if not impl:
                raise ValueError("missing implementation for target character")
            _, source = _implementation(project, impl)
            version = plan.get("versions", {}).get(line)
            if version and (cid not in overrides or source["version"] != version):
                raise ValueError("requested version requires four matching non-default sources")
            teams[line].append({"char_id": cid, **source})
    sources = [row for team in teams.values() for row in team]
    digest = rotation_id(plan, sources)
    if not rotation_verified({**plan, "sources": sources, "rotation_id": digest}):
        raise ValueError("incomplete or conflicting rotation evidence")
    return {"teams": teams, "selections": selections, "portraits": portraits, "rotation_id": digest}


def _loaded_source(cls, target):
    path, source = _implementation(Path.cwd(), target["impl_id"])
    module = sys.modules.get(cls.__module__)
    if (not getattr(module, "__file__", None) or Path(module.__file__).resolve() != path
            or cls.__name__ != source["class"] or getattr(module, cls.__name__, None) is not cls
            or {"char_id": target["char_id"], **source} != target):
        raise RuntimeError("loaded implementation differs from preflight")
    # Replacing a file does not reload the class cached by the running service.
    compiled = compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
    body = next(c for c in compiled.co_consts
                if isinstance(c, CodeType) and c.co_name == cls.__name__)
    for method in body.co_consts:
        if not isinstance(method, CodeType) or not method.co_name.isidentifier():
            continue
        live = getattr(cls, method.co_name, None)
        if isinstance(live, property):
            live = live.fget
        if getattr(live, "__code__", None) != method:
            raise RuntimeError("loaded rotation code differs from disk")
    return source


def arm_benchmark(task, plan):
    if not plan or not callable(getattr(task, "_check_station_team", None)):
        raise RuntimeError("use workflow.py and a confirmed preflight")
    from src.char.core.CharFactory import get_char_implementation_class
    from src.char.custom.CustomCharManager import CustomCharManager

    plugin = Path("ok_import/trackless_realm/trackless_realm.py")
    if hashlib.sha256(plugin.read_bytes()).hexdigest() != plan["plugin_sha256"]:
        raise RuntimeError("benchmark plugin changed")
    manager = CustomCharManager()
    selection = manager.get_team_selection()
    if selection["fixed_slots"]:
        raise RuntimeError("fixed team changed")
    characters = manager.get_all_characters()
    for line, team in plan["teams"].items():
        expected = plan["selections"][line]
        ids = [row["char_id"] for row in team]
        if expected["binding"]:
            presets = manager.get_team_presets()
            _, overrides = _select(presets, characters, expected["binding"], ids, False)
            preset = next(p for p in presets if p["name"] == expected["binding"])
            if (preset.get("id") != expected["preset_id"]
                    or preset["slots"] != expected["slots"]):
                raise RuntimeError("runtime preset changed")
        else:
            if selection["auto_match"] != expected["auto"]:
                raise RuntimeError("auto-match changed")
            overrides = manager.match_team_preset(ids) if expected["auto"] else {}
        if overrides != expected["overrides"]:
            raise RuntimeError("runtime binding or auto-match differs from preflight")
        for row in team:
            key = row["char_id"]
            char = characters[key]
            if (_portraits(Path.cwd(), char) != plan["portraits"][key]
                    or (overrides.get(key) or char["impl_id"]) != row["impl_id"]):
                raise RuntimeError("target portraits or default implementation changed")
            cls = get_char_implementation_class(row["impl_id"])
            if cls is None:
                raise RuntimeError("rotation not loaded")
            _loaded_source(cls, row)
    task._benchmark_teams = plan["teams"]
    task._benchmark_sources = {}


def capture_rotation(task, line):
    if task._rotation_line != line or len(task.chars) != 4:
        raise RuntimeError("wrong line or partial benchmark team")
    rows = []
    for char, target in zip(task.chars, task._benchmark_teams[line], strict=True):
        if char.char_id != target["char_id"] or char.impl_id != target["impl_id"]:
            raise RuntimeError("wrong character or rotation")
        rows.append({"char_id": char.char_id, **_loaded_source(type(char), target)})
    task._benchmark_sources[line] = rows


def rotation_receipt(task, plan):
    rows = [row for line in plan["teams"] for row in task._benchmark_sources[line]]
    if not rotation_verified({**plan, "sources": rows}):
        raise RuntimeError("unverified rotation")
    return {"sources": rows, "rotation_id": plan["rotation_id"]}
