import { useEffect, useRef, useState } from "react";
import { agentCheckAccess, agentCheckKey, type AgentCheckResult, type AgentCheckTarget } from "../api/agent-diagnostics";
import { hubErrorMessage, readHub } from "../api/hub-api";
import type { PairDevice, PairSource } from "../api/hub-pairing";
import { isHandoffTestReceipt } from "../api/history-display";
import { Badge, Button, CopyBlock } from "./ui";

type UploadState = "waiting" | "checking" | "missing" | "error" | "received";

const uploadStatus = {
  waiting: { label: "待检查", tone: "neutral" },
  checking: { label: "正在检查", tone: "blue" },
  missing: { label: "未收到", tone: "amber" },
  error: { label: "检查失败", tone: "danger" },
  received: { label: "已收到", tone: "emerald" },
} as const;

export function FirstConversationCheck({
  instance,
  scope,
  devices,
  sources,
  initial,
  onResult,
  onConnect,
}: {
  instance: string;
  scope: string;
  devices: PairDevice[];
  sources: PairSource[];
  initial?: AgentCheckTarget;
  onResult?(source: PairSource, result: AgentCheckResult): void;
  onConnect(): void;
}) {
  const [sourceId, setSourceId] = useState(initial?.side === "send" ? initial.sourceId : "");
  const [receiverId, setReceiverId] = useState("");
  const [confirmedReceiver, setConfirmedReceiver] = useState<string | null>(null);
  const [test, setTest] = useState<{
    sender: string;
    code: string;
  } | null>(null);
  const [upload, setUpload] = useState<UploadState>("waiting");
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);

  const heading = useRef<HTMLHeadingElement>(null);
  useEffect(() => () => request.current?.abort(), []);
  useEffect(() => {
    if (initial) {
      heading.current?.scrollIntoView?.({ block: "start" });
      heading.current?.focus({ preventScroll: true });
    }
  }, [initial]);

  const activeDevices = new Map(
    devices.filter((device) => device.status === "active").map((device) => [device.device_id, device]),
  );
  const activeSources = sources.filter(
    (source) => source.status === "active" && source.scope_id === scope,
  );
  function access(source: PairSource) {
    return agentCheckAccess(source, activeDevices.get(source.device_id), scope);
  }
  function sourceLabel(source: PairSource) {
    const device = activeDevices.get(source.device_id);
    return device ? `${device.display_name} · ${source.display_name}` : source.display_name;
  }
  const preferredReceiver = initial?.side === "receive" ? initial.sourceId : "";
  const candidates = activeSources.filter(
    (source) => source.source_id !== preferredReceiver && access(source).upload,
  );
  const selected = candidates.find((source) => source.source_id === sourceId) ?? candidates[0];
  const selectedDevice = selected ? activeDevices.get(selected.device_id) : undefined;
  const senderKey = selected && selectedDevice ? agentCheckKey(instance, scope, selectedDevice, selected) : null;
  const current = test?.sender === senderKey ? test : null;
  const receivers = activeSources.filter(
    (source) => source.source_id !== selected?.source_id && access(source).receive,
  );
  const receiver = receivers.find((source) => source.source_id === (receiverId || preferredReceiver)) ?? receivers[0];
  const receiverDevice = receiver ? activeDevices.get(receiver.device_id) : undefined;
  const receiverKey = receiver && receiverDevice ? agentCheckKey(instance, scope, receiverDevice, receiver) : null;
  const received = Boolean(current && upload === "received");
  const confirmed = received && receiverKey !== null && confirmedReceiver === receiverKey;
  const receipt = current ? uploadStatus[upload] : { label: "未开始", tone: "neutral" } as const;

  function resetCheck() {
    request.current?.abort();
    setTest(null);
    setUpload("waiting");
    setError("");
    setReceiverId("");
    setConfirmedReceiver(null);
  }

  function startCheck() {
    if (!selected || !senderKey) return;
    resetCheck();
    setSourceId(selected.source_id);
    const random = crypto.getRandomValues(new Uint8Array(10));
    const code =
      "CMHTEST" + Array.from(random, (byte) => byte.toString(16).padStart(2, "0")).join("");
    setTest({ sender: senderKey, code });
  }

  async function checkUpload() {
    if (!selected || !current) return;
    request.current?.abort();
    const controller = new AbortController();
    request.current = controller;
    setError("");
    setUpload("checking");
    try {
      const page = await readHub(
        instance,
        scope,
        "history-search",
        { query: current.code, limit: 10, offset: 0 },
        controller.signal,
      );
      if (controller.signal.aborted) return;
      const found = page.items.some((item) =>
        isHandoffTestReceipt(item, {
          instance,
          scope,
          device: selected.device_id,
          source: selected.source_id,
          code: current.code,
        }),
      );
      setUpload(found ? "received" : "missing");
      onResult?.(selected, { upload: found ? "verified" : "missing" });
      if (!found && (page.next_offset !== null || page.candidate_limit_reached)) {
        setError("本次测试码的匹配记录较多，请生成新测试码后重新验证。");
      }
    } catch (reason) {
      if (controller.signal.aborted) return;
      setError(hubErrorMessage(reason));
      setUpload("error");
      onResult?.(selected, { upload: "error" });
    }
  }

  return (
    <section className="cmh-panel cmh-handoff-check" aria-labelledby="cmh-handoff-check-title">
      <h2 id="cmh-handoff-check-title" ref={heading} tabIndex={-1}>接入诊断</h2>
      <ol className="cmh-handoff-check__steps" role="list">
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>配对授权</h3>
            <Badge tone={selected ? "emerald" : "amber"}>{selected ? "可以上传" : "缺少发送来源"}</Badge>
          </div>
          {selected ? (
            <div className="cmh-field">
              <label htmlFor="cmh-handoff-test-source">发送来源</label>
              <select
                id="cmh-handoff-test-source"
                className="cmh-input"
                value={selected.source_id}
                onChange={(event) => {
                  setSourceId(event.target.value);
                  resetCheck();
                }}
              >
                {candidates.map((source) => (
                  <option key={source.source_id} value={source.source_id}>
                    {sourceLabel(source)}
                  </option>
                ))}
              </select>
            </div>
          ) : (
            <>
              <p>先在当前项目配对有上传权限的 Agent。已配对时，可在「连接记录」核对来源和项目授权。</p>
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={onConnect}>开始配对</Button>
              </div>
            </>
          )}
        </li>
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>上传回执</h3>
            <span role="status"><Badge tone={receipt.tone}>{receipt.label}</Badge></span>
          </div>
          {selected ? (
            <>
              {current && !received ? (
                <CopyBlock
                  label="发送到所选来源的项目会话"
                  code={`这个项目的接续测试码是 ${current.code}。请回复「收到」。`}
                  copyLabel="复制测试句"
                />
              ) : null}
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={startCheck}>
                  {current ? "生成新测试码" : "生成测试码"}
                </Button>
                {current && !received ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={upload === "checking"}
                    onClick={() => void checkUpload()}
                  >
                    {upload === "checking" ? "正在检查上传" : "检查本次上传"}
                  </Button>
                ) : null}
              </div>
              {received && current ? (
                <p>
                  已匹配发送来源和本次测试码。 <code className="cmh-mono">{current.code}</code>
                </p>
              ) : null}
              {current && upload === "waiting" ? <p>发送测试句，等待 Agent 回复，再点击「检查本次上传」。测试句会随这轮会话归档。</p> : null}
              {current && upload === "missing" ? (
                <p>
                  在配对时绑定的项目目录重新打开 Agent，确认已开启自动采集，再发送测试句。使用 Codex 时，请先按宿主提示审查并信任项目钩子。
                </p>
              ) : null}
              {current && error ? (
                <p role="alert">{error}{upload === "error" ? " 请重试「检查本次上传」。" : ""}</p>
              ) : null}
            </>
          ) : <p>配对后可发送测试句，检查这次会话是否已到达 Hub。</p>}
        </li>
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>另一端读回</h3>
            <span role="status">
              <Badge tone={confirmed ? "emerald" : received && !receiver ? "amber" : "neutral"}>
                {confirmed ? "已确认" : !received ? "待上传" : receiver ? "待确认" : "缺少接收来源"}
              </Badge>
            </span>
          </div>
          {!received ? <p>收到上传回执后，在另一端的已有会话验证接续。</p> : null}
          {received && !receiver ? (
            <>
              <p>为当前项目接入另一个能读取历史和记忆的 Agent，启用自动召回后再验证读回。</p>
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={onConnect}>接入另一端</Button>
              </div>
            </>
          ) : null}
          {received && receiver && receiverKey ? (
            <>
              <div className="cmh-field">
                <label htmlFor="cmh-handoff-test-receiver">接收来源</label>
                <select
                  id="cmh-handoff-test-receiver"
                  className="cmh-input"
                  value={receiver.source_id}
                  onChange={(event) => {
                    setReceiverId(event.target.value);
                    setConfirmedReceiver(null);
                  }}
                >
                  {receivers.map((source) => (
                    <option key={source.source_id} value={source.source_id}>{sourceLabel(source)}</option>
                  ))}
                </select>
              </div>
              {confirmed ? <p>接续已由你确认（本次检查）。</p> : (
                <>
                  <CopyBlock
                    label="发送到接收端已打开的会话"
                    code="请说出同一项目最近归档的接续测试码。"
                    copyLabel="复制读回问题"
                  />
                  <p>答对测试码后再确认。若读不到，先核对两端是否在同一项目，接收端是否已加载自动召回。</p>
                  <div className="cmh-inline-actions">
                    <Button variant="secondary" size="sm" onClick={() => {
                      setConfirmedReceiver(receiverKey);
                      onResult?.(receiver, { readback: true });
                    }}>确认已接续</Button>
                  </div>
                </>
              )}
            </>
          ) : null}
        </li>
      </ol>
    </section>
  );
}
