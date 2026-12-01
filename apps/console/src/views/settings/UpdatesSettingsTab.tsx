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

const phaseText: Record<string, string> = {
  queued: "更新已排队",
  preparing: "正在下载并校验镜像。当前版本继续服务。",
  switching: "正在保护原数据并切换版本。预计用时取决于数据量。",
  checking: "正在验证新版本能否正常启动。",
  restoring: "正在恢复原版本和原数据。",
  updated: "新版本已通过健康检查，更新完成。",
  rolled_back: "更新未通过，原版本已恢复并通过健康检查。",
  failed: "更新准备失败，当前版本继续服务。",
};

const failureText: Record<string, string> = {
  deployment_unsupported: "此实例使用自定义配置，请按升级指南操作。",
  deployment_changed: "安装配置在准备期间发生变化，请核对后重试。",
  insufficient_copy_space: "磁盘空间不足以准备新版本或创建数据副本。",
  release_check_failed: "暂时无法访问 GitHub 发行信息。",
  release_verification_failed: "发行镜像下载或校验失败，请检查网络后重试。",
  update_target_changed: "可用版本已变化，请刷新版本信息。",
  candidate_protocol_unsupported: "该发行版需要按升级指南操作。",
  candidate_probe_failed: "候选版本未通过隔离启动检查。",
  hub_health_failed: "候选版本未通过健康检查。",
  data_volume_busy: "有其他容器正在使用数据卷。",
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
        setError(unauthorized ? "请重新登录查看更新结果。" : "暂时无法读取状态，正在重试。");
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
  const { status, setStatus, error, setError, signIn, active, setRefresh } = updates;
  const [submitting, setSubmitting] = useState(false);

  async function update() {
    const target = status?.latest;
    if (!target || active || submitting || signIn) return;
    if (!window.confirm(`更新到 ${target}？下载期间可以继续使用，切换时会暂停服务。`)) return;
    setSubmitting(true);
    setError("");
    try {
      const job = await requestUpdate(target);
      setStatus((previous) => (previous ? { ...previous, job } : previous));
    } catch (issue) {
      setError(issue instanceof UpdateRequestError && issue.status === 409
        ? "更新状态已变化，正在重新读取。"
        : "暂时无法确认请求结果，正在读取实际状态。");
      setRefresh((value) => value + 1);
    } finally {
      setSubmitting(false);
    }
  }

  const canUpdate = Boolean(status?.update_available && status?.managed && status?.latest && status.check_state === "checked");
  const job = status?.job;

  return (
    <section className="cmh-panel cmh-stack" aria-label="版本更新">
      <h2>版本更新</h2>
      <p>当前版本 {status?.current ?? "正在读取"}</p>
      {status?.latest ? <p>GitHub 正式版 {status.latest}</p> : null}
      {status?.checked_at ? <p>最近检查 {formatFullTimestamp(status.checked_at)}</p> : null}
      {status && !active && status.check_state === "unavailable" ? <p>暂时无法检查 GitHub，稍后自动重试。</p> : null}
      {status && !active && status.check_state === "checked" && !status.update_available ? <p>已是最新版本。</p> : null}
      {status && !active && !status.managed ? (
        <p>后台更新执行器尚未就绪。<a href="https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/docs/development-runtime.md" target="_blank" rel="noreferrer">查看升级指南</a></p>
      ) : null}
      {job ? (
        <div role="status">
          <p>{job.target} · {phaseText[job.phase] ?? "正在读取状态"}</p>
          {job.error && failureText[job.error] ? <p>{failureText[job.error]}</p> : null}
        </div>
      ) : null}
      {error ? <p role="status">{error}{signIn ? <a href="/hub/login">登录</a> : null}</p> : null}
      <div className="cmh-inline-actions">
        {canUpdate || active ? (
          <Button variant="primary" disabled={!canUpdate || active || submitting || signIn} onClick={() => void update()}>
            <Download size={16} />
            {active ? "更新进行中" : submitting ? "正在提交" : `更新到 ${status?.latest}`}
          </Button>
        ) : null}
        <Button onClick={() => setRefresh((value) => value + 1)}><RefreshCw size={16} />刷新状态</Button>
      </div>
    </section>
  );
}
