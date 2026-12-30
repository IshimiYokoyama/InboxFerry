"""Exercise real IMAP/SMTP clients against disposable loopback TLS servers."""
import contextlib
import shutil
import socket
import socketserver
import ssl
import subprocess
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch

from test_forwarding import config, sample
import transport as mail


class ImapServer(socketserver.StreamRequestHandler):
    def handle(self):
        self.wfile.write(b"* OK ready\r\n")
        while line := self.rfile.readline():
            tag, command, *_ = line.split()
            if command == b"CAPABILITY":
                self.wfile.write(b"* CAPABILITY IMAP4rev1 ID\r\n")
            elif command == b"EXAMINE":
                self.wfile.write(b"* 1 EXISTS\r\n* OK [UIDVALIDITY 321] ns\r\n")
            elif b"UID SEARCH ALL" in line:
                self.wfile.write(b"* SEARCH 40\r\n")
            elif b"UID SEARCH UID 41:*" in line:
                self.wfile.write(b"* SEARCH 41\r\n")
            elif b"UID FETCH 41 (UID BODY.PEEK[])" in line:
                raw = sample()
                self.wfile.write(b"* 2 FETCH (UID 41 BODY[] {%d}\r\n" % len(raw) + raw + b")\r\n")
            elif command == b"LOGOUT":
                self.wfile.write(b"* BYE done\r\n")
                return
            elif command not in (b"LOGIN", b"ID", b"NOOP"):
                self.wfile.write(tag + b" BAD unexpected\r\n")
                continue
            self.wfile.write(tag + b" OK done\r\n")


class SmtpServer(socketserver.StreamRequestHandler):
    def finish(self):
        super().finish()
        if isinstance(self.request, ssl.SSLSocket):
            self.request.close()

    def handle(self):
        self.wfile.write(b"220 smtp.example.org ready\r\n")
        while line := self.rfile.readline():
            cmd = line.upper().split()[0]
            if cmd == b"EHLO":
                if isinstance(self.connection, ssl.SSLSocket):
                    self.wfile.write(b"250-test\r\n250 AUTH PLAIN\r\n")
                else:
                    self.wfile.write(b"250-test\r\n250 STARTTLS\r\n")
            elif cmd == b"STARTTLS":
                self.wfile.write(b"220 TLS\r\n")
                self.finish()
                self.request = self.server.tls.wrap_socket(self.request, server_side=True)
                self.setup()
            elif cmd == b"AUTH" and isinstance(self.connection, ssl.SSLSocket):
                self.wfile.write(b"235 OK\r\n")
            elif cmd in (b"RCPT", b"MAIL"):
                self.server.envelope.append(line.lower())
                self.wfile.write(b"250 OK\r\n")
            elif cmd == b"DATA":
                self.wfile.write(b"354 go\r\n")
                self.server.wire = b""
                while (chunk := self.rfile.readline()) not in (b".\r\n", b""):
                    self.server.wire += chunk
                self.wfile.write(b"250 OK\r\n")
            elif cmd == b"QUIT":
                self.wfile.write(b"221 done\r\n")
                return
            else:
                self.wfile.write(b"500 unexpected\r\n")


@contextlib.contextmanager
def endpoint(handler, tls, implicit):
    with socketserver.TCPServer(("127.0.0.1", 0), handler) as server:
        server.tls = tls
        server.envelope = []
        if implicit:
            server.socket = tls.wrap_socket(server.socket, server_side=True)
        thread = threading.Thread(target=server.serve_forever, args=(0.02,), daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.shutdown()
            thread.join(timeout=5)


@unittest.skipUnless(shutil.which("openssl"), "requires openssl")
class LocalTLS(unittest.TestCase):
    def test_implicit_and_starttls(self):
        with tempfile.TemporaryDirectory() as temp:
            cert, key = Path(temp) / "cert", Path(temp) / "key"
            subprocess.run(["openssl", "req", "-x509", "-newkey", "rsa:2048", "-nodes",
                            "-subj", "/CN=imap.example.com", "-days", "1",
                            "-addext", "subjectAltName=DNS:imap.example.com,DNS:smtp.example.org",
                            "-keyout", str(key), "-out", str(cert)], capture_output=True, check=True)
            tls = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            tls.load_cert_chain(cert, key)
            client_tls = ssl.create_default_context(cafile=str(cert))
        connect = socket.create_connection
        for port in (465, 587):
            with self.subTest(port=port), endpoint(ImapServer, tls, True) as im, \
                    endpoint(SmtpServer, tls, port == 465) as smtp:
                hosts = {("imap.example.com", 993): im.server_address,
                         ("smtp.example.org", port): smtp.server_address}

                def local(address, *args, **kwargs):
                    return connect(hosts[address], *args, **kwargs)

                cfg = dict(config(), smtp_port=port)
                with patch.object(socket, "create_connection", local), patch.object(mail, "TLS", client_tls):
                    with mail.inbox(cfg) as reader:
                        self.assertEqual(mail.checkpoint(reader), (321, 40))
                        self.assertEqual(mail.uids(reader, 40), [41])
                        mail.deliver(cfg, mail.prepare(mail.fetch(reader, 41), cfg, 41))
                self.assertEqual(smtp.envelope, [b"mail from:<send@example.org>\r\n",
                                                 b"rcpt to:<out@example.net>\r\n"])
                self.assertIn(b"X-InboxFerry: 1", smtp.wire)
                self.assertIn(b"application/octet-stream", smtp.wire)
