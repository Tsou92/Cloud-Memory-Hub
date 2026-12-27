# Cursor、Windsurf、Linux 桌面与 Intel Mac 平台扩展验收

[Issue #88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88) · FR-02、FR-08、ENG-01 · [ADR-0094](../adr/0094-cursor-windsurf-linux-and-intel-mac-expansion.md)

本轮在不修改上游固定源码、不新增第三方依赖的前提下，按实际宿主 API、上游复用边界与发行锁文件覆盖情况，交付 Cursor、Windsurf 与 Linux `x64`/`arm64` 客户端适配及 `systemd --user` 后台服务，并为 Intel Mac（`darwin/x86_64`）保留诚实的零依赖 HTTP MCP 接入边界。

## 依赖与上游复用核对

- **上游复用**：Cursor 历史导入复用固定上游 `cursor_unified.py` 与 `CursorSourceAdapter`（支持 transcript JSONL 与 `state.vscdb` + `workspace.json`，按原始工作区路径交给 `to_evidence()` 计算工作区指纹避免双重哈希）；Cursor 实时钩子复用 `one_memory.live_capture._messages("cursor", ...)`。固定上游 Cursor 回归 `tests/test_c1_per_file_cursors.py`、`tests/test_cursor_default_root_windows.py`（通过 `scripts/run-tests-isolated.sh` 运行）**6 项通过（0.61s）**。
- **发行锁文件（`apps/hub/uv.lock`）**：26 个二进制依赖中，`linux/amd64` 与 `linux/arm64` 仅缺失 Windows 专用的 `pywin32`（其余均具备 `manylinux` wheel，并在新建 Ubuntu 24.04 ARM64 虚拟机完成全量哈希校验安装实测）；Intel Mac（`darwin/x86_64`）缺失 `cryptography==50.0.1`（仅提供 `macosx_11_0_arm64` wheel，无 `x86_64` 或 `universal2`）及 `pywin32`，因此暂不构建 Intel Mac 二进制客户端，仅提供纯标准库 `connect.py` 远程 HTTP MCP / Skill 接入。
- **发行产物**：`scripts/build_client_distribution.py` 与 `.github/workflows/release.yml` 新增可选的 `linux_amd64_client` 与 `linux_arm64_client` 构建与 `release.json` 回执绑定，`SHA256SUMS` 保持原有 6 条兼容记录。

## 五项能力矩阵

| 入口 / 平台 | 历史导入 | 增量采集 | 自动写入 | 按需读取 | 已有会话下一轮读回 | 实际证据边界 |
| --- | --- | --- | --- | --- | --- | --- |
| **Cursor**（Apple Silicon Mac `3.29.9`） | 已测（隔离合成样本） | 已测（隔离合成样本） | 已测（隔离 Hook） | 已测（隔离 MCP） | 已测（隔离 `additional_context`） | 本机 `/Applications/Cursor.app` `3.29.9` CLI 存在；隔离临时目录完成 `install -> upgrade -> disable`、MCP `connected`、`session_briefs` / `memory_search`、同会话 `additional_context` 及历史/增量各 1 条入队；**未操作用户日常 `~/.cursor`，未做已登录 GUI 端到端会话** |
| **Cursor**（Ubuntu 24.04 ARM64 VM） | 已测（隔离合成样本） | 已测（隔离合成样本） | 已测（真实子进程 Hook） | 已测（真实 HTTP MCP） | 已测（真实子进程 `additional_context`） | 在 `cmh-peer` 虚拟机使用真实打包安装的 `linux-arm64` 客户端与本地回环 Hub 实测通过 |
| **Windsurf**（隔离单测与 Ubuntu ARM64 VM） | 已测（Cascade JSONL，跳过 `.pb`） | 已测（Cascade JSONL） | 已测（真实子进程 Hook，静默 `{}`） | 已测（真实 HTTP MCP `serverUrl`） | **不支持**（`recall_event=None`） | Windsurf Hook 不支持向当前轮回注上下文，明确标注仅自动写入 + MCP 按需读取，专有 `.pb` 二进制历史明确跳过；**本机未安装 Windsurf 桌面客户端，未执行实机 GUI 验收** |
| **Linux `arm64` 客户端**（Ubuntu 24.04 VM） | 已测（Cursor/Windsurf 合成） | 已测（Cursor/Windsurf 合成） | 已测（子进程 Hook） | 已测（HTTP MCP） | 已测（Cursor 子进程） | `cmh-peer` 实测 `install.py --verify-only` 与完整安装（前置安装 `python3.12-venv`），5 个 CLI `--help` 正常；真实 `systemd --user` 完成 `install`（`0o600`）→ `start`（正 PID、`is-active: active`）→ `status` → `stop` → `uninstall`（移除 unit），缺失总线时精确报错 `service_session_unavailable` |
| **Linux `amd64` 客户端** | 仅单测/打包验证 | 仅单测/打包验证 | 仅单测/打包验证 | 仅单测/打包验证 | 仅单测/打包验证 | 打包与清单架构映射（`x86_64 -> amd64`）已通过单测，**未在物理或虚拟 Linux x64 桌面执行实机安装与运行验收** |
| **Intel Mac（`darwin/x86_64`）** | 不支持（无客户端包） | 不支持（无客户端包） | 不支持（无客户端包） | 仅配置路径/契约单测（HTTP MCP） | 不支持（无客户端包） | `connect.client_platform()` 保持 fail-closed 返回 `None`，避免下发无法运行的二进制包；**无物理 Intel Mac 硬件实测** |

## 实测结果摘要

1. **本机 Cursor `3.29.9` 隔离探针**（临时目录，未改动日常配置）：
   - `cursor_present: true`，`mcp_status: "connected"`，`session_briefs_hit: true`，`memory_search_ok: true`，`same_conversation_additional_context: true`，`hook_lifecycle: "install->upgrade->disable_ok"`，`history_queued: 1`，`incremental_queued: 1`。
2. **`cmh-peer` Ubuntu 24.04 `aarch64` 真实安装包与回环 Hub 探针**：
   - 安装前置条件：原厂 Ubuntu `python3.12` 缺少 `ensurepip`，安装 `python3.12-venv` 后 `install.py --verify-only` 与完整安装均退出 `0`，`pip check` 报告无损坏依赖。
   - 脱敏结果：`client_platform: ["linux", "arm64", "cloud-memory-hub-linux-client"]`；`systemd_user: {unit_mode: "0o600", started_pid_positive: true, is_active: "active", stopped: true, uninstalled: true, missing_bus_error: "service_session_unavailable"}`；`cursor_mcp_configured: true`、`windsurf_mcp_configured: true`；真实子进程 `cursor-hook` 写入并命中下一轮 `additional_context`；真实子进程 `windsurf-hook` 静默返回 `{}`（退出码 `0`）；`mcp==2.3.0` `streamable_http_client` 调用 `memory_status` 与 `session_briefs` 命中标记；Cursor 与 Windsurf 历史导入与增量采集均入队 `[1, 1]`；停用钩子保留预置用户条目。
   - 清理：核实 `cmh-peer` 的 `~/.config/systemd/user` 无残留测试单元，删除临时安装目录与主机临时构建包目录并停止 `cmh-peer`；未影响正在运行 `#80` 长测的 `cmh-arm64`。
3. **自动测试**：
   - 固定上游 Cursor 测试 **6 项通过（0.61s）**。
   - 针对性 Hub、客户端分发、发行回执与双语文档测试均通过（精确数量见 [验证计划](../verification.md)）。
   - 控制台 Vitest **16 文件 / 56 项通过**（`ask-and-history.test.tsx` 与 `i18n.test.tsx` 含 10 项 `adapter_id` 校验）且生产构建通过。

## 未覆盖项（不计为通过）

- **已登录 Cursor 桌面 GUI 端到端会话**：本机隔离探针仅验证 CLI 与配置文件路径，未操作用户正在使用的 Cursor 登录态与界面。
- **Windsurf 实体桌面客户端**：本机未安装 Windsurf，仅完成合成样本、子进程 Hook 与 MCP 配置验证。
- **物理 Linux `amd64` 桌面端与物理 Intel Mac**：未在对应实体硬件完成安装与交互验收。
