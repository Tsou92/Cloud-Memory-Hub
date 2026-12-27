# ADR-0094：Cursor、Windsurf、Linux 桌面与 Intel Mac 平台扩展边界

- 状态：已采纳（2026-12-27）
- 关联需求：[#88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88)、FR-02、FR-03、FR-05、FR-07、FR-08、FR-12、ENG-01
- 相关文档：[上游评估](../research/upstream-assessment.md)、[客户端安装](../client-installation.md)、[英文客户端安装](../en/client-installation.md)

## 背景

在 Apple Silicon Mac（`darwin/arm64`）与 Windows x64（`win32/amd64`）的 7 类既有入口稳定后，Issue #88 要求按宿主与平台逐项评估 API、权限、上游复用和发行依赖，定义支持版本与不支持项，并交付安装、升级与停用恢复路径。

## 上游复用与依赖实查（2026-12-27）

1. **Cursor**：固定上游 `b7d9f0e` 已提供 `memhub/apps/core/src/one_memory/imports/sources/cursor_unified.py`（`CursorUnifiedSourceAdapter`，JSONL 转写与 `state.vscdb` SQLite、`strip_thinking` 尾部思考剥离）、`cursor.py` 以及 `one_memory.live_capture._messages("cursor", ...)`。可零上游补丁直接复用。
2. **Windsurf**：固定上游 `b7d9f0e` 无 Windsurf / Codeium 实现。官方公开合同定义 `~/.codeium/windsurf/mcp_config.json`（`serverUrl` + `headers`）与 Cascade Hooks `~/.codeium/windsurf/hooks.json` / `<project>/.windsurf/hooks.json`（`pre_user_prompt`、`post_cascade_response`，`stdin` 传入 `agent_action_name`、`trajectory_id`、`execution_id`、`tool_info`）。当前 `pre_user_prompt` 仅支持阻断／审计，**不支持**经 stdout 向模型注入 `additional_context`。
3. **Linux 桌面（`linux/amd64`、`linux/arm64`）**：实查 `apps/hub/uv.lock` 全部 26 个二进制依赖中，除 Windows 专属 `pywin32` 外，其余依赖均已具备 `manylinux` `x86_64` 与 `aarch64` 哈希 wheel；现有纯 Python `-none-any.whl` 项目包与 `requirements.lock` 可直接生成独立 Linux 客户端安装包。
4. **Intel Mac（`darwin/x86_64`）**：实查 `apps/hub/uv.lock` 中 `cryptography==50.0.1` 仅提供 `macosx_11_0_arm64` 预编译 wheel，缺少 `macosx_*_x86_64` 或 `universal2` wheel；且当前环境无物理 Intel Mac 与 GitHub `macos` x86_64 Runner。

## 决策

| 宿主 / 平台 | MCP 与 Skill | 自动钩子（写入／召回） | 历史导入与增量采集 | 后台补传 / 发行包 | 当前不支持项与原因 |
| --- | --- | --- | --- | --- | --- |
| **Cursor**（本地检测到 `3.29.9`） | `~/.cursor/mcp.json`（HTTP）+ `~/.cursor/skills/<name>/SKILL.md` | `~/.cursor/hooks.json` / `.cursor/hooks.json`：`beforeSubmitPrompt`（写入 + `additional_context` 召回）与 `afterAgentResponse`（写入）；非 cursor 钩子继续跳过含 `cursor_version` 事件防双采 | 复用 `CursorUnifiedSourceAdapter`（JSONL + `state.vscdb` SQLite + `strip_thinking`），叠加工作区过滤、ADR-0086 媒体隔离与 WAL/mtime 续传 | 复用对应 OS 自包含客户端 | 已登录 Cursor GUI 实操界面仍需真机验收 |
| **Windsurf** | `~/.codeium/windsurf/mcp_config.json`（`serverUrl` + `headers`）+ `~/.codeium/windsurf/skills/<name>/SKILL.md` | `~/.codeium/windsurf/hooks.json` / `.windsurf/hooks.json`：`pre_user_prompt` / `post_cascade_response`（`show_output: false`），始终静默输出 `{}` 并退出 0（仅自动写入） | 解析用户显式授权目录的 Cascade JSONL 转写（支持 `user_input`/`planner_response` 与标准 `role`/`content`，字节偏移增量与修订）；显式跳过专有二进制 `.pb` 文件 | 复用对应 OS 自包含客户端 | `pre_user_prompt` 不支持注入上下文，需通过 MCP/Skill 读取；不解码私有 `.pb`；本机未安装 Windsurf，无真机 GUI 验收 |
| **Linux 桌面**（`amd64`/`arm64`） | 全宿主同标准路径（`~/.claude`、`~/.codex`、`~/.config/opencode`、`~/.hermes`、`~/.cursor`、`~/.codeium/windsurf`） | 沿用 POSIX `sh` 钩子与 `client_routing` | 沿用全部 10 类适配器 | 新增 `cloud-memory-hub-client-<tag>-linux-{amd64,arm64}.tar.gz`（可选绑入 `release.json`，保持 `SHA256SUMS` 原 6 行兼容契约）与 `systemd --user` 后台服务（无 user bus 时降级 `unavailable`） | 物理 `linux/amd64` 桌面及已登录桌面 GUI 未实测（`linux/arm64` 将在隔离 Ubuntu 虚拟机实测） |
| **Intel Mac**（`darwin/x86_64`） | 纯标准库 `onboarding/connect.py` 支持全部宿主远程 MCP + Skill 按需读写 | **不支持**自动本地客户端安装（`client_platform()` 保持返回 `None`，fail-closed） | 不随发行包下发本地客户端 | 不发行 `darwin/x86_64` 客户端包 | `cryptography==50.0.1` 无 `x86_64` macOS wheel 且无物理 Intel Mac / x86_64 Runner |

## 安全性、兼容性与回退

1. **零上游补丁、零新增第三方依赖**：不修改 `.local/upstream`、`apps/hub/pyproject.toml` 或 `apps/hub/uv.lock`。
2. **既有平台与发行兼容**：
   - Apple Silicon Mac（`darwin/arm64`）与 Windows x64（`win32/amd64`）安装、LaunchAgent / Windows 计划任务、`--managed-workspace` 及 `SHA256SUMS` 6 行契约完全保持不变。
   - `linux_amd64_client` 与 `linux_arm64_client` 作为可选回执记录在 `release.json`（与 `windows_client`、`image_arm64` 一致）。
   - 安装／升级／停用 Cursor 与 Windsurf 钩子均通过原子写、`exclusive_lock` 及旧命令识别保留用户已有第三方钩子。
   - `systemd --user` 单元文件强制 `0600`、拒绝软链与组可写目录、使用 `os.link` 原子发布并校验 `FragmentPath` 与 `ExecStart`；无活跃 user bus 时安全返回 `service_session_unavailable`（在 `client_setup` 降级为 `"unavailable"`）。
3. **诚实降级**：
   - Windsurf 明确标注为「自动写入 + MCP 按需读写」，不宣称钩子自动注入。
   - Intel Mac 明确标注为「仅远程 MCP + Skill 按需读写」，不误装 `arm64` 客户端。
   - 隔离测试与虚拟机结果不记为已登录 GUI 或物理硬件验收通过。
