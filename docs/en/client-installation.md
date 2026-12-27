**English** · [简体中文](../client-installation.md)

# Device & Agent Self-Service Setup

Cloud Memory Hub runs in Docker on your NAS (or local machine). Each computer installs a lightweight connector that configures MCP, Skill, and supported automatic memory hooks for existing agents. Memory storage and model connections stay centrally managed on the Hub.

## Connect a Whole Computer

In **Devices & Connections**, click **Connect Computer**, choose **Auto-detect local Agents**, and run the generated command on the target computer. The installer detects supported hosts, prepares the connector, and configures each detected agent under one device identity. You can also target a single agent. Follow any host prompt to review hooks or reload plugins, then open any normal directory, repository, worktree, or blank session.

- **Apple Silicon Mac, Windows x64, and Linux x64/arm64:** Device-level automatic memory supports Claude Code, Codex, OpenCode, Hermes, DeepSeek Harness, standalone Antigravity, and Cursor (`additional_context` recall + MCP + history import).
- **Windsurf:** Supports device-level automatic capture (silent `{}` hook), Cascade JSONL history import (proprietary `.pb` files are explicitly skipped), and HTTP MCP (`serverUrl`) on-demand reads; Windsurf does not expose an in-turn context injection hook.
- **Apple Silicon Mac:** WorkBuddy supports user-level automatic memory via its bundled plugin manager.
- **Linux desktop prerequisite:** On Debian/Ubuntu, install `python3.12-venv` before running the client installer so `ensurepip` is available. Background queued delivery uses `systemd --user` (`service_session_unavailable` when no user bus exists).
- **Intel Mac (`darwin/x86_64`):** The locked `cryptography` dependency has no Intel Mac wheel, so only the stdlib-only `connect.py` HTTP MCP / Skill path is provided (no binary client bundle).
- **Other platforms or hosts without user-level hooks:** Use MCP for on-demand reads and writes. See [Verification Record](../verification.md) and [Platform Expansion Review](../reviews/2026-12-27-platform-expansion.md) for exact host test coverage.

By default, sessions write to personal memory. To route a Git repository (and its worktrees) into a shared project, open the project's **Automatically bind repository** panel and register the fingerprint printed by:

```sh
cloud-memory-setup repository-key
```

> **Development branch (not in `v0.1.30`):** If a computer was paired before a repository was registered, administrators can grant access per device from **Devices & Connections → Project Device Grants** without re-pairing. Un-authorized devices never fall back to storing project content in personal memory, and prior queued events are not migrated automatically.

To enable or disable device-level hooks on an existing pairing after upgrading the client:

```sh
cloud-memory-setup automation --device --agent codex --config-file <path-to-agent.json>
cloud-memory-setup automation-disable --agent codex --config-file <path-to-agent.json>
```

## One-Link Pairing for a Specific Project

When using Clash, Shadowrocket, or terminal proxies, see [Proxy & Network Guide](proxy-and-network.md).

1. Select or create a shared project in the console, open **Devices & Connections**, and click **Connect New Agent**.
2. Enter a recognizable device name, choose your agent, and generate a 10-minute one-time pairing link.
   - **OpenCode 2.2+:** Configures automatic capture and recall via project plugin on Apple Silicon Mac. Restart OpenCode inside the bound directory.
   - **T3 Code / Antigravity:** Select `Claude Code` or `Codex` for those thread providers, or `T3 Code (Antigravity)` (`--agent antigravity` or `--agent t3-code`) for Antigravity threads or standalone Antigravity.
   - **Unified T3 Code capture:** For multi-provider or worktree-heavy T3 Code usage, configure `adapter_id = "t3-code"` with `cloud-memory-connector collect` / `collect-watch` against `~/.t3/userdata/statev2.sqlite` (see [local source capture](../source-capture.md)).
