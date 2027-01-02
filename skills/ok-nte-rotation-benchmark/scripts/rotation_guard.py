"""Offline rotation planning and runtime verification, embedded in each submitted task."""

import ast
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from types import CodeType, FunctionType

LANE_NAMES = {"upper": "上行线", "middle": "中行线", "lower": "下行线"}


class MissingPortrait(ValueError):
    """A known target has no character record or saved portrait yet."""

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.details = dict(details or {})


class RotationResolutionError(ValueError):
    """Lane rotation resolution failed with structured candidate diagnostics."""

    def __init__(self, message, *, details=None):
        super().__init__(message)
        self.details = dict(details or {})


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, allow_nan=False).encode()).hexdigest()


def rotation_id(plan, sources):
    lane = plan.get("lane")
    if plan.get("mode") == "terminal_all" or plan.get("middle_team") is not None:
        target = [plan.get(k) for k in ("mode", "station", "upper_team", "middle_team", "lower_team")]
    else:
        target = [plan.get(k) for k in ("mode", "station", "upper_team", "lower_team")]
    return fingerprint((target, LANE_NAMES.get(lane, lane), sources))


def rotation_verified(result):
    rows = result.get("sources")
    mode = result.get("mode")
    count = 12 if mode == "terminal_all" else (8 if mode == "full" else 4)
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


def _impl_file(project, impl):
    kind, _, stem = impl.partition(":")
    if kind == "builtin" and re.fullmatch(r"\w+", stem):
        root = project / "src/char"
    elif kind == "external" and re.fullmatch(r"(?:[^./:\\]+/)?[^./:\\]+", stem):
        root = project / "user_data/custom_chars/external_chars"
    else:
        raise ValueError("strict benchmark requires a verifiable implementation per slot")
    return kind, root, _local_file(root, stem + ".py")


def _implementation(project, impl):
    kind, root, path = _impl_file(project, impl)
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


def _class_cn_name(cls_node):
    for node in cls_node.body:
        if isinstance(node, ast.Assign):
            if any(isinstance(t, ast.Name) and t.id == "cn_name" for t in node.targets):
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    return node.value.value
        elif isinstance(node, ast.AnnAssign):
            if isinstance(node.target, ast.Name) and node.target.id == "cn_name":
                if isinstance(node.value, ast.Constant) and isinstance(node.value.value, str):
                    return node.value.value
    return None


def _builtin_cn_names(project):
    char_dir = project / "src/char"
    if not char_dir.is_dir():
        return {}
    names = {}
    for path in sorted(char_dir.glob("*.py")):
        try:
            tree = ast.parse(path.read_bytes())
        except (OSError, SyntaxError):
            continue
        for node in tree.body:
            if isinstance(node, ast.ClassDef):
                cn_name = _class_cn_name(node)
                if cn_name:
                    names[node.name] = cn_name
    return names


def _impl_char_id(project, characters, impl, builtin_cn):
    try:
        _, _, path = _impl_file(project, impl)
        tree = ast.parse(path.read_bytes())
    except (OSError, SyntaxError, ValueError):
        return None
    classes = [node for node in tree.body if isinstance(node, ast.ClassDef) and node.bases]
    if len(classes) != 1 or classes[0].name.lower() in ("basechar", "unknown"):
        return None
    cls_node = classes[0]
    cn_name = None
    for base in cls_node.bases:
        if isinstance(base, ast.Name) and base.id in builtin_cn:
            cn_name = builtin_cn[base.id]
            break
    if not cn_name:
        cn_name = _class_cn_name(cls_node)
    if not cn_name:
        return None
    matches = [cid for cid, row in characters.items() if row.get("name") == cn_name]
    return matches[0] if len(matches) == 1 else None


def _configured_lane_binding(project, lane_name):
    config = project / "configs/TracklessRealmTask.json"
    if not config.is_file():
        return None
    try:
        settings = json.loads(config.read_text("utf-8-sig"))
    except (OSError, ValueError):
        return None
    if not isinstance(settings, dict):
        return None
    defaults = {"上行线": 2, "中行线": 3, "下行线": 4}
    team = settings.get(f"{lane_name}预设队伍", defaults.get(lane_name))
    if type(team) is not int or not 1 <= team <= 6:
        return None
    binding = settings.get(f"预设队伍{team}战斗轴")
    if isinstance(binding, str) and binding.strip() and binding.strip() != "未绑定":
        return binding.strip()
    return None


