import { render, screen, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { UsageSettingsTab } from "../views/settings/UsageSettingsTab";

function jsonResponse(body: unknown, status = 200) {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("UsageSettingsTab", () => {
  it("renders history import vs daily breakdown, ask memory audit, and price sources", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        request_count: 10,
        succeeded: 8,
        failed: 2,
        in_flight: 0,
        prompt_tokens: 3000,
        completion_tokens: 1000,
        total_tokens: 4000,
        cost: {
          available: true,
          currency: "USD",
          unit: "USD per 1M tokens",
          prices_source: "builtin",
          price_table_date: "2026-12-26",
          total: 1.25,
          priced_requests: 9,
          unpriced_requests: 1,
          unpriced_models: ["custom-model"],
          categories: {
            history_import: {
              requests: 3,
              succeeded: 3,
              failed: 0,
              cancelled: 0,
              in_flight: 0,
              missing_usage_requests: 0,
              prompt_tokens: 1000,
              completion_tokens: 400,
              cached_prompt_tokens: 0,
              total_tokens: 1400,
              estimated_cost: 0.4,
              priced_requests: 3,
              unpriced_requests: 0,
              unpriced_models: [],
            },
            daily_operation: {
              requests: 5,
              succeeded: 3,
              failed: 2,
              cancelled: 1,
              in_flight: 0,
              missing_usage_requests: 1,
              prompt_tokens: 1500,
              completion_tokens: 500,
              cached_prompt_tokens: 100,
              total_tokens: 2000,
              estimated_cost: 0.7,
              priced_requests: 4,
              unpriced_requests: 1,
              unpriced_models: ["custom-model"],
            },
            unknown: {
              requests: 2,
              succeeded: 2,
              failed: 0,
              cancelled: 0,
              in_flight: 0,
              missing_usage_requests: 0,
              prompt_tokens: 500,
              completion_tokens: 100,
              cached_prompt_tokens: 0,
              total_tokens: 600,
              estimated_cost: 0.15,
              priced_requests: 2,
              unpriced_requests: 0,
              unpriced_models: [],
            },
          },
          ask_memory: {
            requests: 3,
            succeeded: 2,
            failed: 1,
            cancelled: 1,
            in_flight: 0,
            missing_usage_requests: 1,
            prompt_tokens: 500,
            completion_tokens: 100,
            cached_prompt_tokens: 0,
            total_tokens: 600,
            estimated_cost: 0.2,
            priced_requests: 3,
            unpriced_requests: 0,
            unpriced_models: [],
          },
          price_sources: [
            {
              provider: "Anthropic",
              official_url: "https://docs.anthropic.com/en/docs/about-claude/pricing",
              currency: "USD",
              unit: "USD per 1M tokens",
              verified_date: "2026-12-26",
              effective_note: "Standard tier.",
            },
          ],
        },
      }),
    );
    try {
      render(<UsageSettingsTab />);
      const split = within(await screen.findByRole("region", { name: "历史导入与日常运行分项" }));
      expect(split.getByText("初次历史导入")).toBeTruthy();
      expect(split.getByText("日常运行")).toBeTruthy();
      expect(split.getByText("未知旧记录")).toBeTruthy();
      expect(split.getByText("USD 0.4000")).toBeTruthy();
      expect(split.getByText("USD 0.7000")).toBeTruthy();
      expect(split.getByText("USD 0.1500")).toBeTruthy();
      expect(split.getByText("取消 1")).toBeTruthy();
      expect(split.getByText("缺失用量 1")).toBeTruthy();

      const ask = within(screen.getByRole("region", { name: "问记忆审计统计" }));
      expect(ask.getByText("USD 0.2000")).toBeTruthy();
      expect(ask.getByText("取消 1")).toBeTruthy();
      expect(ask.getByText("缺失用量 1")).toBeTruthy();
      expect(ask.getByText(/不重复累加/)).toBeTruthy();

      expect(screen.getAllByText("2026-12-26")).toHaveLength(2);
      expect(screen.getByText("内置价格表来源与生效说明")).toBeTruthy();
      expect(screen.queryByText(/暂未合并入此整理审计表/)).toBeNull();
    } finally {
      fetcher.mockRestore();
    }
  });

  it("stays compatible with legacy usage responses without category breakdown", async () => {
    const fetcher = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      jsonResponse({
        request_count: 2,
        succeeded: 2,
        failed: 0,
        in_flight: 0,
        prompt_tokens: 100,
        completion_tokens: 50,
        total_tokens: 150,
        cost: {
          available: true,
          currency: "USD",
          total: 0.01,
          priced_requests: 2,
          unpriced_models: [],
        },
      }),
    );
    try {
      render(<UsageSettingsTab />);
      expect(await screen.findByText("USD 0.0100")).toBeTruthy();
      expect(screen.queryByRole("region", { name: "历史导入与日常运行分项" })).toBeNull();
      expect(screen.queryByRole("region", { name: "问记忆审计统计" })).toBeNull();
    } finally {
      fetcher.mockRestore();
    }
  });
});
