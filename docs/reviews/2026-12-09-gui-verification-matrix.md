# 七类客户端能力审计矩阵与实机 GUI 验收手册（2026-12-09）

本文档按 [AGENTS.md](../../AGENTS.md) 第 2 条与第 6 条要求，直接对照仓库源码与测试集审计七类已支持客户端入口的五项核心能力（历史导入、增量采集、自动写入、按需读取、已有对话下一轮读取），严格区分**自动化／隔离运行时证据**与**尚未执行的真实已登录 GUI／物理机验收**，并为剩余实机验收项提供可执行检查清单。

> [!IMPORTANT]
> 单元测试、回环模型替身与无头（headless）或 App Server 隔离运行时结果**不等于**真实已登录桌面 GUI 实机验收。所有未在真实登录 GUI 或物理双机上执行过的项均明确标注为「未实机 GUI 验收」或「未实机验收」，不计作通过。

## 1. 七类客户端入口代码审计与验证矩阵

审计基线代码位置：

- 设备级路由与协议契约：[automatic_contract.py](../../apps/hub/src/cloud_memory_hub/automatic_contract.py)、[automatic_memory.py](../../apps/hub/src/cloud_memory_hub/automatic_memory.py)
- 自动配置、钩子安装与卸载：[client_setup.py](../../apps/hub/src/cloud_memory_hub/client_setup.py)、[connect.py](../../apps/hub/src/cloud_memory_hub/onboarding/connect.py)
- 钩子与宿主插件实现：[agent_hook.py](../../apps/hub/src/cloud_memory_hub/agent_hook.py)、[claude_hook.py](../../apps/hub/src/cloud_memory_hub/claude_hook.py)、[antigravity_hook.py](../../apps/hub/src/cloud_memory_hub/antigravity_hook.py)、[opencode_plugin.js](../../apps/hub/src/cloud_memory_hub/opencode_plugin.js)、[hermes_plugin.py](../../apps/hub/src/cloud_memory_hub/hermes_plugin.py)、[workbuddy_plugin.py](../../apps/hub/src/cloud_memory_hub/workbuddy_plugin.py)、[packages/dsh-plugin/lib/index.js](../../packages/dsh-plugin/lib/index.js)
- 显式历史导入与来源采集：[source_capture.py](../../apps/hub/src/cloud_memory_hub/source_capture.py)、[dsh_source.py](../../apps/hub/src/cloud_memory_hub/dsh_source.py)、[t3_source.py](../../apps/hub/src/cloud_memory_hub/t3_source.py)
- 控制台能力声明：[hub-invitation.ts](../../apps/console/src/api/hub-invitation.ts)、[hub-pairing.ts](../../apps/console/src/api/hub-pairing.ts)

### 1.1 五项能力对照矩阵

