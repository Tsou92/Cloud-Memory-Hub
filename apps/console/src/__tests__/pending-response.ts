import { act } from "@testing-library/react";

// Coordinate with the actual request. The test runner bounds a missing request,
// while the DOM query timeout applies only after the response is available.
export function pendingResponse() {
  let notify!: () => void;
  let release!: () => void;
  const requested = new Promise<void>((resolve) => { notify = resolve; });
  const ready = new Promise<void>((resolve) => { release = resolve; });
  return {
    wait() {
      notify();
      return ready;
    },
    requested,
    async respond() {
      await act(async () => { release(); });
    },
  };
}