def _resolve_lane_preset_overrides(project, preset, characters, ids, *, explicit, builtin_cn):
    slots = preset.get("slots")
    if (not isinstance(slots, list) or len(slots) != 4
            or any(not isinstance(s, dict) or not s.get("impl_id") for s in slots)):
        if explicit:
            raise ValueError("binding must name one complete preset")
        return None
    target_set = set(ids)
    resolved = []
    for slot in slots:
        raw_cid = slot.get("char_id")
        if raw_cid:
            if raw_cid not in characters or raw_cid not in target_set:
                if explicit:
                    raise RotationResolutionError(
                        "rotation preset characters differ from target roster",
                        details={"preset": preset.get("name"), "slot_char_id": raw_cid},
                    )
                return None
            resolved.append(raw_cid)
        else:
            resolved.append(_impl_char_id(project, characters, slot["impl_id"], builtin_cn))
    if all(resolved) and len(set(resolved)) == 4:
        if set(resolved) != target_set:
            if explicit:
                raise RotationResolutionError(
                    "rotation preset characters differ from target roster",
                    details={"preset": preset.get("name")},
                )
            return None
        return {cid: slot["impl_id"] for cid, slot in zip(resolved, slots, strict=True)}
    if not explicit:
        return None
    for expected_cid, slot, parsed_cid in zip(ids, slots, resolved, strict=True):
        if slot.get("char_id") and slot["char_id"] != expected_cid:
            raise RotationResolutionError(
                "bound character differs from target roster",
                details={"preset": preset.get("name")},
            )
        if parsed_cid and parsed_cid not in target_set:
            raise RotationResolutionError(
                "rotation preset characters differ from target roster",
                details={"preset": preset.get("name")},
            )
    return {cid: slot["impl_id"] for cid, slot in zip(ids, slots, strict=True)}


def _validate_lane_overrides(project, ids, overrides, characters, version):
    for cid in ids:
        impl = overrides.get(cid) or characters[cid].get("impl_id")
        if not impl:
            return False, "missing implementation for target character"
        try:
            _, source = _implementation(project, impl)
        except (OSError, ValueError, KeyError, TypeError) as exc:
            return False, str(exc)
        if version and (cid not in overrides or source["version"] != version):
            return False, "requested version requires four matching non-default sources"
    return True, None


def _resolve_lane_selection(
    project, presets, characters, line, ids, *, auto, version, requested_binding
):
    builtin_cn = _builtin_cn_names(project)
    if requested_binding is not None:
        matches = [p for p in presets if p.get("name") == requested_binding]
        if (len(matches) != 1 or not isinstance(matches[0].get("slots"), list)
                or len(matches[0]["slots"]) != 4):
            raise ValueError("binding must name one complete preset")
        preset = matches[0]
        overrides = _resolve_lane_preset_overrides(
            project, preset, characters, ids, explicit=True, builtin_cn=builtin_cn
        )
        for cid in ids:
            impl = overrides.get(cid) or characters[cid].get("impl_id")
            if not impl:
                raise ValueError("missing implementation for target character")
            _, source = _implementation(project, impl)
            if version and (cid not in overrides or source["version"] != version):
                raise ValueError("requested version requires four matching non-default sources")
        return requested_binding, False, overrides, preset, True, "explicit_rotation"

    _, host_overrides = _select(presets, characters, None, ids, auto)
    ok, reason = _validate_lane_overrides(project, ids, host_overrides, characters, version)
    if ok:
        resolution = "host_auto_match" if auto and host_overrides else "character_defaults"
        return None, auto, host_overrides, None, False, resolution

    matched = []
    for preset in presets:
        overrides = _resolve_lane_preset_overrides(
            project, preset, characters, ids, explicit=False, builtin_cn=builtin_cn
        )
        if not overrides:
            continue
        candidate_ok, _ = _validate_lane_overrides(project, ids, overrides, characters, version)
        if candidate_ok:
            matched.append((preset, overrides))
    configured = _configured_lane_binding(project, line)
    if len(matched) == 1:
        preset, overrides = matched[0]
        return preset["name"], False, overrides, preset, True, "auto_preset_match"
    if len(matched) > 1:
        if configured:
            chosen = [(p, ov) for p, ov in matched if p.get("name") == configured]
            if len(chosen) == 1:
                preset, overrides = chosen[0]
                return preset["name"], False, overrides, preset, True, "auto_configured_lane_preset"
        raise RotationResolutionError(
            "multiple matching rotation presets found; pass --rotation",
            details={
                "candidates": [p["name"] for p, _ in matched],
                "auto_match_team": auto,
                "configured_lane_binding": configured,
                "hint": "Pass --rotation <preset name> to select one preset in memory without editing db.json.",
            },
        )
    missing_defaults = [cid for cid in ids if not characters[cid].get("impl_id")]
    raise RotationResolutionError(
        reason,
        details={
            "candidates": [],
            "auto_match_team": auto,
            "configured_lane_binding": configured,
            "missing_defaults": missing_defaults,
            "hint": "No unique matching rotation preset found; verify installed presets, default implementations, or pass --rotation.",
        },
    )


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


