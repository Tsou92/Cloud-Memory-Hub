import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { pendingResponse } from "./pending-response";
import { App } from "../App";
import { FirstConversationCheck } from "../components/FirstConversationCheck";
import { DevicesView } from "../views/DevicesView";

const INSTANCE = "11111111-2222-4333-8444-555555555555";
const SCOPE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const DEV_ID = "dddddddd-dddd-4ddd-8ddd-dddddddddddd";
const READ_DEV_ID = "99999999-9999-4999-8999-999999999999";
const HISTORY_ONLY_DEV_ID = "bbbbbbbb-bbbb-4bbb-8bbb-bbbbbbbbbbbb";
const SRC_ID = "eeeeeeee-eeee-4eee-8eee-eeeeeeeeeeee";
const OTHER_SRC_ID = "ffffffff-ffff-4fff-8fff-ffffffffffff";
const HISTORY_ONLY_SRC_ID = "77777777-7777-4777-8777-777777777777";
const PAIRING_ID = "cccccccc-cccc-4ccc-8ccc-cccccccccccc";
const BACKUP_A = "cmh-backup-20261118T010000000000Z-" + "a".repeat(32);
const BACKUP_B = "cmh-backup-20261117T010000000000Z-" + "b".repeat(32);

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function testConversation(text: string, source: string, role: string, captureKind: string) {
  return {
    kind: "history",
    record_id: `cmhe:${PAIRING_ID}`,
    content: JSON.stringify({
      protocol_version: 1,
      event_id: PAIRING_ID,
      instance_id: INSTANCE,
      device_id: DEV_ID,
      source_id: source,
      scope_id: SCOPE,
      conversation_id: PAIRING_ID,
      record_id: PAIRING_ID,
      revision: 1,
      kind: "conversation_turn",
      occurred_at: null,
      privacy_policy: "cmh-credentials-v1",
      content: {
        messages: [{ role, text }],
        metadata: { capture_kind: captureKind, capture_version: 1 },
      },
    }),
    agent_id: `cmh:${source}`,
    session_id: PAIRING_ID,
    content_offset: 0,
    next_content_offset: null,
    layer: null,
    source: "cloud-memory-hub.agent",
    source_raw_ids: [],
    memory_at: null,
  };
}

