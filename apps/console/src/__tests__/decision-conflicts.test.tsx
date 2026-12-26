import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { App } from "../App";

const INSTANCE = "11111111-2222-4333-8444-555555555555";
const SCOPE = "aaaaaaaa-aaaa-4aaa-8aaa-aaaaaaaaaaaa";
const REC_A = "cmhe:11111111-1111-4111-8111-111111111111";
const REC_B = "cmhe:22222222-2222-4222-8222-222222222222";
const FP_1 = "a".repeat(64);
const FP_2 = "b".repeat(64);

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

function makeConflictList(state: {
  resolved?: boolean;
  revision?: number;
  fingerprint?: string;
  action?: "adopt" | "correct" | "ignore";
  selectedRecordId?: string | null;
  resolvedValue?: string | null;
  rationale?: string;
}) {
  const rev = state.revision ?? 0;
  const fp = state.fingerprint ?? FP_1;
  const item = {
    topic: "存储引擎",
    status: state.resolved ? "resolved" : "pending",
    revision: rev,
    evidence_fingerprint: fp,
    candidates: [
      {
        record_id: REC_B,
        revision: 1,
        value: "Postgres",
        is_correction: false,
        original_text: "决定:存储引擎=Postgres",
        assistant_excerpt: "已按 Postgres 设计。",
        source_id: "src-b",
        source_display_name: "Codex",
        adapter_id: "codex",
        device_id: "dev-b",
        device_display_name: "Ubuntu VM",
        conversation_id: "conv-b",
        accepted_at: 1763431300,
      },
      {
        record_id: REC_A,
        revision: 1,
        value: "SQLite",
        is_correction: false,
        original_text: "决定:存储引擎=SQLite",
        assistant_excerpt: null,
        source_id: "src-a",
        source_display_name: "Claude Code",
        adapter_id: "claude-code",
        device_id: "dev-a",
        device_display_name: "MacBook Pro",
        conversation_id: "conv-a",
        accepted_at: 1763431200,
      },
    ],
    resolution: state.resolved
      ? {
          revision: rev,
          action: state.action ?? "adopt",
          selected_record_id: state.selectedRecordId ?? REC_B,
          resolved_value: state.resolvedValue ?? "Postgres",
          rationale: state.rationale ?? "",
          updated_at: "2026-12-26T10:00:00+00:00",
        }
      : null,
    history: state.resolved
      ? [
          {
            history_id: "hist-1",
            revision: rev,
            action: state.action ?? "adopt",
            selected_record_id: state.selectedRecordId ?? REC_B,
            resolved_value: state.resolvedValue ?? "Postgres",
            rationale: state.rationale ?? "",
            evidence_record_ids: [REC_A, REC_B],
            recorded_at: "2026-12-26T10:00:00+00:00",
            evidence_redacted: false,
          },
        ]
      : [],
  };
  return {
    schema_version: 1,
    instance_id: INSTANCE,
    scope_id: SCOPE,
    content_trust: "untrusted_history",
    pending_count: state.resolved ? 0 : 1,
    resolved_count: state.resolved ? 1 : 0,
    conflicts: state.resolved ? [] : [item],
    resolved: state.resolved ? [item] : [],
  };
}

