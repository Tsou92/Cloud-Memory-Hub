import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { LatestHandoff } from "../api/hub-api";
import { LatestHandoffCard } from "../components/LatestHandoffCard";

const handoff: LatestHandoff = {
  record_id: "cmhe:99999999-9999-4999-8999-999999999998",
  accepted_at: 1763431200,
  document: {
    goal: "验证双端接续",
    state: "两台设备已完成环境预检",
    next_steps: ["发送测试句", "确认下一轮读回"],
    blockers: ["等待测试设备", "确认测试项目"],
    decisions: ["复用配对流程", "保留验收记录"],
  },
};

describe("项目总览最近交接（FR-05、FR-10、FR-12）", () => {
  it("优先显示各组第一项，展开其余条目后仍能直达原文", async () => {
    const user = userEvent.setup();
    const onOpen = vi.fn();
    render(<LatestHandoffCard data={handoff} error="" loading={false} onOpen={onOpen} />);

    const card = screen.getByRole("region", { name: "继续上次任务" });
    const disclosure = within(card).getByText("展开其余 3 项").closest("details");
    const summary = disclosure?.querySelector("summary");
    if (!disclosure || !summary) throw new Error("缺少交接条目的展开控件");

    expect(disclosure.open).toBe(false);
    const preview = within(card).getByText("发送测试句").closest("dl");
    if (!preview) throw new Error("缺少交接预览");
    expect(
      within(preview).getAllByRole("button").map((button) => button.textContent),
    ).toEqual(["发送测试句", "等待测试设备", "复用配对流程"]);

    await user.click(summary);
    expect(disclosure.open).toBe(true);
    expect(within(disclosure).getByText("收起其余 3 项")).toBeTruthy();
    expect(
      within(disclosure).getAllByRole("button").map((button) => button.textContent),
    ).toEqual(["确认下一轮读回", "确认测试项目", "保留验收记录"]);
    await user.click(within(disclosure).getByRole("button", { name: "保留验收记录" }));
    expect(onOpen).toHaveBeenCalledWith(handoff.record_id);

    await user.click(summary);
    expect(disclosure.open).toBe(false);
  });

  it("跳过空组，只有一项时直接显示条目", () => {
    const data = {
      ...handoff,
      document: {
        ...handoff.document,
        next_steps: [],
        blockers: ["等待测试设备"],
        decisions: [],
      },
    };
    render(<LatestHandoffCard data={data} error="" loading={false} onOpen={vi.fn()} />);

    expect(screen.getByRole("button", { name: "等待测试设备" })).toBeTruthy();
    expect(screen.queryByText("下一步")).toBeNull();
    expect(screen.queryByText("已做决定")).toBeNull();
    expect(screen.queryByText(/展开其余/)).toBeNull();
  });
});
