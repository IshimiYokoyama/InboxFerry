<p align="center">
  <img src="docs/inboxferry.svg" width="100%" alt="InboxFerry · Many inboxes. One destination." />
</p>

<p align="center">
  <a href="https://github.com/IshimiYokoyama/InboxFerry/releases/latest"><img src="https://img.shields.io/github/v/release/IshimiYokoyama/InboxFerry?label=release&amp;color=106c70" alt="Latest release" /></a>
  <a href="https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml"><img src="https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-276392" alt="Python 3.10+" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8060a8" alt="MIT License" /></a>
</p>

<p align="center"><strong>Bring new mail from school, work and personal accounts into the inbox you check.</strong></p>

<p align="center">
  <a href="README.md">简体中文</a> · English　｜　<a href="#quick-start">Quick start</a> · <a href="#multiple-inboxes">Multiple inboxes</a> · <a href="#commands">Commands</a> · <a href="#faq">FAQ</a> · <a href="#contributors">Contributors</a>
</p>

**InboxFerry** runs on your Linux server. It checks each inbox over read-only IMAP and forwards new messages and attachments through an SMTP account you authorize. **No destination password is required.**

| Keep originals intact | Resume after downtime | Outbound connections only |
| :--- | :--- | :--- |
| Skip existing mail and preserve read flags. Originals stay in place. | Each source has its own queue and saved progress. | No port 25, MX records or public mail server required. |

## Quick start

Use a trusted Linux host with **systemd 250+**, **Python 3.10+**, Git and system CA certificates. Ubuntu 24.04 and Debian 12 meet the version requirements. InboxFerry uses only the Python standard library.

```bash
git clone --depth 1 https://github.com/IshimiYokoyama/InboxFerry.git && sudo bash InboxFerry/install.sh
```

