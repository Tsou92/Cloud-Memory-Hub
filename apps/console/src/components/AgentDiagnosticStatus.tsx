import type { AgentCheckEvidence, AgentCheckTarget, agentCheckAccess } from "../api/agent-diagnostics";
import { Badge, Button } from "./ui";

const captureText = {
  verified: ["emerald", "自动采集已验证"],
  missing: ["amber", "未收到自动上传"],
  error: ["danger", "上传检查失败"],
} as const;

export function AgentDiagnosticStatus({
  sourceId,
  access,
  evidence,
  onCheck,
}: {
  sourceId: string;
  access: ReturnType<typeof agentCheckAccess>;
  evidence: AgentCheckEvidence;
  onCheck(target: AgentCheckTarget): void;
}) {
  const upload = access.upload && evidence.upload ? captureText[evidence.upload] : null;
  const verifiedReadback = access.receive && evidence.readback;
  if (!access.upload && !access.receive) {
    return <p className="cmh-source-check__hint">当前项目缺少自动化所需的上传或读取授权。</p>;
  }
  const side = access.receive && (!access.upload || (evidence.upload === "verified" && !verifiedReadback))
    ? "receive" : "send";
  const action = side === "receive" && !verifiedReadback
    ? "验证读回" : upload || verifiedReadback ? "重新验证" : "验证自动化";
  return (
    <div className="cmh-source-check">
      <div className="cmh-source-check__actions">
        {upload ? <Badge tone={upload[0]}>{upload[1]}</Badge> : null}
        {verifiedReadback ? <Badge tone="emerald">会话接续已确认</Badge> : null}
        {!upload && access.upload && verifiedReadback ? <Badge tone="neutral">采集待验证</Badge> : null}
        {upload && access.receive && !verifiedReadback ? <Badge tone="neutral">接续待验证</Badge> : null}
        {!upload && !verifiedReadback ? <Badge tone="neutral">自动化待验证</Badge> : null}
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onCheck({ sourceId, side })}
        >
          {action}
        </Button>
      </div>
      {access.upload && evidence.upload === "missing" ? (
        <p className="cmh-source-check__hint">检查 Agent 的自动记忆插件或钩子，在当前项目完成一轮对话后重测。</p>
      ) : null}
      {access.upload && evidence.upload === "error" ? (
        <p className="cmh-source-check__hint">确认 Hub 已连接，刷新页面后重测。</p>
      ) : null}
    </div>
  );
}
