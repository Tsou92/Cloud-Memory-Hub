[English](AGENT_INSTALL.en.md) · **简体中文**

# 交给 AI Agent 一键部署与接入指南

> 本文档面向 **Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes** 等具备终端能力的 AI Agent。用户只需把本仓库地址或本文件交给 Agent，即可按以下标准流程完成环境探测、一次确认、服务端部署与本机接入。

## 执行原则（Agent 必须遵守）

1. **先探测、再确认一次**：只读检查本机环境，将探测结果与拟执行动作汇总给用户确认后再动手部署或修改配置。
2. **不读取、不索要、不记录密钥**：SSH 口令、NAS 管理员密码、模型 API Key 均由用户自己在终端提示或浏览器页面完成输入；绝不写入日志文件、仓库或对话摘要。
3. **只用官方锁定脚本与校验制品**：不手写替代 Docker Compose、不关闭 TLS 校验、不跳过 SHA-256 校验。
4. **明确平台边界**：
   - 客户端设备级自动记忆支持 **Apple Silicon Mac（arm64）**、**Windows（amd64）** 与 **Linux（x64/arm64，`systemd --user` 后台服务，Debian/Ubuntu 需先安装 `python3.12-venv`）**；Cursor 支持设备级 Hook 与 `additional_context` 召回，Windsurf 支持静默自动写入与 HTTP MCP 按需读取（无轮次内回注接口，跳过专有 `.pb` 历史）；Intel Mac（`darwin/x86_64`）仅提供零依赖 HTTP MCP / Skill 接入。
   - 服务端 NAS 发行镜像支持 **Linux amd64** 与 **Linux arm64** Docker（实体 ARM64 NAS 验收独立追踪于 `#80`）；本机 Docker 需启用 Linux 容器。

---

## 第一步：只读探测本机环境

依次执行只读检查（不修改任何文件）：

1. **操作系统与架构**：确认是否为 macOS arm64 或 Windows amd64。
2. **本机 Docker**：检查 `docker info` 与 `docker compose version` 是否可用。
3. **已有 SSH NAS 别名（仅列别名，不读私钥）**：若 `~/.ssh/config` 存在，仅提取其中的 `Host` 名称（排除 `*`），方便用户直接选择已有 NAS 别名。
4. **已安装的受支持 Agent**：检查本机是否存在 Claude Code、Codex、OpenCode、Antigravity、DeepSeek Harness、WorkBuddy、Hermes。

---

## 第二步：向用户确认一次部署方式

将探测结果简要呈现给用户，只确认以下两项：

1. **部署位置**：
   - **部署到 NAS Docker（推荐，跨设备共享）**：请用户确认 NAS 的 SSH 目标（如 `USER@NAS` 或探测到的 SSH 别名）。
   - **部署到本机 Docker（仅本机使用）**：需确认本机 Docker 已启动。
2. **首次初始化方式**：告知部署完成后会在浏览器打开管理页，用户需自行设置管理员密码并配置模型 API。

---

## 第三步：执行官方安装脚本

使用与 [README](README.md#在-nas-安装发行版) 相同的正式锁定安装入口：

### 方案 A：部署到 NAS Docker

- **Apple Silicon Mac 终端**：
  ```sh
  (cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
  ```
- **Windows PowerShell**：
  ```powershell
  & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
  ```

### 方案 B：部署到本机 Docker

- **Apple Silicon Mac 终端**：
  ```sh
  (cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
  ```
- **Windows PowerShell**：
  ```powershell
  & ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.31/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
  ```

部署失败时原样汇报安装器返回的错误与缺失前置条件，不要绕过校验。详见 [NAS 与本机安装说明](docs/nas-installation.md)。

---

## 第四步：网页初始化与设备配对

1. 将安装器输出的管理页地址（如 `https://<nas-tailscale>/hub` 或 `http://127.0.0.1:8800/hub`）提供给用户。
2. 请用户在浏览器中完成：
   - 使用初始账号 `admin` 登录后立即修改管理员密码；
   - 在「系统设置 → 模型配置」配置并测试用于记忆提炼与问答的模型；
   - 进入「设备与接入」，点击「连接电脑」，选择「自动检测本机 Agent」生成一次性配对命令。
3. 用户将配对命令交回 Agent 后，Agent 执行该命令完成本机客户端安装、后台同步服务启动与所有已检测宿主的设备级接入，并提醒用户按宿主提示确认钩子信任或重启桌面应用（例如 Codex 审查新钩子、重启 DeepSeek Harness 桌面端）。详见 [客户端接入指南](docs/client-installation.md)。

---

## 第五步：让当前 Git 仓库自动归属项目（免手工复制指纹）

如果希望某个代码仓库及其 worktree 的对话自动归属到指定项目（而不是落入「个人记忆」）：

1. 在目标仓库目录运行：
   ```sh
   cloud-memory-setup repository-key
   ```
   若本机已配对单一 Hub（或显式传入 `--config-file <agent.json>`），输出会同时包含 `repository_key` 和直达链接 `register_url`。
2. 让用户打开 `register_url`（形如 `<Hub地址>/hub?view=devices&repository_key=<64位指纹>`）：管理页会自动展开「让仓库自动归属当前项目」并预填指纹，选择目标项目后点击一次「登记仓库」即可生效。
