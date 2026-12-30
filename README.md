<p align="center">
  <img src="docs/inboxferry.svg" width="100%" alt="InboxFerry · 多个邮箱，一个收件箱" />
</p>

<p align="center">
  <a href="https://github.com/IshimiYokoyama/InboxFerry/releases/latest"><img src="https://img.shields.io/github/v/release/IshimiYokoyama/InboxFerry?label=release&amp;color=106c70" alt="Latest release" /></a>
  <a href="https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml"><img src="https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml/badge.svg" alt="Tests" /></a>
  <img src="https://img.shields.io/badge/Python-3.10%2B-276392" alt="Python 3.10+" />
  <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-8060a8" alt="MIT License" /></a>
</p>

<p align="center"><strong>学校、工作和个人邮箱的新邮件，都转到你常看的收件箱。</strong></p>

<p align="center">
  简体中文 · <a href="README.en.md">English</a>　｜　<a href="#快速开始">快速开始</a> · <a href="#接入多个邮箱">多邮箱示例</a> · <a href="#常用命令">常用命令</a> · <a href="#常见问题">常见问题</a> · <a href="#贡献者">贡献者</a>
</p>

**InboxFerry** 在你的 Linux 服务器上运行。它通过 IMAP 只读检查收件箱，用你授权的 SMTP 账号把新邮件和附件发到指定地址。收件方能正常收信即可，**无需提供目标邮箱密码**。

| 原件留在原处 | 断线后接着转 | 只需出站连接 |
| :--- | :--- | :--- |
| 跳过历史邮件，不删除原件，不改变已读状态。 | 每个来源独立保存进度和队列，重启后继续处理。 | 无需开放 25 端口、设置 MX 记录或运行邮件服务器。 |

## 快速开始

准备一台可信的 Linux 主机，例如 Ubuntu 24.04 或 Debian 12。需要 **systemd 250+**、**Python 3.10+**、Git 和系统 CA 证书。程序只用 Python 标准库。

```bash
git clone --depth 1 https://github.com/IshimiYokoyama/InboxFerry.git && sudo bash InboxFerry/install.sh
```

