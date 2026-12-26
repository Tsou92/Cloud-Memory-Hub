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
import { OriginalDrawer } from "./OriginalDrawer";
import { Badge, Button, EmptyState, formatFullTimestamp } from "./ui";

const ACTION_LABELS: Record<DecisionConflictAction, string> = {
  adopt: "已采纳",
  correct: "已更正",
  ignore: "已忽略",
};

function statusBadge(item: DecisionConflictItem): {
  tone: "amber" | "emerald" | "blue" | "neutral";
  label: string;
} {
  if (item.status === "reopened") {
    return { tone: "amber", label: "有新分歧 · 待复审" };
  }
  if (item.status === "pending") {
    return { tone: "amber", label: "待确认冲突" };
  }
  if (item.resolution?.action === "adopt") {
    return { tone: "emerald", label: "已采纳" };
  }
  if (item.resolution?.action === "correct") {
    return { tone: "blue", label: "已更正" };
  }
  return { tone: "neutral", label: "已忽略" };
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
          ? `已采纳「${item.topic}」的选定决定，后续召回将采用该结论。`
          : action === "correct"
            ? `已更正「${item.topic}」为「${opts?.resolvedValue}」，后续召回将优先返回更正结论。`
            : `已忽略「${item.topic}」当前分歧，新证据到来前不再提示冲突。`;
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

  const badge = statusBadge(item);

  return (
    <article
      className="cmh-conflict-card"
      aria-label={`决定冲突：${item.topic}`}
    >
      <header className="cmh-conflict-card__header">
        <div className="cmh-conflict-card__title-row">
          <h3>{item.topic}</h3>
          <Badge tone={badge.tone}>{badge.label}</Badge>
          {item.revision > 0 ? (
            <span className="cmh-mono cmh-muted">修订 #{item.revision}</span>
          ) : null}
        </div>
        <span className="cmh-muted">
          当前可见候选 {item.candidates.length} 条 · 原文历史不改写
        </span>
      </header>

      {item.resolution ? (
        <div className="cmh-conflict-active-banner" role="status">
          <strong>
            当前生效裁决：{ACTION_LABELS[item.resolution.action]}
            {item.resolution.resolved_value
              ? ` · ${item.topic} = ${item.resolution.resolved_value}`
              : ""}
          </strong>
          {item.resolution.rationale ? (
            <p className="cmh-muted">依据：{item.resolution.rationale}</p>
          ) : null}
        </div>
      ) : null}

      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {/* Side-by-side visible candidate originals */}
      <div className="cmh-conflict-grid" aria-label={`${item.topic} 候选原文对比`}>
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
                    {cand.is_correction ? "明确更正" : "普通决定"}
                  </Badge>
                  {isAdopted ? <Badge tone="emerald">当前采纳</Badge> : null}
                </div>
              </div>

              <blockquote className="cmh-conflict-candidate__quote">
                {cand.original_text}
              </blockquote>
              {cand.assistant_excerpt ? (
                <p className="cmh-conflict-candidate__reply cmh-muted">
                  同轮回复：{cand.assistant_excerpt}
                </p>
              ) : null}

              <div className="cmh-conflict-candidate__meta cmh-muted">
                <span>
                  {cand.device_display_name} · {cand.source_display_name}（
                  {cand.adapter_id}）
                </span>
                <span className="cmh-mono">
                  {cand.accepted_at ? formatFullTimestamp(cand.accepted_at) : "时间未知"}
                </span>
              </div>

              <div className="cmh-conflict-candidate__actions">
                <Button
                  variant="ghost"
                  size="sm"
                  onClick={() => onOpenOriginal(cand.record_id)}
                >
                  <FileText size={13} /> 查看原文
                </Button>
                <Button
                  variant={isAdopted ? "secondary" : "primary"}
                  size="sm"
                  disabled={submitting || isAdopted}
                  onClick={() =>
                    void submit("adopt", { selectedRecordId: cand.record_id })
                  }
                >
                  <CheckCircle2 size={13} /> {isAdopted ? "已采纳此项" : "采纳此项"}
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
            裁决依据（可选，写入变更历史）
          </label>
          <input
            id={`cmh-rationale-${item.topic}`}
            className="cmh-input"
            maxLength={500}
            disabled={submitting}
            placeholder="例如：与架构评审结论一致，或按最新生产约束确认…"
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
            <Edit3 size={14} /> 更正为新结论
          </Button>
          <Button
            variant="ghost"
            size="sm"
            disabled={submitting || item.resolution?.action === "ignore"}
            onClick={() => void submit("ignore")}
          >
            <EyeOff size={14} /> 忽略分歧
          </Button>
        </div>

        {showCorrectForm ? (
          <div className="cmh-conflict-correct-box">
            <div className="cmh-field">
              <label htmlFor={`cmh-correct-${item.topic}`}>
                更正后的确认结论（不改写原会话记录）
              </label>
              <input
                id={`cmh-correct-${item.topic}`}
                className="cmh-input"
                maxLength={200}
                disabled={submitting}
                placeholder="输入最终确认的取值，例如 DuckDB"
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
                确认更正
              </Button>
              <Button
                variant="ghost"
                size="sm"
                disabled={submitting}
                onClick={() => setShowCorrectForm(false)}
              >
                取消
              </Button>
            </div>
          </div>
        ) : null}
      </div>

      {/* Audit / Change History */}
      {item.history.length > 0 ? (
        <details className="cmh-conflict-history" open={item.status === "reopened"}>
          <summary>
            <History size={14} /> 变更历史（{item.history.length} 条）
          </summary>
          <ul className="cmh-conflict-history__list">
            {item.history.map((entry) => (
              <li key={entry.history_id} className="cmh-conflict-history__item">
                <div className="cmh-conflict-history__row">
                  <Badge tone="neutral">#{entry.revision}</Badge>
                  <strong>{ACTION_LABELS[entry.action]}</strong>
                  {entry.resolved_value ? (
                    <span className="cmh-mono">{entry.resolved_value}</span>
                  ) : entry.evidence_redacted ? (
                    <span className="cmh-muted">（原依据已忘记或删除，已隐藏）</span>
                  ) : null}
                  <span className="cmh-mono cmh-muted">
                    {entry.recorded_at}
                  </span>
                </div>
                {entry.rationale ? (
                  <p className="cmh-muted">依据：{entry.rationale}</p>
                ) : null}
                {entry.evidence_redacted ? (
                  <p className="cmh-muted">
                    部分历史依据已被忘记或彻底删除，界面不展示被治理记录。
                  </p>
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
    <section className="cmh-stack" aria-label="项目决定冲突审阅">
      <div className="cmh-conflict-toolbar">
        <p className="cmh-muted">
          基于 ADR-0083 当前项目可见候选窗口检测互相竞争的用户决定。未裁决的分歧在召回时仍保持待确认状态，已忘记或删除的记录会自动隐藏。
        </p>
        <Button
          variant="secondary"
          size="sm"
          disabled={loading}
          onClick={() => void load()}
        >
          <RefreshCw size={14} className={loading ? "cmh-spin" : ""} /> 刷新冲突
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
        <p className="cmh-muted">正在检查当前项目的决定冲突…</p>
      ) : data && data.conflicts.length === 0 && data.resolved.length === 0 ? (
        <EmptyState
          icon={<AlertTriangle size={24} />}
          title="当前项目没有待确认的决定冲突"
          description="当跨设备或不同会话对同一事项给出互相竞争的决定或更正时，这里会并排呈现原文与来源供你裁决。"
        />
      ) : data ? (
        <div className="cmh-stack">
          {data.conflicts.length > 0 ? (
            <div className="cmh-stack">
              <h2 className="cmh-section-heading">
                待确认冲突（{data.conflicts.length}）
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
                已裁决记录（{data.resolved.length}）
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
