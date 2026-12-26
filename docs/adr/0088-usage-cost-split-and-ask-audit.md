# ADR-0088：历史导入与日常费用拆分及「问记忆」流式审计

- 状态：已采纳
- 日期：2026-12-26
- 关联需求：FR-12、FR-14
- 关联任务：#82

## 背景

管理后台 `/hub/v1/console/usage` 此前只读取 `one-memory.sqlite3` 中记忆整理（precipitation）写入的 `model_request_audit` 总计，无法满足 FR-14「首次全量历史导入与日常运行分别估算和展示用量、费用」的要求，也未记录网页「问记忆」发起的模型调用（包括流式路径、取消、重试与缺失 `usage` 响应）。同时，内置模型单价表仍停留在 `2026-11-17`，缺少各家官方来源 URL、计费单位、币种及生效备注。

## 决策

### 1. 复用固定上游审计表（零上游补丁）

继续复用固定上游 `one_memory.model_request_audit` 的 `ModelRequestAuditStore`、`model_request_audit` 表以及 `_empty_usage` / `_non_negative_int` / `_request_kind` / `_request_model` / `_response_usage` 辅助逻辑：

- 不修改固定上游源码，不新建第二套审计数据库。
- 审计行严格不含任何会话正文、问题文本、回答正文或凭证。

### 2. 事件来源标记与用途分类规则

在采集入队时补齐 `content.metadata.capture_kind` 标记：

- `cloud-memory-connector collect` 调用 `collect_source(..., capture_kind="history_import")`，显式标记初次／批量历史导入。
- `cloud-memory-connector collect-watch` 调用 `collect_source(..., capture_kind="incremental_capture")`，显式标记持续增量采集。
- `CaptureStore.record()` 在计算 `capture_records.content_digest` 前忽略仅用于计费归类的 `metadata.capture_kind`，避免已初始化的老设备升级重扫后产生重复 revision；入队载荷本身仍保留经过 `privacy.protect` 过滤后的 `capture_kind`。

`cost_report.py` 在只读打开 `one-memory.sqlite3` 与 `remote-access.sqlite3`（仅按 `request_id` 批查 `json_extract(payload_json, '$.content.metadata.capture_kind')` 和 `agent_access_kind`，绝不读取 `messages`）后，将每条审计行唯一归入以下三类之一：

| 分类键 | 归类规则 |
| --- | --- |
| `history_import` | 对应回执 `capture_kind` 为 `"history_import"` 或 `"historical_import"` |
| `daily_operation` | ① 「问记忆」审计行（`prompt_stage == "ask_memory"` 或 `request_id` 以 `"cmh:ask:"` 开头）；② 回执 `capture_kind` 为 `"visible_hook"` 或 `"incremental_capture"`；③ 回执 `agent_access_kind` 为 `"remember"` 或 `"handoff"` |
| `unknown` | 所有无法明确归类的旧记录与无回执记录（含无 `capture_kind` 的旧 `source_capture` 回执、已彻底删除／清除回执的审计行、或最小旧表缺失 `request_id` 列）。不猜测归类 |

`ask_memory` 作为 `daily_operation` 的子集单独发布统计，界面明确说明已包含在日常运行中、不重复累加。

### 3. 「问记忆」流式审计语义

在 `console_qa.py` 新增 `AuditedAskTransport`（及 `_AuditedSseStream`）包装 `SdkMemoryAnswerer` 的 HTTP transport：

- 每次物理模型 HTTP 调用独立分配 1 条 `audit_id`，记录 `prompt_stage="ask_memory"` 与 `request_id="cmh:ask:<uuid4>"`。
- 兼容非流式 JSON 与 SSE 流式响应（解析 OpenAI `usage` chunk 与 Anthropic `message_start` / `message_delta` 增量用量，绝不存储 `content`/`text`/`delta`）。
- 覆盖状态：
  - **正常完成**：`outcome="succeeded"`，写入已提取的 `prompt_tokens` / `completion_tokens` / `total_tokens` / `cached_prompt_tokens` / `reasoning_tokens`。
  - **取消**：捕获 `asyncio.CancelledError`（含流提前 `aclose()`）时同步调用 `store.finish` 写入 `outcome="failed"`、`error_type="cancelled"` 后重新抛出。
  - **失败与重试**：网络异常或非 2xx 写入 `outcome="failed"`；每次物理重试产生独立审计行，单次尝试通过 `finished` 幂等标志防止重复 `finish`。
  - **缺失用量**：响应成功但缺少 `usage` 字段时记为 `outcome="succeeded"`、token 字段保持 `None`，并在分项中计入 `missing_usage_requests`。
- `AuditedAskTransport.aclose()` 仅关闭自建的默认 HTTP transport，避免关闭外部或测试传入的共享 transport。

### 4. 内置价格表来源与生效说明

- 将内置价格表核对日期更新为 `2026-12-26`，明确币种 `USD`、计费单位 `USD per 1M tokens`。
- 补充已核实的官方模型条目：`claude-opus-5-6`、`claude-sonnet-5-6`、`gpt-6`、`gpt-6.3-astra`、`gemini-3.1-pro`；保留全部既有模型条目。
- 通过 `cost.price_sources` 向接口和控制台输出 Anthropic、OpenAI、DeepSeek、Google Gemini 四家官方定价 URL、单位、币种、核对日期与生效备注（包括 DeepSeek UTC 峰谷时段规则、Gemini 3.8/3.6 Flash 优惠期至 `2026-12-31` 的说明）。仍允许运维通过 `CMH_MODEL_PRICES` 覆盖。

## 兼容性

- `/hub/v1/console/usage` 保留全部既有顶层字段与 `cost` 字段；仅新增 `cost.unit`、`cost.price_sources`、`cost.categories`、`cost.ask_memory`。
- 读 `model_request_audit` 时先通过 `PRAGMA table_info` 检测实际列，兼容最小旧表或单元测试表。
- 旧客户端上报的不含 `capture_kind` 的历史事件在计费报告中透明归为 `unknown`，不影响写入、读取或治理语义。
- 控制台 `parseUsage` 兼容不含分项字段的旧版响应。
