"""Preview a Workshop release or create a new local staging directory. No upload."""

import argparse
import hashlib
import io
import json
import re
import zipfile
from pathlib import Path, PureWindowsPath

from validate_package import (
    INPUT_ERRORS,
    TOTAL,
    _members,
    _validate_files,
    check_member,
)

REPO = "https://github.com/os233/ok-nte-rotation-skills"
SKILL = REPO + "/blob/main/skills/ok-nte-rotation-authoring/SKILL.md"
LINKS = (("写轴 Skill", SKILL), ("写轴工具与教程", REPO))


def linked_description(text):
    # Match standalone URLs (including Markdown targets), not a repository prefix.
    urls = {url.rstrip("/.,。") for url in re.findall(r"https?://[^\s<>()]+", text)}
    missing = [f"{label} {url}" for label, url in LINKS if url not in urls]
    return "\n\n".join(part for part in (text.strip(), "\n".join(missing)) if part)


def filename_for(meta, override):
    parts = []
    for slot in sorted(meta["slots"], key=lambda s: s["index"]):
        fallback = (
            Path(slot["file"]).stem
            if slot["kind"] == "external"
            else slot["impl_id"].split(":")[-1]
        )
        parts.append(
            (slot.get("display") or {}).get("en_US", fallback).strip().replace(" ", "")
        )
    name = override or "_".join([*parts, meta["author"], meta["version"]]) + ".zip"
    if (
        not re.fullmatch(r'[^<>:"/\\|?*\x00-\x1f]+\.zip', name)
        or name.startswith((".", " "))
        or PureWindowsPath(name).is_reserved()
        or len(name) > 150
        or len(name.encode("utf8")) > 255
    ):
        raise ValueError("use --filename with a flat, portable .zip filename")
    return name


def catalog_check(path, meta, filename):
    if path is None:
        return "unchecked"
    catalog = json.loads(path.read_text("utf-8-sig"))
    if (
        not isinstance(catalog, dict)
        or catalog.get("format_version") != 1
        or not isinstance(catalog.get("packages"), list)
    ):
        raise ValueError("expected Workshop teams.json")
    same_group = False
    for item in catalog["packages"]:
        if not isinstance(item, dict) or not all(
            isinstance(item.get(k), str)
            for k in ("author", "name", "version", "filename")
        ):
            raise ValueError("invalid catalog entry")
        if (item["author"], item["name"]) == (meta["author"], meta["name"]):
            same_group = True
            if item["version"] == meta["version"]:
                raise ValueError("duplicate author/name/version; bump --version")
        if item["filename"].casefold() == filename.casefold():
            raise ValueError("filename already used; choose a distinct --filename")
    return "existing_group" if same_group else "new_group"


def prepare(args):
    files = _members(args.source)
    meta = _validate_files(files, check_hooks=True)
    original = {key: meta[key] for key in ("name", "author", "version")}
    for key in original:
        value = getattr(args, key)
        meta[key] = (value if value is not None else meta[key]).strip()
        if any(c in meta[key] for c in "\r\n"):
            raise ValueError(f"invalid {key}")
    if args.display:
        slots = sorted(meta["slots"], key=lambda slot: slot["index"])
        if len(args.display) != len(slots):
            raise ValueError(
                "provide one --display ZH=EN per occupied slot, in slot order"
            )
        for slot, pair in zip(slots, args.display, strict=True):
            zh, _, en = pair.partition("=")
            slot["display"] = {
                **(slot.get("display") or {}),
                "zh_CN": zh.strip(),
                "en_US": en.strip(),
            }
    text = (
        args.description_file.read_text("utf-8-sig")
        if args.description_file
        else meta.get("description", "")
    )
    meta["description"] = text.strip() if args.no_links else linked_description(text)
    manifest = (json.dumps(meta, ensure_ascii=False, indent=2) + "\n").encode()
    check_member("team.json", len(manifest), True)
    package = {**files, "team.json": manifest}
    if sum(map(len, package.values())) > TOTAL:
        raise ValueError("package exceeds 2 MiB")
    _validate_files(package, check_hooks=True)
    filename = filename_for(meta, args.filename)
    catalog = catalog_check(args.catalog, meta, filename)
    body = f"## {meta['name']} {meta['version']}\n\n{meta['description']}\n"
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w") as archive:
        for name, data in sorted(package.items()):
            info = zipfile.ZipInfo(name)
            info.create_system = 0
            archive.writestr(info, data, compress_type=zipfile.ZIP_DEFLATED)
    raw = buffer.getvalue()
    if len(raw) > TOTAL:
        raise ValueError("compressed archive exceeds 2 MiB")
    with zipfile.ZipFile(buffer) as archive:
        if {name: archive.read(name) for name in archive.namelist()} != package:
            raise ValueError("archive verification failed")
    if args.out:
        if args.source.is_dir() and args.out.resolve().is_relative_to(
            args.source.resolve()
        ):
            raise ValueError("stage outside the source directory")
        args.out.mkdir(parents=True, exist_ok=False)
        codes = args.out / "codes"
        codes.mkdir()
        dest = codes / filename
        with dest.open("xb") as stream:
            stream.write(raw)
        if dest.read_bytes() != raw:
            raise ValueError("staged ZIP verification failed")
        with (args.out / "pr.md").open("x", encoding="utf8", newline="\n") as stream:
            stream.write(body)
    return {
        "ok": True,
        "submitted": False,
        "staged": bool(args.out),
        "original": original,
        "group_changed": any(meta[k] != original[k] for k in ("name", "author")),
        "catalog": catalog,
        "archive": "codes/" + filename,
        "sha256": hashlib.sha256(raw).hexdigest(),
        "metadata": meta,
        "pr_body": body,
    }


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "source", type=Path, help="validated ZIP or flat source directory"
    )
    parser.add_argument(
        "--name", help="public scheme name; changing it creates a different group"
    )
    parser.add_argument("--author")
    parser.add_argument("--version")
    parser.add_argument(
        "--description-file", type=Path, help="UTF-8 public description"
    )
    parser.add_argument(
        "--display", action="append", metavar="ZH=EN", help="repeat in slot order"
    )
    parser.add_argument(
        "--filename", help="override ZIP filename without renaming the scheme"
    )
    parser.add_argument(
        "--catalog", type=Path, help="check against a local teams.json snapshot"
    )
    parser.add_argument(
        "--no-links", action="store_true", help="do not append Skill/tutorial links"
    )
    parser.add_argument(
        "--out",
        type=Path,
        help="new directory for codes/*.zip and pr.md; default preview",
    )
    args = parser.parse_args(argv)
    try:
        result = prepare(args)
    except INPUT_ERRORS as exc:
        result = {"ok": False, "submitted": False, "error": str(exc)}
    print(json.dumps(result))
    return int(not result["ok"])


if __name__ == "__main__":
    raise SystemExit(main())
