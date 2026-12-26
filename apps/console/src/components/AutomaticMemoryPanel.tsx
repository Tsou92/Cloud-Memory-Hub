import { useEffect, useState, type FormEvent } from "react";
import type { HubProject } from "../api/hub-api";
import {
  automaticAgentNames,
  getAutomaticRepositories,
  grantProject,
  hasPermissions,
  type PairDevice,
  pairingMessage,
  registerAutomaticRepository,
  type AutomaticDevice,
} from "../api/hub-pairing";
import { useI18n } from "../i18n/I18nContext";
import { Badge, Button, formatFullTimestamp, Modal } from "./ui";

const REPOSITORY_KEY_PATTERN = /^[a-fA-F0-9]{64}$/;

function initialRepositoryKeyFromLocation(): string {
  if (typeof window === "undefined") return "";
  const candidate = new URLSearchParams(window.location.search).get("repository_key")?.trim() ?? "";
  return REPOSITORY_KEY_PATTERN.test(candidate) ? candidate.toLowerCase() : "";
}

function clearRepositoryKeyFromLocation() {
  if (typeof window === "undefined") return;
  const params = new URLSearchParams(window.location.search);
  if (!params.has("repository_key")) return;
  params.delete("repository_key");
  const query = params.toString();
  const next = `${window.location.pathname}${query ? `?${query}` : ""}${window.location.hash}`;
  window.history.replaceState(null, "", next);
}

const RECALL_KEYS: Record<string, string> = {
  retrieved: "devices.recall.retrieved",
  partial: "devices.recall.partial",
  empty: "devices.recall.empty",
  denied: "devices.recall.denied",
  unavailable: "devices.recall.unavailable",
};

interface ProjectAccessProps {
  project: HubProject;
  paired: PairDevice[];
  onChanged(): Promise<void>;
}

