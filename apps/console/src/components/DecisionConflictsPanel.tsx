import {
  AlertTriangle,
  CheckCircle2,
  Edit3,
  EyeOff,
  FileText,
  History,
  RefreshCw,
} from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  ConflictApiError,
  type DecisionConflictAction,
  type DecisionConflictItem,
  type DecisionConflictList,
  conflictErrorMessage,
  listDecisionConflicts,
  resolveDecisionConflict,
} from "../api/hub-conflicts";
import { useI18n } from "../i18n/I18nContext";
import { OriginalDrawer } from "./OriginalDrawer";
import { Badge, Button, EmptyState, formatFullTimestamp } from "./ui";

const ACTION_KEYS: Record<DecisionConflictAction, string> = {
  adopt: "conflicts.action.adopt",
  correct: "conflicts.action.correct",
  ignore: "conflicts.action.ignore",
};

function statusBadge(
  item: DecisionConflictItem,
  t: (key: string) => string,
): {
  tone: "amber" | "emerald" | "blue" | "neutral";
  label: string;
} {
  if (item.status === "reopened") {
    return { tone: "amber", label: t("conflicts.status.reopened") };
  }
  if (item.status === "pending") {
    return { tone: "amber", label: t("conflicts.status.pending") };
  }
  if (item.resolution?.action === "adopt") {
    return { tone: "emerald", label: t("conflicts.badgeAdopted") };
  }
  if (item.resolution?.action === "correct") {
    return { tone: "blue", label: t("conflicts.badgeCorrected") };
  }
  return { tone: "neutral", label: t("conflicts.badgeIgnored") };
}

