**English** · [运行与升级指南](../development-runtime.md) · [备份与恢复](../backup-and-recovery.md) · [代理与网络](../proxy-and-network.md)

# Troubleshooting & Core Operations

Quick English reference for resetting passwords, reopening setup links, upgrading instances, running encrypted backups/drills, and diagnosing client sync issues. All commands run in the Hub deployment directory on the host (default `~/cloud-memory-hub-install` on NAS, or `~/.cloud-memory-hub/local-server/<project>` for local Docker).

## Reset Admin Password

Forgetting the administrator password does not risk your data—device credentials, project grants, memories, and encryption keys remain intact. Stop the Hub, reset using the same `data`, `config`, and `governance` volumes with hidden input, and start again:

```bash
(
  set +x
  set -e
  IFS= read -r -s -p 'New administrator password: ' cmh_new_password
  printf '\n'
  test -n "$cmh_new_password"
  docker compose stop hub
  printf '%s\n' "$cmh_new_password" | docker compose run --rm -T --no-deps hub reset-admin-password --writers-stopped
  unset cmh_new_password
  docker compose up -d --no-build hub
)
```

- All existing browser sessions are invalidated.
- To restore legacy administrator Bearer compatibility on a password reset (only when required by older automation or rollback), explicitly add `--restore-admin-bearer` after `--writers-stopped`.
- If the command fails, keep `hub` stopped and verify `hub_config` permissions (`0700` dir, `0600` files, owned by UID/GID `1000:1000`).

## Reopen Initial Setup Link

If a brand-new instance still has the default `admin` initial password pending:

```sh
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub setup-link
```

Open the printed URL in your browser to finish password setup. The command never prints or overwrites an existing permanent password. You can also rerun the installer with `--local --open-admin` (or `-Local -OpenAdmin` on PowerShell).

## Upgrade Existing Instance

Managed instances with the `updater` sidecar enabled can upgrade directly from **System Settings → Version Updates**. For manual upgrades (preserving all volumes, project name, ports, and credentials):

1. Verify the candidate image checksum, platform, and `org.opencontainers.image.revision`. Keep the old image for fallback.
2. Back up your Compose file and `.env` privately and update `CMH_IMAGE` to the verified pinned tag.
3. Stop `hub`, take and inspect a cold backup into `/backups`, and restart:

```sh
set -eu
docker compose stop hub
docker compose run --rm --no-deps --entrypoint /opt/cmh/venv/bin/python hub -c 'import json, os; from pathlib import Path; from cloud_memory_hub.config import HubConfig; from cloud_memory_hub.backup_store import create_backup, inspect_backup; root = Path("/backups"); result = create_backup(HubConfig.from_environment(), root, revision=os.environ["CMH_REVISION"]); checked = inspect_backup(root / result["backup_id"]); print(json.dumps({key: checked[key] for key in ("backup_id", "created_at", "file_count", "total_bytes")}))'
docker compose up -d --no-build hub
docker compose ps hub
```

For managed updates profile (`updater`):

```sh
docker compose --profile updates up -d --no-build --pull never hub updater
```

If `.cmh-restore-incomplete.json` appears on any volume, keep `hub` stopped and follow [backup recovery](../backup-and-recovery.md#中途失败与现场保留)—never delete the marker to force startup.

## Backup Export, Drill, and Restore

Check scheduled backups or trigger one immediately:

```sh
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_runtime schedule --every-minutes 1440 --keep 7
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_runtime status
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_runtime request
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_runtime list
```

Export an encrypted archive (recommended; keep the `0600` passphrase file separate from the archive), inspect it, or run an isolated three-volume drill (no service downtime required):

```sh
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_maintenance export --version BACKUP_ID --output /backups/private.cmh.tar.enc --encrypt --passphrase-file /backups/private-passphrase
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_maintenance inspect --archive /backups/private.cmh.tar.enc --passphrase-file /backups/private-passphrase
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub.backup_maintenance drill --archive /backups/private.cmh.tar.enc --passphrase-file /backups/private-passphrase
```

Same-instance rollback requires stopping `hub` first, restoring via a one-off container, and starting `hub` manually only after verifying the result:

```sh
docker compose stop hub
docker compose run --rm --no-deps --entrypoint /opt/cmh/venv/bin/python hub -m cloud_memory_hub.backup_maintenance restore --version BACKUP_ID --writers-stopped
docker compose up -d hub
docker compose ps hub
docker compose exec hub /opt/cmh/venv/bin/python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8800/healthz', timeout=5).status)"
```

## Proxy and Network Issues

See [Connecting Through Proxies](proxy-and-network.md) for `/healthz` checks, `network_action_required`, Clash/Mihomo `DOMAIN,...,DIRECT` rules, Shadowrocket rules, and `NO_PROXY` terminal exports.

## Client Service and Sync Diagnostics

Run the remote diagnostic check on the client computer:

```sh
"/path/to/installed/bin/cloud-memory-setup" status --config-file "/path/to/private/agent.json" --check-remote
```

- `device_authentication_required`: Check whether the device was revoked or re-issued in **Devices & Connections**.
- `source_permission_required`: Check the device's project grants and source binding.
- `needs_attention` with exit code `126` on macOS while remote auth passes: macOS may be blocking background launches from `Desktop`. Reinstall into `~/Library/Application Support/CloudMemoryHub/client-releases` (preserving config and queue).
- Rate limit `429` (`login_rate_limited`): Wait 60 seconds; clients behind the same reverse proxy may share the per-peer window.
- Exit code `3` indicates retryable partial failures; `2` indicates other check failures. Never clear the queue to mask an error.