export function AutomaticMemoryPanel({
  devices,
  project,
  inventory,
  onChanged,
}: {
  devices: AutomaticDevice[];
  project: HubProject | null;
  inventory: PairDevice[];
  onChanged(): Promise<void>;
}) {
  const { t } = useI18n();
  const automatic = new Set(devices.map((device) => device.device_id));
  const paired = inventory.filter((device) =>
    device.status === "active" && automatic.has(device.device_id),
  );
  return (
    <>
      {devices.length ? (
        <section className="cmh-panel" aria-label={t("auto.aria")}>
          <div className="cmh-panel__header">
            <div>
              <h2>{t("auto.title")}</h2>
              <p>{t("auto.subtitle")}</p>
            </div>
          </div>
          <div className="cmh-stack">
            {devices.map((device) => (
              <div className="cmh-stack" key={device.device_id}>
                <strong>{device.display_name}</strong>
                {device.agents.length ? (
                  <ul className="cmh-source-rows">
                    {device.agents.map((agent) => (
                      <li className="cmh-source-row" key={agent.adapter}>
                        <div className="cmh-stack">
                          <div className="cmh-source-row__main">
                            <strong>{automaticAgentNames[agent.adapter]}</strong>
                            <Badge tone={agent.installed && agent.last_hook_at ? "emerald" : "neutral"}>
                              {!agent.installed
                                ? t("auto.disabled")
                                : agent.last_hook_at
                                  ? t("auto.hookRan")
                                  : t("auto.waiting")}
                            </Badge>
                          </div>
                          <span className="cmh-muted">
                            {t("auto.statusMeta", {
                              queued: agent.queued,
                              recall:
                                agent.last_recall && Object.hasOwn(RECALL_KEYS, agent.last_recall)
                                  ? t(RECALL_KEYS[agent.last_recall])
                                  : t("auto.noRecall"),
                              receipt: agent.last_receipt_at
                                ? t("auto.receiptAt", {
                                    time: formatFullTimestamp(agent.last_receipt_at),
                                  })
                                : t("auto.noReceipt"),
                            })}
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : <p className="cmh-muted">{t("auto.pairedWait")}</p>}
              </div>
            ))}
          </div>
        </section>
      ) : null}
      {project ? (
        <RepositoryMapping key={project.scope_id} project={project} paired={paired} onChanged={onChanged} />
      ) : null}
    </>
  );
}

function RepositoryMapping({ project, paired, onChanged }: ProjectAccessProps) {
  const { t } = useI18n();
  const scope = project.scope_id;
  const [prefilled] = useState(initialRepositoryKeyFromLocation);
  const [key, setKey] = useState(prefilled);
  const [registeredKeys, setRegisteredKeys] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const controller = new AbortController();
    void getAutomaticRepositories(controller.signal)
      .then((items) => {
        if (!controller.signal.aborted) {
          const keys = items.filter((item) => item.scope_id === scope).map((item) => item.repository_key);
          // Registration can finish before this initial request.
          setRegisteredKeys((previous) => [...new Set([...keys, ...previous])]);
        }
      })
      .catch(() => {
        // Older Hubs without GET /automatic/projects still allow manual registration.
      });
    return () => controller.abort();
  }, [scope]);

  async function register(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    const normalized = key.trim().toLowerCase();
    try {
      await registerAutomaticRepository(scope, normalized);
      setKey("");
      clearRepositoryKeyFromLocation();
      setRegisteredKeys((prev) =>
        prev.includes(normalized) ? prev : [...prev, normalized],
      );
      setMessage(t("auto.repoRegistered"));
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <details className="cmh-advanced-box" open={Boolean(prefilled) || undefined}>
        <summary>{t("auto.repoSummary")}</summary>
        <form className="cmh-advanced-box__body cmh-stack" onSubmit={(event) => void register(event)}>
          <p className="cmh-muted">
            {t("auto.repoDescBefore")} <code>cloud-memory-setup repository-key</code>
            {t("auto.repoDescAfter")}
          </p>
          {registeredKeys.length ? (
            <div className="cmh-stack">
              <span className="cmh-field__label">
                {t("auto.repoListLabel", { count: registeredKeys.length })}
              </span>
              <ul className="cmh-source-rows">
                {registeredKeys.map((item) => (
                  <li className="cmh-source-row" key={item}>
                    <code>{item}</code>
                  </li>
                ))}
              </ul>
            </div>
          ) : null}
          <label className="cmh-field">
            <span className="cmh-field__label">{t("auto.repoInputLabel")}</span>
            <input className="cmh-input" value={key} onChange={(event) => setKey(event.target.value)}
              spellCheck={false} autoComplete="off" maxLength={64} />
          </label>
          <div>
            <Button type="submit" variant="secondary" loading={busy} disabled={!REPOSITORY_KEY_PATTERN.test(key.trim())}>
              {t("auto.repoSubmit")}
            </Button>
          </div>
          {message ? <p role="status">{message}</p> : null}
          {error ? <p role="alert">{error}</p> : null}
        </form>
      </details>
      {registeredKeys.length > 0 && paired.length > 0 ? (
        <ProjectDeviceGrants project={project} paired={paired} onChanged={onChanged} />
      ) : null}
    </>
  );
}

function ProjectDeviceGrants({ project, paired, onChanged }: ProjectAccessProps) {
  const { t } = useI18n();
  const [target, setTarget] = useState<PairDevice | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function confirmGrant() {
    if (!target || busy) return;
    setBusy(true);
    try {
      await grantProject(target, project.scope_id);
      setNotice(t("auto.grantDone", { name: target.display_name }));
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setTarget(null);
      await onChanged();
      setBusy(false);
    }
  }

  return (
    <section className="cmh-panel cmh-stack" aria-label={t("auto.grantsAria")}>
      <div>
        <h2>{t("auto.grantsTitle")}</h2>
        <p className="cmh-muted">{t("auto.grantsDesc", { name: project.display_name })}</p>
      </div>
      <ul className="cmh-source-rows">
        {paired.map((device) => {
          const allowed = hasPermissions(device, project.scope_id);
          const partial = device.grants.some((grant) => grant.scope_id === project.scope_id);
          const full = !partial && device.grants.length >= 256;
          return (
            <li className="cmh-source-row" key={device.device_id}>
              <div className="cmh-source-row__main">
                <strong>{device.display_name}</strong>
                <code>{device.device_id.slice(0, 8)}</code>
                <Badge tone={allowed ? "emerald" : "amber"}>
                  {allowed
                    ? t("auto.grantAllowed")
                    : partial
                      ? t("auto.grantPartial")
                      : t("auto.grantMissing")}
                </Badge>
              </div>
              {full ? <span className="cmh-muted">{t("auto.grantLimit")}</span> : !allowed ? (
                <Button size="sm" disabled={busy} aria-label={t("auto.grantBtnAria", { name: device.display_name })}
                  onClick={() => {
                    setError("");
                    setNotice("");
                    setTarget(device);
                  }}>
                  {t("auto.grantBtn")}
                </Button>
              ) : null}
            </li>
          );
        })}
      </ul>
      {notice ? <p role="status">{notice}</p> : null}
      {error ? <p role="alert" className="cmh-alert cmh-alert--danger">{error}</p> : null}
      <Modal
        open={Boolean(target)}
        title={t("auto.grantModalTitle")}
        onClose={() => setTarget(null)}
        busy={busy}
        footer={<>
          <Button disabled={busy} onClick={() => setTarget(null)}>{t("devices.cancel")}</Button>
          <Button variant="primary" loading={busy} onClick={() => void confirmGrant()}>
            {t("auto.grantModalConfirm")}
          </Button>
        </>}
      >
        <p>
          {t("auto.grantModalBody", {
            device: target?.display_name ?? "",
            project: project.display_name,
          })}
        </p>
        <p className="cmh-muted">{t("auto.grantModalNote")}</p>
        <code>{target?.device_id}</code>
      </Modal>
    </section>
  );
}
