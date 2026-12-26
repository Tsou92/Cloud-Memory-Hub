<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — 共享项目记忆，接续下一轮。Docker、MCP 与会话接续。" width="1280">
</p>

<p align="center"><strong>共享项目记忆，接续下一轮。</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="最新发行版"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="产品主页"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <strong>简体中文</strong> ·
  <a href="README.zh-TW.md">繁體中文</a> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub 是可部署在 **NAS 或本机 Docker** 上的开源服务。每台电脑配对一次，受支持的 Agent 即可从普通会话同步可见消息，并在下一轮召回相关记忆。共享项目可关联 Git 仓库，也可以单独配对一个项目。需要更多细节时，可通过 MCP 读取 Markdown 原文、写入记忆或保存交接。

<p align="center">
  <a href="https://memoryhub.tsounas.cn">产品主页</a> ·
  <a href="AGENT_INSTALL.md">交给 Agent 部署</a> ·
  <a href="#首次部署">首次部署</a> ·
  <a href="#mcp-setup">MCP 配置</a> ·
  <a href="docs/client-installation.md">接入指南</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">问题反馈</a>
</p>

## 为什么用它

| 常见场景 | 单机／单 Agent 会话 | Cloud Memory Hub |
| --- | --- | --- |
| 在 Claude Code 定下方案，改用另一台电脑上的 Codex | 需要重新解释目标和已完成的工作 | 同项目、已配置钩子的 Codex 可在下一轮召回相关会话摘要 |
| 本轮结束时网络暂时不可用 | 依赖当前设备的上下文和记录 | 已过滤的事件保存在本地待传队列，重连后补传 |
| 想让另一端按原进度继续任务 | 手动复制下一步和阻塞事项 | 用 MCP 保存结构化交接，由同项目授权的设备按 `handoff_id` 读取 |

## 会话如何接续

