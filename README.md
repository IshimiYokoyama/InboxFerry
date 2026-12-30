# InboxFerry

[![Tests](https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml/badge.svg)](https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml)
[![License MIT](https://img.shields.io/badge/license-MIT-15765b)](LICENSE)
[English](README.en.md)

把多个邮箱的新邮件汇到常用收件箱。每个来源只读检查 INBOX，通过你授权的 SMTP 账号转发正文和附件。适合没有内置自动转发功能、但允许第三方客户端和邮件转发的邮箱。

```text
  学校邮箱  ── IMAP 993 ──► school ──┐
                                       ├── SMTP 465 / 587 ──► 常用邮箱
  工作邮箱  ── IMAP 993 ──► work   ──┘
                             InboxFerry
```

每条路线都有独立的服务、凭据和队列。只需要出站连接，无需开通 25 端口、配置 MX 或对外提供邮件服务。纯 Python 标准库，使用 systemd 管理。

## 一条命令安装

适用于运行 systemd 250+ 的 Linux，例如 Ubuntu 24.04 和 Debian 12。需要 Python 3.10+、Git 和系统 CA 证书。请先确认邮箱服务商和组织允许把邮件转发到目标地址。

```bash
git clone --depth 1 https://github.com/IshimiYokoyama/InboxFerry.git && sudo bash InboxFerry/install.sh
```

安装脚本从本地仓库复制文件，启动交互向导。运行前可以先查看 [install.sh](install.sh) 和 [配置向导](inboxferry)。如果使用压缩包，在解压后的目录里执行 `sudo bash install.sh` 即可。

1. 输入来源邮箱和唯一的接收地址。**接收邮箱无需提供密码**，请仔细核对拼写。
2. 填写服务商公布的 IMAP 和 SMTP 主机名。SMTP 默认使用来源账号，也可以指定独立的授权发信账号。选择 465 直接加密或 587 强制 STARTTLS。
3. 按需设置主题前缀、检查间隔、保护阈值和告警。核对服务器和收件人后，输入客户端授权码，输入时不回显。
4. 向导会检查只读 IMAP、SMTP 登录和本机凭据加密。首次扫描成功后显示 `Ready / 已启用`，不会发送测试邮件。之后可向来源邮箱发一封新邮件做端到端确认。

默认路线名为 `main`。再加一个邮箱只需运行 `sudo inboxferry setup work`。每条路线可以指向同一个收件箱，或分别指向不同地址。每个来源只配置一次，避免重复转发。

## 日常管理

| 操作 | 命令 |
| --- | --- |
| 列出路线 | `sudo inboxferry list` |
| 检查运行状态 | `sudo inboxferry status main` |
| 查看最近 50 行日志 | `sudo inboxferry logs main` |
| 轮换客户端授权码或调整阈值 | `sudo inboxferry setup main` |
| 暂停到下次启动 | `sudo inboxferry stop main` |
| 恢复或重启 | `sudo inboxferry start main` 或 `sudo inboxferry restart main` |
| 停止并取消开机自启 | `sudo systemctl disable --now inboxferry@main` |
| 重新启用开机自启并启动 | `sudo systemctl enable --now inboxferry@main` |

**升级**时在仓库目录运行以下命令。安装程序不会改动已保存的凭据或队列。请逐一重启需要升级的路线。

```bash
git pull --ff-only
sudo bash install.sh --install-only
sudo inboxferry restart main
```

## 邮件如何处理

- **从启用时开始。** 初次验证记下当前最大的 UID，跳过旧邮件。之后每 20 秒检查一次，使用只读模式和 `BODY.PEEK[]`。不会删除原件，也不会把未读标为已读。只检查 INBOX，不检查垃圾箱和其他文件夹。
- **只转发一份到固定地址。** 新邮件以授权账号为发件人。正文顶部列出原发件人和时间，后面附原 MIME 正文、内嵌图片和附件。原邮件的抄送、密送和回复地址不会用作投递地址。回复副本会发给转发账号。
- **保护发信额度。** 每条路线分别统计最近 60 分钟内发现的新增邮件数和实际提交尝试数，重试也计入。任一项达到阈值（默认 100）即暂停，继续登记新邮件。一次发现 100 封时会先暂停，不会先发完 100 封。两项都低于阈值后自动恢复。若开启告警，每次暂停只向固定目标尝试发送一次无原文的提示，使用同一 SMTP 通道，失败不重复发送。
- **重启续传。** SQLite 记录 UID、进度、计数和重试时间。发送失败会退避重试，最长间隔 30 分钟。源邮件在重试前被删除或移出 INBOX 时可能无法转发。若服务商已收信但确认响应丢失，重试可能产生重复副本。日志里的 `accepted` 表示 SMTP 服务商已接受提交，最终到达仍受投递策略影响。
- **防止循环。** 跳过带有 `X-InboxFerry` 标记的副本和投递报告。请勿配置相互指向的别名或转发规则，第三方可能剥离标记。来源身份或 UIDVALIDITY 改变时停止，避免错误重放。

## 使用边界与隐私

来源需要支持 993 TLS 上的 IMAP 用户名和密码登录，发信账号需要支持 465 或 587 上的 SMTP AUTH。账号使用完整的常规 ASCII 邮箱地址和客户端密码或授权码。仅支持 OAuth 的账号、要求客户端证书的服务及需要交互式网页登录的流程暂不支持。收件方只需能正常收信。没有历史迁移、双向同步、内容分类或通知机器人。

凭据经 `systemd-creds` 使用本机密钥加密后保存在 `/etc/inboxferry/<名称>.cred`。队列位于 `/var/lib/inboxferry-<名称>/state.db`。程序不会在队列中保存正文或附件，日志仅记录运行状态、UID 和错误类型。**主机管理员有能力读取凭据和运行时内容**。选择可信主机，为每条路线单独生成可撤销的授权码。收到的链接和附件仍可能有害。

## 排错和停用

- 登录失败时，按向导最后显示的阶段核对 IMAP 或 SMTP 的主机名、端口、第三方客户端开关和授权码。发信服务商可能要求单独的授权码。
- 遇到 `UIDVALIDITY changed` 或凭据与数据库不匹配时，保留原文件，检查服务商是否迁移了邮箱。确认要重新建立起点时，先禁用旧路线，再用新名称配置。新路线会跳过当时已有的邮件。
- 停用时先取消该路线开机自启并撤销对应授权码。需要彻底卸载时，先停用所有路线，再移除 `/opt/inboxferry`、`/usr/local/sbin/inboxferry`、`/etc/systemd/system/inboxferry@.service` 并运行 `sudo systemctl daemon-reload`。确认不再需要待发记录后，再分别清理对应凭据和状态目录。

## 测试和许可

```bash
python3 -m unittest discover -s tests -v
```

测试使用保留域名和模拟邮箱。安装 OpenSSL 命令行工具后，TLS 集成测试会在本机回环地址上验证 IMAP、SMTP 465 和 STARTTLS 587，不需要真实邮箱。

[MIT License](LICENSE)
