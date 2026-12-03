import { useEffect, useRef, useState } from "react";
import {
  type AuthorizedComputer,
  assignDeviceComputer,
  type PairDevice,
  pairingMessage,
} from "../api/hub-pairing";
import { Button, Modal } from "./ui";

export function ComputerAssignmentModal({
  device,
  computers,
  onClose,
  onSaved,
}: {
  device: PairDevice;
  computers: AuthorizedComputer[];
  onClose(): void;
  onSaved(): void;
}) {
  const [choice, setChoice] = useState(device.computer_id ?? "");
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const writer = useRef<AbortController | null>(null);
  const creating = choice === "new";
  const canSave = creating ? Boolean(name.trim()) : choice !== (device.computer_id ?? "");

  useEffect(() => () => writer.current?.abort(), []);

  async function save() {
    if (!canSave || writer.current) return;
    const controller = new AbortController();
    writer.current = controller;
    setBusy(true);
    setError("");
    try {
      await assignDeviceComputer(
        device,
        creating ? { computerId: null, newName: name } : { computerId: choice || null },
        controller.signal,
      );
      if (!controller.signal.aborted) onSaved();
    } catch (reason) {
      if (!controller.signal.aborted) setError(pairingMessage(reason));
    } finally {
      writer.current = null;
      if (!controller.signal.aborted) setBusy(false);
    }
  }

  return (
    <Modal
      open
      busy={busy}
      title="设置所属电脑"
      subtitle={`「${device.display_name}」将归到所选电脑，可以随时调整。`}
      onClose={onClose}
    >
      <form
        className="cmh-stack"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <div className="cmh-field">
          <label htmlFor="cmh-computer-choice">所属电脑</label>
          <select
            id="cmh-computer-choice"
            className="cmh-select"
            value={choice}
            disabled={busy}
            onChange={(event) => setChoice(event.target.value)}
          >
            <option value="">待归类</option>
            {computers.map((computer) => (
              <option key={computer.computer_id} value={computer.computer_id}>
                {computer.display_name}
              </option>
            ))}
            <option value="new">新建电脑</option>
          </select>
        </div>
        {creating ? (
          <div className="cmh-field">
            <label htmlFor="cmh-new-computer-name">电脑名称</label>
            <input
              id="cmh-new-computer-name"
              className="cmh-input"
              placeholder="例如：办公室 Mac mini"
              value={name}
              disabled={busy}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
        ) : null}
        {error ? <p role="alert" className="cmh-alert cmh-alert--danger">{error}</p> : null}
        <div className="cmh-modal__inline-footer">
          <Button variant="ghost" onClick={onClose} disabled={busy}>取消</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!canSave}>保存</Button>
        </div>
      </form>
    </Modal>
  );
}
