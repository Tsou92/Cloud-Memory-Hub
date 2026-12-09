import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it, vi } from "vitest";
import { Modal, Select } from "../components/ui";

const OPTIONS = [
  { value: "opencode", label: "mini · OpenCode" },
  { value: "claude", label: "home-dsh · Claude Code" },
  { value: "codex", label: "mini · Codex" },
];

function Harness({
  initial = "opencode",
  disabled = false,
}: {
  initial?: string;
  disabled?: boolean;
}) {
  const [value, setValue] = useState(initial);
  return (
    <div>
      <label htmlFor="test-select">发送来源</label>
      <Select
        id="test-select"
        listboxLabel="发送来源"
        value={value}
        disabled={disabled}
        options={OPTIONS}
        onChange={setValue}
      />
      <button type="button">外部按钮</button>
    </div>
  );
}

describe("自定义 Select 下拉框组件", () => {
  it("支持点击展开、切换选项并在外部点击时收起", async () => {
    const user = userEvent.setup();
    render(<Harness />);

    const trigger = screen.getByLabelText("发送来源");
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(trigger.getAttribute("data-value")).toBe("opencode");
    expect(trigger.textContent).toContain("mini · OpenCode");

    await user.click(trigger);
    expect(trigger.getAttribute("aria-expanded")).toBe("true");
    const current = screen.getByRole("option", { name: "mini · OpenCode" });
    expect(current.getAttribute("aria-selected")).toBe("true");

    await user.click(screen.getByRole("option", { name: "home-dsh · Claude Code" }));
    expect(trigger.getAttribute("aria-expanded")).toBe("false");
    expect(trigger.getAttribute("data-value")).toBe("claude");
    expect(trigger.textContent).toContain("home-dsh · Claude Code");

    await user.click(trigger);
    expect(screen.getByRole("listbox", { name: "发送来源" })).toBeTruthy();
    await user.click(screen.getByRole("button", { name: "外部按钮" }));
    expect(screen.queryByRole("listbox", { name: "发送来源" })).toBeNull();
  });

  it("支持键盘上下移动与回车确认，禁用态不可展开", async () => {
    const user = userEvent.setup();
    const { rerender } = render(<Harness />);

    const trigger = screen.getByLabelText("发送来源");
    trigger.focus();
    await user.keyboard("{ArrowDown}{ArrowDown}{Enter}");
    expect(trigger.getAttribute("data-value")).toBe("claude");
    expect(screen.queryByRole("listbox")).toBeNull();

    await user.keyboard("{ArrowDown}{End}{Enter}");
    expect(trigger.getAttribute("data-value")).toBe("codex");

    rerender(<Harness initial="codex" disabled />);
    await user.click(screen.getByLabelText("发送来源"));
    expect(screen.queryByRole("listbox")).toBeNull();
  });

  it("在弹窗内按 Escape 仅收起下拉框，不关闭外层 Modal", async () => {
    const user = userEvent.setup();
    const onClose = vi.fn();

    function ModalHarness() {
      const [value, setValue] = useState("opencode");
      return (
        <Modal open title="测试弹窗" onClose={onClose}>
          <label htmlFor="modal-select">发送来源</label>
          <Select
            id="modal-select"
            listboxLabel="发送来源"
            value={value}
            options={OPTIONS}
            onChange={setValue}
          />
        </Modal>
      );
    }

    render(<ModalHarness />);
    await user.click(screen.getByLabelText("发送来源"));
    expect(screen.getByRole("listbox", { name: "发送来源" })).toBeTruthy();

    await user.keyboard("{Escape}");
    expect(screen.queryByRole("listbox", { name: "发送来源" })).toBeNull();
    expect(onClose).not.toHaveBeenCalled();

    await user.keyboard("{Escape}");
    expect(onClose).toHaveBeenCalledTimes(1);
  });
});
