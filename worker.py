"""One route per service, one durable queue per route."""
import imaplib
import json
import logging
import os
from pathlib import Path
import signal
import smtplib
import socket
import sqlite3
import sys
import threading
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
import guard
import transport as mail

STOP = threading.Event()
LOG = logging.getLogger("inboxferry")


class SyncReset(Exception):
    """Pause if an old queue cannot be safely associated with this mailbox."""


def initdb(path, cfg):
    db = sqlite3.connect(path, timeout=5)
    try:
        db.executescript("""
            PRAGMA synchronous=FULL;
            CREATE TABLE IF NOT EXISTS checkpoint (
                id INTEGER PRIMARY KEY CHECK(id=1), ident TEXT, validity INTEGER,
                high INTEGER, last_scan INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS queue (
                uid INTEGER PRIMARY KEY, due INTEGER, attempts INTEGER DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS counts (kind TEXT PRIMARY KEY, n INTEGER DEFAULT 0);
        """)
        with db:
            key = mail.identity(cfg), cfg["validity"]
            db.execute("INSERT OR IGNORE INTO checkpoint(id,ident,validity,high) VALUES(1,?,?,?)",
                       (*key, cfg["baseline"]))
            if db.execute("SELECT ident,validity FROM checkpoint").fetchone() != key:
                raise SyncReset()
        guard.install(db)
        return db
    except Exception:
        db.close()
        raise


def discover(im, db):
    high = db.execute("SELECT high FROM checkpoint").fetchone()[0]
    mail.check(im.noop())
    ids = mail.uids(im, high)
    with db:
        if ids:
            guard.observe(db, len(ids))
            db.executemany("INSERT OR IGNORE INTO queue(uid,due) VALUES(?,0)", ((u,) for u in ids))
            db.execute("UPDATE checkpoint SET high=?", (ids[-1],))
        db.execute("UPDATE checkpoint SET last_scan=?", (int(time.time()),))
    if ids:
        LOG.info("Queued %d new messages", len(ids))


def drain(im, db, cfg):
    pending = db.execute("SELECT uid,attempts FROM queue WHERE due<=? ORDER BY uid LIMIT 10",
                         (int(time.time()),)).fetchall()
    alert = (lambda: mail.notify(cfg)) if cfg["alert"] else None
    if pending and not guard.permit(db, cfg["limit"], alert):
        return
    for uid, tries in pending:
        if STOP.is_set():
            return
        try:
            raw = mail.fetch(im, uid)
            if raw is None:
                outcome = "missing"
            else:
                wire = mail.prepare(raw, cfg, uid)
                if wire is None:
                    outcome = "skipped"
                else:
                    if not guard.permit(db, cfg["limit"], alert, reserve=True):
                        return
                    mail.deliver(cfg, wire)
                    outcome = "accepted"
        except sqlite3.Error:
            raise
        except Exception as exc:
            delay = min(1800, 30 * 2 ** min(tries, 6))
            if isinstance(exc, smtplib.SMTPAuthenticationError):
                delay = 1800
            with db:
                db.execute("UPDATE queue SET attempts=attempts+1,due=? WHERE uid=?",
                           (int(time.time()) + delay, uid))
            LOG.warning("uid=%d retry=%ds error=%s", uid, delay, type(exc).__name__)
            if isinstance(exc, (imaplib.IMAP4.error, smtplib.SMTPAuthenticationError)):
                raise
            continue
        with db:
            db.execute("DELETE FROM queue WHERE uid=?", (uid,))
            db.execute("""INSERT INTO counts(kind,n) VALUES(?,1)
                          ON CONFLICT(kind) DO UPDATE SET n=n+1""", (outcome,))
        LOG.info("uid=%d status=%s", uid, outcome)


def ready():
    address = os.environ.pop("NOTIFY_SOCKET", "")
    if address:
        if address.startswith("@"):
            address = "\0" + address[1:]
        with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as sock:
            sock.sendto(b"READY=1", address)


def run(cfg, db):
    delay = 15
    while not STOP.is_set():
        try:
            with mail.inbox(cfg) as im:
                if mail.validity(im) != cfg["validity"]:
                    raise SyncReset()
                # A different service invocation must perform its own successful
                # scan before the setup wizard can declare the route ready.
                end = time.monotonic() + 1200
                first = True
                while not STOP.is_set() and time.monotonic() < end:
                    discover(im, db)
                    if first:
                        LOG.info("IMAP ready, read-only, poll=%ds", cfg["poll"])
                        ready()
                        first = False
                    drain(im, db, cfg)
                    STOP.wait(cfg["poll"])
                    delay = 15
        except (SyncReset, sqlite3.Error):
            raise
        except Exception as exc:
            if isinstance(exc, (smtplib.SMTPAuthenticationError, imaplib.IMAP4.error)):
                delay = max(delay, 300)
            LOG.warning("Connection retry=%ds error=%s", delay, type(exc).__name__)
            STOP.wait(delay)
            delay = min(600, delay * 2)


def main():
    os.umask(0o077)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")
    for signum in (signal.SIGTERM, signal.SIGINT):
        signal.signal(signum, lambda *_: STOP.set())
    cfg = json.loads((Path(os.environ["CREDENTIALS_DIRECTORY"]) / "account").read_bytes())
    mail.validate(cfg)
    db = initdb(Path(os.environ["STATE_DIRECTORY"]) / "state.db", cfg)
    try:
        run(cfg, db)
    finally:
        db.close()


if __name__ == "__main__":
    try:
        main()
    except SyncReset:
        LOG.error("Route identity or UIDVALIDITY changed. Stopped for review.")
        sys.exit(78)
    except Exception as exc:
        LOG.error("Cannot run worker: %s", type(exc).__name__)
        sys.exit(1)
