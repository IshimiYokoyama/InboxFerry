"""Read-only IMAP and authenticated SMTP submission. No public listeners."""
import contextlib
import email.policy
import hashlib
import imaplib
import re
import smtplib
import ssl
from email.message import EmailMessage
from email.parser import BytesParser
from email.utils import formatdate, make_msgid

POLICY = email.policy.SMTP.clone(max_line_length=78, cte_type="7bit")
TLS = ssl.create_default_context()
TLS.minimum_version = ssl.TLSVersion.TLSv1_2
DOMAIN = re.compile(r"(?:[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,61}[a-zA-Z0-9])?\.)+[a-zA-Z]{2,63}")
LOCAL = re.compile(r"[A-Za-z0-9_.+-]{1,64}")


def address_ok(value):
    local, _, domain = value.partition("@")
    return (len(value) <= 254 and bool(LOCAL.fullmatch(local))
            and ".." not in local and not local.startswith(".") and not local.endswith(".")
            and bool(DOMAIN.fullmatch(domain)))


def validate(cfg):
    for name in ("source", "sender", "target"):
        if not address_ok(cfg[name]):
            raise ValueError("Expected one plain email address in " + name)
    if cfg["target"].lower() in (cfg["source"].lower(), cfg["sender"].lower()):
        raise ValueError("Target must differ from source and sender")
    for kind in ("imap", "smtp"):
        host = cfg[kind + "_host"]
        if len(host) > 253 or not DOMAIN.fullmatch(host):
            raise ValueError("Expected a DNS name for " + kind)
        password = cfg[kind + "_password"]
        if not 1 <= len(password) <= 512 or not password.isascii() or not password.isprintable():
            raise ValueError("Use a printable ASCII app password for " + kind)
    if cfg["smtp_port"] not in (465, 587):
        raise ValueError("Choose SMTP 465 or 587")
    if not 10 <= cfg["poll"] <= 3600 or not 1 <= cfg["limit"] <= 10000:
        raise ValueError("Invalid interval or threshold")
    if len(cfg["prefix"]) > 60 or not cfg["prefix"].isprintable():
        raise ValueError("Invalid subject prefix")


def identity(cfg):
    fields = ("imap_host", "source", "sender", "target")
    value = "\n".join(cfg[key].lower() for key in fields)
    return hashlib.sha256(value.encode()).hexdigest()[:24]


def check(result):
    status, rows = result
    if status != "OK":
        raise imaplib.IMAP4.error("IMAP command rejected")
    return rows


@contextlib.contextmanager
def inbox(cfg):
    im = imaplib.IMAP4_SSL(cfg["imap_host"], 993, timeout=40, ssl_context=TLS)
    try:
        # Some providers require an RFC 2971 client ID before login.
        if "ID" in im.capabilities:
            imaplib.Commands.setdefault("ID", ("NONAUTH", "AUTH"))
            im._simple_command("ID", '("name" "InboxFerry" "version" "1.0")')
        check(im.login(cfg["source"], cfg["imap_password"]))
        im.selected_count = int(check(im.select("INBOX", readonly=True))[0])
        yield im
    finally:
        with contextlib.suppress(Exception):
            im.logout()


def validity(im):
    values = im.response("UIDVALIDITY")[1] or []
    value = next((v for v in values if v is not None), b"")
    if value.isdigit():
        return int(value)
    rows = check(im.status("INBOX", "(UIDVALIDITY)"))
    match = re.search(rb"UIDVALIDITY\s+(\d+)", b" ".join(x for x in rows if x), re.I)
    if not match:
        raise ValueError("Cannot establish UIDVALIDITY")
    return int(match[1])


def uids(im, after=None):
    # n:* can include the last old UID even when no new mail exists.
    query = ("ALL",) if after is None else ("UID", f"{after + 1}:*")
    try:
        rows = check(im.uid("SEARCH", None, *query))
    except imaplib.IMAP4.abort:
        raise
    except imaplib.IMAP4.error:
        if after is None:
            raise
        # Some hosted systems implement only a subset of UID SEARCH.
        rows = check(im.uid("SEARCH", None, "ALL"))
    found = {int(item) for row in rows if row for item in row.split()}
    return sorted(uid for uid in found if after is None or uid > after)


