import type { AgentCheckEvidence, AgentCheckTarget, agentCheckAccess } from "../api/agent-diagnostics";
import { useI18n } from "../i18n/I18nContext";
import { Badge, Button } from "./ui";

const captureMeta = {
  verified: ["emerald", "diag.verified"],
  missing: ["amber", "diag.missing"],
  error: ["danger", "diag.error"],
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
  const { t } = useI18n();
  const upload = access.upload && evidence.upload ? captureMeta[evidence.upload] : null;
  const verifiedReadback = access.receive && evidence.readback;
  if (!access.upload && !access.receive) {
    return <p className="cmh-source-check__hint">{t("diag.noAccess")}</p>;
  }
  const side = access.receive && (!access.upload || (evidence.upload === "verified" && !verifiedReadback))
    ? "receive" : "send";
  const action = side === "receive" && !verifiedReadback
    ? t("diag.verifyReadback") : upload || verifiedReadback ? t("diag.reverify") : t("diag.verify");
  return (
    <div className="cmh-source-check">
      <div className="cmh-source-check__actions">
        {upload ? <Badge tone={upload[0]}>{t(upload[1])}</Badge> : null}
        {verifiedReadback ? <Badge tone="emerald">{t("diag.readbackConfirmed")}</Badge> : null}
        {!upload && access.upload && verifiedReadback ? <Badge tone="neutral">{t("diag.capturePending")}</Badge> : null}
        {upload && access.receive && !verifiedReadback ? <Badge tone="neutral">{t("diag.readbackPending")}</Badge> : null}
        {!upload && !verifiedReadback ? <Badge tone="neutral">{t("diag.autoPending")}</Badge> : null}
        <Button
          variant="ghost"
          size="sm"
          onClick={() => onCheck({ sourceId, side })}
        >
          {action}
        </Button>
      </div>
      {access.upload && evidence.upload === "missing" ? (
        <p className="cmh-source-check__hint">{t("diag.missingHint")}</p>
      ) : null}
      {access.upload && evidence.upload === "error" ? (
        <p className="cmh-source-check__hint">{t("diag.errorHint")}</p>
      ) : null}
    </div>
  );
}
