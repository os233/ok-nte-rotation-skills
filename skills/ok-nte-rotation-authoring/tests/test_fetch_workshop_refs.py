import io
import json
import os
import stat
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import fetch_workshop_refs as refs


def response(data, size=None):
    stream = io.BytesIO(data if isinstance(data, bytes) else json.dumps(data).encode())
    stream.headers = {} if size is None else {"Content-Length": str(size)}
    return stream


def listing(*paths):
    return response({"truncated": False, "tree": [
        {"path": path, "type": "blob", "mode": "100644", "sha": "a" * 40}
        for path in paths
    ]})


class FetchTests(unittest.TestCase):
    def setUp(self):
        self.open = self.enterContext(patch.object(refs, "build_opener")).return_value.open
        self.dest = Path(self.enterContext(tempfile.TemporaryDirectory())) / "refs"
        self.out = self.enterContext(redirect_stdout(io.StringIO()))
        self.err = self.enterContext(redirect_stderr(io.StringIO()))
        self.download = ["--dest", str(self.dest)]

    def test_list(self):
        self.open.return_value = listing("Zero.zip", "team/team.json", "other.py")
        self.assertEqual(refs.main(["--list"]), 0)
        self.assertEqual(self.out.getvalue().splitlines(), ["Zero.zip", "team/"])
        self.assertEqual(self.open.call_count, 1)
        self.assertTrue(self.open.call_args.args[0].full_url.endswith(
            "/BnanZ0/ok-nte-char-code/git/trees/main?recursive=1"))

    def test_http_errors(self):
        from urllib.error import HTTPError

        for code, hint in (
            (403, "rate limit or forbidden; set GITHUB_TOKEN or inspect a local mirror/cache"),
            (404, "repository, ref, or path not found"),
        ):
            with self.subTest(code=code), redirect_stderr(io.StringIO()) as err:
                self.open.side_effect = HTTPError("secret", code, "secret", {}, io.BytesIO(b"secret"))
                self.assertEqual(refs.main(["--list", "--token", "secret"]), 1)
                self.assertIn(hint, err.getvalue())
                self.assertNotIn("secret", err.getvalue() + self.out.getvalue())

    def test_filter_and_token(self):
        self.open.return_value = listing("Zero.zip", "Iroi.zip")
        with patch.dict(os.environ, GITHUB_TOKEN="secret"):
            self.assertEqual(refs.main(["--list", "--query", "zer", "--repo", "a/b",
                                        "--ref", "fix/v1"]), 0)
        req = self.open.call_args.args[0]
        self.assertIn("/a/b/git/trees/fix%2Fv1?", req.full_url)
        self.assertEqual(req.get_header("Authorization"), "Bearer secret")
        self.assertNotIn("secret", req.full_url + self.out.getvalue() + self.err.getvalue())
        self.assertEqual(self.out.getvalue(), "Zero.zip\n")
        self.assertEqual(self.open.call_args.kwargs["timeout"], 15)

    def test_download_only_declared_sources_and_zip(self):
        source = b"raise AssertionError()"
        self.open.side_effect = [
            listing("a.zip", "b/team.json", "b/x.py", "b/other.py"),
            response(b"opaque"), response({"slots": [{"kind": "external", "file": "x.py"}]}),
            response(source)]
        self.assertEqual(refs.main(self.download), 0)
        self.assertEqual((self.dest / "a.zip").read_bytes(), b"opaque")
        self.assertEqual((self.dest / "b/x.py").read_bytes(), source)
        self.assertTrue((self.dest / "b/team.json").exists())
        self.assertFalse((self.dest / "b/other.py").exists())
        for file in self.dest.rglob("*"):
            if file.is_file():
                self.assertFalse(file.stat().st_mode & stat.S_IWUSR)
                file.chmod(0o600)

    def test_paths(self):
        for path in ("../a.zip", "dir/../a.zip", "/a.zip", "C:a.zip", "..\\a.zip"):
            with self.subTest(path=path):
                self.open.return_value = listing(path)
                self.assertEqual(refs.main(self.download), 1)
                self.assertFalse(self.dest.exists())
        self.open.side_effect = [listing("team.json"), response(
            {"slots": [{"kind": "external", "file": "../x.py"}]})]
        self.assertEqual(refs.main(self.download), 1)
        self.assertFalse(self.dest.exists())

    def test_limits(self):
        for item in (response(b"", 3 * refs.MIB), response(b"x" * (2 * refs.MIB + 1))):
            self.open.side_effect = [listing("a.zip"), item]
            self.assertEqual(refs.main(self.download), 1)
        with patch.object(refs, "MAX_TOTAL", 3):
            self.open.side_effect = [listing("a.zip", "b.zip"), response(b"ab"), response(b"cd")]
            self.assertEqual(refs.main(self.download), 1)
        self.assertFalse(self.dest.exists())

    def test_errors(self):
        self.open.side_effect = [listing(), response({"truncated": True}), TimeoutError("secret")]
        for _ in range(3):
            self.assertEqual(refs.main(["--list", "--token", "secret"]), 1)
        self.assertNotIn("secret", self.err.getvalue())
        with self.assertRaises(SystemExit) as error:
            refs.main(["--list", *self.download])
        self.assertEqual(error.exception.code, 2)

    def test_existing_directory(self):
        self.dest.mkdir()
        self.open.side_effect = [listing("a.zip"), response(b"x")]
        self.assertEqual(refs.main(self.download), 1)
        self.assertFalse(list(self.dest.iterdir()))
