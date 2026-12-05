import { useState, type FormEvent } from "react";
import {
  automaticAgentNames,
  pairingMessage,
  registerAutomaticRepository,
  type AutomaticDevice,
} from "../api/hub-pairing";
import { Badge, Button, formatFullTimestamp } from "./ui";

const recallText: Record<string, string> = {
  retrieved: "已返回上下文",
  partial: "已返回部分上下文",
  empty: "没有相关记忆",
  denied: "召回权限不足",
  unavailable: "召回暂不可用",
};

export function AutomaticMemoryPanel({
  devices,
  scope,
}: {
  devices: AutomaticDevice[];
  scope: string | null;
}) {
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
      {scope ? <RepositoryMapping key={scope} scope={scope} /> : null}
    </>
  );
}

function RepositoryMapping({ scope }: { scope: string }) {
  const [key, setKey] = useState("");
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  async function register(event: FormEvent) {
    event.preventDefault();
    if (busy) return;
    setBusy(true);
    setError("");
    setMessage("");
    try {
      await registerAutomaticRepository(scope, key);
      setKey("");
      setMessage("已登记。拥有当前项目授权的设备会自动识别该仓库及其工作树。");
    } catch (reason) {
      setError(pairingMessage(reason));
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="cmh-advanced-box">
      <summary>让仓库自动归属当前项目</summary>
      <form className="cmh-advanced-box__body cmh-stack" onSubmit={(event) => void register(event)}>
        <p className="cmh-muted">
          在仓库内运行 <code>cloud-memory-setup repository-key</code>，粘贴输出的仓库指纹。
        </p>
        <label className="cmh-field">
          <span className="cmh-field__label">Git 仓库指纹</span>
          <input className="cmh-input" value={key} onChange={(event) => setKey(event.target.value)}
            spellCheck={false} autoComplete="off" maxLength={64} />
        </label>
        <div>
          <Button type="submit" variant="secondary" loading={busy} disabled={!/^[a-fA-F0-9]{64}$/.test(key)}>
            登记仓库
          </Button>
        </div>
        {message ? <p role="status">{message}</p> : null}
        {error ? <p role="alert">{error}</p> : null}
      </form>
    </details>
  );
}
