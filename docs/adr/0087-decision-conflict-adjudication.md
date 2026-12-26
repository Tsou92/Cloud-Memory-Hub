# ADR-0087 控制台项目决定冲突审阅与裁决

2026-12-26，FR-09、FR-10、FR-11、FR-12、ENG-01。承接 [ADR-0083](0083-project-state-and-decision-conflicts.md)。

## 上游复用与边界

复核固定上游 `b7d9f0e`：

- `memhub/apps/core/src/one_memory/home_summary.py` 仅汇总已提炼的长期记忆，不识别未提炼会话原文中的竞争决定。
- `hy_memory/coding/writer.py` 的事实替代针对 SDK 内部提炼产物，不含管理员人工裁决、跨设备候选比对或审计历史。
- 因此本特性继续复用 Hub 既有的 `decision_state.py`、`SourceHistory`（ADR-0083 的作用域、修订与抑制边界）、`DeviceAccessStore` 私有 SQLite 事务、`CredentialFilter`、`OriginalDrawer`（`history-get`）与 `Purger` 物理清除链路，不修改固定上游源码，也不新建独立数据库文件。

## 数据模型与并发控制

在 `remote-access.sqlite3` 中按需建立两张辅助表（沿用 `ComputerInventory` 模式，不修改 `DeviceAccessStore` 的 `user_version`）：

1. `cmh_decision_resolutions`：按 `(scope_id, topic)` 保存当前有效裁决，含 `revision`、`action`（`adopt` / `correct` / `ignore`）、`selected_record_id`、`resolved_value`、`rationale`、`evidence_fingerprint`、`evidence_record_ids_json` 与 `updated_at`。
2. `cmh_decision_resolution_history`：不可变追加表，按 `(scope_id, topic, revision)` 记录每次裁决的选择依据、时间与证据指纹，形成可追溯的变更历史。

并发与防覆盖规则：

- `evidence_fingerprint` 是当前作用域可见候选集排序后 `(record_id, revision, value, is_correction)` 的 SHA-256 摘要。
- 管理员提交 `POST /hub/v1/console/decision-conflicts/resolve` 时必须携带 `expected_revision` 与 `expected_fingerprint`。写事务内重新核对原候选行、抑制状态和当前 `revision`；任何并发裁决、新增冲突、修订或忘记／删除均返回 `409 conflict_state_changed`，不静默覆盖。
- 裁决文本（`resolved_value` 与 `rationale`）经 `CredentialFilter` 校验，命中凭证特征时返回 `422` 拒绝落库。

## 召回联动、重放与删除语义

- **未决分歧不静默确认**：没有匹配当前 `evidence_fingerprint` 的裁决时，维持 ADR-0083 原有 `决定冲突（待确认）` 标记。
- **有效裁决联动召回**：当 `evidence_fingerprint` 与当前全作用域可见候选一致且（`adopt` 模式下）所采纳的 `selected_record_id` 仍可见时：
  - `adopt`：采纳项附带 `管理员已确认决定（已采纳）:<topic>=<value>` 提示，同主题其他竞争项标为 `replaced=True`；原文历史不改写，仍可按 `session_markdown` 显式查阅。
  - `correct`：当前保留项附带 `管理员已更正确认:<topic>=<value>`，旧竞争项标为 `replaced=True`；不改写原会话记录。
  - `ignore`：对该 `evidence_fingerprint` 暂停冲突警告。
- **幂等重放与新分歧重开**：同一事件的幂等重放不改变 `cmh_event_receipts` 与 `evidence_fingerprint`，已有裁决保持有效；若新到达的可见会话改变了该主题的候选指纹（如新增不同取值或修订），旧裁决自动失效，控制台重新标为 `reopened`（保留既往变更历史），召回重新标为 `决定冲突（待确认）`。
- **忘记与彻底删除（FR-10、FR-11）**：
  - 忘记：被遗忘的原记录立即从候选列表和召回中隐藏；历史审阅中涉及被遗忘记录的证据编号与采纳值自动脱敏隐藏；若被采纳记录被遗忘，该裁决立即失效。
  - 彻底删除：`Purger._hub_rows` 在清除 `cmh_event_receipts` 时同步删除引用被删 `cmhe:<receipt_id>` 的 `cmh_decision_resolutions` 与 `cmh_decision_resolution_history` 记录，随 SQLite `VACUUM` 物理清除，不留正文字节残留。

## 权限、兼容与回退

- 列表与裁决接口均位于 `/hub/v1/console/decision-conflicts*`，要求管理员会话且受 `CloudBoundary` 同源保护，设备凭证或未认证请求返回 `401/403`。
- 控制台通过 `/hub/v1/console/bootstrap` 的 `features` 中 `"decision_conflicts"` 能力位按需启用，兼容旧版 Hub。
- 备份与恢复（含 `drill`）自动涵盖 `remote-access.sqlite3` 中的裁决表；回退到旧镜像时旧镜像忽略这两张表，不破坏既有项目、设备、原文与记忆读取。