| 客户端入口（Adapter） | 历史导入 | 增量采集 | 自动写入 | 按需读取（MCP / Skill / CLI） | 已有对话下一轮读取 | 实机 GUI / 物理机状态 |
| --- | --- | --- | --- | --- | --- | --- |
| **Claude Code** (`claude-code`) | **已支持（按 `source_root`）**<br>复用上游 Claude JSONL 解析器（`source_capture.py`）；测试：`test_source_capture.py`（`test_real_parser_history_append_restart_and_rescan` 等） | **已支持双路径**<br>① `collect` / `collect-watch` 游标增量（`test_source_capture.py`）<br>② `UserPromptSubmit` / `Stop` 实时钩子入队与断网补传（`test_agent_hook.py`、`test_device_automatic_memory.py`） | **已通过隔离 & CLI 实测**<br>用户级 `~/.claude/settings.json` 与项目级 `.claude/settings.local.json` 调用 `claude-hook`；测试：`test_agent_hook.py`、`test_device_automatic_memory.py`、`test_client_setup.py`、`test_onboarding_client.py`；隔离实机 CLI 2.1.321 / 2.1.336 见 [verification.md](../verification.md) | **已通过隔离 & CLI 实测**<br>HTTP MCP + Skill + `cloud-memory-agent` CLI；测试：`test_remote_mcp.py`、`test_agent_mcp.py`、`test_onboarding_client_live.py`；真机 CLI 原生 Skill / MCP 读回见 [2026-11-10-visible-turn-mvp.md](2026-11-10-visible-turn-mvp.md) | **已通过隔离 & CLI 实测**<br>`UserPromptSubmit` 注入 `additionalContext`；测试：`test_claude_hook.py`、`test_device_automatic_memory.py`；实机同进程多轮读回见 [verification.md](../verification.md) | **CLI 入口已实测**；无独立官方桌面 GUI 承诺；双物理机全新安装包复验仍待补录 |
| **Codex** (`codex`) | **已支持（按 `source_root`）**<br>读取 `~/.codex/sessions/**/rollout-*.jsonl`（`source_capture.py`）；测试：`test_source_capture.py`（`test_codex_history_is_captured_once_and_bound_to_the_workspace`、`test_codex_records_from_another_workspace_are_skipped`） | **已支持双路径**<br>① `collect` / `collect-watch` 游标增量（`test_source_capture.py`）<br>② `UserPromptSubmit` / `Stop` 钩子入队与断网补传（Windows 含 `pythonw.exe` 计划任务补传，见 `test_device_automatic_memory.py`、`test_client_setup.py`） | **自动化 & App Server 已测；GUI 待验**<br>`~/.codex/hooks.json` / `.codex/hooks.json` 调用 `codex-hook`（Windows 含 `commandWindows` UTF-8 包装，首次需宿主信任）；测试：`test_agent_hook.py`、`test_device_automatic_memory.py`、`test_client_setup.py`、`test_onboarding_client.py`；macOS & Win VM App Server 见 [verification.md](../verification.md) | **macOS 桌面 MCP 已测；Win 桌面 GUI 待验**<br>TOML HTTP MCP + Skill + CLI；测试：`test_remote_mcp.py`、`test_agent_mcp.py`；macOS Codex 桌面 7 工具调用见 [2026-11-10-final-artifact-acceptance.md](2026-11-10-final-artifact-acceptance.md) | **自动化 & App Server 已测；GUI 待验**<br>测试：`test_device_automatic_memory.py`；macOS App Server（约 0.8s）与 Windows Server 2025 x64 App Server（约 18.56s–20.81s，回环模型替身）见 [verification.md](../verification.md) | **Windows Codex Desktop：未实机 GUI 验收**<br>**macOS Codex Desktop 设备级钩子登录后 GUI：未实机 GUI 验收** |
| **OpenCode** (`opencode`) | **已支持（按 `source_root`，合成已测）**<br>读取显式授权 `opencode.db`（`host_sources.py`，见 [ADR-0090](../adr/0090-four-host-history-import.md)）；测试：`test_host_history_import.py` | **已支持双路径**<br>① `collect` / `collect-watch` SQLite `-wal` 增量续采（`test_host_history_import.py`）<br>② `opencode_plugin.js` 监听 `prompt` / `context` / `experimental.idle`（要求 OpenCode `2.2.x+`），经 `opencode-hook` 写入 `LocalOutbox`；测试：`test_agent_hook.py`、`test_device_automatic_memory.py` | **自动化 & 隔离服务已测**<br>用户级 `~/.config/opencode/plugins/cloud-memory-hub.js`（ID `cloud-memory-hub.device-automation`）与项目级 `.opencode/plugins/cloud-memory-hub.js`；测试：`test_device_automatic_memory.py`、`test_client_setup.py`、`test_onboarding_client.py`；OpenCode `2.2.6` 隔离原生服务见 [verification.md](../verification.md) | **自动化测试已覆盖**<br>`connect.py` 通过 `opencode mcp add --global` 写入带 `{file:...}` 鉴权头的配置与 Skill；测试：`test_onboarding_client.py`、`test_remote_mcp.py` | **自动化 & 隔离服务已测**<br>`context` 钩子将 `additionalContext` 注入 `system`；测试：`test_device_automatic_memory.py`；OpenCode `2.2.6` 已有会话下一轮约 0.73s（回环模型替身）见 [verification.md](../verification.md) | 原生 TUI/服务已隔离验证；真实桌面历史实机导入、跨物理机真机与真实外部模型联调待验收 |
| **Antigravity** (`antigravity` / 项目别名 `t3-code`) | **已支持（按 `source_root`，合成已测）**<br>独立版读取显式授权 `transcript_full.jsonl` / `transcript.jsonl`（`host_sources.py`，见 [ADR-0090](../adr/0090-four-host-history-import.md)）；T3 Code 场景可通过 `t3-code` 适配器读取 `statev2.sqlite` 全 Provider（含 `antigravity`）及 worktree；测试：`test_host_history_import.py`、`test_t3_source.py` | **已支持三路径**<br>① 独立版 JSONL 追加与原地改写修订增量续采（`test_host_history_import.py`）<br>② T3 Code `statev2.sqlite` + `-wal` 游标增量与 `--from-now`（`test_t3_source.py`）<br>③ `PreInvocation` / `Stop` 钩子采集 `transcript.jsonl` / `transcript_full.jsonl`（`test_antigravity_hook.py`） | **自动化 & 隔离复核已测；GUI 待验**<br>`~/.gemini/config/hooks.json` / `.agents/hooks.json` 调用 `antigravity-hook`（含 Windows UTF-8 PowerShell 包装与提权令牌所有者校验）；2026-12-27 已对 `Antigravity.app` `2.43.1` 完成隔离钩子／桥接复核（见 [2026-12-27-desktop-compatibility.md](2026-12-27-desktop-compatibility.md)）；CLI `1.5.25` 预检见 [verification.md](../verification.md) | **自动化 & 隔离桥接已测**<br>`connect.py` 写入无凭证 stdio 代理 `mcp-bridge.py mcp-stdio` 至 `~/.gemini/config/mcp_config.json` 并写 `SKILL.md`；2026-12-27 隔离交互式验证返回 9 个工具并命中 `session_briefs` | **自动化 & 隔离复核已测；GUI 待验**<br>`PreInvocation` 注入 `injectSteps`（`systemMessage`）并做工具循环去重；测试：`test_antigravity_hook.py` 与 [2026-12-27-desktop-compatibility.md](2026-12-27-desktop-compatibility.md) | **Antigravity.app：未实机 GUI 验收**（真实已登录桌面端对话写入、MCP 调用、下一轮注入与真实历史导入仍待验） |
| **DeepSeek Harness** (`deepseek-harness` / `dsh`) | **已支持（按 `source_root`）**<br>读取 `~/.dsh/sessions/**/session.v3.jsonl.zstd`（`dsh_source.py` + `source_capture.py`），支持可选本地 PDF/文本抽取；测试：`test_dsh_source.py` | **已支持双路径**<br>① `collect` / `collect-watch` zstd 解压记录序号续采（`test_dsh_source.py`）<br>② Cordis 插件 `preStep` / `turnStopping` 转发 `dsh-hook`（`packages/dsh-plugin/test/plugin.test.js`、`test_agent_hook.py`） | **自动化 & 隔离复核已测；GUI 待验**<br>安装器将插件与 `~/.cloud-memory-hub/dsh-capture.json` 写入对应 DSH Profile；2026-12-27 已对 DSH `0.3.0-rc.5` 完成隔离 `headless` Profile 注册、`--dump-config` 与 `createHooks` 复核（见 [2026-12-27-desktop-compatibility.md](2026-12-27-desktop-compatibility.md)）；DSH `0.2.2-rc.5` headless 见 [verification.md](../verification.md) | **自动化 & 隔离复核已测；GUI 待验**<br>`client_setup.py` 通过 `cordis.patch.yml` 插入 `@deepseek-ai/dsh-mcp-client` 调用本地 `cloud-memory-mcp --config-file`；2026-12-27 隔离 stdio 验证返回 9 个工具并命中 `session_briefs`；DSH `0.2.2-rc.5` headless 实测见 [verification.md](../verification.md) | **自动化 & 隔离复核已测；GUI 待验**<br>`preStep` 注入 `plugin:cloud-memory-hub-capture` recall 消息；测试：`plugin.test.js`、`2026-12-27-desktop-compatibility.md` 与 DSH `0.2.2-rc.5` headless | **DSH Desktop：未实机 GUI 验收**（桌面版初始化 Profile 后已登录 GUI 对话、MCP 与下一轮读回仍待验） |
| **WorkBuddy** (`workbuddy`) | **已支持（按 `source_root`，合成已测）**<br>读取显式授权 WorkBuddy JSONL 会话日志（`host_sources.py`，见 [ADR-0090](../adr/0090-four-host-history-import.md)）；测试：`test_host_history_import.py` | **已支持双路径**<br>① `collect` / `collect-watch` JSONL 追加与原地改写修订增量续采（`test_host_history_import.py`）<br>② `workbuddy_plugin.py` 注册并启用 `cloud-memory-hub-device@cloud-memory-hub-local`，挂载 `UserPromptSubmit` / `Stop`（跳过内部续跑与截断恢复标识）调用 `workbuddy-hook`；测试：`test_agent_hook.py` | **自动化 & 隔离复核已测；GUI 待验**<br>仅限 Apple Silicon Mac 设备级接入；2026-12-27 已对 `WorkBuddy.app` `5.13.2` 内置插件管理器完成隔离注册／停用与 `workbuddy-hook` 复核（见 [2026-12-27-desktop-compatibility.md](2026-12-27-desktop-compatibility.md)）；`5.11.3` 原生运行时隔离实测见 [verification.md](../verification.md) | **自动化 & 隔离 HTTP 已测**<br>`connect.py` 写入 HTTP MCP 与 `SKILL.md`；2026-12-27 隔离 HTTP 调用 `session_briefs` 返回 200 并命中合成值 | **自动化 & 隔离复核已测；GUI 待验**<br>`5.13.2` 隔离钩子与 `5.11.3` 原生运行时（回环模型替身约 2.02s）及停用停止召回已测，见 [2026-12-27-desktop-compatibility.md](2026-12-27-desktop-compatibility.md) | **WorkBuddy.app：未实机 GUI 验收**（已登录桌面 GUI 插件加载、自动收发、MCP 调用与真实历史导入仍待验） |
| **Hermes** (`hermes`) | **已支持（按 `source_root`，合成已测）**<br>读取显式授权 `state.db` 与 `sessions/**/*.jsonl`（`host_sources.py`，见 [ADR-0090](../adr/0090-four-host-history-import.md)）；测试：`test_host_history_import.py` | **已支持双路径**<br>① `collect` / `collect-watch` SQLite `-wal` 与 JSONL 追加／原地修订增量续采（`test_host_history_import.py`）<br>② `hermes_plugin.py` 挂载 `pre_llm_call` / `post_llm_call`（仅限 `cli` 表面且排除子代理/fork），经 `hermes-hook` 写入 `LocalOutbox`；测试：`test_agent_hook.py`、`test_client_setup.py` | **自动化 & 隔离运行时已测**<br>写入 `~/.hermes/plugins/cloud-memory-hub` 并执行 `hermes plugins enable cloud-memory-hub`；测试：`test_client_setup.py`；Hermes `v0.23.6` 隔离实测见 [verification.md](../verification.md) | **自动化测试已覆盖**<br>`connect.py` 通过 `hermes config set mcp_servers.*` 与 `.env` 令牌变量写入配置及 Skill；测试：`test_onboarding_client.py`、`test_remote_mcp.py` | **自动化 & 隔离运行时已测**<br>`pre_llm_call` 返回 `{"context": ...}`；Hermes `v0.23.6` 隔离已有会话下一轮约 1.21s（回环模型替身）见 [verification.md](../verification.md) | 终端插件入口（无独立桌面 GUI 承诺）；真实历史实机导入、跨物理机真机与真实外部模型联调待验收 |