3. Run the generated command (or paste the prompt into your agent). Pass `--workspace <dir>` to bind an existing folder, or `--managed-workspace` on Apple Silicon Mac to prepare a dedicated project folder.
4. Reload MCP as prompted. On first open in Codex, review and trust the newly installed hooks.
5. Verify in **Devices & Connections → Onboarding Diagnostics** that both upload receipt and next-turn recall succeed from a second device.

Never share short-lived pairing links publicly. Long-lived device credentials stay in local private config files and are never printed in setup summaries or Skills. Retry the exact same link after transient network errors without deleting local state.

## Hermes Terminal Automation

If device-level setup reports that the plugin is still disabled, run `hermes plugins enable cloud-memory-hub` under the same `HERMES_HOME` and open a new terminal session. For project-bound manual setup:

```sh
"/path/to/installed/bin/cloud-memory-setup" automation --agent hermes --config-file "/path/to/private/agent.json" --workspace "/path/to/project"
hermes plugins enable cloud-memory-hub
```

Restart the Hermes gateway after enabling, then verify upload and recall in Onboarding Diagnostics.

## DeepSeek Harness Automatic Capture

For DSH Desktop, open the app once and quit it fully before running the pairing command in a system terminal. For existing pairings or custom CLI profiles:

```sh
cloud-memory-setup automation --device --agent dsh --config-file /path/to/private/agent.json
dsh plugin --profile desktop add /path/to/Memory-Hub/packages/dsh-plugin
```

Restart DSH and open a normal session to verify receipts and recall.

## Advanced: Mac Local Connector

For manual JSON pairing files on Apple Silicon Mac:

1. Verify the release checksum, extract the archive, and run `sh install.sh` (without `sudo`). Note the printed command directory (default `~/Library/Application Support/CloudMemoryHub/client-releases`).
2. Download a device pairing JSON file from **Devices & Connections → Advanced** and import it:
   ```sh
   "/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
   ```
3. Generate MCP config (add `--format codex` for Codex TOML) and merge it into your agent's existing config without overwriting other servers:
   ```sh
   "/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
   ```

## Background Sync & Status Diagnostics

Install, start, and inspect the per-user background delivery service:

```sh
"/path/to/installed/bin/cloud-memory-setup" service install --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" service start --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" service status --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" status --config-file "/path/to/private/agent.json" --check-remote
```

| Status | Meaning |
| --- | --- |
| `queue.queued` | Filtered events stored locally, waiting for upload |
| `queue.accepted` | Persistently accepted by the Hub (not necessarily distilled yet) |
| `queue.rejected` | Permanently rejected event counts and fixed reason codes |
| `remote.authorized` | Device, project, and source permissions verified right now |
| `remote.unavailable` | Check failed; inspect the fixed error code (do not assume empty memory) |
| `processing.checked` | Sampled up to 5 recent local events for server job status |

Exit codes for `--check-remote`: `3` indicates retryable partial failures; `2` indicates other check failures. Never delete the local queue or regenerate device identity to silence an error.

Stop or remove the service with `service stop` or `service uninstall` (neither deletes pairing config or queued events). On macOS, exit code `126` (`needs_attention`) with passing remote auth commonly means macOS TCC blocked a background launch from `Desktop`—reinstall under `~/Library/Application Support/CloudMemoryHub/client-releases`.

## Two-Device Verification

1. On Device A, ask your agent to remember a synthetic test phrase via Cloud Memory Hub and confirm the tool returns `accepted` and the record appears under **History** in the console.
2. On Device B (paired to the same project), ask the agent to read the latest record via `memory_recent` and confirm it returns the same phrase.
3. For explicit task handoffs, save with `handoff_save` and read back on Device B with `handoff_load` using the returned `handoff_id`.
4. Offline reads serve only the last successful plaintext local cache (`served_from_cache`, `cached_at`, 30-day expiry under `~/.cloud-memory-hub/`); permission and deletion errors are never masked by cache.
