import { Coins, Cpu, RefreshCw, Zap } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import {
  getHubUsage,
  type HubUsageBucket,
  type HubUsageReport,
} from "../../api/hub-usage";
import { Badge, Button } from "../../components/ui";

const CATEGORY_ROWS: Array<{
  key: "history_import" | "daily_operation" | "unknown";
  label: string;
  hint: string;
}> = [
  {
    key: "history_import",
    label: "初次历史导入",
    hint: "批量导入已有会话产生的整理调用",
  },
  {
    key: "daily_operation",
    label: "日常运行",
    hint: "含实时钩子、增量采集、显式写入及网页「问记忆」",
  },
  {
    key: "unknown",
    label: "未知旧记录",
    hint: "缺少来源标记的历史回执或已清理回执的记录",
  },
];

const PRICE_SOURCE_LABELS: Record<string, string> = {
  builtin: "内置官方参考价",
  configured: "环境变量覆盖（CMH_MODEL_PRICES）",
  builtin_config_invalid: "环境变量无效，已回退内置参考价",
};

function formatBucketCost(bucket: HubUsageBucket, currency: string): string {
  if (bucket.requests === 0) return `${currency} 0.0000`;
  if (bucket.priced_requests === 0) return "暂无可定价模型";
  return `${currency} ${bucket.estimated_cost.toFixed(4)}`;
}