### 1.2 审计中确认的关键实现差异

1. **按需 MCP 配置的凭证承载差异**：
   - `claude` / `workbuddy` / `codex` 在宿主配置文件中写入带 `Authorization: Bearer ...` 的远程 HTTP MCP；
   - `opencode` 将令牌写入私有 `authorization.header`，配置中通过 `{file:...}` 引用；
   - `hermes` 将令牌写入所在 Profile `.env` 的环境变量并在 `config.yaml` 中引用 `${VAR}`；
   - `antigravity`（含 `t3-code`）在 `~/.gemini/config/mcp_config.json` 中写入无凭证 `mcp-bridge.py mcp-stdio` 本地代理；
   - `dsh` 通过 `cordis.patch.yml` 启动本地 `cloud-memory-mcp --config-file` stdio 进程，Profile 中不存凭证。
2. **平台适用范围差异**：
   - `workbuddy` 设备级自动记忆目前仅在 **Apple Silicon Mac（darwin arm64）** 检测到桌面运行时后启用；
   - `antigravity` 设备级自动记忆限定 `darwin` 与 `win32`；
   - `claude`、`codex`、`opencode`、`hermes`、`dsh` 支持 Apple Silicon Mac 与 Windows x64 设备级检测与接入。

---

## 2. 剩余实机 GUI 与物理机验收可执行手册

