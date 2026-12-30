"""Offline examples. All addresses are reserved for documentation."""
import contextlib
import email.policy
import imaplib
import logging
import smtplib
import tempfile
import unittest
from email.message import EmailMessage
from email.parser import BytesParser
from pathlib import Path
from unittest.mock import MagicMock, patch

import guard
import transport as mail
import worker


def config():
    return dict(source="read@example.com", imap_host="imap.example.com",
                sender="send@example.org", smtp_host="smtp.example.org",
                target="out@example.net", smtp_port=465, prefix="[学校]",
                imap_password="demo", smtp_password="demo",
                validity=321, baseline=40, poll=20, limit=100, alert=True)


def sample():
    msg = EmailMessage(policy=email.policy.SMTP)
    msg["From"] = "教务 <teacher@example.org>"
    msg["To"] = "read@example.com"
    msg["Subject"] = "关于周一的报名通知"
    msg["Cc"] = "other@example.com"
    msg["Bcc"] = "another@example.net"
    msg["Reply-To"] = "noreply@example.org"
    msg["Received"] = "private routing information"
    msg.set_content("这是正文，截止时间周四。")
    msg.add_alternative("<html>报名</html>", subtype="html")
    msg.add_attachment(b"\x00\xff\x01\x04", maintype="application", subtype="octet-stream",
                       filename="课程安排.dat")
    return msg.as_bytes()


class Fake:
    def __init__(self):
        self.ids = [35, 40, 41, 42]
        self.selected_count = len(self.ids)

    def noop(self):
        return "OK", [b""]

    def status(self, box, items):
        return "OK", [b"INBOX (UIDVALIDITY 321)"]

    def response(self, key):
        return "UIDVALIDITY", [b"321"]

    def uid(self, cmd, a, b, *rest):
        if cmd == "SEARCH":
            if b == "ALL":
                ids = self.ids
            else:
                assert a is None and b == "UID" and rest[0].endswith(":*")
                ids = [x for x in self.ids if x >= int(rest[0][:-2])] or self.ids[-1:]
            return "OK", [" ".join(map(str, ids)).encode()]
        assert cmd == "FETCH" and b == "(UID BODY.PEEK[])"
        return "OK", [(f"1 (UID {a} BODY[]".encode(), sample()), b")"] if int(a) in self.ids else [None]


class MailTest(unittest.TestCase):
    def setUp(self):
        self.cfg = config()

    def test_mime(self):
        wire = mail.prepare(sample(), self.cfg, 41)
        msg = BytesParser(policy=email.policy.default).parsebytes(wire)
        self.assertEqual(str(msg["From"]), self.cfg["sender"])
        self.assertEqual(str(msg["To"]), self.cfg["target"])
        for name in ("Cc", "Bcc", "Reply-To", "Received"):
            self.assertNotIn(name, msg)
        self.assertIn("teacher@example.org", msg.get_body(("plain",)).get_content())
        self.assertIn("[学校] 关于周一", msg["Subject"])
        self.assertTrue(any("这是正文" in x.get_content() for x in msg.walk()
                            if x.get_content_type() == "text/plain"))
        self.assertTrue(any("报名" in x.get_content() for x in msg.walk()
                            if x.get_content_type() == "text/html"))
        self.assertEqual([(x.get_filename(), x.get_payload(decode=True)) for x in msg.walk()
                          if x.get_filename()], [("课程安排.dat", b"\x00\xff\x01\x04")])
        again = BytesParser(policy=email.policy.default).parsebytes(mail.prepare(sample(), self.cfg, 41))
        self.assertEqual(msg["Message-ID"], again["Message-ID"])
        self.assertIsNone(mail.prepare(wire, self.cfg, 42))

    def test_report(self):
        self.assertIsNone(mail.prepare(b"Content-Type: multipart/report\r\n\r\n", self.cfg, 1))

    def test_reject_addresses_and_downgrades(self):
        mail.validate(self.cfg)
        for key, value in (("target", "x@example.com,other@example.net"),
                           ("sender", "x@example.com\nBcc: y@example.org"),
                           ("target", self.cfg["source"].upper()), ("smtp_port", 25),
                           ("imap_host", "https://bad.example"), ("poll", 0),
                           ("prefix", "\r\nCc: malicious")):
            with self.subTest(key=key), self.assertRaises(ValueError):
                mail.validate(dict(self.cfg, **{key: value}))

    def test_single_recipient(self):
        smtp = MagicMock()
        with patch.object(mail, "outgoing", return_value=contextlib.nullcontext(smtp)):
            mail.deliver(self.cfg, b"demo")
            smtp.sendmail.assert_called_once_with(self.cfg["sender"], [self.cfg["target"]], b"demo")

    def test_starttls_mandatory(self):
        with patch.object(smtplib, "SMTP") as ctor:
            client = ctor.return_value
            client.sock.getsockname.return_value = ("127.0.0.1", 12345)
            client.starttls.side_effect = smtplib.SMTPNotSupportedError()
            with self.assertRaises(smtplib.SMTPNotSupportedError):
                mail.deliver(dict(self.cfg, smtp_port=587), b"demo")
            client.login.assert_not_called()
            client.sendmail.assert_not_called()

    def test_readonly(self):
        with patch.object(imaplib, "IMAP4_SSL") as ctor:
            im = ctor.return_value
            im.login.return_value = "OK", []
            im.select.return_value = "OK", [b"5"]
            with mail.inbox(self.cfg):
                im.select.assert_called_once_with("INBOX", readonly=True)
            im.logout.assert_called_once()

    def test_limited_search_support(self):
        im = Fake()
        with patch.object(im, "uid", side_effect=[imaplib.IMAP4.error(), ("OK", [b"1 40 43"])]):
            self.assertEqual(mail.uids(im, 40), [43])
        with patch.object(im, "uid", side_effect=imaplib.IMAP4.abort()):
            with self.assertRaises(imaplib.IMAP4.abort):
                mail.uids(im, 40)

    def test_uidnext_missing(self):
        im = Fake()
        with patch.object(im, "response", return_value=("UIDVALIDITY", [b"0"])):
            self.assertEqual(mail.checkpoint(im), (0, 42))
        with patch.object(im, "response", return_value=("UIDVALIDITY", [None])):
            self.assertEqual(mail.checkpoint(im), (321, 42))
        im.ids = []
        with self.assertRaises(ValueError):
            mail.checkpoint(im)
        im.selected_count = 0
        self.assertEqual(mail.checkpoint(im), (321, 0))


