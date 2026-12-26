import { useEffect, useState } from "react";
import {
  type HistoryDisplay,
  historyDisplay,
  summarizeHistoryItem,
} from "../api/history-display";
import {
  type HubItem,
  hubErrorMessage,
  readHub,
} from "../api/hub-api";
import { useI18n } from "../i18n/I18nContext";
import { Badge, Button, CopyBlock, Drawer, formatFullTimestamp } from "./ui";

export function OriginalDrawer({
  instance,
  scope,
  recordId,
  initialItem = null,
  onClose,
}: {
  instance: string;
  scope: string;
  recordId: string | null;
  initialItem?: HubItem | null;
  onClose(): void;
}) {
  const { t } = useI18n();
  const [item, setItem] = useState<HubItem | null>(initialItem);
  const [loading, setLoading] = useState(false);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState("");
  const [mode, setMode] = useState<"readable" | "raw">("readable");

  useEffect(() => {
    if (!recordId) {
      setItem(null);
      setError("");
      return;
    }
    setMode("readable");
    if (initialItem && initialItem.record_id === recordId) {
      setItem(initialItem);
      setError("");
      return;
    }
    const controller = new AbortController();
    setLoading(true);
    setError("");
    setItem(null);
    void readHub(
      instance,
      scope,
      "history-get",
      { record_id: recordId, content_offset: 0 },
      controller.signal,
    )
      .then(
        (page) => {
          if (!controller.signal.aborted) setItem(page.items[0]);
        },
        (reason) => {
          if (!controller.signal.aborted) setError(hubErrorMessage(reason));
        },
      )
      .finally(() => {
        if (!controller.signal.aborted) setLoading(false);
      });
    return () => controller.abort();
  }, [instance, scope, recordId, initialItem]);

  async function loadMore() {
    if (!item || item.next_content_offset === null || loadingMore) return;
    setLoadingMore(true);
    setError("");
    try {
      const next = await readHub(instance, scope, "history-get", {
        record_id: item.record_id,
        content_offset: item.next_content_offset,
      });
      const chunk = next.items[0];
      setItem({
        ...chunk,
        content: item.content + chunk.content,
      });
    } catch (reason) {
      setError(hubErrorMessage(reason));
    } finally {
      setLoadingMore(false);
    }
  }

  const parsed = item
    ? historyDisplay({
        raw_id: item.record_id,
        content: item.content,
        truncated: item.next_content_offset !== null,
      })
    : null;
  const summary = item
    ? summarizeHistoryItem({
        raw_id: item.record_id,
        content: item.content,
        truncated: item.next_content_offset !== null,
      })
    : null;

  return (
    <Drawer
      open={Boolean(recordId)}
      title={t("drawer.original.title")}
      subtitle={recordId ? t("drawer.original.subtitle", { id: recordId }) : undefined}
      onClose={onClose}
      actions={
        parsed ? (
          <div className="cmh-segmented" role="tablist" aria-label={t("drawer.original.viewMode")}>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "readable"}
              className={mode === "readable" ? "is-active" : ""}
              onClick={() => setMode("readable")}
            >
              {t("drawer.original.tabReadable")}
            </button>
            <button
              type="button"
              role="tab"
              aria-selected={mode === "raw"}
              className={mode === "raw" ? "is-active" : ""}
              onClick={() => setMode("raw")}
            >
              {t("drawer.original.tabRaw")}
            </button>
          </div>
        ) : undefined
      }
    >
      {loading ? (
        <p role="status" className="cmh-muted">
          {t("drawer.original.loading")}
        </p>
      ) : error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : item ? (
        <div className="cmh-stack">
          <div className="cmh-meta-grid">
            <div>
              <span>{t("drawer.original.kindLabel")}</span>
              <strong>
                <Badge tone={summary?.badgeTone ?? "neutral"}>
                  {summary?.kindLabel ?? t("drawer.original.defaultKind")}
                </Badge>
              </strong>
            </div>
            <div>
              <span>{t("drawer.original.acceptedAt")}</span>
              <strong className="cmh-mono">
                {formatFullTimestamp(item.memory_at)}
              </strong>
            </div>
            <div>
              <span>{t("drawer.original.sourceId")}</span>
              <strong className="cmh-mono">
                {item.source || t("drawer.original.untagged")}
              </strong>
            </div>
            <div>
              <span>{t("drawer.original.sessionId")}</span>
              <strong className="cmh-mono">
                {item.session_id || t("drawer.original.notProvided")}
              </strong>
            </div>
          </div>

          {item.next_content_offset !== null ? (
            <div className="cmh-alert cmh-alert--amber">
              <span>{t("drawer.original.truncatedNotice")}</span>
              <Button
                size="sm"
                variant="secondary"
                loading={loadingMore}
                onClick={() => void loadMore()}
              >
                {t("drawer.original.loadMore")}
              </Button>
            </div>
          ) : null}

          {parsed && mode === "readable" ? (
            <ReadableOriginalView display={parsed} />
          ) : (
            <CopyBlock
              label={t("drawer.original.rawBlockLabel")}
              code={item.content}
              copyLabel={t("drawer.original.copyRaw")}
            />
          )}
        </div>
      ) : null}
    </Drawer>
  );
}