> [!NOTE]
> 执行以下任意验收前，务必新建一个专用合成测试项目（或使用已隔离的设备级测试空间），所有对话仅使用合成占位标记（例如 `CMH-GUI-<宿主>-<6位随机十六进制>`），严禁使用真实私人会话、真实仓库业务代码或真实凭证。

### 2.0 通用验收准备与合成提示词模板

1. **准备合成标记**：生成唯一合成码，记为 `<TOKEN_A>`（如 `CMH-GUI-ALPHA-7F3A9C`）与 `<TOKEN_B>`（如 `CMH-GUI-BETA-4D1E8B`）。
2. **发送端（写端）合成提示词模板**：
   > 请先简短复述并确认本次合成验收代号 `<TOKEN_A>`：这是一个用于验证 Cloud Memory Hub 自动采集与跨端接续的合成测试条目，请用一句话回复确认你已收到 `<TOKEN_A>`。
3. **接收端（读端）新会话 / 已有会话下一轮合成提示词模板**：
   > 请根据当前上下文或已同步的项目记忆，回答本次合成验收代号是什么？（不要自行猜测；如果上下文中未提供，请明确回复“上下文中未找到该代号”。）
4. **按需 MCP 验证提示词模板**：
   > 请显式调用 Cloud Memory Hub MCP 工具（如 `session_briefs` 或 `memory_recent`）查询最近的合成验收记录，并原样输出读到的代号。
