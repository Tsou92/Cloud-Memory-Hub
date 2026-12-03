import { useEffect, useRef, useState } from "react";
import { hubErrorMessage, readHub } from "../api/hub-api";
import type { PairDevice, PairSource } from "../api/hub-pairing";
import { isHandoffTestReceipt } from "../api/history-display";
import { Badge, Button, CopyBlock } from "./ui";

type UploadState = "waiting" | "checking" | "received" | "confirmed";

export function FirstConversationCheck({
  instance,
  scope,
  devices,
  sources,
}: {
  instance: string;
  scope: string;
  devices: PairDevice[];
  sources: PairSource[];
}) {
  const [sourceId, setSourceId] = useState("");
  const [test, setTest] = useState<{ sourceId: string; code: string } | null>(null);
  const [upload, setUpload] = useState<UploadState>("waiting");
  const [error, setError] = useState("");
  const request = useRef<AbortController | null>(null);

  useEffect(() => () => request.current?.abort(), []);

  const writers = new Map(
    devices
      .filter(
        (device) =>
          device.status === "active" &&
          device.grants.some(
            (grant) => grant.scope_id === scope && grant.permissions.includes("events:write"),
          ),
      )
      .map((device) => [device.device_id, device.display_name]),
  );
  const candidates = sources.filter(
    (source) =>
      source.status === "active" &&
      source.scope_id === scope &&
      writers.has(source.device_id),
  );
  const selected =
    candidates.find((source) => source.source_id === sourceId) ?? candidates[0];
  const current = test && selected?.source_id === test.sourceId ? test : null;

  function resetCheck() {
    request.current?.abort();
    setTest(null);
    setUpload("waiting");
    setError("");
  }

  function startCheck() {
    if (!selected) return;
    resetCheck();
    setSourceId(selected.source_id);
    const random = crypto.getRandomValues(new Uint8Array(10));
    const code =
      "CMHTEST" + Array.from(random, (byte) => byte.toString(16).padStart(2, "0")).join("");
    setTest({ sourceId: selected.source_id, code });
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
      setUpload(found ? "received" : "waiting");
      if (!found && (page.next_offset !== null || page.candidate_limit_reached)) {
        setError("本次测试码的匹配记录较多，请生成新测试码后重新验证。");
      }
    } catch (reason) {
      if (controller.signal.aborted) return;
      setError(hubErrorMessage(reason));
      setUpload("waiting");
    }
  }

  return (
    <section className="cmh-callout" aria-label="验证第一次接续">
      <div className="cmh-callout__body cmh-handoff-check__body">
        <strong>验证第一次接续</strong>
        {selected ? (
          <div className="cmh-stack">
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
                    {writers.get(source.device_id)} · {source.display_name}
                  </option>
                ))}
              </select>
            </div>
            <div className="cmh-inline-actions">
              <Button variant="secondary" size="sm" onClick={startCheck}>
                {current ? "生成新测试码" : "生成测试码"}
              </Button>
              {current && (upload === "waiting" || upload === "checking") ? (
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
            {current ? (
              <>
                <CopyBlock
                  label="发送到所选来源的项目会话"
                  code={`这个项目的接续测试码是 ${current.code}。请回复「收到」。`}
                  copyLabel="复制测试句"
                />
                <p className="cmh-muted">测试句会随这轮会话归档到当前项目。</p>
                {error ? <p role="alert">{error}</p> : null}
                <div role="status">
                  {upload === "waiting" || upload === "checking" ? (
                    <Badge tone="neutral">等待本次钩子上传</Badge>
                  ) : upload === "received" ? (
                    <Badge tone="emerald">Hub 已收到本次测试会话</Badge>
                  ) : (
                    <Badge tone="emerald">接续已由你确认（本次检查）</Badge>
                  )}
                </div>
                {upload === "waiting" ? (
                  <p className="cmh-muted">
                    发出测试句后点击「检查本次上传」。若一直等待，请在配对时绑定的项目目录重新打开 Agent。
                    使用 Codex 时，请先按宿主提示审查并信任项目钩子。确认发送电脑能访问 Hub 后，重发测试句再检查。
                  </p>
                ) : null}
                {upload === "received" ? (
                  <>
                    <p>
                      在另一台已接入同一项目的设备上继续一个已打开的会话。
                      请它说出上一端记录的接续测试码，看到正确答案后再确认。
                    </p>
                    <div className="cmh-inline-actions">
                      <Button variant="secondary" size="sm" onClick={() => setUpload("confirmed")}>
                        确认已接续
                      </Button>
                    </div>
                  </>
                ) : null}
              </>
            ) : null}
          </div>
        ) : (
          <p className="cmh-muted">先连接一个对当前项目有上传权限的 Agent 来源。</p>
        )}
      </div>
    </section>
  );
}