describe("Devices management, one-link wizard, and Settings tabs", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
  });

  it("pairs a computer with no selected project and displays device hook evidence", async () => {
    const pairing = pendingResponse();
    let issued = false;
    const invitationSecret = "Z".repeat(43);
    const expiry = "2026-12-04T00:10:00Z";
    const fetcher = vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/hub/v1/devices") return jsonResponse({ devices: [] });
      if (url === "/hub/v1/sources") return jsonResponse({ sources: [] });
      if (url === "/hub/v1/automatic/status") {
        return jsonResponse({
          devices: issued ? [{
            device_id: DEV_ID,
            display_name: "合成电脑",
            agents: [{
              adapter: "codex",
              installed: true,
              queued: 2,
              reported_at: expiry,
              last_hook_at: expiry,
              last_receipt_at: expiry,
              last_recall: "retrieved",
            }],
          }] : [],
        });
      }
      if (url === "/hub/v1/automatic/pairings" && init?.method === "POST") {
        expect(JSON.parse(String(init.body))).toEqual({ display_name: "合成电脑" });
        issued = true;
        return jsonResponse({
          pairing_id: PAIRING_ID,
          origin: "https://memory.example.test",
          expires_at: expiry,
          invitation_secret: invitationSecret,
        }, 201);
      }
      if (url === `/hub/v1/pairings/${PAIRING_ID}`) {
        await pairing.wait();
        return jsonResponse({
          pairing_id: PAIRING_ID,
          scope_id: SCOPE,
          state: "claimed",
          expires_at: expiry,
          device_id: DEV_ID,
          source_id: SRC_ID,
          automation_mode: "device",
        });
      }
      return jsonResponse({}, 404);
    });
    try {
      render(<DevicesView instance={INSTANCE} project={null} onOpenCreateProject={vi.fn()} />);
      await userEvent.click(screen.getByRole("button", { name: "连接电脑" }));
      const dialog = screen.getByRole("dialog", { name: "连接电脑并启用自动记忆" });
      const capabilities = within(within(dialog).getByLabelText("所选 Agent 的能力"));
      await userEvent.click(within(dialog).getByRole("radio", { name: "Codex" }));
      expect(capabilities.getAllByText(/Windows x64/)).toHaveLength(2);
      await userEvent.click(within(dialog).getByRole("radio", { name: "WorkBuddy" }));
      expect(capabilities.getAllByText(/Apple Silicon Mac/)).toHaveLength(2);
      expect(capabilities.queryByText(/Windows x64/)).toBeNull();
      await userEvent.click(within(dialog).getByRole("radio", { name: "Antigravity" }));
      expect(capabilities.getAllByText(/Apple Silicon Mac/)).toHaveLength(2);
      await userEvent.click(within(dialog).getByRole("radio", { name: "自动检测本机 Agent" }));
      await userEvent.type(within(dialog).getByRole("textbox"), "合成电脑");
      await userEvent.click(within(dialog).getByRole("button", { name: "生成 10 分钟连接链接" }));
      await pairing.requested;
      expect(within(dialog).queryByText(/已配对。设备凭证已签发/)).toBeNull();
      await pairing.respond();
      expect(await within(dialog).findByText(/已配对。设备凭证已签发/)).toBeTruthy();
      expect(dialog.textContent).toContain("&mode=device");
      expect(dialog.textContent).not.toContain("--managed-workspace");
      expect(JSON.stringify(sessionStorage)).not.toContain(invitationSecret);
      const diagnostics = await screen.findByRole("region", { name: "自动记忆状态" });
      expect(diagnostics.textContent).toContain("待传 2 条");
      expect(diagnostics.textContent).toContain("回执已确认");
      expect(diagnostics.textContent).toContain("已返回上下文");
    } finally {
      fetcher.mockRestore();
    }
  });

  it("offers pairing when the project has no sending source", async () => {
    const connect = vi.fn();
    render(<FirstConversationCheck instance={INSTANCE} scope={SCOPE} devices={[]} sources={[]} onConnect={connect} />);
    const diagnostic = within(screen.getByRole("region", { name: "接入诊断" }));
    expect(diagnostic.getByText("缺少发送来源")).toBeTruthy();
    expect(diagnostic.getByText("待上传")).toBeTruthy();
    expect(diagnostic.queryByRole("button", { name: "生成测试码" })).toBeNull();
    await userEvent.click(diagnostic.getByRole("button", { name: "开始配对" }));
    expect(connect).toHaveBeenCalledOnce();
  });

  it("displays connected devices directly and generates a 10-minute pairing link in a modal", async () => {
    window.history.replaceState({}, "", "/?view=devices");
    let matchingUpload = false;
    let senderRevision = 1;
    let receiverRevision = 1;
    const uploadQueries: string[] = [];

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
          projects: [{ scope_id: SCOPE, display_name: "多端共享空间" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.endsWith("/hub/v1/devices")) {
        return jsonResponse({
          devices: [
            {
              device_id: DEV_ID,
              display_name: "办公室 Mac mini",
              revision: senderRevision,
              status: "active",
              created_at: "2026-11-18T00:00:00Z",
              grants: [
                {
                  scope_id: SCOPE,
                  permissions: ["events:write", "memory:read", "history:read"],
                },
              ],
            },
            {
              device_id: READ_DEV_ID,
              display_name: "合成接收设备",
              revision: receiverRevision,
              status: "active",
              created_at: "2026-11-18T00:00:00Z",
              grants: [{ scope_id: SCOPE, permissions: ["history:read", "memory:read"] }],
            },
            {
              device_id: HISTORY_ONLY_DEV_ID,
              display_name: "合成历史读取设备",
              revision: 1,
              status: "active",
              created_at: "2026-11-18T00:00:00Z",
              grants: [{ scope_id: SCOPE, permissions: ["history:read"] }],
            },
          ],
        });
      }
      if (url.endsWith("/hub/v1/sources")) {
        return jsonResponse({
          sources: [
            {
              source_id: SRC_ID,
              device_id: DEV_ID,
              scope_id: SCOPE,
              adapter_id: "cloud-memory-hub.agent",
              display_name: "Claude Code",
              revision: 1,
              status: "active",
            },
            {
              source_id: OTHER_SRC_ID,
              device_id: READ_DEV_ID,
              scope_id: SCOPE,
              adapter_id: "cloud-memory-hub.agent",
              display_name: "Codex",
              revision: 1,
              status: "active",
            },
            {
              source_id: HISTORY_ONLY_SRC_ID,
              device_id: HISTORY_ONLY_DEV_ID,
              scope_id: SCOPE,
              adapter_id: "cloud-memory-hub.agent",
              display_name: "仅历史读取",
              revision: 1,
              status: "active",
            },
          ],
        });
      }
      if (url.includes("/hub/v1/console/summary")) {
        return jsonResponse({
          schema_version: 1,
          instance_id: INSTANCE,
          scope: { scope_id: SCOPE, display_name: "多端共享空间" },
          sources: [
            {
              source_id: SRC_ID,
              device_id: DEV_ID,
              scope_id: SCOPE,
              display_name: "Claude Code",
              adapter_id: "cloud-memory-hub.agent",
              status: "active",
              device_display_name: "办公室 Mac mini",
              device_status: "active",
              last_accepted_at: null,
              conversation_received: true,
            },
          ],
          sources_total: 1,
          next_offset: null,
          visible_memory_total: null,
          visible_history_total: null,
        });
      }
      if (url.endsWith("/hub/v1/console/read/history-search")) {
        const { query, scope_id } = JSON.parse(String(init?.body));
        expect(scope_id).toBe(SCOPE);
        uploadQueries.push(query);
        const items = matchingUpload
          ? [testConversation(query, SRC_ID, "user", "visible_hook")]
          : [
              testConversation("旧消息", SRC_ID, "user", "visible_hook"),
              testConversation(query, OTHER_SRC_ID, "user", "visible_hook"),
              testConversation(query, SRC_ID, "assistant", "visible_hook"),
              testConversation(query, SRC_ID, "user", "historical_import"),
            ];
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id,
          operation: "history-search",
          content_trust: "untrusted_history",
          items,
          returned_count: items.length,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.endsWith("/hub/v1/pairings") && init?.method === "POST") {
        return jsonResponse({
          pairing_id: PAIRING_ID,
          invitation_secret: "A".repeat(43),
          expires_at: "2026-11-18T03:00:00Z",
          origin: "https://hub.example.test",
        });
      }
      if (url.endsWith(`/hub/v1/pairings/${PAIRING_ID}`)) {
        return jsonResponse({
          pairing_id: PAIRING_ID,
          scope_id: SCOPE,
          state: "pending",
          expires_at: "2026-11-18T03:00:00Z",
          device_id: null,
          source_id: null,
        });
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    const app = render(<App />);

    // Connected device is shown on main surface (not buried inside <details>)
    expect(
      await screen.findByRole("heading", { level: 3, name: "办公室 Mac mini" }),
    ).toBeTruthy();
    expect(await screen.findByText("最近上传：尚无记录")).toBeTruthy();
    expect(await screen.findByText("已收到会话")).toBeTruthy();
    const card = (name: string) => within(screen.getByRole("heading", { name, level: 3 }).closest("article")!);
    const senderCard = () => card("办公室 Mac mini");
    const receiverCard = () => card("合成接收设备");
    expect(senderCard().getByText("自动化待验证")).toBeTruthy();
    await user.click(senderCard().getByRole("button", { name: "验证自动化" }));
    expect(screen.getByLabelText("发送来源").getAttribute("data-value")).toBe(SRC_ID);
    const confirmButton = () => screen.queryByRole("button", { name: "确认已接续" });
    const currentCode = () =>
      screen.getByText(/这个项目的接续测试码是/).textContent?.match(/CMHTEST[a-f0-9]{20}/)?.[0];
    expect(confirmButton()).toBeNull();
    await user.click(screen.getByRole("button", { name: "生成测试码" }));
    const firstCode = currentCode();
    expect(firstCode).toMatch(/^CMHTEST[a-f0-9]{20}$/);
    await user.click(screen.getByRole("button", { name: "检查本次上传" }));
    expect(await screen.findByRole("button", { name: "检查本次上传" })).toBeTruthy();
    expect(uploadQueries).toEqual([firstCode]);
    expect(confirmButton()).toBeNull();
    expect(screen.getByText(/在配对时绑定的项目目录重新打开 Agent/)).toBeTruthy();
    expect(screen.getByText(/使用 Codex 时，请先按宿主提示审查并信任项目钩子/)).toBeTruthy();
    expect(senderCard().getByText("未收到自动上传")).toBeTruthy();
    expect(senderCard().getByText(/完成一轮对话后重测/)).toBeTruthy();
    matchingUpload = true;
    await user.click(screen.getByRole("button", { name: "检查本次上传" }));
    expect(await screen.findByText("已匹配发送来源和本次测试码。")).toBeTruthy();
    const receiver = screen.getByLabelText("接收来源");
    expect(receiver.getAttribute("data-value")).toBe(OTHER_SRC_ID);
    await user.click(receiver);
    const receiverListbox = screen.getByRole("listbox", { name: "接收来源" });
    expect(within(receiverListbox).getAllByRole("option")).toHaveLength(1);
    await user.keyboard("{Escape}");
    expect(screen.getByText("请说出同一项目最近归档的接续测试码。").textContent).not.toContain(firstCode);
    await user.click(screen.getByRole("button", { name: "确认已接续" }));
    expect(screen.getByText("接续已由你确认（本次检查）。")).toBeTruthy();
    expect(senderCard().getByText("自动采集已验证")).toBeTruthy();
    expect(senderCard().getByText("接续待验证")).toBeTruthy();
    expect(receiverCard().getByText("会话接续已确认")).toBeTruthy();
    expect(JSON.stringify(localStorage)).not.toContain(firstCode);
    await user.click(screen.getByRole("button", { name: "生成新测试码" }));
    expect(currentCode()).not.toBe(firstCode);
    expect(screen.queryByText("接续已由你确认（本次检查）。")).toBeNull();
    expect(confirmButton()).toBeNull();

    app.unmount();
    render(<App />);
    expect(await screen.findByText("自动采集已验证")).toBeTruthy();
    expect(receiverCard().getByText("会话接续已确认")).toBeTruthy();
    await user.click(receiverCard().getByRole("button", { name: "重新验证" }));
    expect(screen.getByLabelText("发送来源").getAttribute("data-value")).toBe(SRC_ID);
    await user.click(screen.getByRole("button", { name: "生成测试码" }));
    await user.click(screen.getByRole("button", { name: "检查本次上传" }));
    await user.click(await screen.findByRole("button", { name: "确认已接续" }));
    expect(screen.getByText("接续已由你确认（本次检查）。")).toBeTruthy();

    receiverRevision += 1;
    await user.click(screen.getByRole("button", { name: "刷新" }));
    expect(await receiverCard().findByText("自动化待验证")).toBeTruthy();
    expect(screen.queryByText("接续已由你确认（本次检查）。")).toBeNull();
    await user.click(screen.getByRole("button", { name: "确认已接续" }));

    senderRevision += 1;
    await user.click(screen.getByRole("button", { name: "刷新" }));
    expect(await senderCard().findByText("自动化待验证")).toBeTruthy();
    expect(receiverCard().getByText("会话接续已确认")).toBeTruthy();

    // Open Connect New Agent modal
    await user.click(screen.getByRole("button", { name: /连接新 Agent/ }));
    const agyRadio = await screen.findByRole("radio", {
      name: "T3 Code (Antigravity)",
    });
    await user.click(agyRadio);
    expect(screen.getByText("可按目录导入（独立版或 T3 Code）")).toBeTruthy();
    await user.click(screen.getByRole("radio", { name: "OpenCode" }));
    expect(screen.getByText("可按目录导入")).toBeTruthy();
    expect(screen.getByText(/OpenCode 2.2 或更新的 2.x 版本/)).toBeTruthy();
    expect(screen.getAllByText("Apple Silicon Mac 项目钩子")).toHaveLength(2);
    await user.click(screen.getByRole("radio", { name: "其他支持 MCP 的 Agent" }));
    expect(screen.getByText("暂无内置导入")).toBeTruthy();
    await user.click(agyRadio);
    const devInput = await screen.findByLabelText(/为这台电脑起一个易识别的设备名/);
    await user.type(devInput, "家里 MacBook Pro");
    await user.click(
      screen.getByRole("button", { name: /生成 10 分钟连接链接/ }),
    );

    await waitFor(() => {
      expect(screen.getByText(/等待目标电脑领取配对/)).toBeTruthy();
    });
    expect(screen.getByText(/https:\/\/hub\.example\.test\/hub\/connect/)).toBeTruthy();
    expect(screen.getByText(/直接粘贴发给 T3 Code \(Antigravity\)/)).toBeTruthy();
  });

  it("renders usage cost estimate and binds selected backup ID into export/restore commands", async () => {
    window.history.replaceState({}, "", "/?view=settings&tab=usage");

    let listState: "all" | "retired" | "unavailable" | "empty" = "all";
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.10",
          build_revision: "a".repeat(12),
          features: ["scoped_console_reads", "scoped_console_ask"],
          projects: [{ scope_id: SCOPE, display_name: "多端共享空间" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.includes("/hub/v1/console/usage")) {
        return jsonResponse({
          request_count: 42,
          succeeded: 41,
          failed: 1,
          in_flight: 0,
          prompt_tokens: 12000,
          completion_tokens: 3000,
          total_tokens: 15000,
          cost: {
            available: true,
            currency: "USD",
            total: 0.0835,
            priced_requests: 40,
            unpriced_models: ["custom-local-llm"],
          },
        });
      }
      if (url.includes("/hub/v1/backups/status")) {
        return jsonResponse({
          schedule: {
            schema_version: 1,
            enabled: true,
            interval_minutes: 1440,
            keep: 7,
            configured_at: "2026-11-18T00:00:00Z",
          },
          execution: {
            schema_version: 1,
            state: "completed",
            last_success_at: "2026-11-18T01:00:00Z",
            last_backup_id: BACKUP_A,
          },
          next_due_at: "2026-11-19T01:00:00Z",
          pending_request: null,
          supervisor_running: "not_checked",
        });
      }
      if (url.includes("/hub/v1/backups/versions")) {
        if (listState === "unavailable") return jsonResponse({}, 503);
        const versions = [
          {
            backup_id: BACKUP_A,
            state: "unverified",
            created_at: "2026-11-18T01:00:00Z",
            revision: "v0.1.10",
            file_count: 9,
            total_bytes: 5242880,
          },
          {
            backup_id: BACKUP_B,
            state: "unverified",
            created_at: "2026-11-17T01:00:00Z",
            revision: "v0.1.9",
            file_count: 8,
            total_bytes: 4194304,
          },
        ];
        return jsonResponse({
          versions: listState === "all" ? versions : listState === "retired" ? versions.slice(0, 1) : [],
        });
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("USD 0.0835")).toBeTruthy();
    expect(screen.getByText(/custom-local-llm/)).toBeTruthy();

    // Switch to Backups tab -> URL updates & backup ID auto-populates command
    await user.click(screen.getByRole("button", { name: "备份与恢复" }));
    expect(window.location.search).toBe("?view=settings&tab=backups");

    await waitFor(() => {
      expect(screen.getAllByText(new RegExp(BACKUP_A)).length).toBeGreaterThan(1);
    });

    await user.click(screen.getByRole("button", { name: "复制恢复命令" }));
    expect(await screen.findByRole("button", { name: "已复制" })).toBeTruthy();

    // Click "填入命令" on the second version row -> command updates to BACKUP_B
    await user.click(screen.getByRole("button", { name: "填入命令" }));
    expect(
      screen.getByText(new RegExp(`restore --writers-stopped --version ${BACKUP_B}`)),
    ).toBeTruthy();
    expect(screen.getByRole("button", { name: "复制恢复命令" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "复制导出命令" }));
    expect(await screen.findByRole("button", { name: "已复制" })).toBeTruthy();
    expect(screen.getByText(/export --version/).textContent).toContain(`/backups/${BACKUP_B}.cmh.tar.enc --encrypt`);
    expect(screen.getByText(/drill --archive/).textContent).toContain(`/backups/${BACKUP_B}.cmh.tar.enc`);
    await user.click(screen.getByRole("switch", { name: "加密导出" }));
    expect(screen.getByText(/export --version/).textContent).toMatch(/\.tar$/);
    expect(screen.getByText(/drill --archive/).textContent).toMatch(/\.tar$/);
    expect(screen.getByRole("button", { name: "复制导出命令" })).toBeTruthy();

    // A refresh must never replace the version that was just rehearsed.
    const refresh = () => user.click(screen.getByRole("button", { name: "刷新版本列表" }));
    listState = "retired";
    await refresh();
    expect(await screen.findByText(/所选版本已不在列表/)).toBeTruthy();
    expect(screen.queryByText(/restore --writers-stopped/)).toBeNull();
    await refresh();
    expect(screen.queryByText(/restore --writers-stopped/)).toBeNull();
    await user.click(screen.getByRole("button", { name: "填入命令" }));
    expect(screen.getByText(/restore --writers-stopped/).textContent).toContain(BACKUP_A);

    listState = "unavailable";
    await refresh();
    await waitFor(() => expect(screen.queryByText(/restore --writers-stopped/)).toBeNull());
    listState = "empty";
    await refresh();
    expect(await screen.findByText(/当前尚未生成任何备份版本/)).toBeTruthy();
    expect(screen.queryByText(/restore --writers-stopped/)).toBeNull();
  });

  it("supplements only the selected paired computer after registration and explicit confirmation", async () => {
    const user = userEvent.setup();
    const first = {
      device_id: DEV_ID, display_name: "办公室", revision: 2, status: "active",
      created_at: "2026-12-08T08:30:00Z",
      grants: [{ scope_id: INSTANCE, permissions: ["memory:read", "sync:read"] }],
    };
    const second = {
      ...first, device_id: READ_DEV_ID, display_name: "家中",
      grants: [{ scope_id: SCOPE, permissions: ["memory:read"] }],
    };
    const inactive = { ...first, device_id: HISTORY_ONLY_DEV_ID, display_name: "已撤销电脑", status: "revoked" };
    const manual = { ...first, device_id: SRC_ID, display_name: "手动配对" };
    const writes: Array<{ url: string; body: unknown }> = [];
    const original = structuredClone(first.grants);
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url === "/hub/v1/devices") return jsonResponse({ devices: [first, second, inactive, manual] });
      if (url === "/hub/v1/sources") return jsonResponse({ sources: [] });
      if (url === "/hub/v1/automatic/status") {
        return jsonResponse({ devices: [first, second, inactive].map((d) => ({ ...d, agents: [] })) });
      }
      if (url === "/hub/v1/automatic/projects") {
        if (init?.method === "POST") return jsonResponse(JSON.parse(String(init.body)), 201);
        return jsonResponse({ repositories: [] });
      }
      if (init?.method === "PUT") {
        const body = JSON.parse(String(init.body));
        writes.push({ url, body });
        first.revision++;
        if (writes.length === 1) return jsonResponse({ detail: "revision_conflict" }, 409);
        first.grants = body.grants;
        return jsonResponse(first);
      }
      return jsonResponse({}, 404);
    });
    render(<DevicesView instance={INSTANCE} project={{ scope_id: SCOPE, display_name: "项目甲" }} onOpenCreateProject={vi.fn()} />);
    await user.click(screen.getByText("让仓库自动归属当前项目"));
    expect(screen.queryByRole("region", { name: "项目设备授权" })).toBeNull();
    await user.type(screen.getByLabelText("Git 仓库指纹"), "a".repeat(64));
    await user.click(screen.getByRole("button", { name: "登记仓库" }));
    const section = within(await screen.findByRole("region", { name: "项目设备授权" }));
    expect(section.getByText("项目未授权")).toBeTruthy();
    expect(section.getByText("项目权限不完整")).toBeTruthy();
    expect(section.getAllByRole("button", { name: /补授权/ })).toHaveLength(2);
    const open = () => user.click(section.getByRole("button", { name: "为办公室补授权" }));
    await open();
    const dialog = within(screen.getByRole("dialog", { name: "确认项目授权" }));
    expect(dialog.getByText(/「办公室」.*「项目甲」.*历史原文/)).toBeTruthy();
    await user.click(dialog.getByRole("button", { name: "取消" }));
    expect(writes).toHaveLength(0);
    await open();
    await user.click(screen.getByRole("button", { name: "确认补授权" }));
    expect((await section.findByRole("alert")).textContent).toContain("已被其他操作修改");
    expect(writes).toHaveLength(1);
    await open();
    await user.click(screen.getByRole("button", { name: "确认补授权" }));
    expect(await section.findByText("项目已授权")).toBeTruthy();
    expect(section.getByText("项目权限不完整")).toBeTruthy();
    expect(section.queryByRole("button", { name: "为办公室补授权" })).toBeNull();
    expect(writes).toEqual([2, 3].map((expected_revision) => ({
      url: `/hub/v1/devices/${DEV_ID}/grants`,
      body: { expected_revision, grants: [
        ...original,
        { scope_id: SCOPE, permissions: ["events:write", "memory:read", "history:read"] },
      ] },
    })));
  });

  it("renders WorkBuddy/Antigravity status and prefills one-click repository_key links", async () => {
    const repoKey = "a".repeat(64);
    const existingKey = "b".repeat(64);
    window.history.replaceState({}, "", `/?view=devices&repository_key=${repoKey}`);

    let registered: Array<{ scope_id: string; repository_key: string }> = [
      { scope_id: SCOPE, repository_key: existingKey },
    ];
    const expiry = "2026-12-08T08:30:00Z";
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.24",
          build_revision: null,
          features: ["scoped_console_reads"],
          projects: [{ scope_id: SCOPE, display_name: "AI Coding" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url === "/hub/v1/devices") return jsonResponse({ devices: [] });
      if (url === "/hub/v1/sources") return jsonResponse({ sources: [] });
      if (url === "/hub/v1/automatic/status") {
        return jsonResponse({
          devices: [
            {
              device_id: DEV_ID,
              display_name: "MacBook",
              agents: [
                {
                  adapter: "workbuddy",
                  installed: true,
                  queued: 0,
                  reported_at: expiry,
                  last_hook_at: expiry,
                  last_receipt_at: expiry,
                  last_recall: "retrieved",
                },
                {
                  adapter: "antigravity",
                  installed: true,
                  queued: 0,
                  reported_at: expiry,
                  last_hook_at: expiry,
                  last_receipt_at: expiry,
                  last_recall: "retrieved",
                },
              ],
            },
          ],
        });
      }
      if (url === "/hub/v1/automatic/projects" && (!init?.method || init.method === "GET")) {
        return jsonResponse({ repositories: registered });
      }
      if (url === "/hub/v1/automatic/projects" && init?.method === "POST") {
        const body = JSON.parse(String(init.body)) as {
          scope_id: string;
          repository_key: string;
        };
        registered = [...registered, body];
        return jsonResponse(body, 201);
      }
      return jsonResponse({}, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    expect(await screen.findByText("WorkBuddy")).toBeTruthy();
    expect(screen.getByText("Antigravity")).toBeTruthy();
    expect(await screen.findByText(existingKey)).toBeTruthy();

    const input = screen.getByLabelText("Git 仓库指纹") as HTMLInputElement;
    expect(input.value).toBe(repoKey);

    await user.click(screen.getByRole("button", { name: "登记仓库" }));
    expect(await screen.findByText(/已登记。拥有当前项目授权的设备/)).toBeTruthy();
    expect(screen.getByText("当前项目已登记仓库（2）")).toBeTruthy();
    expect(screen.getByText(repoKey)).toBeTruthy();
    expect(window.location.search).not.toContain("repository_key=");
  });
});
