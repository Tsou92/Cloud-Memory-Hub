**English** · [简体中文](AGENT_INSTALL.md)

# AI Agent One-Click Deployment & Onboarding Guide

> This guide is for AI agents with terminal access, including **Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes**. Hand this repository URL or this file to your agent to run read-only discovery, confirm once, deploy the Hub, and pair this computer.

## Rules Every Agent Must Follow

1. **Probe first, confirm once:** Run read-only checks on the local environment and summarize the findings and planned action for one user confirmation before deploying or modifying any configuration.
2. **Never read, ask for, or record secrets:** SSH passwords, Hub administrator passwords, and model API keys are entered directly by the user at terminal prompts or in the browser—never written into logs, repositories, or conversation summaries.
3. **Use only official locked scripts and verified artifacts:** Do not hand-write replacement Docker Compose files, disable TLS verification, or skip SHA-256 checksum checks.
4. **Respect platform boundaries:**
   - Device-level automatic memory supports **Apple Silicon Mac (arm64)**, **Windows (amd64)**, and **Linux (x64/arm64 via `systemd --user`; Debian/Ubuntu requires `python3.12-venv`)**. Cursor supports device-level hooks with `additional_context` recall; Windsurf supports silent automatic capture and HTTP MCP on-demand reads (no in-turn injection hook; proprietary `.pb` history is skipped). Intel Macs (`darwin/x86_64`) offer the stdlib-only HTTP MCP / Skill path only.
   - Server NAS release images support **Linux amd64** and **Linux arm64** Docker (physical ARM64 NAS acceptance is tracked separately in `#80`); local Docker must run Linux containers.

---

## Step 1: Read-Only Environment Checks

Run these read-only checks without modifying any files:

1. **OS & architecture:** Confirm whether this computer is macOS arm64 or Windows amd64.
2. **Local Docker:** Check whether `docker info` and `docker compose version` succeed.
3. **Existing SSH NAS aliases (names only, never read private keys):** If `~/.ssh/config` exists, extract only `Host` aliases (excluding `*`) so the user can pick an existing alias.
4. **Installed supported agents:** Check for Claude Code, Codex, OpenCode, Antigravity, DeepSeek Harness, WorkBuddy, and Hermes.

---

## Step 2: Confirm Deployment Choice Once

Summarize the probe results and confirm only two things with the user:

1. **Deployment target:**
   - **NAS Docker (recommended for cross-device sharing):** Confirm the NAS SSH target (such as `USER@NAS` or a detected SSH alias).
   - **Local Docker (this computer only):** Confirm local Docker is running.
2. **First-time setup:** Explain that the installer prints/opens the browser admin page where the user sets the administrator password and configures a model API.

---

## Step 3: Run the Official Bootstrap Script

Use the same locked release entry points as [README](README.md#one-command-nas-deployment):

### Option A: Deploy to NAS Docker

- **Apple Silicon Mac Terminal**:
  ```sh
  (cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
  ```
- **Windows PowerShell**:
  ```powershell
  & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
  ```

### Option B: Deploy to Local Docker

- **Apple Silicon Mac Terminal**:
  ```sh
  (cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
  ```
- **Windows PowerShell**:
  ```powershell
  & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
  ```

If deployment fails, report the exact installer error and missing prerequisite without bypassing verification. See the [NAS & Local Installation Guide](docs/en/nas-installation.md).

---

## Step 4: Browser Initialization & Device Pairing

1. Share the admin URL printed by the installer (for example `https://<nas-tailscale>/hub` or `http://127.0.0.1:8800/hub`).
2. Ask the user to complete in the browser:
   - Sign in with the initial password `admin` and immediately set a new administrator password;
   - Configure and test a memory extraction / Q&A model under **System Settings → Memory Model**;
   - Open **Devices & Connections**, click **Connect Computer**, and choose **Auto-detect local Agents** to generate a one-time pairing command.
3. After the user returns the pairing command, run it to install the local connector, start background sync, and configure detected hosts. Remind the user to review hooks or restart desktop apps when required (for example Codex hook review or restarting DeepSeek Harness desktop). See the [Client Installation Guide](docs/en/client-installation.md).

---

## Step 5: Automatically Link a Git Repository to a Project

To route conversations from a Git repository and its worktrees into a shared project (instead of personal memory):

1. Run inside the target repository:
   ```sh
   cloud-memory-setup repository-key
   ```
   When paired to a single Hub (or given `--config-file <agent.json>`), the output includes both `repository_key` and a direct `register_url`.
2. Ask the user to open `register_url` (shaped like `<Hub-URL>/hub?view=devices&repository_key=<64-hex-fingerprint>`): the console expands the repository binding form with the fingerprint prefilled, ready to confirm in one click.
