import {
  CheckCircle2,
  Cpu,
  Edit3,
  ListFilter,
  Play,
  Plus,
  RefreshCw,
  Trash2,
  XCircle,
} from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import {
  activateModelProfile,
  createModelProfile,
  deleteModelProfile,
  getModelCatalog,
  getModelProfiles,
  getSedimentation,
  ModelApiError,
  type ModelProbeResult,
  type ModelProfile,
  modelErrorMessage,
  type ProviderKind,
  probeModelProfile,
  readPendingProbe,
  setSedimentation,
  updateModelProfile,
} from "../../api/model-profiles";
import { Badge, Button, EmptyState, Modal, Select, Switch } from "../../components/ui";
import { useI18n } from "../../i18n/I18nContext";

const PRESETS: {
  label: string;
  provider: ProviderKind;
  baseUrl: string;
  placeholderModel: string;
}[] = [
  {
    label: "DeepSeek",
    provider: "openai_compatible",
    baseUrl: "https://api.deepseek.com/v1",
    placeholderModel: "deepseek-chat",
  },
  {
    label: "Anthropic Claude",
    provider: "anthropic",
    baseUrl: "https://api.anthropic.com",
    placeholderModel: "claude-sonnet-4-20250514",
  },
  {
    label: "OpenAI",
    provider: "openai_compatible",
    baseUrl: "https://api.openai.com/v1",
    placeholderModel: "gpt-4.1-mini",
  },
  {
    label: "Gemini (OpenAI)",
    provider: "openai_compatible",
    baseUrl: "https://generativelanguage.googleapis.com/v1beta/openai",
    placeholderModel: "gemini-2.5-flash",
  },
  {
    label: "Ollama",
    provider: "ollama",
    baseUrl: "http://host.docker.internal:11434",
    placeholderModel: "qwen2.5:14b",
  },
];

const PROVIDER_KEYS: Record<ProviderKind, string> = {
  openai_compatible: "model.provider.openai_compatible",
  anthropic: "model.provider.anthropic",
  ollama: "model.provider.ollama",
  hy_default: "model.provider.hy_default",
  local_onnx: "model.provider.local_onnx",
};

const STAGE_KEYS: Record<string, string> = {
  endpoint: "model.stage.endpoint",
  provider: "model.stage.provider",
  authentication: "model.stage.authentication",
  model: "model.stage.model",
  structured_output: "model.stage.structured_output",
  embedding: "model.stage.embedding",
};

