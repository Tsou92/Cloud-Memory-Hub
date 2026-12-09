import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";
import type { PairDevice } from "../api/hub-pairing";
import { ComputerAssignmentModal } from "../components/ComputerAssignmentModal";

describe("设备与接入的电脑归类（FR-03、FR-12）", () => {
  it("把已有授权归到电脑时只提交归属信息", async () => {
    const device: PairDevice = {
      device_id: "11111111-1111-4111-8111-111111111111",
      display_name: "合成 Agent",
      computer_id: null,
      revision: 2,
      status: "active",
      grants: [],
      created_at: "2026-11-18T00:00:00Z",
    };
    const computer = {
      computer_id: "22222222-2222-4222-8222-222222222222",
      display_name: "合成 MacBook",
    };
    const fetch = vi.spyOn(globalThis, "fetch").mockResolvedValue(
      new Response(JSON.stringify({ device_id: device.device_id, computer_id: computer.computer_id })),
    );
    const onSaved = vi.fn();
    render(
      <ComputerAssignmentModal device={device} computers={[computer]} onClose={vi.fn()} onSaved={onSaved} />,
    );

    const user = userEvent.setup();
    expect((screen.getByRole("button", { name: "保存" }) as HTMLButtonElement).disabled).toBe(true);
    await user.click(screen.getByLabelText("所属电脑"));
    await user.click(screen.getByRole("option", { name: computer.display_name }));
    await user.click(screen.getByRole("button", { name: "保存" }));

    const [path, request] = fetch.mock.calls[0];
    expect(path).toBe(`/hub/v1/devices/${device.device_id}/computer`);
    expect(request?.method).toBe("PUT");
    expect(JSON.parse(String(request?.body))).toEqual({
      expected_computer_id: null,
      computer_id: computer.computer_id,
    });
    expect(onSaved).toHaveBeenCalledOnce();
  });
});