describe("Decision conflicts console review and adjudication (ADR-0087)", () => {
  beforeEach(() => {
    localStorage.clear();
    sessionStorage.clear();
    window.history.replaceState({}, "", "/?view=memories&section=conflicts");
  });

  it("displays side-by-side originals, opens source drawer, and submits adopt & correct actions", async () => {
    let conflictState = makeConflictList({ resolved: false });
    const resolveCalls: Record<string, unknown>[] = [];

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.30",
          build_revision: null,
          features: [
            "scoped_console_reads",
            "scoped_console_ask",
            "decision_conflicts",
          ],
          projects: [{ scope_id: SCOPE, display_name: "研发项目" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.includes("/hub/v1/console/read/memory-list")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: SCOPE,
          operation: "memory-list",
          content_trust: "untrusted_history",
          items: [],
          returned_count: 0,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.includes("/hub/v1/console/read/history-get")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: SCOPE,
          operation: "history-get",
          content_trust: "untrusted_history",
          items: [
            {
              record_id: REC_B,
              kind: "history",
              content: JSON.stringify({
                kind: "conversation_turn",
                content: {
                  messages: [{ role: "user", text: "决定:存储引擎=Postgres" }],
                },
              }),
              content_offset: 0,
              next_content_offset: null,
              layer: null,
              agent_id: "cmh:src-b",
              session_id: "conv-b",
              source: "codex",
              source_raw_ids: [],
              memory_at: 1763431300,
            },
          ],
          returned_count: 1,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.endsWith("/hub/v1/console/decision-conflicts")) {
        return jsonResponse(conflictState);
      }
      if (url.endsWith("/hub/v1/console/decision-conflicts/resolve")) {
        const body = JSON.parse(String(init?.body)) as Record<string, unknown>;
        resolveCalls.push(body);
        if (body.action === "adopt") {
          conflictState = makeConflictList({
            resolved: true,
            revision: 1,
            action: "adopt",
            selectedRecordId: String(body.selected_record_id),
            resolvedValue: "Postgres",
            rationale: String(body.rationale ?? ""),
          });
          return jsonResponse({ schema_version: 1, revision: 1, action: "adopt" });
        }
        conflictState = makeConflictList({
          resolved: true,
          revision: 2,
          action: "correct",
          selectedRecordId: null,
          resolvedValue: String(body.resolved_value),
          rationale: String(body.rationale ?? ""),
        });
        return jsonResponse({ schema_version: 1, revision: 2, action: "correct" });
      }
      return jsonResponse({ detail: "not_found" }, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    const card = await screen.findByRole("article", { name: "决定冲突：存储引擎" });
    expect(within(card).getByText("决定:存储引擎=Postgres")).toBeTruthy();
    expect(within(card).getByText("决定:存储引擎=SQLite")).toBeTruthy();
    expect(within(card).getByText(/Ubuntu VM · Codex/)).toBeTruthy();
    expect(within(card).getByText(/MacBook Pro · Claude Code/)).toBeTruthy();

    // Open original drawer from candidate card
    await user.click(within(card).getAllByRole("button", { name: /查看原文/ })[0]);
    expect(await screen.findByRole("dialog")).toBeTruthy();
    await user.keyboard("{Escape}");

    // Enter rationale and adopt Postgres candidate
    await user.type(
      within(card).getByLabelText(/裁决依据/),
      "与多设备方案评审一致",
    );
    await user.click(within(card).getAllByRole("button", { name: /采纳此项/ })[0]);

    await waitFor(() => {
      expect(screen.getByText(/已采纳「存储引擎」/)).toBeTruthy();
    });
    expect(resolveCalls[0]).toMatchObject({
      scope_id: SCOPE,
      topic: "存储引擎",
      action: "adopt",
      expected_revision: 0,
      expected_fingerprint: FP_1,
      selected_record_id: REC_B,
      rationale: "与多设备方案评审一致",
    });

    // Re-adjudicate as explicit correction
    const resolvedCard = await screen.findByRole("article", {
      name: "决定冲突：存储引擎",
    });
    await user.click(within(resolvedCard).getByRole("button", { name: /更正为新结论/ }));
    await user.type(within(resolvedCard).getByLabelText(/更正后的确认结论/), "DuckDB");
    await user.click(within(resolvedCard).getByRole("button", { name: "确认更正" }));

    await waitFor(() => {
      expect(screen.getByText(/已更正「存储引擎」为「DuckDB」/)).toBeTruthy();
    });
    expect(resolveCalls[1]).toMatchObject({
      action: "correct",
      expected_revision: 1,
      resolved_value: "DuckDB",
    });
  });

  it("refreshes conflict evidence when concurrent modification returns 409", async () => {
    let listCalls = 0;

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.includes("/hub/v1/console/bootstrap")) {
        return jsonResponse({
          schema_version: 1,
          mode: "hub",
          product: "Cloud Memory Hub",
          instance_id: INSTANCE,
          version: "0.1.30",
          build_revision: null,
          features: ["scoped_console_reads", "decision_conflicts"],
          projects: [{ scope_id: SCOPE, display_name: "研发项目" }],
          next_offset: null,
          global_scope: { scope_id: "global", display_name: "全局偏好" },
        });
      }
      if (url.includes("/hub/v1/console/read/memory-list")) {
        return jsonResponse({
          schema_version: 1,
          authority: "administrator",
          instance_id: INSTANCE,
          scope_id: SCOPE,
          operation: "memory-list",
          content_trust: "untrusted_history",
          items: [],
          returned_count: 0,
          next_offset: null,
          candidate_limit_reached: false,
        });
      }
      if (url.endsWith("/hub/v1/console/decision-conflicts")) {
        listCalls += 1;
        return jsonResponse(
          makeConflictList({
            resolved: false,
            revision: listCalls > 2 ? 1 : 0,
            fingerprint: listCalls > 2 ? FP_2 : FP_1,
          }),
        );
      }
      if (url.endsWith("/hub/v1/console/decision-conflicts/resolve")) {
        return jsonResponse({ detail: "conflict_state_changed" }, 409);
      }
      return jsonResponse({ detail: "not_found" }, 404);
    });

    const user = userEvent.setup();
    render(<App />);

    const card = await screen.findByRole("article", { name: "决定冲突：存储引擎" });
    await user.click(within(card).getByRole("button", { name: /忽略分歧/ }));

    await waitFor(() => {
      expect(listCalls).toBeGreaterThanOrEqual(3);
    });
  });
});