export function UsageSettingsTab() {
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
            ? "管理员登录已失效，请重新登录。"
            : "当前无法读取用量统计，请检查服务连接后重试。",
        );
      }
    } finally {
      if (!ctrl.signal.aborted) setLoading(false);
    }
  }, []);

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

  return (
    <div className="cmh-stack">
      <section className="cmh-panel" aria-label="模型调用与费用估算">
        <div className="cmh-panel__header">
          <div>
            <h2>模型调用统计与费用估算</h2>
            <p>
              汇总记忆整理与网页「问记忆」发起的模型请求与 Token 消耗；费用按内置价格表估算，实际结算以模型服务商账单为准。
            </p>
          </div>
          <Button
            variant="secondary"
            size="sm"
            disabled={loading}
            onClick={() => void refresh()}
          >
            <RefreshCw size={14} className={loading ? "cmh-spin" : ""} />
            刷新用量
          </Button>
        </div>

        {error ? (
          <p role="alert" className="cmh-alert cmh-alert--danger">
            {error}
          </p>
        ) : null}

        {loading && !report ? (
          <p role="status" className="cmh-muted">
            正在读取审计统计…
          </p>
        ) : report ? (
          <div className="cmh-stack">
            <div className="cmh-usage-kpis">
              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>累计请求次数</span>
                  <Cpu size={16} />
                </div>
                <strong className="cmh-mono">
                  {report.request_count.toLocaleString("zh-CN")}
                </strong>
                <div className="cmh-usage-kpi__sub">
                  <Badge tone="emerald">
                    成功 {report.succeeded.toLocaleString("zh-CN")}
                  </Badge>
                  {report.failed > 0 ? (
                    <Badge tone="danger">
                      失败 {report.failed.toLocaleString("zh-CN")}
                    </Badge>
                  ) : null}
                  {report.in_flight > 0 ? (
                    <Badge tone="blue">进行中 {report.in_flight}</Badge>
                  ) : null}
                </div>
              </div>

              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>合计消耗 Tokens</span>
                  <Zap size={16} />
                </div>
                <strong className="cmh-mono">
                  {report.total_tokens.toLocaleString("zh-CN")}
                </strong>
                <span className="cmh-muted cmh-mono">
                  输入 {report.prompt_tokens.toLocaleString("zh-CN")} · 输出{" "}
                  {report.completion_tokens.toLocaleString("zh-CN")}
                </span>
              </div>

              <div className="cmh-usage-kpi">
                <div className="cmh-usage-kpi__head">
                  <span>预估累计费用</span>
                  <Coins size={16} />
                </div>
                <strong className="cmh-mono">
                  {!report.cost
                    ? "未启用定价"
                    : report.cost.priced_requests === 0
                      ? "暂无可定价模型"
                      : `${currency} ${report.cost.total.toFixed(4)}`}
                </strong>
                <span className="cmh-muted">
                  {report.cost && report.cost.priced_requests > 0
                    ? `覆盖 ${report.cost.priced_requests.toLocaleString("zh-CN")} 次已定价调用`
                    : "尚未命中内置定价模型的请求"}
                </span>
              </div>
            </div>

            {report.total_tokens > 0 ? (
              <div className="cmh-panel cmh-panel--inset">
                <div className="cmh-token-bar-head">
                  <span>输入 Prompt ({promptPct}%)</span>
                  <span>输出 Completion ({100 - promptPct}%)</span>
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
                aria-label="历史导入与日常运行分项"
              >
                <div className="cmh-usage-subhead">
                  <h3>初次历史导入与日常运行分项</h3>
                  <span className="cmh-muted">
                    三项互斥汇总与上方总量一致；无法明确归类的旧记录标为未知。
                  </span>
                </div>
                <div className="cmh-table-wrap">
                  <table className="cmh-table">
                    <thead>
                      <tr>
                        <th>用途分类</th>
                        <th>调用次数</th>
                        <th>输入 / 输出 / 合计 Tokens</th>
                        <th>预估费用（{currency}）</th>
                      </tr>
                    </thead>
                    <tbody>
                      {CATEGORY_ROWS.map(({ key, label, hint }) => {
                        const bucket = categories[key];
                        const nonCancelledFailed = Math.max(
                          bucket.failed - bucket.cancelled,
                          0,
                        );
                        return (
                          <tr key={key}>
                            <td>
                              <div className="cmh-usage-cat-label">
                                <strong>{label}</strong>
                                <span className="cmh-muted">{hint}</span>
                              </div>
                            </td>
                            <td className="cmh-mono">
                              <div>{bucket.requests.toLocaleString("zh-CN")}</div>
                              <div className="cmh-usage-kpi__sub">
                                {bucket.succeeded > 0 ? (
                                  <Badge tone="emerald">
                                    成功 {bucket.succeeded.toLocaleString("zh-CN")}
                                  </Badge>
                                ) : null}
                                {nonCancelledFailed > 0 ? (
                                  <Badge tone="danger">
                                    失败 {nonCancelledFailed.toLocaleString("zh-CN")}
                                  </Badge>
                                ) : null}
                                {bucket.cancelled > 0 ? (
                                  <Badge tone="amber">
                                    取消 {bucket.cancelled.toLocaleString("zh-CN")}
                                  </Badge>
                                ) : null}
                                {bucket.missing_usage_requests > 0 ? (
                                  <Badge tone="amber">
                                    缺失用量 {bucket.missing_usage_requests.toLocaleString("zh-CN")}
                                  </Badge>
                                ) : null}
                                {bucket.unpriced_requests > 0 ? (
                                  <Badge tone="neutral">
                                    未定价 {bucket.unpriced_requests.toLocaleString("zh-CN")}
                                  </Badge>
                                ) : null}
                              </div>
                            </td>
                            <td className="cmh-mono">
                              {bucket.prompt_tokens.toLocaleString("zh-CN")} /{" "}
                              {bucket.completion_tokens.toLocaleString("zh-CN")} /{" "}
                              <strong>
                                {bucket.total_tokens.toLocaleString("zh-CN")}
                              </strong>
                            </td>
                            <td className="cmh-mono">
                              {formatBucketCost(bucket, currency)}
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
                aria-label="问记忆审计统计"
              >
                <div className="cmh-usage-subhead">
                  <h3>网页「问记忆」审计统计</h3>
                  <span className="cmh-muted">
                    已计入上方「日常运行」分项，不重复累加；仅记录用量元数据，不保存问题或回答正文。
                  </span>
                </div>
                <div className="cmh-usage-ask-row">
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">物理调用次数</span>
                    <strong className="cmh-mono">
                      {askMemory.requests.toLocaleString("zh-CN")}
                    </strong>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">状态分布</span>
                    <div className="cmh-usage-kpi__sub">
                      <Badge tone="emerald">
                        成功 {askMemory.succeeded.toLocaleString("zh-CN")}
                      </Badge>
                      {Math.max(askMemory.failed - askMemory.cancelled, 0) > 0 ? (
                        <Badge tone="danger">
                          失败{" "}
                          {Math.max(
                            askMemory.failed - askMemory.cancelled,
                            0,
                          ).toLocaleString("zh-CN")}
                        </Badge>
                      ) : null}
                      {askMemory.cancelled > 0 ? (
                        <Badge tone="amber">
                          取消 {askMemory.cancelled.toLocaleString("zh-CN")}
                        </Badge>
                      ) : null}
                      {askMemory.missing_usage_requests > 0 ? (
                        <Badge tone="amber">
                          缺失用量{" "}
                          {askMemory.missing_usage_requests.toLocaleString("zh-CN")}
                        </Badge>
                      ) : null}
                    </div>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">合计 Tokens</span>
                    <strong className="cmh-mono">
                      {askMemory.total_tokens.toLocaleString("zh-CN")}
                    </strong>
                    <span className="cmh-muted cmh-mono">
                      输入 {askMemory.prompt_tokens.toLocaleString("zh-CN")} · 输出{" "}
                      {askMemory.completion_tokens.toLocaleString("zh-CN")}
                    </span>
                  </div>
                  <div className="cmh-usage-ask-stat">
                    <span className="cmh-muted">预估费用</span>
                    <strong className="cmh-mono">
                      {formatBucketCost(askMemory, currency)}
                    </strong>
                  </div>
                </div>
              </section>
            ) : null}

            {report.cost && report.cost.unpriced_models.length > 0 ? (
              <div className="cmh-alert cmh-alert--amber">
                以下模型不在内置单价表中，其消耗未计入上方金额（可通过环境变量{" "}
                <code className="cmh-mono">CMH_MODEL_PRICES</code> 补充定价）：
                <strong className="cmh-mono">
                  {" "}
                  {report.cost.unpriced_models.join("、")}
                </strong>
              </div>
            ) : null}

            <div className="cmh-prose-sm cmh-muted">
              <p>
                计费规则说明：内置单价覆盖 Claude、DeepSeek（按官方 UTC 峰谷时段分时计价）、OpenAI 与 Gemini 常用模型。
                {report.cost?.price_table_date ? (
                  <>
                    {" "}
                    核对日期：
                    <span className="cmh-mono">
                      {report.cost.price_table_date}
                    </span>
                    ；单位：
                    <span className="cmh-mono">
                      {report.cost.unit ?? `${currency} per 1M tokens`}
                    </span>
                    ；来源：
                    {PRICE_SOURCE_LABELS[report.cost.prices_source ?? "builtin"] ??
                      report.cost.prices_source}
                    。
                  </>
                ) : null}
              </p>
              {priceSources && priceSources.length > 0 ? (
                <details className="cmh-usage-sources">
                  <summary>内置价格表来源与生效说明</summary>
                  <ul className="cmh-usage-sources__list">
                    {priceSources.map((src) => (
                      <li key={src.provider}>
                        <strong>{src.provider}</strong>（{src.currency} ·{" "}
                        <span className="cmh-mono">{src.unit}</span> · 核对{" "}
                        <span className="cmh-mono">{src.verified_date}</span>）：{" "}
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
