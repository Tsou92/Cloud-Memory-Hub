<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — Share project memory. Pick up next turn. Docker, MCP, and session handoff." width="1280">
</p>

<p align="center"><strong>Share project memory. Pick up next turn.</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="Latest Release"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn/index-en.html"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="Website"></a>
</p>

<p align="center">
  <strong>English</strong> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub is an open-source, self-hosted service deployable on a **NAS or local Docker**. Pair each computer once, and supported agents can sync visible messages from normal sessions and recall relevant context on the next turn. Shared projects can be linked to a Git repository or paired standalone. When more detail is needed, MCP tools let agents read original Markdown transcripts, write memories, or save explicit task handoffs.

<p align="center">
  <a href="https://memoryhub.tsounas.cn/index-en.html">Website</a> ·
  <a href="AGENT_INSTALL.en.md">Agent-Assisted Setup</a> ·
  <a href="#first-time-deployment">First-Time Deployment</a> ·
  <a href="#mcp-setup">MCP Setup</a> ·
  <a href="docs/en/client-installation.md">Client Guide</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">Issues</a>
</p>

## Why use it

| Scenario | Single device / single agent | Cloud Memory Hub |
| --- | --- | --- |
| Agree on a plan in Claude Code, then switch to Codex on another computer | Need to re-explain goals and completed work | Codex in the same project with hooks enabled recalls relevant session briefs on the next turn |
| Network is temporarily unavailable at the end of a turn | Relies on local device state and logs | Filtered events wait in the local outbox queue and retry automatically on reconnect |
| Resume work at the exact point on another device | Manually copy next steps and blockers | Save a structured handoff via MCP and load it by `handoff_id` on an authorized device in the same project |

## How session handoff works