class QueueTest(unittest.TestCase):
    def setUp(self):
        self.cfg = config()
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name) / "state.db"
        self.im = Fake()
        self.db = worker.initdb(self.path, self.cfg)
        self.addCleanup(lambda: self.db.close())
        logging.disable(logging.CRITICAL)
        self.addCleanup(logging.disable, logging.NOTSET)

    def restart(self):
        self.db.close()
        self.db = worker.initdb(self.path, self.cfg)

    def pending(self):
        return self.db.execute("SELECT uid FROM queue ORDER BY uid").fetchall()

    def test_incremental_restart(self):
        worker.discover(self.im, self.db)
        self.assertEqual(self.pending(), [(41,), (42,)])
        with patch.object(mail, "deliver") as sent:
            worker.drain(self.im, self.db, self.cfg)
            self.restart()
            worker.discover(self.im, self.db)
            worker.drain(self.im, self.db, self.cfg)
            self.assertEqual(sent.call_count, 2)
            self.im.ids.extend([45, 52])
            worker.discover(self.im, self.db)
            worker.drain(self.im, self.db, self.cfg)
            self.assertEqual(sent.call_count, 4)

    def test_retry_after_restart(self):
        worker.discover(self.im, self.db)
        with patch.object(mail, "deliver", side_effect=[OSError(), None, None]) as sent:
            worker.drain(self.im, self.db, self.cfg)
            self.restart()
            self.assertEqual(self.pending(), [(41,)])
            self.db.execute("UPDATE queue SET due=0")
            worker.drain(self.im, self.db, self.cfg)
            self.assertEqual(sent.call_count, 3)
            self.assertFalse(self.pending())

    def test_removed_at_source(self):
        worker.discover(self.im, self.db)
        self.im.ids = []
        with patch.object(mail, "deliver") as sent:
            worker.drain(self.im, self.db, self.cfg)
            sent.assert_not_called()
        self.assertFalse(self.pending())

    def test_reset(self):
        for field, value in (("validity", 322), ("target", "new@example.net"),
                             ("source", "different@example.edu")):
            with self.assertRaises(worker.SyncReset):
                worker.initdb(self.path, dict(self.cfg, **{field: value}))

    def test_protect_before_first_send_and_keep_scanning(self):
        self.im.ids = list(range(41, 141))
        with patch.object(mail, "deliver") as sent, patch.object(guard.time, "time", return_value=10000) as now:
            worker.discover(self.im, self.db)
            worker.drain(self.im, self.db, self.cfg)
            self.restart()
            self.im.ids.append(141)
            worker.discover(self.im, self.db)
            worker.drain(self.im, self.db, self.cfg)
            self.assertEqual(sent.call_count, 1)
            parsed = BytesParser(policy=email.policy.default).parsebytes(sent.call_args.args[1])
            self.assertIn("paused", parsed["Subject"])
            self.assertEqual(str(parsed["To"]), self.cfg["target"])
            self.assertEqual(len(self.pending()), 101)
            now.return_value = 13600
            worker.drain(self.im, self.db, self.cfg)
            self.assertEqual(sent.call_count, 11)
            self.assertEqual(len(self.pending()), 91)

    def test_failed_notice_is_not_retried(self):
        notice = MagicMock(side_effect=OSError())
        for _ in range(100):
            self.assertTrue(guard.permit(self.db, 100, notice, reserve=True))
        for _ in range(3):
            self.assertFalse(guard.permit(self.db, 100, notice, reserve=True))
        notice.assert_called_once_with()

    def test_alert_disabled(self):
        self.cfg.update(alert=False, limit=2)
        with patch.object(mail, "deliver") as sent:
            worker.discover(self.im, self.db)
            worker.drain(self.im, self.db, self.cfg)
            sent.assert_not_called()
            self.assertEqual(len(self.pending()), 2)