function ConflictCard({
  item,
  scopeId,
  onOpenOriginal,
  onResolved,
  onStateStale,
}: {
  item: DecisionConflictItem;
  scopeId: string;
  onOpenOriginal(recordId: string): void;
  onResolved(message: string): Promise<void>;
  onStateStale(): Promise<void>;
}) {
  const { t } = useI18n();
  const [rationale, setRationale] = useState("");
  const [correctionDraft, setCorrectionDraft] = useState(
    item.resolution?.action === "correct" && item.resolution.resolved_value
      ? item.resolution.resolved_value
      : "",
  );
  const [showCorrectForm, setShowCorrectForm] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setError("");
    setShowCorrectForm(false);
  }, [item.revision, item.evidence_fingerprint]);

  async function submit(
    action: DecisionConflictAction,
    opts?: { selectedRecordId?: string; resolvedValue?: string },
  ) {
    if (submitting) return;
    setSubmitting(true);
    setError("");
    try {
      await resolveDecisionConflict({
        scope_id: scopeId,
        topic: item.topic,
        action,
        expected_revision: item.revision,
        expected_fingerprint: item.evidence_fingerprint,
        selected_record_id: opts?.selectedRecordId ?? null,
        resolved_value: opts?.resolvedValue ?? null,
        rationale: rationale.trim(),
      });
      setRationale("");
      setShowCorrectForm(false);
      const summary =
        action === "adopt"
          ? t("conflicts.adoptedMsg", { topic: item.topic })
          : action === "correct"
            ? t("conflicts.correctedMsg", {
                topic: item.topic,
                value: opts?.resolvedValue ?? "",
              })
            : t("conflicts.ignoredMsg", { topic: item.topic });
      await onResolved(summary);
    } catch (caught) {
      const msg = conflictErrorMessage(caught);
      setError(msg);
      if (caught instanceof ConflictApiError && caught.code === "conflict_state_changed") {
        await onStateStale();
      }
    } finally {
      setSubmitting(false);
    }
  }

  const badge = statusBadge(item, t);

  return (
    <article
      className="cmh-conflict-card"
      aria-label={t("conflicts.aria", { topic: item.topic })}
    >
      <header className="cmh-conflict-card__header">
        <div className="cmh-conflict-card__title-row">
          <h3>{item.topic}</h3>
          <Badge tone={badge.tone}>{badge.label}</Badge>
          {item.revision > 0 ? (
            <span className="cmh-mono cmh-muted">
              {t("conflicts.revision", { rev: item.revision })}
            </span>
          ) : null}
        </div>
        <span className="cmh-muted">
          {t("conflicts.candidates", { count: item.candidates.length })}
        </span>
      </header>

      {item.resolution ? (
        <div className="cmh-conflict-active-banner" role="status">
          <strong>
            {t("conflicts.activeBanner", { action: t(ACTION_KEYS[item.resolution.action]) })}
            {item.resolution.resolved_value
              ? ` · ${item.topic} = ${item.resolution.resolved_value}`
              : ""}
          </strong>
          {item.resolution.rationale ? (
            <p className="cmh-muted">
              {t("conflicts.rationalePrefix", { text: item.resolution.rationale })}
            </p>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {/* Side-by-side visible candidate originals */}
      <div
        className="cmh-conflict-grid"
        aria-label={t("conflicts.compareAria", { topic: item.topic })}
      >
        {item.candidates.map((cand) => {
          const isAdopted =
            item.resolution?.action === "adopt" &&
            item.resolution.selected_record_id === cand.record_id;
          return (
            <section
              key={cand.record_id}
              className={`cmh-conflict-candidate${isAdopted ? " is-adopted" : ""}`}
            >
              <div className="cmh-conflict-candidate__head">
                <strong className="cmh-conflict-candidate__value">
                  {cand.value}
                </strong>
                <div className="cmh-inline-actions">
                  <Badge tone={cand.is_correction ? "indigo" : "neutral"}>
                    {cand.is_correction
                      ? t("conflicts.tagCorrection")
                      : t("conflicts.tagDecision")}
                  </Badge>
                  {isAdopted ? <Badge tone="emerald">{t("conflicts.tagCurrent")}</Badge> : null}
                </div>
              </div>

              <blockquote className="cmh-conflict-candidate__quote">
                {cand.original_text}
              </blockquote>
              {cand.assistant_excerpt ? (
                <p className="cmh-conflict-candidate__reply cmh-muted">
                  {t("conflicts.replyPrefix", { text: cand.assistant_excerpt })}
                </p>
              ) : null}

              <div className="cmh-conflict-candidate__meta cmh-muted">
                <span>
                  {cand.device_display_name} · {cand.source_display_name}（
                  {cand.adapter_id}）
                </span>
                <span className="cmh-mono">
                  {cand.accepted_at
                    ? formatFullTimestamp(cand.accepted_at)
                    : t("conflicts.timeUnknown")}
                </span>
              </div>

              <div className="cmh-conflict-candidate__actions">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => onOpenOriginal(cand.record_id)}
                >
                  <FileText size={13} /> {t("conflicts.viewOriginal")}
                </Button>
                <Button
                  variant={isAdopted ? "secondary" : "primary"}
                  size="sm"
                  disabled={submitting || isAdopted}
                  onClick={() =>
                    void submit("adopt", { selectedRecordId: cand.record_id })
                  }
                >
                  <CheckCircle2 size={13} />{" "}
                  {isAdopted ? t("conflicts.adoptedThis") : t("conflicts.adoptThis")}
                </Button>
              </div>
            </section>
          );
        })}
      </div>

      {/* Shared rationale & alternative actions (Correct / Ignore) */}
      <div className="cmh-conflict-controls">
        <div className="cmh-field">
          <label htmlFor={`cmh-rationale-${item.topic}`}>
            {t("conflicts.rationaleLabel")}
          </label>
          <input
            id={`cmh-rationale-${item.topic}`}
            className="cmh-input"
            maxLength={500}
            disabled={submitting}
            placeholder={t("conflicts.rationalePlaceholder")}
            value={rationale}
            onChange={(e) => setRationale(e.target.value)}
          />
        </div>

        <div className="cmh-inline-actions">
          <Button
            variant="secondary"
            size="sm"
            disabled={submitting}
            onClick={() => setShowCorrectForm((prev) => !prev)}
          >
            <Edit3 size={14} /> {t("conflicts.correctBtn")}
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={submitting || item.resolution?.action === "ignore"}
            onClick={() => void submit("ignore")}
          >
            <EyeOff size={14} /> {t("conflicts.ignoreBtn")}
          </Button>
        </div>

        {showCorrectForm ? (
          <div className="cmh-conflict-correct-box">
            <div className="cmh-field">
              <label htmlFor={`cmh-correct-${item.topic}`}>
                {t("conflicts.correctLabel")}
              </label>
              <input
                id={`cmh-correct-${item.topic}`}
                className="cmh-input"
                maxLength={200}
                disabled={submitting}
                placeholder={t("conflicts.correctPlaceholder")}
                value={correctionDraft}
                onChange={(e) => setCorrectionDraft(e.target.value)}
              />
            </div>
            <div className="cmh-inline-actions">
              <Button
                variant="primary"
                size="sm"
                loading={submitting}
                disabled={!correctionDraft.trim()}
                onClick={() =>
                  void submit("correct", {
                    resolvedValue: correctionDraft.trim(),
                  })
                }
              >
                {t("conflicts.confirmCorrect")}
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={submitting}
                onClick={() => setShowCorrectForm(false)}
              >
                {t("conflicts.cancel")}
              </Button>
            </div>
          </div>
        ) : null}
      </div>

      {/* Audit / Change History */}
      {item.history.length > 0 ? (
        <details className="cmh-conflict-history" open={item.status === "reopened"}>
          <summary>
            <History size={14} />{" "}
            {t("conflicts.historySummary", { count: item.history.length })}
          </summary>
          <ul className="cmh-conflict-history__list">
            {item.history.map((entry) => (
              <li key={entry.history_id} className="cmh-conflict-history__item">
                <div className="cmh-conflict-history__row">
                  <Badge tone="neutral">#{entry.revision}</Badge>
                  <strong>{t(ACTION_KEYS[entry.action])}</strong>
                  {entry.resolved_value ? (
                    <span className="cmh-mono">{entry.resolved_value}</span>
                  ) : entry.evidence_redacted ? (
                    <span className="cmh-muted">{t("conflicts.evidenceRedacted")}</span>
                  ) : null}
                  <span className="cmh-mono cmh-muted">
                    {entry.recorded_at}
                  </span>
                </div>
                {entry.rationale ? (
                  <p className="cmh-muted">
                    {t("conflicts.rationalePrefix", { text: entry.rationale })}
                  </p>
                ) : null}
                {entry.evidence_redacted ? (
                  <p className="cmh-muted">{t("conflicts.evidenceRedactedNote")}</p>
                ) : null}
              </li>
            ))}
          </ul>
        </details>
      ) : null}
    </article>
  );
}

export function DecisionConflictsPanel({
  instance,
  scope,
  onPendingCountChange,
}: {
  instance: string;
  scope: string;
  onPendingCountChange?(count: number): void;
}) {
  const { t } = useI18n();
  const [data, setData] = useState<DecisionConflictList | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [sourceId, setSourceId] = useState<string | null>(null);
  const reqId = useRef(0);

  const load = useCallback(async () => {
    const ticket = ++reqId.current;
    setLoading(true);
    setError("");
    try {
      const next = await listDecisionConflicts(instance, scope);
      if (ticket !== reqId.current) return;
      setData(next);
      onPendingCountChange?.(next.pending_count);
    } catch (caught) {
      if (ticket === reqId.current) setError(conflictErrorMessage(caught));
    } finally {
      if (ticket === reqId.current) setLoading(false);
    }
  }, [instance, scope, onPendingCountChange]);

  useEffect(() => {
    void load();
  }, [load]);

  return (
    <section className="cmh-stack" aria-label={t("conflicts.panelAria")}>
      <div className="cmh-conflict-toolbar">
        <p className="cmh-muted">{t("conflicts.panelDesc")}</p>
        <Button
          variant="secondary"
          size="sm"
          disabled={loading}
          onClick={() => void load()}
        >
          <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />{" "}
          {t("conflicts.refresh")}
        </Button>
      </div>

      {notice ? (
        <p role="status" className="cmh-alert cmh-alert--emerald">
          {notice}
        </p>
      ) : null}

      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {loading && !data ? (
        <p className="cmh-muted">{t("conflicts.loading")}</p>
      ) : data && data.conflicts.length === 0 && data.resolved.length === 0 ? (
        <EmptyState
          icon={<AlertTriangle size={24} />}
          title={t("conflicts.emptyTitle")}
          description={t("conflicts.emptyDesc")}
        />
      ) : data ? (
        <div className="cmh-stack">
          {data.conflicts.length > 0 ? (
            <div className="cmh-stack">
              <h2 className="cmh-section-heading">
                {t("conflicts.pendingHeading", { count: data.conflicts.length })}
              </h2>
              {data.conflicts.map((item) => (
                <ConflictCard
                  key={`${item.topic}:${item.revision}:${item.evidence_fingerprint}`}
                  item={item}
                  scopeId={scope}
                  onOpenOriginal={(id) => setSourceId(id)}
                  onResolved={async (msg) => {
                    setNotice(msg);
                    await load();
                  }}
                  onStateStale={load}
                />
              ))}
            </div>
          ) : null}

          {data.resolved.length > 0 ? (
            <div className="cmh-stack">
              <h2 className="cmh-section-heading">
                {t("conflicts.resolvedHeading", { count: data.resolved.length })}
              </h2>
              {data.resolved.map((item) => (
                <ConflictCard
                  key={`${item.topic}:${item.revision}:${item.evidence_fingerprint}`}
                  item={item}
                  scopeId={scope}
                  onOpenOriginal={(id) => setSourceId(id)}
                  onResolved={async (msg) => {
                    setNotice(msg);
                    await load();
                  }}
                  onStateStale={load}
                />
              ))}
            </div>
          ) : null}
        </div>
      ) : null}

      <OriginalDrawer
        instance={instance}
        scope={scope}
        recordId={sourceId}
        onClose={() => setSourceId(null)}
      />
    </section>
  );
}
