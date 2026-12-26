# ADR-0090：OpenCode、WorkBuddy、Hermes 与独立 Antigravity 历史导入

- 状态：已采纳（2026-12-26）
- 关联需求：FR-02、FR-08、FR-07、FR-10、FR-15
- 关联 Issue：#83

## 背景

在 #83 之前，`source_capture.py` 仅注册了 `claude-code`、`codex`、`deepseek-harness` 与 `t3-code` 四个内置历史导入适配器；`opencode`、`workbuddy`、`hermes` 与独立 `antigravity` 仅有实时钩子／插件接入能力。用户要求按通用来源合同补齐这四类宿主的显式授权历史导入与增量采集，同时保持：

1. 复用固定上游 `b7d9f0e`（`one_memory.imports.*`），不新增上游补丁。
2. 禁止自动扫描用户真实目录，仅接受显式 `source_root` 与精确 `workspace`。
3. 遵循 [ADR-0086](0086-isolate-unsupported-media.md) 隔离不支持的媒体附件，避免混合消息阻断后续文本。
4. 明确区分初次历史导入（`history_import`）与增量采集（`incremental_capture`）。

## 上游复用评估与缺口

| 宿主 (`adapter_id`) | 本地存储格式 | 固定上游 `b7d9f0e` 复用内容 | Hub 层补齐的缺口 |
| --- | --- | --- | --- |
| `workbuddy` | 会话 `.jsonl` + 同目录／根目录 `*.meta.json`（工作区映射） | 直接复用 `create_workbuddy_adapter`（含延迟目录索引、压缩摘要及内部记录过滤） | 包裹 `_guarded_adapter` 实现 ADR-0086 媒体隔离；扩展 `media_text.rewrite_record_media` 处理列表型 `content` 与 `message.content` |
| `opencode` | `opencode.db`（`message`、`part`、`session` 表及可选 `-wal`） | 复用 `OPENCODE_DESCRIPTOR`、`_has_columns`、`_row_checkpoint`、`_validated_row_checkpoint`、`_checkpoint_anchor`、`_json_object`、`_timestamp_value`、`_message_parts`、`open_sqlite_readonly`、`to_evidence`、`touched_cursor` | 上游缺少 `suffixes`、`file_predicate`、`read_listed`、`ScanCursorTouch`、WAL 变更感知、解析前 `WorkspaceMismatchSkip`；且上游 SQL `type IN ('text','tool')` 会静默丢弃媒体 part。Hub `OpenCodeHistoryAdapter` 查询全部 `part` 行，在解析前过滤无关项目，并对 `document`／`file` 及其他媒体执行整条隔离或可选本地 `data:` base64 文档抽取 |
| `hermes` | 混合根目录：`state.db`（`messages`／`sessions` 表及可选 `-wal`）与 `sessions/**/*.jsonl` | 复用 `HERMES_DESCRIPTOR`、`_is_hermes_target`、`parse_hermes_rollout_record`、`_columns`、`_row_checkpoint`、`_written_by`、`_tool_calls_text`、`read_jsonl`、`open_sqlite_readonly`、`to_evidence`、`touched_cursor` | 上游缺少 `suffixes`、`file_predicate`、`read_listed`、`ScanCursorTouch`、混合目录按文件后缀区分 SQLite WAL 与 JSONL 原地改写、`state.db` 的 `checkpoint_anchor`、解析前 `WorkspaceMismatchSkip` 与媒体隔离。Hub `HermesHistoryAdapter` 补齐上述能力并将 `RawReadFailure` 显式转为 `ScanFailure` 停止在失败位置 |
| `antigravity`（独立版） | `<conversation>/.system_generated/logs/transcript_full.jsonl`（优先）或 `transcript.jsonl`，可选 `metadata.json` | 复用 `JsonlSourceAdapter`、`ParsedMessage`、`ParsedSkip`、`strip_injected_memory`、`strip_host_wrappers`、`is_host_generated_user_turn`、`AuthorizedSourceRoot` | 上游无独立 Antigravity 解析器。Hub 新增 `create_antigravity_adapter`：同目录存在常规非软链 `transcript_full.jsonl` 时跳过 `transcript.jsonl`；仅读取 `USER_INPUT` 与终态 `DONE` 且无 `tool_calls` 的 `PLANNER_RESPONSE`；**绝不读取 `thinking` 字段**；跳过 `truncated_fields` 含 `"content"` 的截断记录（`report_issue=False`，不触发媒体延迟重放）；缺失 `cwd`／`workspace`／`workspacePath`／`workspacePaths` 或 `metadata.json` 时保持 `workspace=None`，由 `source_capture.py` 按 `workspace_mismatch` fail-closed 跳过 |

## 关键设计与边界决策

1. **共享媒体检测与避免循环引用**：将 `is_media_block` 与 `reject_unsupported_media` 迁移至 `media_text.py`，`source_capture.py` 保留薄包装器兼容既有测试，`host_sources.py` 仅依赖 `media_text.py`。
2. **混合目录的 SQLite WAL 与原地改写检测**：`source_capture._capture_listing` 按具体文件后缀（`.sqlite`、`.sqlite3`、`.db`）判定 `file_is_sqlite`，避免 `hermes` 等混合根目录误将 `.jsonl` 当作 SQLite 而漏掉等长原地改写检测，或对 `.jsonl` 探测不存在的 `-wal`。
3. **Antigravity 截断记录处理**：`truncated_fields` 包含 `"content"` 的记录以 `ScanSkip(NO_TEXT, report_issue=False)` 跳过，严禁设为 `report_issue=True`，防止被 `source_capture.py` 误标为 `source_media_not_supported` 写入 `media_resume`。
4. **OpenCode `file` part 抽取范围**：关闭 `media_text_extraction` 时整条消息按 ADR-0086 隔离；开启时仅支持内联 `data:...;base64,...` 的受支持文档（PDF 文本层／`text/plain`／`text/markdown`），拒绝 `http://`、`https://`、`file://` 等外部引用且不发起网络或额外本地文件读取。
5. **授权、隐私与防复活**：继续完全复用 `AuthorizedSourceRoot`（拒绝敏感目录、符号链接与根目录替换）、`CaptureStore`（Fernet 密封游标与键控 HMAC 身份）、`CredentialFilter`、以及服务端 `RemoteIngest` + `GovernanceJournal` + `SourceSuppression`（忘记后同源修订与新来源同正文重导入均返回 `409` 拦截）。
6. **无上游补丁与向后兼容**：不改动固定上游源码，不修改数据库 schema 或既有四个适配器协议，仅扩展 `SourceConfiguration.adapter_id`、控制台能力文案与导入弹窗说明。

## 已知限制

- 独立 Antigravity 仅采集显式授权目录中的可见正文，无法补全被宿主截断且没有 `transcript_full.jsonl` 的内容，也不读取工具调用参数或思考内容。
- 本次实现与验证仅使用隔离合成样本，未自动扫描任何用户真实历史目录；真实桌面端日志格式变化需随宿主版本单独复验（见 #78）。
