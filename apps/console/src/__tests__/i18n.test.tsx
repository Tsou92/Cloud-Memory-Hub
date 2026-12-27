import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";
import { credentialChangeMessage, CredentialChangeError } from "../api/hub-admin-credential";
import { HubError, hubErrorCodeMessage, hubErrorMessage, isAuthExpiredError } from "../api/hub-api";
import { BackupControlError, backupErrorMessage, backupMaintenanceErrorMessage } from "../api/hub-backups";
import { ConflictApiError, conflictErrorMessage } from "../api/hub-conflicts";
import { GovernanceError } from "../api/hub-governance";
import { InvitationError, invitationMessage } from "../api/hub-invitation";
import { PairingError, pairingMessage } from "../api/hub-pairing";
import { ModelApiError, modelErrorMessage } from "../api/model-profiles";
import {
  CATALOGS,
  LANG_COOKIE,
  STORAGE_KEY,
  setActiveLocale,
  translate,
} from "../i18n";
import { devicesEn, devicesZh } from "../i18n/locales/devices";
import { errorsEn, errorsZh } from "../i18n/locales/errors";
import { settingsEn, settingsZh } from "../i18n/locales/settings";
import { shellEn, shellZh } from "../i18n/locales/shell";
import { viewsEn, viewsZh } from "../i18n/locales/views";

const INSTANCE = "11111111-2222-4333-8444-555555555555";
const PROJECT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const LONG_PROJECT_NAME =
  "Cross-Platform Enterprise Shared Memory Hub Integration Workspace Alpha";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function placeholders(text: string): string[] {
  return [...new Set([...text.matchAll(/\{([a-zA-Z0-9_]+)\}/g)].map((m) => m[1]))].sort();
}

