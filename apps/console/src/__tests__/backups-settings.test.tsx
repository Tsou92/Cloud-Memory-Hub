import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { BackupsSettingsTab } from "../views/settings/BackupsSettingsTab";

const ID_NEW = "cmh-backup-20261226T020000000000Z-" + "a".repeat(32);
const ID_OLD = "cmh-backup-20261225T020000000000Z-" + "b".repeat(32);

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function mockBackups(statusBody: unknown, versions: unknown[] = []) {
  return vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/hub/v1/backups/status")) return jsonResponse(statusBody);
    if (url.includes("/hub/v1/backups/versions")) return jsonResponse({ versions });
    return jsonResponse({}, 404);
  });
}

const PROTECTION = {
  schema_version: 1,
  internal_backup_encryption: "host_volume_only",
  export_encryption_supported: true,
  export_encryption_format: "scrypt-aes-256-gcm-v1",
  export_recommended: true,
};

const BASE_STATUS = {
  schedule: { schema_version: 1, enabled: false },
  execution: { schema_version: 1, state: "completed", last_backup_id: ID_NEW },
  next_due_at: null,
  pending_request: null,
  supervisor_running: "not_checked",
  storage_protection: PROTECTION,
};

const VERSION_NEW = {
  backup_id: ID_NEW,
  state: "unverified",
  created_at: "2026-12-26T02:00:00Z",
  revision: "v0.1.30",
  file_count: 12,
  total_bytes: 2 * 1024 * 1024,
};

describe("BackupsSettingsTab protection & verification status", () => {
  it("shows internal backup, failed drill error, and recovery guidance", async () => {
    const fetcher = mockBackups(
      {
        ...BASE_STATUS,
        last_export: {
          recorded_at: "2026-12-26T02:05:00Z",
          backup_id: ID_NEW,
          encrypted: true,
          encryption_format: "scrypt-aes-256-gcm-v1",
          outcome: "succeeded",
          error: null,
          bytes: 1024 * 1024,
        },
        last_verification: {
          recorded_at: "2026-12-26T02:06:00Z",
          operation: "drill",
          source_kind: "archive",
          encrypted: true,
          backup_id: null,
          outcome: "failed",
          state: null,
          error: "backup_archive_passphrase_invalid",
          file_count: null,
          total_bytes: null,
        },
      },
      [VERSION_NEW],
    );
    try {
      render(<BackupsSettingsTab />);
      const panel = within(
        await screen.findByRole("region", { name: "保护范围与校验演练状态" }),
      );
      expect(panel.getByText("未静态加密（仅宿主卷权限）")).toBeTruthy();
      expect(panel.getByText("已加密导出（AES-256-GCM）")).toBeTruthy();
      expect(panel.getByText("隔离演练失败")).toBeTruthy();
      expect(panel.getAllByText(/口令不匹配或归档文件已损坏/).length).toBeGreaterThanOrEqual(1);
    } finally {
      fetcher.mockRestore();
    }
  });

  it("warns on plaintext export and stale verification before marking verified", async () => {
    const fetcher = mockBackups(
      {
        ...BASE_STATUS,
        last_export: {
          recorded_at: "2026-12-25T02:05:00Z",
          backup_id: ID_OLD,
          encrypted: false,
          encryption_format: null,
          outcome: "succeeded",
          error: null,
          bytes: 1024 * 1024,
        },
        last_verification: {
          recorded_at: "2026-12-25T02:06:00Z",
          operation: "drill",
          source_kind: "archive",
          encrypted: false,
          backup_id: ID_OLD,
          outcome: "succeeded",
          state: "isolated_import_verified",
          error: null,
          file_count: 10,
          total_bytes: 1024 * 1024,
        },
      },
      [VERSION_NEW],
    );
    try {
      render(<BackupsSettingsTab />);
      const panel = within(
        await screen.findByRole("region", { name: "保护范围与校验演练状态" }),
      );
      expect(panel.getByText("明文导出（含凭证）")).toBeTruthy();
      expect(panel.getByText("早于最新内部备份")).toBeTruthy();
      expect(panel.getByText(/最近一次导出为明文归档/)).toBeTruthy();
    } finally {
      fetcher.mockRestore();
    }
  });

  it("shows verified state when latest backup is encrypted-exported and drilled, and stays compatible with legacy status", async () => {
    const fetcher = mockBackups(
      {
        ...BASE_STATUS,
        last_export: {
          recorded_at: "2026-12-26T02:05:00Z",
          backup_id: ID_NEW,
          encrypted: true,
          encryption_format: "scrypt-aes-256-gcm-v1",
          outcome: "succeeded",
          error: null,
          bytes: 1024 * 1024,
        },
        last_verification: {
          recorded_at: "2026-12-26T02:06:00Z",
          operation: "drill",
          source_kind: "archive",
          encrypted: true,
          backup_id: ID_NEW,
          outcome: "succeeded",
          state: "isolated_import_verified",
          error: null,
          file_count: 12,
          total_bytes: 2 * 1024 * 1024,
        },
      },
      [VERSION_NEW],
    );
    try {
      const { unmount } = render(<BackupsSettingsTab />);
      const panel = within(
        await screen.findByRole("region", { name: "保护范围与校验演练状态" }),
      );
      expect(panel.getByText("隔离演练通过")).toBeTruthy();
      expect(panel.getByText(/最新内部备份已完成加密导出与隔离空卷演练/)).toBeTruthy();
      unmount();
    } finally {
      fetcher.mockRestore();
    }

    const legacyFetcher = mockBackups({
      schedule: { schema_version: 1, enabled: false },
      execution: { schema_version: 1, state: "not_run" },
      next_due_at: null,
      pending_request: null,
      supervisor_running: "not_checked",
    });
    try {
      render(<BackupsSettingsTab />);
      const panel = within(
        await screen.findByRole("region", { name: "保护范围与校验演练状态" }),
      );
      expect(panel.getByText("尚无导出记录")).toBeTruthy();
      expect(panel.getByText("尚未执行校验或演练")).toBeTruthy();
      expect(panel.getByText(/立即请求一次备份/)).toBeTruthy();
    } finally {
      legacyFetcher.mockRestore();
    }
  });
});
