import { Coins, Cpu, RefreshCw, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getHubUsage,
  type HubUsageBucket,
  type HubUsageReport,
} from "../../api/hub-usage";
import { Badge, Button } from "../../components/ui";
import { useI18n } from "../../i18n/I18nContext";

const CATEGORY_KEYS: Array<"history_import" | "daily_operation" | "unknown"> = [
  "history_import",
  "daily_operation",
  "unknown",
];

const PRICE_SOURCE_KEYS: Record<string, string> = {
  builtin: "usage.priceSrc.builtin",
  configured: "usage.priceSrc.configured",
  builtin_config_invalid: "usage.priceSrc.builtin_config_invalid",
};

function formatBucketCost(
  bucket: HubUsageBucket,
  currency: string,
  noPricedLabel: string,
): string {
  if (bucket.requests === 0) return `${currency} 0.0000`;
  if (bucket.priced_requests === 0) return noPricedLabel;
  return `${currency} ${bucket.estimated_cost.toFixed(4)}`;
}

export function UsageSettingsTab() {
  const { locale, t } = useI18n();
  const numLocale = locale === "en" ? "en-US" : "zh-CN";
  const [report, setReport] = useState<HubUsageReport | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const abortRef = useRef<AbortController | null>(null);

  const refresh = useCallback(async () => {
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;
    setLoading(true);
    setError("");
    try {
      const next = await getHubUsage(ctrl.signal);
      if (!ctrl.signal.aborted) setReport(next);
    } catch (reason) {
      if (!ctrl.signal.aborted) {
        setError(
          reason instanceof Error && reason.message === "unauthorized"
            ? t("usage.unauthErr")
            : t("usage.loadErr"),
        );
      }
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, [t]);

  useEffect(() => {
    void refresh();
    return () => abortRef.current?.abort();
  }, [refresh]);

  const promptPct =
    report && report.total_tokens > 0
      ? Math.round((report.prompt_tokens / report.total_tokens) * 100)
      : 0;
  const currency = report?.cost?.currency ?? "USD";
  const categories = report?.cost?.categories;
  const askMemory = report?.cost?.ask_memory;
  const priceSources = report?.cost?.price_sources;
  const noPriced = t("usage.noPricedModels");

  return (
    <div className="cmh-stack">
      <section className="cmh-panel" aria-label={t("usage.panelAria")}>
        <div className="cmh-panel__header">
          <div>
            <h2>{t("usage.title")}</h2>
            <p>{t("usage.subtitle")}</p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={() => void refresh()}
          >
            <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />
            {t("usage.refresh")}
          </Button>
        </div>

        {error ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {error}
          </p>
        ) : null}

        {loading && !report ? (
          <p role="status" className="cmh-muted">
            {t("usage.loading")}
          </p>
        ) : report ? (
          <div className="cmh-stack">
            <div className="cmh-usage-kpis">
              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>{t("usage.totalRequests")}</span>
                  <Cpu size={16} />
                </div>
                <strong className="cmh-mono">
                  {report.request_count.toLocaleString(numLocale)}
                </strong>
                <div className="cmh-usage-kpi__sub">
                  <Badge tone="emerald">
                    {t("usage.succeeded", {
                      count: report.succeeded.toLocaleString(numLocale),
                    })}
                  </Badge>
                  {report.failed > 0 ? (
                    <Badge tone="danger">
                      {t("usage.failed", {
                        count: report.failed.toLocaleString(numLocale),
                      })}
                    </Badge>
                  ) : null}
                  {report.in_flight > 0 ? (
                    <Badge tone="blue">
                      {t("usage.inFlight", { count: report.in_flight })}
                    </Badge>
                  ) : null}
                </div>
              </div>

              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>{t("usage.totalTokens")}</span>
                  <Zap size={16} />
                </div>
                <strong className="cmh-mono">
                  {report.total_tokens.toLocaleString(numLocale)}
                </strong>
                <span className="cmh-muted cmh-mono">
                  {t("usage.ioTokens", {
                    prompt: report.prompt_tokens.toLocaleString(numLocale),
                    completion: report.completion_tokens.toLocaleString(numLocale),
                  })}
                </span>
              </div>

              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>{t("usage.estimatedCost")}</span>
                  <Coins size={16} />
                </div>
                <strong className="cmh-mono">
                  {!report.cost
                    ? t("usage.pricingDisabled")
                    : report.cost.priced_requests === 0
                      ? noPriced
                      : `${currency} ${report.cost.total.toFixed(4)}`}
                </strong>
                <span className="cmh-muted">
                  {report.cost && report.cost.priced_requests > 0
                    ? t("usage.pricedCalls", {
                        count: report.cost.priced_requests.toLocaleString(numLocale),
                      })
                    : t("usage.noPricedCalls")}
                </span>
              </div>
            </div>

            {report.total_tokens > 0 ? (
              <div className="cmh-panel cmh-panel--inset">
                <div className="cmh-token-bar-head">
                  <span>{t("usage.promptPct", { pct: promptPct })}</span>
                  <span>{t("usage.completionPct", { pct: 100 - promptPct })}</span>
                </div>
                <div className="cmh-composition__bar">
                  <span
                    className="cmh-composition__seg is-indigo"
                    style={{ width: `${promptPct}%` }}
                  />
                  <span
                    className="cmh-composition__seg is-emerald"
                    style={{ width: `${100 - promptPct}%` }}
                  />
                </div>
              </div>
            ) : null}

            {categories ? (
              <section
                className="cmh-panel cmh-panel--inset"
                aria-label={t("usage.catAria")}
              >
                <div className="cmh-usage-subhead">
                  <h3>{t("usage.catTitle")}</h3>
                  <span className="cmh-muted">{t("usage.catNote")}</span>
                </div>
                <div className="cmh-table-wrap">
                  <table className="cmh-table">
                    <thead>
                      <tr>
                        <th>{t("usage.colCategory")}</th>
                        <th>{t("usage.colCalls")}</th>
                        <th>{t("usage.colTokens")}</th>
                        <th>{t("usage.colCost", { currency })}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {CATEGORY_KEYS.map((key) => {
                        const bucket = categories[key];
                        const nonCancelledFailed = Math.max(
                          bucket.failed - bucket.cancelled,
                          0,
                        );
                        return (
                          <tr key={key}>
                            <td>
                              <div className="cmh-usage-cat-label">
                                <strong>{t(`usage.cat.${key}`)}</strong>
                                <span className="cmh-muted">
                                  {t(`usage.cat.${key}Hint`)}
                                </span>
                              </div>
                            </td>
                            <td className="cmh-mono">
                              <div>{bucket.requests.toLocaleString(numLocale)}</div>
                              <div className="cmh-usage-kpi__sub">
                                {bucket.succeeded > 0 ? (
                                  <Badge tone="emerald">
                                    {t("usage.succeeded", {
                                      count: bucket.succeeded.toLocaleString(numLocale),
                                    })}
                                  </Badge>
                                ) : null}
                                {nonCancelledFailed > 0 ? (
                                  <Badge tone="danger">
                                    {t("usage.failed", {
                                      count: nonCancelledFailed.toLocaleString(numLocale),
                                    })}
                                  </Badge>
                                ) : null}
                                {bucket.cancelled > 0 ? (
                                  <Badge tone="amber">
                                    {t("usage.cancelled", {
                                      count: bucket.cancelled.toLocaleString(numLocale),
                                    })}
                                  </Badge>
                                ) : null}
                                {bucket.missing_usage_requests > 0 ? (
                                  <Badge tone="amber">
                                    {t("usage.missingUsage", {
                                      count: bucket.missing_usage_requests.toLocaleString(numLocale),
                                    })}
                                  </Badge>
                                ) : null}
                                {bucket.unpriced_requests > 0 ? (
                                  <Badge tone="neutral">
                                    {t("usage.unpriced", {
                                      count: bucket.unpriced_requests.toLocaleString(numLocale),
                                    })}
                                  </Badge>
                                ) : null}
                              </div>
                            </td>
                            <td className="cmh-mono">
                              {bucket.prompt_tokens.toLocaleString(numLocale)} /{" "}
                              {bucket.completion_tokens.toLocaleString(numLocale)} /{" "}
                              <strong>
                                {bucket.total_tokens.toLocaleString(numLocale)}
                              </strong>
                            </td>
                            <td className="cmh-mono">
                              {formatBucketCost(bucket, currency, noPriced)}
                            </td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                </div>
              </section>
            ) : null}

            {askMemory ? (
              <section
                className="cmh-panel cmh-panel--inset"
                aria-label={t("usage.askAria")}
              >
                <div className="cmh-usage-subhead">
                  <h3>{t("usage.askTitle")}</h3>
                  <span className="cmh-muted">{t("usage.askNote")}</span>
                </div>
                <div className="cmh-usage-ask-row">
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">{t("usage.askPhysicalCalls")}</span>
                    <strong className="cmh-mono">
                      {askMemory.requests.toLocaleString(numLocale)}
                    </strong>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">{t("usage.askStatusDist")}</span>
                    <div className="cmh-usage-kpi__sub">
                      <Badge tone="emerald">
                        {t("usage.succeeded", {
                          count: askMemory.succeeded.toLocaleString(numLocale),
                        })}
                      </Badge>
                      {Math.max(askMemory.failed - askMemory.cancelled, 0) > 0 ? (
                        <Badge tone="danger">
                          {t("usage.failed", {
                            count: Math.max(
                              askMemory.failed - askMemory.cancelled,
                              0,
                            ).toLocaleString(numLocale),
                          })}
                        </Badge>
                      ) : null}
                      {askMemory.cancelled > 0 ? (
                        <Badge tone="amber">
                          {t("usage.cancelled", {
                            count: askMemory.cancelled.toLocaleString(numLocale),
                          })}
                        </Badge>
                      ) : null}
                      {askMemory.missing_usage_requests > 0 ? (
                        <Badge tone="amber">
                          {t("usage.missingUsage", {
                            count: askMemory.missing_usage_requests.toLocaleString(numLocale),
                          })}
                        </Badge>
                      ) : null}
                    </div>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">{t("usage.askTotalTokens")}</span>
                    <strong className="cmh-mono">
                      {askMemory.total_tokens.toLocaleString(numLocale)}
                    </strong>
                    <span className="cmh-muted cmh-mono">
                      {t("usage.ioTokens", {
                        prompt: askMemory.prompt_tokens.toLocaleString(numLocale),
                        completion: askMemory.completion_tokens.toLocaleString(numLocale),
                      })}
                    </span>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">{t("usage.askCost")}</span>
                    <strong className="cmh-mono">
                      {formatBucketCost(askMemory, currency, noPriced)}
                    </strong>
                  </div>
                </div>
              </section>
            ) : null}

            {report.cost && report.cost.unpriced_models.length > 0 ? (
              <div className="cmh-alert cmh-alert--amber">
                {t("usage.unpricedBannerBefore")}{" "}
                <code className="cmh-mono">CMH_MODEL_PRICES</code>{" "}
                {t("usage.unpricedBannerAfter")}
                <strong className="cmh-mono">
                  {" "}
                  {report.cost.unpriced_models.join(locale === "en" ? ", " : "、")}
                </strong>
              </div>
            ) : null}

            <div className="cmh-prose-sm cmh-muted">
              <p>
                {t("usage.rulePrefix")}
                {report.cost?.price_table_date ? (
                  <>
                    {" "}
                    {t("usage.verifiedDate")}
                    <span className="cmh-mono">
                      {report.cost.price_table_date}
                    </span>
                    {" · "}
                    {t("usage.unit")}
                    <span className="cmh-mono">
                      {report.cost.unit ?? `${currency} per 1M tokens`}
                    </span>
                    {" · "}
                    {t("usage.source")}
                    {PRICE_SOURCE_KEYS[report.cost.prices_source ?? "builtin"]
                      ? t(PRICE_SOURCE_KEYS[report.cost.prices_source ?? "builtin"])
                      : report.cost.prices_source}
                  </>
                ) : null}
              </p>
              {priceSources && priceSources.length > 0 ? (
                <details className="cmh-usage-sources">
                  <summary>{t("usage.sourcesSummary")}</summary>
                  <ul className="cmh-usage-sources__list">
                    {priceSources.map((src) => (
                      <li key={src.provider}>
                        <strong>{src.provider}</strong> ({src.currency} ·{" "}
                        <span className="cmh-mono">{src.unit}</span> ·{" "}
                        {t("usage.sourcesVerified")}{" "}
                        <span className="cmh-mono">{src.verified_date}</span>):{" "}
                        <a
                          href={src.official_url}
                          target="_blank"
                          rel="noreferrer"
                          className="cmh-mono"
                        >
                          {src.official_url}
                        </a>
                        <div className="cmh-muted">{src.effective_note}</div>
                      </li>
                    ))}
                  </ul>
                </details>
              ) : null}
            </div>
          </div>
        ) : null}
      </section>
    </div>
  );
}
