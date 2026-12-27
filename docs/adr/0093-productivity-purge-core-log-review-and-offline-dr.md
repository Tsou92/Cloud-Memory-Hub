# ADR-0093：生产力记录物理删除、Core 旧日志审阅治理与离线设备灾难恢复

日期：2026-12-27。状态：实施中。关联 Issue [#87](https://github.com/Tsou92/Cloud-Memory-Hub/issues/87)、FR-10、FR-11；接续 ADR-0032、ADR-0046、ADR-0047、ADR-0063、ADR-0084。

## 背景与复用评估

在既有实现中：

- 生产力记录（`cmhp:`、`cmhv:`、`cmht:`、`cmhc:`）已由 `productivity_inventory.py` 与 `chain_inventory.py` 纳入只读观察和治理预览，但 `governance_purge.py` 仍拒绝物理删除；同时固定上游 `hy_memory` 的 `WorkingFactReconciler` 没有内部抑制位，无法做到只“忘记”而不改写候选召回行为。
- Core 旧日志（`data/logs` 下 `core.log*`、`diagnostic-core.jsonl*`）已由 ADR-0047 确立四域分类与严格元数据保留，但缺少面向已确认无来源副本的停服审阅、精确物理块授权、签名指纹记录与恢复暂停入口。
- 长期离线设备在离线期间若另一端执行了忘记／删除或恢复了旧备份，管理员后台缺少直观的治理水位滞后与长期离线提醒；本地离线读缓存在长期未联机时也缺少同步过期提示。

复用策略（**零上游补丁、零新增第三方依赖**）：

- 直接复用固定上游 `hy_memory` 的 `CodingMemoryStore` 集合命名派生规则、`ChromaVectorStore`、主库 `chroma_governance.purge_payload_rows` 与 `require_sequence`、`chain_inventory._check_schema`、`CoreFramer`、`CredentialFilter`、`StorageLease`、`TrackedSQLiteConnection`、`governance_journal._mac`、`backup_restore` 与现有控制台双语框架。

## 决策

### 1. 生产力记录删除边界

1. **支持物理删除（`purge`）**：
   - 新增 `productivity_purge.py` 与 `PurgeScope`/`partition_purge_scope(records)`，保持原 `partition(records)` 3 元组签名与报错合同不变（兼容旧调用与既有契约测试）。
   - 解析并校验四类标识：`cmhp:<w|c>:<e|f>:<native_id>`、`cmhv:<w|c>:<e|f>:<point_id>`、`cmht:<64位hex>`、`cmhc:<r|t>:<正整数>`；未知前缀或畸形 ID 在写入任何意图前拒绝 `governance_purge_kind_unsupported`。
   - 按幂等可重试顺序执行：主库 `require_sequence` → 4 个 Chroma 派生集合删除点位并调用 `purge_payload_rows` 清理队列载荷 → `working`/`coding` SQLite 事务删除目标行并清理保留行中的 `fact_link` 与 `derived_experience_ids` 引用（若保留经验 `source_fact_ids` 仍引用已删事实则 fail-closed `governance_purge_incomplete`） → `_trace` SQLite 物理删除目标 `coding_trace` → `hy_code.db` 校验 schema 与 `repo_symbol` 为空（否则 `governance_chain_index_unscoped`）后删除目标 `round`/`thread` 并校验剩余计数与无孤儿 → 统一 `VACUUM` 与跨库字节级残余校验。
   - 接入 `Purger.present()` 与 `Purger.run()`，使重启与恢复旧三卷备份后 `replay_purges()` 自动重新清除已彻底删除的生产力记录。
2. **明确保持拒绝项**：
   - 生产力记录 `forget` 继续明确拒绝 `governance_forget_kind_unsupported`，避免在缺少上游 `WorkingFactReconciler` 内部抑制位时伪装抑制成功。
   - 全局无归属 `repo_symbol` 表非空时拒绝 `governance_chain_index_unscoped`。

### 2. Core 旧日志与宿主日志治理边界

1. **独立物理授权账本**：
   - 在 `governance_dir/core-log-governance.sqlite3`（`0600`、惰性创建、复用 `journal._mac("core-log-v1", ...)` 签名校验）维护 `approvals` 与 `purged_fingerprints`。
   - `PhysicalRecordGrant` 严格绑定具体文件域、键、当前文件 `(dev, ino, sha256, byte_length)`、物理块 `(offset, byte_length, sha256)` 与已提交父删除 `operation_id`。
2. **无来源恢复副本暂停规则（2026-11-10 用户确认）**：
   - 物理清理仅在停服 `StorageLease` 与组合维护门下执行，将保留的 `strict` 帧原子写入私有暂存文件后 `os.replace` 替换，并记录原文件与原始块的清理指纹。
   - 清理后若再次出现原文件字节相同（或包含已清理原始块指纹）且缺乏针对当前 `(dev, ino)` 新审阅授权的副本，**保留现场、不自动删除、暂停相关恢复**，返回 `diagnostic_core_unproven_copy_review_required`，须重新完成真实 TTY 完整审阅与确认签署后方可清理。
   - 在 `backup_restore.py` 恢复暂存阶段检测：当 `core-log-governance.sqlite3` 已记录 `purged_fingerprints` 时，若暂存 `payload/data/logs` 命中无授权副本，立即暂停恢复并保留现场。
3. **宿主日志边界**：
   - 原 Agent 自身的本地会话文件与用户自行保存的导出副本不在 Hub 受控范围，不自动修改。
   - Docker `json-file` 日志归属宿主守护进程边界（沿 ADR-0046，不挂 Docker socket、不伪造宿主证明）。

### 3. 长期离线设备治理同步、提醒与灾难恢复

1. **兼容性零破坏的设备同步状态表**：
   - 在 `remote-access.sqlite3` 新增独立表 `cmh_device_governance_sync`，**不修改 `devices` 表任何列**，保证旧备份与 `backup_restore._merge_security` 完全兼容。
   - 记录 `last_seen_at`、`last_sync_at`、`acked_revision`、`acked_ledger_id` 与各作用域 `(sequence, digest)`。
   - 新增设备端 `POST /hub/v1/device/governance-ack`（在客户端 `/hub/v1/session` 并成功落盘 `ReadCache` 水位后尽力发送；旧 Hub 返回 404/405 静默降级）与管理员端 `GET /hub/v1/governance/offline-devices`（默认超期阈值 7 天，允许 `1..365`）。
   - 返回四类状态：`up_to_date`、`rules_pending`、`long_offline`、`long_offline_rules_pending`，并在控制台「设备与接入」双语展示提醒与撤销／重连引导。
2. **灾难恢复重置与离线缓存过期提示**：
   - `backup_restore._merge_security` 恢复旧备份时清空 `cmh_device_governance_sync`，强制所有设备重新联机同步并确认最新治理水位，避免恢复后残留旧“已同步”状态。
   - `ReadCache` 保持 `user_version=2`，新增独立兼容表 `sync_meta` 记录上次成功同步时间；仅当离线读取命中且超过 7 天时附加 `governance_sync_stale: true` 与 `last_governance_sync_at`（未超期时返回字典结构保持完全不变）。

## 验证计划

- `test_productivity_purge.py`：`working`/`coding` 双变体物理删除、派生索引/队列/`_trace`/`hy_code.db` 清除、无关记录保留、WAL/SQLite 零正文残余、恢复旧备份防复活、`repo_symbol` 与畸形 ID 拒绝、生产力 `forget` 继续拒绝。
- `test_core_log_review_and_recovery.py`：混合 `strict`+`raw` 只读扫描、跨项目与非法 UTF-8 阻断、`pty` 逐条分页审阅与签署、原子替换字节守恒、同字节副本拷回／备份恢复暂停与保留现场、旧授权不可复用、重签清理通过。
- `test_offline_governance_dr.py`：长期离线状态判定、离线读缓存过期提醒、冷三卷恢复后同步状态重置与防复活、重连同步拒绝旧内容／清除旧缓存／发送 `governance-ack` 并收敛至 `up_to_date`。
- 控制台测试验证双语提醒与设备卡片状态徽章。