Alternatively, [download a release](https://github.com/IshimiYokoyama/InboxFerry/releases/latest), extract it and run `sudo bash install.sh` in the project directory. You can review the [installer](install.sh) and the [setup wizard](inboxferry) before running them.

| Wizard step | What to enter |
| :--- | :--- |
| **1 · Mailboxes** | Enter the source mailbox and one fixed destination. Double-check the destination address. |
| **2 · Servers** | Use the provider's published hostnames. IMAP uses TLS on `993`. For SMTP, choose implicit TLS on `465` or mandatory STARTTLS on `587`. The sender can be a separate account. |
| **3 · Preferences** | Choose an optional subject prefix. Defaults include a 20-second poll interval, a rolling hourly threshold of 100 and one alert attempt per pause. |
| **4 · Authorization** | Confirm the servers and recipient, then enter app passwords at the hidden prompts. After login checks, local credential encryption and the first scan, the wizard displays `Ready / 已启用`. |

Setup sends no test mail. Once the route is ready, send a **new message** to the source and check the destination to verify delivery.

> [!IMPORTANT]
> Check that your provider and organization allow forwarding. The source must support IMAP password login and the sending account must support SMTP AUTH. Use a conventional ASCII email address and a password or app password. OAuth-only accounts, client certificates and interactive web sign-ins are unsupported.

## Multiple inboxes

The first installation creates a route called `main`. Suppose you set it up for school with the prefix `[School]`. Add a second route for work with one command.

```bash
sudo inboxferry setup work
```

Enter your work account, choose the same destination and set the prefix to `[Work]`. Now you can tell the sources apart at a glance.

| Source | Route | Subject in your destination inbox |
| :--- | :--- | :--- |
| School | `main` | **[School]** Friday registration time change |
| Work | `work` | **[Work]** Project review notes |

Routes have separate credentials, queues and limits. They can also use different destinations. Configure each source only once to avoid duplicates.

> [!TIP]
> Each copy comes from the authorized SMTP account. The original sender and date appear above the original body, inline images and attachments. **Replying to a copy addresses the forwarding account.** Open the original message to reply to its sender.

## Commands

Replace `main` with any route name. For example, `sudo inboxferry logs work` shows the work mailbox log.

| Task | Command |
| :--- | :--- |
| List routes | `sudo inboxferry list` |
| Check service status | `sudo inboxferry status main` |
| Read the latest 50 log lines | `sudo inboxferry logs main` |
| Rotate credentials or change preferences | `sudo inboxferry setup main` |
| Pause or resume | `sudo inboxferry stop main` · `sudo inboxferry start main` |
| Restart | `sudo inboxferry restart main` |
| Stop and disable at boot | `sudo systemctl disable --now inboxferry@main` |
| Start and enable at boot | `sudo systemctl enable --now inboxferry@main` |

<details>
<summary><strong>Upgrade while keeping credentials and queues</strong></summary>

Run these commands from the Git checkout. Restart each active route after installation.

```bash
git pull --ff-only
sudo bash install.sh --install-only
sudo inboxferry restart main
```

</details>

<details>
<summary><strong>Retire a route or uninstall InboxFerry</strong></summary>

Disable and stop the route, then revoke its app passwords. A route stopped with `stop` alone may start again after reboot.

To uninstall, first disable all routes. Remove `/opt/inboxferry`, `/usr/local/sbin/inboxferry` and `/etc/systemd/system/inboxferry@.service`, then run `sudo systemctl daemon-reload`. Review pending work before removing each route's credential and state directory.

</details>

## FAQ

<details>
<summary><strong>What happens if 100 messages arrive at once?</strong></summary>

With the defaults, delivery pauses before the first send. Each route counts new messages discovered and submission attempts, including retries, separately over the previous 60 minutes. Reaching either threshold pauses delivery while scanning continues. The queue resumes automatically when both counts are below the threshold.

If enabled, one alert without message content is attempted per pause. It uses the same SMTP account and fixed destination. Failed alerts are never retried.

</details>

<details>
<summary><strong>Why might a message be missing or duplicated?</strong></summary>

- Setup records the highest current UID. Subsequent scans check only INBOX. Existing mail, other folders, delivery reports and copies marked with `X-InboxFerry` are skipped. Avoid circular forwarding rules and aliases.
- Failed deliveries retry with increasing delays of up to 30 minutes. Messages moved out of INBOX or deleted before a retry may become unavailable.
- An `accepted` log entry means the SMTP service accepted the submission. Final placement depends on the receiving provider. A lost acknowledgment or crash after acceptance may produce a duplicate.
- Incoming Cc, Bcc and Reply-To headers never add recipients. Each route forwards to one confirmed address.

</details>

<details>
<summary><strong>How do I troubleshoot login or UIDVALIDITY errors?</strong></summary>

For login failures, use the last wizard step to identify which hostname, port, client access setting or app password to check. Some providers require separate passwords for IMAP and SMTP.

If the mailbox identity or UIDVALIDITY changes, the worker stops to prevent accidental replay. Preserve the existing state and credential while investigating a possible provider migration. To establish a fresh baseline, first disable the old route, then create a new one with a different name. It skips mail already present.

</details>

<details>
<summary><strong>What stays on the server? Can administrators read mail?</strong></summary>

| Data | Storage |
| :--- | :--- |
| Credentials | `systemd-creds` encrypts each credential with a host key and stores it in `/etc/inboxferry/NAME.cred`. |
| Queue | `/var/lib/inboxferry-NAME/state.db` tracks UIDs, progress, counts and retry times. It stores no message bodies or attachments. |
| Logs | Operational status, UIDs, counts and error types. |

**Host administrators can access credentials and messages in memory.** Choose a trusted host, use revocable app passwords and treat forwarded links and attachments with care.

</details>

<details>
<summary><strong>How can I run tests without a mailbox?</strong></summary>

```bash
python3 -m unittest discover -s tests -v
```

Tests use reserved domains and simulated mailboxes. With the OpenSSL command available, the integration test exercises IMAP and both SMTP encryption modes over loopback. [View CI results](https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml)

</details>

## Contributors

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://github.com/IshimiYokoyama">
        <img src="https://avatars.githubusercontent.com/u/75107749?v=4&amp;s=128" width="64" height="64" alt="" /><br />
        <strong>IshimiYokoyama</strong>
      </a><br />
      <sub>Creator &amp; maintainer</sub>
    </td>
    <td align="center" width="50%">
      <a href="https://github.com/codex">
        <img src="https://avatars.githubusercontent.com/u/267193182?v=4&amp;s=128" width="64" height="64" alt="" /><br />
        <strong>OpenAI Codex</strong>
      </a><br />
      <sub>AI coding assistant</sub>
    </td>
  </tr>
  <tr>
    <td align="center">Project direction, deployment decisions and live mailbox validation.</td>
    <td align="center">Forwarding logic, installer, automated tests, documentation and illustration.</td>
  </tr>
</table>

<p align="center">
  <a href="LICENSE">MIT License</a> · <a href="https://github.com/IshimiYokoyama/InboxFerry/issues">Report an issue</a> · <a href="README.md">简体中文</a>
</p>
