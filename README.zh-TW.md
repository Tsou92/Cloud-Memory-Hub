<h1 align="center">Cloud Memory Hub</h1>

<p align="center">
  <img src="assets/brand/banner.svg" alt="Cloud Memory Hub — 共享專案記憶，接續下一輪。Docker、MCP 與工作階段接續。" width="1280">
</p>

<p align="center"><strong>共享專案記憶，接續下一輪。</strong></p>

<p align="center">
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest"><img src="https://img.shields.io/github/v/release/Tsou92/Cloud-Memory-Hub?style=flat-square&amp;color=5644cb" alt="最新發行版"></a>
  <a href="LICENSE"><img src="https://img.shields.io/badge/License-Apache--2.0-64748b?style=flat-square" alt="Apache-2.0"></a>
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml"><img src="https://github.com/Tsou92/Cloud-Memory-Hub/actions/workflows/quality.yml/badge.svg?branch=main" alt="Tests / CI"></a>
  <a href="docs/agent-access.md"><img src="https://img.shields.io/badge/MCP-Ready-106e88?style=flat-square" alt="MCP Ready"></a>
  <a href="https://memoryhub.tsounas.cn"><img src="https://img.shields.io/badge/Website-Cloud_Memory_Hub-5644cb?style=flat-square" alt="產品主頁"></a>
</p>

<p align="center">
  <a href="README.md">English</a> ·
  <a href="README.zh-CN.md">简体中文</a> ·
  <strong>繁體中文</strong> ·
  <a href="README.es.md">Español</a> ·
  <a href="README.ja.md">日本語</a> ·
  <a href="README.ko.md">한국어</a> ·
  <a href="README.fr.md">Français</a> ·
  <a href="README.de.md">Deutsch</a>
</p>

Cloud Memory Hub 是可部署在 **NAS 或本機 Docker** 上的開源服務。每台電腦配對一次，受支援的 Agent 即可從一般工作階段同步可見訊息，並在下一輪召回相關記憶。共享專案可關聯 Git 儲存庫，也可以單獨配對一個專案。需要更多細節時，可透過 MCP 讀取 Markdown 原文、寫入記憶或儲存任務交接。

<p align="center">
  <a href="https://memoryhub.tsounas.cn">產品主頁</a> ·
  <a href="AGENT_INSTALL.md">交給 Agent 部署</a> ·
  <a href="#首次部署">首次部署</a> ·
  <a href="#mcp-setup">MCP 設定</a> ·
  <a href="docs/client-installation.md">接入指南</a> ·
  <a href="https://github.com/Tsou92/Cloud-Memory-Hub/issues">問題回報</a>
</p>

## 為什麼使用它

| 常見情境 | 單機／單 Agent 工作階段 | Cloud Memory Hub |
| --- | --- | --- |
| 在 Claude Code 定下方案，改用另一台電腦上的 Codex | 需要重新解釋目標和已完成的工作 | 同專案、已設定鉤子的 Codex 可在下一輪召回相關工作階段摘要 |
| 本輪結束時網路暫時無法連線 | 依賴目前裝置的上下文與記錄 | 已過濾的事件儲存在本機待傳佇列，重新連線後補傳 |
| 想讓另一端按原進度繼續任務 | 手動複製下一步和阻塞事項 | 用 MCP 儲存結構化交接，由同專案授權的裝置按 `handoff_id` 讀取 |

## 工作階段如何接續

[![Cloud Memory Hub 工作階段接續架構圖](assets/brand/architecture-handoff.svg)](assets/brand/architecture-handoff.svg)