def checkpoint(im):
    # Do not rely on UIDNEXT. Some mail systems omit it, even in STATUS.
    namespace = validity(im)
    ids = uids(im)
    if im.selected_count and not ids:
        raise ValueError("Cannot establish last UID for a nonempty inbox")
    return namespace, max(ids, default=0)


def fetch(im, uid):
    rows = check(im.uid("FETCH", str(uid), "(UID BODY.PEEK[])"))
    for row in rows:
        if isinstance(row, tuple) and isinstance(row[1], bytes):
            supplied = re.search(rb"\bUID\s+(\d+)", row[0], re.I)
            if supplied and int(supplied[1]) != uid:
                raise RuntimeError("Unexpected UID")
            return row[1]
    if uid in uids(im, uid - 1):
        raise RuntimeError("Message still present but body unavailable")
    return None


@contextlib.contextmanager
def outgoing(cfg):
    host, port = cfg["smtp_host"], cfg["smtp_port"]
    options = dict(timeout=65, local_hostname="[127.0.0.1]")
    if port == 465:
        client = smtplib.SMTP_SSL(host, port, context=TLS, **options)
    elif port == 587:
        client = smtplib.SMTP(host, port, **options)
    else:
        raise ValueError("Unsupported submission port")
    try:
        ip = client.sock.getsockname()[0]
        client.local_hostname = "[%s%s]" % ("IPv6:" if ":" in ip else "", ip)
        client.ehlo_or_helo_if_needed()
        if port == 587:
            client.starttls(context=TLS)
            client.ehlo()
        client.login(cfg["sender"], cfg["smtp_password"])
        yield client
    finally:
        with contextlib.suppress(Exception):
            client.quit()
        client.close()


def deliver(cfg, wire):
    with outgoing(cfg) as client:
        # Never derive the envelope or SMTP commands from an incoming message.
        client.sendmail(cfg["sender"], [cfg["target"]], wire)


def clean(value, limit=400):
    return " ".join(str(value or "").split())[:limit]


def envelope(cfg, subject, message_id):
    msg = EmailMessage(policy=POLICY)
    msg["From"] = cfg["sender"]
    msg["To"] = cfg["target"]
    msg["Subject"] = (cfg["prefix"] + " " + subject).strip()
    msg["Date"] = formatdate(usegmt=True)
    msg["Message-ID"] = message_id
    msg["Auto-Submitted"] = "auto-generated"
    msg["X-Auto-Response-Suppress"] = "All"
    msg["X-InboxFerry"] = "1"
    return msg


def prepare(raw, cfg, uid):
    src = BytesParser(policy=email.policy.default).parsebytes(raw)
    if "X-InboxFerry" in src or src.get_content_type() in ("multipart/report", "message/delivery-status"):
        return None
    domain = cfg["sender"].split("@")[1]
    mid = f'<ferry.{identity(cfg)}.{cfg["validity"]}.{uid}@{domain}>'
    msg = envelope(cfg, clean(src.get("Subject"), 450) or "(no subject)", mid)
    meta = "From: " + (clean(src.get("From")) or "?") + "\nDate: " + (clean(src.get("Date"), 100) or "?")
    msg.set_content(meta + "\n\n", charset="utf-8", cte="quoted-printable")
    msg.make_mixed()
    # Keep the original body tree, including inline parts and attachments.
    for key in list(src.keys()):
        if not (key.lower().startswith("content-") or key.lower() == "mime-version"):
            del src[key]
    msg.attach(src)
    return msg.as_bytes(policy=POLICY)


def notify(cfg):
    mid = make_msgid(domain=cfg["sender"].split("@")[1])
    msg = envelope(cfg, "InboxFerry | Forwarding paused · 转发已暂停", mid)
    msg.set_content(
        f'Hourly limit reached ({cfg["limit"]}). Check the original inbox for urgent mail. '
        'The queue will resume automatically when traffic falls below the limit.\n\n'
        '最近一小时新增邮件或提交尝试已达到阈值。请检查原收件箱，队列将在低于阈值后自动继续。',
        charset="utf-8", cte="quoted-printable")
    deliver(cfg, msg.as_bytes(policy=POLICY))
