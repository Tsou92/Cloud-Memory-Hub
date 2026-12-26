import { Download, RefreshCw } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import {
  activeUpdatePhases,
  getUpdateStatus,
  requestUpdate,
  UpdateRequestError,
  type UpdateStatus,
} from "../../api/hub-updates";
import { Button, formatFullTimestamp } from "../../components/ui";
import { t as translateGlobal } from "../../i18n";
import { useI18n } from "../../i18n/I18nContext";

const PHASE_KEYS: Record<string, string> = {
  queued: "updates.phase.queued",
  preparing: "updates.phase.preparing",
  switching: "updates.phase.switching",
  checking: "updates.phase.checking",
  restoring: "updates.phase.restoring",
  updated: "updates.phase.updated",
  rolled_back: "updates.phase.rolled_back",
  failed: "updates.phase.failed",
};

const FAILURE_KEYS: Record<string, string> = {
  deployment_unsupported: "updates.err.deployment_unsupported",
  deployment_changed: "updates.err.deployment_changed",
  insufficient_copy_space: "updates.err.insufficient_copy_space",
  release_check_failed: "updates.err.release_check_failed",
  release_verification_failed: "updates.err.release_verification_failed",
  update_target_changed: "updates.err.update_target_changed",
  candidate_protocol_unsupported: "updates.err.candidate_protocol_unsupported",
  candidate_probe_failed: "updates.err.candidate_probe_failed",
  hub_health_failed: "updates.err.hub_health_failed",
  data_volume_busy: "updates.err.data_volume_busy",
};

export function useUpdateStatus(foreground: boolean) {
  const [status, setStatus] = useState<UpdateStatus | null>(null);
  const [refresh, setRefresh] = useState(0);
  const refreshed = useRef(0);
  const [error, setError] = useState("");
  const [signIn, setSignIn] = useState(false);
  const active = activeUpdatePhases.has(status?.job?.phase ?? "");

  useEffect(() => {
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout> | undefined;

    async function poll(forceCheck = false) {
      try {
        const next = await getUpdateStatus(
          AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]),
          forceCheck,
        );
        if (controller.signal.aborted) return;
        setStatus(next);
        setSignIn(false);
        setError("");
      } catch (issue) {
        if (controller.signal.aborted) return;
        const unauthorized = issue instanceof UpdateRequestError && [401, 403].includes(issue.status);
        setSignIn(unauthorized);
        setError(unauthorized ? translateGlobal("updates.relogin") : translateGlobal("updates.readErr"));
      }
      timer = setTimeout(() => void poll(), active ? 4000 : foreground ? 60000 : 1800000);
    }

    const forceCheck = refresh !== refreshed.current;
    refreshed.current = refresh;
    void poll(forceCheck);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [active, foreground, refresh]);

  return { status, setStatus, error, setError, signIn, active, setRefresh };
}

export function UpdatesSettingsTab({ updates }: { updates: ReturnType<typeof useUpdateStatus> }) {
  const { t } = useI18n();
  const { status, setStatus, error, setError, signIn, active, setRefresh } = updates;
  const [submitting, setSubmitting] = useState(false);

  async function update() {
    const target = status?.latest;
    if (!target || active || submitting || signIn) return;
    if (!window.confirm(t("updates.confirm", { target }))) return;
    setSubmitting(true);
    setError("");
    try {
      const job = await requestUpdate(target);
      setStatus((previous) => (previous ? { ...previous, job } : previous));
    } catch (issue) {
      setError(issue instanceof UpdateRequestError && issue.status === 409
        ? t("updates.conflict")
        : t("updates.unknown"));
      setRefresh((value) => value + 1);
    } finally {
      setSubmitting(false);
    }
  }

  const canUpdate = Boolean(status?.update_available && status?.managed && status?.latest && status.check_state === "checked");
  const job = status?.job;

  return (
    <section className="cmh-panel cmh-stack" aria-label={t("updates.title")}>
      <h2>{t("updates.title")}</h2>
      <p>{t("updates.current", { version: status?.current ?? t("updates.loading") })}</p>
      {status?.latest ? <p>{t("updates.latest", { version: status.latest })}</p> : null}
      {status?.checked_at ? (
        <p>{t("updates.checkedAt", { time: formatFullTimestamp(status.checked_at) })}</p>
      ) : null}
      {status && !active && status.check_state === "unavailable" ? <p>{t("updates.unavailable")}</p> : null}
      {status && !active && status.check_state === "checked" && !status.update_available ? <p>{t("updates.upToDate")}</p> : null}
      {status && !active && !status.managed ? (
        <p>
          {t("updates.unmanaged")}
          <a href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/development-runtime.md" target="_blank" rel="noreferrer">
            {t("updates.guide")}
          </a>
        </p>
      ) : null}
      {job ? (
        <div role="status">
          <p>{job.target} · {t(PHASE_KEYS[job.phase] ?? "updates.phase.default")}</p>
          {job.error && FAILURE_KEYS[job.error] ? <p>{t(FAILURE_KEYS[job.error])}</p> : null}
        </div>
      ) : null}
      {error ? <p role="status">{error}{signIn ? <a href="/hub/login">{t("updates.signIn")}</a> : null}</p> : null}
      <div className="cmh-inline-actions">
        {canUpdate || active ? (
          <Button variant="primary" disabled={!canUpdate || active || submitting || signIn} onClick={() => void update()}>
            <Download size={16} />
            {active
              ? t("updates.inProgress")
              : submitting
                ? t("updates.submitting")
                : t("updates.updateTo", { version: status?.latest ?? "" })}
          </Button>
        ) : null}
        <Button onClick={() => setRefresh((value) => value + 1)}>
          <RefreshCw size={16} />
          {t("updates.refresh")}
        </Button>
      </div>
    </section>
  );
}