1. **本機排隊。** Claude Code 的專案鉤子擷取獲准的可見提示與最終回答，經憑證過濾後寫入 `LocalOutbox`。
2. **Hub 接納。** 連線元件提交事件，Hub 核驗裝置、專案與來源授權，按穩定事件身分處理重投，回傳持久回執。
3. **下一輪召回。** 另一台裝置上的 Codex 透過已啟用的專案鉤子召回相關摘要 `session_briefs`。需要詳情時，用 `session_markdown` 分頁讀取。
4. **非同步長期記憶提煉。** 設定模型後，MemHub Core 佇列在背景提煉長期記憶，產物可透過 `memory_search` 查詢。工作階段摘要在原文接納後即可讀取。
5. **顯式 MCP 交接。** 需要指定交接時，A 端可獨立呼叫 `handoff_save` 儲存目標、進展與下一步，B 端用接納後回傳的 `handoff_id` 呼叫 `handoff_load`。

> **實驗版本。** 請保留獨立記憶來源。完整歷史自動匯入目前按 `source_root` 顯式支援 Claude Code／Codex／DSH 工作階段。附件解析目前限歷史匯入時可選的本機 PDF 文字層與純文字抽取。斷網時顯式讀取僅可使用本機上次成功讀到的快取副本，跨端自動召回需要連線。外部模型的資料流向見[資料與隱私](docs/data-and-privacy.md)。

<a id="首次部署"></a>

## 首次部署

**交給 AI Agent 自動部署（推薦）。** 直接把本儲存庫連結或 [AGENT_INSTALL.md](AGENT_INSTALL.md) 傳給你的 Claude Code / Codex / OpenCode / Antigravity / DeepSeek Harness / WorkBuddy / Hermes，Agent 會先唯讀探測本機系統、Docker 與 SSH NAS 別名，向你確認一次後呼叫官方鎖定腳本完成部署、配對與儲存庫歸屬引導。

