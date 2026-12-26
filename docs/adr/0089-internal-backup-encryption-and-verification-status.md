# ADR-0089：内部备份静态加密评估与校验／演练状态展示

- 状态：已采纳
- 日期：2026-12-26
- 关联需求：FR-11、FR-13
- 关联任务：#84

## 背景

[ADR-0076](0076-encrypted-backup-export.md) 已为离机导出的 `.cmh.tar.enc` 提供认证加密（`CMHBK1`：`scrypt` + 分块 AES-256-GCM），[ADR-0085](0085-isolated-backup-drill.md) 已提供隔离空卷恢复演练 `drill`。但内部 `/backups` 版本目录仍是普通私有目录（由宿主 `0700` 权限与磁盘加密保护），且控制台「设置 → 备份与恢复」尚未分开展示内部备份、加密导出与最近一次校验／演练结果，也缺乏基于当前保护状态的下一步操作引导。

## 复用决策

继续复用固定上游（零上游补丁）及本项目既有模块：

- `backup_store.py`：版本目录、`StorageLease`、`inspect_backup` 与 manifest 校验；
- `backup_crypto.py`：`CMHBK1`（`scrypt-aes-256-gcm-v1`）与 `is_encrypted`；
- `backup_runtime.py`：`0700`/`0600` 私有原子写（`_read` / `_write`）、`_control` 文件锁与 `status()`；
- `backup_maintenance.py`：`export` / `inspect` / `drill` CLI 与口令文件解析；
- `backup_restore.py`：`drill_backup` 与 `restore_backup`；
- `backup_api.py`：既有管理员同源鉴权与 `/hub/v1/backups/status` 路由。

不新建独立状态数据库、密钥服务或后台进程。

## 一、内部 `/backups` 静态加密评估

| 方案 | 防护边界 | 无人值守冷备可用性 | 主要缺点与风险 | 结论 |
| --- | --- | --- | --- | --- |
| ① 同机 `/config` 托管对称密钥 | 仅缓解备份盘单独外泄／误拷贝 | 高（调度器可直接读写） | 无法对抗宿主机 root 或整机快照泄露；密钥与运行卷同机，易造成虚假安全感 | 不采纳作为唯一加密保证 |
| ② 外部 KMS / 启动注入 KEK | 强（密钥与 NAS 存储分离） | 低～中（断电重启后若无 KMS 可达则无法自动冷备） | 增加外部可用性依赖，家用 NAS 离线部署难以维护 | 暂不作为默认 |
| ③ 非对称信封加密（格式 v2 候选） | 强（调度器仅持加密公钥，恢复需离线管理员私钥） | 高（写新快照无需私钥或交互口令） | 需新增格式版本、离线私钥保管、轮换与双格式回退逻辑；保留清理需避免依赖私钥 | **未来内部静态加密首选方案** |
| ④ 宿主 NAS 卷级加密 + 默认离机加密导出 | 内部依赖宿主卷加密与 `0700`；离机副本由 `CMHBK1` 端到端保护 | 高（零额外运行依赖） | 内部明文目录在已挂载宿主上仍需依赖文件系统权限与磁盘加密 | **当前 v0.2.x 采纳** |

### 关键安全设计约束（含未来 v2 扩展要求）

1. **选型决定**：当前 v0.2.x 明确声明内部备份保护等级为 `host_volume_only`（未在 Hub 层对内部 `/backups` 做静态加密），推荐在 NAS 侧启用专用加密存储卷／共享文件夹，并在控制台默认勾选 `--encrypt` 离机导出与 `drill` 隔离演练。
2. **密钥托管与轮换（v2 预留）**：未来引入内部加密时应采用「每版本随机 DEK + 公钥/KEK 包装 DEK」，在 manifest 记录 `kek_id` 与加密格式版本；轮换只需新增 `kek_id` 供后续快照使用，并提供离线 `rewrap` 仅重写被包装 DEK，旧 KEK 保留至旧版本按保留策略自然淘汰。
3. **旧备份兼容**：v1 明文目录与未来 v2 加密格式必须凭显式清单／文件头并存识别；遇到未知版本或损坏头必须 fail-closed 拒绝，严禁静默降级为明文读取。
4. **密钥丢失**：不存在后门或服务端找回机制；口令／离线私钥一旦丢失，对应加密归档／快照永久不可恢复，必须与备份文件物理分离保管。
5. **回退路径**：关闭加密设置仅影响后续新快照；已有加密版本保持只读保留，直到新的未加密版本完成 `inspect` 与 `drill` 验证后才允许按保留策略清理，绝不在回退中提前删除唯一可用副本。

## 二、校验与演练状态持久合同

在 `<backup_root>/verification.json` 记录最近一次导出与校验／演练元数据（`schema_version: 1`，权限 `0600`、`O_NOFOLLOW`、原子 `os.replace` 与 `fsync`、上限 64 KiB）：

- **`last_export`**（白名单字段）：`recorded_at`、`backup_id`、`encrypted`、`encryption_format`、`outcome`（`succeeded` / `failed`）、`error`（固定安全错误码或 `null`）、`bytes`。
- **`last_check`**（白名单字段）：`recorded_at`、`operation`（`inspect` / `drill`）、`source_kind`（`version` / `archive`）、`encrypted`（`true` / `false` / `null`）、`backup_id`（失败且源为归档时可为 `null`）、`outcome`、`state`（`verified` / `isolated_import_verified` / `null`）、`error`、`file_count`、`total_bytes`。
- **脱敏硬约束**：绝不写入或返回口令、口令文件路径、归档路径、备份目录绝对路径、`admin_token`、`encryption_key` 或任何原始异常消息；`/hub/v1/backups/status` 在原有 5 个字段之外向后兼容地新增 `storage_protection`、`last_export`、`last_verification`。
- **故障语义**：
  - `backup_maintenance` 仅在通过目录隔离、离线参数和 `backup_id` 格式前置校验后记录状态；记录失败（如只读盘）静默跳过，绝不改变原 CLI 返回码与 JSON 输出。
  - `backup_runtime.status()` 读取 `verification.json` 时遵循 fail-closed：文件不存在返回空记录；文件权限放宽、为符号链接或结构非法时抛 `backup_verification_invalid`（API 映射为 `503 backup_control_unavailable`）。

## 控制台展示与引导

「设置 → 备份与恢复」新增「保护范围与校验演练状态」三卡片区域（内部备份、加密导出、最近一次校验或演练）及动态「建议下一步操作」引导条，覆盖无备份、失败排障、明文导出风险、加密导出待演练、已验证版本落后于最新备份以及最新已验证等状态。旧版 Hub 未返回新字段时控制台保持向后兼容。
