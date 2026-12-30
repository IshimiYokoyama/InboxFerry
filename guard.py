"""One durable sliding window per route, shared by the scanner and sender."""
import logging
import time

LOG = logging.getLogger("inboxferry")
WINDOW = 3600


def install(db):
    db.executescript("""
        CREATE TABLE IF NOT EXISTS traffic (
            at INTEGER PRIMARY KEY,
            arrivals INTEGER NOT NULL DEFAULT 0,
            attempts INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS alarm (
            id INTEGER PRIMARY KEY CHECK(id=1),
            active INTEGER NOT NULL DEFAULT 0
        );
        INSERT OR IGNORE INTO alarm(id) VALUES(1);
    """)


def observe(db, count):
    """Caller commits this in the same transaction as the new UIDs."""
    if count:
        db.execute("""
            INSERT INTO traffic(at, arrivals) VALUES(?, ?)
            ON CONFLICT(at) DO UPDATE SET arrivals=arrivals+excluded.arrivals
        """, (int(time.time()), count))


def permit(db, limit, notify=None, *, reserve=False):
    """Commit a slot BEFORE SMTP, including retries with uncertain outcomes.

    The caller is the only worker for this database. The first trip reserves
    one optional control notification, outside the normal forwarding budget.
    """
    now = int(time.time())
    with db:
        db.execute("DELETE FROM traffic WHERE at <= ?", (now - WINDOW,))
        arrivals, attempts = db.execute("""
            SELECT COALESCE(SUM(arrivals),0), COALESCE(SUM(attempts),0)
            FROM traffic
        """).fetchone()
        blocked = max(arrivals, attempts) >= limit
        previous = bool(db.execute("SELECT active FROM alarm WHERE id=1").fetchone()[0])
        if previous != blocked:
            db.execute("UPDATE alarm SET active=? WHERE id=1", (int(blocked),))
        if reserve and not blocked:
            db.execute("""
                INSERT INTO traffic(at, attempts) VALUES(?,1)
                ON CONFLICT(at) DO UPDATE SET attempts=attempts+1
            """, (now,))
    if blocked and not previous:
        LOG.warning("Hourly limit reached. Forwarding paused. arrivals=%d attempts=%d",
                    arrivals, attempts)
        if notify:
            try:
                notify()
            except Exception as exc:
                LOG.error("Could not send limit notice: %s", type(exc).__name__)
    elif previous and not blocked:
        LOG.info("Hourly limit cleared. Resuming queue.")
    return not blocked