**Apple Silicon Mac 安裝精靈。** 在含精靈附件的發行版中下載 `cloud-memory-hub-setup-<tag>-macos-arm64.zip`。校驗後解壓並打開 `Cloud Memory Hub.command`，選擇本機 Docker 或 NAS。精靈內建 Python，先檢查所選路徑，再提示補齊環境。 [發行附件](https://github.com/Tsou92/Cloud-Memory-Hub/releases/latest) · [使用和本機建置](docs/nas-installation.md#从干净电脑启动安装向导)

**Windows NAS 安裝精靈。** 在 PowerShell 執行下方指令，按提示輸入 NAS 的 SSH 資訊並檢查環境。電腦無需預裝 Docker 或 Python。 [精靈使用說明](docs/nas-installation.md#windows-nas-安装向导)

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Wizard
```

已有 Hub 可在原執行個體上升級。支援背景更新的發行版在「系統設定 → 版本更新」顯示可用版本。 [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) · [升級指南](docs/development-runtime.md#已有实例升级保持配置和身份)

<a id="在-nas-安装发行版"></a>

## 🚀 一條指令部署 NAS

在 NAS 開啟 Docker Compose 和 SSH，並準備已登入的 Tailscale 或可存取的 HTTPS 入口。NAS 上還需要 `curl`、`sha256sum`、`tar`、`flock` 和 `python3`，安裝器只檢查、不代裝。在任意目錄執行對應電腦系統的指令，把 `USER@NAS` 換成 NAS 的 SSH 使用者名稱與位址，或已有的 SSH 別名。

指令使用 [v0.1.30 的正式附件](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30)。

**Mac / Linux 終端機**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --nas USER@NAS --nas-only)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Nas 'USER@NAS'
```

也可以把填好 NAS 位址的指令傳給能執行對應終端機的 Agent，請它原樣執行一次，等安裝器回傳後告訴你管理頁位址或具體錯誤。安裝器負責環境檢查、下載、校驗和啟動。

1. 等安裝器輸出管理頁位址。首次執行需要下載並匯入映像檔。
2. 在安裝器打開的初始化頁輸入 `admin`，設定自己的新密碼後進入後台。
3. 進入後台「裝置與接入」，點擊「連接電腦」。按頁面給出的指令配對本機。

安裝器會識別 NAS 上的原生 Tailscale 或單個官方 Tailscale 容器。[首裝參數與手動部署](docs/nas-installation.md) · [已有執行個體升級](docs/development-runtime.md#已有实例升级保持配置和身份)

<details>
<summary>沒有 NAS？部署到本機 Docker</summary>

啟動 Docker Engine 或 Docker Desktop，並使用 Linux 容器。管理頁預設為 `http://127.0.0.1:8800/hub`，僅本機可存取。

**Mac / Linux 終端機**

```sh
(cmh_installer=$(mktemp) && trap 'rm -f "$cmh_installer"' 0 && cmh_fetch() { curl -q -fsSL --proto '=https' --proto-redir '=https' --connect-timeout 12 --max-time 45 "$@" https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.sh -o "$cmh_installer"; } && (cmh_fetch || cmh_fetch --noproxy '*') && sh "$cmh_installer" --local)
```

**Windows PowerShell**

```powershell
& ([scriptblock]::Create([Text.Encoding]::UTF8.GetString((Invoke-WebRequest -UseBasicParsing -ErrorAction Stop -TimeoutSec 60 -MaximumRedirection 0 'https://raw.githubusercontent.com/Tsou92/Cloud-Memory-Hub/v0.1.30/scripts/bootstrap-install.ps1').RawContentStream.ToArray()).TrimStart([char]0xFEFF))) -Local
```

</details>

## 🔌 三步驟使用

1. **產生連線。** 在 Hub 的「裝置與接入」點擊「連接電腦」，為每台電腦分別產生連結。
2. **安裝連線。** 在目標電腦執行頁面產生的一條指令。安裝器可自動偵測本機支援的 Agent。按宿主提示審查鉤子或重新載入外掛。
3. **開始工作階段。** 在受支援的 Agent 中打開任意目錄或空白工作階段。Hub 會按目前問題召回相關記憶，並在回答結束後同步可見內容。後台可檢視最近鉤子和 Hub 回執。詳見[接入指南](docs/client-installation.md)。

工作階段接續傳遞任務上下文。通用 MCP 也提供顯式讀取與交接工具；本機舊歷史與其他宿主的採集範圍見[接入指南](docs/client-installation.md)。

<a id="mcp-setup"></a>

## 設定 Claude Code 和 Codex 的 MCP

在 Hub 的「裝置與接入」為 Claude Code 或 Codex 產生連線，複製頁面給出的安裝指令到目標電腦，然後重新載入 MCP。檢查工具清單是否包含 `session_briefs` 和 `handoff_save`。使用裝置級自動記憶時，Codex 首次按宿主提示審查並信任使用者級鉤子。

<details>
<summary>手動設定 Mac 用戶端（JSON / TOML）</summary>

先安裝 Mac 用戶端並在 Hub 下載本裝置的配對檔案。替換以下預留位置路徑，再用匯入後回傳的 `config_file` 產生設定。將對應輸出合併到既有戶端設定。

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

連線憑證由已配對的私有設定管理。完成設定後重新載入 MCP 或打開新工作階段。遠端 HTTP MCP、Linux／Windows 接入及本機補傳見[用戶端文件](docs/client-installation.md)，工具參數與授權見 [Agent 接入文件](docs/agent-access.md)。

</details>

## ✅ 目前支援範圍

| 能力 | 已做到什麼 |
| --- | --- |
| 跨裝置共享與交接 | 已有真實 NAS、兩台 Mac 的 MCP 讀寫與任務交接驗證；不同版本的複驗範圍見[驗收記錄](docs/reviews/2026-11-10-final-artifact-acceptance.md)。 |
| 裝置級自動記憶 | 每台電腦配對一次，一般目錄和空白工作階段也可參與接續。Claude Code、Codex、OpenCode、Hermes、WorkBuddy 的實際驗證範圍見[驗證記錄](docs/verification.md)。 |
| Claude Code CLI / Codex 桌面 | Apple Silicon Mac 可安裝專案鉤子。Codex 桌面已在 NAS 上用兩個真實聊天驗證自動上傳與接續；新專案首次按宿主提示信任鉤子。 |
| 其他接入方式 | DeepSeek Harness 支援使用者級外掛。T3 Code 支援按專案接入與來源增量採集。通用 Agent 可透過 MCP / Skill 按需讀寫。見[接入指南](docs/client-installation.md)。 |
| 網頁與備份 | 管理專案、記憶、原文、裝置連線和備份；還原操作與演練範圍見[備份與還原](docs/backup-and-recovery.md)。 |

記憶提煉需要可用的模型介面。使用外部 API 時，相關內容會傳送給你設定的服務商；金鑰只填在自己的 Hub 設定頁，不要放進共享記憶或公開儲存庫。

## 📚 常用文件

> 註：`docs/` 與 `AGENT_INSTALL.md` 中的詳細文件目前以簡體中文維護。

| 想做什麼 | 去這裡 |
| --- | --- |
| 首次部署、升級或排查 NAS 服務 | [讓 Agent 幫你安裝](docs/nas-installation.md) · [執行指南](docs/development-runtime.md) |
| 連接 Agent、啟用進階本機採集 | [裝置與 Agent 接入](docs/client-installation.md) · [自動召回](docs/agent-recall.md) |
| 設定備份、還原歷史版本 | [備份與還原](docs/backup-and-recovery.md) |
| 了解資料存在哪、何時傳給外部模型 | [資料會去到哪裡](docs/data-and-privacy.md) |
| 忘記後台密碼 | [重設管理員密碼](docs/development-runtime.md#忘记管理员密码) |
| 查看已完成與待完成能力 | [發布計畫](docs/release-plan.md) · [需求說明](docs/requirements.md) |
| 參與開發或回報安全問題 | [貢獻指南](CONTRIBUTING.md) · [工程規範](docs/engineering.md) · [安全說明](SECURITY.md) |

<details>
<summary>實測證據、架構與開發檢查</summary>

歷史記錄保留各自的版本與測試邊界，不等同於每個新發行包都已涵蓋全部情境。

| 內容 | 入口 |
| --- | --- |
| 正式製品與真實裝置驗收 | [最終製品驗收](docs/reviews/2026-11-10-final-artifact-acceptance.md) · [一次性連結接入](docs/reviews/2026-11-10-one-link-onboarding.md) |
| 雙機、Claude CLI 與自動召回 | [用戶端實測](docs/reviews/2026-11-10-self-service-clients.md) · [下一輪與重連](docs/reviews/2026-11-10-next-turn-and-reconnect.md) |
| 網頁、模型與還原 | [首次網頁使用](docs/reviews/2026-11-10-browser-first-use.md) · [模型設定](docs/reviews/2026-11-10-model-catalog.md) · [自動備份](docs/reviews/2026-11-10-managed-backup.md) |
| 架構與上游複用 | [架構](docs/architecture/overview.md) · [Hy-Memory / MemHub 複用清單](docs/research/upstream-assessment.md) |
| 官網與品牌物料 | [產品主頁](https://memoryhub.tsounas.cn) · [品牌規範與素材](docs/brand/BRAND_GUIDELINES.md) |
| 稽核與修復 | [2026-11-16 稽核修復](docs/reviews/2026-11-16-audit-fixes.md) |
| 完整測試與歷史設計記錄 | [驗證計畫](docs/verification.md) · [開發及執行檢查](docs/development-runtime.md#可复现验证) |

開發前閱讀[貢獻指南](CONTRIBUTING.md)。基礎檢查為 `make check`；執行時、上游、容器與真實 Agent 驗收按變更分別執行，基礎檢查通過不代表所有產品能力都已驗收。

</details>

## 授權與致謝

自有原始碼採用 **Apache-2.0**，見 [LICENSE](LICENSE) 和 [NOTICE](NOTICE)。記憶核心複用 [Hy-Memory / MemHub](https://github.com/Tencent-Hunyuan/Hy-Memory)，固定上游版本、修補程式及第三方授權隨發行保留。
