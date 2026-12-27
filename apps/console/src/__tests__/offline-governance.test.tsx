import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { setActiveLocale } from "../i18n";
import { I18nProvider } from "../i18n/I18nContext";
import { DevicesView } from "../views/DevicesView";

afterEach(() => {
  vi.unstubAllGlobals();
  localStorage.clear();
  setActiveLocale("zh-CN", { persist: false });
});

function mockJson(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("DevicesView offline governance sync reminders", () => {
  it("renders high-risk offline reminder in Chinese and English", async () => {
    const deviceId = "11111111-1111-4111-8111-111111111111";
    const scopeId = "22222222-2222-4222-8222-222222222222";
    vi.stubGlobal(
      "fetch",
      vi.fn(async (input: RequestInfo | URL) => {
        const url = String(input);
        if (url.includes("/hub/v1/devices")) {
          return mockJson({
            devices: [
              {
                device_id: deviceId,
                display_name: "Stale Laptop",
                computer_id: null,
                revision: 1,
                status: "active",
                grants: [{ scope_id: scopeId, permissions: ["events:write", "history:read", "memory:read"] }],
                created_at: "2026-12-01T00:00:00+00:00",
              },
            ],
            computers: [],
          });
        }
        if (url.includes("/hub/v1/sources")) {
          return mockJson({ sources: [] });
        }
        if (url.includes("/hub/v1/automatic/status")) {
          return mockJson({ devices: [] });
        }
        if (url.includes("/hub/v1/governance/offline-devices")) {
          return mockJson({
            schema_version: 1,
            stale_days: 7,
            checked_at: "2026-12-27T00:00:00+00:00",
            active_devices: 1,
            stale_devices: 1,
            rules_pending_devices: 1,
            high_risk_devices: 1,
            devices: [
              {
                device_id: deviceId,
                display_name: "Stale Laptop",
                computer_id: null,
                revision: 1,
                last_seen_at: "2026-12-10T00:00:00+00:00",
                last_sync_at: "2026-12-10T00:00:00+00:00",
                offline_days: 17,
                status: "long_offline_rules_pending",
                recommended_action: "revoke_or_reconnect",
                pending_governance_scopes: [
                  {
                    scope_id: scopeId,
                    current_sequence: 3,
                    acked_sequence: 1,
                    lag_operations: 2,
                  },
                ],
              },
            ],
          });
        }
        return mockJson({ items: [] });
      }),
    );

    localStorage.setItem("cmh_console_locale", "zh-CN");
    const { unmount } = render(
      <I18nProvider>
        <DevicesView instance="inst-1" project={null} onOpenCreateProject={() => undefined} />
      </I18nProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText("离线设备治理规则同步提醒")).toBeTruthy();
      expect(screen.getByText("高风险：离线 17 天且待同步规则")).toBeTruthy();
    });
    unmount();

    localStorage.setItem("cmh_console_locale", "en");
    render(
      <I18nProvider>
        <DevicesView instance="inst-1" project={null} onOpenCreateProject={() => undefined} />
      </I18nProvider>,
    );
    await waitFor(() => {
      expect(screen.getByText("Offline device governance sync reminder")).toBeTruthy();
      expect(screen.getByText("High risk: offline 17d, rules pending")).toBeTruthy();
    });
  });
});