function mockConsoleFetch(projectName = "Synthetic Alpha") {
  vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
    const url = String(input);
    if (url.includes("/hub/v1/console/bootstrap")) {
      return jsonResponse({
        schema_version: 1,
        mode: "hub",
        product: "Cloud Memory Hub",
        instance_id: INSTANCE,
        version: "0.1.30",
        build_revision: "a".repeat(12),
        features: [
          "scoped_console_reads",
          "scoped_console_ask",
          "latest_project_handoff",
          "decision_conflicts",
        ],
        projects: [{ scope_id: PROJECT_A, display_name: projectName }],
        next_offset: null,
        global_scope: { scope_id: "global", display_name: "Global Preferences" },
      });
    }
    if (url.includes("/hub/v1/console/dashboard")) {
      return jsonResponse({
        schema_version: 1,
        instance_id: INSTANCE,
        scope_id: PROJECT_A,
        statistics: {
          device_connections: 0,
          agent_connections: 0,
          shared_records: 0,
        },
        memories: { state: "ready", visible_total: 0 },
        distillation: { state: "ready", pending: 0, running: 0, failed: 0 },
        activity_state: "ready",
        missing_timestamps: 0,
        daily_activity: [
          { date: "2026-12-20", count: 0 },
          { date: "2026-12-21", count: 2 },
        ],
      });
    }
    if (url.includes("/hub/v1/console/latest-handoff")) {
      return jsonResponse({
        schema_version: 1,
        instance_id: INSTANCE,
        scope_id: PROJECT_A,
        content_trust: "untrusted_history",
        handoff: null,
      });
    }
    if (url.includes("/hub/v1/console/sources")) {
      return jsonResponse({
        schema_version: 1,
        instance_id: INSTANCE,
        scope_id: PROJECT_A,
        sources: [],
        next_offset: null,
      });
    }
    if (url.includes("/hub/v1/console/read/")) {
      return jsonResponse({
        schema_version: 1,
        authority: "administrator",
        instance_id: INSTANCE,
        scope_id: PROJECT_A,
        operation: "list",
        content_trust: "untrusted_history",
        items: [],
        next_offset: null,
      });
    }
    if (url.includes("/hub/v1/console/conflicts")) {
      return jsonResponse({
        schema_version: 1,
        instance_id: INSTANCE,
        scope_id: PROJECT_A,
        conflicts: [],
        resolved: [],
        pending_count: 0,
      });
    }
    if (url.includes("/hub/v1/admin/devices")) {
      return jsonResponse({ devices: [], computers: [] });
    }
    if (url.includes("/hub/v1/admin/sources")) {
      return jsonResponse({ sources: [] });
    }
    if (url.includes("/hub/v1/admin/automatic/devices")) {
      return jsonResponse({ devices: [] });
    }
    if (url.includes("/hub/v1/admin/automatic/projects")) {
      return jsonResponse({ projects: [] });
    }
    if (url.includes("/hub/v1/admin/model-profiles")) {
      return jsonResponse({ profiles: [] });
    }
    if (url.includes("/hub/v1/admin/sedimentation")) {
      return jsonResponse({ enabled: false });
    }
    if (url.includes("/hub/v1/admin/usage")) {
      return jsonResponse({
        request_count: 0,
        succeeded: 0,
        failed: 0,
        in_flight: 0,
        prompt_tokens: 0,
        completion_tokens: 0,
        total_tokens: 0,
        cost: {
          currency: "USD",
          total: 0,
          priced_requests: 0,
          unpriced_models: [],
          price_table_date: "2026-11-17",
          unit: "USD per 1M tokens",
          prices_source: "builtin",
          categories: {
            history_import: {
              requests: 0,
              succeeded: 0,
              failed: 0,
              cancelled: 0,
              missing_usage_requests: 0,
              priced_requests: 0,
              unpriced_requests: 0,
              prompt_tokens: 0,
              completion_tokens: 0,
              total_tokens: 0,
              estimated_cost: 0,
            },
            daily_operation: {
              requests: 0,
              succeeded: 0,
              failed: 0,
              cancelled: 0,
              missing_usage_requests: 0,
              priced_requests: 0,
              unpriced_requests: 0,
              prompt_tokens: 0,
              completion_tokens: 0,
              total_tokens: 0,
              estimated_cost: 0,
            },
            unknown: {
              requests: 0,
              succeeded: 0,
              failed: 0,
              cancelled: 0,
              missing_usage_requests: 0,
              priced_requests: 0,
              unpriced_requests: 0,
              prompt_tokens: 0,
              completion_tokens: 0,
              total_tokens: 0,
              estimated_cost: 0,
            },
          },
          ask_memory: {
            requests: 0,
            succeeded: 0,
            failed: 0,
            cancelled: 0,
            missing_usage_requests: 0,
            priced_requests: 0,
            unpriced_requests: 0,
            prompt_tokens: 0,
            completion_tokens: 0,
            total_tokens: 0,
            estimated_cost: 0,
          },
          price_sources: [],
        },
      });
    }
    if (url.includes("/hub/v1/admin/backups/status")) {
      return jsonResponse({
        schedule: { schema_version: 1, enabled: false },
        execution: {
          state: "not_run",
          last_backup_id: null,
          last_success_at: null,
          error: null,
        },
        pending_request: null,
        next_due_at: null,
        last_export: null,
        last_verification: null,
      });
    }
    if (url.includes("/hub/v1/admin/backups/versions")) {
      return jsonResponse({ versions: [] });
    }
    if (url.includes("/hub/v1/admin/updates")) {
      return jsonResponse({
        current: "0.1.30",
        latest: "0.1.30",
        check_state: "checked",
        update_available: false,
        managed: true,
        checked_at: "2026-12-26T12:00:00Z",
        job: null,
      });
    }
    return jsonResponse({});
  });
}

