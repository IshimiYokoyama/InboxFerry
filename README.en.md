# InboxFerry

[简体中文](README.md) · [Tests](https://github.com/IshimiYokoyama/InboxFerry/actions) · [MIT](LICENSE)

Forward new messages from one or more read-only IMAP inboxes using authenticated SMTP. Each route has its own systemd service, credential and SQLite queue. The destination can be any mailbox that accepts email. No destination password, incoming listener, MX record or outbound port 25 is required.

## Quick start

Use a trusted Linux host with systemd 250+, Python 3.10+, Git and CA certificates. Ubuntu 24.04 and Debian 12 meet these version requirements. Check permission to forward your mail and attachments before setting up a route.

```bash
git clone --depth 1 https://github.com/IshimiYokoyama/InboxFerry.git && sudo bash InboxFerry/install.sh
```

The [installer](install.sh) copies files from the local checkout and opens a bilingual [wizard](inboxferry). For an extracted release, run `sudo bash install.sh` from the project directory.

1. Enter your source mailbox and a single fixed destination. Check the address carefully.
2. Use the official provider hostnames. IMAP uses implicit TLS on 993. SMTP uses implicit TLS on 465 or mandatory STARTTLS on 587. The sending account can differ from the source.
3. Choose an optional subject prefix, polling interval, hourly threshold and alert preference. Confirm the endpoints before entering app passwords at the hidden prompts.
4. Setup checks both logins, establishes a starting UID, encrypts the credential locally and waits for the first scan. It does not send a test message. To verify end-to-end delivery, send a fresh message to the source after setup reports ready.

Accounts must support password or app-password authentication with a conventional ASCII email address as the username. OAuth-only providers and interactive SSO logins are unsupported.

## Manage routes

```bash
sudo inboxferry setup work       # add a second source
sudo inboxferry list
sudo inboxferry status main
sudo inboxferry logs main
sudo inboxferry setup main       # rotate credentials or adjust limits
sudo inboxferry stop main        # until explicitly started or rebooted
sudo inboxferry start main
sudo systemctl disable --now inboxferry@work
sudo systemctl enable --now inboxferry@work
```

Update from the checkout with `git pull --ff-only` and `sudo bash install.sh --install-only`, then run `sudo inboxferry restart NAME` for each active route.

## Delivery and limits

- Only new INBOX messages after initial enrollment qualify. The default poll interval is 20 seconds. Read-only selection and `BODY.PEEK[]` keep flags untouched. Source messages are never deleted.
- The authorized SMTP account sends a new message to one configured recipient. A short preface identifies the original sender and date, followed by the MIME body, inline images and attachments. Replying to the copy addresses the sending account. Incoming routing headers cannot add recipients.
- Two rolling one-hour counters track newly discovered messages and submission attempts including retries. Reaching either threshold (default 100) pauses delivery while scanning continues. Discovering 100 at once pauses before the first send. Delivery resumes when both counters are below the threshold. One optional control email is attempted per pause through the same SMTP account, outside the forwarding budget.
- The queue persists UIDs, counters and retry times. Failed deliveries back off up to 30 minutes. A moved or deleted message may become unavailable for retry. An ambiguous SMTP acknowledgment or a crash after acceptance can produce a duplicate. Acceptance does not guarantee inbox placement.
- Copies carrying `X-InboxFerry` and delivery reports are skipped. Avoid circular rules, including aliases. A mailbox identity or UIDVALIDITY change stops the worker. Inspect the old route before disabling it and establishing a new baseline with another name.

## Trust and removal

Host-bound encrypted credentials live under `/etc/inboxferry/NAME.cred`. Administrators can access credentials and mail in memory. Use revocable app passwords and a trusted server. The queue under `/var/lib/inboxferry-NAME/state.db` stores no mail bodies. Logs include UIDs, counts and error classes. Forwarded attachments and links remain untrusted.

To retire a route, disable it with `systemctl disable --now` and revoke its app passwords. Retain the credential and state together until any pending work has been reviewed. After disabling all routes, remove the installed application under `/opt/inboxferry`, the CLI at `/usr/local/sbin/inboxferry` and the unit at `/etc/systemd/system/inboxferry@.service`, then run `sudo systemctl daemon-reload`.

## Tests

Run `python3 -m unittest discover -s tests -v`. Tests use fake mailboxes. With the OpenSSL command available, a loopback integration test exercises real TLS connections for both SMTP modes. No external account is needed.
