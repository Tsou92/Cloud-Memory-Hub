import { useEffect, useRef, useState } from "react";
import {
  type AuthorizedComputer,
  assignDeviceComputer,
  type PairDevice,
  pairingMessage,
} from "../api/hub-pairing";
import { useI18n } from "../i18n/I18nContext";
import { Button, Modal, Select } from "./ui";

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
  const { t } = useI18n();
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
      title={t("computer.title")}
      subtitle={t("computer.subtitle", { name: device.display_name })}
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
          <label htmlFor="cmh-computer-choice">{t("computer.label")}</label>
          <Select
            id="cmh-computer-choice"
            listboxLabel={t("computer.label")}
            value={choice}
            disabled={busy}
            options={[
              { value: "", label: t("computer.unassigned") },
              ...computers.map((computer) => ({
                value: computer.computer_id,
                label: computer.display_name,
              })),
              { value: "new", label: t("computer.newOption") },
            ]}
            onChange={setChoice}
          />
        </div>
        {creating ? (
          <div className="cmh-field">
            <label htmlFor="cmh-new-computer-name">{t("computer.nameLabel")}</label>
            <input
              id="cmh-new-computer-name"
              className="cmh-input"
              placeholder={t("computer.namePlaceholder")}
              value={name}
              disabled={busy}
              onChange={(event) => setName(event.target.value)}
            />
          </div>
        ) : null}
        {error ? <p role="alert" className="cmh-alert cmh-alert--danger">{error}</p> : null}
        <div className="cmh-modal__inline-footer">
          <Button variant="ghost" onClick={onClose} disabled={busy}>{t("computer.cancel")}</Button>
          <Button type="submit" variant="primary" loading={busy} disabled={!canSave}>{t("computer.save")}</Button>
        </div>
      </form>
    </Modal>
  );
}