describe("Console i18n catalogs, persistence, keyboard, and English rendering", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("maintains exact key and placeholder parity across all locale modules", () => {
    const modules = [
      ["errors", errorsZh, errorsEn],
      ["shell", shellZh, shellEn],
      ["views", viewsZh, viewsEn],
      ["devices", devicesZh, devicesEn],
      ["settings", settingsZh, settingsEn],
    ] as const;

    for (const [, zh, en] of modules) {
      expect(Object.keys(en).sort()).toEqual(Object.keys(zh).sort());
      for (const key of Object.keys(zh)) {
        expect(placeholders(en[key])).toEqual(placeholders(zh[key]));
      }
    }
    expect(Object.keys(CATALOGS.en).sort()).toEqual(
      Object.keys(CATALOGS["zh-CN"]).sort(),
    );
  });

  it("falls back safely for missing keys, unknown locales, and missing placeholders", () => {
    expect(translate("fr-FR", "shell.nav.overview")).toBe("总览");
    expect(translate("en", "nonexistent.translation.key")).toBe(
      "nonexistent.translation.key",
    );
    expect(translate("en", "shell.updateAria", { current: "v0.1.30" })).toBe(
      "Update available: current v0.1.30, latest {latest}",
    );
    expect(translate("zh-CN", "shell.nav.memories")).toBe("记忆库");
    expect(translate("en-GB", "shell.nav.memories")).toBe("Memories");
  });

  it("switches zh-CN -> en, persists localStorage and cmh_lang cookie across remount, and reads cookie when localStorage is empty", async () => {
    mockConsoleFetch();
    const user = userEvent.setup();
    const { unmount } = render(<App />);

    await screen.findByRole("button", { name: "总览" });
    const enBtn = screen.getByRole("button", { name: "EN" });
    await user.click(enBtn);

    expect(await screen.findByRole("button", { name: "Overview" })).toBeTruthy();
    expect(localStorage.getItem(STORAGE_KEY)).toBe("en");
    expect(document.cookie).toContain(`${LANG_COOKIE}=en`);
    expect(document.documentElement.lang).toBe("en");

    unmount();

    // Remount with localStorage intact.
    const remounted = render(<App />);
    expect(await screen.findByRole("button", { name: "Overview" })).toBeTruthy();
    remounted.unmount();

    // Clear localStorage; cookie-only bootstrap should still select English.
    localStorage.clear();
    document.cookie = `${LANG_COOKIE}=en; Path=/`;
    render(<App />);
    expect(await screen.findByRole("button", { name: "Overview" })).toBeTruthy();
  });

  it("supports keyboard navigation between 中文 and EN buttons", async () => {
    mockConsoleFetch();
    const user = userEvent.setup();
    render(<App />);

    await screen.findByRole("button", { name: "总览" });
    const zhBtn = screen.getByRole("button", { name: "中文" });
    const enBtn = screen.getByRole("button", { name: "EN" });

    zhBtn.focus();
    await user.keyboard("{ArrowRight}{Enter}");
    expect(await screen.findByRole("button", { name: "Overview" })).toBeTruthy();
    expect(document.activeElement).toBe(enBtn);

    await user.keyboard("{ArrowLeft} ");
    expect(await screen.findByRole("button", { name: "总览" })).toBeTruthy();
    expect(document.activeElement).toBe(zhBtn);
  });

  it("renders all primary views, History import modal (10 adapter IDs), and all 5 Settings tabs in English", async () => {
    localStorage.setItem(STORAGE_KEY, "en");
    mockConsoleFetch();
    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByRole("button", { name: "Overview" })).toBeTruthy();
    expect(await screen.findByText("Shared Project")).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "Recent Shared Activity" })).toBeTruthy();

    // Memories
    await user.click(screen.getByRole("button", { name: "Memories" }));
    expect(await screen.findByRole("heading", { name: "Memories" })).toBeTruthy();
    expect(screen.getByRole("tab", { name: /Decision Conflicts/ })).toBeTruthy();

    // History + import modal with all 10 adapter IDs verbatim
    await user.click(screen.getByRole("button", { name: "History" }));
    expect(await screen.findByRole("heading", { name: "History" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "Import local sessions" }));
    const dialog = await screen.findByRole("dialog", { name: "Import Existing Local Sessions" });
    for (const adapter of [
      "claude-code",
      "codex",
      "deepseek-harness",
      "t3-code",
      "opencode",
      "workbuddy",
      "hermes",
      "antigravity",
      "cursor",
      "windsurf",
    ]) {
      expect(within(dialog).getByText(adapter)).toBeTruthy();
    }
    await user.click(within(dialog).getByRole("button", { name: "Close" }));

    // Ask
    await user.click(screen.getByRole("button", { name: "Ask" }));
    expect(await screen.findByRole("heading", { name: "Ask" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Switch to Global Preferences" })).toBeTruthy();

    // Devices
    await user.click(screen.getByRole("button", { name: "Devices & Connections" }));
    expect(
      await screen.findByRole("heading", { name: "Devices & Connections" }),
    ).toBeTruthy();

    // Settings + all 5 tabs
    await user.click(screen.getByRole("button", { name: "System Settings" }));
    expect(
      await screen.findByRole("heading", { name: "System Settings" }),
    ).toBeTruthy();
    expect(screen.getByRole("heading", { name: /Model Profiles/ })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Usage & Cost" }));
    expect(
      await screen.findByRole("heading", { name: "Model Usage & Cost Estimate" }),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Backups & Recovery" }));
    expect(await screen.findByRole("heading", { name: "Backup Status" })).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Account & Security" }));
    expect(
      await screen.findByRole("heading", { name: "Change Administrator Password" }),
    ).toBeTruthy();

    await user.click(screen.getByRole("button", { name: "Version Updates" }));
    expect(await screen.findByRole("heading", { name: "Version Updates" })).toBeTruthy();
  });

  it("localizes API error mappers and recognizes auth expiry in both zh-CN and en", () => {
    setActiveLocale("zh-CN", { persist: false });
    const zhAuthCodeMsg = hubErrorCodeMessage("authentication_required", "fallback");
    const zhAuthMsg = hubErrorMessage(new HubError(zhAuthCodeMsg));
    expect(isAuthExpiredError(zhAuthMsg)).toBe(true);
    expect(credentialChangeMessage(new CredentialChangeError("rate_limited"))).toContain("一分钟");
    expect(backupErrorMessage(new BackupControlError("unauthorized"))).toContain("登录");
    expect(backupMaintenanceErrorMessage("backup_drill_failed")).toContain("演练");
    expect(
      conflictErrorMessage(new ConflictApiError("conflict_state_changed", 409, "conflict")),
    ).toContain("冲突");
    expect(new GovernanceError("governance_preview_changed").message).toContain("影响范围");
    expect(invitationMessage(new InvitationError("pairing_not_found"))).toContain("邀请");
    expect(pairingMessage(new PairingError("device_revoked"))).toContain("撤销");
    expect(modelErrorMessage("active_model_profile")).toContain("启用");

    setActiveLocale("en", { persist: false });
    const enAuthCodeMsg = hubErrorCodeMessage("authentication_required", "fallback");
    const enAuthMsg = hubErrorMessage(new HubError(enAuthCodeMsg));
    expect(isAuthExpiredError(enAuthMsg)).toBe(true);
    expect(isAuthExpiredError(zhAuthMsg)).toBe(true);
    expect(credentialChangeMessage(new CredentialChangeError("rate_limited"))).toContain(
      "one minute",
    );
    expect(backupErrorMessage(new BackupControlError("unauthorized"))).toContain("expired");
    expect(backupMaintenanceErrorMessage("backup_drill_failed")).toContain("drill");
    expect(
      conflictErrorMessage(new ConflictApiError("conflict_state_changed", 409, "conflict")),
    ).toContain("changed");
    expect(new GovernanceError("governance_preview_changed").message).toContain("Impact");
    expect(invitationMessage(new InvitationError("pairing_not_found"))).toContain("Invitation");
    expect(pairingMessage(new PairingError("device_revoked"))).toContain("revoked");
    expect(modelErrorMessage("active_model_profile")).toContain("active profile");
  });

  it("handles narrow mobile viewport in English mode with long project names and Escape closing modal", async () => {
    localStorage.setItem(STORAGE_KEY, "en");
    const origMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: query.includes("820px"),
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      mockConsoleFetch(LONG_PROJECT_NAME);
      const user = userEvent.setup();
      render(<App />);

      expect(
        await screen.findByRole("heading", { name: LONG_PROJECT_NAME }),
      ).toBeTruthy();

      const menuBtn = screen.getByRole("button", { name: "Open navigation menu" });
      await user.click(menuBtn);
      await waitFor(() =>
        expect(
          screen.getByRole("button", { name: "Close navigation menu" }).getAttribute(
            "aria-expanded",
          ),
        ).toBe("true"),
      );
      await user.keyboard("{Escape}");
      await waitFor(() =>
        expect(
          screen.getByRole("button", { name: "Open navigation menu" }).getAttribute(
            "aria-expanded",
          ),
        ).toBe("false"),
      );

      // Open Experimental Notice modal and verify Escape closes it.
      await user.click(screen.getByRole("button", { name: /Experimental/ }));
      expect(
        await screen.findByRole("dialog", { name: "Experimental Release & Data Flow" }),
      ).toBeTruthy();
      await user.keyboard("{Escape}");
      await waitFor(() =>
        expect(
          screen.queryByRole("dialog", { name: "Experimental Release & Data Flow" }),
        ).toBeNull(),
      );
    } finally {
      window.matchMedia = origMatchMedia;
    }
  });
});