也可以[下载发行版](https://github.com/IshimiYokoyama/InboxFerry/releases/latest)，解压后在项目目录运行 `sudo bash install.sh`。运行前可查看[安装脚本](install.sh)和[配置向导](inboxferry)。

| 向导步骤 | 需要填写的内容 |
| :--- | :--- |
| **1 · 选择邮箱** | 来源邮箱和一个固定接收地址。请仔细核对接收地址。 |
| **2 · 配置收发** | 填写服务商公布的 IMAP 和 SMTP 主机名。收信用 `993`，发信选 `465` 直接加密或 `587` 强制 STARTTLS。发信账号可单独指定。 |
| **3 · 设置规则** | 可选主题前缀。默认每 20 秒检查一次，滚动一小时保护阈值为 100，暂停时尝试发送一次告警。 |
| **4 · 确认授权** | 确认服务器和收件人，再输入客户端授权码。输入时不回显。验证登录、加密凭据并完成首次扫描后，向导会显示 `Ready / 已启用`。 |

向导不会发测试邮件。看到就绪提示后，给来源邮箱发一封**新邮件**，再检查目标邮箱即可验证完整链路。

> [!IMPORTANT]
> 请先确认邮箱服务商和组织允许转发。来源需支持 IMAP 密码登录，发信账号需支持 SMTP AUTH。使用完整的常规 ASCII 邮箱地址和密码或客户端授权码。仅支持 OAuth、客户端证书或交互式网页登录的账号暂时无法接入。

## 接入多个邮箱

第一次安装会创建名为 `main` 的转发规则。假设你已把学校邮箱接到常用邮箱，并设置了 `[学校]` 前缀，现在想再接一个工作邮箱。

```bash
sudo inboxferry setup work
```

在向导里填入工作邮箱，把接收地址设成同一个常用邮箱，再将前缀设为 `[工作]`。两封邮件到达后，在同一个收件箱里就能看出各自的来源。

| 来源 | 规则名 | 目标收件箱中的主题 |
| :--- | :--- | :--- |
| 学校邮箱 | `main` | **[学校]** 周五选课时间调整 |
| 工作邮箱 | `work` | **[工作]** 项目评审会议纪要 |

每条规则有独立的凭据、队列和限流计数，也可以分别投递到不同地址。每个来源只配置一次，避免重复转发。

> [!TIP]
> 副本以授权的 SMTP 账号发出，正文顶部列出原发件人和时间，随后是原正文、内嵌图片和附件。**直接回复副本会发给转发账号**。要回复原发件人，请回到来源邮箱操作。

## 常用命令

把 `main` 换成对应的规则名即可。例如，查看工作邮箱日志用 `sudo inboxferry logs work`。

| 操作 | 命令 |
| :--- | :--- |
| 列出规则 | `sudo inboxferry list` |
| 检查服务状态 | `sudo inboxferry status main` |
| 查看最近 50 行日志 | `sudo inboxferry logs main` |
| 更新授权码、前缀、检查间隔或阈值 | `sudo inboxferry setup main` |
| 临时暂停或恢复 | `sudo inboxferry stop main` · `sudo inboxferry start main` |
| 重启服务 | `sudo inboxferry restart main` |
| 停止并取消开机自启 | `sudo systemctl disable --now inboxferry@main` |
| 恢复开机自启并立即启动 | `sudo systemctl enable --now inboxferry@main` |

<details>
<summary><strong>升级程序，保留凭据和转发进度</strong></summary>

在用 Git 克隆的仓库目录里执行以下命令。安装完成后，分别重启每条正在运行的规则。

```bash
git pull --ff-only
sudo bash install.sh --install-only
sudo inboxferry restart main
```

</details>

<details>
<summary><strong>停用单条规则或卸载整个程序</strong></summary>

停用时先取消对应规则的开机自启并停止服务，再撤销它的客户端授权码。`stop` 只会临时停止，主机重启后仍可能自动启动。

彻底卸载前请先停用所有规则，再移除 `/opt/inboxferry`、`/usr/local/sbin/inboxferry` 和 `/etc/systemd/system/inboxferry@.service`，运行 `sudo systemctl daemon-reload`。确认待发记录不再需要后，分别清理各条规则的凭据和状态目录。

</details>

## 常见问题

<details>
<summary><strong>突然来了 100 封邮件，会全部转出去吗？</strong></summary>

按默认设置，一次发现 100 封时会在第一封发出前暂停。每条规则分别统计过去 60 分钟内的新增邮件数和提交尝试数，重试也计入提交尝试。任一计数达到阈值就会暂停，期间继续登记新邮件。两个计数都低于阈值后，队列自动恢复。

开启告警时，每次暂停只向固定接收地址尝试发送一封不含原文的通知。告警走同一 SMTP 账号，失败后不会重复发送。

</details>

<details>
<summary><strong>为什么有些邮件没转过来，或者出现了重复副本？</strong></summary>

- 初次验证只记下最大的 UID，随后只读检查 INBOX。其他文件夹、历史邮件、投递报告和带有 `X-InboxFerry` 标记的副本会跳过。请避免让别名和转发规则相互指向。
- 转发失败会逐步延长重试间隔，最长 30 分钟。如果原件在重试前移出 INBOX 或被删除，程序可能无法再取到它。
- 日志里的 `accepted` 表示 SMTP 服务商接受了提交，最终投递仍取决于服务商和收件方。若提交成功但确认响应丢失，重试可能产生重复副本。
- 原邮件的抄送、密送或回复地址不会成为转发目标。每条规则只投递给向导中确认的接收地址。

</details>

<details>
<summary><strong>登录失败或出现 UIDVALIDITY changed，怎么恢复？</strong></summary>

登录失败时，根据向导最后显示的阶段检查主机名、端口、第三方客户端开关和授权码。部分服务商要求收发信使用不同的授权码。

邮箱身份或 UIDVALIDITY 改变时，程序会停止以防重放旧邮件。先保留原有凭据和数据库，确认服务商是否迁移了邮箱。若决定重新建立起点，先禁用原规则，再用新名称配置。新规则会跳过当时已有的邮件。

</details>

<details>
<summary><strong>服务器会保存什么？管理员能看到邮件吗？</strong></summary>

| 数据 | 存储方式 |
| :--- | :--- |
| 凭据 | `systemd-creds` 用本机密钥加密，保存在 `/etc/inboxferry/<名称>.cred`。 |
| 队列 | `/var/lib/inboxferry-<名称>/state.db` 保存 UID、进度、计数和重试时间，不保存正文或附件。 |
| 日志 | 记录运行状态、UID、计数和错误类型。 |

**主机管理员能接触凭据和处理中的邮件内容。** 请使用可信主机，为不同账号单独生成可撤销的授权码，并谨慎打开转发的链接和附件。

</details>

<details>
<summary><strong>开发者如何在没有真实邮箱的情况下测试？</strong></summary>

```bash
python3 -m unittest discover -s tests -v
```

测试使用保留域名和模拟邮箱。安装 OpenSSL 命令行工具后，TLS 集成测试会在本机回环地址上验证 IMAP 和两种 SMTP 加密模式。[查看持续集成结果](https://github.com/IshimiYokoyama/InboxFerry/actions/workflows/tests.yml)

</details>

## 贡献者

<table>
  <tr>
    <td align="center" width="50%">
      <a href="https://github.com/IshimiYokoyama">
        <img src="https://avatars.githubusercontent.com/u/75107749?v=4&amp;s=128" width="64" height="64" alt="" /><br />
        <strong>IshimiYokoyama</strong>
      </a><br />
      <sub>项目发起人及维护者</sub>
    </td>
    <td align="center" width="50%">
      <a href="https://github.com/codex">
        <img src="https://avatars.githubusercontent.com/u/267193182?v=4&amp;s=128" width="64" height="64" alt="" /><br />
        <strong>OpenAI Codex</strong>
      </a><br />
      <sub>AI 编程助手</sub>
    </td>
  </tr>
  <tr>
    <td align="center">确定使用场景和部署方案，参与真实邮箱收发验证。</td>
    <td align="center">编写转发程序、部署脚本、自动化测试和文档，绘制项目插画。</td>
  </tr>
</table>

<p align="center">
  <a href="LICENSE">MIT License</a> · <a href="https://github.com/IshimiYokoyama/InboxFerry/issues">反馈问题</a> · <a href="README.en.md">English</a>
</p>
