# 交付里程碑

按退出条件推进，时间估算在上游基线和数据规模实测后补充。任何阶段失败都记录证据、缩小原因并修正方案，不静默降低已确认需求。

## 开发与验收队列（2026-12-27）

每次只领取一个 Issue，为它新建独立分支。本地验证通过、提交并记录证据后，标记为待合入，再领取下一项。每完成 5 项，汇总到一个批次分支，向 `main` 提交一个 PR。合并后关闭对应 Issue。首批为 #69～#73，后续按优先级和依赖安排。实际进度见 [GitHub Issues](https://github.com/Tsou92/Cloud-Memory-Hub/issues)。

多设备验证使用新建的隔离虚拟机，分别记录各端系统、身份、网络和测试结果。需要特定硬件的结论须标明覆盖范围。未通过或受阻的项目不计入批次完成数。

每项的需求编号、验收标准和证据入口见对应 Issue。[验证计划](verification.md)区分了合成用例、真实客户端和跨设备验收。表中的目标版本用于规划，发布内容以 [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) 为准。

| Issue | 编号 | 优先级 | 目标阶段 | 交付与验收重点 |
| --- | --- | --- | --- | --- |
| [#69](https://github.com/Tsou92/Cloud-Memory-Hub/issues/69) | I-01 | P0 | 近期 | 补齐 PR #68 的接续、补授权、缓存失效及隔离恢复回归，纳入首批合并。 |
| [#70](https://github.com/Tsou92/Cloud-Memory-Hub/issues/70) | I-02 | P0 | 近期 | 两种 Antigravity 转写文件名均可采集，保留路径、权限和可见内容检查。 |
| [#71](https://github.com/Tsou92/Cloud-Memory-Hub/issues/71) | I-03 | P0 | 近期 | 修复备份页停服后无法执行的命令，在隔离卷验证加密导出、演练及恢复。 |
| [#78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78) | F-01 | P0 | v0.2.0 门槛 | 在已登录的 DSH、Antigravity、WorkBuddy 和 Windows Codex 桌面逐项验收。 |
| [#79](https://github.com/Tsou92/Cloud-Memory-Hub/issues/79) | F-02 | P0 | v0.2.0 门槛 | 双物理机验证 60 秒接续、单机补授权、重连失效和 Mac 重装后补传。 |
| [#72](https://github.com/Tsou92/Cloud-Memory-Hub/issues/72) | I-04 | P1 | 近期 | 复现并消除记忆纠正、设备配对测试的偶发超时，重复运行前端套件。 |
| [#73](https://github.com/Tsou92/Cloud-Memory-Hub/issues/73) | I-05 | P1 | 近期 | 隔离无法安全解析的媒体事件，验证后续文本和其他会话能继续采集。 |
| [#74](https://github.com/Tsou92/Cloud-Memory-Hub/issues/74) | I-06 | P1 | 近期 | 完善管理员登录限速及旧版认证迁移，验证可用性与兼容性。 |
| [#75](https://github.com/Tsou92/Cloud-Memory-Hub/issues/75) | I-07 | P1 | 近期 | 按正式发行制品对齐发布计划、路线图及中英文官网的命令与下载链接。 |
| [#80](https://github.com/Tsou92/Cloud-Memory-Hub/issues/80) | F-03 | P1 | v0.2.0 门槛 | 验证 ARM64 NAS、真实容器回退和至少 24 小时并发运行。 |
| [#81](https://github.com/Tsou92/Cloud-Memory-Hub/issues/81) | F-04 | P1 | v0.2.x | 提供未决冲突的原文对照、裁决和审计，核对后续召回。 |
| [#82](https://github.com/Tsou92/Cloud-Memory-Hub/issues/82) | F-05 | P1 | v0.2.x | 分列历史导入与日常费用，纳入「问记忆」用量并核实单价。 |
| [#76](https://github.com/Tsou92/Cloud-Memory-Hub/issues/76) | I-08 | P2 | 维护 | 复核依赖更新 PR #57 和告警，只清理已核实合入且无在用工作的分支和工作树。 |
| [#83](https://github.com/Tsou92/Cloud-Memory-Hub/issues/83) | F-06 | P2 | v0.2.x | 为 OpenCode、WorkBuddy、Hermes 和独立 Antigravity 补齐可续传的历史导入。 |
| [#84](https://github.com/Tsou92/Cloud-Memory-Hub/issues/84) | F-07 | P2 | v0.2.x | 设计内部备份静态加密，显示校验结果、演练状态和恢复限制。 |
| [#85](https://github.com/Tsou92/Cloud-Memory-Hub/issues/85) | F-08 | P2 | v0.2.x | 为控制台、安装向导与核心安装排障文档提供中英文支持。 |
| [#86](https://github.com/Tsou92/Cloud-Memory-Hub/issues/86) | F-09 | P2 | v0.3.0+ | 验收附件提取、检索与删除，推进本地 OCR 与逐文件授权的视觉提炼。 |
| [#77](https://github.com/Tsou92/Cloud-Memory-Hub/issues/77) | I-09 | P3 | 维护 | 复用归档、权限校验和离线配置构造逻辑，保留原有行为及错误语义。 |
| [#87](https://github.com/Tsou92/Cloud-Memory-Hub/issues/87) | F-10 | P3 | v0.3.0+ | 完善生产力记录删除、旧日志审阅、长期离线设备和灾难恢复治理。 |
| [#88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88) | F-11 | P3 | v0.3.0+ | 逐项扩展 Cursor、Windsurf、Linux 桌面和 Intel Mac，分别验证读写能力。 |

## 跨设备接续与质量验证基线（2026-12-27 更新）

当前准备发布版本为 `v0.1.31`（纳入 PR #89、#90、#91 与 [PR #92](https://github.com/Tsou92/Cloud-Memory-Hub/pull/92) 共 16 项已完成 Issue，待打标并运行 `release.yml` 正式发布）；上一正式版为 [v0.1.30](https://github.com/Tsou92/Cloud-Memory-Hub/releases/tag/v0.1.30)（`5754fbd`，2026-12-09 发布，共 11 个发行附件，提供 `linux/amd64` 与 `linux/arm64` 镜像归档及 GHCR 多架构镜像 `ghcr.io/tsou92/cloud-memory-hub:v0.1.30`）。线上官网 `https://memoryhub.tsounas.cn` 部署于 `dpl_4LLpAwusM6uCMoAtaDcHdJw9A4kQ`（对应 `v0.1.30`）。实际设备的运行版本与真机复验单独记录。

首批五项（[#69](https://github.com/Tsou92/Cloud-Memory-Hub/issues/69)～[#73](https://github.com/Tsou92/Cloud-Memory-Hub/issues/73)）已通过 [PR #89](https://github.com/Tsou92/Cloud-Memory-Hub/pull/89)（`2ea92c2`）合入 `main`，依赖更新 [PR #57](https://github.com/Tsou92/Cloud-Memory-Hub/pull/57)（`1f56405`）已合入，第 2 批五项（[#74](https://github.com/Tsou92/Cloud-Memory-Hub/issues/74)～[#76](https://github.com/Tsou92/Cloud-Memory-Hub/issues/76)、[#81](https://github.com/Tsou92/Cloud-Memory-Hub/issues/81)、[#82](https://github.com/Tsou92/Cloud-Memory-Hub/issues/82)）已通过 [PR #90](https://github.com/Tsou92/Cloud-Memory-Hub/pull/90)（`865cea1`）合入 `main`，第 3 批五项通过 [PR #91](https://github.com/Tsou92/Cloud-Memory-Hub/pull/91)（`3499a26`）合入 `main`，第 4 批通过 [PR #92](https://github.com/Tsou92/Cloud-Memory-Hub/pull/92) 合入 `main`（关闭 `#87`，累计 16/20 项完成；`#78`、`#79`、`#80`、`#88` 保持开放待真机／实体硬件／长测验收）。

第 3 批五项已通过 [PR #91](https://github.com/Tsou92/Cloud-Memory-Hub/pull/91) 合入 `main`（`3499a26`），累计完成 15 项。交付内容如下。

1. 内部 `/backups` 静态加密评估与控制台校验／演练状态展示（[#84](https://github.com/Tsou92/Cloud-Memory-Hub/issues/84)，[ADR-0089](adr/0089-internal-backup-encryption-and-verification-status.md)）。
2. OpenCode、WorkBuddy、Hermes 与独立 Antigravity 显式授权历史导入与增量采集适配器（[#83](https://github.com/Tsou92/Cloud-Memory-Hub/issues/83)，[ADR-0090](adr/0090-four-host-history-import.md)）。
3. 管理后台、服务端登录／初始化／连接页、安装向导与核心安装排障文档中英文双语支持（[#85](https://github.com/Tsou92/Cloud-Memory-Hub/issues/85)，[ADR-0091](adr/0091-bilingual-console-wizard-and-docs.md)）。
4. 共享 `EvidenceArchive`、项目权限常量／辅助函数与 `HubConfig.for_offline` 去重重构（[#77](https://github.com/Tsou92/Cloud-Memory-Hub/issues/77)）。
5. 合成附件全生命周期验收（含修复首轮空对话快照彻底删除误判 `governance_purge_residue`）、附件 PII／凭证过滤、默认关闭的本地设计稿解析与离线 OCR（macOS `Vision`/`PDFKit`、其他平台 `tesseract`/`pdftoppm`）及逐文件明确授权的可选外部视觉提炼账本（[#86](https://github.com/Tsou92/Cloud-Memory-Hub/issues/86)，[ADR-0092](adr/0092-local-ocr-design-specs-and-opt-in-vision.md)）。

剩余未关项：已登录桌面 GUI 实机验收（[#78](https://github.com/Tsou92/Cloud-Memory-Hub/issues/78)）、双物理机全链路验收（[#79](https://github.com/Tsou92/Cloud-Memory-Hub/issues/79)）、实体 ARM64 NAS 与 24 小时观察（[#80](https://github.com/Tsou92/Cloud-Memory-Hub/issues/80)）。[#87](https://github.com/Tsou92/Cloud-Memory-Hub/issues/87)（[ADR-0093](adr/0093-productivity-purge-core-log-review-and-offline-dr.md)）已完成本地实现与隔离验收，[#88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88)（[ADR-0094](adr/0094-cursor-windsurf-linux-and-intel-mac-expansion.md)、[平台扩展验收](reviews/2026-12-27-platform-expansion.md)）已完成 Cursor、Windsurf、Linux `amd64`/`arm64`（含 `cmh-peer` 真实 `systemd --user` 与子进程 Hook/MCP 实测）与 Intel Mac MCP 边界交付（仍缺 Windsurf 桌面、物理 Intel Mac、物理 Linux `amd64` 桌面与已登录 Cursor GUI 实机验收，`#88` 保持开放），两者均随第 4 批 PR 合入。

前序首批交付摘要：

1. 接续质量、项目近况、冲突标记、单台补授权、重连按项目清除旧缓存与三卷恢复演练（#69，[ADR-0083](adr/0083-project-state-and-decision-conflicts.md)、[ADR-0084](adr/0084-offline-cache-invalidation.md)、[ADR-0085](adr/0085-isolated-backup-drill.md)）已通过隔离回归与单机原生验证。[#79 的 Mac 与新建虚拟机接续](reviews/2026-12-27-vm-continuity.md)已通过 100 次已有会话验证，并完成补授权、重连缓存失效和 Mac 正式包重装补传。两台物理机实测仍待完成；[#78 的桌面宿主升级版隔离兼容性复核](reviews/2026-12-27-desktop-compatibility.md)已覆盖 WorkBuddy `5.13.2`、DSH `0.3.0-rc.5` 与 Antigravity `2.43.1` 适配器／注册与 MCP 路径，已登录桌面 GUI 与 Windows Codex Desktop 验收仍待完成。
2. Antigravity `transcript_full.jsonl` 兼容（#70）、控制台加密备份与停服恢复命令修正（#71）、前端测试时序修复（#72）与四种来源媒体隔离续传（#73，[ADR-0086](adr/0086-isolate-unsupported-media.md)）已合并至 `main`，具体证据见[验证计划](verification.md)。
3. [#80 的 ARM64 隔离 Compose 切换与回退](reviews/2026-12-27-arm64-updates.md)已在新建虚拟机通过，实体 NAS 与 24 小时持续观察需独立验收。结合[客户端验收矩阵](reviews/2026-12-09-gui-verification-matrix.md)推进 v0.2.0 门槛。

## 2026-12-09 阶段记录

当时公开版为 `v0.1.28`（`5b5dac5`，2026-12-09 发布并已部署至日常 NAS）。`v0.1.14`～`v0.1.28` 在既有 G2/G3 闭环基础上连续交付了：

- **干净首装与受管更新（`v0.1.18`～`v0.1.21`）**：[ADR-0080](adr/0080-clean-first-run.md) 与 [ADR-0081](adr/0081-managed-release-updates.md)，提供 Apple Silicon Mac（arm64）与 Windows（amd64）自包含客户端安装包及受管升级检查，验证记录见[首装记录](reviews/2026-11-30-clean-first-run.md)和[更新记录](reviews/2026-11-30-managed-release-updates.md)。
- **设备级自动记忆与七类入口覆盖（`v0.1.22`～`v0.1.24`）**：[ADR-0082](adr/0082-device-automatic-memory.md)，实现一次配对多宿主、Git 仓库指纹自动归属、跨设备私有「个人记忆」、接入诊断卡片、总览接纳趋势与持久上传回执，已覆盖 Claude Code、Codex、OpenCode、Antigravity、DeepSeek Harness、WorkBuddy 与 Hermes 七类客户端入口。
- **召回质量、读取韧性与控制台收敛（`v0.1.25`～`v0.1.28`）**：
  - `v0.1.25`（`9b34262`）：升级 `session_briefs` 为内置 `bge-small-zh-v1.5` 语义与中文 2-gram／代码标识词法混合相关性打分及阈值过滤；修复 OpenAI 兼容模型无 `json_schema` 时「问记忆」JSON 提示与 SSE 错误透传；修复 `privacy.py` 对 Markdown 链接 URL 边界误判；新增 [AGENT_INSTALL.md](../AGENT_INSTALL.md) 引导与 `repository-key` 一键登记链接。
  - `v0.1.26`（`28b1ee0`）：修复搜索、分页与「问记忆」命中历史遗留空正文记录时的 `503 read_unavailable`，并将启用思考模式模型的「问记忆」`max_tokens` 预算提升至 `2048`。
  - `v0.1.27`（`02acb14`）：改造 `OutputLineage` 读取展示为 33 条有界广度优先追溯并复用同作用域图缓存，修复记忆库详情失败时残留旧卡内容的问题。
  - `v0.1.28`（`5b5dac5`）：统一管理后台全部 6 处下拉框为自定义深色 `<Select>` 组件（支持视口自适应翻转、键盘导航与弹窗内 `Escape` 防误关）。

产品优先支持 **Apple Silicon Mac（arm64）与 Windows（amd64）** 个人自托管体验。Cherry Studio 不再支持。Cursor／Windsurf、Linux 桌面客户端与 Intel Mac 见 F-11，商业化云 SaaS 延期。

仍未完成或尚未实机验证的项目（未执行项不计通过，逐项审计与可执行清单见[七类客户端能力审计与实机 GUI 验收手册](reviews/2026-12-09-gui-verification-matrix.md)）：DeepSeek Harness Desktop、Antigravity.app、WorkBuddy.app 与 Windows Codex 桌面客户端的已登录 GUI 端到端验收；GHCR 匿名拉取与 `linux/arm64` NAS 真机验收；图片／扫描件 OCR 与外部视觉语义（本地 PDF 文本层／纯文本附件抽取已实现，默认关闭）；内部 `/backups` 加密（导出副本加密已实现）；离线端忘记／删除规则广播；双物理机全新客户端、Mac arm64 重装与升级失败回退复验。

前序阶段记录（2026-11-18）：2026-11-10 的 G2 MVP 最小闭环已完成并持续可用：两机共享、通用 MCP／CLI／Skill 与 session handoff 均有实际证据。0.1.8～0.1.13 连续发布，离线读取缓存、Codex／DSH 历史导入、独立管理后台、用量与费用估算、自动定期备份、备份导出加密与本地附件文本抽取已上线。下方 2026-11-10 段落保留为当时记录。

## 历史阶段：G2 MVP 实现与接入验收

2026-11-10 用户再次明确优先级：① 多设备、多 Agent 实时共享 memory；② 通用 MCP 接口或可安装 Skill；③ 在前两项基础上完成 session handoff。先交付最小可用版本，系统性功能细节后期完善。本节优先于下方历史阶段排序；完整产品需求继续保留，阶段名称不能阻止可用闭环落地。

本次最小交付已完成：NAS 已部署并配置真实模型，两台 Mac 的已授权项目可使用 Claude Code CLI 自动共享与 Codex 桌面 Skill／CLI，通用接口和任务交接均已实测。当前已验证范围没有阻止使用的剩余问题。已有会话的 MCP 需要重连；Codex 原生 MCP／每轮自动触发、其他入口、离线读缓存、历史导入与完整治理恢复继续列为后续工作，不作为本次 MVP 的新增前置，也不宣称完整 G2 已退出。

当前实现直接复用 NAS Hub 的项目授权、事件接纳、原文归档、记忆读取和本地过滤／投递队列，增加薄的 MCP／CLI／Skill 入口，不另造记忆库。以 Claude Code CLI 与 Codex 桌面为优先使用入口；按宿主实际能力分别提供工具读写、Skill 工作流和自动钩子，不能把模型主动调用当作每轮自动采集保证。

最新可用闭环：NAS `6801367` 已备份升级并启用真实 Anthropic 模型，模型列表与连接测试通过。MacBook 当前 Codex 桌面通过已安装 Skill 的 CLI 保存合成约定，16.643 秒完成提炼；Mini 搜索命中真正长期记忆及本次来源。反向 Mini 保存到 MacBook 读取也通过，端到端 9.541 秒。Mini 真实 Claude 原生 Skill → MCP memory_search → 复述隐藏事实通过，未使用最近原文或交接替代长期记忆。见[显式记忆记录](reviews/2026-11-10-explicit-memory.md)。

当前两机 MCP、每轮 hook／Skill CLI 均已备份升级到 `60fb82b`，配置与其他连接保留。下面的 `1419979`、`272038f`、`5bd518b` 等版本描述为对应阶段的历史安装证据。真实 Claude 同进程、同 session 下一轮已自动获得另一台 Mac 经断线／丢回执补传后新提炼的长期记忆，并回答两个随机事实；定向数据库核对仅一份接纳回执和写入任务。首次探针的空行比较误判已只读复核，原失败和清理退出记录保留，见[联合验收](reviews/2026-11-10-next-turn-and-reconnect.md)。

当前具体 G2 同步缺口已修复并安装：明确拒绝项保留终态与原因，后续合法事件继续；专用 32 项、既有客户端 174 项和本地／NAS 各 11 项组合验证通过。两机 schema 2 显式备份升级保持原事件和回执，新版两机 MCP 7/7、实际 Claude 项目钩子和双向完整轮次读回通过。已有 Agent 会话的 MCP 热重载仍未验证，需新会话或重连；见[拒绝项修复记录](reviews/2026-11-10-terminal-upload-rejections.md)。本步没有扩展 G3/G4 全域治理。三项 MVP 可用不等于完整 G2 或六入口已退出。

MCP、CLI 与可安装 Skill 已实现，前序同镜像本地和 NAS 安装探针各 6/6。当前 MacBook 与 Mac mini 已使用 `1419979` 客户端、独立身份及队列接入同一 NAS 项目；Tailscale HTTPS、两端证书校验与授权读取通过，真实两机 MCP 探针 **7/7 通过**，覆盖双向共享、保持同连接更新、幂等及长交接。NAS 新 MVP 服务健康，旧 `c0467f5` 验证实例未变。最新范围见[两机记录](reviews/2026-11-10-two-host-mvp.md)，前序结果见[安装记录](reviews/2026-11-10-agent-access-mvp.md)，接入方法见 [Agent 使用说明](agent-access.md)。

用户授权后，两台 Mac 的日常 Claude／Codex MCP 与 Skill 均已安装，原有配置保留并已备份。真实 Claude 模型现已完成同 session 三轮 MCP 读写／交接，原生 Skill 只读加载另行通过；新增每轮 hook 在真实 Claude、NAS 与 Mini 的隔离验收 4/4 通过。日常指定目录已安装 `5bd518b`，两端实际 Claude 各自从项目配置加载并将一轮双角色消息共享至另一端，未通过测试参数注入 hook。首次真实模型探针的规范化比对失败与后续只读复核如实保留，详见[自动共享记录](reviews/2026-11-10-visible-turn-mvp.md)。Codex 桌面原生 MCP 调用仍缺证据：计算机操作工具因安全限制拒绝控制该应用，该检查已结束。现有结果不表示 G2 全部退出条件已完成。

最小交付按以下可观察结果验收：一端保存后另一端可读取；已有对话下一轮能取到更新；任一已配对 Agent 可用同一接口保存和读取交接包并继续任务。接纳、提炼完成与可检索分别报告；交接包复用已接纳原文读取，不等待模型提炼。凭证本地过滤、独立设备权限和项目隔离保持有效。

本轮已落地指定项目中的 Claude 自动共享，并完成当前 Codex 桌面按已安装 Skill 使用 CLI、经 NAS 交给 Mini 真实 Claude 原生 Skill／MCP 读取和回答的完整接续。Codex 的这条可用路径与尚未验证的原生 MCP、每轮自动触发分别记录，不因桌面原生接口缺证据否定已验证的 Skill 交付，也不把二者混称。后续继续原生宿主覆盖与原 G2 剩余条件；完整六入口、离线缓存和系统性完善按后续范围处理。模型配置与真实提炼现已完成，以上方最新结果为准。

旧 Core 日志治理、全部副作用域清理、复杂灾难恢复与完整发行加固暂不占用主线；尚不支持的操作明确标注，不能冒充已完成。Codex 独立桌面探针的环境问题作为独立验证项处理，不再阻断通用接口和最小产品交付。

## 2026-11-10 阶段范围纠偏

用户指出 G1 持续扩展而迟迟未进入 G2。对照首次路线图，原阶段表不变，但实际执行把“删除恢复方案无未处理原则性缺口”扩大成了完整治理系统的实现要求。以下安排取代下方历史进展中的“下一步”排序；历史验证记录和全部最终产品需求仍保留。

G1 未完成项单列为风险，与 G2 并行收口，不再作为所有 MVP 工作的前置。原退出条件与剩余工作保留：

| 原退出条件 | 收口工作 |
| --- | --- |
| 原版与补丁证据分离 | 汇总现有上游与补丁验证，列明仍影响复用结论的缺口，不重复开展无关回归 |
| 桌面＋CLI 下一轮闭环 | Codex 桌面隔离启动失败，保留未验证状态；后续接入时再验证真实 MCP 与下一轮读取，不能用通用接口或 CLI 结果替代 |
| 六入口能力清单 | 对六种入口分别列明历史导入、增量采集、自动写入、按需读取、已有对话下一轮读取的证据与限制；此项不要求先交付六套完整适配器 |
| 删除恢复方案无未处理原则性缺口 | 收敛设计、必要可行性试验和未决产品语义；完整旧日志清理、所有副作用域执行与灾难恢复实现归入后续治理交付，不自动成为 G1 的新增前置 |

NAS 及两机网络事实继续分别记录，缺失证据不写成通过。当前主线解决实际共享、接入和交接的阻碍；其余发现按 G3/G4 原交付范围排期，不再不断扩充 G1。

G2 的主交付仍是两机两 Agent 的共享最小闭环，同时验证该闭环的断网重放、隔离和删除防复活。完整六入口、治理与备份属于 G3，完整发行与升级恢复属于 G4；已提前完成的基础设施计为相应阶段成果，不以测试数量代替用户可见闭环。

Core 文件实例授权工作保持暂停新增实现，保留现场，未接通的链路不发布、不计为完成。用户关于恢复副本须重新审阅的决定继续有效；暂停实现不撤销该需求。下一项按上方 G2 最新进展继续日常项目安装和真实宿主接续验收，不重做已通过的网络与两机 MCP 验证。

## 历史进展记录

以下“当前状态”“下一步”和 G1 顺序均是前序阶段的原始记录；本轮执行顺序以上方 G2 主线为准。

2026-11-10 四域覆盖增量：原生 Core 严格分类、共享目录完整扫描、版本化签名回执和显式停服激活已实现。旧 SDK 回执不能满足新要求，旧 pass/临时文件保留原贡献者完成恢复，无授权 Core 正文在改动前拒绝。`913f746` 完整 Hub 1759 通过、5 跳过；同镜像本地/NAS 各 12 套安装及实际新旧镜像拒绝对照通过，104 个生产文件一致，常驻服务未变，见[记录](reviews/2026-11-10-core-file-coverage.md)。下一步完成独立 Core 正文许可、Docker 宿主实际观察/持久证明和正式恢复协调；保持 schema2 普通服务限制以及全部原退出条件。

2026-11-10 最新恢复接线增量：统一版本选择和业务/repair 视图、真实 TTY 审阅签署/新进程重试，以及实际 Core writer/handler 维护已实现。`e537cba` 完整 Hub 1585 通过、5 跳过，同镜像本地/NAS 各 12 项安装验收通过，102 个生产文件逐项核对一致，常驻服务未升级，见[记录](reviews/2026-11-10-runtime-binding-and-core-maintenance.md)。下一步按 [ADR-0046](adr/0046-governance-runtime-and-output-coverage.md) 接通 Core 历史物理授权与覆盖版本、Docker 宿主实际覆盖及可达维护/HTTP 恢复协调；保留全部输出与六入口的原退出条件，不提前启用 schema2 普通运行。

2026-11-10 当前恢复接线增量：真实父删除/repair 恢复图、v2 pass 冻结贡献者和全 SDK 两域联合文件重放已实现，旧 memory-only 父的只读维护兼容已修正；`bcef154` 完整 Hub 1507 通过、5 跳过，同镜像本地/NAS 各 11 项安装探针通过，99 个生产文件逐项核对一致，常驻服务未升级，见[记录](reviews/2026-11-10-diagnostic-recovery.md)。正式服务仍须把业务恢复、全部输出域、物理审阅/确认和完成门槛一起接通，不提前解除 schema2 runtime 拒绝。

2026-11-10 恢复接线前的实际缺陷修复：已完成 purge 的失败重试不能继续开放 SDK 许可或原生 Core 正文读取。复用原执行器、Authority 和 ASGI 检查增加故障及退出窗口保护，保留健康 worker 与普通读取。`913f343` 完整 Hub 1424 通过、5 跳过，同镜像本地/NAS 各 11 项安装探针通过，常驻服务未升级，见[记录](reviews/2026-11-10-runtime-recovery-fence.md)。不改变原完整恢复/诊断接线路线，也不将此修复作为 G1 完成。

2026-11-10 当前增量：SDK 两域的独立物理文件执行组件、持久重试状态、停服只读 CLI 与原生 handler 重绑定已实现；Hub 全量 1397 通过／5 跳过，原生 192 项、Core 39 项通过，独立复审与工程检查通过。`cb2c9ca` 同一镜像在本地/NAS 各 11 套隔离安装探针通过，常驻 `c0467f5` 未变，见[本步记录](reviews/2026-11-10-diagnostic-file-execution.md)。普通服务仍用原执行格式，新格式显式拒绝业务启动；尚未迁移常驻实例。下一步须完成物理确认体验、跨项目混合记录处理决定和完整恢复协调接线，随后继续其余副作用域与客户端闭环；两域 verified 不代表完整 purge 或 G1 完成。

当前状态（2026-11-10）：G0 已完成本地检查，G1 仍进行中；普通记忆忘记/彻底删除已有执行路径，内容防重导入、完整 worker 等待、来源修订、请求重试、恢复检查和 Chroma 日志修复已在 NAS 验证。新出生任务的确认范围取消、定向正文清理及旧队列恢复已通过本地与 NAS 安装验收，常驻空实验实例已备份、迁移并升级至 c0467f5；旧／已许可任务副作用证明仍未完成。复用 Core／网页的 Linux amd64 镜像已在 NAS 实验实例验证；设备身份、本地过滤与投递、远程持久接纳、自动补传和授权读取已分别实现并验证。Claude 单机实际 CLI 已通过合成记忆的每轮在线召回；桌面／跨设备闭环、六入口能力矩阵、完整删除恢复和正式网络入口仍未完成，不能宣布 G1 结束。见[在线召回](reviews/2026-10-25-claude-recall.md)和[最新在途执行记录](reviews/2026-11-10-inflight-execution.md)。

2026-11-10 在途执行与安装补充：原 G-A/G-C 六项转为真正成功回归，最终全量 1063 通过／5 个可选后端跳过，工程门禁和独立复审通过。本地／NAS 六套安装探针、完整 Compose smoke，以及实际旧新镜像的迁移、重复迁移、新版重启和旧版拒绝混合恢复均通过；c0467f5 常驻实例停服备份三卷和配置后显式迁移至 config 3／主日志 2，准入绑定、身份凭证与运行边界保留，重启健康。见[执行记录](reviews/2026-11-10-inflight-execution.md)。下一步补齐旧／可能调用任务的副作用覆盖、生产力治理和完整备份／离线恢复，再继续六入口与跨设备接续；不把空实验实例升级当作 G1 完成。下方记录保留各前序阶段当时的验证范围。

同日副作用工作第一步：新增原生变更尝试观察，明确不授予治理权限；修复同请求 SQLite 诊断日志遗漏，并补齐仅 history、仅诊断缓存及同意图重试的实际清理验证。最终 Hub 1093 通过／5 跳过，对应上游 83 通过／14 跳过；c7a8d27 的同一镜像在本地和 NAS 各七项隔离安装验证通过，常驻 c0467f5 保持健康未升级，见[本轮记录](reviews/2026-11-10-write-effects.md)。下一步仍须完成诊断文件/后台写入生命周期、所有持久域的写前定位和独立签名证书，以及已许可任务的真实成功治理；不能将观察字段或保护性拒绝当作这些需求已实现。

同日诊断后台生命周期已完成本地及安装验收：复用上游日志后端，维护等待真实任务和线程，支持跨 loop、取消/超时重试及关闭失败重试；保留搜索并发、空实例按需初始化与损坏旧库的只读拒绝。最终 Hub 1107 通过／5 跳过，原生/Core 相关 119 项通过，独立审查与工程门禁通过；`e527566` 同一镜像在本地/NAS 各 8 项隔离安装验证全部通过，常驻 `c0467f5` 未升级，见[验证记录](reviews/2026-11-10-diagnostic-quiescence.md)。下一步继续已有诊断文件及独立读取副本清理、完整副作用证书与旧任务恢复，G1 退出条件保持不变。

| 阶段 | 交付物 | 退出条件 |
| --- | --- | --- |
| G0 工程基线 | 需求、Git、复用调查、架构草案、门禁、验证计划 | 本地检查通过；范围和未验证项明确 |
| G1 复用与可行性 | 固定上游环境、现有测试结果、客户端探针、网络／NAS 资源报告、集成方式 ADR | 原版与补丁证据分离；桌面＋CLI 下一轮闭环；六入口能力清单；删除恢复方案无未处理原则性缺口 |
| G2 共享最小闭环 | 扩展 Core／Bridge、认证、项目身份、幂等同步、本地过滤／缓存、最小管理状态 | 两机两 Agent 自动接续；实时／历史争用可测；断网重放、隔离和删除防复活通过 |
| G3 完整产品行为 | 六入口、全量历史、多模态、完整治理和管理界面、自动备份／导出 | FR-01 至 FR-15 全部有相应实际证据；额外参考适配器通过通用合同 |
| G4 发行准备 | Docker／Mac 制品、升级与回滚、SBOM、安装和运维文档、GitHub 管线 | 全量回归、NAS 部署和恢复演练、制品／历史扫描通过；发布设置确定 |
| G5 GitHub 交付 | 远程仓库、保护规则、实际 CI 结果、版本说明与制品 | 在选定仓库完成可复现构建，交付安装和验收记录 |

## 历史 G1 优先顺序

2026-11-10 旧文件范围前置接口已完成本地实现和独立交叉审查：完整请求证明不更新 witness，原生记录按精确字节摘要分类，目录检查支持实际共根与分根，未知副本和扫描变化明确拒绝。Hub 全量 1227 通过／5 跳过，工程门禁通过；`8588581` 同一镜像在本地/NAS 各 10 项隔离安装验证通过，常驻 `c0467f5` 未变，见[验证记录](reviews/2026-11-10-diagnostic-inventory.md)。这是只读检查；下一步仍须把具体 grants 接入确认预览、签名意图、持久清理状态、文件替换与恢复重放，不能算旧物理日志已经清理。

2026-11-10 新输出策略本地及隔离安装验收完成：Hub 显式启用 strict-v1，SDK 默认兼容保留；正文不进入新增诊断副本，业务原文/记忆不裁剪。Hub 全量 1111 通过／5 跳过、原生/Core 187 项通过，独立并发审查通过；`c2242fa` 同一镜像在本地/NAS 各 9 项探针及本地完整 Compose 检查通过，常驻 `c0467f5` 未升级，见[验证记录](reviews/2026-11-10-diagnostic-content.md)。下一项仍为旧物理日志的精确清理、签名恢复与独立读取副本覆盖，不能将未来输出策略算作完整删除或 G1 退出。

2026-11-10 持久准入补充：已接通独立出生登记、SDK 调用前一次性许可和主治理卷绑定；配置版本 3／主日志版本 2需显式停服迁移。Hub 全量 984 通过、5 跳过、6 个在途预期失败；补充身份专项 10 通过，上游组合专项 423 通过、1 个既有预期失败；工程与独立复审通过，见[验证记录](reviews/2026-11-10-durable-sdk-admission.md)。真实 Supervisor／Drain 下恢复旧队列不能取得第二次许可，旧／可能调用的任务保留不确定性。受信取消接口与定向清理尚未接入 execute/resume，下一步按确认范围完成取消、清扫及已完成操作恢复，再做 NAS 三卷备份迁移与安装验收；常驻实例仍为 cde427c，已核对健康。

Codex 前置隔离探针已执行：34 项中 32 通过、2 项 TCP 地址边界失败，见[记录](reviews/2026-11-09-codex-isolation.md)。未启动真实桌面，不把文件限制或环境变量隔离当成完整客户端闭环。

2026-11-09 日志清理补充：已修复 purge 后 Chroma 序号回退和真实删除日志被过早清除，保留无正文目标 DELETE 供原生消费，旧倒退状态明确拒绝。完整组合源码探针及独立审查通过，全量 838 通过、5 跳过、6 个在途缺口预期失败。cde427c 已通过本地/NAS 五项安装探针和完整容器检查；常驻空实例停服备份后升级并重启健康，见[记录](reviews/2026-11-09-chroma-purge-sequence.md)。后续继续有界候选清单、未知任务证据与清扫，再推进实际客户端闭环；不把本项当作 G1 退出。

2026-11-09 在途观察补充：已实现独立只读候选清单和共用归属／原文校验；区分确认原文、仅规则命中和无法核验的任务，数量／字节超限不返回部分清单。专项与独立边界通过；已补充本项目全部非终态身份以免遗漏未命中规则的任务，全量 932 通过、5 跳过、6 个既有预期失败，工程门禁通过，见[记录](reviews/2026-11-09-inflight-candidates.md)。尚未接入 execute/resume，未取消或清扫任务，不能关闭 G-A/G-C；NAS 仍运行 cde427c。

2026-11-09 请求与恢复补充：已修复请求重试假完成、实体副本遗漏/恢复绕过，以及 completed forget 恢复后重新进入 SDK 历史输入；生产力忘记在完整内部抑制实现前明确拒绝。本地全量 822 通过、5 跳过、6 个在途缺口预期失败，独立审查与故障复现通过，见[记录](reviews/2026-11-09-governance-retry-and-entities.md)。组合探针另发现 purge 队列序号回退；修复后上述变化已随 cde427c 通过本地/NAS 安装验证并更新常驻空实例。保护性拒绝不算实体/生产力治理或队列清扫完成。

2026-11-09 来源修订补充：本地已将同一稳定来源的全部修订接入既有版本关系和预览，新增修订会使旧确认摘要失效；全量 743 通过、5 跳过、6 个在途缺口预期失败，见[记录](reviews/2026-11-09-source-revisions.md)。本项后续已随 cde427c 完成 NAS 安装验证，后续继续清扫与恢复；没有把仅范围预览算作任务取消完成。

2026-11-09 内容与并发补充：已按用户确认实现同项目长消息命中即拒绝整事件，换来源/会话/记录 ID 仍检查；复用 Core Drain 增加完整 worker 等待，事件接纳加入治理准入。并发接纳 G-B 两个复现已转为正常回归；全量 736 通过、5 跳过、6 个已接纳任务/旧队列恢复的预期失败。60ad0ce 已通过独立审查、本地/NAS 两项安装探针和完整容器检查；常驻空实例备份升级并重启健康，见[验证记录](reviews/2026-11-09-content-quiescence.md)。接下来完成有界清扫与明确版本范围，再按 G1 退出条件推进客户端和网络闭环；不以本项替代 G1/G2/G3 的实际验收。

2026-11-09 缓存恢复补充：复用 Core 持久任务身份修复删除中断后遗漏 SDK 结果缓存，补齐后续输入快照副本、仅缓存恢复及并发 resume；本地全量 672 通过、5 跳过、8 个在途缺口预期失败。5b54fe0 已通过独立审查、本地/NAS 安装探针和完整容器检查；常驻空实例备份升级并重启健康，见[记录](reviews/2026-11-09-purge-cache-recovery.md)。

2026-11-09 重新核对最新开发：在 ed019e6 上重现彻底删除后同来源新修订被错误接纳。补齐独立治理记录中的稳定来源摘要、旧操作兼容保护及屏蔽集合缺失检查；ccd9615 已通过本地/NAS 安装与完整容器检查，常驻空实例停服备份后升级并重启健康，见[本轮记录](reviews/2026-11-09-source-suppression.md)。这一修复不等于内容指纹、在途队列协调或离线删除传播已经完成；新增 [ADR-0034](adr/0034-inflight-ingest-and-content-reimport.md) 及其复现测试继续保留真实缺口。

2026-11-07 删除恢复补充：管理员确认的忘记与彻底删除已可执行。忘记在 SDK 准入独占区内重算范围并持久抑制，原文可主动查阅、同来源修订不再提炼；彻底删除按实测残留清单清理 SDK、修订历史、写前队列、结果缓存、Hub 原文与快照并按字节核验，恢复旧业务数据后启动时重新清理；补丁 0017 让上游日志不再记录正文。中断续做、篡改拒绝及旧镜像遇治理意图拒绝启动已验证。本地／NAS 安装与完整容器回归通过，常驻空实例停服备份后升级至 23fac94 并重启健康，见[验证记录](reviews/2026-11-07-governance-execution.md)。Chroma HNSW 预分配空间可能留有正文片段，经用户决定作为已接受限制记录（见 ADR-0032）。剩余缺口：生产力记录物理删除、内容指纹、离线端规则同步。

2026-11-07 派生写入补充：补丁 0016 让 writer 在返回前等待本请求的会话摘要与图投影，SDK 终态回执和 Hub 维护屏障不再早于派生写入完成；取消、失败与并发请求隔离均有回归。本地／NAS 安装、新旧版往返及完整容器回归通过，常驻空实例停服备份后升级至 c0a14af 并重启健康，见[派生写入验证](reviews/2026-11-04-derived-lifecycle.md)。崩溃恢复、删除执行仍待补齐，G1 退出条件不变。核对后滚动会话摘要等派生写入在 Hub 运行时均不可达，范围观察对这些开关失败关闭，见 [ADR-0031](adr/0031-derived-writer-coverage.md)。

2026-11-04 基础画像补充：复用上游画像更新规则，保存实际旧画像输入、写入结果和独立产出索引；已接通同作用域跨 Agent 的原文追溯、授权读取及方向性治理预览。普通记忆的提示快照同时补齐本次聊天历史父边。本地／NAS 安装、新旧版读取与补录、完整容器回归均通过，常驻空实例停服备份后升级至 c566204 并重启健康，见[画像来源验证](reviews/2026-11-03-profile-lineage.md)。后台派生任务、独立执行时序及删除恢复仍待补齐，G1 退出条件不变。

2026-10-30 普通聊天补充：SDK 已捕获实际历史窗口、姓名和跨节点续行的不可变输入，原生结果支持跨进程重放。本地／NAS 安装、旧版读取、旧结果缺字段保留及完整容器 smoke 通过；常驻空实例停服备份后升级至 `dae8cae` 并重启健康，见[SDK 验证](reviews/2026-10-30-chat-history.md)。Hub 后续已接通历史生产原文核验、授权读取与方向性预览；最新安装验收见[Hub 接线记录](reviews/2026-10-30-chat-lineage.md)。其余普通聊天输入及 G1、完整产品退出条件保持待完成。

2026-10-30 输入关系补充：Hub 已实现合并输入归档和生产来源核验，管理员预览可沿实际生产轮扩展阶段关系，授权读取补充间接原文；不通过当前可变 ID 猜测旧版本来源。本地／NAS 安装、旧版读取、新版完成任务补核对及完整容器 smoke 通过；常驻空实例停服备份后升级至 `c65be47` 并重启健康。验证及边界见[记录](reviews/2026-10-30-reconcile-graph.md)。完整输入范围、删除执行和 G1 退出条件仍待完成。

2026-10-30 来源标记补充：原生正文现在同次 SQL 保存生产请求及语义摘要，连续更新后的旧输入不再只能依靠可变 ID 识别；本地及 NAS 的旧库迁移、旧版改写拒绝、版本往返和 smoke 通过，常驻空实例备份升级至 `0c3a81c` 后重启健康，见[记录](reviews/2026-10-30-record-origins.md)。该轮尚未接通的 Hub 生产原文核验与阶段关系合并已在上述输入关系补充完成；G1 退出条件仍未全部满足。

2026-10-29 合并输入补充：SDK 现把经验／事实决策、历史摘要和 details 继承的不可变输入快照保存在原持久结果中；本地及 NAS 安装与版本往返、容器 smoke 通过，常驻空实例备份后升级至 `6746871` 并重启健康，见[验证记录](reviews/2026-10-29-reconcile-inputs.md)。Hub 尚未把这些快照接入完整来源关系，选择性治理执行仍待实现，G1 退出条件不变。

2026-10-29 历史输入及编程链补充：已捕获实际 extractor 历史输入和提交的轮次 ID，并将可证明来源的轮次、相邻版本及完整线程存储接入只读范围观察。本地／NAS 安装探针、新旧镜像往返和完整容器 smoke 通过，常驻空实例停服备份后升级至 `f156326` 并重启健康，见[历史输入记录](reviews/2026-10-29-input-context.md)和[编程链记录](reviews/2026-10-29-chain-inventory.md)。尚未覆盖全部模型输入依赖、无归属的全局仓库索引与选择性执行，G1 退出条件不变。

2026-10-29 治理观察补充：工作／编程经验、事实替代链、共享轨迹、向量副本及归档关系已接入原有方向性规划；损坏或无法映射的编程链仍明确失败。本地／NAS 安装探针和完整容器 smoke 通过，常驻空实例备份后升级至 `e33d88a` 并重启健康，见[记录](reviews/2026-10-29-productivity-governance.md)。下一步补齐精确链节点和模型历史依赖，再推进选择性治理执行；预览不是删除完成。

2026-10-28 来源补充：按[类型化关联设计](adr/0018-typed-output-provenance.md)复用 SDK 持久结果建立原文引用，增加完成前保存、unknown 恢复和旧任务补核对；同 ID 的存储类型分离，保留多轮输入。本地／NAS 已安装探针、镜像兼容及完整容器 smoke 通过；常驻空实例备份后升级至 `e2eeb16`，重启健康，见[记录](reviews/2026-10-28-output-lineage.md)。完整派生关系／治理范围合并、选择性执行与六入口接续仍待完成。

2026-10-28 原文补充：接纳回执已增加完整过滤事件归档，提供项目授权历史读取和显式、原子回填迁移；本地成功／失败终态清理、重放、损坏拒绝、重启与越权测试已通过。Linux／NAS 安装验证及实际旧镜像的合成原文迁移通过；常驻空实例已备份、显式迁移并升级至 `e7450b5`，见[记录](reviews/2026-10-28-original-archive.md)。typed SDK output 到原文的完整关系、纠错历史和选择性治理执行仍待接通，不能将保存原文当作来源链已完整。

2026-10-28 补充：工作／编程经验和事实已通过[统一只读适配](adr/0016-productivity-read-adapter.md)进入设备列表、搜索和详情接口；独立进程重启探针及完整容器回归在本地和 NAS 通过，常驻空实例已备份并升级至 `bb1ae37`，见[记录](reviews/2026-10-27-productivity-read.md)。下一步完成长期原文保留及来源关系，再接通完整队列暂停、持久治理计划和删除执行；管理网页尚未接入这层适配。

2026-10-27 补充：共享 SDK 准入与未知写入核对已随 `3002468` 在本地和 NAS 安装验证，四类写入结果通过独立进程重启恢复；常驻空实例完成备份、升级、回退和重新启用，见[恢复记录](reviews/2026-10-27-sdk-reconciliation.md)。实际验证同时确认 productivity 经验／事实／trace 不在普通 get 和现有治理清单中；其 trace 最近 100 次保留及 Core 成功后释放临时 Evidence 不能代替长期原文。遇到这类数据的治理预览明确拒绝不完整范围，不把保护性拒绝算作功能完成。

2026-10-26 补充：治理运行时 `05eb169` 已停服备份后迁移到 NAS 常驻实验实例，并通过重启核验。真实 SDK 的关联探针确认默认读取会遗漏原文指针、旧版本和归档派生；现已按[范围规划设计](adr/0012-governance-scope-and-lineage.md) 接入管理员专用的[关联范围观察接口](governance-preview.md)，覆盖严格来源清单与方向性传播。预览和进程存储互斥已随 `963d276` 通过本地／NAS 安装验证，并完成常驻空实例的备份、镜像回退及重新启用，详见[验证记录](reviews/2026-10-26-storage-exclusion.md)。它不执行删除，在线写入暂停、在途核对、持久执行计划和选择性抑制仍待完成。

Claude Code 已完成[隔离原生入口与产品采集验证](reviews/2026-10-24-claude-native.md)以及[每轮在线召回](reviews/2026-10-25-claude-recall.md)，提供显式配置下的采集／读取。生成模型仍为本地替身，跨设备提炼与双向接续尚未完成。SDK 删除和恢复实测已形成[治理及离线同步方案](adr/0011-governance-authority-and-offline-sync.md)，独立治理记录及运行时绑定已通过[本地／NAS 隔离镜像验证](reviews/2026-10-25-governance-activation.md)；下一步完成在线准入协调、持久计划、选择性抑制与执行器，G1 退出条件保持不变。

1. 在隔离环境检出已固定上游提交，使用上游要求的工具版本，运行涉及 Core、Host Bridge 和恢复流程的原有测试。
2. 证明可复用模块的实际边界，决定受控分叉／依赖方式，补全来源与许可证记录；不先复制再调查。
3. 用合成数据验证 Claude Code CLI 与 Codex 桌面已有对话的完整读写；随后补齐其他四入口的能力探针。Open Design 先核对本机产品的扩展合同。
   Codex 本机构建的隔离入口、固定上游复用模块和待执行探针已形成[只读调查](research/codex-desktop-isolation-2026-11-09.md)，尚未启动新的桌面实例或验证桌面下一轮。
4. 验证本地隐私过滤和多模态安全路径、历史导入队列行为、删除记录灾难恢复；原有机制能满足则直接沿用。
5. 核对 NAS 内存、CPU、磁盘和 Docker，以及两机到 NAS 的可达性；绿联转发、Tailscale、节点小宝是候选，不提前宣称任选都能支持后台服务。
6. 形成可审查的技术结论和补丁清单，再进入产品实现。

## 范围与依赖

G0 只建立工程基线；当前已按用户授权通过 SSH 在 NAS 的独立 Docker 项目中部署测试。仍不接管日常客户端设置、不导入真实私人历史、不激活收费模型或创建公开远程仓库；后续正式接入按已确认范围与具体配置推进，不因当前未执行而取消。

未来必须明确的信息：NAS 与另一台 Mac 的实际访问方式／运行环境、模型提供商和配置方式、GitHub 仓库归属／可见性及项目许可证。只有进入依赖这些信息的工作时才需要补充，不阻塞本地工程准备。

不纳入本产品：工作文件同步、跨 Agent 原生会话格式强制转换、自动第二站点备份、替用户修改原 Agent 历史或已自行保存的导出副本。