[![Cloud Memory Hub 会话接续架构图](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **本地排队。** Claude Code 的项目钩子捕获获准的可见提示和最终回答，经凭证过滤后写入 `LocalOutbox`。
2. **Hub 接纳。** 连接组件提交事件，Hub 核验设备、项目与来源授权，按稳定事件身份处理重投，返回持久回执。
3. **下一轮召回。** 另一台设备上的 Codex 通过已启用的项目钩子召回相关摘要 `session_briefs`。需要详情时，用 `session_markdown` 分页读取。
4. **异步长期记忆提炼。** 配置模型后，MemHub Core 队列在后台提炼长期记忆，产物可通过 `memory_search` 查询。会话摘要在原文接纳后即可读取。
5. **显式 MCP 交接。** 需要指定交接时，A 端可独立调用 `handoff_save` 保存目标、进展和下一步，B 端用接纳后返回的 `handoff_id` 调用 `handoff_load`。

> **实验版本。** 请保留独立记忆来源。完整历史自动导入目前按 `source_root` 显式支持 Claude Code／Codex／DSH 会话。附件解析目前限历史导入时可选的本地 PDF 文本层与纯文本抽取。断网时显式读取只可使用本机上次成功读到的缓存副本，跨端自动召回需要在线。外部模型的数据流向见[数据与隐私](docs/data-and-privacy.md)。

## 首次部署

**交给 AI Agent 自动部署（推荐）。** 直接把本仓库链接或 [AGENT_INSTALL.md](AGENT_INSTALL.md) 发给你的 Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes，Agent 会先只读探测本机系统、Docker 与 SSH NAS 别名，向你确认一次后调用官方锁定脚本完成部署、配对与仓库归属引导。

**Apple Silicon Mac 安装向导。** 在含向导附件的发行版中下载 `cloud-memory-hub-setup-<tag>-macos-arm64.zip`。校验后解压并打开 `Cloud Memory Hub.command`，选择本机 Docker 或 NAS。向导自带 Python，先检查所选路径，再提示补齐环境。 [发行附件](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [使用和本地构建](docs/nas-installation.md#从干净电脑启动安装向导)

**Windows NAS 安装向导。** 在 PowerShell 运行下方命令，按提示输入 NAS 的 SSH 信息并检查环境。电脑无需预装 Docker 或 Python。 [向导使用说明](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

已有 Hub 可在原实例上升级。支持后台更新的发行版在「系统设置 → 版本更新」显示可用版本。 [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [升级指南](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 一条命令部署 NAS

在 NAS 开启 Docker Compose 和 SSH，并准备已登录的 Tailscale 或可访问的 HTTPS 入口。NAS 上还需要 `curl`、`sha256sum`、`tar`、`flock` 和 `python3`，安装器只检查、不代装。在任意目录运行对应电脑系统的命令，把 `USER@NAS` 换成 NAS 的 SSH 用户名与地址，或已有的 SSH 别名。

命令使用 [v0.1.30 的正式附件](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30)。

<!-- website-install:nas -->

**Mac / Linux 终端**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

<!-- /website-install -->

也可以把填好 NAS 地址的命令发给能运行对应终端的 Agent，请它原样执行一次，等安装器返回后告诉你管理页地址或具体错误。安装器负责环境检查、下载、校验和启动。

1. 等安装器输出管理页地址。首次运行需要下载并导入镜像。
2. 在安装器打开的初始化页输入 `admin`，设置自己的新密码后进入后台。
3. 进入后台「设备与接入」，点击「连接电脑」。按页面给出的命令配对本机。

安装器会识别 NAS 上的原生 Tailscale 或单个官方 Tailscale 容器。[首装参数与手动部署](docs/nas-installation.md) · [已有实例升级](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>没有 NAS？部署到本机 Docker</summary>

启动 Docker Engine 或 Docker Desktop，并使用 Linux 容器。管理页默认是 `http://127.0.0.1:8800/hub`，仅本机可访问。

<!-- website-install:local -->

**Mac / Linux 终端**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

<!-- /website-install -->

</details>

## 🔌 三步使用

1. **生成连接。** 在 Hub 的「设备与接入」点击「连接电脑」，为每台电脑分别生成链接。
2. **安装连接。** 在目标电脑运行页面生成的一条命令。安装器可以自动检测本机支持的 Agent。按宿主提示审查钩子或重新加载插件。
3. **开始会话。** 在受支持的 Agent 中打开任意目录或空白会话。Hub 会按当前问题召回相关记忆，并在回答结束后同步可见内容。后台可查看最近钩子和 Hub 回执。详见[接入指南](docs/client-installation.md)。

会话接续传递任务上下文。通用 MCP 也提供显式读取和交接工具；本机旧历史与其他宿主的采集范围见[接入指南](docs/client-installation.md)。

<a id="mcp-setup"></a>

## 配置 Claude Code 和 Codex 的 MCP

在 Hub 的「设备与接入」为 Claude Code 或 Codex 生成连接，复制页面给出的安装命令到目标电脑，然后重新加载 MCP。检查工具列表是否包含 `session_briefs` 和 `handoff_save`。使用设备级自动记忆时，Codex 首次按宿主提示审查并信任用户级钩子。

<details>
<summary>手动配置 Mac 客户端（JSON / TOML）</summary>

先安装 Mac 客户端并在 Hub 下载本设备的配对文件。替换以下占位路径，再用导入后返回的 `config_file` 生成配置。将对应输出合并到既有客户端配置。

```sh
"/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json" --format codex
```

**Claude Code（JSON）**

```json
{
  "mcpServers": {
    "cloud-memory-hub": {
      "command": "/path/to/installed/bin/cloud-memory-mcp",
      "args": ["--config-file", "/path/to/private/agent.json"]
    }
  }
}
```

**Codex（TOML）**

```toml
[mcp_servers.cloud-memory-hub]
command = "/path/to/installed/bin/cloud-memory-mcp"
args = ["--config-file", "/path/to/private/agent.json"]
```

连接凭证由已配对的私有配置管理。完成配置后重新加载 MCP 或打开新会话。远程 HTTP MCP、Linux／Windows 接入及本地补传见[客户端文档](docs/client-installation.md)，工具参数与授权见 [Agent 接入文档](docs/agent-access.md)。

</details>

## ✅ 当前支持范围

| 能力 | 已做到什么 |
| --- | --- |
| 跨设备共享与交接 | 已有真实 NAS、两台 Mac 的 MCP 读写与任务交接验证；不同版本的复验范围见[验收记录](docs/reviews/2026-11-10-final-artifact-acceptance.md)。 |
| 设备级自动记忆 | 每台电脑配对一次，普通目录和空白会话也可参与接续。Claude Code、Codex、OpenCode、Hermes、WorkBuddy 的实际验证范围见[验证记录](docs/verification.md)。 |
| Claude Code CLI / Codex 桌面 | Apple Silicon Mac 可安装项目钩子。Codex 桌面已在 NAS 上用两个真实聊天验证自动上传与接续；新项目首次按宿主提示信任钩子。 |
| 其他接入方式 | DeepSeek Harness 支持用户级插件。T3 Code 支持按项目接入和来源增量采集。通用 Agent 可通过 MCP / Skill 按需读写。见[接入指南](docs/client-installation.md)。 |
| 网页与备份 | 管理项目、记忆、原文、设备连接和备份；恢复操作与演练范围见[备份与恢复](docs/backup-and-recovery.md)。 |

记忆提炼需要可用的模型接口。使用外部 API 时，相关内容会发送给你配置的服务商；密钥只填在自己的 Hub 设置页，不要放进共享记忆或公开仓库。

## 📚 常用文档

| 想做什么 | 去这里 |
| --- | --- |
| 首次部署、升级或排查 NAS 服务 | [让 Agent 帮你安装](docs/nas-installation.md) · [运行指南](docs/development-runtime.md) |
| 连接 Agent、启用高级本地采集 | [设备与 Agent 接入](docs/client-installation.md) · [自动召回](docs/agent-recall.md) |
| 配置备份、恢复历史版本 | [备份与恢复](docs/backup-and-recovery.md) |
| 了解数据存在哪、何时发给外部模型 | [数据会去到哪里](docs/data-and-privacy.md) |
| 忘记后台密码 | [重置管理员密码](docs/development-runtime.md#忘记管理员密码) |
| 查看已完成与待完成能力 | [发布计划](docs/release-plan.md) · [需求说明](docs/requirements.md) |
| 参与开发或报告安全问题 | [贡献指南](CONTRIBUTING.md) · [工程规范](docs/engineering.md) · [安全说明](SECURITY.md) |

<details>
<summary>实测证据、架构与开发检查</summary>

历史记录保留各自的版本与测试边界，不等同于每个新发行包都已覆盖全部场景。

| 内容 | 入口 |
| --- | --- |
| 正式制品与真实设备验收 | [最终制品验收](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [一次性链接接入](docs/reviews/2026-11-10-one-link-onboarding.md) |
| 双机、Claude CLI 与自动召回 | [客户端实测](docs/reviews/2026-11-10-self-service-clients.md) · [下一轮与重连](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| 网页、模型与恢复 | [首次网页使用](docs/reviews/2026-11-10-browser-first-use.md) · [模型配置](docs/reviews/2026-11-10-model-catalog.md) · [自动备份](docs/reviews/2026-11-10-managed-backup.md) |
| 架构与上游复用 | [架构](docs/architecture/overview.md) · [Hy-Memory / MemHub 复用清单](docs/research/upstream-assessment.md) |
| 官网与品牌物料 | [产品主页](https://memoryhub.tsounas.cn) · [品牌规范与素材](docs/brand/BRAND_GUIDELINES.md) |
| 审计与修复 | [2026-11-16 审计修复](docs/reviews/2026-11-16-audit-fixes.md) |
| 完整测试与历史设计记录 | [验证计划](docs/verification.md) · [开发及运行检查](docs/development-runtime.md#可复现验证) |

开发前阅读[贡献指南](CONTRIBUTING.md)。基础检查为 `make check`；运行时、上游、容器与真实 Agent 验收按变更分别执行，基础检查通过不代表所有产品能力都已验收。

</details>

## 许可证与致谢

自有源码采用 **Apache-2.0**，见 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。记忆核心复用 [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory)，固定上游版本、补丁及第三方许可随发行保留。
