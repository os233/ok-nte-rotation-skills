"""Classify Workshop ZIP files or directories without importing code."""

import ast
import argparse
import json
import re
import sys
from pathlib import Path

from validate_package import INPUT_ERRORS, read_zip

NEW_API = re.compile(r"\bplan\.register\s*\(|def\s+combat_plan\(self\)|self\.register_(?:skill|ultimate|arc)\s*\(")
LEGACY_API = re.compile(
    r"\b(?:planner_action|click_skill_action|click_ultimate_action|click_arc_action)\s*\("
    r"|\bActionIntent\b|\bFollowupStep\b|\bActionReservation\b"
    r"|def\s+combat_intents\s*\("
    r"|def\s+(?:combat_plan|combat_policies|describe_role)\s*\(\s*self\s*,\s*context"
)
INTERNAL = re.compile(
    r"\btask\._\w+|\b_switch_to_char\s*\(|\bdecide_switch\s*\("
    r"|\bsys\.path\b|\bimport\s+time\b"
)
FIXED_AXIS = re.compile(r"\bskip_combat_check\b|\bhas_intro\s*=\s*False|\bdef\s+perform\s*\(")


def classify(path: Path) -> dict:
    files = read_zip(path, strict=False)
    sources = []
    scans = []
    errors = []
    parse_error = False
    meta = {}
    status = "missing"
    for name, data in files.items():
        if name != "team.json" and not name.lower().endswith(".py"):
            continue
        try:
            text = data.decode("utf8")
        except UnicodeDecodeError:
            errors.append(name)
            text = data.decode("utf8", "replace")
        if name == "team.json":
            status = "invalid"
            try:
                value = json.loads(text)
            except ValueError:
                continue
            if isinstance(value, dict) and name not in errors:
                meta = value
                status = "ok"
            continue
        sources.append(text)
        try:
            tree = ast.parse(text)
        except SyntaxError:
            parse_error = True
            scans.append(text)
        else:
            for node in ast.walk(tree):
                if isinstance(node, ast.Constant) and isinstance(node.value, (str, bytes)):
                    node.value = ""
            scans.append(ast.unparse(tree))
    source = "\n".join(scans)
    return {
        "manifest_status": status,
        "parse_error": parse_error,
        "decode_errors": errors,
        "file": path.name,
        "package": meta.get("name", ""),
        "author": meta.get("author", ""),
        "version": meta.get("version", ""),
        "slots": len(meta.get("slots", [])) if isinstance(meta.get("slots"), list) else 0,
        "python_files": len(sources),
        "lines": sum(len(text.splitlines()) for text in sources),
        "new_api": bool(NEW_API.search(source)),
        "legacy_api": bool(LEGACY_API.search(source)),
        "internal_access": bool(INTERNAL.search(source)),
        "fixed_axis": bool(FIXED_AXIS.search(source)),
    }


def collect(paths: list[str]) -> list[Path]:
    archives: list[Path] = []
    for raw in paths:
        path = Path(raw)
        if path.is_dir():
            archives.extend(sorted(path.glob("*.zip")))
        else:
            archives.append(path)
    return sorted(set(archives), key=lambda item: item.name)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("paths", nargs="+", help="ZIP files or directories")
    parser.add_argument("--json", action="store_true", help="emit JSON instead of a table")
    args = parser.parse_args()

    archives = collect(args.paths)
    if not archives:
        print("no archives found", file=sys.stderr)
        return 1

    rows = []
    for archive in archives:
        try:
            rows.append(classify(archive))
        except INPUT_ERRORS as error:
            print(f"cannot read {archive}: {error}", file=sys.stderr)

    code = 1 if not rows else 3 if len(rows) != len(archives) else 0
    if args.json:
        print(json.dumps(rows, indent=2))
        return code

    header = ("archive", "lines", "new", "legacy", "internal", "fixed", "package")
    widths = [len(value) for value in header]
    for row in rows:
        values = (
            row["file"],
            str(row["lines"]),
            "Y" if row["new_api"] else "-",
            "Y" if row["legacy_api"] else "-",
            "Y" if row["internal_access"] else "-",
            "Y" if row["fixed_axis"] else "-",
            str(row["package"]),
        )
        widths = [max(width, len(value)) for width, value in zip(widths, values)]
        row["_values"] = values

    def render(values: tuple[str, ...]) -> str:
        return "  ".join(value.ljust(width) for value, width in zip(values, widths))

    print(render(header))
    for row in rows:
        print(render(row["_values"]))
    print(
        f"\n{len(rows)} archives: "
        f"new={sum(r['new_api'] for r in rows)} "
        f"legacy={sum(r['legacy_api'] for r in rows)} "
        f"internal={sum(r['internal_access'] for r in rows)} "
        f"fixed={sum(r['fixed_axis'] for r in rows)}"
    )
    return code


if __name__ == "__main__":
    sys.exit(main())