export function ReadableOriginalView({ display }: { display: HistoryDisplay }) {
  const { t } = useI18n();
  if (display.kind === "remember") {
    return (
      <div className="cmh-panel cmh-panel--inset">
        <div className="cmh-panel__eyebrow">{t("drawer.original.rememberEyebrow")}</div>
        <p className="cmh-prose">{display.text}</p>
      </div>
    );
  }
  if (display.kind === "handoff") {
    const doc = display.handoff;
    return (
      <div className="cmh-handoff-card">
        <div className="cmh-handoff-section">
          <h4>{t("drawer.original.handoffGoal")}</h4>
          <p className="cmh-prose">{doc.goal}</p>
        </div>
        <div className="cmh-handoff-section">
          <h4>{t("drawer.original.handoffState")}</h4>
          <p className="cmh-prose">{doc.state}</p>
        </div>
        <div className="cmh-handoff-cols">
          <HandoffGroup title={t("drawer.original.handoffDecisions")} items={doc.decisions} />
          <HandoffGroup title={t("drawer.original.handoffNext")} items={doc.next_steps} />
          <HandoffGroup title={t("drawer.original.handoffBlockers")} items={doc.blockers} />
        </div>
      </div>
    );
  }
  return (
    <div className="cmh-transcript">
      {display.messages.map((msg, idx) => {
        const roleMeta = {
          user: { label: t("drawer.original.roleUser"), tone: "indigo" as const },
          assistant: { label: t("drawer.original.roleAssistant"), tone: "emerald" as const },
          tool: { label: t("drawer.original.roleTool"), tone: "neutral" as const },
        }[msg.role];
        return (
          <div
            key={`${idx}-${msg.role}`}
            className={`cmh-bubble cmh-bubble--${msg.role}`}
          >
            <div className="cmh-bubble__head">
              <Badge tone={roleMeta.tone}>{roleMeta.label}</Badge>
            </div>
            <p className="cmh-prose">{msg.text}</p>
          </div>
        );
      })}
    </div>
  );
}

function HandoffGroup({ title, items }: { title: string; items: string[] }) {
  const { t } = useI18n();
  return (
    <div className="cmh-handoff-group">
      <h5>{title}</h5>
      {items.length > 0 ? (
        <ul>
          {items.map((entry, idx) => (
            <li key={`${idx}-${entry.slice(0, 12)}`}>{entry}</li>
          ))}
        </ul>
      ) : (
        <p className="cmh-muted">{t("drawer.original.notRecorded")}</p>
      )}
    </div>
  );
}
