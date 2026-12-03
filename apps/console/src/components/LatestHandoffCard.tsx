import { ArrowRight, ChevronDown } from "lucide-react";
import type { LatestHandoff } from "../api/hub-api";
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
  const groups: HandoffGroup[] = data
    ? [
        { kind: "next", label: "下一步", entries: data.document.next_steps },
        { kind: "blocker", label: "当前阻塞", entries: data.document.blockers },
        { kind: "decision", label: "已做决定", entries: data.document.decisions },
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
          <h2 id="cmh-latest-handoff">继续上次任务</h2>
          {data && data.accepted_at !== null ? (
            <span className="cmh-latest-handoff__timestamp">
              {formatTimestamp(data.accepted_at)}
            </span>
          ) : null}
        </div>
        {data ? (
          <Button size="sm" variant="secondary" onClick={openOriginal}>
            查看原文
            <ArrowRight size={13} aria-hidden="true" />
          </Button>
        ) : null}
      </header>

      {loading ? (
        <p className="cmh-latest-handoff__status" role="status">
          正在读取任务交接…
        </p>
      ) : null}
      {error ? (
        <p className="cmh-alert cmh-alert--danger" role="alert">
          {error}
        </p>
      ) : null}
      {!loading && !error && !data ? (
        <p className="cmh-latest-handoff__status">当前项目还没有任务交接。</p>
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
                  展开其余 {remainingCount} 项
                </span>
                <span className="cmh-latest-handoff__collapse">
                  收起其余 {remainingCount} 项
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
                    title="查看原文"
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