def _resolve_unified_line_selection(
    project, presets, characters, line, team_num, ids, *, auto, version,
    requested_binding, configured_binding, builtin_cn,
):
    binding_key = f"预设队伍{team_num}战斗轴"
    if requested_binding is not None:
        matches = [p for p in presets if p.get("name") == requested_binding]
        if (len(matches) != 1 or not isinstance(matches[0].get("slots"), list)
                or len(matches[0]["slots"]) != 4):
            raise ValueError("binding must name one complete preset")
        preset = matches[0]
        overrides = _resolve_lane_preset_overrides(
            project, preset, characters, ids, explicit=True, builtin_cn=builtin_cn
        )
        for cid in ids:
            impl = overrides.get(cid) or characters[cid].get("impl_id")
            if not impl:
                raise ValueError("missing implementation for target character")
            _, source = _implementation(project, impl)
            if version and (cid not in overrides or source["version"] != version):
                raise ValueError("requested version requires four matching non-default sources")
        return requested_binding, False, overrides, preset, True, "explicit_rotation", None

    if configured_binding:
        matches = [p for p in presets if p.get("name") == configured_binding]
        if (len(matches) != 1 or not isinstance(matches[0].get("slots"), list)
                or len(matches[0]["slots"]) != 4):
            raise RotationResolutionError(
                "configured preset binding missing or incomplete",
                details={"line": line, "preset": team_num, "binding": configured_binding},
            )
        preset = matches[0]
        overrides = _resolve_lane_preset_overrides(
            project, preset, characters, ids, explicit=False, builtin_cn=builtin_cn
        )
        if not overrides:
            overrides = _resolve_lane_preset_overrides(
                project, preset, characters, ids, explicit=True, builtin_cn=builtin_cn
            )
        if not overrides:
            raise RotationResolutionError(
                "configured preset binding differs from target roster",
                details={"line": line, "preset": team_num, "binding": configured_binding},
            )
        ok, reason = _validate_lane_overrides(project, ids, overrides, characters, version)
        if not ok:
            raise RotationResolutionError(
                reason,
                details={"line": line, "preset": team_num, "binding": configured_binding},
            )
        exact_slots = all(
            slot.get("char_id") == cid for slot, cid in zip(preset["slots"], ids, strict=True)
        )
        native = (binding_key, configured_binding) if exact_slots else None
        return (
            configured_binding,
            False,
            overrides,
            preset,
            not exact_slots,
            "configured_preset_binding",
            native,
        )

    if auto:
        _, host_overrides = _select(presets, characters, None, ids, True)
        if len(host_overrides) == 4:
            ok, _ = _validate_lane_overrides(project, ids, host_overrides, characters, version)
            if ok:
                return None, True, host_overrides, None, False, "host_auto_match", None

    matched = []
    for preset in presets:
        overrides = _resolve_lane_preset_overrides(
            project, preset, characters, ids, explicit=False, builtin_cn=builtin_cn
        )
        if not overrides:
            continue
        candidate_ok, _ = _validate_lane_overrides(project, ids, overrides, characters, version)
        if candidate_ok:
            matched.append((preset, overrides))
    if len(matched) == 1:
        preset, overrides = matched[0]
        return preset["name"], False, overrides, preset, True, "auto_preset_match", None
    if len(matched) > 1:
        raise RotationResolutionError(
            "multiple matching rotation presets found; pass --rotation",
            details={
                "line": line,
                "preset": team_num,
                "candidates": [p["name"] for p, _ in matched],
                "auto_match_team": auto,
                "hint": "Pass --rotation <preset name> to select one preset in memory without editing db.json.",
            },
        )

    ok, reason = _validate_lane_overrides(project, ids, {}, characters, version)
    if ok:
        return None, auto, {}, None, False, "character_defaults", None
    missing_defaults = [cid for cid in ids if not characters[cid].get("impl_id")]
    raise RotationResolutionError(
        reason,
        details={
            "line": line,
            "preset": team_num,
            "candidates": [],
            "auto_match_team": auto,
            "missing_defaults": missing_defaults,
            "hint": "No unique matching rotation preset found; verify installed presets, default implementations, or pass --rotation.",
        },
    )


