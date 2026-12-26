export interface HubUsageBucket {
  requests: number;
  succeeded: number;
  failed: number;
  cancelled: number;
  in_flight: number;
  missing_usage_requests: number;
  prompt_tokens: number;
  completion_tokens: number;
  cached_prompt_tokens: number;
  total_tokens: number;
  estimated_cost: number;
  priced_requests: number;
  unpriced_requests: number;
  unpriced_models: string[];
}

export interface HubUsageCategories {
  history_import: HubUsageBucket;
  daily_operation: HubUsageBucket;
  unknown: HubUsageBucket;
}

export interface HubPriceSource {
  provider: string;
  official_url: string;
  currency: string;
  unit: string;
  verified_date: string;
  effective_note: string;
}

export interface HubUsageCost {
  currency: string;
  unit?: string;
  prices_source?: string;
  price_table_date?: string;
  total: number;
  priced_requests: number;
  unpriced_requests?: number;
  unpriced_models: string[];
  categories?: HubUsageCategories;
  ask_memory?: HubUsageBucket;
  price_sources?: HubPriceSource[];
}

export interface HubUsageReport {
  request_count: number;
  succeeded: number;
  failed: number;
  in_flight: number;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  cost?: HubUsageCost | null;
}

function integer(value: unknown): number | null {
  return Number.isSafeInteger(value) && Number(value) >= 0
    ? Number(value)
    : null;
}

function nonNegativeNumber(value: unknown): number | null {
  return typeof value === "number" && Number.isFinite(value) && value >= 0
    ? value
    : null;
}

function parseBucket(value: unknown): HubUsageBucket | null {
  if (!value || typeof value !== "object") return null;
  const row = value as Record<string, unknown>;
  const estimated = nonNegativeNumber(row.estimated_cost);
  if (estimated === null) return null;
  const models = Array.isArray(row.unpriced_models)
    ? row.unpriced_models.filter((item): item is string => typeof item === "string")
    : [];
  return {
    requests: integer(row.requests) ?? 0,
    succeeded: integer(row.succeeded) ?? 0,
    failed: integer(row.failed) ?? 0,
    cancelled: integer(row.cancelled) ?? 0,
    in_flight: integer(row.in_flight) ?? 0,
    missing_usage_requests: integer(row.missing_usage_requests) ?? 0,
    prompt_tokens: integer(row.prompt_tokens) ?? 0,
    completion_tokens: integer(row.completion_tokens) ?? 0,
    cached_prompt_tokens: integer(row.cached_prompt_tokens) ?? 0,
    total_tokens: integer(row.total_tokens) ?? 0,
    estimated_cost: estimated,
    priced_requests: integer(row.priced_requests) ?? 0,
    unpriced_requests: integer(row.unpriced_requests) ?? 0,
    unpriced_models: models,
  };
}

function parseCategories(value: unknown): HubUsageCategories | undefined {
  if (!value || typeof value !== "object") return undefined;
  const row = value as Record<string, unknown>;
  const history_import = parseBucket(row.history_import);
  const daily_operation = parseBucket(row.daily_operation);
  const unknown = parseBucket(row.unknown);
  if (!history_import || !daily_operation || !unknown) return undefined;
  return { history_import, daily_operation, unknown };
}

function parsePriceSources(value: unknown): HubPriceSource[] | undefined {
  if (!Array.isArray(value)) return undefined;
  const parsed: HubPriceSource[] = [];
  for (const item of value) {
    if (!item || typeof item !== "object") continue;
    const row = item as Record<string, unknown>;
    if (
      typeof row.provider === "string" &&
      typeof row.official_url === "string" &&
      typeof row.currency === "string" &&
      typeof row.unit === "string" &&
      typeof row.verified_date === "string" &&
      typeof row.effective_note === "string"
    ) {
      parsed.push({
        provider: row.provider,
        official_url: row.official_url,
        currency: row.currency,
        unit: row.unit,
        verified_date: row.verified_date,
        effective_note: row.effective_note,
      });
    }
  }
  return parsed.length > 0 ? parsed : undefined;
}

function parseCost(value: unknown): HubUsageCost | null {
  if (!value || typeof value !== "object") return null;
  const row = value as Record<string, unknown>;
  if (row.available !== true) return null;
  const total = nonNegativeNumber(row.total);
  if (total === null) return null;
  const models = Array.isArray(row.unpriced_models)
    ? row.unpriced_models.filter((item): item is string => typeof item === "string")
    : [];
  const categories = parseCategories(row.categories);
  const ask_memory = parseBucket(row.ask_memory) ?? undefined;
  const price_sources = parsePriceSources(row.price_sources);
  const unpriced_requests = integer(row.unpriced_requests);
  return {
    currency: typeof row.currency === "string" ? row.currency : "USD",
    unit: typeof row.unit === "string" ? row.unit : undefined,
    prices_source: typeof row.prices_source === "string" ? row.prices_source : undefined,
    price_table_date:
      typeof row.price_table_date === "string" ? row.price_table_date : undefined,
    total,
    priced_requests: integer(row.priced_requests) ?? 0,
    unpriced_requests: unpriced_requests ?? undefined,
    unpriced_models: models,
    categories,
    ask_memory,
    price_sources,
  };
}

export function parseUsage(value: unknown): HubUsageReport {
  const row = value as Record<string, unknown>;
  const report = {
    request_count: integer(row?.request_count),
    succeeded: integer(row?.succeeded),
    failed: integer(row?.failed),
    in_flight: integer(row?.in_flight),
    prompt_tokens: integer(row?.prompt_tokens),
    completion_tokens: integer(row?.completion_tokens),
    total_tokens: integer(row?.total_tokens),
  };
  if (Object.values(report).some((item) => item === null))
    throw new Error("usage_response_invalid");
  const parsed = report as unknown as HubUsageReport;
  const estimated = parseCost(row?.cost);
  return estimated ? { ...parsed, cost: estimated } : parsed;
}

export async function getHubUsage(signal?: AbortSignal): Promise<HubUsageReport> {
  const response = await fetch("/hub/v1/console/usage", {
    credentials: "same-origin",
    cache: "no-store",
    signal,
  });
  if (response.status === 401 || response.status === 403) {
    throw new Error("unauthorized");
  }
  if (!response.ok) throw new Error("usage_unavailable");
  return parseUsage(await response.json());
}