export function ModelSettingsTab() {
  const { t } = useI18n();
  const [profiles, setProfiles] = useState<ModelProfile[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");

  const [sedimentation, setSedimentationState] = useState<boolean | null>(null);
  const [sedimentationBusy, setSedimentationBusy] = useState(false);

  const [probingId, setProbingId] = useState<string | null>(null);
  const [probeResult, setProbeResult] = useState<ModelProbeResult | null>(null);
  const [pendingProbeProfileId, setPendingProbeProfileId] = useState<
    string | null
  >(() => readPendingProbe()?.profileId ?? null);

  const [activatingId, setActivatingId] = useState<string | null>(null);
  const [deletingTarget, setDeletingTarget] = useState<ModelProfile | null>(
    null,
  );
  const [deleting, setDeleting] = useState(false);

  const [editorOpen, setEditorOpen] = useState(false);
  const [editingProfile, setEditingProfile] = useState<ModelProfile | null>(
    null,
  );

  const loadAll = useCallback(async () => {
    setLoading(true);
    setError("");
    try {
      const [rows, sed] = await Promise.all([
        getModelProfiles(),
        getSedimentation().catch(() => null),
      ]);
      setProfiles(rows);
      if (sed) setSedimentationState(sed.enabled);
      setPendingProbeProfileId(readPendingProbe()?.profileId ?? null);
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.loadErr"),
      );
    } finally {
      setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  async function toggleSedimentation(next: boolean) {
    if (sedimentationBusy) return;
    setSedimentationBusy(true);
    setError("");
    try {
      const saved = await setSedimentation(next);
      setSedimentationState(saved.enabled);
      setNotice(
        saved.enabled ? t("model.sedOnNotice") : t("model.sedOffNotice"),
      );
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.sedErr"),
      );
    } finally {
      setSedimentationBusy(false);
    }
  }

  async function handleProbe(profile: ModelProfile) {
    if (probingId) return;
    setProbingId(profile.profile_id);
    setError("");
    setNotice("");
    setProbeResult(null);
    try {
      const result = await probeModelProfile(
        profile.profile_id,
        profile.revision,
      );
      setProbeResult(result);
      setPendingProbeProfileId(readPendingProbe()?.profileId ?? null);
      const allOk = result.stages.every((s) => s.ok);
      if (allOk) {
        setNotice(t("model.probeOk", { name: profile.name }));
      } else {
        setError(t("model.probeWarn", { name: profile.name }));
      }
      await loadAll();
    } catch (reason) {
      setPendingProbeProfileId(readPendingProbe()?.profileId ?? null);
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : modelErrorMessage("probe_failed"),
      );
    } finally {
      setProbingId(null);
    }
  }

  async function handleActivate(profile: ModelProfile) {
    if (activatingId) return;
    setActivatingId(profile.profile_id);
    setError("");
    setNotice("");
    try {
      await activateModelProfile(profile.profile_id);
      setNotice(t("model.activateOk", { name: profile.name }));
      await loadAll();
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.activateErr"),
      );
    } finally {
      setActivatingId(null);
    }
  }

  async function confirmDelete() {
    if (!deletingTarget || deleting) return;
    setDeleting(true);
    setError("");
    try {
      await deleteModelProfile(deletingTarget.profile_id);
      setNotice(t("model.deleteOk", { name: deletingTarget.name }));
      setDeletingTarget(null);
      await loadAll();
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.deleteErr"),
      );
      setDeletingTarget(null);
    } finally {
      setDeleting(false);
    }
  }

  return (
    <div className="cmh-stack">
      {/* Sedimentation Toggle Card */}
      <section className="cmh-panel cmh-setting-banner" aria-label={t("model.toggleAria")}>
        <div>
          <h3>{t("model.toggleTitle")}</h3>
          <p>{t("model.toggleDesc")}</p>
        </div>
        <div className="cmh-inline-actions">
          <Badge tone={sedimentation ? "emerald" : "neutral"}>
            {sedimentation === null
              ? t("model.sedLoading")
              : sedimentation
                ? t("model.sedOn")
                : t("model.sedOff")}
          </Badge>
          <Switch
            label={t("model.toggleTitle")}
            checked={Boolean(sedimentation)}
            disabled={sedimentation === null || sedimentationBusy}
            onChange={(next) => void toggleSedimentation(next)}
          />
        </div>
      </section>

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

      {/* Probe Result Diagnostics Card */}
      {probeResult ? (
        <section className="cmh-panel cmh-panel--inset" aria-label={t("model.probeAria")}>
          <div className="cmh-panel__header">
            <h3>{t("model.probeTitle")}</h3>
            <Button
              variant="ghost"
              size="sm"
              onClick={() => setProbeResult(null)}
            >
              {t("model.collapse")}
            </Button>
          </div>
          <ul className="cmh-probe-stages">
            {probeResult.stages.map((st) => (
              <li key={st.stage} className="cmh-probe-stage">
                {st.ok ? (
                  <CheckCircle2 size={16} className="cmh-text-emerald" />
                ) : (
                  <XCircle size={16} className="cmh-text-danger" />
                )}
                <strong>{STAGE_KEYS[st.stage] ? t(STAGE_KEYS[st.stage]) : st.stage}</strong>
                <code className="cmh-mono">{st.code}</code>
                <span className="cmh-mono cmh-muted">{st.latency_ms} ms</span>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      {/* Model Profiles List */}
      <section className="cmh-panel" aria-label={t("model.listAria")}>
        <div className="cmh-panel__header">
          <div>
            <h2>{t("model.listHeading", { count: profiles.length })}</h2>
            <p>{t("model.listSub")}</p>
          </div>
          <div className="cmh-inline-actions">
            <Button
              variant="secondary"
              size="sm"
              disabled={loading}
              onClick={() => void loadAll()}
            >
              <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />{" "}
              {t("model.refreshBtn")}
            </Button>
            <Button
              variant="primary"
              size="sm"
              onClick={() => {
                setEditingProfile(null);
                setEditorOpen(true);
              }}
            >
              <Plus size={14} /> {t("model.addBtn")}
            </Button>
          </div>
        </div>

        {loading && profiles.length === 0 ? (
          <p className="cmh-muted">{t("model.loading")}</p>
        ) : profiles.length === 0 ? (
          <EmptyState
            icon={<Cpu size={24} />}
            title={t("model.emptyTitle")}
            description={t("model.emptyDesc")}
            actions={
              <Button
                variant="primary"
                onClick={() => {
                  setEditingProfile(null);
                  setEditorOpen(true);
                }}
              >
                <Plus size={15} /> {t("model.addFirst")}
              </Button>
            }
          />
        ) : (
          <div className="cmh-model-list">
            {profiles.map((prof) => {
              const hasPendingProbe = pendingProbeProfileId === prof.profile_id;
              return (
                <article
                  key={prof.profile_id}
                  className={`cmh-model-card${prof.is_active ? " is-active" : ""}`}
                >
                  <div className="cmh-model-card__main">
                    <div className="cmh-model-card__title-row">
                      <h3>{prof.name}</h3>
                      {prof.is_active ? (
                        <Badge tone="emerald" dot>
                          {t("model.activeBadge")}
                        </Badge>
                      ) : (
                        <Badge tone="neutral">{t("model.standbyBadge")}</Badge>
                      )}
                      <Badge tone="indigo">
                        {PROVIDER_KEYS[prof.provider_kind]
                          ? t(PROVIDER_KEYS[prof.provider_kind])
                          : prof.provider_kind}
                      </Badge>
                      <Badge tone={prof.has_api_key ? "blue" : "amber"}>
                        {prof.has_api_key ? t("model.keySaved") : t("model.noKey")}
                      </Badge>
                    </div>
                    <div className="cmh-model-card__meta cmh-mono">
                      <span>{t("model.metaModel", { model: prof.model })}</span>
                      <span>
                        {t("model.metaEndpoint", {
                          url: prof.base_url || t("model.defaultEndpoint"),
                        })}
                      </span>
                      <span>r{prof.revision}</span>
                    </div>
                  </div>

                  <div className="cmh-inline-actions">
                    <Button
                      variant="secondary"
                      size="sm"
                      loading={probingId === prof.profile_id}
                      onClick={() => void handleProbe(prof)}
                    >
                      <Play size={13} />
                      {hasPendingProbe ? t("model.checkBtn") : t("model.testBtn")}
                    </Button>
                    {!prof.is_active ? (
                      <Button
                        variant="primary"
                        size="sm"
                        loading={activatingId === prof.profile_id}
                        onClick={() => void handleActivate(prof)}
                      >
                        {t("model.activateBtn")}
                      </Button>
                    ) : null}
                    <Button
                      variant="ghost"
                      size="sm"
                      onClick={() => {
                        setEditingProfile(prof);
                        setEditorOpen(true);
                      }}
                    >
                      <Edit3 size={14} /> {t("model.editBtn")}
                    </Button>
                    {!prof.is_active ? (
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={() => setDeletingTarget(prof)}
                      >
                        <Trash2 size={14} /> {t("model.deleteBtn")}
                      </Button>
                    ) : null}
                  </div>
                </article>
              );
            })}
          </div>
        )}
      </section>

      <ModelProfileEditorModal
        open={editorOpen}
        existing={editingProfile}
        onClose={() => setEditorOpen(false)}
        onSaved={async (saved) => {
          setEditorOpen(false);
          setNotice(t("model.savedNotice", { name: saved.name }));
          await loadAll();
        }}
      />

      <Modal
        open={Boolean(deletingTarget)}
        title={t("model.delTitle")}
        subtitle={t("model.delSub")}
        busy={deleting}
        onClose={() => setDeletingTarget(null)}
        footer={
          <div className="cmh-inline-actions">
            <Button
              variant="ghost"
              disabled={deleting}
              onClick={() => setDeletingTarget(null)}
            >
              {t("model.delCancel")}
            </Button>
            <Button
              variant="danger"
              loading={deleting}
              onClick={() => void confirmDelete()}
            >
              {t("model.delConfirm")}
            </Button>
          </div>
        }
      >
        <p className="cmh-prose-sm">
          {t("model.delBody", {
            name: deletingTarget?.name ?? "",
            model: deletingTarget?.model ?? "",
          })}
        </p>
      </Modal>
    </div>
  );
}

function ModelProfileEditorModal({
  open,
  existing,
  onClose,
  onSaved,
}: {
  open: boolean;
  existing: ModelProfile | null;
  onClose(): void;
  onSaved(profile: ModelProfile): Promise<void>;
}) {
  const { t } = useI18n();
  const [name, setName] = useState("");
  const [providerKind, setProviderKind] =
    useState<ProviderKind>("openai_compatible");
  const [baseUrl, setBaseUrl] = useState("https://api.deepseek.com/v1");
  const [model, setModel] = useState("");
  const [apiKey, setApiKey] = useState("");
  const [timeoutSeconds, setTimeoutSeconds] = useState("60");
  const [maxConcurrency, setMaxConcurrency] = useState("2");
  const [disableThinking, setDisableThinking] = useState(false);

  const [catalogModels, setCatalogModels] = useState<
    { id: string; display_name: string }[]
  >([]);
  const [catalogBusy, setCatalogBusy] = useState(false);
  const [catalogMsg, setCatalogMsg] = useState("");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    if (!open) return;
    setError("");
    setCatalogModels([]);
    setCatalogMsg("");
    setApiKey("");
    if (existing) {
      setName(existing.name);
      setProviderKind(existing.provider_kind);
      setBaseUrl(existing.base_url ?? "");
      setModel(existing.model);
      setTimeoutSeconds(String(existing.timeout_seconds ?? 60));
      setMaxConcurrency(String(existing.max_concurrency ?? 2));
      setDisableThinking(Boolean(existing.disable_thinking));
    } else {
      setName(t("model.defaultName", { label: "DeepSeek" }));
      setProviderKind("openai_compatible");
      setBaseUrl("https://api.deepseek.com/v1");
      setModel("deepseek-chat");
      setTimeoutSeconds("60");
      setMaxConcurrency("2");
      setDisableThinking(false);
    }
  }, [open, existing, t]);

  async function fetchCandidates() {
    if (!baseUrl.trim() || catalogBusy) return;
    setCatalogBusy(true);
    setCatalogMsg("");
    setError("");
    try {
      const res = await getModelCatalog({
        provider_kind: providerKind,
        base_url: baseUrl.trim(),
        ...(apiKey.trim()
          ? { api_key: apiKey.trim() }
          : existing
            ? {
                profile_id: existing.profile_id,
                expected_profile_revision: existing.revision,
              }
            : {}),
      });
      if (res.code === "ok") {
        setCatalogModels(res.models);
        if (res.models.length > 0 && !model.trim()) {
          setModel(res.models[0].id);
        }
        setCatalogMsg(t("model.catalogOk", { count: res.models.length }));
      } else {
        setCatalogMsg(t("model.catalogCode", { code: res.code }));
      }
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.catalogErr"),
      );
    } finally {
      setCatalogBusy(false);
    }
  }

  async function handleSubmit(event: FormEvent) {
    event.preventDefault();
    if (saving) return;
    const timeout = Number(timeoutSeconds);
    const concurrency = Number(maxConcurrency);
    if (
      !Number.isInteger(timeout) ||
      timeout < 1 ||
      timeout > 600 ||
      !Number.isInteger(concurrency) ||
      concurrency < 1 ||
      concurrency > 32
    ) {
      setError(t("model.validationErr"));
      return;
    }

    setSaving(true);
    setError("");
    try {
      const saved = existing
        ? await updateModelProfile(existing.profile_id, {
            expected_revision: existing.revision,
            name: name.trim(),
            base_url: baseUrl.trim() || null,
            model: model.trim(),
            timeout_seconds: timeout,
            max_concurrency: concurrency,
            disable_thinking: disableThinking,
            ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
          })
        : await createModelProfile({
            name: name.trim(),
            provider_kind: providerKind,
            base_url: baseUrl.trim() || null,
            model: model.trim(),
            timeout_seconds: timeout,
            max_concurrency: concurrency,
            disable_thinking: disableThinking,
            ...(apiKey.trim() ? { api_key: apiKey.trim() } : {}),
          });
      await onSaved(saved);
    } catch (reason) {
      setError(
        reason instanceof ModelApiError
          ? reason.message
          : t("model.saveErr"),
      );
    } finally {
      setSaving(false);
    }
  }

  return (
    <Modal
      open={open}
      width="lg"
      busy={saving}
      title={
        existing
          ? t("model.editorTitleEdit", { name: existing.name })
          : t("model.editorTitleNew")
      }
      subtitle={t("model.editorSub")}
      onClose={onClose}
    >
      <form className="cmh-stack" onSubmit={(e) => void handleSubmit(e)}>
        {!existing ? (
          <div className="cmh-field">
            <span className="cmh-field__label">{t("model.presetsLabel")}</span>
            <div className="cmh-agent-pills">
              {PRESETS.map((preset) => (
                <button
                  key={preset.label}
                  type="button"
                  className="cmh-agent-pill"
                  onClick={() => {
                    setName(t("model.defaultName", { label: preset.label }));
                    setProviderKind(preset.provider);
                    setBaseUrl(preset.baseUrl);
                    setModel(preset.placeholderModel);
                  }}
                >
                  {preset.label}
                </button>
              ))}
            </div>
          </div>
        ) : null}

        <div className="cmh-two-col">
          <div className="cmh-field">
            <label htmlFor="cmh-mp-name">{t("model.nameLabel")}</label>
            <input
              id="cmh-mp-name"
              className="cmh-input"
              required
              value={name}
              disabled={saving}
              onChange={(e) => setName(e.target.value)}
            />
          </div>

          <div className="cmh-field">
            <label htmlFor="cmh-mp-provider">{t("model.providerLabel")}</label>
            <Select
              id="cmh-mp-provider"
              listboxLabel={t("model.providerLabel")}
              value={providerKind}
              disabled={saving || Boolean(existing)}
              options={[
                { value: "openai_compatible", label: t("model.optOpenai") },
                { value: "anthropic", label: t("model.optAnthropic") },
                { value: "ollama", label: t("model.optOllama") },
              ]}
              onChange={(next) => setProviderKind(next as ProviderKind)}
            />
          </div>
        </div>

        <div className="cmh-field">
          <label htmlFor="cmh-mp-url">{t("model.urlLabel")}</label>
          <input
            id="cmh-mp-url"
            className="cmh-input cmh-mono"
            placeholder="https://api.deepseek.com/v1"
            value={baseUrl}
            disabled={saving}
            onChange={(e) => setBaseUrl(e.target.value)}
          />
        </div>

        <div className="cmh-field">
          <label htmlFor="cmh-mp-key">
            {t("model.keyLabel")} {existing?.has_api_key ? t("model.keyKeepHint") : ""}
          </label>
          <input
            id="cmh-mp-key"
            type="password"
            autoComplete="off"
            className="cmh-input cmh-mono"
            placeholder={existing?.has_api_key ? "••••••••••••••••" : "sk-..."}
            value={apiKey}
            disabled={saving}
            onChange={(e) => setApiKey(e.target.value)}
          />
        </div>

        <div className="cmh-field">
          <div className="cmh-field__row">
            <label htmlFor="cmh-mp-model">{t("model.modelLabel")}</label>
            <Button
              variant="ghost"
              size="sm"
              loading={catalogBusy}
              disabled={saving || !baseUrl.trim()}
              onClick={() => void fetchCandidates()}
            >
              <ListFilter size={13} /> {t("model.fetchModels")}
            </Button>
          </div>
          {catalogModels.length > 0 ? (
            <Select
              ariaLabel={t("model.selectCandidateAria")}
              listboxLabel={t("model.selectCandidateList")}
              className="cmh-mb-2"
              placeholder={t("model.selectCandidatePlaceholder")}
              disabled={saving}
              value={catalogModels.some((m) => m.id === model) ? model : ""}
              options={catalogModels.map((m) => ({
                value: m.id,
                label: `${m.display_name} (${m.id})`,
              }))}
              onChange={(next) => {
                if (next) setModel(next);
              }}
            />
          ) : null}
          <input
            id="cmh-mp-model"
            className="cmh-input cmh-mono"
            required
            placeholder={t("model.modelPlaceholder")}
            value={model}
            disabled={saving}
            onChange={(e) => setModel(e.target.value)}
          />
          {catalogMsg ? <small className="cmh-muted">{catalogMsg}</small> : null}
        </div>

        <details className="cmh-CleanDetails">
          <summary>{t("model.advSummary")}</summary>
          <div className="cmh-two-col cmh-mt-3">
            <div className="cmh-field">
              <label htmlFor="cmh-mp-timeout">{t("model.timeoutLabel")}</label>
              <input
                id="cmh-mp-timeout"
                type="number"
                min={1}
                max={600}
                className="cmh-input cmh-mono"
                value={timeoutSeconds}
                onChange={(e) => setTimeoutSeconds(e.target.value)}
              />
            </div>
            <div className="cmh-field">
              <label htmlFor="cmh-mp-conc">{t("model.concurrencyLabel")}</label>
              <input
                id="cmh-mp-conc"
                type="number"
                min={1}
                max={32}
                className="cmh-input cmh-mono"
                value={maxConcurrency}
                onChange={(e) => setMaxConcurrency(e.target.value)}
              />
            </div>
          </div>
          <label className="cmh-checkbox cmh-mt-3">
            <input
              type="checkbox"
              checked={disableThinking}
              onChange={(e) => setDisableThinking(e.target.checked)}
            />
            <span>{t("model.disableThinking")}</span>
          </label>
        </details>

        {error ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {error}
          </p>
        ) : null}

        <div className="cmh-modal__inline-footer">
          <Button variant="ghost" onClick={onClose} disabled={saving}>
            {t("model.delCancel")}
          </Button>
          <Button
            type="submit"
            variant="primary"
            loading={saving}
            disabled={!name.trim() || !model.trim()}
          >
            {existing ? t("model.saveUpdate") : t("model.createProfile")}
          </Button>
        </div>
      </form>
    </Modal>
  );
}