def resolve_unified_rotations(project, plan, rosters):
    db = json.loads((project / "user_data/custom_chars/db.json").read_bytes())
    presets, characters = db["team_presets"], db.get("characters", {})
    if any(p.get("is_fixed") is not False for p in presets):
        raise ValueError("fixed team enabled")
    auto = db.get("auto_match_team", False)
    if type(auto) is not bool:
        raise ValueError("invalid auto-match setting")
    cfg_path = project / "configs/TracklessRealmTask.json"
    cfg = json.loads(cfg_path.read_text("utf-8-sig")) if cfg_path.is_file() else {}
    if not isinstance(cfg, dict):
        raise ValueError("invalid trackless configuration")
    builtin_cn = _builtin_cn_names(project)
    teams, selections, portraits, native_rotations = {}, {}, {}, {}
    seen_all = set()
    requested_bindings = plan.get("requested_rotations") or {}
    line_presets = plan["presets"]

    for line, requested in rosters.items():
        team_num = line_presets[line]
        binding_key = f"预设队伍{team_num}战斗轴"
        raw_cfg_binding = cfg.get(binding_key, "未绑定")
        configured_binding = (
            raw_cfg_binding.strip()
            if isinstance(raw_cfg_binding, str) and raw_cfg_binding.strip() not in ("", "未绑定")
            else None
        )
        req_binding = requested_bindings.get(line)
        if not requested:
            derive_name = req_binding or configured_binding
            if not derive_name:
                raise ValueError("supply four unambiguous target names or IDs in HUD order")
            matches = [p for p in presets if p.get("name") == derive_name]
            if (len(matches) != 1 or not isinstance(matches[0].get("slots"), list)
                    or len(matches[0]["slots"]) != 4
                    or any(not s.get("char_id") for s in matches[0]["slots"])):
                raise ValueError("supply four unambiguous target names or IDs in HUD order")
            requested = [s["char_id"] for s in matches[0]["slots"]]

        ids = []
        missing_slots = []
        for idx, value in enumerate(requested, 1):
            found = [c for c, row in characters.items() if value and value in (c, row.get("name"))]
            if not found:
                missing_slots.append({"slot": idx, "target": value, "reason": "missing_character"})
                continue
            if len(found) > 1:
                raise ValueError("supply four unambiguous target names or IDs in HUD order")
            cid = found[0]
            try:
                portraits[cid] = _portraits(project, characters[cid])
            except MissingPortrait:
                missing_slots.append({"slot": idx, "target": characters[cid].get("name") or value, "reason": "missing_portrait"})
            ids.append(cid)
        if missing_slots:
            raise MissingPortrait(
                "missing target portrait features; run prepare to scan",
                details={
                    "line": line,
                    "preset": team_num,
                    "roster": list(requested),
                    "missing_slots": missing_slots,
                },
            )
        if len(ids) != 4 or len(set(ids)) != 4:
            raise ValueError("four distinct target characters required; supply roster")
        if seen_all.intersection(ids):
            raise ValueError("distinct characters required across all challenged lines")
        seen_all.update(ids)

        version = plan.get("versions", {}).get(line)
        binding, selected_auto, overrides, preset, in_memory, resolution, native = (
            _resolve_unified_line_selection(
                project, presets, characters, line, team_num, ids,
                auto=auto, version=version,
                requested_binding=req_binding,
                configured_binding=configured_binding,
                builtin_cn=builtin_cn,
            )
        )
        if native is not None:
            native_rotations[native[0]] = native[1]
        elif in_memory:
            native_rotations[binding_key] = "未绑定"
        selections[line] = {
            "binding": binding,
            "auto": selected_auto,
            "overrides": overrides,
            "in_memory": in_memory,
            "resolution": resolution,
        }
        if binding:
            selections[line]["preset_id"] = preset.get("id")
            selections[line]["slots"] = preset["slots"]
        teams[line] = []
        for cid in ids:
            char = characters[cid]
            impl = overrides.get(cid) or char.get("impl_id")
            if not impl:
                raise ValueError("missing implementation for target character")
            _, source = _implementation(project, impl)
            if version and (cid not in overrides or source["version"] != version):
                raise ValueError("requested version requires four matching non-default sources")
            teams[line].append({"char_id": cid, **source})
    sources = [row for team in teams.values() for row in team]
    digest = rotation_id(plan, sources)
    if not rotation_verified({**plan, "sources": sources, "rotation_id": digest}):
        raise ValueError("incomplete or conflicting rotation evidence")
    return {
        "teams": teams,
        "selections": selections,
        "portraits": portraits,
        "rotations": native_rotations,
        "rotation_id": digest,
    }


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
        if plan.get("mode") == "lane":
            ids, _ = _select(presets, characters, None, requested, auto)
            binding, selected_auto, overrides, preset, in_memory, resolution = (
                _resolve_lane_selection(
                    project, presets, characters, line, ids,
                    auto=auto,
                    version=plan.get("versions", {}).get(line),
                    requested_binding=plan.get("lane_rotation"),
                )
            )
            selections[line] = {
                "binding": binding,
                "auto": selected_auto,
                "overrides": overrides,
                "in_memory": in_memory,
                "resolution": resolution,
            }
            if binding:
                selections[line]["preset_id"] = preset.get("id")
                selections[line]["slots"] = preset["slots"]
        else:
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


