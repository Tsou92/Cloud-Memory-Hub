import { ArrowRight, ChevronDown } from "lucide-react";
import type { LatestHandoff } from "../api/hub-api";
import { useI18n } from "../i18n/I18nContext";
import { Button, formatTimestamp } from "./ui";

type HandoffGroup = {
  kind: "next" | "blocker" | "decision";
  label: string;
  entries: string[];
};

export function LatestHandoffCard({
  data,
  error,
  loading,
  onOpen,
}: {
  data: LatestHandoff | null;
  error: string;
  loading: boolean;
  onOpen(recordId: string): void;
}) {
  const { t } = useI18n();
  const groups: HandoffGroup[] = data
    ? [
        { kind: "next", label: t("handoff.next"), entries: data.document.next_steps },
        { kind: "blocker", label: t("handoff.blocker"), entries: data.document.blockers },
        { kind: "decision", label: t("handoff.decision"), entries: data.document.decisions },
      ]
    : [];
  const remainingGroups = groups.map((group) => ({
    ...group,
    entries: group.entries.slice(1),
  }));
  const remainingCount = remainingGroups.reduce(
    (total, group) => total + group.entries.length,
    0,
  );
  const openOriginal = () => {
    if (data) onOpen(data.record_id);
  };

  return (
    <section
      className="cmh-panel cmh-latest-handoff"
      aria-labelledby="cmh-latest-handoff"
    >
      <header className="cmh-latest-handoff__header">
        <div className="cmh-latest-handoff__heading">
          <h2 id="cmh-latest-handoff">{t("handoff.title")}</h2>
          {data && data.accepted_at !== null ? (
            <span className="cmh-latest-handoff__timestamp">
              {formatTimestamp(data.accepted_at)}
            </span>
          ) : null}
        </div>
        {data ? (
          <Button size="sm" variant="secondary" onClick={openOriginal}>
            {t("handoff.viewOriginal")}
            <ArrowRight size={13} aria-hidden="true" />
          </Button>
        ) : null}
      </header>

      {loading ? (
        <p className="cmh-latest-handoff__status" role="status">
          {t("handoff.loading")}
        </p>
      ) : null}
      {error ? (
        <p className="cmh-alert cmh-alert--danger" role="alert">
          {error}
        </p>
      ) : null}
      {!loading && !error && !data ? (
        <p className="cmh-latest-handoff__status">{t("handoff.empty")}</p>
      ) : null}

      {data ? (
        <>
          <p className="cmh-latest-handoff__goal">{data.document.goal}</p>
          <p className="cmh-latest-handoff__state">{data.document.state}</p>
          <HandoffRows groups={groups} preview onOpen={openOriginal} />
          {remainingCount > 0 ? (
            <details className="cmh-latest-handoff__details">
              <summary>
                <span className="cmh-latest-handoff__expand">
                  {t("handoff.expand", { count: remainingCount })}
                </span>
                <span className="cmh-latest-handoff__collapse">
                  {t("handoff.collapse", { count: remainingCount })}
                </span>
                <ChevronDown size={14} aria-hidden="true" />
              </summary>
              <HandoffRows groups={remainingGroups} onOpen={openOriginal} />
            </details>
          ) : null}
        </>
      ) : null}
    </section>
  );
}

function HandoffRows({
  groups,
  preview = false,
  onOpen,
}: {
  groups: HandoffGroup[];
  preview?: boolean;
  onOpen(): void;
}) {
  const { t } = useI18n();
  const visibleGroups = groups.filter((group) => group.entries.length > 0);
  if (visibleGroups.length === 0) return null;
  const className = preview
    ? "cmh-latest-handoff__rows cmh-latest-handoff__rows--preview"
    : "cmh-latest-handoff__rows";

  return (
    <dl className={className}>
      {visibleGroups.map(({ kind, label, entries }) => (
        <div className="cmh-latest-handoff__group" key={kind}>
          <dt className={`cmh-latest-handoff__label cmh-latest-handoff__label--${kind}`}>
            {label}
          </dt>
          <dd>
            <ul>
              {(preview ? entries.slice(0, 1) : entries).map((entry, index) => (
                <li key={index}>
                  <button
                    className="cmh-latest-handoff__entry"
                    type="button"
                    title={t("handoff.viewOriginal")}
                    onClick={onOpen}
                  >
                    <span>{entry}</span>
                    <ArrowRight size={13} aria-hidden="true" />
                  </button>
                </li>
              ))}
            </ul>
          </dd>
        </div>
      ))}
    </dl>
  );
}
