"""Read-only planning before a preset-based benchmark or loadout-dependent rotation."""

import json

from rotation_guard import MissingPortrait, _portraits


def _profile_candidates(args, targets):
    matches = {name: [] for name in targets}
    if args.profiles is None:
        return matches
    if not args.profiles.is_dir():
        raise ValueError("profile directory not found")
    for path in sorted(args.profiles.glob("*.json")):
        data = json.loads(path.read_text("utf-8-sig"))
        if not isinstance(data, dict) or data.get("schema") != 1:
            continue
        name = data.get("character")
        if name not in matches:
            continue
        pages = data.get("pages")
        verified = data.get("verified")
        if not isinstance(pages, dict) or not isinstance(verified, dict):
            continue
        for field in args.field:
            row = verified.get(field)
            if not isinstance(row, dict) or row.get("value") in (None, ""):
                break
            evidence = row.get("evidence")
            if not isinstance(evidence, list) or not evidence or not set(evidence) <= pages.keys():
                break
        else:
            matches[name].append(path.name)
    return matches


def _loadouts(args, names):
    if any(not field.strip() for field in args.field):
        raise ValueError("empty field name")
    if not args.field:
        if args.profiles or args.for_character or args.current_profile or args.refresh:
            raise ValueError("loadout checks require --field")
        return set(), {}
    targets = set(args.for_character or names)
    refresh = set(args.refresh)
    if not targets <= names or not refresh <= targets:
        raise ValueError("loadout target must be a unique roster name")
    candidates = _profile_candidates(args, targets)
    selected = set(args.current_profile)
    inspect, review = set(), {}
    for name, files in sorted(candidates.items()):
        current = selected.intersection(files)
        if len(current) > 1 or (current and name in refresh):
            raise ValueError("conflicting profile choices")
        if not files or name in refresh:
            inspect.add(name)
        elif not current:
            review[name] = files
        selected -= current
    if selected:
        raise ValueError("current profile does not cover requested character or verified fields")
    return inspect, review


def _detect_terminal_station(project, station):
    import re

    if station is None:
        return True
    plugin = project / "ok_import/trackless_realm/trackless_realm.py"
    if not plugin.is_file():
        return station == 12
    text = plugin.read_text("utf-8-sig")
    match = re.search(r"ROUTE_STATION_COUNT\s*=\s*\{[^}]*ROUTE_SPECIAL\s*:\s*(\d+)", text)
    total = int(match[1]) if match else 12
    has_terminal = bool(
        re.search(r"(?m)^\s*def _run_terminal\(", text)
        and re.search(r"(?m)^\s*def _challenge_terminal_line\(", text)
    )
    return station == total and has_terminal


def _resolve_prepare_teams(args):
    mode = getattr(args, "mode", None)
    scope = getattr(args, "scope", None)
    station = getattr(args, "station", None)
    lane = getattr(args, "lane", None)
    preset = getattr(args, "preset", None)
    roster = getattr(args, "roster", None)
    middle = getattr(args, "middle", None)
    middle_roster = getattr(args, "middle_roster", None)

    if mode == "upper":
        if args.upper is None or not args.upper_roster:
            raise ValueError("upper requires --upper and --upper-roster")
        if args.upper == args.lower:
            raise ValueError("upper and lower presets must differ")
        if args.lower_roster or middle is not None or middle_roster:
            raise ValueError("upper mode does not collect a lower roster")
        return [("upper", args.upper, args.upper_roster)]
    if mode == "full":
        if args.upper is None or not args.upper_roster:
            raise ValueError("full requires --upper and --upper-roster")
        if args.upper == args.lower:
            raise ValueError("upper and lower presets must differ")
        if args.lower is None or not args.lower_roster:
            raise ValueError("full requires --lower and --lower-roster")
        if middle is not None or middle_roster:
            raise ValueError("full mode does not accept middle preset")
        return [("upper", args.upper, args.upper_roster), ("lower", args.lower, args.lower_roster)]

    is_single = (
        mode == "lane"
        or scope == "single"
        or (mode is None and scope is None and (preset is not None or lane is not None or roster is not None))
    )
    if mode == "terminal_all" or (scope == "all" and (middle is not None or middle_roster or _detect_terminal_station(args.project, station))):
        if lane is not None or preset is not None or roster:
            raise ValueError("all-lane preparation does not accept --lane/--preset/--roster")
        teams = [
            ("upper", args.upper, args.upper_roster),
            ("middle", middle, middle_roster),
            ("lower", args.lower, args.lower_roster),
        ]
        presets = [p for _, p, _ in teams]
        if any(p is None for p in presets) or len(set(presets)) != 3:
            raise ValueError("three-lane preparation requires distinct --upper, --middle and --lower")
        if any(not r for _, _, r in teams):
            raise ValueError("three-lane preparation requires --upper-roster, --middle-roster and --lower-roster")
        return teams
    if scope == "all":
        if lane is not None or preset is not None or roster:
            raise ValueError("full preparation does not accept --lane/--preset/--roster")
        if args.upper is None or not args.upper_roster or args.lower is None or not args.lower_roster:
            raise ValueError("full requires --upper, --upper-roster, --lower and --lower-roster")
        if args.upper == args.lower:
            raise ValueError("upper and lower presets must differ")
        return [("upper", args.upper, args.upper_roster), ("lower", args.lower, args.lower_roster)]
    if is_single:
        target_lane = lane or "upper"
        line_preset = getattr(args, target_lane, None)
        if preset is not None and line_preset is not None and preset != line_preset:
            raise ValueError("conflicting preset options for selected lane")
        chosen_preset = preset if preset is not None else line_preset
        if chosen_preset is None:
            raise ValueError("single-lane preparation requires --preset or lane preset")
        line_roster = getattr(args, f"{target_lane}_roster", None)
        if roster and line_roster and list(roster) != list(line_roster):
            raise ValueError("conflicting roster options for selected lane")
        chosen_roster = roster or line_roster
        if not chosen_roster:
            raise ValueError("single-lane preparation requires --roster or lane roster")
        return [(target_lane, chosen_preset, chosen_roster)]
    raise ValueError("specify --mode or unified --station/--scope/--preset options")