def _nested_code(code):
    for item in code.co_consts:
        if isinstance(item, CodeType):
            yield item
            yield from _nested_code(item)


def _hook_target(live):
    """Accept only the host's own invoke code and the function it actually calls."""
    host = sys.modules.get("src.combat.planner.compatibility")
    path = (Path.cwd() / "src/combat/planner/compatibility.py").resolve()
    if (not getattr(host, "__file__", None) or Path(host.__file__).resolve() != path
            or live.__globals__ is not vars(host)
            or Path(live.__code__.co_filename).resolve() != path):
        return None
    code = live.__code__
    if code.co_qualname == "legacy_context_hook.<locals>.invoke":
        factory, target = vars(host).get("legacy_context_hook"), "method"
    elif code.co_qualname == "adapt_character_hooks.<locals>.adapt.<locals>.invoke":
        factory, target = vars(host).get("adapt_character_hooks"), "original"
    else:
        return None
    if (not isinstance(factory, FunctionType) or factory.__globals__ is not vars(host)
            or not any(item is code for item in _nested_code(factory.__code__))):
        return None
    compiled = compile(path.read_bytes(), str(path), "exec", dont_inherit=True)
    if not any(item.co_qualname == code.co_qualname and item == code
               for item in _nested_code(compiled)):
        return None
    cells = dict(zip(code.co_freevars, live.__closure__, strict=True))
    original = live.__wrapped__
    if (not isinstance(original, FunctionType) or hasattr(original, "__wrapped__")
            or target not in cells or cells[target].cell_contents is not original):
        return None
    return original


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
        live = vars(cls).get(method.co_name)
        if method.co_name in ("combat_plan", "combat_policies", "switch_in_guard"):
            if isinstance(live, FunctionType) and hasattr(live, "__wrapped__"):
                live = _hook_target(live)
        elif isinstance(live, property):
            live = live.fget
        elif isinstance(live, (staticmethod, classmethod)):
            live = live.__func__
        if (not isinstance(live, FunctionType) or live.__globals__ is not vars(module)
                or live.__module__ != cls.__module__
                or Path(live.__code__.co_filename).resolve() != path
                or live.__code__ != method):
            raise RuntimeError("loaded rotation code differs from disk")
    return source