[![Cloud Memory Hub session handoff architecture](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **Local queue.** Project hooks (such as Claude Code) capture approved visible prompts and final responses, filter credentials locally, and write to `LocalOutbox`.
2. **Hub admission.** The connector submits events; the Hub verifies device, project, and source authorization, deduplicates redeliveries by stable event identity, and returns a durable receipt.
3. **Next-turn recall.** Codex on another device recalls relevant `session_briefs` via enabled project hooks. When more context is needed, `session_markdown` pages through the original transcript.
4. **Async long-term memory extraction.** Once a model provider is configured, the MemHub Core queue extracts long-term memories in the background, queryable via `memory_search`. Session briefs are readable immediately once the original transcript is accepted.
5. **Explicit MCP handoffs.** For directed handoffs, Device A calls `handoff_save` to store goals, progress, and next steps, and Device B calls `handoff_load` with the returned `handoff_id`.

> **Experimental release.** Keep independent backups/sources for your memories. Full automatic history import currently requires explicit `source_root` configuration for Claude Code, Codex, and DSH sessions. Attachment parsing is currently limited to optional local PDF text-layer and plain-text extraction during history import. While offline, explicit reads can only use the local cache from the last successful read; cross-device automatic recall requires network access. See [Data & Privacy](docs/data-and-privacy.md) for external model data flows.

<a id="first-time-deployment"></a>

## First-Time Deployment

**AI Agent-assisted deployment (recommended).** Share this repository URL or [AGENT_INSTALL.en.md](AGENT_INSTALL.en.md) directly with Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes. The agent performs read-only checks on your local OS, Docker, and SSH NAS aliases, confirms once with you, and runs the official locked bootstrap scripts to complete deployment, pairing, and repository binding.

**Apple Silicon Mac setup wizard.** Download `cloud-memory-hub-setup-<tag>-macos-arm64.zip` from a release containing wizard assets. Verify its checksum, extract it, open `Cloud Memory Hub.command`, and choose Local Docker or NAS. The wizard bundles Python, checks the selected path first, and guides you through missing prerequisites. [Latest Release Assets](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [Usage & Local Build](docs/en/nas-installation.md#start-from-a-clean-computer-setup-wizard)

**Windows NAS setup wizard.** Run the command below in PowerShell, then follow the prompts to enter your NAS SSH details and run preflight checks. Docker and Python do not need to be pre-installed on Windows. [Wizard Guide](docs/en/nas-installation.md#windows-nas-setup-wizard)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

Existing Hub instances can be upgraded in place. Releases that support managed background updates show available versions under **System Settings → Version Updates**. [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [Upgrade Guide](docs/en/troubleshooting.md#upgrade-existing-instance)

<a id="在-nas-安装发行版"></a>
<a id="one-command-nas-deployment"></a>

## 🚀 One-Command NAS Deployment

Enable Docker Compose and SSH on your NAS, and prepare a signed-in Tailscale network or an accessible HTTPS reverse proxy. Your NAS also needs `curl`, `sha256sum`, `tar`, `flock`, and `python3` (the installer checks for these prerequisites without installing them automatically). Run the command for your computer's terminal from any directory, replacing `USER@NAS` with your NAS SSH user and host or an existing SSH alias.

These commands use the [official v0.1.30 release assets](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30).

<!-- website-install:nas -->

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

<!-- /website-install -->

You can also send the command with your NAS address filled in to an agent capable of running terminal commands and ask it to run the command verbatim once and report back the admin URL or any error. The installer handles environment checks, download, checksum verification, and startup.

1. Wait for the installer to print the admin console URL. The first run downloads and imports the container image.
2. On the initialization page opened by the installer, enter `admin` and set your own password to enter the console.
3. Open **Devices & Connections** in the console, click **Connect Computer**, and run the generated command to pair your device.

The installer detects native Tailscale on the NAS or a single official Tailscale container. [First-Install Flags & Manual Deployment](docs/en/nas-installation.md) · [Upgrading Existing Instances](docs/en/troubleshooting.md#upgrade-existing-instance)

<details>
<summary>No NAS? Deploy to local Docker</summary>

Start Docker Engine or Docker Desktop using Linux containers. The default admin console address is `http://127.0.0.1:8800/hub`, accessible only from this computer.

<!-- website-install:local -->

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

<!-- /website-install -->

</details>

## 🔌 Three-Step Setup

1. **Generate a pairing command.** In the Hub under **Devices & Connections**, click **Connect Computer** to generate a pairing link for each computer.
2. **Install the connector.** Run the generated one-line command on the target computer. The installer detects supported local agents automatically. Follow host prompts to review hooks or reload plugins.
3. **Start a session.** Open any directory or blank session in a supported agent. The Hub recalls relevant memories for your prompt and syncs visible messages once the response finishes. Check recent hooks and Hub receipts in the console. See the [Client Guide](docs/en/client-installation.md).

Session handoff transfers task context across turns. Generic MCP also exposes explicit read and handoff tools; see the [Client Guide](docs/en/client-installation.md) for local history import and per-host capture scope.

<a id="mcp-setup"></a>

## Configure MCP for Claude Code and Codex

Generate a connection for Claude Code or Codex under **Devices & Connections** in your Hub, run the generated install command on the target computer, and reload MCP. Verify that `session_briefs` and `handoff_save` appear in the tool list. When using device-level automatic memory, review and trust the user-level hooks in Codex when prompted.

<details>
<summary>Manual Mac client configuration (JSON / TOML)</summary>

Install the Mac client first and download the pairing file for your device from the Hub. Replace the placeholder paths below, then generate config files using the `config_file` path returned by `import` and merge the output into your existing client configuration.

```sh
"/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json" --format codex
```

**Claude Code (JSON)**

```json
{
  "mcpServers": {
    "cloud-memory-hub": {
      "command": "/path/to/installed/bin/cloud-memory-mcp",
      "args": ["--config-file", "/path/to/private/agent.json"]
    }
  }
}
```

**Codex (TOML)**

```toml
[mcp_servers.cloud-memory-hub]
command = "/path/to/installed/bin/cloud-memory-mcp"
args = ["--config-file", "/path/to/private/agent.json"]
```

Connection credentials are managed by the paired private configuration. Reload MCP or start a new session after editing. See [Client Guide](docs/en/client-installation.md) for remote HTTP MCP, Linux/Windows setup, and background retry delivery, and [Agent Access](docs/agent-access.md) for tool parameters and authorization.

</details>

## ✅ Current Support Scope

| Capability | What is implemented & verified |
| --- | --- |
| Cross-device sharing & handoff | Verified with real NAS + two Macs for MCP read/write and task handoff; see [Acceptance Record](docs/reviews/2026-11-10-final-artifact-acceptance.md) for per-release scope. |
| Device-level automatic memory | Pair each computer once so normal directories and blank sessions participate in continuity. See [Verification](docs/verification.md) for actual test coverage across Claude Code, Codex, OpenCode, Hermes, and WorkBuddy. |
| Claude Code CLI / Codex Desktop | Project hooks supported on Apple Silicon Mac. Codex Desktop verified on NAS with real chats for auto-upload and handoff; trust hooks in new projects when prompted. |
| Other integrations | DeepSeek Harness supports user-level plugins. T3 Code supports per-project hooks and incremental source capture. Generic agents can read/write on demand via MCP / Skill. See [Client Guide](docs/client-installation.md). |
| Web console & backups | Manage projects, memories, raw transcripts, device connections, and backups; see [Backup & Recovery](docs/backup-and-recovery.md) for restore procedures and drill scope. |

Memory extraction requires a working model API. When using an external provider, filtered project content is sent to the provider you configure; store API keys only in your private Hub settings page—never in shared memory or public repositories.

## 📚 Documentation

> Note: Core installation, client setup, network proxy, and troubleshooting guides are available in both English and Chinese; ADRs and detailed verification logs are maintained in Chinese.

| What you want to do | Where to go |
| --- | --- |
| First-time install, upgrade, or troubleshoot NAS | [Agent & NAS Installation](docs/en/nas-installation.md) · [Troubleshooting](docs/en/troubleshooting.md) · [Runtime Guide (ZH)](docs/development-runtime.md) |
| Connect agents or enable proxy routing | [Client & Agent Setup](docs/en/client-installation.md) · [Proxy & Network](docs/en/proxy-and-network.md) · [Automatic Recall (ZH)](docs/agent-recall.md) |
| Configure backups or restore history | [Backup, Drill & Restore](docs/en/troubleshooting.md#backup-export-drill-and-restore) · [Backup & Recovery (ZH)](docs/backup-and-recovery.md) |
| See where data lives & when external APIs are called | [Data & Privacy (ZH)](docs/data-and-privacy.md) |
| Reset a forgotten admin password | [Reset Admin Password](docs/en/troubleshooting.md#reset-admin-password) |
| Check delivered vs. planned capabilities | [Release Plan](docs/release-plan.md) · [Requirements](docs/requirements.md) |
| Contribute or report a security issue | [Contributing](CONTRIBUTING.md) · [Engineering](docs/engineering.md) · [Security](SECURITY.md) |

<details>
<summary>Verification evidence, architecture & developer checks</summary>

Historical records retain their respective release versions and test boundaries and do not imply that every new release re-verified all scenarios.

| Topic | Entry |
| --- | --- |
| Release artifacts & real-device acceptance | [Final Artifact Acceptance](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [One-Link Onboarding](docs/reviews/2026-11-10-one-link-onboarding.md) |
| Two-host, Claude CLI & automatic recall | [Self-Service Clients](docs/reviews/2026-11-10-self-service-clients.md) · [Next Turn & Reconnect](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| Web console, models & managed backup | [Browser First Use](docs/reviews/2026-11-10-browser-first-use.md) · [Model Catalog](docs/reviews/2026-11-10-model-catalog.md) · [Managed Backup](docs/reviews/2026-11-10-managed-backup.md) |
| Architecture & upstream reuse | [Architecture Overview](docs/architecture/overview.md) · [Hy-Memory / MemHub Assessment](docs/research/upstream-assessment.md) |
| Website & brand assets | [Product Website](https://memoryhub.tsounas.cn/index-en.html) · [Brand Guidelines](docs/brand/BRAND_GUIDELINES.md) |
| Audit & fixes | [2026-11-16 Audit Fixes](docs/reviews/2026-11-16-audit-fixes.md) |
| Full test plan & design records | [Verification Plan](docs/verification.md) · [Reproducible Checks](docs/development-runtime.md#可复现验证) |

Read [Contributing](CONTRIBUTING.md) before making changes. The baseline repository check is `make check`; runtime, upstream, container, and live agent verification suites are run separately per change, and baseline checks passing do not imply all product capabilities are verified.

</details>

## License & Acknowledgments

Original source code is licensed under **Apache-2.0**; see [LICENSE](LICENSE) and [NOTICE](NOTICE). The memory core reuses [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory); pinned upstream versions, patches, and third-party licenses are preserved in releases.