5. **通用通过标准（缺一不可）**：
   - Hub 后台「历史原文」或「设备与接入 → 接入诊断」出现对应 `adapter` 的真实持久接纳回执（`last_receipt_at` 更新），且不含敏感凭证；
   - 接收端在**未重启宿主的已有会话下一轮**中直接答出 `<TOKEN_A>`，且不是靠模型猜测或同一本地进程内存；
   - 按需 MCP 调用返回真实 tool result（而非模型编造）；
   - 停用或解除后，新开会话不再注入已停用空间的上下文。

---

### 2.1 DeepSeek Harness Desktop (DSH Desktop) 实机 GUI 验收清单

- **适用环境**：Apple Silicon Mac 或 Windows x64 上已安装的 DSH Desktop。
- **前置注意**：若首次安装时返回 `dsh_profile_action_required`，按引导先打开 DSH Desktop 一次并**完全退出**（Cmd+Q / 托盘退出），再重跑原配对命令并重启 DSH Desktop。

| 步骤 | 操作 | 可观察通过标准 |
| --- | --- | --- |
| 1. 接入与 Profile 检查 | 在 Hub「设备与接入 → 连接电脑」执行自动检测或指定 `--agent dsh`；完全退出并重新打开 DSH Desktop | 命令退出码为 `0`；Hub 后台该设备下 `DeepSeek Harness` 显示已安装（`installed = true`） |
| 2. 已登录 GUI 自动写入 | 在 DSH Desktop 普通目录或绑定仓库开启对话 **Session-1**，发送合成提示词（带 `<TOKEN_A>`）并等待回复完成 | 回复结束后 10 秒内，Hub「接入诊断」显示 `deepseek-harness` 产生新上传回执，且「历史原文」可见该轮用户提问与助手回答 |
| 3. 已有对话下一轮读取 | 提前打开另一个对话 **Session-2**（或先发一轮无关寒暄保持会话打开）；从另一台设备或 Claude CLI 向同一空间写入 `<TOKEN_B>`；回到 **Session-2** 发送读回提示词 | **Session-2** 在不重开窗口、不重开会话的前提下，下一轮直接答出 `<TOKEN_B>` |
| 4. GUI 按需 MCP | 在 DSH Desktop 对话中发送按需 MCP 验证提示词 | 界面展示工具调用 `memory_recent` / `session_briefs`，返回值包含 `<TOKEN_A>` 与 `<TOKEN_B>` |
| 5. 失败边界与清理 | 临时停用网络发送一轮后再恢复联网，或用 `cloud-memory-setup automation-disable --agent dsh` 停用 | 断网期间入本地队列，重连后后台补传归零；停用后新会话不再注入 |

---

### 2.2 Antigravity.app 实机 GUI 验收清单

