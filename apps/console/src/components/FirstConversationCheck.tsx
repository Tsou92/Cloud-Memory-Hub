import { useEffect, useRef, useState } from "react";
import { agentCheckAccess, agentCheckKey, type AgentCheckResult, type AgentCheckTarget } from "../api/agent-diagnostics";
import { hubErrorMessage, readHub } from "../api/hub-api";
import type { PairDevice, PairSource } from "../api/hub-pairing";
import { isHandoffTestReceipt } from "../api/history-display";
import { useI18n } from "../i18n/I18nContext";
import { Badge, Button, CopyBlock, Select } from "./ui";

type UploadState = "waiting" | "checking" | "missing" | "error" | "received";

const uploadStatus = {
  waiting: { labelKey: "diagCheck.statusWaiting", tone: "neutral" },
  checking: { labelKey: "diagCheck.statusChecking", tone: "blue" },
  missing: { labelKey: "diagCheck.statusMissing", tone: "amber" },
  error: { labelKey: "diagCheck.statusError", tone: "danger" },
  received: { labelKey: "diagCheck.statusReceived", tone: "emerald" },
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
  const { t } = useI18n();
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
  const receipt = current
    ? { label: t(uploadStatus[upload].labelKey), tone: uploadStatus[upload].tone }
    : ({ label: t("diagCheck.statusNotStarted"), tone: "neutral" } as const);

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
        setError(t("diagCheck.tooManyMatches"));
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
      <h2 id="cmh-handoff-check-title" ref={heading} tabIndex={-1}>
        {t("diagCheck.title")}
      </h2>
      <ol className="cmh-handoff-check__steps" role="list">
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>{t("diagCheck.step1Title")}</h3>
            <Badge tone={selected ? "emerald" : "amber"}>
              {selected ? t("diagCheck.canUpload") : t("diagCheck.missingSender")}
            </Badge>
          </div>
          {selected ? (
            <div className="cmh-field">
              <label htmlFor="cmh-handoff-test-source">{t("diagCheck.senderLabel")}</label>
              <Select
                id="cmh-handoff-test-source"
                listboxLabel={t("diagCheck.senderLabel")}
                value={selected.source_id}
                options={candidates.map((source) => ({
                  value: source.source_id,
                  label: sourceLabel(source),
                }))}
                onChange={(next) => {
                  setSourceId(next);
                  resetCheck();
                }}
              />
            </div>
          ) : (
            <>
              <p>{t("diagCheck.needSenderDesc")}</p>
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={onConnect}>
                  {t("diagCheck.startPairing")}
                </Button>
              </div>
            </>
          )}
        </li>
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>{t("diagCheck.step2Title")}</h3>
            <span role="status"><Badge tone={receipt.tone}>{receipt.label}</Badge></span>
          </div>
          {selected ? (
            <>
              {current && !received ? (
                <CopyBlock
                  label={t("diagCheck.testPromptLabel")}
                  code={t("diagCheck.testPromptCode", { code: current.code })}
                  copyLabel={t("diagCheck.testPromptCopy")}
                />
              ) : null}
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={startCheck}>
                  {current ? t("diagCheck.genNew") : t("diagCheck.gen")}
                </Button>
                {current && !received ? (
                  <Button
                    variant="secondary"
                    size="sm"
                    disabled={upload === "checking"}
                    onClick={() => void checkUpload()}
                  >
                    {upload === "checking"
                      ? t("diagCheck.checkingUpload")
                      : t("diagCheck.checkUpload")}
                  </Button>
                ) : null}
              </div>
              {received && current ? (
                <p>
                  {t("diagCheck.matchedPrefix")}{" "}
                  <code className="cmh-mono">{current.code}</code>
                </p>
              ) : null}
              {current && upload === "waiting" ? <p>{t("diagCheck.waitingHint")}</p> : null}
              {current && upload === "missing" ? <p>{t("diagCheck.missingHint")}</p> : null}
              {current && error ? (
                <p role="alert">
                  {error}
                  {upload === "error" ? t("diagCheck.retrySuffix") : ""}
                </p>
              ) : null}
            </>
          ) : <p>{t("diagCheck.pairFirst")}</p>}
        </li>
        <li className="cmh-handoff-check__step">
          <div className="cmh-handoff-check__heading">
            <h3>{t("diagCheck.step3Title")}</h3>
            <span role="status">
              <Badge tone={confirmed ? "emerald" : received && !receiver ? "amber" : "neutral"}>
                {confirmed
                  ? t("diagCheck.confirmed")
                  : !received
                    ? t("diagCheck.waitUpload")
                    : receiver
                      ? t("diagCheck.waitConfirm")
                      : t("diagCheck.missingReceiver")}
              </Badge>
            </span>
          </div>
          {!received ? <p>{t("diagCheck.waitUploadDesc")}</p> : null}
          {received && !receiver ? (
            <>
              <p>{t("diagCheck.needReceiverDesc")}</p>
              <div className="cmh-inline-actions">
                <Button variant="secondary" size="sm" onClick={onConnect}>
                  {t("diagCheck.connectOther")}
                </Button>
              </div>
            </>
          ) : null}
          {received && receiver && receiverKey ? (
            <>
              <div className="cmh-field">
                <label htmlFor="cmh-handoff-test-receiver">
                  {t("diagCheck.receiverLabel")}
                </label>
                <Select
                  id="cmh-handoff-test-receiver"
                  listboxLabel={t("diagCheck.receiverLabel")}
                  value={receiver.source_id}
                  options={receivers.map((source) => ({
                    value: source.source_id,
                    label: sourceLabel(source),
                  }))}
                  onChange={(next) => {
                    setReceiverId(next);
                    setConfirmedReceiver(null);
                  }}
                />
              </div>
              {confirmed ? <p>{t("diagCheck.confirmedText")}</p> : (
                <>
                  <CopyBlock
                    label={t("diagCheck.readbackLabel")}
                    code={t("diagCheck.readbackCode")}
                    copyLabel={t("diagCheck.readbackCopy")}
                  />
                  <p>{t("diagCheck.readbackHint")}</p>
                  <div className="cmh-inline-actions">
                    <Button variant="secondary" size="sm" onClick={() => {
                      setConfirmedReceiver(receiverKey);
                      onResult?.(receiver, { readback: true });
                    }}>{t("diagCheck.confirmReadback")}</Button>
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
