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

const recallText: Record<string, string> = {
  retrieved: "已返回上下文",
  partial: "已返回部分上下文",
  empty: "没有相关记忆",
  denied: "召回权限不足",
  unavailable: "召回暂不可用",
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
  const automatic = new Set(devices.map((device) => device.device_id));
  const paired = inventory.filter((device) =>
    device.status === "active" && automatic.has(device.device_id),
  );
  return (
    <>
      {devices.length ? (
        <section className="cmh-panel" aria-label="自动记忆状态">
          <div className="cmh-panel__header">
            <div>
              <h2>自动记忆</h2>
              <p>按设备查看客户端最近回报和 Hub 已确认的上传回执。</p>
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
                              {!agent.installed ? "已停用" : agent.last_hook_at ? "钩子已运行" : "等待新会话"}
                            </Badge>
                          </div>
                          <span className="cmh-muted">
                            上报待传 {agent.queued} 条 ·{" "}
                            {agent.last_recall && Object.hasOwn(recallText, agent.last_recall)
                              ? recallText[agent.last_recall]
                              : "尚未召回"}{" "}·{" "}
                            {agent.last_receipt_at
                              ? `回执已确认 ${formatFullTimestamp(agent.last_receipt_at)}`
                              : "尚无上传回执"}
                          </span>
                        </div>
                      </li>
                    ))}
                  </ul>
                ) : <p className="cmh-muted">已配对，等待 Agent 回报。完成宿主信任后打开新会话。</p>}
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
      setMessage("已登记。拥有当前项目授权的设备会自动识别该仓库及其工作树。");
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <details className="cmh-advanced-box" open={Boolean(prefilled) || undefined}>
        <summary>让仓库自动归属当前项目</summary>
        <form className="cmh-advanced-box__body cmh-stack" onSubmit={(event) => void register(event)}>
          <p className="cmh-muted">
            在仓库内运行 <code>cloud-memory-setup repository-key</code>，直接打开输出的一键登记链接或粘贴仓库指纹。
          </p>
          {registeredKeys.length ? (
            <div className="cmh-stack">
              <span className="cmh-field__label">当前项目已登记仓库（{registeredKeys.length}）</span>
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
            <span className="cmh-field__label">Git 仓库指纹</span>
            <input className="cmh-input" value={key} onChange={(event) => setKey(event.target.value)}
              spellCheck={false} autoComplete="off" maxLength={64} />
          </label>
          <div>
            <Button type="submit" variant="secondary" loading={busy} disabled={!REPOSITORY_KEY_PATTERN.test(key.trim())}>
              登记仓库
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
  const [target, setTarget] = useState<PairDevice | null>(null);
  const [busy, setBusy] = useState(false);
  const [notice, setNotice] = useState("");
  const [error, setError] = useState("");

  async function confirmGrant() {
    if (!target || busy) return;
    setBusy(true);
    try {
      await grantProject(target, project.scope_id);
      setNotice(`已为「${target.display_name}」补授权。无需重新配对，请在联网后从仓库内发起新一轮对话。`);
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setTarget(null);
      await onChanged();
      setBusy(false);
    }
  }

  return (
    <section className="cmh-panel cmh-stack" aria-label="项目设备授权">
      <div>
        <h2>项目设备授权</h2>
        <p className="cmh-muted">登记仓库不会给已配对的电脑自动授权。请逐台确认哪些电脑可访问「{project.display_name}」。</p>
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
                  {allowed ? "项目已授权" : partial ? "项目权限不完整" : "项目未授权"}
                </Badge>
              </div>
              {full ? <span className="cmh-muted">此设备的项目授权数量已达上限。</span> : !allowed ? (
                <Button size="sm" disabled={busy} aria-label={`为${device.display_name}补授权`}
                  onClick={() => {
                    setError("");
                    setNotice("");
                    setTarget(device);
                  }}>
                  补授权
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
        title="确认项目授权"
        onClose={() => setTarget(null)}
        busy={busy}
        footer={<>
          <Button disabled={busy} onClick={() => setTarget(null)}>取消</Button>
          <Button variant="primary" loading={busy} onClick={() => void confirmGrant()}>确认补授权</Button>
        </>}
      >
        <p>允许「{target?.display_name}」向「{project.display_name}」写入事件，并读取项目记忆和历史原文。权限覆盖该项目的全部仓库。</p>
        <p className="cmh-muted">保留其他授权，不迁移旧记录或待传内容，不恢复已断开的来源。</p>
        <code>{target?.device_id}</code>
      </Modal>
    </section>
  );
}