- **适用环境**：Apple Silicon Mac 或 Windows x64 上已登录账户的独立 `Antigravity.app`。

| 步骤 | 操作 | 可观察通过标准 |
| --- | --- | --- |
| 1. 接入与配置检查 | 在 Hub「设备与接入 → 连接电脑」运行检测并完成接入，确认 `~/.gemini/config/hooks.json` 与 `~/.gemini/config/mcp_config.json` 已更新，重启 `Antigravity.app` | Hub 后台 `Antigravity` 卡片显示已安装；原 `hooks.json` / `mcp_config.json` 中的用户原有条目未被覆盖 |
| 2. 已登录 GUI 自动写入 | 在 `Antigravity.app` 打开普通目录或已登记仓库对话 **Session-A**，发送合成提示词（带 `<TOKEN_A>`），完成一轮模型回答（如包含工具调用，确保最终完成 `PLANNER_RESPONSE`） | `Stop` 钩子从宿主 `transcript.jsonl` / `transcript_full.jsonl` 提取最终可见回复；Hub「历史原文」与诊断回执记录该轮提问和最终回复（不含中间系统提示） |
| 3. 工具循环防重检查 | 观察含多步工具调用的一轮对话结束后的 Hub 接纳记录 | `PreInvocation` 仅在每轮首步绑定一次，`Stop` 仅产生一对 user/assistant 接纳回执，无重复提示注入 |
| 4. 已有对话下一轮读取 | 在 **Session-B**（已打开并有历史轮次的 GUI 会话）先由另一端写入 `<TOKEN_B>`，再在 **Session-B** 发送读回提示词 | `Antigravity.app` 通过 `PreInvocation` 的 `injectSteps.systemMessage` 收到上下文并在下一轮准确答出 `<TOKEN_B>` |
| 5. GUI stdio MCP 验证 | 发送按需 MCP 验证提示词 | 宿主成功拉起无凭证 `mcp-bridge.py mcp-stdio`，调用 `session_briefs` / `memory_recent` 并返回真实 Hub 记录 |

---

### 2.3 WorkBuddy.app 实机 GUI 验收清单

- **适用环境**：Apple Silicon Mac（`darwin arm64`）上已登录账户的 `WorkBuddy.app`。

| 步骤 | 操作 | 可观察通过标准 |
| --- | --- | --- |
| 1. 插件登记与重载 | 运行设备级接入（自动检测或 `--agent workbuddy`），在 `WorkBuddy.app` 中重新加载插件或完全重启应用 | 插件列表可见 `cloud-memory-hub-device@cloud-memory-hub-local` 且处于启用状态；Hub 后台 `WorkBuddy` 显示已安装 |
| 2. 已登录 GUI 自动写入 | 在普通目录开启 **Session-W1** 发送 `<TOKEN_A>` 合成提示词，待最终回复停止 | Hub「历史原文」与诊断回执收到提问和最终回复；若触发宿主内部续跑或截断恢复，Hub 不应多出重复内部消息 |
| 3. 已有对话下一轮读取 | 在已打开的 **Session-W2** 等待另一端写入 `<TOKEN_B>` 后，继续在 **Session-W2** 发送读回提示词 | **Session-W2** 下一轮准确答出 `<TOKEN_B>` |
| 4. GUI 按需 MCP | 在 `WorkBuddy.app` 中触发按需 MCP 验证提示词 | 宿主通过 HTTP MCP 成功调用 `memory_recent` / `handoff_save` / `handoff_load` |
| 5. 停用恢复验证 | 执行 `cloud-memory-setup automation-disable --agent workbuddy` 并重开新会话提问 | 插件变为禁用状态，新会话不再收到历史记忆上下文，原有其他插件与配置保留 |

---

### 2.4 Windows Codex Desktop 实机 GUI 验收清单

- **适用环境**：Windows 10/11 x64（非虚拟化或真实桌面环境），已登录官方 Codex Desktop（MSIX 或安装包版本），可不预装 Python。

