"""Inspect a Workshop directory or ZIP without importing its code."""

import argparse
import ast
import json
import keyword
import re
import stat
import zipfile
import zlib
from pathlib import Path

TOTAL = 2 * 1024**2
SOURCE = 512 * 1024
INPUT_ERRORS = (ValueError, OSError, SyntaxError, RecursionError, zipfile.BadZipFile,
                NotImplementedError, EOFError, zlib.error)


def check_member(name, size, strict):
    if strict and (not name or name.startswith(".") or ".." in name
                   or any(c in name for c in "/\\:") or name != name.strip()):
        raise ValueError("expected flat root files")
    limit = 65536 if strict and name == "team.json" else SOURCE
    if size > limit:
        raise ValueError(f"{name} exceeds {limit} bytes")


def read_zip(path, *, strict=True):
    if path.suffix.lower() != ".zip" or path.stat().st_size > TOTAL:
        raise ValueError("expected ZIP up to 2 MiB")
    with zipfile.ZipFile(path) as archive:
        entries = archive.infolist()
        if len(entries) > (5 if strict else 50):
            raise ValueError("too many ZIP members")
        names = set()
        total = 0
        for item in entries:
            name = item.filename
            if name in names or name != item.orig_filename:
                raise ValueError("duplicate or ambiguous member")
            names.add(name)
            if item.flag_bits & 1 or stat.S_ISLNK(item.external_attr >> 16):
                raise ValueError("encrypted member or symlink")
            check_member(name, item.file_size, strict)
            total += item.file_size
            if total > TOTAL:
                raise ValueError("expanded ZIP exceeds 2 MiB")
        return {item.filename: archive.read(item) for item in entries}


def read_directory(path):
    files = {}
    total = 0
    for item in path.iterdir():
        if len(files) >= 5 or item.is_symlink() or not item.is_file():
            raise ValueError("expected at most five regular files")
        check_member(item.name, item.stat().st_size, True)
        with item.open("rb") as stream:
            data = stream.read(SOURCE + 1)
        check_member(item.name, len(data), True)
        total += len(data)
        if total > TOTAL:
            raise ValueError("directory exceeds 2 MiB")
        files[item.name] = data
    return files


def required(obj, field, limit=None):
    value = obj.get(field)
    if not isinstance(value, str) or not value.strip() or (limit and len(value.strip()) > limit):
        raise ValueError(f"invalid {field}")
    return value.strip()


def _members(path):
    return read_directory(path) if path.is_dir() else read_zip(path)


def validate_package(path, *, check_hooks=False):
    return _validate_files(_members(Path(path)), check_hooks)


def _validate_files(files, check_hooks):
    if "team.json" not in files:
        raise ValueError("missing team.json")
    meta = json.loads(files["team.json"].decode("utf8"))
    if not isinstance(meta, dict) or type(meta.get("format_version")) is not int or meta["format_version"] != 1:
        raise ValueError("expected format_version 1")
    required(meta, "author", 64)
    required(meta, "name", 100)
    desc = meta.get("description", "")
    if not isinstance(desc, str) or len(desc.strip()) > 2000:
        raise ValueError("invalid description")
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", required(meta, "version", 32)):
        raise ValueError("expected version major.minor.patch")
    slots = meta.get("slots")
    if not isinstance(slots, list) or not 1 <= len(slots) <= 4:
        raise ValueError("expected 1-4 slots")
    indices = set()
    sources = {}
    for slot in slots:
        index = slot.get("index") if isinstance(slot, dict) else None
        if type(index) is not int or index not in range(4) or index in indices:
            raise ValueError("expected unique slot index 0-3")
        indices.add(index)
        if slot.get("display") is not None:
            display = slot["display"]
            if not isinstance(display, dict):
                raise ValueError("invalid display")
            for locale in ("zh_CN", "en_US"):
                if locale in display:
                    required(display, locale, 100)
        if slot.get("kind") == "builtin":
            if not required(slot, "impl_id").startswith("builtin:"):
                raise ValueError("expected builtin: impl_id")
        elif slot.get("kind") == "external":
            name = required(slot, "file")
            check_member(name, 0, True)
            cls = required(slot, "class_name")
            if not name.lower().endswith(".py") or name in sources:
                raise ValueError("expected unique external .py file")
            if not cls.isidentifier() or keyword.iskeyword(cls):
                raise ValueError("invalid class_name")
            sources[name] = cls
        else:
            raise ValueError("expected builtin or external")
    expected_files = sources.keys() | {"team.json"}
    if files.keys() != expected_files:
        raise ValueError(f"missing or unexpected files: {sorted(files.keys() ^ expected_files)}")
    for name, cls in sources.items():
        source = files[name].decode("utf8")
        tree = ast.parse(source, filename=name)
        compile(tree, name, "exec")
        if not any(isinstance(n, ast.ClassDef) and n.name == cls for n in tree.body):
            raise ValueError(f"{name} missing top-level class {cls}")
        if check_hooks:
            target = next(n for n in tree.body if isinstance(n, ast.ClassDef) and n.name == cls)
            for node in target.body:
                if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                expected = {"describe_role": 1, "combat_plan": 1, "combat_policies": 1,
                            "switch_in_guard": 3}.get(node.name)
                if expected is None:
                    continue
                args = node.args
                if (isinstance(node, ast.AsyncFunctionDef)
                        or len(args.posonlyargs + args.args) != expected
                        or args.vararg or args.kwarg or args.kwonlyargs
                        or any(isinstance(d, ast.Name) and d.id in ("staticmethod", "classmethod")
                               for d in node.decorator_list)):
                    raise ValueError(f"{name}:{node.lineno} invalid Planner hook {node.name}")
    return meta


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--check-hooks", action="store_true", help="Check public Planner signatures")
    parser.add_argument("--against", type=Path, help="Require identical manifest and source bytes")
    args = parser.parse_args(argv)
    try:
        files = _members(args.path)
        meta = _validate_files(files, args.check_hooks)
        if args.against and files != _members(args.against):
            raise ValueError("package contents differ")
        result = {"ok": True, "version": meta["version"]}
    except INPUT_ERRORS as exc:
        result = {"ok": False, "error": str(exc)}
    print(json.dumps(result) if args.json else "OK" if result["ok"] else "ERROR: " + result["error"])
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