def _rosters(args, characters):
    teams = _resolve_prepare_teams(args)
    names = set()
    for line, preset, roster in teams:
        slots, scan = [], []
        for index, value in enumerate(roster, 1):
            found = [row for key, row in characters.items() if value in (key, row.get("name"))]
            if len(found) > 1:
                raise ValueError("ambiguous character name or ID")
            name = found[0]["name"] if found else value
            if (not isinstance(name, str) or not name.strip() or name != name.strip()
                    or name.casefold() == "unknown" or name in names
                    or (not found and value.startswith("char_"))):
                raise ValueError("supply distinct target names or known IDs")
            names.add(name)
            slots.append(name)
            try:
                _portraits(args.project, found[0] if found else {})
            except MissingPortrait:
                scan.append(index)
        yield {"line": line, "preset": preset, "roster": slots, "scan_slots": scan}


def prepare_teams(args):
    db = json.loads((args.project / "user_data/custom_chars/db.json").read_bytes())
    if (not isinstance(db, dict) or not isinstance(db.get("team_presets"), list)
            or not isinstance(db.get("characters"), dict)
            or not all(isinstance(c, dict) for c in db["characters"].values())):
        raise ValueError("invalid character database")
    if any(not isinstance(p, dict) or p.get("is_fixed") is not False for p in db["team_presets"]):
        raise ValueError("benchmark requires fixed team disabled in the character center")
    teams = list(_rosters(args, db["characters"]))
    inspect, review = _loadouts(args, {name for team in teams for name in team["roster"]})
    visits = []
    for team in sorted(teams, key=lambda row: row["preset"] != args.active):
        inspect_slots = [i for i, name in enumerate(team["roster"], 1) if name in inspect]
        team["inspect_slots"] = inspect_slots
        if not team["scan_slots"] and not inspect_slots:
            continue
        actions = [] if team["preset"] == args.active else ["enable"]
        actions.append("verify_active")
        if team["scan_slots"]:
            actions.extend(["scan", "confirm_identity", "rescan_four"])
        if inspect_slots:
            actions.append("inspect_loadout")
        visits.append({**team, "actions": actions})
    next_step = "preflight"
    finish = []
    if review:
        next_step = "review_profiles"
    elif visits:
        next_step = "record_active" if args.active is None else "prepare_teams"
        if args.active is not None:
            if any(v["preset"] != args.active for v in visits):
                finish.append("restore_active")
            finish.extend(["verify_restored", "recheck"])
    return {
        "submitted": False, "next": next_step, "teams": teams, "fields": args.field,
        "review_profiles": review, "visits": visits if next_step == "prepare_teams" else [],
        "restore_to": args.active if next_step == "prepare_teams" else None,
        "finish": finish,
    }
