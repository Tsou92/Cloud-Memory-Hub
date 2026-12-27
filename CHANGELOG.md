# 变更记录

采用语义化版本管理产品发行；已公开版本、日期及附件以 GitHub Releases 为准。

2026-11-10 历史维护说明：隐私清理重新生成了 0.1.0～0.1.2 的提交与标签，旧 0.1.2 发行附件已撤回。以下旧版条目保留当时的开发与验收过程；旧提交编号和构建证明不能用于认证重写后的历史对象。

## 0.1.31

- 扩展 Cursor、Windsurf、Linux 桌面（`x64`/`arm64`）与 Intel Mac 平台支持（[#88](https://github.com/Tsou92/Cloud-Memory-Hub/issues/88)、FR-02、FR-08、ENG-01、[ADR-0094](docs/adr/0094-cursor-windsurf-linux-and-intel-mac-expansion.md)、[验收记录](docs/reviews/2026-12-27-platform-expansion.md)）：复用固定上游 `cursor_unified.py` 与 `one_memory.live_capture` 交付 Cursor 设备级 Hook（含 `additional_context` 召回）、HTTP MCP 及历史／增量导入；交付 Windsurf 设备级静默自动写入、`serverUrl` HTTP MCP 按需读取及 Cascade JSONL 历史导入（跳过专有 `.pb`）；新增 Linux `systemd --user` 后台服务后端与可选 `linux_amd64_client`／`linux_arm64_client` 发行打包与 `release.json` 回执绑定（`SHA256SUMS` 保持原有 6 条兼容）；Intel Mac（`darwin/x86_64`）保留纯标准库 HTTP MCP / Skill 接入边界。

- 完善生产力记录物理删除、Core 旧日志受控审阅／物理清理与长期离线设备灾难恢复治理（[#87](https://github.com/Tsou92/Cloud-Memory-Hub/issues/87)、FR-10、FR-11、FR-13、[ADR-0093](docs/adr/0093-productivity-purge-core-log-review-and-offline-dr.md)）：支持经 `partition_purge_scope` 清理 `cmhp:`/`cmhv:`/`cmht:`/`cmhc:` 及未归属 `repo_symbol` fail-closed（继续拒绝生产力记录忘记）；新增 `--writers-stopped` `core-log-review` / `core-log-cleanup`、HMAC 签名审批台账及同字节恢复副本暂停保护；新增 `cmh_device_governance_sync` 独立表、按 `governance_ack` 能力协商的自动规则确认、7 天离线缓存陈旧提醒、冷备恢复重置及控制台设备页风险提示。

- 受管更新按运行中的 Linux Hub 选择 amd64 或 arm64 归档，校验镜像回执与架构。缺少对应制品时保留原服务。新增[隔离容器回退和持续负载检查](docs/reviews/2026-12-27-arm64-updates.md)。

- 验收多模态附件完整生命周期（导入、脱敏、提炼、检索、追溯、忘记、彻底删除、防重放与旧备份恢复防复活），并按 [ADR-0092](docs/adr/0092-local-ocr-design-specs-and-opt-in-vision.md) 在零新增依赖与零上游补丁前提下新增附件级 PII 与凭证强制过滤（`media_privacy.py`）、默认关闭的本地设计稿解析与离线 OCR（`media_ocr.py`，macOS 原生 `Vision`/`PDFKit`，其他平台支持本地 `tesseract`/`pdftoppm`）以及逐文件明确授权的可选外部视觉提炼账本（`media_vision.py` 与 `connector.py` 的 `vision-grant` / `vision-revoke` / `vision-list`）；同步修复彻底删除首轮空对话快照时 `Purger._verify` 将固定空信封误判为跨库残留的 `governance_purge_residue` 缺陷（[#86](https://github.com/Tsou92/Cloud-Memory-Hub/issues/86)、FR-07、FR-15）。

- 抽取共享 `EvidenceArchive`（支持动态字节上限、自定义编解码器与可选校验）、项目权限常量与判定辅助函数（保留看板任一权限与传输／自动记忆／配对全三项语义，保持独立安装客户端零包依赖）以及 `HubConfig.for_offline`，收敛 `reconcile_evidence`/`input_context`、三处权限三元组与五处离线配置构造重复实现，不改变既有协议、存储结构或行为（[#77](https://github.com/Tsou92/Cloud-Memory-Hub/issues/77)、ENG-01）。

- 为管理控制台（`apps/console`）、服务端渲染的登录／初始化／连接页（`/hub/login`、`/hub/setup`、`/hub/connect`）、安装向导 `scripts/setup_wizard.py`（`--lang` / `CMH_LANG`）及核心文档（`AGENT_INSTALL.en.md` 与 `docs/en/{nas-installation,client-installation,proxy-and-network,troubleshooting}.md`）补齐中英文（`zh-CN` / `en`）双语支持，默认保持 `zh-CN` 与既有安全及命令一致性边界，见 [ADR-0091](docs/adr/0091-bilingual-console-wizard-and-docs.md)。
- 补齐 `opencode`、`workbuddy`、`hermes` 与独立 `antigravity` 四个宿主的显式授权历史导入与增量采集适配器（复用固定上游原语，支持媒体隔离、可选本地文档抽取、SQLite WAL 增量续传与独立 Antigravity `transcript_full.jsonl` 优先／排除 `thinking`），同步更新控制台能力文案与历史导入弹窗说明，见 [ADR-0090](docs/adr/0090-four-host-history-import.md)。
- 补充内部 `/backups` 静态加密与密钥托管／轮换／兼容／回退评估 [ADR-0089](docs/adr/0089-internal-backup-encryption-and-verification-status.md)；新增脱敏 `verification.json` 持久记录最近导出与校验／演练结果，控制台「设置 → 备份与恢复」分开展示内部备份、加密导出、最近校验／演练状态及下一步操作建议。
- 用量与费用估算新增初次历史导入／日常运行／未知旧记录三分类拆账，并纳入网页「问记忆」流式审计（覆盖正常完成、取消、重试与缺失用量，不保存问题或回答正文），更新内置模型官方价格表与来源说明至 `2026-12-26`，见 [ADR-0088](docs/adr/0088-usage-cost-split-and-ask-audit.md)。
- 控制台新增项目决定冲突审阅与裁决（记忆库「决定冲突」标签与总览提示）：复用 ADR-0083 可见候选窗口并排展示原文与来源，支持采纳、更正、忽略并记录不可变变更历史，带乐观锁防并发覆盖、召回联动、新分歧自动重开及忘记／彻底删除清理，见 [ADR-0087](docs/adr/0087-decision-conflict-adjudication.md)。
- 管理员登录、首次设置与改密按直连来源限速，并保留实例级保护。管理员可在改密时停用旧版 Bearer，已配对设备保持连接。升级默认保留兼容方式，迁移和回退详见[运行说明](docs/development-runtime.md)。
- 控制台备份页默认生成加密导出和隔离演练命令。同实例回滚使用挂载原卷的一次性容器，管理员确认结果后再启动服务。
- Claude Code、Codex、DSH 和 T3 Code 遇到不支持的媒体时，整条消息保留在本机，后续文本继续采集。可在命令输出查看跳过数量。开启附件文本抽取后的重读及降级限制见 [ADR-0086](docs/adr/0086-isolate-unsupported-media.md)。
- Antigravity 设备钩子兼容 2.42.0 桌面端的 `transcript_full.jsonl` 和原有的 `transcript.jsonl`。两种文件都必须属于当前会话，钩子只采集用户提问和最终可见回复。
- “继续”选择当前项目最近的有效会话，指定主题时按主题检索。摘要不再借用上一轮回复。提供稳定轮次标识的钩子可以识别迟到回答，旧记录仍按接纳顺序判断。
- “项目进展”可返回近期会话的目标、进度和待办。独立的用户更正优先，未决分歧标为待确认。省略号和多句示例不会覆盖原决定。结果限于可见候选窗口，原文和长期记忆保持不变。
- 登记仓库后，管理员可以逐台为已配对电脑补授项目权限。授权覆盖项目内全部仓库，不迁移旧记录或待传队列。
- 新版连接组件与 Hub 在重连时核对授权和治理变更，按项目废弃旧的离线回复。升级会舍弃无法核对的 v1 读取缓存。旧 Hub 仍支持在线读取，尚未重连的设备可能读到旧内容。回退前先停止使用缓存的进程，再移除本地读取缓存，保留投递队列。详见 [ADR-0084](docs/adr/0084-offline-cache-invalidation.md)。
- 备份命令新增 `drill`，可在隔离的三个空卷中演练导入目录备份或加密归档。演练不启动服务，不覆盖日常实例。空间要求和中断处理见[备份与恢复](docs/backup-and-recovery.md)。

## 0.1.30

- 修复并发召回与写入场景下 `remote-access.sqlite3` 因未耗尽游标触发 `sqlite3_close_v2` 延迟释放而长期残留 `SHARED` 锁、导致整个 Hub（含 `/healthz` 与后台提炼回写）进入 `503 memory_authority_unavailable` 死锁的严重故障：新增连接级 `TrackedSQLiteConnection`，在提交、回滚与关闭前统一显式关闭全部活跃游标，覆盖全部回滚日志 SQLite 存储（`remote_access`、`governance_journal`、`governance_execution`、`governance_execution_store`、`local_outbox`、`secret_store`、`chroma_governance`）。
- 同步在 `source_history.py`（`_session_briefs`、`_latest_handoff`、`_markdown_row`）、`console_dashboard.py`（`accepted_uploads`、`dashboard`）与 `remote_ingest.py`（`accept`）等提前退出游标路径补齐显式关闭与物化保护，并新增确定性并发与异常栈帧回归测试 `test_sqlite_cursor_lock_cleanup.py`。

## 0.1.29

- 精简管理后台「总览」页并补齐真实长期记忆与提炼进度指标：移除易误解的「记录组成」与「任务交接」指标卡（无显式交接单时自动隐藏空状态卡片，保留显式交接与接口兼容），在 `/hub/v1/console/dashboard` 新增按作用域隔离且过滤已遗忘记录的 `memories`（避免大库 N+1 回查）与 `distillation` 队列状态统计，总览 KPI 条新增「长期记忆」卡片及提炼状态提示。
- 强化自动召回稳定性与错误诊断：将 Hub `RemoteRead` 默认并发槽由 2 提升至 6（等待上限 1.5s），消除单轮多路并行召回触发 `503 read_busy`；放宽设备自动 Hook 网络期限至 6.0s 并改为任务级有界等待，部分子读超时时保留已完成召回结果降级为 `partial`；细分 `remote_read_busy`、`transport_timeout` 与六类隐私安全错误分类（`timeout`／`hub_busy`／`network_unreachable`／`denied`／`invalid`／`unavailable`）。
- 启用 `linux/arm64` NAS 镜像构建与 GHCR 多架构发布流水线：新增原生 `ubuntu-24.04-arm` 构建与 `smoke_container` 验收任务，在 `release.json` 中向后兼容绑定 `image_arm64`（保持 `SHA256SUMS` 原有 6 条兼容结构），并在发布后由已验收归档推送 `ghcr.io/tsou92/cloud-memory-hub` 多架构索引；同步更新路线图、发布计划与七类客户端实机 GUI 验收矩阵。

## 0.1.28

- 统一管理后台全部下拉框为自定义深色 `<Select>` 组件：对齐侧边栏「当前记忆空间」圆角暗色浮层与紫调高亮样式，替换接入诊断（发送来源／接收来源）、所属电脑弹窗、模型设置弹窗（接口协议／候选模型）及高级设备轮换共 6 处原生 `<select>`，支持视口自适应上下翻转、键盘导航与弹窗内 `Escape` 防误关。

## 0.1.27

- 优化「记忆库」分页、检索与单卡读取性能：`OutputLineage` 读取展示链路改用按 33 条展示上限提前停止的有界广度优先追溯（保留全部摘要、作用域与无环校验，离线删除治理全图 `inventory()` 不变），并在单页读取（`memory-list`／`memory-search`）间复用同作用域图缓存，避免单卡重复扫描数百条历史回执以及触发 `governance_scan_limit` 导致点击卡片报 `503 read_unavailable`。
- 修复控制台「记忆库」切换卡片或读取详情失败时右侧面板仍停留在上一张卡片内容与操作按钮的问题，失败时清空旧详情并提供「重试」操作。

## 0.1.26

- 修复搜索与「问记忆」在命中历史遗留空正文记忆记录时被单条 `hy_memory_record_shape_unknown` 拖垮并返回 `503 read_unavailable`（「记忆服务暂时不可用，请稍后重试。」）的问题；后端读写失败与其他畸形记录仍保持 fail-closed。
- 修复上游记忆库分页（`_sdk_memory_page`）与检索（`search_memories`）遇到历史空正文记录时导致整页读取失败的问题，仅跳过拥有合法 `memory_id` 且正文为空白的记录。
- 提升启用思考模式模型（`disable_thinking=False`）在「问记忆」链路中的 `max_tokens` 预算至 `2048`（关闭思考模式维持 `768`），避免思考阶段耗尽输出预算导致 JSON 被截断。

## 0.1.25

- 升级 `session_briefs` 为内置 `bge-small-zh-v1.5` 语义与中文 2-gram／代码标识词法混合相关性打分及阈值过滤：无关主题和寒暄不再无条件注入历史会话，显式续聊仅保底最新一条，空查询保留按时间浏览。
- 修复 OpenAI 兼容模型无 `json_schema` 结构化输出能力时「问记忆」漏写 JSON 提示及流式收尾未去围栏的问题，并在前端按 SSE 错误码展示细分中文提示；同时修复自动记忆状态面板校验遗漏 `workbuddy`／`antigravity` 适配器的问题。
- 修复 `privacy.py` 对 Markdown 链接 `[https://...](https://...)` URL 边界的误判，保留 IPv6 与真实畸形 URL 的 fail-closed 保护。
- 新增顶层 Agent 自动部署 SOP（[AGENT_INSTALL.md](AGENT_INSTALL.md)）；`cloud-memory-setup repository-key` 自动输出一键登记链接，控制台「设备与接入」支持 `?repository_key=` 预填并展示当前项目已登记仓库列表。
- 纳入主线已合入的 Agent 卡片接入诊断与总览接纳趋势（PR #59），并同步更新路线图与发布计划文档。

## 0.1.24

- 「设备与接入」自动识别 DeepSeek Harness，并通过宿主的 Profile 管理命令安装自动记忆和 MCP 插件。桌面版首次接入前需打开一次并完全退出，可用原配对链接重试。
- 独立 Antigravity 在 Apple Silicon Mac 和 Windows x64 支持设备级接入。Windows 钩子支持 UTF-8 转写，并正确识别系统为提权进程分配的默认文件所有者。
- [验收记录](docs/verification.md)涵盖 DeepSeek Harness 原生运行时的自动采集、新旧会话回读和 MCP，以及 Antigravity 的 Windows 钩子测试。已登录 Antigravity 宿主的完整对话仍待实测。

## 0.1.23

- 「设备与接入」可为整台电脑配对一次，并自动检测已安装的 Agent。完成宿主启用后，可从直接打开的仓库、工作树、普通目录或空白会话收发记忆。
- 已登记的 Git 仓库遵守项目授权，普通会话进入个人记忆。连接恢复后补传本机队列，管理页显示最近钩子、待传数量、回执和召回。
- Apple Silicon Mac 和 Windows x64 提供设备级客户端。Windows 网页连接按需准备 Python，后台补传使用当前用户的无窗口计划任务。
- 旧项目配置可以继续使用，设备级自动化可单独停用。具体宿主与验收范围见客户端文档和测试记录。

## 0.1.22

- 「设备与接入」加入分步诊断，核对当前项目的配对、指定 Agent 的本轮上传回执，以及另一端已有会话的读回结果。
- Apple Silicon Mac 上的 Hermes v0.23.6 终端插件可按项目启用自动采集和下一轮召回，与 Hermes 已配置的记忆提供者共存。
- 总览分别统计已授权电脑和 Agent 来源。管理员可把同一台电脑的多份授权归到一起。
- 「继续上次任务」默认显示简洁预览，可展开交接详情并打开原文。更新入口放入侧栏服务状态区，文档和退出操作单独排列。
- Windows 安装命令按 UTF-8 读取发行脚本，兼容系统自带的 PowerShell 5.1。

## 0.1.21

- 「设备与接入」分别显示手动读写、自动采集、自动召回和历史导入能力。首次接续检查使用临时测试码显示本次上传回执，由用户确认另一端的已有会话是否读回。
- Windows PowerShell 新增 NAS 首装向导。向导检查 OpenSSH 和 NAS 环境，按需准备临时 Python，预检通过后由用户确认部署。Windows 电脑无需安装 Docker。
- 项目首页新增「继续上次任务」，展示当前项目最近一次有效交接的决定、阻塞和下一步，并链接到对应原文。
- OpenCode 2.2 及之后的 2.x 版本可安装项目插件，自动采集对话并在已有会话的下一轮召回项目上下文。

## 0.1.20

- 修复使用 containerd 镜像存储的 NAS 在安装 Cloud Memory Hub 时误报官方镜像冲突的问题。安装器校验官方镜像归档与平台清单，确认匹配后继续安装。有同名但摘要不同的镜像时给出冲突提示。

## 0.1.19

- Apple Silicon Mac 首装向导加入发行构建。向导 ZIP 带私有 Python 与独立的校验文件，继续兼容 v0.1.18 的安装和更新下载校验。
- 「设备与接入」显示 Hub 已收到会话的来源，加入首次接续验证步骤与接入方式说明。
- 修复宿主用 macOS 路径别名报告同一已绑定项目时，自动采集和召回被误拒绝的问题。

## 0.1.18

- 首次部署先检查本机 Docker 或 NAS 所需环境。Apple Silicon Mac 可从源码构建自带 Python 的安装向导预览，首次部署可选本机 Docker 或 NAS。部署完成后可通过后台接入设备。
- 管理后台新增「系统设置 → 版本更新」。自动检查 GitHub 正式发行版，管理员确认后下载并校验新版镜像。标准 Compose 部署在切换时使用数据副本，候选启动或检查失败后恢复原镜像和原卷。
- 已有 Hub 可沿用原部署升级到本版并启用更新执行器。以后可在后台发起更新。 [升级指南](https://github.com/Tsou92/Cloud-Memory-Hub/blob/v0.1.18/docs/development-runtime.md#后台版本更新)

## 0.1.17

- 新增 T3 Code 接入支持（ADR-0078、ADR-0079）：
  - 一键连接与项目钩子新增 `T3 Code (Antigravity)`（`--agent t3-code` / `--agent antigravity`），新增 `antigravity-hook` 对接 `PreInvocation` 与 `Stop`（支持 `transcriptPath` 与 `transcript_full.jsonl` 截断回溯），写入 `~/.gemini/config/mcp_config.json`（仅含 stdio 代理、不含明文凭证）、`SKILL.md` 及项目 `.agents/hooks.json`，实现跨端自动召回注入与会话接续。
  - 本地来源采集新增 `t3-code` 适配器，以只读 WAL 模式读取 `~/.t3/userdata/statev2.sqlite` 与 `-wal`，统一覆盖 T3 Code 内多 Provider（Codex、Claude Code、Antigravity 等）以及 Local / git worktree 线程，并按绑定工作区隔离过滤；`capture-init --from-now` 支持锚定当前最新已提交水位，在不回扫旧历史的前提下直接开启后续增量实时采集。
  - 管理后台配对页与安装/采集文档同步补充 T3 Code 及 `t3-code` 接入说明；`.gitignore` 默认忽略工作区本地 `.agents/hooks.json`。

## 0.1.16

- 修复登录页与初始化页面的品牌图标和 favicon 在未登录时被重定向到登录页的问题：公开静态资源 `/favicon.svg` 与 `/brand-icon.svg` 在认证前放行。

## 0.1.15

- 品牌更新：管理后台侧栏、启动页、登录页和初始化设置页统一使用新的品牌图标，favicon 同步更新；仓库 README 换成品牌主页，新增品牌素材与规范。

## 0.1.14

- 修复记忆库列表因单条记录的来源链或 SDK 水合失败而整页返回 `read_unavailable` 的问题：单条失败现在只降级该条的来源展示，保留其余记忆可读；管理后台「记忆库」不再显示“记忆服务暂时不可用”。

## 0.1.13

- 历史导入新增 DeepSeek Harness 来源：`source_root` 指向 `~/.dsh/sessions`，读取 `session-*/session.v3.jsonl.zstd`；工作目录与会话 ID 取自会话头，复用本地过滤、幂等去重和项目绑定。只导入文本与工具证据，跳过 reasoning／system／控制事件；含图片等不支持媒体的会话保持 fail-closed。
- 备份导出新增可选加密：`--encrypt --passphrase-file` 使用 scrypt + 分块 AES-256-GCM 生成认证加密的 `.cmh.tar.enc`；`inspect`／`import`／`restore` 自动识别并要求同一口令。内部 `/backups` 版本仍为明文；加密归档需 0.1.13+ 读取，口令丢失不可恢复，加密不是数字签名。
- 历史导入新增可选的本地附件文本抽取：`media_text_extraction: true` 时，PDF 文本层与纯文本附件在来源设备本地抽取、过滤后作为普通文本入库；原始附件字节不上传、不写入 Hub、不发给模型。图片、扫描件、加密 PDF、Office 文档与 URL 引用仍拒绝；忘记／彻底删除不删除来源设备原件；默认关闭，按来源显式开启。
- 媒体守卫补上 `input_image`、`input_file`、`input_audio`、`input_video` 与 `image_url`／`file_url`／`file_data` 的结构性拒绝，避免部分宿主把图像块静默跳过。

## 0.1.12

- 修复管理后台顶栏侧边栏按钮在桌面端点击后破坏双栏网格布局的问题：为移动端遮罩层补齐全局固定定位并仅在窄屏抽屉展开时挂载，修复侧栏关闭按钮样式优先级被通用图标按钮覆盖的问题，同时支持桌面端通过顶栏按钮收起／展开左侧导航栏。
- 补记 0.1.10 与 0.1.11 发行记录，并同步发布计划、路线图、ADR 状态与安装文档中的版本口径。

## 0.1.11

- 重构 Docker 后台管理网页与登录／初始化页面（`apps/console`，ADR-0074）：采用深蓝紫工作台设计语言并解耦上游桌面遗留组件；左侧栏置顶项目空间切换器与新建项目弹窗，消除重复状态卡片与页面底部套娃面板；记忆库改为主从双栏与原地纠正，来源追溯、问答引用与近期动态统一改为右侧滑出抽屉，「忘记／彻底删除」改为模态框确认；「问记忆」支持 SSE 实时流式输出；「设备与接入」直接展示已授权设备卡片并将一次性配对升级为三平台向导；「备份与恢复」支持点击历史版本自动将 `BACKUP_ID` 填入停服导出与恢复命令；补齐查询参数路由同步。
- 历史导入新增 Codex 来源：`source_root` 指向 `~/.codex/sessions`，按 `rollout-*.jsonl` 读取，工作目录取自会话头 `session_meta.payload.cwd`；与 Claude Code 一样走本地过滤、幂等去重和项目绑定。管理页的导入说明同时列出两种来源。
- 连接组件新增离线读取缓存：每次成功读取的回复保存在本机 `read-cache.sqlite3`（权限 0600、明文、30 天过期），断网且传输层失败时按完全相同的请求返回上次结果，并标记 `served_from_cache` 与 `cached_at`；权限、范围或删除类错误不会被缓存掩盖。

## 0.1.10

- 模型调用遇到连接类传输错误时按异常类型重试。此前靠错误文本里是否含 “connection” 判断，DNS 解析失败这类消息会漏判为不可重试，直接失败。
- 修复设置页「用量」一直显示无法读取：审计库把总计放在 `summary` 下，网页读的是顶层字段；接口现在同时给出两种形状。
- 设置页新增费用估算：按审计库里的模型、token 与请求时间计算金额，覆盖 Claude、DeepSeek、OpenAI 与 Gemini 的常用模型；DeepSeek 按官方峰谷规则分时计价（峰段为 UTC 周一至周五 01:00-04:00、06:00-10:00，峰价为谷价两倍）。未知模型明确列为未定价，可用 `CMH_MODEL_PRICES` 覆盖单价或补充峰谷规则。数值是估算，以服务商账单为准。

## 0.1.9

- 修复后台「保存修改」必然返回 503：纠错接口把 bridge 工厂当成实例调用。
- 历史原文搜索改为直接检索 Hub 自己的原文归档。SDK 把原始块一律存为 `shadow` 且搜索不召回，此前按 SDK 召回实现使搜索在真实部署里永远返回 0 条；现在按项目范围检索已过滤原文，沿用忘记／彻底删除抑制，翻页可到任意深度。
- 修复 connector 把带 `next_offset` 的搜索回复误判为 `remote_read_mismatch`。
- 修复长会话进行到约 24 轮后，其他会话的接续摘要被当前会话挤出窗口而静默消失。
- 服务端入库现在也复核管理员凭证与加密密钥，粘贴进对话的敏感值不会再落库或送入外部模型。

## 0.1.8

- 记忆库支持在详情里纠正正文（先校验项目归属再写入，删除仍走治理流程）。

- 历史原文页新增「导入已有会话」说明与可复制命令；服务端无法扫描本机文件，不提供必然失败的按钮。

- 设置页新增「用量」：模型调用次数与 token 合计，明确不是账单。
- 采集守卫不再把内嵌 JSON Schema 的普通工具结果误判为媒体。
- 页面标题与控制台侧栏统一为 Cloud Memory Hub。
- 问记忆写明通用偏好需切换到「全局偏好」，项目之间不自动合并。

界面与可用性修复，全部复用已有后端能力，不新增协议或存储：

- 后台管理页记住所选项目（按实例隔离），单一项目自动选中，刷新不再回到「请选择一个项目」。
- 顶栏与侧栏连接状态改为真实读取结果，NAS 不可达时显示「无法连接 NAS」而非固定「服务已连接」。
- 会话失效时错误提示提供「重新登录」入口，不再只有注定失败的重试。
- 记忆库空态说明为空的原因（未配模型 / 待整理 / 去历史原文核对）并给出下一步。
- 记忆库支持在当前项目内语义搜索，可清除搜索回到完整列表。
- 设备与来源列表显示「最近上传」时间，明确区分「暂时无法确认 / 尚无记录 / 实际时间」，并注明不代表设备当前在线。
- 影响范围面板新增「彻底删除」，与「忘记」明确区分；仅在证明完整的范围内可确认，否则明确拒绝。
- 备份页把「暂不提供恢复」换成可直接复制的导出／恢复命令，并说明为何不能在网页内执行。
- 登录页改称「管理员密码」，首次初始化页给出获取初始化链接的可执行步骤。
- 新增 `reset-admin-password --writers-stopped`：停服后离线重设管理员密码，不影响设备、记忆和加密密钥。
- 后台常驻「实验版本」提示，新增《数据会去到哪里》说明存储位置、外部模型发送范围与删除边界。

## 0.1.7

- 后台管理页更新：自定义下拉菜单、可点击的总览卡片与协作网络详情、统一子页面标题、模型配置测试成功确认条。
- 历史原文和近期活动显示 Hub 接纳时间，不再显示「时间未提供」。
- DeepSeek Harness 通过插件自动采集每轮问答并召回，与 Claude Code／Codex 走同一条上传路径。
- 修复浏览器提交后台登录表单返回 `origin_not_allowed`。

## 0.1.6

- Mac、Linux 和 Windows 可用一条命令部署 NAS，再从管理页配对设备。Agent 执行一次即可等待安装结果。
- 新增本机 Docker 部署入口，默认仅绑定回环地址。
- 安装器自动识别 Tailscale，提示下载、重试、校验和镜像导入进度，并在连接 NAS 前拒绝示例 SSH 占位符。
- 首次设密、登录和后台改密允许短密码、中文和空格。

## 0.1.5

- 在电脑运行一条命令，完成 Linux amd64 NAS 的下载校验、Docker 首装、私网 HTTPS、项目创建和首台 Agent 配对。
- NAS 下载受网络影响时，改从电脑下载同一正式制品并传给 NAS 校验。重试原命令可继续同一次安装和配对。
- 新实例通过安装器打开受保护的首次设置页。输入 `admin` 并保存新密码后才能进入后台，已有实例沿用原凭证。
- 从后台为新项目配对时，即使在用户主目录运行，受支持的客户端也能创建独立项目目录并安装自动采集与接续钩子。
- 更新 README、部署指南和产品主页的安装命令与支持范围。

## 0.1.4

- 后台新增「系统设置 → 账户与安全」，支持验证当前管理员凭证后修改凭证；修改后旧登录会话失效，需要重新登录。
- 合入用户调整的后台样式，修正页面滚动、表单对齐、按钮禁用状态及设置菜单配色；保留既有业务操作和接口。
- 项目接入可配置逐轮自动收发。接续先读摘要，需要细节再取会话 Markdown；无新增长期记忆也可接续。
- 接入安装器检查当前代理与直连路径；网络配置与 Agent 实际使用路径可能冲突时，保留进度并给出精确域名规则、白名单、重启及验证指引。
- Hub 安装脚本在代理路径失败时尝试同一地址的直连下载，保留 HTTPS 证书和下载完整性校验，不修改系统代理。
- 已有设备凭证、MCP 和数据格式保持兼容。源码更新不代表已发布新镜像或已升级现有 NAS，正式制品以 GitHub Releases 为准。

## 0.1.3

- 按参考设计统一深蓝紫后台、登录与设备连接页面，保留原有模型、记忆、原文、配对和备份操作。
- 总览展示真实项目设备／Agent 连接、接纳记录分类与七日 UTC 活动；未知或读取失败明确显示，不用示例数字代替。
- 协作网络随有效来源连接数量生成节点，增加共享链路光点与减少动态效果适配。
- 完善手机导航与键盘操作，并将静态光球素材纳入已安装镜像检查。
- README 增加产品示意图和简明部署／使用步骤；默认引导用户开启 NAS Docker 与 SSH，将部署话术交给电脑端 Agent。
- 增加 NAS 安装指南，复用现有发行包、Compose、初始化与备份流程，说明网页登录、网络准备和现有实例升级边界。
- 数据库、设备凭证、MCP 和安装协议保持兼容。发行附件与安装验收以 GitHub Releases 为准。

## 0.1.2

- 修复原文检索在可选语义查询超时时丢失已完成关键词结果的问题；保留原响应时限及最终来源、内容和权限复验。
- 调整安装命令测试中 Node 辅助进程的启动等待，保留实际安装命令的执行时限与失败断言；不改变用户安装流程。
- 包含以下候选版本功能。最终制品与 NAS 验收仍以发行记录为准。

## 0.1.1（未公开的候选）

该候选当时未创建公开 Release；发行检查发现的原文检索超时缺陷与测试辅助进程等待问题由 0.1.2 修复。

- 修复发行镜像校验对 Docker 存储后端的假设：分别记录已测镜像的原生身份与配置摘要，按归档内的摘要链核验 OCI 镜像，保留旧格式兼容与损坏拒绝。
- 修正首次打开空记忆库的异步测试等待条件，确认加载完成后的空库结果；不修改后台视觉风格。
- 包含下列 0.1.0 候选功能。最终制品与 NAS 验收仍以发行记录为准。

## 0.1.0（未公开的候选）

该候选当时未创建公开 Release；发行检查暴露的问题由 0.1.1 修复。

- 增加一次性链接与直接连接 NAS 的远程 MCP；默认只为现有 Agent 添加连接和 Skill，无须独立 App、Core 或本地模型。保留高级 JSON 配对与本地采集／离线补传入口。
- 增加轻量接入脚本、失败恢复和现有配置备份；配置在安装期间被其他程序修改时拒绝覆盖。Unix 安装命令完整下载后才执行，下载或安装失败不会显示成功。
- 完善新用户引导、模型候选与错误提示、项目原文和来源查看、配对后的下一步；后台视觉风格另行调整。
- 修复 Mac 候选包的 Python 基础解释器选择，并补两台 Mac 安装、共享与交接验收；修复来源目录重建及打开对象授权检查。
- 补充 HNSW 物理扫描的严格格式与已使用范围检查，只区分可证明的未使用预分配区，保留无法证明的残留失败。
- 新增连接组件 send／watch，复用上游 HTTP 客户端，支持来源预检、匹配回执确认、有界重试及中断恢复；使用私有连接配置，拒绝重定向、错误实例及不可信 TLS。
- 新增来源注册、撤销、设备事件上传和状态回执，直接复用上游持久队列；增加项目隔离、过滤复核、重复／冲突、并发撤销和回执中断恢复验证。
- 复用上游脱敏器，补充本地内容／元数据过滤、持久投递队列和隔离连接 CLI；验证并发去重、异常退出恢复及回执匹配。
- 新增版本化设备身份与项目授权 API，支持凭证轮换／撤销、并发版本检查及重启持久性；设备凭证不能进入 Core 管理接口。
- Compose 支持指定已验证镜像；在 NAS 的独立卷中验证初始化、禁网编码、认证及重启持久性，并保存部署证据。
- 整理已确认的 Cloud Memory Hub 产品需求。
- 初始化本地 Git 仓库、开发规范、GitHub 工作流和质量检查。
- 建立 Hy-Memory / MemHub 复用清单、架构草案与验证计划。
- 固定检出上游源码并校验补丁、来源和工作树；保留上游许可证。
- 复用 MemHub Core／管理网页，增加实验性 NAS 认证入口、加密凭证存储与 Linux amd64 容器。
- 增加真实 Core 集成、容器重启持久性验证和对应 CI 定义。
- 采用经隔离回归的新上游 SDK 权威存储基线，停用旧测试补丁；保留原版本和需求约束。
- 构建时获取并校验内置检索模型，新增禁网容器的真实编码检查，避免镜像启动成功但缺少模型。
- 修复上游全新库模式误报，管理网页能选择正确的新版记忆接口；保留最小补丁和原版失败证据。
- 修复新版简化记忆页首次打开后一直加载，复用已有列表、问答及原文组件，并加入相关网页容器回归。

本版覆盖 NAS Linux amd64、通用远程 MCP／Skill 接入、共享原文与任务交接，以及可选 Mac arm64 采集／补传组件。真实 Claude 双机与 Codex 桌面调用已有证据；完整历史自动导入、离线读取缓存、其他宿主自动触发和复杂旧日志全域治理仍是后续范围。最终 CI、NAS 制品与宿主验收状态见 [发布计划](docs/release-plan.md)，未验证能力不列为已支持。
