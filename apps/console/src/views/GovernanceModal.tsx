import { AlertTriangle, Trash2, EyeOff } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  appendPreview,
  clearPending,
  executeForget,
  type ForgetPreview,
  type ForgetResult,
  type GovernanceAction,
  GovernanceError,
  type PendingForget,
  pendingKey,
  previewForget,
  readPending,
} from "../api/hub-governance";
import { Badge, Button, Modal } from "../components/ui";
import { useI18n } from "../i18n/I18nContext";

const REASON_KEYS: Record<string, string> = {
  selected: "gov.reason.selected",
  evolution: "gov.reason.evolution",
  source: "gov.reason.source",
  derived: "gov.reason.derived",
};

export function GovernanceModal({
  instance,
  scope,
  recordId,
  onClose,
  onCompleted,
}: {
  instance: string;
  scope: string;
  recordId: string | null;
  onClose(): void;
  onCompleted(result: ForgetResult, action: GovernanceAction): void;
}) {
  const { t } = useI18n();
  const [action, setAction] = useState<GovernanceAction>("forget");
  const [preview, setPreview] = useState<ForgetPreview | null>(null);
  const [pending, setPending] = useState<PendingForget | null>(null);
  const [busy, setBusy] = useState(false);
  const [confirmed, setConfirmed] = useState(false);
  const [error, setError] = useState("");
  const [storageError, setStorageError] = useState(false);
  const [changed, setChanged] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const alive = useRef(true);
  const target = useRef<string | null>(recordId);

  const load = useCallback(
    async (previous?: ForgetPreview) => {
      const selectedId = target.current;
      if (!selectedId) return;
      controller.current?.abort();
      const current = new AbortController();
      controller.current = current;
      setBusy(true);
      setError("");
      setConfirmed(false);
      if (!previous) setPreview(null);
      try {
        const page = await previewForget(
          scope,
          selectedId,
          previous?.next_offset ?? 0,
          previous?.view_digest,
          current.signal,
          action,
        );
        if (alive.current && !current.signal.aborted) {
          setPreview(previous ? appendPreview(previous, page) : page);
        }
      } catch (reason) {
        if (alive.current && !current.signal.aborted) {
          setError(
            reason instanceof GovernanceError
              ? reason.message
              : t("gov.previewError"),
          );
          setPreview(null);
        }
      } finally {
        if (alive.current && !current.signal.aborted) setBusy(false);
      }
    },
    [scope, action, t],
  );

  useEffect(() => {
    alive.current = true;
    try {
      const storedForget = readPending(instance, scope, "forget");
      const storedPurge = readPending(instance, scope, "purge");
      const stored =
        (action === "purge" ? storedPurge : storedForget) ??
        storedForget ??
        storedPurge;
      if (stored && stored.request.action !== action) {
        setAction(stored.request.action);
      }
      target.current = stored?.request.record_ids[0] ?? recordId;
      setPending(stored);
      if (target.current && !stored) void load();
    } catch {
      setStorageError(true);
    }
    return () => {
      alive.current = false;
      controller.current?.abort();
    };
  }, [instance, scope, recordId, action, load]);

  const complete = Boolean(
    preview &&
      preview.next_offset === null &&
      preview.items.length === preview.total &&
      preview.items.some((item) => item.record_id === target.current),
  );
  const unsupported = Boolean(
    preview?.items.some((item) =>
      /^(cmhp:|cmht:|cmhc:|cmhv:)/.test(item.record_id),
    ),
  );
  const eligible = Boolean(
    complete && !unsupported && preview?.unresolved_origin_count === 0,
  );
  const canSubmit =
    action === "purge"
      ? eligible && preview?.action === "purge" && confirmed && !busy
      : eligible && confirmed && !busy;

  async function execute(existing?: PendingForget) {
    if (busy || storageError) return;
    let operation = existing;
    if (!operation) {
      if (!preview || !target.current || !confirmed || !eligible) return;
      operation = {
        version: 1,
        instance,
        request: {
          scope_id: scope,
          action,
          record_ids: [target.current],
          expected_view: preview.view_digest,
          operation_id: crypto.randomUUID(),
        },
        total: preview.total,
        memoryCount: preview.memory_count,
        rawCount: preview.raw_count,
      };
      try {
        sessionStorage.setItem(
          pendingKey(instance, scope, action),
          JSON.stringify(operation),
        );
      } catch {
        setStorageError(true);
        return;
      }
      setPending(operation);
    }
    controller.current?.abort();
    const current = new AbortController();
    controller.current = current;
    setBusy(true);
    setError("");
    setChanged(false);
    try {
      const result = await executeForget(operation, current.signal);
      if (!alive.current || current.signal.aborted) return;
      try {
        clearPending(instance, scope, operation.request.action);
      } catch {
        setStorageError(true);
        return;
      }
      setPending(null);
      setPreview(null);
      onCompleted(result, operation.request.action);
    } catch (reason) {
      if (alive.current && !current.signal.aborted) {
        setError(
          reason instanceof GovernanceError
            ? reason.message
            : t("gov.unknownError"),
        );
        setChanged(
          reason instanceof GovernanceError &&
            reason.code === "governance_preview_changed",
        );
      }
    } finally {
      if (alive.current && !current.signal.aborted) setBusy(false);
    }
  }

  function restartAfterChange() {
    if (!changed) return;
    try {
      clearPending(instance, scope, action);
    } catch {
      setStorageError(true);
      return;
    }
    setPending(null);
    setChanged(false);
    setConfirmed(false);
    void load();
  }

  const open = Boolean(recordId || pending || storageError);
  if (!open) return null;

  return (
    <Modal
      open={open}
      width="lg"
      busy={busy}
      title={
        pending
          ? pending.request.action === "purge"
            ? t("gov.title.pendingPurge")
            : t("gov.title.pendingForget")
          : t("gov.title.default")
      }
      subtitle={t("gov.subtitle")}
      onClose={onClose}
    >
      <div className="cmh-stack">
        {/* Action Selector Cards */}
        <div className="cmh-gov-modes" role="radiogroup" aria-label={t("gov.modeAria")}>
          <label
            className={`cmh-gov-mode${action === "forget" ? " is-selected" : ""}`}
          >
            <input
              type="radio"
              name="governance-action"
              checked={action === "forget"}
              disabled={busy || Boolean(pending)}
              onChange={() => {
                setAction("forget");
                setConfirmed(false);
              }}
            />
            <EyeOff size={18} />
            <div>
              <strong>{t("gov.forgetTitle")}</strong>
              <p>{t("gov.forgetDesc")}</p>
            </div>
          </label>

          <label
            className={`cmh-gov-mode cmh-gov-mode--danger${action === "purge" ? " is-selected" : ""}`}
          >
            <input
              type="radio"
              name="governance-action"
              checked={action === "purge"}
              disabled={busy || Boolean(pending)}
              onChange={() => {
                setAction("purge");
                setConfirmed(false);
              }}
            />
            <Trash2 size={18} />
            <div>
              <strong>{t("gov.purgeTitle")}</strong>
              <p>{t("gov.purgeDesc")}</p>
            </div>
          </label>
        </div>

        {storageError ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {t("gov.storageError")}
          </p>
        ) : pending ? (
          <div className="cmh-stack">
            <div className="cmh-alert cmh-alert--amber">
              <AlertTriangle size={16} />
              <div>
                <strong>{t("gov.pendingTitle")}</strong>
                <p>
                  {t("gov.pendingSummary", {
                    memoryCount: pending.memoryCount,
                    rawCount: pending.rawCount,
                    opId: pending.request.operation_id,
                  })}
                </p>
              </div>
            </div>
            <div className="cmh-inline-actions">
              <Button
                variant={pending.request.action === "purge" ? "danger" : "primary"}
                loading={busy}
                onClick={() => void execute(pending)}
              >
                {t("gov.resumeOp")}
              </Button>
              {changed ? (
                <Button
                  variant="secondary"
                  disabled={busy}
                  onClick={restartAfterChange}
                >
                  {t("gov.repreviewAfterChange")}
                </Button>
              ) : null}
            </div>
          </div>
        ) : (
          <>
            {busy && !preview ? (
              <p role="status" className="cmh-muted">
                {t("gov.loadingPreview")}
              </p>
            ) : null}

            {preview ? (
              <div className="cmh-stack">
                <div className="cmh-gov-summary">
                  <span>
                    {t("gov.summary", {
                      memoryCount: preview.memory_count,
                      rawCount: preview.raw_count,
                    })}
                  </span>
                  <span className="cmh-mono">
                    {t("gov.loadedProgress", {
                      loaded: preview.items.length,
                      total: preview.total,
                    })}
                  </span>
                </div>

                <ul className="cmh-impact-list">
                  {preview.items.map((item) => (
                    <li key={item.record_id} className="cmh-impact-item">
                      <div className="cmh-impact-item__head">
                        <Badge tone={item.kind === "memory" ? "indigo" : "neutral"}>
                          {item.kind === "memory" ? t("gov.kindMemory") : t("gov.kindRaw")}
                        </Badge>
                        <span className="cmh-impact-item__reasons">
                          {item.reasons
                            .map((r) => (REASON_KEYS[r] ? t(REASON_KEYS[r]) : r))
                            .join(" · ")}
                        </span>
                        <span className="cmh-impact-item__effect">
                          {action === "purge"
                            ? t("gov.effectPurge")
                            : item.proposed_effect === "retain_for_explicit_read"
                              ? t("gov.effectRetain")
                              : t("gov.effectStop")}
                        </span>
                      </div>
                      <p>
                        {item.content}
                        {item.content_truncated ? t("gov.contentTruncated") : ""}
                      </p>
                    </li>
                  ))}
                </ul>

                {preview.next_offset !== null ? (
                  <Button
                    variant="secondary"
                    loading={busy}
                    onClick={() => void load(preview)}
                  >
                    {t("gov.loadRemaining")}
                  </Button>
                ) : null}

                {unsupported ? (
                  <p role="alert" className="cmh-alert cmh-alert--danger">
                    {t("gov.unsupported")}
                  </p>
                ) : null}

                {preview.unresolved_origin_count > 0 ? (
                  <p role="alert" className="cmh-alert cmh-alert--danger">
                    {t("gov.unresolvedOrigin", { count: preview.unresolved_origin_count })}
                  </p>
                ) : null}

                <label className="cmh-checkbox">
                  <input
                    type="checkbox"
                    checked={confirmed}
                    disabled={!eligible || busy}
                    onChange={(event) => setConfirmed(event.target.checked)}
                  />
                  <span>
                    {action === "purge" ? t("gov.confirmPurge") : t("gov.confirmForget")}
                  </span>
                </label>

                <div className="cmh-modal__inline-footer">
                  <Button variant="ghost" disabled={busy} onClick={onClose}>
                    {t("gov.cancel")}
                  </Button>
                  <Button
                    variant={action === "purge" ? "danger" : "primary"}
                    loading={busy}
                    disabled={!canSubmit}
                    onClick={() => void execute()}
                  >
                    {action === "purge" ? t("gov.submitPurge") : t("gov.submitForget")}
                  </Button>
                </div>
              </div>
            ) : !busy ? (
              <div className="cmh-inline-actions">
                <Button variant="secondary" onClick={() => void load()}>
                  {t("gov.repreview")}
                </Button>
                <Button variant="ghost" onClick={onClose}>
                  {t("gov.cancel")}
                </Button>
              </div>
            ) : null}
          </>
        )}

        {error ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {error}
          </p>
        ) : null}
      </div>
    </Modal>
  );
}