def benchmark_setting(key, default, low, high, convert=int):
    name = "OK_NTE_BENCH_" + key
    raw = os.getenv(name, str(default))
    message = f"{name} must be {convert.__name__} in [{low}, {high}]"
    try:
        value = convert(raw)
    except ValueError:
        raise ValueError(message) from None
    if not low <= value <= high:
        raise ValueError(message)
    return value


def half_presets(mode, plan, expected, stations, first_team, last_team):
    """Resolve this task's defaults without changing the shared server environment."""
    if plan is None and expected is None:
        defaults = (12, 1, None) if mode == "upper" else (12, 3, 2)
    else:
        if not isinstance(plan, dict) or plan.get("mode") != mode:
            raise ValueError("Entry mode differs from submitted plan")
        defaults = (plan.get("station"), plan.get("upper_team"), plan.get("lower_team"))
        if (defaults != expected or "lower_team" not in plan
                or any(type(n) is not int for n in defaults[:2])
                or (defaults[2] is not None and type(defaults[2]) is not int)
                or (mode == "full" and defaults[2] is None)):
            raise ValueError("Invalid station or team in submitted plan")
        if os.getenv("OK_NTE_BENCH_ALLOW_LEAVE_STATION", "0") != "0":
            raise ValueError("Guarded submission cannot abandon an existing challenge")
        if mode == "upper" and os.getenv("OK_NTE_BENCH_EXIT_AFTER_UPPER", "1") != "1":
            raise ValueError("Guarded submission requires automatic exit")

    station = benchmark_setting("STATION", defaults[0], 1, stations)
    upper = benchmark_setting("UPPER_TEAM", defaults[1], first_team, last_team)
    lower = defaults[2]
    configured = os.getenv("OK_NTE_BENCH_LOWER_TEAM")
    if mode == "upper" and configured is not None and not configured.strip():
        lower = None
    elif lower is not None or configured is not None:
        lower = benchmark_setting("LOWER_TEAM", lower, first_team, last_team)
    if upper == lower:
        raise ValueError("OK_NTE_BENCH_LOWER_TEAM must differ from upper")
    if expected is not None and (station, upper, lower) != expected:
        raise ValueError("MCP station or team differs from submitted plan")
    return station, upper, lower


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
    builtin_cn = None
    in_memory_overrides = {}
    for line, team in plan["teams"].items():
        expected = plan["selections"][line]
        ids = [row["char_id"] for row in team]
        if expected["binding"]:
            presets = manager.get_team_presets()
            if expected.get("in_memory"):
                matches = [p for p in presets if p.get("name") == expected["binding"]]
                if len(matches) != 1:
                    raise RuntimeError("runtime preset changed")
                preset = matches[0]
                if (preset.get("id") != expected["preset_id"]
                        or preset["slots"] != expected["slots"]):
                    raise RuntimeError("runtime preset changed")
                if builtin_cn is None:
                    builtin_cn = _builtin_cn_names(Path.cwd())
                overrides = _resolve_lane_preset_overrides(
                    Path.cwd(), preset, characters, ids,
                    explicit=(expected.get("resolution") in ("explicit_rotation", "configured_preset_binding")),
                    builtin_cn=builtin_cn,
                )
                if not overrides:
                    raise RuntimeError("runtime preset changed")
                in_memory_overrides[line] = dict(overrides)
            else:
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
    task._benchmark_overrides = in_memory_overrides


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
