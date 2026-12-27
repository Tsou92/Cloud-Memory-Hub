# 验证计划与需求追踪

2026-12-27，[Cursor、Windsurf、Linux 桌面与 Intel Mac 平台扩展验收](reviews/2026-12-27-platform-expansion.md)（[#88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88)，FR-02、FR-08、ENG-01）。按 [ADR-0094](adr/0094-cursor-windsurf-linux-and-intel-mac-expansion.md) 完成适配、分发与文档（零上游补丁、零新增第三方依赖）：

- **Cursor 与 Windsurf 适配**：新增 `cursor`、`windsurf` 的钩子路由（`client_routing.py`、`agent_cli.py`、`agent_access.py`、`setup_cli.py`、`agent_hook.py`、`client_setup.py`）、媒体保护（`media_text.py`）、历史与增量导入（`host_sources.py`、`source_capture.py`）、零依赖 `connect.py` HTTP MCP 配置、服务端选项与双语文案（`onboarding_api.py`、`web_i18n.py`）及控制台能力文案（10 项 `adapter_id` 保持原样）。Cursor 复用固定上游 `cursor_unified.py` 与 `one_memory.live_capture._messages("cursor", ...)`，并支持 `additional_context` 召回；Windsurf 因无轮次内回注接口设为 `recall_event=None`（仅自动写入 + `serverUrl` HTTP MCP 按需读取，跳过专有 `.pb`），同时解耦 `agent_hook.py` 的 `at_prompt` 判定以保证 `pre_user_prompt` 正常建立轮次绑定。
- **Linux `systemd --user` 与发行流水线**：`client_service.py` 新增 Linux `systemd --user` 后端（`0o600`、`os.link` 原子写入、`FragmentPath`/`ExecStart` 校验、缺失总线返回 `service_session_unavailable`）；`scripts/client_distribution/install.py`、`scripts/build_client_distribution.py`、`scripts/release_artifacts.py` 与 `.github/workflows/release.yml` 新增可选 `linux_amd64_client` 与 `linux_arm64_client` 打包和 `release.json` 回执绑定（`SHA256SUMS` 保持原有 6 条兼容）；Intel Mac（`darwin/x86_64`）因 `cryptography==50.0.1` 无对应 wheel 保持 fail-closed 返回 `None` 并保留 HTTP MCP 入口。
- **实际执行结果**：
  - 固定上游 Cursor 测试（`tests/test_c1_per_file_cursors.py`、`tests/test_cursor_default_root_windows.py`）：**6 项通过（0.61s）**。
  - 本机 Cursor `3.29.9` 隔离探针（临时目录，未操作日常配置）：MCP `connected`、`session_briefs` / `memory_search` 命中、同会话 `additional_context` 回注、`install -> upgrade -> disable` 与历史／增量各入队 1 条全部通过。
  - `cmh-peer` Ubuntu 24.04 `aarch64` 虚拟机实测：`python3.12-venv` 安装后 `linux-arm64` 包通过 `install.py --verify-only` 与完整安装且 `pip check` 无异常；真实本地回环 Hub 探针通过 `systemd --user` 全生命周期（`0o600`、启动正 PID、`is-active: active`、停止、卸载与缺失总线 `service_session_unavailable`）、`connect.configure`（Cursor/Windsurf）、真实子进程 `cursor-hook`（写入并命中下一轮 `additional_context`）与 `windsurf-hook`（静默 `{}`）、`mcp==2.3.0` HTTP MCP `memory_status`/`session_briefs`、Cursor/Windsurf 历史与增量各 `[1, 1]` 入队以及停用保留用户自定义钩子。探针后已清理测试目录并停止 `cmh-peer`（未触碰 `cmh-arm64` 长测）。
  - 控制台 Vitest **16 文件 / 56 项通过**且 `tsc -b && vite build` 通过；定向 Hub 与 `make format && make check` 结果见本条目提交说明。
- **未覆盖项（不计为通过）**：无已登录 Cursor 桌面 GUI 端到端会话；本机未安装 Windsurf 桌面客户端；未在物理 Linux `amd64` 桌面或物理 Intel Mac 硬件执行实机验收。

2026-12-27，生产力记录物理删除、Core 旧日志受控审阅清理与长期离线设备灾难恢复 [#87](https://github.com/Tsou92/Cloud-Memory-Hub/issues/87)（FR-10、FR-11、FR-13）。先立 [ADR-0093](adr/0093-productivity-purge-core-log-review-and-offline-dr.md)（零上游补丁、零新增第三方依赖），并同步更新 [上游评估](research/upstream-assessment.md)。实现三组能力：

- **生产力记录物理删除**（`productivity_purge.py`、`governance_purge.py`、`governance_execution.py`）：在不破坏旧版 `partition()` 兼容接口的前提下新增 `PurgeScope` 与 `partition_purge_scope()`，将 `cmhp:`/`cmhv:`/`cmht:`/`cmhc:` 纳入 `Purger.present()`、`Purger.run()`、VACUUM 与残留复扫，清理 working／coding SQLite、4 个 Chroma 集合与 `embeddings_queue`、`_trace` 及 `hy_code.db`，对非空未归属 `repo_symbol` 返回 `503 governance_chain_index_unscoped`；继续拒绝生产力记录的「忘记」（`503 governance_forget_kind_unsupported`）。
- **Core 旧日志审阅、物理清理与恢复暂停**（`governance_core_log_review.py`、`backup_restore.py`、`__main__.py`）：新增独立 HMAC 签名台账 `core-log-governance.sqlite3`、跨作用域／非法 UTF-8 拦截、PTY 交互式分页与 `CONFIRM` 签署、`--writers-stopped` CLI 入口 `core-log-review` / `core-log-cleanup`；当冷备恢复或直接复制回与已清理指纹字节完全相同的副本时返回 `diagnostic_core_unproven_copy_review_required`，保留现场并暂停恢复直至重新审阅授权。
- **长期离线设备规则同步与灾难恢复**（`offline_governance.py`、`remote_api.py`、`read_cache.py`、`transport.py`、`client_setup.py`、`DevicesView.tsx`）：在 `remote-access.sqlite3` 新增独立 `cmh_device_governance_sync` 表（不改 `devices` 表结构，保持 `backup_restore` 精确 schema 校验兼容）；`/hub/v1/session` 仅在携带 `X-CMH-Read-Cache: 1` 且返回 `read_cache` 字典时声明 `governance_ack` 能力，`transport._session()` 按能力协商自动提交 `/hub/v1/device/governance-ack`（不破坏旧客户端与既有合同单测）；`ReadCache` 离线超过 7 天在命中时附带 `governance_sync_stale` 提醒，冷备恢复重置同步台账并由控制台 `DevicesView` 展示风险徽标与下一步引导。

- **实际执行结果**：
  - 全部 **18 个针对性 Hub 套件（首轮 321/325 通过，修正 `test_productivity_purge.py` 4 处测试夹具后复跑 5/5 通过）**，涵盖 `test_productivity_purge.py`（5/5：`working`/`coding` 物理清理与保留无关数据、冷备恢复重放防复活、链记录 `repo_symbol` 拒绝及血缘关联清理）、`test_core_log_review_and_recovery.py`（3/3：跨作用域／非法 UTF-8 拦截、PTY 审阅清理、同字节恢复副本暂停并保留现场与重新签批、CLI 强制 `--writers-stopped`）、`test_offline_governance_dr.py`（3/3：离线 7 天提醒边界、冷备恢复重置与重新 ack、端到端 `send_pending()` 自动使旧 `ReadCache` 失效并终态拒绝 `governance_content_suppressed` 重传且接受新事件与自动 ack）、`test_remote_api.py`、`test_read_cache.py`、`test_read_transport.py`、`test_transport.py` 与既有 11 个治理／恢复／诊断／备份回归套件零修改通过。
  - 控制台 Vitest **16 文件 / 56 项通过**（含新增 `offline-governance.test.tsx`）且 `tsc -b && vite build` 生产构建通过。
  - `make format && make check` 结果见本条目提交说明（`ruff` 395 文件、`unittest` 228 项通过／32 项因平台或专用环境条件跳过、`check_repository` 与 `check_secrets` 通过，零个人绝对路径）。
- **未覆盖项**：离线超过 7 天的老化条件通过可控时钟与真实 SQLite/HTTP 状态验证，未在多台物理机上自然挂机 7 天；未对真实管理员生产库执行破坏性日志清理或浏览器人工点击验收。已跳过／未执行项均未计为通过。

2026-12-27，[桌面宿主升级版隔离兼容性复核](reviews/2026-12-27-desktop-compatibility.md)（[#78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78)，FR-01、FR-02、FR-05、FR-12）。在 Apple Silicon macOS 全隔离临时目录与本地临时 Hub 上复核三类已升级桌面宿主包：WorkBuddy `5.13.2`（内置插件管理器 `marketplace add`/`install`/`enable`/`disable` 保留无关插件，生成钩子驱动 `workbuddy-hook --device` 收发、跳过内部续跑、HTTP MCP `session_briefs` 返回 200 及停用静默；隔离 CLI `-p` 需 `/login` 未执行模型推理）、DeepSeek Harness `0.3.0-rc.5`（未初始化 `desktop` Profile 返回 `dsh_profile_action_required`；隔离 `headless` Profile 注册插件并通过 `--dump-config` 且无令牌；`packages/dsh-plugin/lib/index.js` `createHooks` 驱动 `dsh-hook --device` 收发与 `cloud-memory-mcp` stdio 9 工具及 `session_briefs` 命中；无 `DEEPSEEK_API_KEY` 未执行 headless 推理）及 Antigravity `2.43.1`（`language_server` 合同标识完好，`PreInvocation`/`Stop` 覆盖 `transcript.jsonl` 截断回落与直读 `transcript_full.jsonl`、工具循环去重、`thinking` 未泄漏、`mcp-bridge.py` stdio 9 工具命中 `session_briefs` 及停用保留无关组）。针对性回归：`node --test packages/dsh-plugin/test/plugin.test.js` **6 项通过**，Hub 7 个适配套件 **171 项通过、0 跳过**，`tests/test_onboarding_client.py` **61 项通过、3 项因 Windows 平台条件跳过**。未操作日常桌面 GUI，未执行 Windows Codex Desktop 实机或已登录桌面验收；`#78` 保持开放。

2026-12-27，[Mac 与新建虚拟机接续和重装](reviews/2026-12-27-vm-continuity.md)（[#79](https://github.com/Tsou92/Cloud-Memory-Hub/issues/79)，FR-01、FR-03～06、FR-09～11、FR-13）。两端 Claude Code 2.1.358 使用本地合成模型，20 组 100 次已有会话接续全部通过，计时上界最大 1.333 秒。独立配对补授权、断线后忘记／删除及重连再离线、Apple Silicon 正式包同版本重装补传各自通过。Hub 相关回归 386 项及探针负向与命令测试 10 项通过，固定上游 256 项通过、5 项跳过。双物理机尚未验证。

2026-12-27，[ARM64 受管更新与隔离负载](reviews/2026-12-27-arm64-updates.md)（[#80](https://github.com/Tsou92/Cloud-Memory-Hub/issues/80)，FR-04、FR-11、FR-13、ENG-01）。新建 Ubuntu ARM64 虚拟机完成 GHCR 匿名拉取、读写重启、故障候选自动回退及正式版间切换。更新、接纳、治理、配对及恢复相关 Hub 测试 83 项通过，Hub 全量 2,944 项通过、6 项跳过（含前述专项）。固定上游持久队列及受管恢复 243 项通过、5 项跳过。`make check` 的 260 项测试中 228 项通过、32 项跳过。实体 NAS 和持续至少 24 小时的结论需分别核验。

2026-12-26，多模态附件全生命周期验收与第二阶段本地 OCR／设计稿解析／PII 过滤／逐文件授权视觉提炼 [#86](https://github.com/Tsou92/Cloud-Memory-Hub/issues/86)（FR-07、FR-15）。先立 [ADR-0092](adr/0092-local-ocr-design-specs-and-opt-in-vision.md)（零上游补丁、零新增第三方依赖），新增 `media_privacy.py`、`media_ocr.py`、`media_vision.py` 并接线至 `media_text.py`、`source_capture.py`、`t3_source.py`、`host_sources.py` 与 `connector.py`。端到端验证中发现并修复 `governance_purge.py` 的既有误判：彻底删除首轮空对话快照时，`Purger._verify` 将固定空结构化信封 `{"records":[],"rendered":"","schema_version":1,"status":"complete"}` 作为跨库字节子串扫描，误命中其他保留首轮记录的 `cmh_event_chat_inputs` 行并返回 `503 governance_purge_residue`；现仅排除精确等于 `_EMPTY_CHAT_CAPTURE` 的空信封，保留全部非空内容字节检查及按 ID 物理删除验证。

- **实际执行结果**：
  - 全部 **14 个针对性 Hub 套件共 216 项通过、0 失败、0 跳过**（29.01s）：含新增 `test_attachment_lifecycle.py`（Claude Code base64 PDF 与 T3 Code 本地 Markdown 全链路：抽取与凭证／PII 脱敏、无原始字节入 `LocalOutbox`、真实 `ASGITransport` 上传与提炼、血缘追溯、`memories/search`、`history/search`、`history/get`、治理前冷三卷备份、忘记后自动检索排除与显式查阅保留、清游标去重／新空 outbox 同来源 409／换来源精确重传 409、彻底删除后 `404` 与全库零残余及目标 `cmh_event_chat_inputs` 行清除、恢复旧备份并清除进程内 Chroma 缓存后重启验证防复活与 `require_writes_ready()`）、新增 `test_media_ocr_design_and_vision.py`（5/5：凭证与 PII 校验位脱敏及无误伤、SVG/Excalidraw/Tokens/Sketch 解析与 XXE／路径穿越／专有二进制拒绝、栅格魔数／像素炸弹校验、可注入 OCR 与扫描件 PDF 缺引擎 fail-closed、**真实 macOS 离线 Apple Vision OCR 识别合成 PNG 与纯图像扫描件 PDF 并脱敏 OCR 空格邮箱**、双协议外部视觉逐文件授权／拒绝／撤销／过期／单次消费／篡改／不匹配／失败路径与 `vision-grant`／`vision-list`／`vision-revoke` CLI 权限边界），以及既有 12 个套件零修改通过（`test_media_text`、`test_media_guard`、`test_media_isolation`、`test_source_capture`、`test_t3_source`、`test_host_history_import`、`test_content_suppression`、`test_forgotten_history_recall`、`test_purge_history_recovery`、`test_backup_restore`、`test_purge_recovery`、`test_chat_graph`）。
  - `make format && make check` 全量门禁通过：`ruff format/check` 381 文件、`unittest` **220 项通过、32 项因 Windows/PowerShell 平台或专用环境条件跳过**、`check_repository` 与 `check_secrets` 通过，`git diff --check` 无异常，零个人绝对路径。
- **未覆盖项**：未调用真实付费云端视觉 API（外部视觉协议均使用 `httpx.MockTransport` 验证）；未在 Linux／Windows 实体机执行 `tesseract` OCR CLI 实测；未执行桌面 GUI 真实拖拽附件验收。已跳过／未执行项均未计为通过。

2026-12-26，复用归档、权限校验和离线 `HubConfig` 构造逻辑 [#77](https://github.com/Tsou92/Cloud-Memory-Hub/issues/77)（ENG-01）。在不改变既有协议、数据库表结构、错误码、权限语义与独立安装脚本零包依赖边界的前提下完成三组去重重构：将 `MAX_BYTES`、`encode`、`digest` 移入 `evidence_archive.py` 并扩展动态 `max_bytes`、自定义 `encoder`/`decoder` 与可选 `validate`（`reconcile_evidence.py` 原位再导出并保留测试对 `MAX_BYTES` 的热替换能力，`input_context.py` 复用建表／校验／读取／提交并保留索引与 `context_parents` 前置校验）；在 `remote_access.py` 新增 `PROJECT_ACCESS_PERMISSIONS` 与三个辅助函数（保留 `console_dashboard.py` 任一权限交集与 `transport.py`／`automatic_memory.py`／`remote_pairing.py` 全三项语义，`onboarding/connect.py` 保持纯标准库独立常量）；在 `config.py` 新增 `_read_credentials` 与 `HubConfig.for_offline` 收敛 `__main__.py`（3 处）、`backup_restore.py` 与 `backup_store.py` 五处离线配置构造。

- **实际执行结果**：
  - 重构前先新增特征契约测试 `apps/hub/tests/test_shared_refactor_contracts.py`（全部使用合成 `tmp_path`／`:memory:`），重构前 **23 项通过**；补充 `HubConfig.for_offline`、三个权限辅助函数与独立 `connect.py` 常量契约后，联同 18 个现有相关 Hub 回归套件（`test_reconcile_graph`、`test_input_context`、`test_chat_graph`、`test_memory_graph`、`test_profile_graph`、`test_output_lineage`、`test_console_dashboard`、`test_transport`、`test_device_automatic_memory`、`test_remote_pairing`、`test_remote_access`、`test_backup_store`、`test_backup_restore`、`test_backup_api`、`test_core_coverage_activation`、`test_diagnostic_maintenance`、`test_storage_lease`、`test_sqlite_cursor_lock_cleanup`）共 **406 项通过、0 失败、0 跳过**（另见固定上游 `hy_memory/coding/store.py` 139 条既有 `datetime.utcnow()` 弃用警告）。
  - `make format && make check` 全量门禁通过：`ruff format/check` 376 文件、`unittest` **220 项通过、32 项因 Windows/PowerShell 平台或专用环境条件跳过**（含 `test_onboarding_client.py`）、`check_repository` 与 `check_secrets` 通过，`git diff --check` 无异常， diff 中无个人绝对路径。
- **未执行项**：未执行 Hub／Core 全量回归（留待第 3 批合并提交 PR 前统一执行）；未执行 Windows 平台条件跳过用例，已跳过项未计为通过。

2026-12-26，管理后台、安装向导与核心文档中英文双语支持 [#85](https://github.com/Tsou92/Cloud-Memory-Hub/issues/85)（FR-12、ENG-01）。按 [ADR-0091](adr/0091-bilingual-console-wizard-and-docs.md) 落地零外部依赖的中英文（`zh-CN` / `en`）本地化：覆盖控制台全部共享组件／主视图／5 个设置页签与错误映射（通过 `localStorage["cmh_console_locale"]` 与 `cmh_lang` Cookie 同步持久化，不嗅探 `navigator.language`）、服务端 `/hub/login`（保持零 `<script>`）、`/hub/setup`（动态 CSP 哈希与 `#proof=` 保留）与 `/hub/connect`（仅内存切换、无 Cookie／存储／网络外联、动态 CSP 哈希准确）、安装向导 `scripts/setup_wizard.py`（`--lang` / `CMH_LANG`），以及 `AGENT_INSTALL.en.md` 与 `docs/en/{nas-installation,client-installation,proxy-and-network,troubleshooting}.md`（附互链切换栏，安装引导命令与中文文档逐字节一致）。

- **实际执行结果**：
  - 控制台 Vitest **15 文件 / 55 项通过**（含新增 `i18n.test.tsx` 7 项：词典键与 `{placeholder}` 对等、回退链、`localStorage` 与 `cmh_lang` Cookie 持久化、键盘切换、全视图与 5 个设置页签英文渲染、历史导入弹窗 8 项 `adapter_id` 保持原样、双语错误映射与窄屏抽屉／弹窗 `Escape`）及 `tsc -b && vite build` 生产构建通过。
  - Hub 针对性 pytest **16 项通过**（`test_web_i18n.py`、`test_boundary.py`、`test_initial_admin_web.py`、`test_login_recovery.py`、`test_onboarding_api.py`）。
  - `make check` 全量门禁通过：`ruff format/check` 375 文件、`unittest` **220 项通过、32 项因 Windows/PowerShell 平台或专用环境条件跳过**（覆盖 `test_bilingual_docs.py`、`test_setup_wizard.py`、`test_onboarding_commands.py` 含英文复制命令一致性校验）、`check_repository` 与 `check_secrets` 通过。
- **未执行项**：未在真实浏览器执行人工视觉点击验收，未在 Windows 实体机执行 PowerShell 引导测试（已跳过项未计为通过）。

2026-12-26，补齐 OpenCode、WorkBuddy、Hermes 与独立 Antigravity 历史导入 [#83](https://github.com/Tsou92/Cloud-Memory-Hub/issues/83)（FR-02、FR-08、FR-07、FR-10、FR-15）。按 [ADR-0090](adr/0090-four-host-history-import.md) 复用固定上游 `b7d9f0e` 解析、SQLite 只读访问、JSONL 断点与可见正文清洗原语（零上游补丁），新增 `host_sources.py` 并注册至 `source_capture.py`，共享 `media_text.py` 媒体检测与多宿主抽取，同步更新控制台能力文案与导入弹窗。全部验证仅使用 `tmp_path` 隔离合成样本，**未自动扫描或读取任何用户真实历史目录**：

- **历史导入（`history_import`）与安全边界**：`workbuddy`、`opencode`、`hermes`（`state.db` 与 `sessions/**/*.jsonl`）及独立 `antigravity`（优先 `transcript_full.jsonl`，无完整文件回退 `transcript.jsonl`，绝不采集 `thinking`，跳过 `tool_calls`、非 `DONE` 与截断记录）均通过显式授权、敏感目录／软链／未初始化／绑定不匹配拒绝、凭证脱敏（`<redacted-secret>` 且明文未落盘）、`max_messages=1` 重开续传、清游标幂等去重、跨项目隔离（含无关项目媒体不阻断）、ADR-0086 混合媒体隔离与可选文档抽取重放，以及忘记后同源修订（`409 governance_source_suppressed`）和新来源同正文（`409 governance_content_suppressed`）防复活验证。
- **增量采集（`incremental_capture`）**：与历史导入分批独立验证；覆盖 `opencode.db` 与 `hermes/state.db` 未 checkpoint 的 SQLite `-wal` 追加写入，以及 `workbuddy`、`hermes/sessions/*.jsonl` 与 `antigravity` 的追加写入与等长原地改写修订（`revision=2`），均仅采集新增／改写记录并标记 `capture_kind="incremental_capture"`。
- **实际执行结果**：Hub 针对性测试 **130 项通过**（`test_host_history_import.py`、`test_source_capture.py`、`test_dsh_source.py`、`test_t3_source.py`、`test_media_isolation.py`、`test_media_text.py`、`test_media_guard.py`、`test_antigravity_hook.py`）；格式化与注释调整后复跑 `test_host_history_import.py` **30 项通过**；固定上游隔离回归 **76 项通过、1 项跳过**（`test_workbuddy_parsing.py`、`test_workbuddy_boundary.py`、`test_secondary_source_adapters.py`）；控制台 **14 文件 / 48 项通过**且生产构建通过；`make check` 通过（`ruff format/check` 372 文件、全仓 `unittest` 213 项通过／32 项因平台或专用环境跳过、`check_repository` 与 `check_secrets` 通过）。未执行真实桌面端宿主日志实机导入（保留在 #78）。

2026-12-26，内部备份静态加密设计与控制台校验／演练状态展示 [#84](https://github.com/Tsou92/Cloud-Memory-Hub/issues/84)（FR-11、FR-13）。新增 [ADR-0089](adr/0089-internal-backup-encryption-and-verification-status.md) 评估四种密钥托管方案、轮换、兼容、密钥丢失与回退路径，明确当前维持 `host_volume_only`（未在 Hub 层加密内部 `/backups`）+ 默认离机加密导出 + 隔离演练；在 `backup_runtime` / `backup_maintenance` 记录脱敏 `<backup_root>/verification.json`（`0600`、原子写、无路径／口令／密钥），`/hub/v1/backups/status` 与控制台分开展示三类保护及下一步指引。已通过全部 8 个 Hub 备份测试套件 **207 项**（含加密导出→错误口令失败→正确口令演练→设备撤销后回滚保护闭环、权限放宽／篡改／软链 fail-closed 及零路径／口令泄露断言）、控制台 **14 文件 / 48 项**（含新增 `backups-settings.test.tsx`）与生产构建、`make check`（**245 项通过、32 项跳过**）；本项未做真实 NAS 磁盘加密或浏览器人工点击验收。

2026-12-26，依赖更新与仓库分支清理 [#76](https://github.com/Tsou92/Cloud-Memory-Hub/issues/76)（ENG-01）。

- **PR #57 合入**：核实 `actions/setup-node` `v7.2.0` 固定指向 commit `8fccf151e3ba8038c300f83b40c8fd1e94f9c5ce` 且仅改动 `.github/workflows/quality.yml` 两处引用；因 `main` 分支保护开启 `strict: true`，先同步主线至 `ef2eaa0` 并等待 8/8 CI 全绿（含 `quality (3.12)`、`quality (3.14)`、`DSH capture plugin`、`Administrator console`、`Agent setup` 三平台与 `runtime`），随后合并至 `main`（合并提交 `1f56405`）并自动删除远端分支。当前仓库无遗留打开的 PR。
- **依赖告警脱敏分流**：只读核查默认分支开放 Dependabot 告警共 **78 条**（`critical` 4、`high` 16、`medium` 28、`low` 30）：其中 `apps/hub/uv.lock`（pip / 运行时）55 条、`apps/console/pnpm-lock.yaml`（npm / 开发期）23 条。按 `SECURITY.md` 保持具体漏洞详情私密，不在仓库、提交或公开 Issue 中记录包名、编号、版本或利用方式；后续分流计划为运行时锁文件单独立项结合上游基线回归升级，前端开发依赖锁文件排期升级回归。
- **远端分支清理（7 个已确认合入 `main`，已删除）**：`codex/agent-diagnostic-status`（`ed4384e`，PR #59）、`codex/batch-01`（`d2a6b02`，PR #89）、`feat/console-custom-select`（`7dd398f`，PR #64）、`feat/recall-qa-and-p1-polish`（`0c19279`，PR #61）、`fix/bounded-lineage-read-and-detail-state`（`64a22e4`，PR #63）、`fix/continuity-and-grants`（`7b1342b`，PR #89）、`fix/resilient-blank-memory-reads`（`80f6721`，PR #62）。清理后远端仅保留 `origin/main`（`1f56405`）。
- **工作树清理（仅移除 2 个干净且已合入 `main` 的历史工作树，未使用 `--force`）**：`<codex-worktrees>/cmh-v0123-release`（`f77a892`，PR #56，无 `.local`）、`<codex-worktrees>/d3dc`（`d2c03f1`，PR #89，`.local` 仅含可重拉上游镜像）。
- **本地分支清理（10 个已确认合入 `main`，仅使用 `git branch -d`）**：`codex/batch-01`（`d2a6b02`）、`codex/continuity-quality`（`7b1342b`）、`codex/issue-69-continuity`（`4d48f5c`）、`codex/issue-70-antigravity`（`19992a6`）、`codex/issue-71-backup-commands`（`96df23c`）、`codex/issue-71-backup-refresh`（`0ae448c`）、`codex/issue-72-console-timing`（`6376b6d`）、`codex/issue-73-media-isolation`（`83d875b`）、`feat/recall-qa-and-p1-polish`（`0c19279`）、`codex/antigravity-full-transcript`（`d2c03f1`）。
- **保留清单、理由与恢复依据**：
  - `<main-repo>`（`main`）及 `<codex-worktrees>/a302`（当前活跃第 2 批工作树）：正在使用。
  - 活跃第 2 批分支：`codex/batch-02`、`codex/issue-74-admin-login`（`854c7ca`）、`codex/issue-75-docs-website-sync`（`d2ded1f`）、`codex/issue-81-decision-conflicts`（`5e5a1c5`）、`codex/issue-82-usage-cost-split`（`2a09da9`）、`codex/issue-76-deps-and-cleanup`。
  - `codex/recover-v0122-linux-asset`（`412e4bd`）：含未合入 `main` 的 1 个独有提交，保留。
  - `<codex-worktrees>/7209`（detached `8560087`）：已删除 `参赛分支` 的可恢复历史保留点，保留。
  - `<codex-worktrees>/6001`（detached `2436c92`）与 `<codex-worktrees>/cmh-agent-status`（连同 `codex/agent-diagnostic-status`，`ed4384e`）：提交已合入 `main`，但 `.local/` 含历史本地打包与调试缓存目录，防误删暂保留。
  - 4 个 T3 Code 托管工作树与分支（`<t3-worktrees>/t3-1ed3683d` `ea713e6`、`t3-7a9f6341` `27f43f6`、`t3-95dba90c` `09f3930`、`t3-cec4adba` `23b49b3`）：对应改动已分别经 PR #65 合入 `main`（`a25470d`、`0c449e9`、`637e4dd`、`8183358`），因目录由 T3 Code 托管暂保留。

2026-12-26，用量分项与「问记忆」审计 [#82](https://github.com/Tsou92/Cloud-Memory-Hub/issues/82)（FR-12、FR-14）。按 [ADR-0088](adr/0088-usage-cost-split-and-ask-audit.md) 复用固定上游 `model_request_audit` 表与解析逻辑，为 `collect` / `collect-watch` 标记 `capture_kind`（`content_digest` 忽略该字段以免升级重扫重复入队），新增 `AuditedAskTransport` 覆盖 JSON 与 SSE 流的正常完成、取消、重试与缺失用量且不保存任何正文，并将内置价格表与四家官方来源核对日期更新至 `2026-12-26`。Hub 针对性回归 67 项（`test_cost_report.py`、`test_console_qa.py`、`test_source_capture.py`、`test_t3_source.py`）与控制台 13 文件 45 项（含新增 `usage-settings.test.tsx`）及构建通过；未接入真实付费模型账号核对月度账单。

2026-12-26，控制台项目决定冲突审阅与裁决 [#81](https://github.com/Tsou92/Cloud-Memory-Hub/issues/81)（FR-09、FR-10、FR-11、FR-12、ENG-01）。按 [ADR-0087](adr/0087-decision-conflict-adjudication.md) 复用 ADR-0083 证据与作用域，在 `remote-access.sqlite3` 增加 `cmh_decision_resolutions` 与不可变变更历史表，并接入 `Purger` 物理清除与忘记脱敏。Hub 回归 275 项（含新增 `test_decision_conflicts.py`、`test_project_state.py`、`test_session_history.py` 与 240 项 `test_continuity_quality.py`）与控制台 43 项（含新增 `decision-conflicts.test.tsx`）及构建均通过。另在 Mac 宿主机与新建的隔离 Ubuntu 24.04 ARM64 虚拟机（`cmh-conflicts`，无共享目录、无 SSH 代理转发）经临时 Hub 完成双端联调：Mac 与虚拟机分别写入竞争决定，虚拟机确认待确认冲突；管理员登录后采纳虚拟机结论，虚拟机立即读回已确认结论且仍可追溯 Mac 原文；Mac 追加第三项竞争决定后，虚拟机读回自动重开冲突；测试结束后虚拟机已关机。未修改日常 NAS 或真实浏览器人工点击验收。

2026-12-26，路线图、发布计划与中英文官网对齐 [#75](https://github.com/Tsou92/Cloud-Memory-Hub/issues/75)（ENG-01）。核对 GitHub 正式发行版 `v0.1.30`（`5754fbd`，11 个附件及 `linux/amd64` + `linux/arm64` 镜像归档）、8 个语种 README、`AGENT_INSTALL.md` 与引导脚本，均固定为 `v0.1.30`；同步更新 [release-artifacts.md](release-artifacts.md)、[release-plan.md](release-plan.md) 与 [roadmap.md](roadmap.md)，明确区分已发布 `v0.1.30` 制品与 `main` 未发布开发进展。独立官网仓库 `Memory-Hub-Website` 新建分支 `website-v0130` 同步 4 个中英文页面与 `README.md`：通过 JS 语法检查、12 项单元测试、HTML 唯一 ID／单 H1／SVG 符号／跨页锚点校验、4 条安装命令与主仓 README 逐字节比对，以及 17 条 GitHub／Release／raw 链接 HTTP 200／206 实测。本次仅完成本地校验，线上官网 `https://memoryhub.tsounas.cn` 实测仍为 `v0.1.29`，未执行 Vercel 生产发布或浏览器视觉验收。

2026-12-26，管理员登录限速与旧版认证迁移 [#74](https://github.com/Tsou92/Cloud-Memory-Hub/issues/74)（FR-07、FR-12、ENG-01）。在 [ADR-0067](adr/0067-administrator-credential-change.md) 明确直连来源 60 秒 20 次与全实例 60 秒 100 次限速、忽略转发头、可选停用旧版管理员 Bearer 及 `--restore-admin-bearer` 回退流程。Mac 宿主机与新建的隔离 Ubuntu 24.04 ARM64 虚拟机（不同来源地址，经 SSH 反向转发连接同一临时 Hub）验证了单来源触发 429 与 `Retry-After: 60` 时另一来源仍可登录、改密停用旧版 Bearer 后旧浏览器会话立即失效且新密码可重新登录，以及已配对设备不受影响。Hub 管理员与边界回归 33 项、控制台 41 项及构建、固定上游 `test_ui_session_api.py` 9 项通过／5 项跳过、`make check` 通过（245 项通过、32 项平台或环境跳过）。未修改日常 NAS 或真实管理员配置。

2026-12-26，首批控制台及来源回归（FR-07、FR-08、FR-12、FR-13、FR-15、ENG-01）。[备份页 #71](backup-and-recovery.md) 使用独立 Compose 卷验证，列表刷新导致版本消失时须重新选择。控制台另覆盖清单请求失败、空列表和复制状态切换。[来源隔离 #73](adr/0086-isolate-unsupported-media.md) 使用四种合成来源和另一台新建虚拟机，未使用日常数据。

[控制台时序 #72](https://github.com/Tsou92/Cloud-Memory-Hub/issues/72) 在 Node 24 下用两个测试进程对照主线 `3f5d9e5` 和修复前分支 `96df23c`。记忆详情与设备配对两项正常响应时各连续三轮通过，在临时副本将对应响应延迟 1.25 秒后，均连续三轮超过默认的一秒查询期限。改为先同步实际请求和响应，再验证界面。原断言和超时不变，正常、延迟各三轮通过，完整套件四进程三轮、串行一轮均为 40 项通过。对照确认了测试的时间窗口，未确定历史 CI 的具体机器负载。

2026-12-26，Antigravity 转写兼容 [#70](https://github.com/Tsou92/Cloud-Memory-Hub/issues/70)（FR-02、FR-03、FR-05、FR-07）。Mac 上以合成的设备钩子事件分别读取 `transcript.jsonl` 和 `transcript_full.jsonl`，经临时 Hub 接纳。新建的 Ubuntu 24.04 ARM64 虚拟机用独立凭证和连接器 CLI，经 SSH 反向转发读取同一项目的摘要和分页 Markdown。两种文件均能读回提问及最终回复，未出现合成的思考字段。初次探针误用了摘要字段名且只取一页，按 `record_id` 和 `next_cursor` 修正后通过。Hub 相关测试 87 项和固定上游可见采集测试 22 项通过。此项未验证已登录的 Antigravity 桌面或双物理机。

2026-12-26，[接续与恢复集成 #69](https://github.com/Tsou92/Cloud-Memory-Hub/issues/69)，产品代码截至 `6719d2e`。对应 FR-01、FR-03～06、FR-09～11、FR-13、ENG-01。下列结果来自一台 Apple Silicon Mac 上的隔离测试。各项有重叠，不能累加为独立用例数。

- 在实际凭证过滤和会话摘要路径中，省略号被规范化为三个点，旧实现会把未完成的更正当作决定。授权版本和项目治理序号交错到达时，旧实现也可能放行过期缓存。修复前五个用例失败，修复后 `test_project_state.py` 与 `test_read_cache.py` 共 48 项通过，含两种到达顺序、撤销项目、日志冲突、缓存重开和合法版本号。
- `make check-continuity` 的 240 项合成评测通过。`make check-stability CMH_STABILITY_ROUNDS=300` 验证 2,402 个事件和 1,200 次会话读取，读取 P95 为 28.9 毫秒。此数字仅覆盖单机短时测试。
- `make probe-automatic-session-handoff` 使用 Claude Code 2.1.358、两个原生会话、临时 Hub 和回环模型替身，五轮对话验证已有会话读回、项目更正和原文。跨进程的会话历史、来源、合并、记忆版本和追溯五项探针通过。启用临时 LaunchAgent 的服务测试 30 项通过，加载可选存储依赖的记忆来源测试 28 项通过。
- 控制台类型检查、31 项测试和生产构建通过。DSH 插件合同测试 6 项通过。已登录桌面、两台物理机的 60 秒目标、真实容器升级回退和长时负载分别见[路线图](roadmap.md)的 F-01～03。

2026-12-14 离线读取与可恢复运行（FR-04、FR-06、FR-10、FR-11、FR-13、ENG-01）。[验证记录](reviews/2026-12-14-recovery.md)覆盖治理后断网重读、空队列守护进程、三卷恢复演练、升级进程中断和 SQLite 并发读写。双机验证暂停。

2026-12-14 项目近况、接续质量与决定冲突（FR-01、FR-03～07、FR-09～11、ENG-01）。[开发分支验证记录](reviews/2026-12-14-continuity.md)分别列出合成场景、原生 CLI、跨主机隔离测试及未完成的已登录双机验收。

设备级自动记忆（FR-01、FR-02、FR-03、FR-05、FR-07、FR-08、FR-12、FR-13）。实施与验收按[ADR-0082](adr/0082-device-automatic-memory.md)推进。用独立设备凭证、普通目录和真实 Git 工作树验证归属，两端以随机合成值验证新会话与已有会话的回答前读回，再核对离线重放、项目隔离、旧配置升级和回退。

2026-12-08 DeepSeek Harness 新机接入。使用 macOS 桌面包自带的 DSH 0.2.2-rc.5 命令，把候选客户端插件装进全新的隔离 Profile。原生 headless 会话在普通目录将合成提问和最终回复写入测试 Hub。新会话和已有会话的模型替身均在回答前收到已接纳的合成值。另通过宿主实际调用 MCP 的近期记忆工具，核对授权空间和分页结果。独立复测确认未初始化的 Desktop Profile 会拒绝安装，设备配对保留至同一链接重试。已登录桌面界面的实际对话另行验收。

2026-12-08 Antigravity 新机接入。校验并启动官方 Apple Silicon 和 Windows x64 CLI 1.5.25。在隔离 Windows 虚拟机识别默认路径中的官方 CLI。候选客户端用真实 PowerShell 钩子接收合成事件，验证中文和 Emoji 的 UTF-8 往返、最终回复提取和上下文注入格式。原生测试复现了提升权限时转写文件归令牌默认所有者的情况，修正后可读取该转写，硬链接和继承权限的私有文件继续被拒绝。隔离 Hub 回归另覆盖工作树、空白会话和真实回执。已登录 Antigravity 宿主的完整对话仍待验收。

2026-12-04 设备级用户钩子。真机在单台 macOS 以两个独立设备凭证和两份临时宿主配置运行 Claude Code 2.1.336 与 Codex CLI 0.173.0-alpha.4.1。真实 Hub 与两个回环模型替身验证 Codex 新会话第一问接收到 Claude 的合成值，以及已打开的 Claude 会话下一问收到 Codex 新回答的上下文。Codex 在隔离探针中允许执行测试钩子。真实 HTTP 回归另含 Git 工作树、未授权仓库、空白会话、撤销来源后的队列继续交付和客户端停用。Codex 桌面、两台物理设备和 Windows 留作独立验收。

2026-12-04 桌面包内置 Codex App Server 与 OpenCode。使用 macOS 上已安装桌面包的 App Server 0.173.0-alpha.4.1，通过原生钩子清单确认两个用户级钩子，再在隔离配置中用宿主配置接口信任对应哈希。两个设备凭证经真实 Hub 验证新会话首问与已有会话下一问，使用回环模型替身，均约 0.8 秒。另运行 OpenCode 2.2.6 的两个隔离原生服务，在未绑定的普通目录确认用户提问和最终回答回执，接收会话首问读回合成值约 4.5 秒。桌面图形界面和跨物理设备耗时单独验收。

2026-12-04 WorkBuddy 用户级自动记忆。运行已安装 WorkBuddy 5.11.3 桌面包内置的插件安装器和原生会话运行时。两个隔离配置保留其他插件状态，使用独立设备凭证和回环模型替身。在未绑定的普通目录核对用户提问与最终回复的真实 Hub 回执，接收端新会话首问读回合成值约 3.2 秒。停用接收端插件后，另开会话验证未注入旧上下文。另有 36 项固定上游可见轮次和采集授权回归通过。

2026-12-05 Hermes 设备级会话。两个隔离 Hermes 用户配置启用已安装的用户级插件，用独立设备凭证、未绑定的普通目录、真实 Hub 与回环模型替身完成自动采集。发送端提问和最终回复均取得 Hub 回执，接收端新会话首问读回合成值约 8.9 秒。插件启用使用 Hermes 的常规配置项。

2026-12-06 普通目录中的已有会话。分别运行原生 OpenCode、Hermes 和 WorkBuddy，先在接收端完成一轮对话，再让同一 Hub 的另一设备写入新的合成值。三个接收端均沿用原会话，模型替身在下一轮的输入中观测到新值，最终回答分别在约 0.73、1.21 和 2.02 秒后送达。每组测试使用不同设备凭证与隔离配置，发送端的提问和最终回复均取得回执。WorkBuddy 停用后的新会话也验证了召回停止。

2026-12-06 macOS 原生会话的归属和隔离。Claude Code 分别在仓库和普通目录写入不同的合成值。桌面包内置的 Codex App Server 在主仓库和工作树的首问读到项目值，在普通目录和未传入工作目录的空白会话读到个人值，在另一个已授权的仓库收不到上述两个值。核对了五个 Codex 会话的实际模型输入，以及各自空间里的提问和最终回复回执。两个宿主使用隔离配置和不同设备凭证，模型使用回环替身。

2026-12-06 macOS 单次配对多宿主。使用 `bc0cda3` 的 macOS 安装包和全新的隔离配置，执行「自动检测本机 Agent」。同一次邀请配置了 Claude Code、Codex、OpenCode、Hermes 和 WorkBuddy。Hub 只有一份设备身份和设备级授权，Claude Code 与 Codex 均写入两个用户级钩子，Codex 状态为待宿主信任。

2026-12-06 Antigravity 设备级适配。隔离配置下的自动检测识别了 Mac 上的官方 Antigravity App。使用按官方合同生成的钩子事件和真实隔离 Hub，验证用户级配置安装、提问及最终回复回执、工作树首问读回、空白会话隔离和原项目钩子优先。官方 macOS CLI 1.5.25 在隔离环境完成 ACP 初始化，创建会话需要登录。已登录宿主的自动采集和实际模型输入仍待实测。见 [Antigravity 钩子文档](https://antigravity.google/docs/hooks/)。

2026-12-05 旧配对升级与回退（FR-02、FR-03、FR-05、FR-07、FR-12、FR-13）。下载并校验 GitHub 正式 `v0.1.22` 客户端，在隔离目录运行其中的 Hub 和安装器。原配对通过 Claude Code 2.1.336 的项目钩子上传一轮合成会话。关闭旧 Hub 后，用 `e9fec05` 候选客户端中的 Hub 打开同一份数据，读回旧会话并对原设备开启自动记忆。原凭证、客户端配置和项目钩子文件保持逐字节一致。普通目录和原项目分别取得回执，只有对应空间能读取各自内容。测试 Hub 对客户端请求暂时返回 503 时，Claude Code 完成一轮问答，本地队列保留两条记录。关闭用户级钩子后恢复连接，后台交付进程将两条记录各补传一次，队列归零。原项目继续采集，旧会话仍可读。模型使用回环替身，后台交付由隔离进程运行。

2026-12-05 补传诊断（FR-05、FR-12）。用上述隔离实例对照持久队列的接纳时间，确认补传成功后管理页沿用了上一轮的回执状态。新增后台交付回归使用真实 Hub HTTP、同一设备的两个 Agent 和连接器 `watch` 命令。恢复上传后确认后台把上报待传从 2 更新至 0，只有收到回执的 Agent 更新确认时间。另用 `b9442cf` 的 macOS 候选包和 Claude Code 2.1.336 重跑旧版升级及回退，验证真实后台补传推进回执状态。停用状态、最近钩子和召回保留原值。

2026-12-06 使用 `facaa39` 和 `56683ea` 的 macOS 安装包复跑正式 `v0.1.22` 旧配对升级与回退。原项目钩子及历史继续可用。Hub 临时返回 503 时，两条新记录保存在本机。恢复后后台各交付一次，回执诊断随之更新。

2026-12-05 Windows x64 首装恢复。Windows 11 虚拟机使用实际 Python 3.12.13 复现了旧超时机制退出安装器后仍留有 `pip` 子进程。更新后，两项 Windows 原生回归通过，验证用户私有文件的访问控制，以及安装超时后子进程停止写入和同位置重试。GitHub Windows 发行门禁增加了这两项回归。

同一虚拟机完成了设备配对、Windows 候选包校验，并从安装记录归档了上次中断的目录。虚拟机显示试用许可已过期，随后在依赖安装阶段自动关机。Windows 完整一键首装、接收端首问读回和 Codex 登录后的图形界面仍需目标环境实测。从 `e9fec05` 构建的 macOS arm64 和 Windows x64 本地候选包均完成清单与哈希校验。

新建的 Windows Server 2025 x64 虚拟机通过首次启动检查，未预装 Docker 或 Python。官方运行时下载完成，`b9442cf` 候选包通过校验。Apple Silicon 上的 x64 模拟器运行标准依赖安装时达到 20 分钟上限。Windows 稳定版发行门禁改为运行设备接入所用的安装器和相同的超时机制，并检查安装再次可被接入流程识别。

同一虚拟机用单独校验的依赖准备 `831897e` 候选包。四个客户端入口均可启动，原生 SQLite 验证了首次建队列、立即重命名和旧队列备份升级。Windows 上完成真实 Hub 配对，Codex 桌面包内置 App Server 识别并信任了用户级钩子。带回环代理的客户端直接调用从 Hub 读回 Mac 写入的合成值。App Server 的原始钩子在模拟环境中触发了执行超时，完整会话读回仍在验收中。

2026-12-06 Windows x64 Codex 桌面运行时。使用 `9adf370` 候选包和单独校验的依赖，在 Windows Server 2025 x64 虚拟机配对真实 Hub。Mac 的 Claude Code 与 Windows 桌面包内置的 Codex App Server 使用不同设备凭证和回环模型替身。Codex 在普通目录的新会话首问读回合成值耗时 21.12 秒，已打开会话下一问耗时 19.72 秒。计时从 Mac 一轮回答结束到 Windows 最终回复送达 App Server 客户端。核对模型输入与服务端回执，两轮提问和回答均已接纳。Windows 完整一键首装与登录后的桌面界面仍待验收。

Windows 后台补传在同一虚拟机使用隔离 Hub 和两条合成记录实测。原 20 秒计划任务注册上限触发超时。诊断中延长观察上限后，原生计划任务在 32.56 秒完成注册并启动。重连时两条记录分别取得唯一持久回执，后台上报的队列归零。

候选 `62651c8` 复现 Windows 首次配对时的计划任务冷启动。接入进程在一次带计时的复测中于 43.83 秒完成任务注册，随后再次验证新会话首问和已有会话下一问分别于 18.61 秒和 18.56 秒读回，四条 Windows 会话记录均取得回执。独立断网测试也核对了补传后的两条唯一回执和本地空队列。

候选 `facaa39` 在 Windows Server x64 虚拟机中再次通过 Codex 桌面包内置 App Server 验证。采用设备接入流程识别到的实际客户端安装路径，新会话首问和已有会话下一问分别于 20.62 秒及 20.81 秒读回。Mac 与 Windows 各轮的提问和最终回答均取得持久回执。模型使用回环替身。

同一候选的 Windows 补传任务用 `pythonw.exe` 运行，系统进程检查未发现该任务的前台窗口。切断 Hub 连接后，用两条合成钩子事件验证本地持久队列。重连时无需再发消息或手动启动任务，两条记录各收到一次持久回执，本地与 Hub 上报的待传数量均为 0，Hub 的最近回执时间已更新。

Windows 标准冷安装曾在依赖检查和安装记录均成功写入后返回失败。独立重跑确认了 CP1252 输出环境，回归测试在同一编码下复现了中文成功提示的编码错误。`56683ea` 将安装器标准输出和错误输出设为 UTF-8，并验证中文安装路径能随成功结果完整输出。

在同一 Windows x64 虚拟机的全新测试配置中，用 `56683ea` 候选包、原生 Windows 作业和标准安装器复验。依赖从本地锁定镜像供给，子进程的默认输出编码为 CP1252。安装器用时 555.72 秒并返回成功，随后相同接入入口识别并复用了这份安装，安装记录无待完成的尝试。

Windows 网页接入还复现了另一处旧代码页错误。设备授权和 MCP 配置成功后，向导捕获 `cloud-memory-setup automation --help` 时遇到中文输出失败。`bc0cda3` 修复了该命令的编码。在原生 Windows 管道的 CP1252 环境中，原客户端复现错误，修复后保留完整中文帮助并成功退出。将隔离 Hub 页面生成的「自动检测本机 Agent」命令交给系统 PowerShell 执行，验证服务端签发一份自动记忆授权，复用已安装客户端，并安装 Codex 的两个用户级钩子。此项验证使用已准备的官方 Python 运行时和本地候选包。

继续在全新 Windows 测试配置中清除 Python 输出编码覆盖后重跑 `bc0cda3` 标准安装。默认 CP1252 管道下，安装器用时 757.81 秒成功退出，独立复验确认安装清单和复用路径有效、没有待完成的安装记录，`automation --help` 仍完整输出中文。官方 Codex MSIX 也已在虚拟机完成系统注册，接入检测能在 `PATH` 中无 `codex` 时识别该桌面包。已登录图形界面的会话行为仍待实测。

Windows 未预装 Python 的网页接入复现了运行时目录所有者、系统架构读取和原生进度输出三处错误。Windows PowerShell 5.1 回归覆盖当前账户私有目录、旧脚本留下的空目录恢复、WOW64 本机架构，以及进度输出和退出码。系统 PowerShell 运行隔离 Hub 生成的「自动检测本机 Agent」命令，从官方来源下载并保留了用户私有 Python 运行时，复用事先校验的 Windows 候选包。命令用时 129 秒并成功退出。Hub 登记了一份设备级授权，Windows 下生成了 Codex 的两个用户级钩子。这次用预装候选包验证无 Python 的启动路径，独立冷安装使用的是锁定的本地依赖镜像。

Windows 网页接入首次完成时，Hub 尚未收到安装状态。0.65 秒请求延迟可在真实 Hub 上复现该结果。安装和停用状态请求现使用独立的 3 秒预算，在同一延迟下验证两种状态均能呈现。从虚拟机复用同次配对，运行更新后的状态上报代码，Hub 记录了 Codex 已安装。会话钩子的诊断请求依然使用 0.4 秒预算。

同次 Windows 接入曾留下已注册但尚未运行的后台任务。任务计划程序返回了省略计算机名的账户名，该账户解析后与安装用户具有同一 SID。用修复后的代码模拟首次 PowerShell 调用超时，在原生 Windows 上复用并启动同一个任务，核对仅有一棵 `pythonw.exe` 补传进程树，所有相关进程均无前台窗口。

2026-12-04 接纳趋势诊断入口（FR-02、FR-03、FR-07、FR-12）。用合成历史补传与随后零接纳的数据，验证总览注明按 Hub 接纳日期计入，并在近期无接纳时进入当前项目的接入诊断。收到新记录或断开全部 Agent 来源后撤下入口。Chrome 在 1366 px 和 390 px 下连接隔离 Hub，验证柱状图、跳转与横向布局。合成钩子另验证绑定目录接纳输入，独立工作目录在读取凭证前被拒绝。见 [ADR-0066](adr/0066-reference-dashboard.md)。

2026-12-04 上游并发采样回归（ENG-01）。GitHub 上游测试在对比进程内全部活动数据库的读取计数时失败。本地以其他数据库的池淘汰复现了总计下降、目标数据库实际读数增加。补丁 `0062-soak-test-pool-accounting.patch`改为比较同一目标库的前后计数，并检查采样结果包含这些计数。两项回归保留真实读写负载和原有时限。

2026-12-04 官网 Windows NAS 首装（FR-01、FR-02、FR-03、FR-12、ENG-01）。全新 Windows 11 24H2 x64 虚拟机使用系统 PowerShell 5.1 和 OpenSSH，未安装 Docker 或 Python。旧官网命令让发行脚本的 UTF-8 BOM 进入 PowerShell 解析器。修正解码后，Windows 从正式官网读取命令，对空 Docker NAS 通过预检并取消，NAS 保持无安装目录、无容器。再次执行并确认后，测试 NAS 运行 v0.1.21 且容器达到 `healthy`。将隔离实例切到匹配测试证书的域名后，Windows 验证了 HTTPS 证书，`/healthz` 返回 `ok`，管理页返回 HTTP 200。见 [ADR-0080](adr/0080-clean-first-run.md)。

2026-12-04 Hermes 终端插件与接入诊断（FR-01、FR-02、FR-03、FR-05、FR-07、FR-12）。在两个隔离 Hermes v0.23.6 配置和 Linux Docker Hub 上验证项目绑定，发送端真实钩子上传用户提示和最终回答，接收端在保持打开的终端会话下一轮读回动态测试码。模型使用本地替身。未绑定目录不产生 Hub 记录。另用独立配置验证 `hermes plugins enable cloud-memory-hub` 保存了启用状态。Chrome 验证无配对、缺回执、缺接收端、读回确认和重新生成测试码的状态，320 px 下全页无横向溢出。见 [ADR-0069](adr/0069-automatic-session-handoff.md)。

2026-12-04 NAS 正式制品升级（FR-11、FR-12、FR-13）。真实 NAS 上的隔离 Docker Compose 实例使用管理员更新接口从 v0.1.19 升到 v0.1.21。两份旧测试凭据可读取原回执并提交新会话，升级前的原文可打开。按约 0.3 秒间隔采样，授权接口连续不可用约 9.1 秒。日常 Hub 容器身份和重启次数保持一致。见 [ADR-0081](adr/0081-managed-release-updates.md)。

2026-12-04 Agent 卡片诊断状态（FR-02、FR-03、FR-07、FR-12）。真实 Chrome 上连接隔离 Docker Hub，使用合成会话验收缺回执、回执匹配、指定接收来源、用户确认读回和刷新后保留状态。从卡片重测会选中对应来源，320 px 窄屏无横向滚动。前端回归覆盖两端授权版本变化后各自重新验证，以及浏览器仅保存结果。此次 Chrome 验收使用合成回执，真实宿主读回见上述 Hermes 接续验证。见 [ADR-0066](adr/0066-reference-dashboard.md)。

2026-12-03 项目总览设备计数（FR-03、FR-12）。在隔离 Linux Docker Hub 内用 v0.1.21 创建 6 份合成 Agent 授权。候选版读取同一数据卷，以 Chrome 把授权归到 3 台电脑，桌面和 390 px 窄屏总览均显示 3 台设备、6 个来源。以 v0.1.21 再次启动时，6 份原凭据仍可读取会话配置。回归覆盖断开来源、撤销授权和修改归属。本轮未在实际 NAS 部署。见 [ADR-0066](adr/0066-reference-dashboard.md)。

2026-12-03 OpenCode 项目插件（FR-01、FR-02、FR-03、FR-05、FR-07、FR-08、FR-12）。用 OpenCode 2.2.6 的两个隔离客户端目录和 Linux Docker Hub 验证发送端真实钩子采集用户提示与最终回答，以及接收端同一已打开会话下一轮自动读到接续码。模型使用本地测试替身。项目安装测试覆盖同名插件冲突、重复安装和保留其他插件；客户端 wheel 包含插件资源。见 [ADR-0069](adr/0069-automatic-session-handoff.md)。

2026-12-03 项目首页最近交接（FR-01、FR-05、FR-10、FR-12）。回归覆盖当前项目按 Hub 接纳顺序取最新有效交接、大量更新的普通会话和其他项目的交接均不干扰选择、已忘记交接自动跳过、读取期间治理变化拒绝返回，以及首页各项直接打开对应原文。在 v0.1.20 Linux 容器内加载候选后端和前端，用真实 Chromium 在 1280 px 和 390 px 验证三项均到达对应原文。见 [ADR-0049](adr/0049-mvp-agent-access-and-handoff.md)。

2026-12-03 Windows NAS 首装向导（FR-01、FR-02、FR-03、FR-12、ENG-01）。PowerShell 7 回归覆盖缺少 OpenSSH 时在下载前停止、预检失败后重试、修改 NAS 后重新预检、成功后主动确认安装和预检后取消。全新 Windows 11 24H2 x64 虚拟机使用系统 PowerShell 5.1 和 OpenSSH，未安装 Docker 或 Python，向导自动准备临时 CPython。连接空 Docker 数据目录的 Ubuntu 虚拟 NAS 后取消，NAS 未创建安装目录、容器或卷。正式部署时测试宿主内存不足，Windows 虚拟机退出。重启同一台 Windows 虚拟机后重跑向导，利用 NAS 留下的安装状态完成官方发行版 v0.1.20 部署，容器达到 `healthy`。Windows 对修正主机名后的测试证书验证证书链，以尽力模式检查吊销状态，实测 HTTPS `/healthz` 返回 `ok`，管理页响应 HTTP 200。macOS 独立探测结果一致。见 [ADR-0080](adr/0080-clean-first-run.md)。

2026-12-03 首次接续检查（FR-01、FR-02、FR-07、FR-12）。控制台回归验证旧会话、其他来源、助手内容和历史导入均不能满足本次钩子回执，重新生成测试码会结束前一次检查。用两台独立的 Apple Silicon macOS 虚拟机、同项目的真实 Hub、Claude Code 和 Codex CLI 验证网页生成测试码、接受钩子上传、Codex 已有会话下一轮收到测试码及用户确认。模型端使用本地测试替身。真实浏览器在 390 px 下复测通过。见 [ADR-0080](adr/0080-clean-first-run.md)。

2026-11-30 后台更新和回退（FR-11、FR-12、FR-13、ENG-01）。检查正式发行版、管理员发起和状态恢复，验证准备失败时原服务继续处理请求，以及候选改写数据副本后启动失败时原镜像、原卷和实例身份恢复。`make check-container` 和发行流水线包含隔离 Compose 演练。见 [ADR-0081](adr/0081-managed-release-updates.md) 和[验收记录](reviews/2026-11-30-managed-release-updates.md)。

2026-11-30 干净系统首装（FR-01、FR-02、FR-03、FR-07、FR-12、ENG-01）：分别验收本机 Docker 和 NAS 两条部署路径。Apple Silicon Mac 预览包应在去掉系统 Python、Git、curl 和 tar 的环境中运行。Docker 缺失、引擎不可用、异常 SSH、预检不部署、回环首台配对和续跑使用隔离数据验证。全新系统真实 Docker 安装和真实 Agent 下一轮接续独立记录。见 [ADR-0080](adr/0080-clean-first-run.md) 与 [预览验收记录](reviews/2026-11-30-clean-first-run.md)。

正式首装制品复用上述流程。验收新增 ZIP 的源码、启动器、下载标签和双重摘要绑定，使用 v0.1.18 的下载合同回归升级兼容。接入页以对应来源的可见会话回执更新状态，测试配对、上传、来源隔离和用户确认；真实 Agent 下一轮读回在独立项目中验收。NAS 更新沿用 [ADR-0081](adr/0081-managed-release-updates.md) 的隔离项目，测量服务切换时间，核对旧授权和原数据读回。

2026-11-24 T3 Code / Antigravity 适配（FR-01、FR-02、FR-03、FR-05、FR-07、FR-12、ENG-01）：新增 `antigravity` 适配器（别名 `t3-code`），覆盖 `antigravity-hook`（`PreInvocation` 召回注入与工具循环防重、`Stop` 安全读取当前轮 `transcript.jsonl`/`transcript_full.jsonl` 最终回复）、`client_setup` 合并 `.agents/hooks.json`、`connect.py` 写入 `~/.gemini/config/mcp_config.json` 与 `~/.gemini/config/skills/` 并提供无凭证 `mcp-stdio` 桥接，以及控制台/引导页 `T3 Code (Antigravity)` 入口；同日补充 `t3-code` 统一线程采集器（[source_capture](adr/0079-t3code-unified-source-capture.md)），覆盖 `~/.t3/userdata/statev2.sqlite` + `-wal` 的跨 Provider（`codex`/`claudeAgent`/`antigravity`）与 worktree 历史导入和流式增量采集。真实 T3 Code 客户端多轮实测另列待验，见 [ADR-0078](adr/0078-t3code-antigravity-capture.md) 与 [ADR-0079](adr/0079-t3code-unified-source-capture.md)。

2026-11-19 DSH 历史导入（FR-08、FR-14、FR-15）：新增 `deepseek-harness` 来源，读取 `~/.dsh/sessions/<编码 cwd>/session-*/session.v3.jsonl.zstd`；按会话头 `cwd` 绑定项目、`id` 作为会话，映射 `user/message`、`assistant/message`（文本 + 工具调用）与 `tool/result`，跳过插件消息、推理和未知事件。zstd 流按解压后的记录序号续读；含图片等不支持媒体的会话保持 fail-closed。见 [ADR-0077](adr/0077-dsh-history-import.md)。

2026-11-19 备份导出加密（FR-11、FR-13、ENG-01）：`backup_maintenance export` 新增可选 `--encrypt`，使用 scrypt + 分块 AES-256-GCM 生成认证加密的 `.cmh.tar.enc`；`inspect`／`import`／`restore` 自动识别并要求同一口令。内部 `/backups` 版本仍为明文。测试覆盖往返、错误口令、篡改、截断、1 MiB 块边界与真实备份导出后 `unpack_backup`。设计见 [ADR-0076](adr/0076-encrypted-backup-export.md)。

2026-11-19 本地附件文本抽取（FR-08、FR-14、FR-15）：source 配置新增 `media_text_extraction`（默认关闭）；PDF 文本层与 `text/plain`／`text/markdown` 在来源设备本地抽取、过滤后作为普通文本入库，原始附件字节不进入 Hub；图片、扫描件、加密 PDF 与 Office 文档仍拒绝。媒体守卫同步补上 `input_image`、`input_file`、`input_audio`、`input_video` 与 `image_url`／`file_url`／`file_data` 的结构性拒绝。设计与边界见 [ADR-0075](adr/0075-multimodal-attachments.md)。

2026-11-18 独立管理后台重构（FR-01、FR-03、FR-07、FR-09、FR-10、FR-12、FR-13、FR-14、ENG-01）：自有前端包 `apps/console` 复用全部现有 `/hub/v1/*` 与受控 `/api/v1/*` 接口及本地幂等状态机，新增查询参数路由同步、主从记忆编辑、右侧原文／引用抽屉、治理模态框、实时流式问答、设备管理主视图及备份版本命令自动填充，并统一 `/hub/login` 与 `/hub/setup` 页面样式与 CSP 约束；补充桌面端侧栏收起／展开与窄屏抽屉遮罩隔离的回归测试，防止遮罩元素进入桌面 CSS Grid 流。设计见 [ADR-0074](adr/0074-standalone-console-redesign.md) 和 [DESIGN](../DESIGN.md)。

2026-11-11 首装与管理员设置（FR-01～03、FR-07、FR-12、ENG-01）：验证从空卷部署、首台自动配对、项目授权、NAS 和电脑的下载回退、正常对话自动接续。管理员设置验证首次证明与初始密码校验、原子改密、旧证明重放拒绝、重启后的新密码登录及旧实例兼容。见[首装验收](reviews/2026-11-11-first-install.md)和 [ADR-0071](adr/0071-initial-admin-setup.md)。

2026-11-11 自动会话接续（FR-01～05、FR-07、FR-08、FR-12）：用 `make probe-automatic-session-handoff` 验证普通对话自动采集、另一会话先读摘要后按需读 Markdown、已有会话下一轮更新。合成契约还覆盖同项目限定、原文修订、忘记／删除、长文续页和安装复用。实际宿主及发行边界见[自动接续验收](reviews/2026-11-11-automatic-session-handoff.md)。

2026-11-12 用户后台界面更新（FR-12、ENG-01）：补丁 0047 原样接入用户副本的布局与交互，后端为历史原文补充 Hub 接纳时间；容器前端 388 项与真实后端浏览器检查见[合并验收记录](reviews/2026-11-12-admin-ui-refresh.md)。

2026-11-11 用户后台样式合并（FR-12、ENG-01）：按独立编辑副本基线核对并复用现有网页，补丁 0044 覆盖文档滚动、表单、按钮和设置菜单的样式兼容；桌面浏览器与 390px 窄屏检查范围见[合并验收记录](reviews/2026-11-11-user-console-style-merge.md)。

2026-11-11 代理环境接入（FR-02、FR-03、FR-07、FR-12、ENG-01）：补充环境／直接线路、无凭证探测、代理必需、双路失败、HTTP 回环不外发、写请求不重放、安装脚本两层下载及精确规则恢复验证，见 [ADR-0068](adr/0068-proxy-aware-agent-onboarding.md) 和[修复记录](reviews/2026-11-11-proxy-aware-onboarding.md)。

2026-11-11 管理员凭证修改（FR-07、FR-12、ENG-01）：验收覆盖当前凭证再认证、精确同源、请求预算、限速、并发轮换、私有文件写入失败、旧凭证与全部旧会话失效、新凭证重启后有效、派生请求的动态凭证过滤，以及设置表单的校验与错误恢复。设计见 [ADR-0067](adr/0067-administrator-credential-change.md)；实际执行结果在完成验证后记录，不计为 v0.1.3 已有能力。

2026-11-10 当前主线补充：按 [ADR-0065](adr/0065-one-link-remote-agent-onboarding.md)，
主体运行在 NAS Docker；电脑默认使用一次性链接、一条命令或 Agent 安装指令添加轻量
远程 MCP／Skill，无需另装图形 App。旧 JSON、stdio 与采集连接器保留为高级入口；
远程 MCP 不提供本机离线队列。用户已要求后台视觉风格后续再调整，本轮仅处理必要功能、
接入体验、状态与错误恢复，不以新增视觉方案扩大验收范围。

本轮分项结果：网页 17 个文件、339 项测试及类型检查／构建通过；轻量配置器独立
标准库测试 34 项通过。独立审查确认并修复了提案生成与计划保存间的配置并发覆盖，以及
公开 `curl | sh` 命令下载失败却返回成功的问题，确定性复测保留用户新修改，并核对完整
下载失败命令返回非零且不执行。PowerShell 与缺 Python 环境的对应 CI 仍须单独验证，
不能将平台跳过计作通过。分组证据及真实宿主边界见
[一次性接入记录](reviews/2026-11-10-one-link-onboarding.md)，关联 FR-01、FR-02、
FR-03、FR-05、FR-06、FR-07、FR-12、ENG-01。本轮完整回归暴露的启动顺序及错误传播问题已修复，定向 45 项通过，完整复验进行中；
尚无最终发布绿灯，以下旧验证记录保留原时点与路径边界。

最新远程 CI：`e4d3fb0` 的[运行 42778272106](https://github.com/Tsou92/Cloud-Memory-Hub/actions/runs/42778272106)
两项 quality 通过；Hub 2,163 项通过、6 项跳过、1 项失败，失败发生在 HNSW `length.bin`
残留扫描。本地固定 Linux 镜像已复现原文字节位于预分配未使用区；新扫描只排除完整布局
验证通过的未用区，已用区、跨边界及未知布局仍须失败。CI 没有保留原文件，不能声称已验证
原 CI 的残留偏移。分类修正、原始失败和已接受限制见
[HNSW 扫描记录](reviews/2026-11-10-hnsw-residue-scan.md)；它不代表磁盘物理擦除完成，
也不替代本轮最终目标版本的完整远程门禁。

2026-11-10 首次网页使用与新手上手：独立空卷实例实际完成网页登录、项目／设备创建、
下载配对与 preview.4 客户端导入、合成模型自动列表和连接测试、网页备份、双项目摘录
问答与普通忘记。补丁 0035／0036 的 306 项网页测试、固定 Linux Docker web-tests、
类型检查、构建及真实桌面／390 像素浏览器复验通过；细节与合成边界见
[首次网页记录](reviews/2026-11-10-browser-first-use.md)。当前真实 Codex 桌面对话也完成
preview.4 Skill／CLI 与独立 MCP 进程的接续读回，非原生 MCP 热加载，见
[客户端记录](reviews/2026-11-10-self-service-clients.md)。最终发行镜像与远程 CI 仍单独验证。

2026-11-10 Linux 来源授权补充：真实远程 CI 暴露目录 inode 复用，NAS 原镜像重现失败；
补丁 0034 增加根目录创建时间与授权对象身份绑定，并保留旧授权的明确确认要求。
最终源码覆盖层在 NAS 的 166 项定向测试和同卷跨容器重开通过，2 项原有文件级测试跳过。
设计、原始失败与最终完整门禁状态见[来源目录授权记录](reviews/2026-11-10-source-root-generation.md)，
关联 FR-07、FR-08、ENG-01，不代表最终镜像或远程 CI 已通过。

2026-11-10 冷环境与候选客户端补充：首次真实 GitHub CI 暴露 Core runner 加载未打补丁的 SDK，原始失败、保留原测试集的修复和复测结果见[冷环境 CI 记录](reviews/2026-11-10-cold-core-ci.md)，关联 ENG-01。干净源码 `c872037` 的 preview.4 安装包在两台 arm64 Mac 完成真实 MCP 原文／交接共享 6 项与撤销后 4 项检查，关联 FR-01、FR-02、FR-04、FR-12；[客户端记录](reviews/2026-11-10-self-service-clients.md)保留原 shim 安装失败与修复证据。双机 MCP 成功不代替模型自主调用、自动采集或登录重启。

2026-11-10 受控备份恢复补充 NAS 真机证据：固定镜像源码 `ae9cb2e` 的正常恢复 11 项与单次真实 `SIGKILL` 中断恢复 7 项阶段检查通过，关联 FR-11、FR-13、ENG-01 及 R3-02／R3-03。覆盖空三卷导入后的非空业务／身份／配置读回、历史回滚保留较新普通忘记和设备撤销、损坏归档拒绝，以及复制途中实际杀进程后的启动／备份拒绝和保护版本空卷恢复。独立项目事件始终保留为 `pending`，不计作模型提炼成功；两组隔离资源均已清理。镜像、步骤、保护性拒绝和未覆盖断电／硬盘故障的边界见[NAS 恢复演练记录](backup-and-recovery.md#nas-恢复演练记录)，不代替最终发行制品或两机宿主验收。

2026-11-10 MVP 主线新增通用 Agent 入口验证：`test_agent_access.py` 使用真实 Hub HTTP 验证跨设备接纳原文、项目隔离、过滤和交接；`test_agent_mcp.py` 使用官方 MCP 客户端与真实子进程验证初始化、工具调用、两设备立即读取、完整交接及安全错误。关联 FR-01、FR-02、FR-03、FR-05、FR-07、FR-12；设计见 [ADR-0049](adr/0049-mvp-agent-access-and-handoff.md)，使用方式见[Agent 接入](agent-access.md)。单机双设备身份不代表两台 Mac 或两个真实宿主已完成验收。

2026-11-10 四域覆盖增加 `test_core_records.py`、`test_core_file_inventory.py`、`test_core_file_execution.py` 及 `test_core_coverage_capability.py`、`test_core_coverage_store.py`、`test_core_coverage_binding.py`、`test_core_coverage_activation.py`；原文件安装探针增加真实停服激活、Core 原生严格输出、跨进程四域恢复及无授权正文拒绝。实际旧镜像还需对激活前对照可读、对新能力精确拒绝并保持文件/数据库不变。关联 FR-10、FR-11、ENG-01，当前实测与未完成范围见[记录](reviews/2026-11-10-core-file-coverage.md)及[ADR-0047](adr/0047-core-file-coverage-and-physical-authority.md)。

2026-11-10 正式恢复接线继续增加 `test_execution_binding.py`、`test_repair_source_rules.py`、`test_authority_execution_binding.py`、`test_diagnostic_requests.py`、`test_diagnostic_review.py`、`test_core_diagnostic_maintenance.py` 及 `make probe-core-diagnostic-maintenance`；原文件安装探针增加真实 PTY 签署与新进程重试。关联 FR-10、FR-11、ENG-01，当前边界和证据见[记录](reviews/2026-11-10-runtime-binding-and-core-maintenance.md)与[ADR-0046](adr/0046-governance-runtime-and-output-coverage.md)。完整运行门槛和输出域仍须继续接通。

状态：完整产品用例尚未通过。工程工具、认证边界、凭证存储、Core 集成和容器验证结果单独记入[运行时记录](reviews/2026-10-22-runtime.md)，不能代替六入口与 NAS 真机验收。

## 需求追踪

2026-11-10 发行诊断补充（FR-07、FR-12、ENG-01）：补丁 `0041-raw-search-failure-diagnostics.patch` 复用现有 `test_raw_search_without_model.py`，仅在原文检索状态断言失败时展示 `state`、`paths`、`total_ms`、`truncated`。查询、断言条件和时间预算保持原样；失败渲染检查使用合成样例，确认不输出正文、身份编号或凭证。这是定位 Linux 失败的观测信息，不代表检索问题已修复或运行时回归已全部通过。

2026-11-10 导入测试启动同步补充（FR-08、ENG-01）：提交 `434cfca` 的 [push 检查](https://github.com/Tsou92/Cloud-Memory-Hub/actions/runs/42843951929)全部通过；同一源码的 [PR 检查](https://github.com/Tsou92/Cloud-Memory-Hub/actions/runs/42844585492)在三个导入调度用例中将尚未启动的任务判为失败。原文检索用例在两次检查中均通过，但此前未定因的失败仍保留，不能称为已修复。导入测试原先以 20／40 次 `sleep(0)` 推定后台线程已经完成启动；这不构成就绪证明。补丁 `0042-import-supervisor-test-readiness.patch` 只让三例等待各自适配器真实进入扫描，保留并发门、RUNNING、冻结、取消等待者与最终 COMPLETED 断言，产品调度代码及请求预算不变。本地负对照仅延后首次后台读取 45 次协作让出：原三例均失败，补丁后三例通过，完整测试文件 12 项通过；完整 Linux 回归及正式镜像验收仍须以补丁后的实际结果为准。

| 编号 | 需求来源 | 核心验收 | 验证层次 |
| --- | --- | --- | --- |
| FR-01 | 需求 §1、§6 | 跨设备任务接续；背景、决策、进度与下一步有来源 | 质量评测＋真机 |
| FR-02 | §2 | 统一双向读写；额外的参考适配器无需改核心 | 契约＋端到端 |
| FR-03 | §3 | 全局偏好共享、项目默认隔离、明确跨项目请求 | 权限单元＋集成 |
| FR-04 | §4 | 正常联网，本轮结束至另一端可用不超过 60 秒 | 性能＋两机真测 |
| FR-05 | §4 | 已开对话的下一轮使用新记忆，无需重开 | 六入口真机 |
| FR-06 | §4 | 离线可读可记；重连自动补传、重复与冲突可控 | 故障注入＋真机 |
| FR-07 | §5、§10 | 文字／附件凭证在任何出站请求前被排除 | 隐私样例＋出站截获 |
| FR-08 | §6 | 两机历史全量导入、重复导入幂等、来源可查 | 集成＋负载 |
| FR-09 | §6 | 长期保存；明确纠正优先，未决冲突可见 | 治理单元＋集成 |
| FR-10 | §6 | 忘记与彻底删除行为不同，所有派生内容受约束 | 状态机＋集成 |
| FR-11 | §6、§8 | 重连、重导入和旧备份恢复都不自动复活 | 恢复演练＋故障注入 |
| FR-12 | §7 | 网页与 Agent 均可搜索、追溯、治理和查看同步 | UI／MCP 端到端 |
| FR-13 | §8 | 自动版本备份、回滚、完整导入导出 | 真实存储恢复演练 |
| FR-14 | §9 | 网络可达；初次导入与日常模型用量分开统计 | 网络验证＋账目核对 |
| FR-15 | §10 | 图片、PDF、附件、设计稿有效信息可检索追溯 | 解析契约＋质量评测 |
| ENG-01 | §13 | 上游来源／测试保留、增量补丁有据、可复现构建 | PR 审查＋CI |

## 数据流和失败覆盖

```text
授权来源
  ├─ 不允许／已撤销 -> 拒绝，无内容出站
  └─ 读取 -> 解析／过滤
       ├─ 失败／无法判定 -> 本地隔离
       └─ 安全事件 -> 本地队列
            ├─ 离线 -> 缓存可用、队列保留
            └─ 发送 -> 认证／项目／删除状态检查
                 ├─ 不允许 -> 拒绝或抑制，审计不含正文
                 └─ 幂等落库 -> 确认游标 -> 提炼任务
                      ├─ 崩溃／重试 -> 不丢失、不重复发布
                      ├─ 模型异常 -> 可见失败、保留可重试状态
                      └─ 治理核验 -> 发布 -> 他端缓存／检索
                           ├─ 宿主不支持自动注入 -> 明示部分支持
                           └─ 下一轮注入 -> 来源与实际回答核验

忘记／删除 -> 各存储和队列清理／抑制 -> 离线重连／导入／恢复 -> 防复活检查
```

不能用纯模拟替代模型质量或实际宿主行为，也不能让昂贵模型调用成为普通单元测试的必需条件。CI 使用合成数据、隔离存储和受控模型替身；真实模型与客户端在专门验证阶段执行并记录成本。

## 关键实验

2026-11-03 普通记忆合并来源新增 test_memory_evidence.py、test_memory_graph.py 和 make probe-memory-graph，覆盖跨会话原地更新的历史版本、真实来源、方向性范围、故障补档、兼容性和预算；关联 FR-08、FR-09、FR-10、FR-11、FR-12，见[安装与 NAS 记录](reviews/2026-11-03-memory-lineage.md)。完整输入覆盖和删除执行仍待完成。

2026-10-30 普通聊天历史增加 `test_chat_history_capture.py` 和 `make probe-chat-history`，覆盖真实选择窗口、跨节点片段／姓名来源、不可变快照、故障／预算、SDK 持久结果重开及幂等重放，关联 FR-08、FR-09、FR-10、FR-11；见[SDK 验证](reviews/2026-10-30-chat-history.md)。随后增加 `test_chat_graph.py` 和 `make probe-chat-graph`，核验原文对应、权限边界、事务补档与预览方向；见[Hub 接线记录](reviews/2026-10-30-chat-lineage.md)。其他聊天输入和删除执行仍待完成。

2026-10-29 编程链观察增加 `test_chain_inventory.py` 并扩展 `probe_input_context.py`，覆盖真实轮次、线程、跨项目隔离、方向性范围及缺失证明拒绝，关联 FR-08、FR-09、FR-10、FR-11；见[验证记录](reviews/2026-10-29-chain-inventory.md)。

2026-10-29 合并输入增加 `test_reconcile_input_capture.py` 和 `make probe-reconcile-inputs`，覆盖实际候选快照、历史摘要／细节继承、异常／超限、并发隔离及 SDK 结果重开，关联 FR-08、FR-09、FR-10、FR-11；见[验证记录](reviews/2026-10-29-reconcile-inputs.md)。

2026-10-30 来源标记增加 `test_record_origins.py` 和 `make probe-record-origins`，覆盖同 ID 多轮写入、不可变来源、原生写入时间／文本归一化、直接修改清除标记及旧写入检测，关联 FR-08、FR-09、FR-10、FR-11；见[验证记录](reviews/2026-10-30-record-origins.md)。来源标记尚不等于完整 Hub 来源图。

2026-10-29 历史输入追溯新增 `test_sdk_context_capture.py`、`test_input_context.py` 和 `probe_input_context.py`，关联 FR-02、FR-08、FR-09、FR-10、FR-11。实际窗口、链提交、原子保存、跨域拒绝和跨进程来源读取的证据与剩余范围见[验证记录](reviews/2026-10-29-input-context.md)。

1. **上游基线**：固定提交和 SDK；保存原有测试名称、命令、版本、退出状态及失败归因。先测原版，再测补丁，区分既有失败和回归。
2. **真实下一轮**：在目标 B 预先打开会话；来源 A 产生合成项目事实；从完成时间 t0 到 B 可检索 t1，再在同步后的 B 下一轮核验实际注入版本和回答。保存脱敏证据。不得仅测一次 MCP 调用。
3. **时效与争用**：记录 t1−t0 的分位数和最大值，以及下一轮是否使用新版本。覆盖无积压、全量导入同时进行、模型限流、大附件、NAS 重启和真实网络。任何超过 60 秒的样例明确报告；阈值例外不可自行加入需求。
4. **同步状态机**：两端同时修订、响应丢失、重复消息、乱序、时钟偏移、游标损坏、设备撤销，检查来源和用户纠正优先规则。
5. **隐私**：合成密码、API 密钥、Cookie、私钥，放入正文、工具参数、日志、PDF 文本和图片；截获所有 Hub 出站请求及重试路径，验证不含原始凭证。无法解析的附件必须隔离。
6. **删除／恢复**：忘记后重导入、删除后离线旧端回连、恢复旧快照、索引重建、备份文件清理；测试最新删除记录丢失时禁止自动恢复召回。
7. **安装和升级**：已有 hooks／MCP 配置共存、用户编辑、卸载、升级失败回滚。任何安装操作先在隔离配置中验证，不直接改日常环境。
8. **恢复完整性**：在非生产数据上执行备份、破坏、恢复，比对证据、派生记忆、项目、权限、删除状态及引用；包含中途断电模拟、磁盘满及不兼容格式。

## 证据模板

每次实验记录：关联需求、代码提交、操作系统与应用版本、数据规模、网络条件、步骤、期望／实际结果、时间与模型用量、脱敏证据位置、未通过项和复测条件。

真机表初始全部为“未测”。CLI 的测试结果不能替代桌面入口，单机不能替代两机，公开文档不能替代运行证据。

## 当前工程检查

2026-11-10 副作用观察增加 `test_sdk_write_effect_observation.py` 与 `make probe-write-effects`：原生非空写入、业务结果遗漏的旧节点/画像、批量部分写、异常/取消、结果重开/重放、请求隔离、旧结果及字节预算。它只验证观察记录，不作为完整副作用证书。`test_purge_diagnostic_recovery.py`、`test_purge_history_recovery.py` 和治理安装探针补齐同请求诊断表首次/重试/仅缓存恢复、独立 history 恢复及无关行保留，关联 FR-10、FR-11、ENG-01。设计边界见 [ADR-0039](adr/0039-sdk-write-effect-observation.md) 和 [ADR-0035 补充](adr/0035-purge-cache-recovery.md)。

同日诊断后台写入增加 `test_diagnostic_write_quiescence.py`、`test_diagnostic_search_admission.py` 与 `make probe-diagnostic-quiescence`：真实 HTTP 删除等待 JSONL/trace、取消/超时后的重试、无关记录保留、签名操作不重复、搜索并发与关闭等待、空启动不创建原生存储。原生回归另覆盖 SQL 线程已运行后超时/取消、跨 loop 派发、异常消费、暂停租约和关闭失败重试。安装探针与 pytest 共用场景；模型提炼/embedding 为合成替身，真实 SDK/存储/HTTP 参与。关联 FR-10、FR-11、ENG-01，见 [ADR-0040](adr/0040-diagnostic-write-quiescence.md)。既有文件清理与所有副作用证明不由这些测试替代。

严格诊断输出新增 `test_diagnostic_content.py` 与 `make probe-diagnostic-content`：直接 SQLite/JSONL 保留计数与规范请求身份，SDK/Core 文件、第三方日志、坏输出流、实际 Uvicorn HTTP 500、CLI 启动错误及 debug 切换均不输出合成正文；调用者仅由 logger 持有的 FileHandler 仍保留对象和文件描述符。旧正文缓存恢复测试改用独立 legacy 子进程的原生 emitter，Hub 持续 strict，不把新元数据伪装成旧正文；省略两诊断表清理的负对照必须失败。原 HTTP 等待探针改用确切请求 ID 定位阻塞 I/O，并实际验证业务原文和记忆正文保留。关联 FR-10、FR-11、ENG-01，合同见 [ADR-0041](adr/0041-strict-diagnostic-content-policy.md)。

旧文件范围前置检查新增 `test_diagnostic_selectors.py`、`test_diagnostic_records.py`、`test_diagnostic_inventory.py`、`test_diagnostic_inventory_probe.py` 与 `make probe-diagnostic-inventory`：真实已接纳任务的无行写入证明、精确物理行 grants、原生三种旧格式及 strict 元数据、实际共根和分根布局、未选/读取/未知拒绝、路径/预算/并发变化、完整数据库与文件字节不变。关联 FR-10、FR-11、ENG-01，见 [ADR-0042](adr/0042-diagnostic-file-governance.md) 与[本步记录](reviews/2026-11-10-diagnostic-inventory.md)。这是只读前置检查，尚未接通物理清理、签名范围预览和恢复完成条件。

物理执行组件新增只读 Authority/Admissions/Ingest、精确确认、ExecutionStore2、实际文件替换、真实 handler gate 与停服 CLI 测试，以及 `make probe-diagnostic-file-execution`。覆盖原样/旧进度恢复、新 strict 尾行、正常轮转、真实进程中断、逐文件替换失败、阶段文件损坏、迁移提交间隙及实际旧制品 capability 拒绝。关联 FR-10、FR-11、ENG-01，见 [ADR-0043](adr/0043-diagnostic-physical-execution.md) 与[本步记录](reviews/2026-11-10-diagnostic-file-execution.md)。独立组件测试不得作为公开执行接口或全部副作用域完成证据。

运行时恢复隔离新增 `test_governance_recovery_fence.py`、`test_governance_fault_boundary.py`，并扩展既有 `probe_governance_execution.py`：真实已完成删除重试失败、精确恢复原生记录、正常 worker 排空、资源退出及取消竞争、许可不消耗、Core 正文与流式输出隔离、完整恢复再开放。关联 FR-10、FR-11、ENG-01，见 [ADR-0044](adr/0044-governance-runtime-recovery-fence.md) 与[验证记录](reviews/2026-11-10-runtime-recovery-fence.md)。

联合文件恢复新增 `test_diagnostic_recovery_graph.py`、`test_cleanup_contributors.py`、`test_diagnostic_recovery_files.py`、`test_diagnostic_legacy_preview.py`，扩展原 `probe_diagnostic_file_execution.py` 的多 repair、中断与跨进程重放。覆盖真实主链图、冻结授权、跨 scope 共根、全部旧 stage 先证明、旧格式与维护入口兼容；文件 verified 不等于主 purge complete。关联 FR-10、FR-11、ENG-01，见 [ADR-0045](adr/0045-diagnostic-recovery-graph.md) 和[验证记录](reviews/2026-11-10-diagnostic-recovery.md)。

2026-11-07 治理执行增加 test_governance_execution.py 和 make probe-governance-execution，关联 FR-09、FR-10、FR-11、FR-12。覆盖忘记的范围、抑制、幂等、崩溃续做和篡改拒绝，彻底删除的逐字节核验、无关数据保留、中断续做与恢复旧数据后重新清理；已知 HNSW 预分配缺口单独固定。见 [ADR-0032](adr/0032-governance-execution.md) 与[验证记录](reviews/2026-11-07-governance-execution.md)。

2026-11-09 稳定来源屏蔽补充：上述治理测试和跨进程探针新增原文删除后新修订被拒绝、队列未新增任务、恢复旧业务数据后规则仍有效、旧操作兼容和屏蔽行缺失拒绝。关联 FR-10、FR-11；设计与验收边界见 [ADR-0033](adr/0033-durable-source-suppression.md)。

2026-11-09 删除缓存恢复增加 test_purge_recovery.py，并扩展原中断测试和跨进程探针：原文已清除仍可定位 SDK 结果，后续输入快照的缓存副本同步清除，仅恢复旧缓存也重放，启动与后台恢复串行；关联 FR-10、FR-11，见 [ADR-0035](adr/0035-purge-cache-recovery.md) 和[验证记录](reviews/2026-11-09-purge-cache-recovery.md)。在途队列的 8 个预期失败继续单列，不计通过。

同日后续 [内容及任务协调验证](reviews/2026-11-09-content-quiescence.md) 新增内容规则/真实治理、底层 Drain 和 Hub 生命周期测试；G-B 两项已验证修复，预期失败减为 6 项。跨进程治理探针增加换来源与全部 ID、混合消息整事件拒绝，另有独立安装队列合同探针；各自的模拟范围和未完成清扫边界单列。

2026-11-10 在途执行增加 `test_governance_inflight.py`、`test_governance_inflight_integration.py`、`test_inflight_execution_recovery.py`、`test_purge_legacy_targets.py`、`test_purge_request_budget.py` 和 `make probe-inflight-governance`，关联 FR-10、FR-11、ENG-01。原 G-A/G-C 六个预期失败转为实际成功断言；新增非空 SDK 对照、同意图恢复、旧终态兼容、累计正文预算和独立进程仅队列恢复。当前证据及未覆盖旧／已许可任务的限制见[在途执行记录](reviews/2026-11-10-inflight-execution.md)。

同轮覆盖审计补充 `test_reaped_queue_vacuum_recovery.py`，固定已清理标记但未压缩的 Core 恢复：逻辑不存在仍须清理 SQLite 旧页，不以 `present=False` 跳过。旧治理安装探针修正初始化多余 pending 夹具，并核验同项目修订真实取消与合法的终态正文回收。

同日治理请求重试与实体恢复增加 `test_governance_request_identity.py`、`test_entity_inventory_guard.py`，并扩展安装治理探针的来源修订和同 UUID 重试验证。关联 FR-10、FR-11、ENG-01；请求冲突、日志前后中断、旧操作兼容、实体开关关闭后残留以及旧 planned/completed 操作恢复边界见[本轮记录](reviews/2026-11-09-governance-retry-and-entities.md)。

同轮补充 `test_forget_recovery.py` 9 项与 `test_productivity_forget_guard.py` 20 项：真实旧业务恢复后的下一轮 SDK 提炼输入不再使用已忘记普通原文；生产力范围暂不能停止内部合并输入，须在新执行、重试及旧操作恢复时明确拒绝。安装探针分别覆盖实体副本、生产力拒绝和跨进程组合恢复；保护性拒绝不计作 FR-10 完整能力通过。

2026-11-09 组合探针继续写入时发现 Chroma 日志最高序号/未消费删除丢失，新增 `test_chroma_purge_sequence.py`、`test_chroma_delete_replay.py`、`test_chroma_governance.py`，共 16 项通过；关联 FR-10、FR-11、ENG-01。实际 Core/SDK 读回、1000 节点跨进程索引重放、旧损坏状态拒绝、映射/集合/事务/预算及独立审查范围见[验证记录](reviews/2026-11-09-chroma-purge-sequence.md)。

2026-11-03 基础画像增加 test_profile_evidence.py 和 make probe-profile-evidence，关联 FR-08、FR-09、FR-10、FR-11、FR-12。覆盖原生差异/迁移、实际旧输入冻结、部分副作用、取消/故障/预算、结构化 KV 摘要、Chroma 空身份格式，以及只有画像产出的 SDK 跨进程持久结果与禁止写入重放。见 [ADR-0028](adr/0028-basic-profile-evidence.md) 和[验证记录](reviews/2026-11-03-profile-evidence.md)；尚不等于 Hub 画像来源图或删除闭环。

后续 Hub 接线新增 test_profile_archive.py、test_profile_graph.py 和 make probe-profile-graph，验证同作用域跨 Agent 的独立产出索引、原始来源、当前画像来源校验、事务中断/无重写补档与隔离；普通合并快照同时补齐本次聊天历史父边，避免遗漏快照中的派生内容。见 [ADR-0029](adr/0029-basic-profile-lineage.md) 和[记录](reviews/2026-11-03-profile-lineage.md)。不据此宣称完整输入时序、安全删除或恢复已完成。

2026-11-04 派生任务生命周期增加 test_derived_task_lifecycle.py 和 make probe-derived-lifecycle，关联 FR-02、FR-04、FR-10、FR-11、ENG-01。覆盖会话摘要与图投影的正常／失败／提前返回、重复取消、请求隔离、实际 SDK 回执和维护屏障、跨进程重开与禁止重新提炼的重放。生命周期收尾不等于摘要输入来源或删除范围已完整，见 [ADR-0030](adr/0030-derived-task-lifecycle.md) 与[记录](reviews/2026-11-04-derived-lifecycle.md)。

`make check` 运行仓库工具的格式和静态检查、门禁行为测试、文档相对链接检查、禁止入库路径检查、detect-secrets 扫描以及 Git 空白检查。凭证扫描禁止联网验证候选凭证，检测输出只显示文件位置和类型。

该扫描只覆盖当前 Git 跟踪文件及未忽略的新文件，不是历史提交扫描或运行时凭证过滤。公开发布前另做完整 Git 历史与制品扫描。早期记录时远程 CI 尚未运行；后续实际结果见本文开头，不能由本机通过推定最终远程 CI 已通过。

2026-10-30 输入来源图增加 `test_reconcile_graph.py` 和 `make probe-reconcile-graph`，覆盖原文、精确类型产出与快照的同事务存档，连续更新／事实历史的阶段关系、无未来来源、自引用／循环防护及完成任务补核对；关联 FR-08、FR-09、FR-10、FR-11，见[验证记录](reviews/2026-10-30-reconcile-graph.md)。
