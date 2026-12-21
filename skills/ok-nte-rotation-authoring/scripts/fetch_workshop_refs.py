"""Fetch Workshop references as inert files using the GitHub Git database API."""
import argparse
import json
import os
import re
import stat
import sys
from http.client import HTTPException
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, Request, build_opener

MIB = 1024 * 1024
MAX_TOTAL = 16 * MIB


class FetchError(ValueError):
    """Only use constant messages safe to display."""


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def check_path(path):
    if not isinstance(path, str):
        raise FetchError("invalid path")
    for part in path.split("/"):
        if (
            part in ("", ".", "..")
            or part.endswith((" ", "."))
            or Path(part).is_reserved()
            or re.search(r'[\x00-\x1f<>:"\\|?*]', part)
        ):
            raise FetchError("unsafe path")


def read_response(opener, url, token, limit):
    media = "application/vnd.github.raw+json" if "/git/blobs/" in url else "application/vnd.github+json"
    request = Request(url, headers={"Accept": media})
    if token:
        request.add_unredirected_header("Authorization", "Bearer " + token)
    with opener.open(request, timeout=15) as response:
        size = int(response.headers.get("Content-Length", "-1"))
        if size > limit:
            raise FetchError("response too large")
        data = response.read(limit + 1)
        if len(data) > limit:
            raise FetchError("response too large")
        if size >= 0 and len(data) != size:
            raise FetchError("incomplete response")
        return data


def fetch(args):
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", args.repo, re.ASCII):
        raise ValueError("invalid repository")
    check_path(args.repo)
    check_path(args.ref)
    opener = build_opener(NoRedirect())
    base = f"https://api.github.com/repos/{args.repo}/git/"
    url = base + "trees/" + quote(args.ref, safe="") + "?recursive=1"
    tree = json.loads(read_response(opener, url, args.token, 8 * MIB))
    if tree["truncated"]:
        raise FetchError("incomplete tree")
    blobs = {}
    candidates = {}
    for item in tree["tree"]:
        if item["type"] != "blob" or item["mode"] not in ("100644", "100755"):
            continue
        path = item["path"]
        check_path(path)
        blobs[path] = item["sha"]
        if path.lower().endswith(".zip"):
            label = path
        elif path.split("/")[-1] == "team.json":
            label = path[:-len("team.json")] or "./"
        else:
            continue
        if args.query.casefold() in path.casefold():
            candidates[label] = path
    if not candidates:
        raise FetchError("no matches")
    if args.list:
        for label in sorted(candidates):
            print(label)
        return

    remaining = MAX_TOTAL
    files = {}

    def collect(path, limit):
        nonlocal remaining
        sha = blobs[path]
        if not re.fullmatch("[0-9a-f]{40}", sha) or len(files) >= 100:
            raise ValueError("invalid blob or too many files")
        data = read_response(opener, base + "blobs/" + sha, args.token, min(limit, remaining))
        remaining -= len(data)
        files[path] = data
        return data

    for path in candidates.values():
        if path.lower().endswith(".zip"):
            collect(path, 2 * MIB)
            continue
        manifest = json.loads(collect(path, 65536))
        slots = manifest["slots"]
        if not isinstance(slots, list) or not 1 <= len(slots) <= 4:
            raise ValueError("invalid slots")
        for slot in slots:
            if slot["kind"] == "external":
                name = slot["file"]
                check_path(name)
                if "/" in name or not name.endswith(".py"):
                    raise ValueError("invalid source")
                collect(path[:-len("team.json")] + name, MIB // 2)

    args.dest.mkdir(mode=0o700)
    for path, data in files.items():
        target = args.dest / path
        target.parent.mkdir(parents=True, exist_ok=True)
        with target.open("xb") as stream:
            stream.write(data)
        target.chmod(stat.S_IRUSR)
    print(f"Saved {len(files)} read-only files")


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repo", default="BnanZ0/ok-nte-char-code")
    parser.add_argument("--ref", default="main")
    parser.add_argument("--query", default="")
    parser.add_argument("--token", default=os.getenv("GITHUB_TOKEN"))
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--list", action="store_true")
    mode.add_argument("--dest", type=Path, help="new directory under an existing parent")
    args = parser.parse_args(argv)
    try:
        fetch(args)
    except FetchError as exc:
        print(f"Fetch failed: {exc}", file=sys.stderr)
        return 1
    except HTTPError as exc:
        hint = {
            403: "rate limit or forbidden; set GITHUB_TOKEN or inspect a local mirror/cache",
            404: "repository, ref, or path not found",
        }.get(exc.code, "check repository access and retry")
        print(f"Fetch failed (HTTP {exc.code}): {hint}", file=sys.stderr)
        return 1
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError) as exc:
        print(f"Fetch failed ({type(exc).__name__}). Check ref, matches, limits and destination.",
              file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
