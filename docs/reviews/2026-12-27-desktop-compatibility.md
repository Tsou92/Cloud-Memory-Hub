# 桌面宿主升级版隔离兼容性复核（2026-12-27）

[Issue #78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78) · FR-01、FR-02、FR-05、FR-12 · [GUI 验收矩阵](2026-12-09-gui-verification-matrix.md)

> [!IMPORTANT]
> 本报告仅记录 Apple Silicon macOS 隔离临时目录、独立合成设备身份与本地临时 Hub 上的宿主升级版兼容性复核结果，以及针对性自动化测试结果。**未启动或操作用户日常桌面 GUI，未修改日常 Agent 配置，未执行 Windows Codex Desktop 实机验收，也未在已登录桌面界面执行人工端到端对话验证。** 本报告中的隔离复核与无界面测试**不计作** GUI 验收通过；[Issue #78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78) 保持开放。

## 1. 运行环境与隔离边界

- 宿主环境：Apple Silicon macOS；无 Windows 10/11 x64 桌面或运行中的 Windows 虚拟机。
- 隔离方式：每次复核创建独立临时根目录与回环监听临时 Hub（临时 `data`/`config`/`governance` 三卷目录，无真实历史、无付费模型），将 `HOME`、`DSH_HOME`、`WORKBUDDY_CONFIG_DIR`、`CODEBUDDY_CONFIG_DIR`、`XDG_CONFIG_HOME`、`XDG_DATA_HOME` 与 `TMPDIR` 全部指向临时目录，测试结束即清理临时根目录。
- 日常配置基线核验：复核前后用户日常 `~/.dsh`、`~/.gemini` 顶层目录 `mtime` 未变化；`~/.workbuddy` 在本轮测试进程启动前（21:21:41）由正在运行的日常 `WorkBuddy.app` 自身刷新了 `workbuddy.db`／`plugins/known_marketplaces.json`（其中既有 `cloud-memory-hub-local` 条目的 `lastUpdated` 仍为 `2026-12-08T08:22:09.676Z`，确认未被本轮隔离测试改动）。复核未触碰 `cmh-arm64` 虚拟机内正在运行的 `#80` 24 小时稳定性观察进程。
- 合成样本：全部对话标记均为随机生成的 `CMH-<HOST>-<HEX>` 占位值，无真实对话、凭证或个人绝对路径。

## 2. 四个宿主版本、隔离配置、启用方式与权限状态

| 宿主 | 当前检查版本 | 隔离配置与启用／停用方式 | 权限与登录边界 | 已登录 GUI 状态 |
| --- | --- | --- | --- | --- |
| **DeepSeek Harness** (`dsh`) | 桌面包 `0.3.0-rc.5`（内嵌 CLI `0.3.0-rc.5`，Node `24.22.3`，pnpm `11.28.5`） | `dsh_runtime` 识别为 `desktop` 并返回应用包内 `dsh`；插件包由 `_stage_dsh_package` 生成并在隔离 `DSH_HOME` 注册至 `headless` Profile；设备级绑定写入 `~/.cloud-memory-hub/dsh-capture.json`；停用调用 `disable_device_automation(..., agent="dsh")` | 未初始化 `desktop` Profile 时返回 `dsh_profile_action_required`（提示先打开并完全退出 Desktop）；无 `DEEPSEEK_API_KEY` 时 `dsh --profile headless` 返回 `MISSING_CREDENTIAL`；Profile 与 `cordis.patch.yml` 均不含 MCP 令牌 | **未实机 GUI 验收** |
| **WorkBuddy** (`workbuddy`) | 桌面包 `5.13.2`（内置 `@genie/agent-cli 2.185.0`） | `workbuddy_runtime` 命中应用包内 Electron 与 `codebuddy-lite-wb.mjs`；`install_device_automation` 经内置插件管理器注册并启用 `cloud-memory-hub-device@cloud-memory-hub-local`；`connect.py` 写入 `mcp.json` 与 `SKILL.md`；停用调用 `disable_device_automation(..., agent="workbuddy")` | 隔离配置执行 `codebuddy-lite-wb.mjs -p` 返回 `Authentication required. Please use /login command to sign in to your account`；安装与停用均保留预置无关插件 `"unrelated@demo": true` | **未实机 GUI 验收** |
| **Antigravity** (`antigravity`) | 桌面包 `2.43.1`（本机未安装独立 `agy` CLI） | `antigravity_present` 命中应用包可执行文件；`install_device_automation` 写入 `~/.gemini/config/hooks.json` 的 `cloud-memory-hub-device` 组；`connect.py` 写入无凭证 `mcp-bridge.py mcp-stdio` 至 `mcp_config.json` 与 `SKILL.md`；停用仅移除自有组 | `language_server` 静态检查仍含 `hooks.json`（51）、`mcp_config.json`（23）、`PreInvocation`（162）、`injectSteps`（15）、`transcript.jsonl`（19）、`transcript_full.jsonl`（7）；安装与停用保留预置 `existing-group` 与 `existing-mcp` | **未实机 GUI 验收** |
| **Windows Codex Desktop** | 本机无 Windows 10/11 x64 环境 | 未在本机执行；保留既有 Windows Server 2025 x64 App Server 与 PowerShell 证据作为非 GUI 基线（见 [verification.md](../verification.md)） | 缺目标操作系统与已登录桌面客户端 | **未实机 GUI 验收** |

## 3. 五项核心能力隔离复核结果（非 GUI）

以下各项均在双隔离设备凭证 + 本地临时 Hub 上执行：

| 宿主 | 自动上传与回执 | 新会话首问读回 | 已有会话下一轮读回 | 按需 MCP | 停用恢复与隔离保留 |
| --- | --- | --- | --- | --- | --- |
| **DeepSeek Harness `0.3.0-rc.5`** | 通过（隔离适配器）：`dsh plugin --profile headless add` 退出码 `0`、`--dump-config` 含 `cloud-memory-hub-capture` 与 `cloud-memory-hub-mcp` 且无令牌；真实 `packages/dsh-plugin/lib/index.js` `createHooks` 驱动 `dsh-hook --device`，`UserPromptSubmit` 返回 `queued`、`Stop` 返回 `accepted` | 通过（隔离适配器）：第二套设备凭证 `preStep` 注入含首轮合成值的 recall 上下文 | 通过（隔离适配器）：同一接收会话 `turn: 2` 读回发送端第二轮新合成值 | 通过（隔离进程）：`cloud-memory-mcp --config-file` stdio 交互式返回 9 个工具，`session_briefs` 命中合成值 | 通过（隔离适配器）：`disable_device_automation` 移除 `device_command`，保留无关项目绑定 |
| **WorkBuddy `5.13.2`** | 通过（隔离适配器）：内置 `5.13.2` 插件管理器成功完成 `marketplace add` / `install` / `enable`；生成 `hooks.json` 后驱动 `workbuddy-hook --device`（`generation_id` 字段），返回 `queued` / `accepted`；内部续跑标记 `is_internal_continuation: true` 被静默跳过 | 通过（隔离适配器）：第二套设备凭证 `UserPromptSubmit` 返回的 `additionalContext` 命中首轮合成值 | 通过（隔离适配器）：同一接收会话 `wb-s2` 下一轮 `q2` 命中发送端第二轮合成值 | 通过（隔离 HTTP）：使用生成的 `mcp.json` 地址调用 `session_briefs` 返回 HTTP 200 并命中合成值 | 通过（隔离适配器）：`disable_device_automation` 将自有插件置为 `false`、保留 `"unrelated@demo": true`，停用后新会话不再召回 |
| **Antigravity `2.43.1`** | 通过（隔离适配器）：`PreInvocation`（`initialNumSteps: 0`）与 `Stop`（`NO_TOOL_CALL`、`fullyIdle: true`）同时验证 `transcript.jsonl` 截断回落 `transcript_full.jsonl` 与直接读取 `transcript_full.jsonl`，返回 `queued` / `accepted`；工具循环二次 `PreInvocation`（`invocationNum: 1`）静默去重；合成 `thinking` 字段未泄漏 | 通过（隔离适配器）：第二套设备凭证 `PreInvocation` 返回 `injectSteps.systemMessage` 并命中首轮合成值 | 通过（隔离适配器）：同一接收会话 `conv-2` 下一轮命中发送端第二轮合成值 | 通过（隔离进程）：无凭证 `mcp-bridge.py mcp-stdio` 交互式返回 9 个工具，`session_briefs` 命中合成值 | 通过（隔离适配器）：`disable_device_automation` 移除 `cloud-memory-hub-device` 组并保留 `existing-group` |
| **Windows Codex Desktop** | 未执行（缺 Windows x64 桌面） | 未执行 | 未执行 | 未执行 | 未执行 |

### 历史导入与增量采集（单列）

按项目规范与实际调用链路单列：本次**未**对任何用户真实桌面历史目录执行导入，也**未**在已登录桌面 GUI 中触发实机增量写入。对应合成历史导入与增量采集能力由下述针对性自动化测试覆盖（含 `#83` 新增 `host_sources.py` 的四宿主显式授权历史导入与 SQLite WAL／JSONL 增量续采）：

- `node --test packages/dsh-plugin/test/plugin.test.js`：**6 passed, 0 failed**。
- Hub 针对性 pytest（`test_dsh_source.py`、`test_antigravity_hook.py`、`test_host_history_import.py`、`test_device_automatic_memory.py`、`test_agent_hook.py`、`test_client_setup.py`、`test_t3_source.py`）：**171 passed, 0 failed, 0 skipped**（38.36s）。
- `python3 -m unittest tests/test_onboarding_client.py -v`：**64 tests, 61 passed, 3 skipped**（Windows DACL 与 Win32 Job API 条件跳过，未计为通过）。

## 4. 未满足门槛与后续验收要求

由于以下要求仍未满足，[Issue #78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78) 所有验收复选框保持未勾选、Issue 保持开放：

1. **DSH Desktop `0.3.0-rc.5`**：在已初始化并登录账户的桌面 GUI 中完成真实对话自动写入回执、已打开会话下一轮读回、按需 MCP 调用与停用恢复。
2. **WorkBuddy `5.13.2`**：在已登录 `WorkBuddy.app` 桌面 GUI 中完成插件重载、真实对话收发、MCP 调用与停用恢复（本轮隔离 CLI 因需 `/login` 未执行原生模型推理）。
3. **Antigravity `2.43.1`**：在已登录 `Antigravity.app` 桌面 GUI 中完成真实多步工具对话写入、防重、已打开会话下一轮注入与 stdio MCP 桥接调用。
4. **Windows Codex Desktop**：在真实 Windows 10/11 x64 桌面环境完成无 Python 一键接入、钩子信任审查、中文与 Emoji 自动写入、已打开窗口下一轮读回及无窗口计划任务断网补传。
5. **真实桌面历史导入**：上述四宿主的真实桌面历史目录实机导入与增量续采仍待按授权范围单独验收。
