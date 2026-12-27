import {
  ArrowUpRight,
  ChevronLeft,
  ChevronRight,
  FolderInput,
  MessageSquareText,
  RefreshCw,
  Search,
  X,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import { summarizeHistoryItem } from "../api/history-display";
import {
  type HubItem,
  type HubProject,
  hubErrorMessage,
  readHub,
} from "../api/hub-api";
import { OriginalDrawer } from "../components/OriginalDrawer";
import {
  Badge,
  Button,
  CopyBlock,
  EmptyState,
  formatTimestamp,
  Modal,
} from "../components/ui";
import { useHub } from "../context/HubContext";
import { useI18n } from "../i18n/I18nContext";

const IMPORT_COMMAND =
  "cloud-memory-connector capture-init --state-dir /path/to/private-state \\\n" +
  "  --connection-file /path/to/private/connection.json \\\n" +
  "  --source-file /path/to/private/source.json\n" +
  "cloud-memory-connector collect --state-dir /path/to/private-state \\\n" +
  "  --connection-file /path/to/private/connection.json \\\n" +
  "  --source-file /path/to/private/source.json";

export function HistoryView({ project }: { project: HubProject }) {
  const { bootstrap } = useHub();
  const { t } = useI18n();
  const instance = bootstrap.instance_id;
  const scope = project.scope_id;

  const [items, setItems] = useState<HubItem[]>([]);
  const [offset, setOffset] = useState(0);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [selectedItem, setSelectedItem] = useState<HubItem | null>(null);
  const [importModalOpen, setImportModalOpen] = useState(false);

  const reqTicket = useRef(0);

  const load = useCallback(
    async (pageOffset: number, searchTerm: string) => {
      const ticket = ++reqTicket.current;
      setLoading(true);
      setError("");
      try {
        const page = searchTerm
          ? await readHub(instance, scope, "history-search", {
              query: searchTerm,
              limit: 10,
              offset: pageOffset,
            })
          : await readHub(instance, scope, "history-list", {
              limit: 10,
              offset: pageOffset,
            });
        if (ticket !== reqTicket.current) return;
        setItems(page.items);
        setNextOffset(page.next_offset);
      } catch (reason) {
        if (ticket === reqTicket.current) setError(hubErrorMessage(reason));
      } finally {
        if (ticket === reqTicket.current) setLoading(false);
      }
    },
    [instance, scope],
  );

  useEffect(() => {
    void load(offset, activeSearch);
  }, [offset, activeSearch, load]);

  function handleSearch(event: FormEvent) {
    event.preventDefault();
    setOffset(0);
    setActiveSearch(query.trim());
  }

  function clearSearch() {
    setQuery("");
    setOffset(0);
    setActiveSearch("");
  }

  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <h1>{t("history.title")}</h1>
          <p>{t("history.subtitle")}</p>
        </div>
        <div className="cmh-page-header__actions">
          <Button
            variant="secondary"
            size="sm"
            onClick={() => setImportModalOpen(true)}
          >
            <FolderInput size={15} />
            {t("history.importBtn")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={() => void load(offset, activeSearch)}
          >
            <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />
            {t("history.refresh")}
          </Button>
        </div>
      </header>

      <form className="cmh-search-bar" onSubmit={handleSearch}>
        <div className="cmh-search-input-wrap">
          <Search size={16} className="cmh-search-icon" />
          <input
            className="cmh-input cmh-search-input"
            aria-label={t("history.searchLabel")}
            placeholder={t("history.searchPlaceholder")}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {activeSearch || query ? (
            <button
              type="button"
              className="cmh-icon-btn cmh-search-clear"
              aria-label={t("history.clearSearch")}
              onClick={clearSearch}
            >
              <X size={15} />
            </button>
          ) : null}
        </div>
        <Button type="submit" variant="primary" disabled={loading || !query.trim()}>
          {t("history.searchBtn")}
        </Button>
        {activeSearch ? (
          <Badge tone="indigo">{t("history.keywordBadge", { query: activeSearch })}</Badge>
        ) : null}
      </form>

      {error ? (
        <div role="alert" className="cmh-alert cmh-alert--danger">
          <span>{error}</span>
          <Button
            variant="secondary"
            size="sm"
            onClick={() => void load(offset, activeSearch)}
          >
            {t("history.retry")}
          </Button>
        </div>
      ) : null}

      {!loading && !error && items.length === 0 ? (
        <EmptyState
          icon={<MessageSquareText size={24} />}
          title={activeSearch ? t("history.emptySearchTitle") : t("history.emptyTitle")}
          description={
            activeSearch ? t("history.emptySearchDesc") : t("history.emptyDesc")
          }
          actions={
            activeSearch ? (
              <Button variant="secondary" onClick={clearSearch}>
                {t("history.backAll")}
              </Button>
            ) : (
              <Button
                variant="secondary"
                onClick={() => setImportModalOpen(true)}
              >
                {t("history.learnImport")}
              </Button>
            )
          }
        />
      ) : (
        <section className="cmh-panel" aria-label={t("history.timelineAria")}>
          <div className="cmh-timeline-meta">
            <span>
              {loading
                ? t("history.loadingList")
                : activeSearch
                  ? t("history.hitCount", { count: items.length })
                  : t("history.pageCount", { count: items.length })}
            </span>
            <span className="cmh-mono">{t("history.clickHint")}</span>
          </div>

          <ul className="cmh-timeline-list">
            {items.map((item) => {
              const summary = summarizeHistoryItem({
                raw_id: item.record_id,
                content: item.content,
                truncated: item.next_content_offset !== null,
              });
              return (
                <li key={item.record_id}>
                  <button
                    type="button"
                    className="cmh-timeline-card"
                    onClick={() => setSelectedItem(item)}
                  >
                    <div className="cmh-timeline-card__top">
                      <div className="cmh-timeline-card__badges">
                        <Badge tone={summary.badgeTone}>
                          {summary.kindLabel}
                        </Badge>
                        {item.next_content_offset !== null ? (
                          <Badge tone="amber">{t("history.truncated")}</Badge>
                        ) : null}
                      </div>
                      <span className="cmh-mono cmh-timeline-card__time">
                        {item.source ? `${item.source} · ` : ""}
                        {formatTimestamp(item.memory_at)}
                      </span>
                    </div>

                    <h3 className="cmh-timeline-card__headline">
                      {summary.headline}
                    </h3>
                    <p className="cmh-timeline-card__sub">{summary.subline}</p>

                    <div className="cmh-timeline-card__foot cmh-mono">
                      <span>ID: {item.record_id}</span>
                      {item.session_id ? (
                        <span>{t("history.sessionLabel", { id: item.session_id })}</span>
                      ) : null}
                    </div>
                  </button>
                </li>
              );
            })}
          </ul>

          {offset > 0 || nextOffset !== null ? (
            <nav className="cmh-pagination" aria-label={t("history.paginationAria")}>
              <Button
                variant="secondary"
                size="sm"
                disabled={loading || offset === 0}
                onClick={() => setOffset(Math.max(0, offset - 10))}
              >
                <ChevronLeft size={15} /> {t("history.prev")}
              </Button>
              <span className="cmh-mono cmh-muted">
                {t("history.offset", { offset })}
              </span>
              <Button
                variant="secondary"
                size="sm"
                disabled={loading || nextOffset === null}
                onClick={() => {
                  if (nextOffset !== null) setOffset(nextOffset);
                }}
              >
                {t("history.next")} <ChevronRight size={15} />
              </Button>
            </nav>
          ) : null}
        </section>
      )}

      <OriginalDrawer
        instance={instance}
        scope={scope}
        recordId={selectedItem?.record_id ?? null}
        initialItem={selectedItem}
        onClose={() => setSelectedItem(null)}
      />

      <Modal
        open={importModalOpen}
        width="lg"
        title={t("history.importTitle")}
        subtitle={t("history.importSubtitle")}
        onClose={() => setImportModalOpen(false)}
        footer={
          <div className="cmh-inline-actions">
            <a
              className="cmh-btn cmh-btn--secondary"
              href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/source-capture.md"
              target="_blank"
              rel="noreferrer"
            >
              {t("history.importDocLink")} <ArrowUpRight size={14} />
            </a>
            <Button variant="primary" onClick={() => setImportModalOpen(false)}>
              {t("history.close")}
            </Button>
          </div>
        }
      >
        <div className="cmh-stack cmh-prose-sm">
          <ol className="cmh-numbered-steps">
            <li>
              {t("history.importStep1Before")}{" "}
              <code className="cmh-mono">claude-code</code>,{" "}
              <code className="cmh-mono">codex</code>,{" "}
              <code className="cmh-mono">deepseek-harness</code>,{" "}
              <code className="cmh-mono">t3-code</code>,{" "}
              <code className="cmh-mono">opencode</code>,{" "}
              <code className="cmh-mono">workbuddy</code>,{" "}
              <code className="cmh-mono">hermes</code>,{" "}
              <code className="cmh-mono">antigravity</code>,{" "}
              <code className="cmh-mono">cursor</code>{" "}
              {t("history.importStep1Or")}{" "}
              <code className="cmh-mono">windsurf</code>{" "}
              {t("history.importStep1After", { scope })}
            </li>
            <li>{t("history.importStep2")}</li>
            <li>{t("history.importStep3")}</li>
          </ol>
          <CopyBlock
            label={t("history.importCmdLabel")}
            code={IMPORT_COMMAND}
            copyLabel={t("history.importCopy")}
          />
          <p className="cmh-muted">{t("history.importNote")}</p>
        </div>
      </Modal>
    </div>
  );
}
