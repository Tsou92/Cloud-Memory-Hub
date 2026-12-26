import {
  AlertTriangle,
  ChevronLeft,
  ChevronRight,
  Database,
  Edit3,
  FileText,
  HelpCircle,
  RefreshCw,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useRef, useState } from "react";
import {
  correctHubMemory,
  type HubItem,
  type HubProject,
  hubErrorMessage,
  readHub,
} from "../api/hub-api";
import { listDecisionConflicts } from "../api/hub-conflicts";
import { DecisionConflictsPanel } from "../components/DecisionConflictsPanel";
import { OriginalDrawer } from "../components/OriginalDrawer";
import {
  Badge,
  Button,
  CopyBlock,
  EmptyState,
  formatFullTimestamp,
  layerMeta,
  Modal,
} from "../components/ui";
import { useHub } from "../context/HubContext";
import { useI18n } from "../i18n/I18nContext";
import type { ConsoleView, MemoriesSection, SettingsTab } from "../router";
import { GovernanceModal } from "./GovernanceModal";

export function MemoriesView({
  project,
  section = "memories",
  onNavigate,
}: {
  project: HubProject;
  section?: MemoriesSection;
  onNavigate(
    view: ConsoleView,
    tab?: SettingsTab,
    section?: MemoriesSection,
  ): void;
}) {
  const { bootstrap } = useHub();
  const { t } = useI18n();
  const instance = bootstrap.instance_id;
  const scope = project.scope_id;
  const supportsConflicts = bootstrap.features.includes("decision_conflicts");
  const [activeSection, setActiveSection] = useState<MemoriesSection>(
    supportsConflicts ? section : "memories",
  );
  const [pendingConflicts, setPendingConflicts] = useState(0);

  useEffect(() => {
    setActiveSection(supportsConflicts ? section : "memories");
  }, [section, supportsConflicts]);

  useEffect(() => {
    if (!supportsConflicts) return;
    const controller = new AbortController();
    void listDecisionConflicts(instance, scope, controller.signal)
      .then((res) => {
        if (!controller.signal.aborted) setPendingConflicts(res.pending_count);
      })
      .catch(() => {
        /* Badge count is optional; panel surfaces errors when opened. */
      });
    return () => controller.abort();
  }, [supportsConflicts, instance, scope]);

  const [items, setItems] = useState<HubItem[]>([]);
  const [offset, setOffset] = useState(0);
  const [nextOffset, setNextOffset] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const [activeSearch, setActiveSearch] = useState("");
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");

  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detail, setDetail] = useState<HubItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState("");
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState("");
  const [saving, setSaving] = useState(false);

  const [sourceId, setSourceId] = useState<string | null>(null);
  const [governanceId, setGovernanceId] = useState<string | null>(null);
  const [pendingSources, setPendingSources] = useState<string[]>([]);
  const [retainedSources, setRetainedSources] = useState<string[]>([]);
  const [notice, setNotice] = useState("");
  const [guideOpen, setGuideOpen] = useState(false);

  const listReq = useRef(0);
  const detailAbort = useRef<AbortController | null>(null);

  const loadList = useCallback(
    async (pageOffset: number, searchTerm: string) => {
      const ticket = ++listReq.current;
      setLoading(true);
      setError("");
      try {
        const page = searchTerm
          ? await readHub(instance, scope, "memory-search", {
              query: searchTerm,
              limit: 10,
            })
          : await readHub(instance, scope, "memory-list", {
              limit: 10,
              offset: pageOffset,
            });
        if (ticket !== listReq.current) return;
        setItems(page.items);
        setNextOffset(page.next_offset);
        if (page.items.length > 0) {
          setSelectedId((prev) =>
            prev && page.items.some((r) => r.record_id === prev)
              ? prev
              : page.items[0].record_id,
          );
        } else {
          setSelectedId(null);
          setDetail(null);
        }
      } catch (reason) {
        if (ticket === listReq.current) setError(hubErrorMessage(reason));
      } finally {
        if (ticket === listReq.current) setLoading(false);
      }
    },
    [instance, scope],
  );

  useEffect(() => {
    void loadList(offset, activeSearch);
  }, [offset, activeSearch, loadList]);

  const loadDetail = useCallback(
    async (recordId: string) => {
      detailAbort.current?.abort();
      const controller = new AbortController();
      detailAbort.current = controller;
      setDetail((prev) => (prev && prev.record_id === recordId ? prev : null));
      setDetailLoading(true);
      setDetailError("");
      setEditing(false);
      try {
        const page = await readHub(
          instance,
          scope,
          "memory-get",
          { record_id: recordId, content_offset: 0 },
          controller.signal,
        );
        if (!controller.signal.aborted) {
          setDetail(page.items[0]);
          setDraft(page.items[0].content);
        }
      } catch (reason) {
        if (!controller.signal.aborted) {
          setDetail((prev) => (prev && prev.record_id === recordId ? prev : null));
          setDetailError(hubErrorMessage(reason));
        }
      } finally {
        if (!controller.signal.aborted) setDetailLoading(false);
      }
    },
    [instance, scope],
  );

  useEffect(() => {
    if (selectedId) void loadDetail(selectedId);
    const activeDetail =
    detail && selectedId && detail.record_id === selectedId ? detail : null;

  return () => detailAbort.current?.abort();
  }, [selectedId, loadDetail]);

  function handleSearchSubmit(event: FormEvent) {
    event.preventDefault();
    const trimmed = query.trim();
    setOffset(0);
    setActiveSearch(trimmed);
  }

  function clearSearch() {
    setQuery("");
    setOffset(0);
    setActiveSearch("");
  }

  async function loadMoreContent() {
    if (!detail || detail.next_content_offset === null || detailLoading) return;
    setDetailLoading(true);
    setDetailError("");
    try {
      const next = await readHub(instance, scope, "memory-get", {
        record_id: detail.record_id,
        content_offset: detail.next_content_offset,
      });
      const merged = {
        ...next.items[0],
        content: detail.content + next.items[0].content,
      };
      setDetail(merged);
      setDraft(merged.content);
    } catch (reason) {
      setDetailError(hubErrorMessage(reason));
    } finally {
      setDetailLoading(false);
    }
  }

  async function saveCorrection() {
    if (!detail || !draft.trim() || saving) return;
    setSaving(true);
    setDetailError("");
    try {
      const saved = await correctHubMemory(scope, detail.record_id, draft);
      const updated = { ...detail, content: saved.content };
      setDetail(updated);
      setDraft(saved.content);
      setEditing(false);
      setNotice(t("memories.corrected"));
      setItems((rows) =>
        rows.map((r) =>
          r.record_id === saved.record_id ? { ...r, content: saved.content } : r,
        ),
      );
    } catch (reason) {
      setDetailError(hubErrorMessage(reason));
    } finally {
      setSaving(false);
    }
  }

  const activeDetail =
    detail && selectedId && detail.record_id === selectedId ? detail : null;

  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <h1>{t("memories.title")}</h1>
          <p>{t("memories.subtitle")}</p>
        </div>
        <div className="cmh-page-header__actions">
          <Button
            variant="ghost"
            size="sm"
            onClick={() => setGuideOpen(true)}
          >
            <HelpCircle size={15} />
            {t("memories.guideBtn")}
          </Button>
          <Button
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={() => void loadList(offset, activeSearch)}
          >
            <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />
            {t("memories.refreshList")}
          </Button>
        </div>
      </header>

      {supportsConflicts ? (
        <div className="cmh-segmented" role="tablist" aria-label={t("memories.viewSwitchAria")}>
          <button
            type="button"
            role="tab"
            aria-selected={activeSection === "memories"}
            className={`cmh-segmented__item${activeSection === "memories" ? " is-active" : ""}`}
            onClick={() => {
              setActiveSection("memories");
              onNavigate("memories", undefined, "memories");
            }}
          >
            <Database size={14} /> {t("memories.tabMemories")}
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={activeSection === "conflicts"}
            className={`cmh-segmented__item${activeSection === "conflicts" ? " is-active" : ""}`}
            onClick={() => {
              setActiveSection("conflicts");
              onNavigate("memories", undefined, "conflicts");
            }}
          >
            <AlertTriangle size={14} /> {t("memories.tabConflicts")}
            {pendingConflicts > 0 ? (
              <Badge tone="amber">{pendingConflicts}</Badge>
            ) : null}
          </button>
        </div>
      ) : null}

      {activeSection === "conflicts" && supportsConflicts ? (
        <DecisionConflictsPanel
          instance={instance}
          scope={scope}
          onPendingCountChange={setPendingConflicts}
        />
      ) : (
        <>

      {notice ? (
        <div role="status" className="cmh-alert cmh-alert--emerald">
          <span>{notice}</span>
          <button
            type="button"
            className="cmh-icon-btn"
            aria-label={t("memories.dismissNotice")}
            onClick={() => setNotice("")}
          >
            <X size={15} />
          </button>
        </div>
      ) : null}

      {retainedSources.length > 0 ? (
        <aside className="cmh-callout" aria-label={t("memories.retainedAria")}>
          <div className="cmh-callout__body">
            <strong>{t("memories.retainedTitle")}</strong>
            <p>{t("memories.retainedDesc")}</p>
          </div>
          <div className="cmh-inline-actions">
            {retainedSources.map((id, idx) => (
              <Button
                key={id}
                variant="secondary"
                size="sm"
                onClick={() => setSourceId(id)}
              >
                {t("memories.viewRetained")}
                {retainedSources.length > 1 ? ` ${idx + 1}` : ""}
              </Button>
            ))}
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setRetainedSources([])}
            >
              {t("memories.collapse")}
            </Button>
          </div>
        </aside>
      ) : null}

      {/* Search Bar */}
      <form className="cmh-search-bar" onSubmit={handleSearchSubmit}>
        <div className="cmh-search-input-wrap">
          <Search size={16} className="cmh-search-icon" />
          <input
            className="cmh-input cmh-search-input"
            aria-label={t("memories.searchLabel")}
            placeholder={t("memories.searchPlaceholder")}
            value={query}
            onChange={(event) => setQuery(event.target.value)}
          />
          {activeSearch || query ? (
            <button
              type="button"
              className="cmh-icon-btn cmh-search-clear"
              aria-label={t("memories.clearSearch")}
              onClick={clearSearch}
            >
              <X size={15} />
            </button>
          ) : null}
        </div>
        <Button type="submit" variant="primary" disabled={loading || !query.trim()}>
          {t("memories.searchBtn")}
        </Button>
        {activeSearch ? (
          <Badge tone="indigo">
            {t("memories.searchingBadge", { query: activeSearch })}
          </Badge>
        ) : null}
      </form>

      {error ? (
        <p role="alert" className="cmh-alert cmh-alert--danger">
          {error}
        </p>
      ) : null}

      {!loading && !error && items.length === 0 ? (
        activeSearch ? (
          <EmptyState
            icon={<Search size={24} />}
            title={t("memories.emptySearchTitle")}
            description={t("memories.emptySearchDesc")}
            actions={
              <Button variant="secondary" onClick={clearSearch}>
                {t("memories.emptySearchAction")}
              </Button>
            }
          />
        ) : (
          <EmptyState
            icon={<Database size={24} />}
            title={t("memories.emptyTitle")}
            description={t("memories.emptyDesc")}
            actions={
              <>
                <Button variant="secondary" onClick={() => onNavigate("history")}>
                  {t("memories.viewHistory")}
                </Button>
                <Button
                  variant="primary"
                  onClick={() => onNavigate("settings", "model")}
                >
                  {t("memories.configModel")}
                </Button>
              </>
            }
          >
            <ul className="cmh-empty__tips">
              <li>{t("memories.emptyTip1")}</li>
              <li>{t("memories.emptyTip2")}</li>
            </ul>
          </EmptyState>
        )
      ) : (
        <div className="cmh-split-workspace">
          {/* Master List */}
          <div className="cmh-master-pane">
            <div className="cmh-master-pane__meta">
              <span>
                {loading
                  ? t("memories.loadingList")
                  : t("memories.listCount", { count: items.length })}
              </span>
              {!activeSearch ? (
                <span className="cmh-mono">{t("memories.offset", { offset })}</span>
              ) : null}
            </div>

            <ul className="cmh-record-list" aria-label={t("memories.listAria")}>
              {items.map((item) => {
                const meta = layerMeta(item.layer);
                const selected = item.record_id === selectedId;
                const activeDetail =
    detail && selectedId && detail.record_id === selectedId ? detail : null;

  return (
                  <li key={item.record_id}>
                    <button
                      type="button"
                      className={`cmh-record-item${selected ? " is-selected" : ""}`}
                      onClick={() => setSelectedId(item.record_id)}
                    >
                      <div className="cmh-record-item__top">
                        <Badge tone={meta.tone}>{meta.label}</Badge>
                        {item.source_raw_ids.length > 0 ? (
                          <span className="cmh-record-item__sources">
                            {t("memories.sourceCount", {
                              count: item.source_raw_ids.length,
                            })}
                          </span>
                        ) : null}
                      </div>
                      <p className="cmh-record-item__snippet">{item.content}</p>
                    </button>
                  </li>
                );
              })}
            </ul>

            {!activeSearch && (offset > 0 || nextOffset !== null) ? (
              <nav className="cmh-pagination" aria-label={t("memories.paginationAria")}>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={loading || offset === 0}
                  onClick={() => setOffset(Math.max(0, offset - 10))}
                >
                  <ChevronLeft size={15} /> {t("memories.prev")}
                </Button>
                <Button
                  variant="secondary"
                  size="sm"
                  disabled={loading || nextOffset === null}
                  onClick={() => {
                    if (nextOffset !== null) setOffset(nextOffset);
                  }}
                >
                  {t("memories.next")} <ChevronRight size={15} />
                </Button>
              </nav>
            ) : null}
          </div>

          {/* Detail & Inline Correction Pane */}
          <section className="cmh-detail-pane" aria-label={t("memories.detailAria")}>
            {detailLoading && !activeDetail ? (
              <p className="cmh-muted">{t("memories.loadingDetail")}</p>
            ) : !activeDetail && detailError && selectedId ? (
              <div className="cmh-stack">
                <p role="alert" className="cmh-alert cmh-alert--danger">
                  {detailError}
                </p>
                <div className="cmh-inline-actions">
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => void loadDetail(selectedId)}
                  >
                    <RefreshCw size={14} /> {t("memories.retry")}
                  </Button>
                </div>
              </div>
            ) : !activeDetail ? (
              <p className="cmh-muted">{t("memories.selectHint")}</p>
            ) : (
              <div className="cmh-stack">
                <header className="cmh-detail-pane__header">
                  <div className="cmh-detail-pane__badges">
                    <Badge tone={layerMeta(activeDetail.layer).tone}>
                      {layerMeta(activeDetail.layer).label}
                    </Badge>
                    <span className="cmh-mono cmh-muted">
                      {formatFullTimestamp(activeDetail.memory_at)}
                    </span>
                  </div>
                  <div className="cmh-inline-actions">
                    {!editing ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        disabled={activeDetail.next_content_offset !== null}
                        title={
                          activeDetail.next_content_offset !== null
                            ? t("memories.loadFullFirst")
                            : undefined
                        }
                        onClick={() => {
                          setDraft(activeDetail.content);
                          setEditing(true);
                        }}
                      >
                        <Edit3 size={14} /> {t("memories.correctBtn")}
                      </Button>
                    ) : null}
                    <Button
                      variant="danger"
                      size="sm"
                      onClick={() => {
                        setPendingSources([
                          ...new Set(activeDetail.source_raw_ids.filter(Boolean)),
                        ]);
                        setRetainedSources([]);
                        setNotice("");
                        setGovernanceId(activeDetail.record_id);
                      }}
                    >
                      <Trash2 size={14} /> {t("memories.govBtn")}
                    </Button>
                  </div>
                </header>

                {detailError ? (
                  <p role="alert" className="cmh-alert cmh-alert--danger">
                    {detailError}
                  </p>
                ) : null}

                {editing ? (
                  <div className="cmh-stack">
                    <div className="cmh-field">
                      <label htmlFor="cmh-memory-editor">{t("memories.editorLabel")}</label>
                      <textarea
                        id="cmh-memory-editor"
                        className="cmh-textarea"
                        rows={8}
                        value={draft}
                        disabled={saving}
                        onChange={(event) => setDraft(event.target.value)}
                      />
                    </div>
                    <div className="cmh-inline-actions">
                      <Button
                        variant="primary"
                        loading={saving}
                        disabled={!draft.trim() || draft === activeDetail.content}
                        onClick={() => void saveCorrection()}
                      >
                        {t("memories.saveBtn")}
                      </Button>
                      <Button
                        variant="ghost"
                        disabled={saving}
                        onClick={() => {
                          setDraft(activeDetail.content);
                          setEditing(false);
                        }}
                      >
                        {t("memories.cancelBtn")}
                      </Button>
                    </div>
                  </div>
                ) : (
                  <div className="cmh-detail-body">
                    <p className="cmh-prose">{activeDetail.content}</p>
                    {activeDetail.next_content_offset !== null ? (
                      <Button
                        variant="secondary"
                        size="sm"
                        loading={detailLoading}
                        onClick={() => void loadMoreContent()}
                      >
                        {t("memories.loadMore")}
                      </Button>
                    ) : null}
                  </div>
                )}

                <div className="cmh-detail-meta">
                  <div>
                    <span>{t("memories.idLabel")}</span>
                    <code className="cmh-mono">{activeDetail.record_id}</code>
                  </div>
                  {activeDetail.agent_id ? (
                    <div>
                      <span>{t("memories.agentLabel")}</span>
                      <code className="cmh-mono">{activeDetail.agent_id}</code>
                    </div>
                  ) : null}
                </div>

                {/* Source Provenance Chips */}
                <div className="cmh-provenance-box">
                  <h4>{t("memories.provenanceTitle")}</h4>
                  {activeDetail.source_raw_ids.filter(Boolean).length > 0 ? (
                    <div className="cmh-chip-list">
                      {activeDetail.source_raw_ids.filter(Boolean).map((rawId, idx) => (
                        <button
                          key={rawId}
                          type="button"
                          className="cmh-source-chip"
                          onClick={() => setSourceId(rawId)}
                        >
                          <FileText size={13} />
                          <span>{t("memories.sourceChip", { index: idx + 1 })}</span>
                          <code className="cmh-mono">{rawId.slice(0, 14)}…</code>
                        </button>
                      ))}
                    </div>
                  ) : (
                    <p className="cmh-muted">{t("memories.noProvenance")}</p>
                  )}
                  {activeDetail.references_truncated ? (
                    <small className="cmh-muted">{t("memories.refsTruncated")}</small>
                  ) : null}
                </div>
              </div>
            )}
          </section>
        </div>
      )}

      <OriginalDrawer
        instance={instance}
        scope={scope}
        recordId={sourceId}
        onClose={() => setSourceId(null)}
      />

      <GovernanceModal
        instance={instance}
        scope={scope}
        recordId={governanceId}
        onClose={() => {
          setGovernanceId(null);
          setPendingSources([]);
        }}
        onCompleted={(_result, completedAction) => {
          setNotice(
            completedAction === "purge"
              ? t("memories.noticePurged")
              : t("memories.noticeForgotten"),
          );
          setRetainedSources(
            completedAction === "forget" && governanceId ? pendingSources : [],
          );
          setPendingSources([]);
          setGovernanceId(null);
          void loadList(offset, activeSearch);
        }}
      />

      <Modal
        open={guideOpen}
        title={t("memories.guideTitle")}
        subtitle={t("memories.guideSub")}
        onClose={() => setGuideOpen(false)}
      >
        <div className="cmh-stack cmh-prose-sm">
          <p>{t("memories.guideStep1")}</p>
          <CopyBlock
            label={t("memories.guideCmdLabel")}
            code={t("memories.guideCmdCode")}
          />
          <p>{t("memories.guideStep2")}</p>
          <p>{t("memories.guideStep3")}</p>
        </div>
      </Modal>
        </>
      )}
    </div>
  );
}
