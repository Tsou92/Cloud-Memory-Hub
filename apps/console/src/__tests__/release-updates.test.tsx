import { cleanup, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { UpdatesSettingsTab, useUpdateStatus } from "../views/settings/UpdatesSettingsTab";

const release = {
  current: "v0.1.17",
  latest: "v0.2.0",
  checked_at: 1796050759,
  check_state: "checked",
  update_available: true,
  managed: true,
  job: null,
};

function Panel() {
  const updates = useUpdateStatus(true);
  return <UpdatesSettingsTab updates={updates} />;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("managed release updates", () => {
  it("checks automatically and submits the release only after confirmation", async () => {
    let status = { ...release, job: null as { id: string; target: string; phase: string } | null };
    const fetch = vi.fn(async (_url: string, options?: RequestInit) => {
      if (options?.method === "POST") {
        status = { ...status, job: { id: "synthetic-job", target: release.latest, phase: "queued" } };
        return Response.json(status.job, { status: 202 });
      }
      return Response.json(status);
    });
    vi.stubGlobal("fetch", fetch);
    const confirm = vi.spyOn(window, "confirm").mockReturnValueOnce(false).mockReturnValueOnce(true);
    render(<Panel />);
    const button = await screen.findByRole("button", { name: "更新到 v0.2.0" });
    expect(fetch).toHaveBeenCalledWith("/hub/v1/updates/status", expect.any(Object));
    fireEvent.click(screen.getByRole("button", { name: "刷新状态" }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith("/hub/v1/updates/status?refresh=1", expect.any(Object)));
    fireEvent.click(button);
    expect(fetch.mock.calls.filter(([, options]) => options?.method === "POST")).toHaveLength(0);
    fireEvent.click(button);
    await waitFor(() => {
      expect(screen.getByRole("button", { name: "更新进行中" }).hasAttribute("disabled")).toBe(true);
    });
    expect(confirm).toHaveBeenCalledTimes(2);
    expect(fetch).toHaveBeenCalledWith("/hub/v1/updates/request", expect.objectContaining({
      method: "POST", body: JSON.stringify({ target: release.latest }),
    }));
  });

  it("offers the maintenance guide when the executor is unavailable", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json({ ...release, managed: false })));
    render(<Panel />);
    expect(await screen.findByRole("link", { name: "查看升级指南" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "更新到 v0.2.0" })).toBeNull();
  });
});