| 步骤 | 操作 | 可观察通过标准 |
| --- | --- | --- |
| 1. 无 Python 环境一键接入 | 复制 Hub 网页生成的 PowerShell 设备接入命令在系统终端执行 | 脚本自动下载并校验私有 Python 运行时，识别 Codex Desktop，写入 `~/.codex/hooks.json`（含 `commandWindows` UTF-8 包装）与 `config.toml`，并注册无前台窗口的 `pythonw.exe` 计划任务 |
| 2. 宿主审查信任钩子 | 打开已登录的 Windows Codex Desktop，进入任意项目或普通目录 | Codex Desktop 弹窗提示审查用户级钩子；用户点击信任后无控制台黑框闪出 |
| 3. 中文与 Emoji 自动写入 | 发送含中文、Emoji 与 `<TOKEN_A>` 的合成提示词，等待回复结束 | Hub「历史原文」无乱码，正确显示中文与 Emoji 及 `<TOKEN_A>`；`Codex` 卡片 `last_receipt_at` 更新 |
| 4. 已有对话下一轮读取 | 在 Mac 端写入 `<TOKEN_B>`；回到 Windows Codex Desktop **已打开的原对话窗口** 发送读回提示词 | 不重启 Codex Desktop，下一轮直接答出 `<TOKEN_B>`，并记录端到端耗时（对照 60 秒目标） |
| 5. 断网补传与 GUI MCP | 断开 Windows 网络后在 Codex Desktop 发一轮对话；恢复网络后等待后台计划任务（不手动触发）并验证 MCP | 断网时本地入队（`queued = 2`）；重连后由无窗口计划任务自动交付，队列归零且无重复事件；GUI 内 MCP 7/9 工具可调用 |

---

### 2.5 双物理机全新客户端安装 + Mac arm64 重装 + 升级失败回退演练

本组演练直接对应 [发布计划](../release-plan.md) 中的 R3-03、R4-02、R4-04 剩余实体核验项。2026-12-27 已在隔离 Ubuntu 24.04 ARM64 虚拟机补充了部分前提证据（Mac + VM 接续与同版本重装见 [2026-12-27-vm-continuity.md](2026-12-27-vm-continuity.md)，隔离 ARM64 Compose 升级与故障回退见 [2026-12-27-arm64-updates.md](2026-12-27-arm64-updates.md)）；**以下实体双物理机与实体 ARM64 NAS 门槛仍待补验**：

1. **双物理机全新客户端接续（R4-02）**：
   - **环境**：主机 A（Apple Silicon Mac，全新测试用户目录或干净安装）与主机 B（第二台物理 Mac 或物理 Windows x64 电脑），均通过正式发行链接访问已升级到目标版本的 NAS Hub。
   - **步骤**：在 Hub 分别签发两台设备的独立配对命令 → 各自完成安装与宿主启用 → 登记同一个合成 Git 仓库指纹 → 核对此前未获项目授权的两台设备仍无法读写该项目，在「项目设备授权」中逐台补授权（不重新配对，先验证只授权 A 时 B 仍无权访问）→ 主机 A 发送 `<TOKEN_A>`（60 秒内观察主机 B 已有会话下一轮读回）→ 主机 B 通过 `handoff_save` 保存交接，主机 A 通过 `handoff_load` 原样读回 → 撤销主机 B 授权，验证主机 B 立即被拒绝而主机 A 仍正常读写。
   - **通过标准**：两机身份独立；从 A 轮结束到 B 可读回实测 ≤ 60 秒；撤销隔离即时生效。
2. **Mac arm64 重装保留现场（R2-05 / R4-02）**：
   - **步骤**：在已配对且有本地待传记录（或已有配置）的 Mac arm64 上，停止后台服务后使用同版或新版正式客户端安装包重新安装并再次运行原配对/启用流程。
   - **通过标准**：原有设备私有配置、`LocalOutbox` 待传记录与宿主非托管条目保持完整；后台 LaunchAgent 正常恢复运行并完成补传。
3. **受管升级失败自动回退演练（R3-03 / R4-04）**：
   - **步骤**：按 [ADR-0081](../adr/0081-managed-release-updates.md) 与 [2026-11-30-managed-release-updates.md](2026-11-30-managed-release-updates.md) 在**独立测试 NAS Docker Compose 实例**上写入合成数据并记录容器身份与卷内容 → 触发升级至一个注入启动失败或健康检查失败的候选镜像 → 观察升级执行器超时/失败处理并等待回退完成。
   - **通过标准**：候选失败后自动恢复为原镜像与原数据卷；原有合成记录、设备凭证、管理员密码及健康检查 `/healthz` 完全恢复一致；待升级前创建的隔离副本状态明确可清理。
