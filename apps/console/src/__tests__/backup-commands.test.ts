import { describe, expect, it } from "vitest";
import { buildDrillCommand, buildExportCommand, buildRestoreCommand } from "../api/hub-backups";

const id = "cmh-backup-20260910T123456000000Z-0123456789abcdef0123456789abcdef";
const cli = "/opt/cmh/venv/bin/python";
const moduleName = "-m cloud_memory_hub.backup_maintenance";
const online = `docker compose exec -T hub ${cli} ${moduleName}`;

describe("Compose backup commands", () => {
  it("exports and drills the same encrypted archive without stopping Hub", () => {
    const archive = `/backups/${id}.cmh.tar.enc`;
    const file = "--passphrase-file /backups/private-passphrase";
    expect(buildExportCommand(id)).toBe(
      `${online} export --version ${id} --output ${archive} --encrypt ${file}`,
    );
    expect(buildDrillCommand(id)).toBe(`${online} drill --archive ${archive} ${file}`);
  });

  it("uses a distinct private path for an explicit plaintext export", () => {
    const archive = `/backups/${id}.cmh.tar`;
    expect(buildExportCommand(id, false)).toBe(`${online} export --version ${id} --output ${archive}`);
    expect(buildDrillCommand(id, false)).toBe(`${online} drill --archive ${archive}`);
  });

  it("requires a successful stop and leaves restart to the administrator", () => {
    expect(buildRestoreCommand(id)).toBe(
      `docker compose stop hub && docker compose run --rm --no-deps --entrypoint ${cli} hub ${moduleName} restore --writers-stopped --version ${id}`,
    );
  });

  it.each(["", "BACKUP_ID", "../unsafe", id + "\n", id + "; echo bad", id + " --output /tmp/x"])(
    "rejects unsafe or incomplete versions (%j)", (bad) => {
      for (const build of [buildExportCommand, buildDrillCommand, buildRestoreCommand]) {
        expect(() => build(bad)).toThrow("无效的备份版本编号");
      }
    },
  );
});
