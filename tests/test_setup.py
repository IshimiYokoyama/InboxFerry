"""Exercise the Linux wizard without reading credentials or running a service."""
import contextlib
import runpy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
from io import StringIO

from test_forwarding import Fake, config
import transport as mail


@unittest.skipUnless(sys.platform == "linux", "Linux administrator CLI")
class SetupTest(unittest.TestCase):
    def setUp(self):
        self.cli = runpy.run_path(str(Path(__file__).resolve().parents[1] / "inboxferry"))
        self.scope = self.cli["setup"].__globals__

    def test_no_password_reuse_between_hosts_by_default(self):
        cfg = config()
        answers = iter([cfg["source"], cfg["target"], cfg["imap_host"], cfg["smtp_host"],
                        "", "", "", "", "", "", "y", ""])
        with patch("builtins.input", side_effect=lambda *_: next(answers)), \
                patch("getpass.getpass", side_effect=["first", "second"]), \
                contextlib.redirect_stdout(StringIO()):
            route = self.cli["read_route"]({})
        self.assertEqual(route["imap_password"], "first")
        self.assertEqual(route["smtp_password"], "second")

    def test_failed_login_does_not_install(self):
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(self.scope, BASE=Path(tmp), read_route=lambda old: config()), \
                patch.object(sys.stdin, "isatty", return_value=True), \
                patch.object(sys.stderr, "isatty", return_value=True), \
                patch.object(mail, "inbox", side_effect=OSError()), \
                patch("subprocess.run") as run, contextlib.redirect_stdout(StringIO()):
            with self.assertRaises(OSError):
                self.cli["setup"]("example", "inboxferry@example.service")
            run.assert_not_called()
            self.assertFalse(list(Path(tmp).glob("*.cred")))

    def test_setup_starts_after_verification(self):
        client = MagicMock()
        client.noop.return_value = 250, b"OK"
        cfg = config()
        with tempfile.TemporaryDirectory() as tmp, \
                patch.dict(self.scope, BASE=Path(tmp), read_route=lambda old: cfg,
                           credential=lambda op, data: data[::-1]), \
                patch.object(sys.stdin, "isatty", return_value=True), \
                patch.object(sys.stderr, "isatty", return_value=True), \
                patch.object(mail, "inbox", return_value=contextlib.nullcontext(Fake())), \
                patch.object(mail, "outgoing", return_value=contextlib.nullcontext(client)), \
                patch("subprocess.run") as run, contextlib.redirect_stdout(StringIO()):
            self.cli["setup"]("example", "inboxferry@example.service")
            self.assertEqual(cfg["baseline"], 42)
            self.assertEqual((Path(tmp) / "example.cred").stat().st_mode & 0o777, 0o600)
            self.assertEqual([c.args[0][1] for c in run.call_args_list],
                             ["enable", "restart", "is-active"])
            client.sendmail.assert_not_called()
