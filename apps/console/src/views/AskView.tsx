import {
  BookOpen,
  Edit3,
  FileText,
  Globe2,
  Send,
  Sparkles,
  Square,
  Trash2,
} from "lucide-react";
import { type FormEvent, useEffect, useRef, useState } from "react";
import {
  type AskCitation,
  askHubStream,
  type HubAskAnswer,
} from "../api/hub-ask";
import {
  correctHubMemory,
  type HubItem,
  type HubProject,
  hubErrorMessage,
  readHub,
} from "../api/hub-api";
import { OriginalDrawer } from "../components/OriginalDrawer";
import {
  Badge,
  Button,
  Drawer,
  EmptyState,
  layerMeta,
} from "../components/ui";
import { useHub } from "../context/HubContext";
import { useI18n } from "../i18n/I18nContext";
import { GovernanceModal } from "./GovernanceModal";

const SUGGESTION_KEYS = [
  "ask.suggestion1",
  "ask.suggestion2",
  "ask.suggestion3",
];

export function AskView({ project }: { project: HubProject }) {
  const { bootstrap, select } = useHub();
  const { t } = useI18n();
  const instance = bootstrap.instance_id;
  const scope = project.scope_id;
  const enabled = bootstrap.features.includes("scoped_console_ask");
  const isGlobal = scope === "global";

  const [question, setQuestion] = useState("");
  const [submittedQuestion, setSubmittedQuestion] = useState("");
  const [busy, setBusy] = useState(false);
  const [stage, setStage] = useState<"idle" | "recalling" | "streaming">("idle");
  const [partialText, setPartialText] = useState("");
  const [recalled, setRecalled] = useState<AskCitation[]>([]);
  const [answer, setAnswer] = useState<HubAskAnswer | null>(null);
  const [error, setError] = useState("");

  // Citation detail drawer state (replaces bottom-stacked Russian-doll sections)
  const [citationId, setCitationId] = useState<string | null>(null);
  const [citationDetail, setCitationDetail] = useState<HubItem | null>(null);
  const [citationLoading, setCitationLoading] = useState(false);
  const [citationError, setCitationError] = useState("");
  const [editingCitation, setEditingCitation] = useState(false);
  const [citationDraft, setCitationDraft] = useState("");
  const [savingCitation, setSavingCitation] = useState(false);

  const [sourceId, setSourceId] = useState<string | null>(null);
  const [governanceId, setGovernanceId] = useState<string | null>(null);

  const controllerRef = useRef<AbortController | null>(null);
  useEffect(() => () => controllerRef.current?.abort(), []);

  async function runQuestion(promptText: string) {
    const trimmed = promptText.trim();
    if (!enabled || busy || !trimmed) return;
    const next = new AbortController();
    controllerRef.current?.abort();
    controllerRef.current = next;

    setSubmittedQuestion(trimmed);
    setAnswer(null);
    setPartialText("");
    setRecalled([]);
    setCitationId(null);
    setError("");
    setBusy(true);
    setStage("recalling");

    try {
      const finalResult = await askHubStream(scope, trimmed, next.signal, {
        onRecall(memories) {
          setRecalled(memories);
          setStage("streaming");
        },
        onDelta(text) {
          setStage("streaming");
          setPartialText(text);
        },
      });
      if (!next.signal.aborted) {
        setAnswer(finalResult);
      }
    } catch (reason) {
      if (!next.signal.aborted) {
        setError(hubErrorMessage(reason));
      }
    } finally {
      if (!next.signal.aborted) {
        setBusy(false);
        setStage("idle");
      }
    }
  }

  function handleSubmit(event: FormEvent) {
    event.preventDefault();
    void runQuestion(question);
  }

  useEffect(() => {
    if (!citationId) {
      setCitationDetail(null);
      setEditingCitation(false);
      return;
    }
    const ctrl = new AbortController();
    setCitationLoading(true);
    setCitationError("");
    setEditingCitation(false);
    void readHub(
      instance,
      scope,
      "memory-get",
      { record_id: citationId, content_offset: 0 },
      ctrl.signal,
    )
      .then(
        (page) => {
          if (!ctrl.signal.aborted) {
            setCitationDetail(page.items[0]);
            setCitationDraft(page.items[0].content);
          }
        },
        (reason) => {
          if (!ctrl.signal.aborted) setCitationError(hubErrorMessage(reason));
        },
      )
      .finally(() => {
        if (!ctrl.signal.aborted) setCitationLoading(false);
      });
    return () => ctrl.abort();
  }, [citationId, instance, scope]);

  async function saveCitationCorrection() {
    if (!citationDetail || !citationDraft.trim() || savingCitation) return;
    setSavingCitation(true);
    setCitationError("");
    try {
      const saved = await correctHubMemory(
        scope,
        citationDetail.record_id,
        citationDraft,
      );
      setCitationDetail({ ...citationDetail, content: saved.content });
      setCitationDraft(saved.content);
      setEditingCitation(false);
      setAnswer((prev) =>
        prev
          ? {
              ...prev,
              memories: prev.memories.map((m) =>
                m.memory_id === saved.record_id
                  ? { ...m, content: saved.content }
                  : m,
              ),
            }
          : prev,
      );
    } catch (reason) {
      setCitationError(hubErrorMessage(reason));
    } finally {
      setSavingCitation(false);
    }
  }

  const modeBadge = answer
    ? {
        generated: { label: t("ask.modeGenerated"), tone: "indigo" as const },
        extractive: { label: t("ask.modeExtractive"), tone: "blue" as const },
        empty: { label: t("ask.modeEmpty"), tone: "neutral" as const },
      }[answer.mode]
    : null;

  const citations = answer ? answer.memories : recalled;

  return (
    <div className="cmh-page">
      <header className="cmh-page-header">
        <div>
          <div className="cmh-page-header__title-row">
            <h1>{t("ask.title")}</h1>
            <Badge tone={isGlobal ? "blue" : "indigo"}>
              {t("ask.scopeBadge", { name: project.display_name })}
            </Badge>
          </div>
          <p>{t("ask.subtitle")}</p>
        </div>
        {!isGlobal ? (
          <div className="cmh-page-header__actions">
            <Button
              variant="secondary"
              size="sm"
              onClick={() => select("global")}
            >
              <Globe2 size={14} />
              {t("ask.switchGlobal")}
            </Button>
          </div>
        ) : null}
      </header>

      {!enabled ? (
        <EmptyState
          title={t("ask.disabledTitle")}
          description={t("ask.disabledDesc")}
        />
      ) : (
        <div className="cmh-ask-workbench">
          <form className="cmh-ask-composer" onSubmit={handleSubmit}>
            <label htmlFor="cmh-ask-input" className="cmh-sr-only">
              {t("ask.inputLabel")}
            </label>
            <textarea
              id="cmh-ask-input"
              aria-label={t("ask.inputLabel")}
              className="cmh-ask-composer__textarea"
              rows={3}
              maxLength={4096}
              placeholder={t("ask.placeholder", { name: project.display_name })}
              value={question}
              disabled={busy}
              onChange={(event) => setQuestion(event.target.value)}
              onKeyDown={(event) => {
                if ((event.metaKey || event.ctrlKey) && event.key === "Enter") {
                  event.preventDefault();
                  void runQuestion(question);
                }
              }}
            />
            <div className="cmh-ask-composer__bar">
              <span className="cmh-muted">{t("ask.composerHint")}</span>
              <div className="cmh-inline-actions">
                {busy ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => {
                      controllerRef.current?.abort();
                      setBusy(false);
                      setStage("idle");
                    }}
                  >
                    <Square size={13} /> {t("ask.stop")}
                  </Button>
                ) : null}
                <Button
                  type="submit"
                  variant="primary"
                  loading={busy}
                  disabled={!question.trim()}
                >
                  <Send size={14} /> {t("ask.submit")}
                </Button>
              </div>
            </div>
          </form>

          {!busy && !answer && !error ? (
            <section className="cmh-ask-suggestions" aria-label={t("ask.suggestAria")}>
              <span className="cmh-ask-suggestions__label">{t("ask.suggestLabel")}</span>
              <div className="cmh-ask-suggestions__list">
                {SUGGESTION_KEYS.map((key) => {
                  const item = t(key);
                  return (
                    <button
                      key={key}
                      type="button"
                      className="cmh-suggestion-pill"
                      onClick={() => {
                        setQuestion(item);
                        void runQuestion(item);
                      }}
                    >
                      <Sparkles size={13} />
                      <span>{item}</span>
                    </button>
                  );
                })}
              </div>
            </section>
          ) : null}

          {error ? (
            <p role="alert" className="cmh-alert cmh-alert--danger">
              {error}
            </p>
          ) : null}

          {busy || answer ? (
            <section className="cmh-panel cmh-answer-card" aria-label={t("ask.resultAria")}>
              <header className="cmh-answer-card__head">
                <div>
                  <span className="cmh-panel__eyebrow">{t("ask.questionEyebrow")}</span>
                  <h2>{submittedQuestion}</h2>
                </div>
                {busy ? (
                  <Badge tone="indigo" dot>
                    {stage === "recalling"
                      ? t("ask.stageRecalling")
                      : t("ask.stageStreaming")}
                  </Badge>
                ) : modeBadge ? (
                  <Badge tone={modeBadge.tone}>{modeBadge.label}</Badge>
                ) : null}
              </header>

              <div className="cmh-answer-card__body">
                {answer ? (
                  <p className="cmh-prose">{answer.answer}</p>
                ) : partialText ? (
                  <p className="cmh-prose">{partialText}</p>
                ) : (
                  <p role="status" className="cmh-muted">
                    {t("ask.searching")}
                  </p>
                )}
              </div>

              <footer className="cmh-answer-card__citations">
                <div className="cmh-answer-card__cite-title">
                  <BookOpen size={15} />
                  <span>{t("ask.citationsTitle", { count: citations.length })}</span>
                </div>
                {citations.length > 0 ? (
                  <ul className="cmh-citation-grid">
                    {citations.map((cite, idx) => (
                      <li key={cite.memory_id}>
                        <button
                          type="button"
                          className={`cmh-citation-card${citationId === cite.memory_id ? " is-active" : ""}`}
                          onClick={() => setCitationId(cite.memory_id)}
                        >
                          <span className="cmh-citation-card__index cmh-mono">
                            [{idx + 1}]
                          </span>
                          <p>{cite.content}</p>
                        </button>
                      </li>
                    ))}
                  </ul>
                ) : !busy ? (
                  <p className="cmh-muted">{t("ask.noCitations")}</p>
                ) : null}
              </footer>
            </section>
          ) : null}
        </div>
      )}

      {/* Citation Detail Drawer */}
      <Drawer
        open={Boolean(citationId)}
        title={t("ask.drawerTitle")}
        subtitle={citationId ? t("ask.drawerSubtitle", { id: citationId }) : undefined}
        onClose={() => setCitationId(null)}
        actions={
          citationDetail && !editingCitation ? (
            <div className="cmh-inline-actions">
              <Button
                variant="secondary"
                size="sm"
                onClick={() => {
                  setCitationDraft(citationDetail.content);
                  setEditingCitation(true);
                }}
              >
                <Edit3 size={13} /> {t("ask.correct")}
              </Button>
              <Button
                variant="danger"
                size="sm"
                onClick={() => setGovernanceId(citationDetail.record_id)}
              >
                <Trash2 size={13} /> {t("ask.forgetDelete")}
              </Button>
            </div>
          ) : undefined
        }
      >
        {citationLoading ? (
          <p className="cmh-muted">{t("ask.loadingCitation")}</p>
        ) : citationError ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {citationError}
          </p>
        ) : citationDetail ? (
          <div className="cmh-stack">
            <div>
              <Badge tone={layerMeta(citationDetail.layer).tone}>
                {layerMeta(citationDetail.layer).label}
              </Badge>
            </div>

            {editingCitation ? (
              <div className="cmh-stack">
                <textarea
                  className="cmh-textarea"
                  rows={7}
                  value={citationDraft}
                  disabled={savingCitation}
                  onChange={(event) => setCitationDraft(event.target.value)}
                />
                <div className="cmh-inline-actions">
                  <Button
                    variant="primary"
                    loading={savingCitation}
                    disabled={
                      !citationDraft.trim() ||
                      citationDraft === citationDetail.content
                    }
                    onClick={() => void saveCitationCorrection()}
                  >
                    {t("ask.save")}
                  </Button>
                  <Button
                    variant="ghost"
                    disabled={savingCitation}
                    onClick={() => setEditingCitation(false)}
                  >
                    {t("ask.cancel")}
                  </Button>
                </div>
              </div>
            ) : (
              <p className="cmh-prose">{citationDetail.content}</p>
            )}

            <div className="cmh-provenance-box">
              <h4>{t("ask.provenanceTitle")}</h4>
              {citationDetail.source_raw_ids.filter(Boolean).length > 0 ? (
                <div className="cmh-chip-list">
                  {citationDetail.source_raw_ids.filter(Boolean).map((rawId, i) => (
                    <button
                      key={rawId}
                      type="button"
                      className="cmh-source-chip"
                      onClick={() => setSourceId(rawId)}
                    >
                      <FileText size={13} />
                      <span>{t("ask.openSource", { index: i + 1 })}</span>
                      <code className="cmh-mono">{rawId.slice(0, 14)}…</code>
                    </button>
                  ))}
                </div>
              ) : (
                <p className="cmh-muted">{t("ask.noSources")}</p>
              )}
            </div>
          </div>
        ) : null}
      </Drawer>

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
        onClose={() => setGovernanceId(null)}
        onCompleted={() => {
          setGovernanceId(null);
          setCitationId(null);
        }}
      />
    </div>
  );
}
