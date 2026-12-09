import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const INSTANCE = "11111111-2222-4333-8444-555555555555";
const PROJECT_A = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const PROJECT_B = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("Shell switcher, project creation fence, and Overview drawer", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, "", "/");
  });

  it("auto-selects a single project, renders overview KPIs, and opens the original drawer on activity click", async () => {
    const rawId = "cmhe:99999999-9999-4999-8999-999999999999";
    const handoffId = "cmhe:99999999-9999-4999-8999-999999999998";
    const handoffDocument = {
      goal: "完成隔离环境验收",
      state: "NAS 已完成预检",
      decisions: ["复用现有安装器"],
      blockers: ["等待测试设备"],
      next_steps: ["验证首次接续"],
    };
    const fixtureId = (number: number) =>
      `00000000-0000-4000-8000-${String(number).padStart(12, "0")}`;
    const computers = ["测试 Mac mini", "测试 MacBook", "测试 PC"].map(
      (display_name, index) => ({ computer_id: fixtureId(index + 20), display_name }),
    );
    const devices = Array.from({ length: 6 }, (_, index) => ({
      device_id: fixtureId(index + 1),
      display_name: `测试 Agent ${index + 1}`,
      computer_id: computers[Math.floor(index / 2)].computer_id,
      revision: 1,
      status: "active",
      grants: [{ scope_id: PROJECT_A, permissions: ["history:read"] }],
      created_at: "2026-11-18T01:00:00Z",
    }));
    const sources = devices.map((device, index) => ({
      source_id: fixtureId(index + 10),
      device_id: device.device_id,
      scope_id: PROJECT_A,
      adapter_id: "synthetic",
      display_name: device.display_name,
      device_display_name: device.display_name,
      status: "active",
      device_status: "active",
      revision: 1,
      last_accepted_at: null,
    }));
    let visibleSources = sources;
    let latestDayCount = 0;
    const envelope = JSON.stringify({
      protocol_version: 1,
      event_id: "11111111-1111-4111-8111-111111111111",
      instance_id: INSTANCE,
      device_id: "33333333-3333-4333-8333-333333333333",
      source_id: "44444444-4444-4444-8444-444444444444",
      scope_id: PROJECT_A,
      conversation_id: "66666666-6666-4666-8666-666666666666",
      record_id: "77777777-7777-4777-8777-777777777777",
      revision: 1,
      kind: "conversation_turn",
      occurred_at: "2026-11-18T01:00:00Z",
      privacy_policy: "cmh-credentials-v1",
      content: {
        messages: [{ role: "user", text: "合成验收：重构后台总览交互" }],
      },
    });

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.10",
          build_revision: "a".repeat(12),
          features: ["scoped_console_reads", "scoped_console_ask", "latest_project_handoff"],
          projects: [{ scope_id: PROJECT_A, display_name: "合成项目 Alpha" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.includes("/hub/v1/console/latest-handoff")) {
        expect(JSON.parse(String(init?.body))).toEqual({ scope_id: PROJECT_A });
        return jsonResponse({
          schema_version: 1, instance_id: INSTANCE, scope_id: PROJECT_A,
          content_trust: "untrusted_history",
          handoff: { record_id: handoffId, accepted_at: 1763431200, document: handoffDocument },
        });
      }
      if (url.includes("/hub/v1/console/read/history-get")) {
        expect(JSON.parse(String(init?.body))).toEqual({
          scope_id: PROJECT_A, record_id: handoffId, content_offset: 0,
        });
        return jsonResponse({
          schema_version: 1, authority: "administrator", instance_id: INSTANCE,
          scope_id: PROJECT_A, operation: "history-get", content_trust: "untrusted_history",
          items: [{
            record_id: handoffId, kind: "history", content_offset: 0, next_content_offset: null,
            agent_id: "claude", source_raw_ids: [], layer: null, source: null, session_id: null,
            memory_at: 1763431200,
            content: JSON.stringify({
              ...JSON.parse(envelope),
              kind: "operation",
              content: {
                text: JSON.stringify(handoffDocument),
                metadata: {agent_access_kind: "handoff", agent_access_version: 1},
              },
            }),
          }],
          returned_count: 1, next_offset: null, candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/console/dashboard")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          generated_at: "2026-11-18T02:00:00Z",
          statistics: {
            device_connections: visibleSources.length,
            agent_connections: visibleSources.length,
            shared_records: 18,
            handoffs: 4,
          },
          computers: { authorized: 3, unassigned_connections: 0 },
          record_types: [
            { kind: "conversation", label: "会话记录", count: 12 },
            { kind: "remember", label: "保存的记忆", count: 2 },
            { kind: "handoff", label: "任务交接", count: 4 },
            { kind: "other", label: "其他记录", count: 0 },
          ],
          daily_activity: [
            { date: "2026-11-12", count: 12 },
            { date: "2026-11-13", count: 0 },
            { date: "2026-11-14", count: 0 },
            { date: "2026-11-15", count: 0 },
            { date: "2026-11-16", count: 0 },
            { date: "2026-11-17", count: 0 },
            { date: "2026-11-18", count: latestDayCount },
          ],
          activity_timezone: "UTC",
          activity_state: "ready",
          missing_timestamps: 0,
        });
      }
      if (url.includes("/hub/v1/console/summary")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope: { scope_id: PROJECT_A, display_name: "合成项目 Alpha" },
          sources: visibleSources,
          sources_total: visibleSources.length,
          next_offset: null,
          visible_memory_total: null,
          visible_history_total: null,
        });
      }
      if (url.includes("/hub/v1/devices")) {
        return jsonResponse({ devices, computers });
      }
      if (url.endsWith("/hub/v1/sources")) {
        return jsonResponse({ sources: visibleSources });
      }
      if (url.includes("/hub/v1/console/read/history-list")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          operation: "history-list",
          content_trust: "untrusted_history",
          items: [
            {
              record_id: rawId,
              kind: "history",
              content: envelope,
              content_offset: 0,
              next_content_offset: null,
              layer: "l1_raw",
              agent_id: "claude",
              session_id: "sess-1",
              source: "home-mac",
              source_raw_ids: [],
              memory_at: 1763431200,
            },
          ],
          returned_count: 1,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/backups/status")) {
        return jsonResponse({
          schedule: { schema_version: 1, enabled: false },
          execution: { schema_version: 1, state: "completed" },
          next_due_at: null,
          pending_request: null,
          supervisor_running: "not_checked",
        });
      }
      if (url.includes("/api/v1/model-profiles")) {
        return jsonResponse([]);
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "合成项目 Alpha" }),
      ).toBeTruthy();
    });
    expect(await screen.findByText("18")).toBeTruthy();
    const kpiRegion = screen.getByRole("region", { name: "项目统计指标" });
    expect(within(kpiRegion).getAllByRole("button")).toHaveLength(4);
    expect(within(screen.getByRole("button", { name: /^已授权设备/ })).getByText("3")).toBeTruthy();
    expect(within(screen.getByRole("button", { name: /^Agent 来源/ })).getByText("6")).toBeTruthy();
    const memoryKpi = within(kpiRegion).getByRole("button", { name: /^长期记忆/ });
    expect(within(memoryKpi).getByText("—")).toBeTruthy();
    expect(within(memoryKpi).getByText("尚未启用整理模型")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^任务交接/ })).toBeNull();
    expect(screen.queryByRole("region", { name: "记录组成" })).toBeNull();
    const deviceOverview = screen.getByRole("region", { name: "已连接设备概览" });
    expect(await within(deviceOverview).findByText("测试 Mac mini")).toBeTruthy();
    expect(within(deviceOverview).getAllByRole("listitem")).toHaveLength(3);
    const trend = () => within(screen.getByRole("region", { name: "七日共享记录趋势" }));
    expect(trend().getByText(/历史补传按接纳日期计入/)).toBeTruthy();
    const checkCapture = await trend().findByRole("button", { name: "接入诊断" });
    expect(trend().getByText(/最近两日暂无接纳/)).toBeTruthy();
    await user.click(checkCapture);
    expect(await screen.findByRole("heading", { name: "接入诊断" })).toBeTruthy();
    latestDayCount = 3;
    const nav = screen.getByRole("navigation", { name: "主要功能导航" });
    await user.click(within(nav).getByRole("button", { name: "总览" }));
    const chart = await trend().findByRole("img", { name: "近七日记录接纳柱状图" });
    expect(within(chart).getByText("3")).toBeTruthy();
    expect(trend().queryByRole("button", { name: "接入诊断" })).toBeNull();

    // Click recent activity item -> opens slide-over OriginalDrawer without navigating away
    await user.click(await screen.findByText("合成验收：重构后台总览交互"));
    expect(
      await screen.findByRole("dialog", { name: "原始记录详情" }),
    ).toBeTruthy();
    expect(screen.getByText("原始信封")).toBeTruthy();
    await user.keyboard("{Escape}");
    expect(await screen.findByRole("heading", { name: "继续上次任务" })).toBeTruthy();
    expect(screen.getByText(handoffDocument.goal)).toBeTruthy();
    expect(screen.getByText(handoffDocument.state)).toBeTruthy();
    expect(screen.getByRole("button", { name: handoffDocument.decisions[0] })).toBeTruthy();
    expect(screen.getByRole("button", { name: handoffDocument.blockers[0] })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: handoffDocument.next_steps[0] }));
    expect(await screen.findByText("记录编号：" + handoffId)).toBeTruthy();
    expect(await screen.findByRole("heading", { name: "任务目标" })).toBeTruthy();

    // A project can have valid computer authorizations after all Agent sources disconnect.
    await user.keyboard("{Escape}");
    visibleSources = [];
    latestDayCount = 0;
    await user.click(within(nav).getByRole("button", { name: "记忆库" }));
    await user.click(within(nav).getByRole("button", { name: "总览" }));
    const authorizedDevices = screen.getByRole("region", { name: "已连接设备概览" });
    expect(await within(authorizedDevices).findAllByText("暂无有效来源")).toHaveLength(3);
    expect(screen.queryByRole("region", { name: "项目接入引导" })).toBeNull();
    expect(trend().queryByRole("button", { name: "接入诊断" })).toBeNull();
  });

  it("hides latest handoff card on overview when project has no explicit handoff", async () => {
    let handoffRequested = false;
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.28",
          build_revision: null,
          features: ["scoped_console_reads", "scoped_console_ask", "latest_project_handoff"],
          projects: [{ scope_id: PROJECT_A, display_name: "合成项目 Alpha" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.includes("/hub/v1/console/latest-handoff")) {
        handoffRequested = true;
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          content_trust: "untrusted_history",
          handoff: null,
        });
      }
      if (url.includes("/hub/v1/console/dashboard")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          generated_at: "2026-11-18T02:00:00Z",
          statistics: {
            device_connections: 1,
            agent_connections: 1,
            shared_records: 5,
            handoffs: 0,
          },
          record_types: [
            { kind: "conversation", label: "会话记录", count: 5 },
            { kind: "remember", label: "保存的记忆", count: 0 },
            { kind: "handoff", label: "任务交接", count: 0 },
            { kind: "other", label: "其他记录", count: 0 },
          ],
          daily_activity: [],
          activity_timezone: "UTC",
          activity_state: "unavailable",
          missing_timestamps: 1,
        });
      }
      if (url.includes("/hub/v1/console/summary")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope: { scope_id: PROJECT_A, display_name: "合成项目 Alpha" },
          sources: [],
          sources_total: 0,
          next_offset: null,
          visible_memory_total: null,
          visible_history_total: null,
        });
      }
      if (url.includes("/hub/v1/devices")) return jsonResponse({ devices: [] });
      if (url.includes("/hub/v1/console/read/history-list")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          operation: "history-list",
          content_trust: "untrusted_history",
          items: [],
          returned_count: 0,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/backups/status")) {
        return jsonResponse({
          schedule: { schema_version: 1, enabled: false },
          execution: { schema_version: 1, state: "not_run" },
          next_due_at: null,
          pending_request: null,
          supervisor_running: "not_checked",
        });
      }
      if (url.includes("/api/v1/model-profiles")) return jsonResponse([]);
      return jsonResponse({}, 404);
    });

    render(<App />);
    await waitFor(() => {
      expect(handoffRequested).toBe(true);
      expect(screen.getByText("5")).toBeTruthy();
    });
    expect(screen.queryByRole("heading", { name: "继续上次任务" })).toBeNull();
    expect(screen.queryByText("当前项目还没有任务交接。")).toBeNull();
    expect(screen.queryByRole("region", { name: "记录组成" })).toBeNull();
    expect(screen.queryByRole("button", { name: /^任务交接/ })).toBeNull();
  });

  it("creates a new project via the modal and remembers selection", async () => {
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.10",
          build_revision: null,
          features: ["scoped_console_reads", "scoped_console_ask"],
          projects: [],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.endsWith("/hub/v1/projects") && init?.method === "POST") {
        return jsonResponse(
          { project_id: PROJECT_B, display_name: "新建合成空间" },
          201,
        );
      }
      if (url.includes("/hub/v1/console/dashboard")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope_id: PROJECT_B,
          generated_at: "2026-11-18T02:00:00Z",
          statistics: {
            device_connections: 0,
            agent_connections: 0,
            shared_records: 0,
            handoffs: 0,
          },
          record_types: [
            { kind: "conversation", label: "会话记录", count: 0 },
            { kind: "remember", label: "保存的记忆", count: 0 },
            { kind: "handoff", label: "任务交接", count: 0 },
            { kind: "other", label: "其他记录", count: 0 },
          ],
          daily_activity: [],
          activity_timezone: "UTC",
          activity_state: "unavailable",
          missing_timestamps: 1,
        });
      }
      if (url.includes("/hub/v1/console/summary")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope: { scope_id: PROJECT_B, display_name: "新建合成空间" },
          sources: [],
          sources_total: 0,
          next_offset: null,
          visible_memory_total: null,
          visible_history_total: null,
        });
      }
      if (url.includes("/hub/v1/devices")) return jsonResponse({ devices: [] });
      if (url.includes("/hub/v1/console/read/history-list")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: PROJECT_B,
          operation: "history-list",
          content_trust: "untrusted_history",
          items: [],
          returned_count: 0,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/backups/status")) {
        return jsonResponse({
          schedule: { schema_version: 1, enabled: false },
          execution: { schema_version: 1, state: "not_run" },
          next_due_at: null,
          pending_request: null,
          supervisor_running: "not_checked",
        });
      }
      if (url.includes("/api/v1/model-profiles")) return jsonResponse([]);
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    await user.click(await screen.findByRole("button", { name: /创建第一个项目/ }));
    const input = await screen.findByLabelText("项目名称");
    await user.type(input, "新建合成空间");
    await user.click(screen.getByRole("button", { name: "创建并进入项目" }));

    await waitFor(() => {
      expect(
        screen.getByRole("heading", { name: "新建合成空间" }),
      ).toBeTruthy();
    });
    expect(localStorage.getItem(`cmh_hub_scope:${INSTANCE}`)).toBe(PROJECT_B);
  });

  it("collapses and expands sidebar cleanly on desktop without mounting backdrop or mobile close button", async () => {
    const originalMatchMedia = window.matchMedia;
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      matches: false,
      media: query,
      onchange: null,
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
        const url = String(input);
        if (url.includes("/hub/v1/console/bootstrap")) {
          return jsonResponse({
            schema_version: 1,
            mode: "hub",
            product: "Cloud Memory Hub",
            instance_id: INSTANCE,
            version: "0.1.11",
            build_revision: null,
            features: ["scoped_console_reads", "scoped_console_ask"],
            projects: [{ scope_id: PROJECT_A, display_name: "合成项目 Alpha" }],
            next_offset: null,
            global_scope: { scope_id: "global", display_name: "全局偏好" },
          });
        }
        if (url.includes("/hub/v1/console/dashboard")) {
          return jsonResponse({
            schema_version: 1,
            instance_id: INSTANCE,
            scope_id: PROJECT_A,
            generated_at: "2026-11-18T02:00:00Z",
            statistics: {
              device_connections: 1,
              agent_connections: 1,
              shared_records: 3,
              handoffs: 0,
            },
            record_types: [],
            daily_activity: [],
            activity_timezone: "UTC",
            activity_state: "unavailable",
            missing_timestamps: 0,
          });
        }
        if (url.includes("/hub/v1/console/summary")) {
          return jsonResponse({
            schema_version: 1,
            instance_id: INSTANCE,
            scope: { scope_id: PROJECT_A, display_name: "合成项目 Alpha" },
            sources: [],
            sources_total: 0,
            next_offset: null,
            visible_memory_total: null,
            visible_history_total: null,
          });
        }
        if (url.includes("/hub/v1/devices")) return jsonResponse({ devices: [] });
        if (url.includes("/hub/v1/console/read/history-list")) {
          return jsonResponse({
            schema_version: 1,
            authority: "administrator",
            instance_id: INSTANCE,
            scope_id: PROJECT_A,
            operation: "history-list",
            content_trust: "untrusted_history",
            items: [],
            returned_count: 0,
            next_offset: null,
            candidate_limit_reached: false,
          });
        }
        if (url.includes("/hub/v1/backups/status")) {
          return jsonResponse({
            schedule: { schema_version: 1, enabled: false },
            execution: { schema_version: 1, state: "completed" },
            next_due_at: null,
            pending_request: null,
            supervisor_running: "not_checked",
          });
        }
        if (url.includes("/api/v1/model-profiles")) return jsonResponse([]);
        return jsonResponse({}, 404);
      });

      const user = userEvent.setup();
      const { container } = render(<App />);

      await waitFor(() => {
        expect(
          screen.getByRole("heading", { name: "合成项目 Alpha" }),
        ).toBeTruthy();
      });

      // Mobile drawer close button must not appear on desktop
      expect(screen.queryByRole("button", { name: "收起导航" })).toBeNull();
      expect(container.querySelector(".cmh-sidebar-backdrop")).toBeNull();

      const collapseBtn = screen.getByRole("button", { name: "收起侧边栏" });
      expect(collapseBtn.getAttribute("aria-expanded")).toBe("true");

      await user.click(collapseBtn);

      const shell = container.querySelector(".cmh-shell");
      const sidebar = container.querySelector(".cmh-sidebar") as HTMLElement;
      expect(shell?.classList.contains("is-sidebar-collapsed")).toBe(true);
      expect(sidebar.hidden).toBe(true);
      // Must NEVER mount backdrop into .cmh-shell CSS Grid on desktop
      expect(container.querySelector(".cmh-sidebar-backdrop")).toBeNull();

      const expandBtn = screen.getByRole("button", { name: "展开侧边栏" });
      expect(expandBtn.getAttribute("aria-expanded")).toBe("false");
      await user.click(expandBtn);

      expect(shell?.classList.contains("is-sidebar-collapsed")).toBe(false);
      expect(sidebar.hidden).toBe(false);
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("opens and closes mobile drawer with backdrop on narrow viewports and clears overlay on desktop resize", async () => {
    const originalMatchMedia = window.matchMedia;
    let mobileMatches = true;
    const listeners = new Set<() => void>();
    window.matchMedia = vi.fn().mockImplementation((query: string) => ({
      get matches() {
        return mobileMatches;
      },
      media: query,
      onchange: null,
      addEventListener: (_event: string, cb: () => void) => listeners.add(cb),
      removeEventListener: (_event: string, cb: () => void) =>
        listeners.delete(cb),
      addListener: vi.fn(),
      removeListener: vi.fn(),
      dispatchEvent: vi.fn(),
    }));

    try {
      vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
        const url = String(input);
        if (url.includes("/hub/v1/console/bootstrap")) {
          return jsonResponse({
            schema_version: 1,
            mode: "hub",
            product: "Cloud Memory Hub",
            instance_id: INSTANCE,
            version: "0.1.11",
            build_revision: null,
            features: ["scoped_console_reads", "scoped_console_ask"],
            projects: [{ scope_id: PROJECT_A, display_name: "合成项目 Alpha" }],
            next_offset: null,
            global_scope: { scope_id: "global", display_name: "全局偏好" },
          });
        }
        if (url.includes("/hub/v1/console/dashboard")) {
          return jsonResponse({
            schema_version: 1,
            instance_id: INSTANCE,
            scope_id: PROJECT_A,
            generated_at: "2026-11-18T02:00:00Z",
            statistics: {
              device_connections: 1,
              agent_connections: 1,
              shared_records: 3,
              handoffs: 0,
            },
            record_types: [],
            daily_activity: [],
            activity_timezone: "UTC",
            activity_state: "unavailable",
            missing_timestamps: 0,
          });
        }
        if (url.includes("/hub/v1/console/summary")) {
          return jsonResponse({
            schema_version: 1,
            instance_id: INSTANCE,
            scope: { scope_id: PROJECT_A, display_name: "合成项目 Alpha" },
            sources: [],
            sources_total: 0,
            next_offset: null,
            visible_memory_total: null,
            visible_history_total: null,
          });
        }
        if (url.includes("/hub/v1/devices")) return jsonResponse({ devices: [] });
        if (url.includes("/hub/v1/console/read/history-list")) {
          return jsonResponse({
            schema_version: 1,
            authority: "administrator",
            instance_id: INSTANCE,
            scope_id: PROJECT_A,
            operation: "history-list",
            content_trust: "untrusted_history",
            items: [],
            returned_count: 0,
            next_offset: null,
            candidate_limit_reached: false,
          });
        }
        if (url.includes("/hub/v1/backups/status")) {
          return jsonResponse({
            schedule: { schema_version: 1, enabled: false },
            execution: { schema_version: 1, state: "completed" },
            next_due_at: null,
            pending_request: null,
            supervisor_running: "not_checked",
          });
        }
        if (url.includes("/api/v1/model-profiles")) return jsonResponse([]);
        return jsonResponse({}, 404);
      });

      const user = userEvent.setup();
      const { container } = render(<App />);

      await waitFor(() => {
        expect(
          screen.getByRole("heading", { name: "合成项目 Alpha" }),
        ).toBeTruthy();
      });

      await user.click(screen.getByRole("button", { name: "打开导航菜单" }));
      expect(container.querySelector(".cmh-sidebar.is-open")).toBeTruthy();
      expect(container.querySelector(".cmh-sidebar-backdrop")).toBeTruthy();
      expect(screen.getByRole("button", { name: "收起导航" })).toBeTruthy();

      // Simulate resizing viewport back to desktop width -> mobile overlay must clear
      mobileMatches = false;
      for (const cb of listeners) cb();

      await waitFor(() => {
        expect(container.querySelector(".cmh-sidebar-backdrop")).toBeNull();
      });
      expect(screen.queryByRole("button", { name: "收起导航" })).toBeNull();
    } finally {
      window.matchMedia = originalMatchMedia;
    }
  });

  it("renders scoped long-term memory KPI, distillation states, navigation, and honest unavailable fallback", async () => {
    let dashboardExtras: Record<string, unknown> = {
      memories: { state: "ready", visible_total: 42 },
      distillation: {
        state: "ready",
        pending: 3,
        running: 1,
        completed: 10,
        failed: 0,
        unknown: 0,
      },
    };
    let modelProfiles: unknown[] = [
      {
        id: "prof-1",
        name: "合成模型",
        provider: "openai",
        model: "gpt-4o-mini",
        is_active: true,
        api_key_configured: true,
        base_url: null,
        created_at: "2026-11-18T00:00:00Z",
      },
    ];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.28",
          build_revision: null,
          features: ["scoped_console_reads", "scoped_console_ask", "latest_project_handoff"],
          projects: [{ scope_id: PROJECT_A, display_name: "合成项目 Alpha" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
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
      if (url.includes("/hub/v1/console/dashboard")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          generated_at: "2026-11-18T02:00:00Z",
          statistics: {
            device_connections: 1,
            agent_connections: 1,
            shared_records: 14,
            handoffs: 0,
          },
          computers: { authorized: 1, unassigned_connections: 0 },
          record_types: [
            { kind: "conversation", label: "会话记录", count: 14 },
            { kind: "remember", label: "保存的记忆", count: 0 },
            { kind: "handoff", label: "任务交接", count: 0 },
            { kind: "other", label: "其他记录", count: 0 },
          ],
          daily_activity: [],
          activity_timezone: "UTC",
          activity_state: "unavailable",
          missing_timestamps: 1,
          ...dashboardExtras,
        });
      }
      if (url.includes("/hub/v1/console/summary")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope: { scope_id: PROJECT_A, display_name: "合成项目 Alpha" },
          sources: [],
          sources_total: 0,
          next_offset: null,
          visible_memory_total: null,
          visible_history_total: null,
        });
      }
      if (url.includes("/hub/v1/devices")) return jsonResponse({ devices: [], computers: [] });
      if (url.includes("/hub/v1/console/read/history-list") || url.includes("/hub/v1/console/read/memory-list")) {
        const operation = url.includes("memory-list") ? "memory-list" : "history-list";
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: PROJECT_A,
          operation,
          content_trust: "untrusted_history",
          items: [],
          returned_count: 0,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/backups/status")) {
        return jsonResponse({
          schedule: { schema_version: 1, enabled: false },
          execution: { schema_version: 1, state: "completed" },
          next_due_at: null,
          pending_request: null,
          supervisor_running: "not_checked",
        });
      }
      if (url.includes("/api/v1/model-profiles")) return jsonResponse(modelProfiles);
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    const kpiRegion = await screen.findByRole("region", { name: "项目统计指标" });
    const memoryKpi = within(kpiRegion).getByRole("button", { name: /^长期记忆/ });
    expect(await within(memoryKpi).findByText("42")).toBeTruthy();
    expect(within(memoryKpi).getByText("进行中 1 · 待提炼 3")).toBeTruthy();
    const memoryHealthRow = screen.getByRole("button", { name: /^长期记忆库/ });
    expect(within(memoryHealthRow).getByText("提炼中")).toBeTruthy();
    expect(screen.queryByRole("region", { name: "记录组成" })).toBeNull();
    expect(screen.queryByRole("heading", { name: "继续上次任务" })).toBeNull();

    // Pending without running
    dashboardExtras = {
      memories: { state: "ready", visible_total: 42 },
      distillation: { state: "ready", pending: 2, running: 0, completed: 12, failed: 0, unknown: 0 },
    };
    const nav = screen.getByRole("navigation", { name: "主要功能导航" });
    await user.click(memoryKpi);
    expect(await screen.findByRole("heading", { name: "记忆库" })).toBeTruthy();

    await user.click(within(nav).getByRole("button", { name: "总览" }));
    const pendingKpi = within(
      await screen.findByRole("region", { name: "项目统计指标" }),
    ).getByRole("button", { name: /^长期记忆/ });
    expect(await within(pendingKpi).findByText("2 条待提炼")).toBeTruthy();
    expect(within(screen.getByRole("button", { name: /^长期记忆库/ })).getByText("待提炼 2")).toBeTruthy();

    // Failed state
    dashboardExtras = {
      memories: { state: "ready", visible_total: 42 },
      distillation: { state: "ready", pending: 0, running: 0, completed: 11, failed: 3, unknown: 0 },
    };
    await user.click(within(nav).getByRole("button", { name: "历史原文" }));
    await user.click(within(nav).getByRole("button", { name: "总览" }));
    expect(await screen.findByText("3 条提炼失败")).toBeTruthy();
    expect(within(screen.getByRole("button", { name: /^长期记忆库/ })).getByText("有失败")).toBeTruthy();

    // Synced state with active model
    dashboardExtras = {
      memories: { state: "ready", visible_total: 45 },
      distillation: { state: "ready", pending: 0, running: 0, completed: 14, failed: 0, unknown: 0 },
    };
    await user.click(within(nav).getByRole("button", { name: "历史原文" }));
    await user.click(within(nav).getByRole("button", { name: "总览" }));
    expect(await screen.findByText("当前范围已提炼的长期记忆")).toBeTruthy();
    const syncedKpi = within(screen.getByRole("region", { name: "项目统计指标" })).getByRole(
      "button",
      { name: /^长期记忆/ },
    );
    expect(within(syncedKpi).getByText("45")).toBeTruthy();
    expect(within(screen.getByRole("button", { name: /^长期记忆库/ })).getByText("已同步")).toBeTruthy();

    // Unavailable state never fakes 0
    dashboardExtras = {
      memories: { state: "unavailable", visible_total: null },
      distillation: { state: "unavailable", pending: 0, running: 0, completed: 0, failed: 0, unknown: 0 },
    };
    modelProfiles = [];
    await user.click(within(nav).getByRole("button", { name: "历史原文" }));
    await user.click(within(nav).getByRole("button", { name: "总览" }));
    const unavailableKpi = within(
      await screen.findByRole("region", { name: "项目统计指标" }),
    ).getByRole("button", { name: /^长期记忆/ });
    expect(await within(unavailableKpi).findByText("尚未启用整理模型")).toBeTruthy();
    expect(within(unavailableKpi).getByText("—")).toBeTruthy();
    expect(within(unavailableKpi).queryByText("0")).toBeNull();
  });
});
