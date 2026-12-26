import { useEffect, useRef, useState } from "react";
import type { HubProject } from "../api/hub-api";
import {
  createProject,
  pairingMessage,
  rejectedBeforeWrite,
  validLabel,
} from "../api/hub-pairing";
import { useI18n } from "../i18n/I18nContext";
import { Button, Modal } from "./ui";

export function CreateProjectModal({
  open,
  instance,
  currentProject,
  onClose,
  onCreated,
  onRefreshProjects,
}: {
  open: boolean;
  instance: string;
  currentProject: HubProject | null;
  onClose(): void;
  onCreated(project: HubProject): void;
  onRefreshProjects(): void;
}) {
  const { t } = useI18n();
  const [name, setName] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [unknown, setUnknown] = useState(false);
  const [endConfirmed, setEndConfirmed] = useState(false);
  const [storageError, setStorageError] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const key = `cmh-project-create:${instance}`;

  useEffect(() => {
    if (!open) return;
    setError("");
    try {
      setUnknown(sessionStorage.getItem(key) !== null);
      setStorageError(false);
    } catch {
      setStorageError(true);
    }
    return () => controller.current?.abort();
  }, [open, key]);

  async function handleSubmit() {
    if (busy || unknown || storageError) return;
    let label: string;
    try {
      label = validLabel(name);
    } catch (reason) {
      setError(pairingMessage(reason));
      return;
    }
    try {
      sessionStorage.setItem(key, "unconfirmed");
    } catch {
      setStorageError(true);
      return;
    }
    const current = new AbortController();
    controller.current = current;
    setBusy(true);
    setError("");
    setUnknown(true);
    try {
      const created = await createProject(label, current.signal);
      if (current.signal.aborted) return;
      sessionStorage.removeItem(key);
      setUnknown(false);
      setName("");
      onCreated(created);
      onClose();
    } catch (reason) {
      if (!current.signal.aborted) {
        if (rejectedBeforeWrite(reason)) {
          sessionStorage.removeItem(key);
          setUnknown(false);
        }
        setError(pairingMessage(reason));
      }
    } finally {
      if (!current.signal.aborted) setBusy(false);
    }
  }

  function clearUnknown() {
    try {
      sessionStorage.removeItem(key);
      setUnknown(false);
      setEndConfirmed(false);
      setError("");
    } catch {
      setStorageError(true);
    }
  }

  return (
    <Modal
      open={open}
      title={t("project.createTitle")}
      subtitle={t("project.createSub")}
      busy={busy}
      onClose={onClose}
    >
      {storageError ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {t("project.storageError")}
        </p>
      ) : unknown ? (
        <div className="cmh-stack">
          <p role="status" className="cmh-alert cmh-alert--amber">
            {t("project.unknownNotice")}
          </p>
          <div className="cmh-inline-actions">
            <Button onClick={onRefreshProjects} disabled={busy}>
              {t("project.refreshCheck")}
            </Button>
            {currentProject && currentProject.scope_id !== "global" ? (
              <Button
                variant="primary"
                disabled={busy}
                onClick={() => {
                  clearUnknown();
                  onClose();
                }}
              >
                {t("project.alreadyCurrent", { name: currentProject.display_name })}
              </Button>
            ) : null}
          </div>
          <label className="cmh-checkbox">
            <input
              type="checkbox"
              checked={endConfirmed}
              disabled={busy}
              onChange={(event) => setEndConfirmed(event.target.checked)}
            />
            <span>{t("project.confirmChecked")}</span>
          </label>
          <div className="cmh-inline-actions">
            <Button
              variant="secondary"
              disabled={busy || !endConfirmed}
              onClick={clearUnknown}
            >
              {t("project.clearAndRetry")}
            </Button>
          </div>
        </div>
      ) : (
        <form
          className="cmh-stack"
          onSubmit={(event) => {
            event.preventDefault();
            void handleSubmit();
          }}
        >
          <div className="cmh-field">
            <label htmlFor="cmh-new-project-name">{t("project.nameLabel")}</label>
            <input
              id="cmh-new-project-name"
              className="cmh-input"
              value={name}
              placeholder={t("project.namePlaceholder")}
              disabled={busy}
              onChange={(event) => setName(event.target.value)}
            />
            <small>{t("project.nameHint")}</small>
          </div>
          {error ? (
            <p role="alert" className="cmh-alert cmh-alert--danger">
              {error}
            </p>
          ) : null}
          <div className="cmh-modal__inline-footer">
            <Button variant="ghost" onClick={onClose} disabled={busy}>
              {t("project.cancel")}
            </Button>
            <Button
              type="submit"
              variant="primary"
              loading={busy}
              disabled={!name.trim()}
            >
              {t("project.submit")}
            </Button>
          </div>
        </form>
      )}
    </Modal>
  );
}
