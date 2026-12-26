**English** · [简体中文](../nas-installation.md)

# Install Cloud Memory Hub on a NAS

## Start from a Clean Computer (Setup Wizard)

From a [GitHub Release](https://github.com/Tsou92/Cloud-Memory-Hub/releases) that includes wizard assets, download `cloud-memory-hub-setup-<tag>-macos-arm64.zip` and its matching `.sha256` file. Verify with `shasum -a 256 -c <checksum-file>`, extract, and open `Cloud Memory Hub.command`. The wizard bundles a pinned private Python runtime.

Developers can run `make build-setup-package` from the source tree to generate a local preview bundle `dist/cloud-memory-hub-setup-preview-macos-arm64.zip` and checksum file (requires `uv`). Pass `--lang en` (or set `CMH_LANG=en`) when launching `scripts/setup_wizard.py` directly from a terminal for English prompts.

1. **Local Docker deployment.** The wizard checks Docker Engine and Compose. If Docker is missing, enter `o` to open the [official Docker installation guide](https://docs.docker.com/get-docker/). The wizard waits for Docker and re-checks automatically, or you can press Enter to re-check. Local Docker binds to `127.0.0.1:8800` by default.
2. **NAS deployment.** Provide an SSH target or alias and an existing HTTPS origin, or let the installer use signed-in Tailscale on the NAS. Preflight output highlights any missing command or permission. Reopening the wizard offers to reuse the previous deployment target.

After picking an agent and project, the wizard can deploy and pair your first computer in one flow—or deploy first and connect agents later. Use **Devices & Connections → Verify First Continuity** in the console to confirm upload and next-turn recall using a normal conversation. History import and model settings live in the web console.

Upgrade existing instances in place with official release artifacts, and pair additional computers from the Hub console. [Upgrade Guide](troubleshooting.md#upgrade-existing-instance) · [Client Guide](client-installation.md)

### Windows NAS Setup Wizard

Open Windows PowerShell and run the command below. The wizard checks OpenSSH, prepares a verified temporary Python runtime when needed, and deploys to the NAS over SSH. Windows does not need Docker, Python, or an agent pre-installed.

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

Enter your NAS SSH target or alias. Leave the SSH port blank to follow your SSH config, and leave the HTTPS origin blank to use signed-in Tailscale on the NAS. If the OpenSSH client is missing, the wizard guides you to install it via Windows Optional Features. After fixing any preflight issue, press Enter to re-check or `e` to edit parameters. Once preflight passes, press Enter to deploy or `q` to quit. Set your administrator password in the opened console, then pair your agents.

## One-Command NAS Deployment

Choose the terminal for your computer. Replace `USER@NAS` with your NAS SSH user and host or an existing SSH alias. You can run this from any directory.

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

You can also hand the command (with your NAS address filled in) to an agent with terminal access using:

> Run this installer command verbatim once and wait for it to return. Report the admin console URL or any specific error. Tell me which UI to open if I need to sign in or approve access.

The installer handles SSH, runtime checks, download verification, image loading, and health checks. The first download may take a few minutes. After startup, open the console and pair devices from **Devices & Connections**. To configure the first device on a Mac in the same step, replace `--nas-only` with `--agent codex` or `--agent claude`.

Your NAS needs Linux amd64 (or verified arm64 release archive), Docker Compose, SSH, and signed-in Tailscale or an existing HTTPS reverse proxy. It also needs `curl`, `sha256sum`, `tar`, `flock`, and `python3` (the installer checks for them without installing them). Append Mac/Linux flags before the closing parenthesis, and PowerShell flags at the end of the line. For existing instances, follow the [Upgrade Guide](troubleshooting.md#upgrade-existing-instance).

| Scenario | Mac / Linux | Windows PowerShell |
| --- | --- | --- |
| Multiple Tailscale containers on the NAS | `--tailscale-container tailscale` | `-TailscaleContainer 'tailscale'` |
| Existing HTTPS reverse proxy targeting the loopback port | `--origin https://hub.example.com` | `-Origin 'https://hub.example.com'` |
| Tailscale HTTPS port is already in use | `--serve-port 8444` | `-ServePort 8444` |
| Non-default SSH port | `--ssh-port 2222` | `-SshPort 2222` |

Claude Code CLI and Codex Desktop automatic sync are supported on Apple Silicon Mac. The installer writes project hooks; on first open in Codex, choose **Review hooks** to trust them. Model configuration is only required for long-term memory extraction. See the [Client Guide](client-installation.md) for OpenCode, Hermes, WorkBuddy, DeepSeek Harness, and generic MCP.

After first install completes, open the setup link, enter `admin`, and choose a new password (short passwords, non-ASCII characters, and spaces are supported). To reopen the admin entry later, replace `--nas-only` with `--open-admin` on Mac/Linux, or append `-OpenAdmin` on PowerShell.

## Deploy to Local Docker

Start Docker Engine or Docker Desktop using Linux containers. Release images target Linux amd64; Apple Silicon hosts require amd64 container emulation (or verified arm64 archive). Run the matching command from any directory:

**Mac / Linux Terminal**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

The default console URL is `http://127.0.0.1:8800/hub`, reachable only from this computer without SSH or Tailscale. If port `8800` is busy, add `--port 8890` before the closing parenthesis on Mac/Linux, or `-Port 8890` on PowerShell. To reopen the admin entry, add `--open-admin` or `-OpenAdmin`.

## Connect Other Devices to an Existing Hub

Select the project to share in the console, open **Devices & Connections**, and generate a one-time pairing link for the target computer. Send the generated prompt to your agent on that computer, or run the generated terminal command.

On Apple Silicon Mac, selecting Codex or Claude Code CLI prepares a dedicated folder under `Cloud Memory Hub Projects` by default. Open that folder in the agent and start a new chat. To bind an existing local repository, open it first and pass `--workspace`. Review and trust newly installed Codex hooks when prompted.

## Manual Installation

Run these commands in an **SSH session on the NAS** for a brand-new instance only. For existing instances, use the [Upgrade Guide](troubleshooting.md#upgrade-existing-instance).

Download the NAS image archive, source tarball, and `SHA256SUMS` for the same release from [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) into a new directory on the NAS. Update `CMH_VERSION` to the exact release you downloaded:

```sh
CMH_VERSION=v0.1.30
test -f "cloud-memory-hub-${CMH_VERSION}-linux-amd64.tar.gz" &&
test -f "cloud-memory-hub-${CMH_VERSION}-source.tar.gz" &&
sha256sum --ignore-missing -c SHA256SUMS &&
docker load -i "cloud-memory-hub-${CMH_VERSION}-linux-amd64.tar.gz" &&
tar -xzf "cloud-memory-hub-${CMH_VERSION}-source.tar.gz" &&
cd "cloud-memory-hub-${CMH_VERSION}" &&
printf 'CMH_IMAGE=cloud-memory-hub:%s\n' "$CMH_VERSION"
```

Confirm both files pass checksum verification. Write the printed `CMH_IMAGE=...` line and your `CMH_PUBLIC_ORIGIN=https://...` into the extracted directory's `.env`, then follow the Chinese [first-run guide](../development-runtime.md#发行版首次运行) or the [Troubleshooting & Operations Guide](troubleshooting.md).
