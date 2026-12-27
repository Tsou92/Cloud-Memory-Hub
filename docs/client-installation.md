[English](en/client-installation.md) · **简体中文**

# 设备与 Agent 自助接入

Cloud Memory Hub 主体运行在 NAS Docker。电脑通过连接组件为已有 Agent 添加 MCP、Skill 和受支持的自动记忆钩子。安装器按需准备本机客户端，记忆核心和模型连接由 Hub 管理。

## 连接整台电脑

在「设备与接入」点击「连接电脑」，选择「自动检测本机 Agent」，然后在目标电脑运行生成的命令。安装器检测支持的宿主、准备连接组件，并用同一设备身份配置检测到的 Agent。也可以只选择其中一个。安装后按宿主提示审查钩子或重新加载，再打开普通目录、仓库、工作树或空白会话。自动记忆会收集启用后的可见提问与最终回复。后台可查看最近钩子、待传数量、Hub 回执和召回状态。宿主实际能力见[验证记录](verification.md)。

Apple Silicon Mac、Windows x64 以及 Linux x64/arm64 提供 Claude Code、Codex、OpenCode、Hermes、DeepSeek Harness、独立 Antigravity 与 Cursor 的设备级接入；Windsurf 提供设备级自动写入与 MCP 按需读取（无轮次内回注接口，专有 `.pb` 历史不包含在导入范围内）。WorkBuddy 提供 Apple Silicon Mac 的用户级接入。Intel Mac（`darwin/x86_64`）因锁定依赖 `cryptography` 无对应架构 wheel，仅提供零依赖 HTTP MCP / Skill 接入。Debian/Ubuntu 桌面安装 Linux 客户端前需先安装 `python3.12-venv`；Linux 后台补传通过 `systemd --user` 管理（无用户总线时返回 `service_session_unavailable`）。其他平台或未提供用户级钩子的 Agent 可通过 MCP 按需读写。 [宿主验收范围](verification.md) · [平台扩展验收](reviews/2026-12-27-platform-expansion.md)

默认写入个人记忆。要把已有共享项目关联到 Git 仓库，使用对应项目下的「让仓库自动归属当前项目」，登记 `cloud-memory-setup repository-key` 输出的指纹。同仓库的工作树遵循同一映射。已知仓库需要对应项目授权。

**开发版新增，v0.1.30 尚无此入口。** 如果先配对电脑、后登记仓库，可在「设备与接入」的「项目设备授权」中逐台点击「补授权」，核对设备和项目后确认。授权覆盖该项目的全部仓库及历史记录。无需重新配对，联网后在仓库内发送新一轮提问即可复测，旧客户端可能需等待约 30 秒。未授权的设备不会把项目内容转存到个人记忆，旧记录和待传内容也不会自动迁移。

旧配对可以在后台开启设备级权限，升级客户端后使用原配置运行 `cloud-memory-setup automation --device --agent codex --config-file <原配置>`。停用时用 `cloud-memory-setup automation-disable --agent codex --config-file <原配置>`。切换宿主时使用对应的宿主参数。

Apple Silicon Mac 上已安装 WorkBuddy 时，可以随自动检测接入，也可以单独选择 WorkBuddy。安装器通过 WorkBuddy 自带的插件管理器启用用户级钩子。安装完成后，在 WorkBuddy 重新加载插件或开启新会话。通用 MCP 可按需读写。

## 一次性链接接入指定项目

使用 Clash、Shadowrocket 或终端代理时，参阅[代理与网络连接指南](proxy-and-network.md)。安装器的网络检查与 Agent 实际连接是两个阶段；需要调整白名单或重新启动宿主时，应先完成提示再验证 MCP。

支持[自动会话接续](adr/0069-automatic-session-handoff.md)的版本，会为 Apple Silicon Mac 上的 Claude Code CLI、Codex 和 T3 Code（Antigravity）准备项目钩子；具体设计见 [ADR-0078](adr/0078-t3code-antigravity-capture.md)。DeepSeek Harness 没有 shell 钩子，改用随仓库提供的 DSH 插件转发同样的事件，见下方「DeepSeek Harness 自动采集」。安装器默认在本机的 `Cloud Memory Hub Projects` 中准备专用目录，也可以绑定你明确选定的已有项目。

默认流程对应 [ADR-0065](adr/0065-one-link-remote-agent-onboarding.md)。正式支持的系统、实际验证的宿主及自动触发边界以发行说明和[接入验证](reviews/2026-11-10-one-link-onboarding.md)为准；接口通用不等于所有 Agent 都已实测。

1. 在 NAS 管理网页创建或选择项目，进入「设备与接入」点击「连接新 Agent」。项目就是要共享的事情，例如“工作计划”；另一台设备要继续同一件事，也选择这个项目。
2. 填写易区分的设备名称，选择使用的 Agent，生成连接链接。链接有效期 10 分钟，每个链接只能首次配对一台设备。
   - 支持 OpenCode 项目插件的版本会在 Apple Silicon Mac 上为 OpenCode 2.2 或更新的 2.x 版本配置自动采集与召回。安装后在绑定目录重启宿主。历史导入仍按各宿主的支持范围提供。见 [ADR-0069](adr/0069-automatic-session-handoff.md)。
   - 在 T3 Code 中使用 **Claude** 或 **Codex** 线程时，选择 `Claude Code` 或 `Codex`；使用 **Antigravity** 线程（或独立 Antigravity 2.0 / CLI）时，选择 `T3 Code (Antigravity)`（命令行参数 `--agent antigravity` 或 `--agent t3-code`）。
   - 若在 T3 Code 中频繁切换多种 Provider 或启用独立 git worktree，可通过 [本地来源采集](source-capture.md) 使用 `adapter_id = "t3-code"` 配合 `cloud-memory-connector collect` / `collect-watch` 统一对 `~/.t3/userdata/statev2.sqlite` 执行跨 Provider 历史导入与增量自动采集（同时按主项目 `workspace_root` 归集 worktree 线程，详见 [ADR-0079](adr/0079-t3code-unified-source-capture.md)）。
   - 若未启用统一采集而仅使用逐轮 Hook：在 T3 Code 中启用独立 git worktree 时，工作路径会偏离主仓库绑定的 `--workspace`，自动钩子不会跨 worktree 采集，请改用通用 MCP / Skill 显式读写或按需为该工作区单独绑定。
3. 在要连接的电脑上，把页面生成的一句话交给 Agent，或运行页面给出的命令。要沿用已有本地项目时，先在 Agent 中打开该目录再发话术，或用 `--workspace` 指定目录。安装器保留其他配置，添加 MCP、Skill 和当前设备支持的自动化，无需管理员权限。
4. 按安装结果重新加载 MCP。结果显示共享目录时，在 Agent 中打开该目录并开始新对话。Codex 首次使用时按界面提示审查并信任已安装的项目钩子。
5. 自动化已配置后，在 A 端正常讨论一个合成项目任务，再在同项目的 B 端继续工作。B 的下一轮应先收到接续摘要，细节可按需读取会话 Markdown。长期记忆由 NAS 上已启用的模型自动整理；即使这次没有新增长期记忆，会话仍能接续。

脚本会检查 Python，按需准备固定版本且经过校验的运行环境。Mac／Linux 与 Windows 使用页面分别生成的命令。Linux x64/arm64 支持安装客户端并配置 `systemd --user` 后台补传（Debian/Ubuntu 需先安装 `python3.12-venv`）；Intel Mac（`darwin/x86_64`）及其他支持 HTTP MCP 的 Agent 可通过 MCP 访问 Hub。首次执行需联网下载连接组件，设备也需要能访问 NAS，例如处于同一局域网或已加入 Tailscale。

短时链接不要公开转发。长期设备凭证只写本机私有配置，不会显示在安装结果或写入 Skill。网络中断后重试同一链接，会恢复同一领取身份；不要为重试删除本地进度。链接过期或被其他设备领取时，在 NAS 生成新的链接。配置发生并发变化时，安装器保留原文件和备份并报告冲突，不覆盖新修改。

页面的「已配对」表示设备身份已签发。安装结果会区分 MCP 已配置和项目自动化已配置；只有宿主加载钩子后才能自动收发。自动采集覆盖接入后的可见提示和最终回答。完整旧历史导入及其他宿主按各自适配验证；通用 MCP 仍可用 `session_briefs`、`session_markdown`、`handoff_save` 和 `handoff_load`。

「设备与接入」在选择 Agent 时显示 MCP 手动读写、自动采集、自动召回和历史导入的支持方式。「已收到会话」表示该来源在当前项目已有可见会话回执。

支持电脑归类的版本可在「设备与接入」的授权卡片上点击「所属电脑」，选择已有电脑或「新建电脑」后保存。把同一台电脑的多份 Agent 授权归到一起，项目总览的「已授权设备」就会将这台电脑计为一台。总览另列「Agent 来源」和待归类的授权数。

在「设备与接入 → 接入诊断」依次核对配对授权、上传回执和另一端读回。选好发送来源后生成测试码，把测试句发到对应项目的 Agent 对话。等这轮回复结束，再点击「检查本次上传」。找到对应来源的本轮钩子记录后，选择接收来源，把读回问题发给已打开的另一端会话。答对后点击「确认已接续」。上传和读回结果显示在对应 Agent 卡片上，本浏览器刷新后也可查看。卡片上的验证按钮会选中对应来源。测试句随对应会话正常归档。

需要回顾任务交接时，在项目总览的「继续上次任务」中查看最近一份交接，点击「查看原文」读取完整内容。

## Hermes 终端自动化

支持设备级自动记忆的客户端可在「连接电脑」中选择 Hermes。安装结果若仍提示启用插件，在同一个 Hermes 配置中运行 `hermes plugins enable cloud-memory-hub`，再打开终端会话。项目绑定入口也可按下方步骤安装。

1. 安装含 Hermes 插件的 Mac 客户端发行包，记下安装器输出的命令目录。使用「设备与接入」下的「高级选项」为 Hermes 手动签发并下载 JSON 配对文件，按[安装与配对](#安装与配对)导入，记下返回的 `config_file`。
2. 将下方占位路径替换为安装器输出的完整命令路径、`config_file` 和要共享的项目目录。使用独立 Hermes 配置目录时，为这两条命令指定同一个 `HERMES_HOME`。

```sh
"/path/to/installed/bin/cloud-memory-setup" automation --agent hermes --config-file "/path/to/private/agent.json" --workspace "/path/to/project"
hermes plugins enable cloud-memory-hub
```

启用后重启 Hermes 网关，从绑定目录打开终端会话，在网页「接入诊断」验证新会话回执和另一端读回。插件与已有记忆提供者共存，采集从启用后开始。见 [ADR-0069](adr/0069-automatic-session-handoff.md#hermes-终端会话插件)。

## DeepSeek Harness 自动采集

DSH 通过 [DSH 插件](../packages/dsh-plugin)启用每轮自动采集和召回。通用 MCP 连接可按需读写。见 [ADR-0072](adr/0072-deepseek-harness-capture.md)。

从「连接电脑」选择 DeepSeek Harness，或使用自动检测。首次使用桌面版时先打开一次并完全退出，再从系统终端执行连接命令。安装器把自动记忆和 MCP 插件装到该桌面 Profile 中。安装后重新打开桌面版即可开始普通会话。仅安装 DSH CLI 时使用 Web Profile。安装器提示 Profile 待处理时，完成上述步骤后重试原链接。

以下步骤用于已有配对、自定义 CLI Profile 或手动安装。

1. 先按上面的流程或本地连接组件取得本机 `agent.json`。
2. 使用设备级配对时，可传入 `--register-host` 让安装器登记插件。手动管理 Profile 时省略此选项，再执行第 3 步。原有项目配对使用 `--workspace` 指定工作目录。绑定写入 `~/.cloud-memory-hub/dsh-capture.json`，凭证保留在原 `agent.json`。

   ```sh
   cloud-memory-setup automation --device --agent dsh --config-file /path/to/private/agent.json
   ```

3. 手动管理 Profile 时，把插件加入正在使用的 DSH Profile，然后重启 DSH：

   ```sh
   dsh plugin --profile desktop add /path/to/Memory-Hub/packages/dsh-plugin
   ```

4. 在 DSH 中开启普通会话，检查后台回执与另一端读回。用户级绑定覆盖普通目录、仓库及空白会话，已登记的项目级绑定优先。委派子会话由其独立入口管理，DSH 插件仅处理用户直接开启的会话。

## 高级：Mac 本地连接组件

以下是保留的 JSON 配对与本地补传路径。旧候选包已在两台 Apple Silicon Mac 的全新运行目录完成安装、双向原文与交接、单端撤销验收，见[客户端实测记录](reviews/2026-11-10-self-service-clients.md)。这不代替上面新流程的 NAS 和各宿主验收。公开下载及实际支持的版本与架构以发行说明为准。原有源码安装保留在 [Agent 接入说明](agent-access.md)。

每台 Mac 安装一个客户端版本，为同一 Hub 项目分别创建独立设备。Mac 不需要运行 Docker 或本地模型；需已安装本机架构的 Python 3.12，并能通过 HTTPS 访问 NAS。首次安装还需联网下载锁定的 Python 依赖。

先分清三个名字：**项目**是要共享的事情，例如“工作计划”；**设备**是每一台 Mac；**AI 应用（Agent）**是你使用的 Claude Code、Codex 等工具。两台 Mac 选择同一个项目，但分别创建设备、下载各自的配对文件。

上手顺序是：安装 Mac 连接组件 → 导入网页下载的配对文件 → 连接 AI 应用 → 保存并读回一句测试内容。网页显示“配对文件已准备”只完成了生成连接文件这一步，还不代表应用已连通。

## 安装与配对

1. 核对发行包摘要，解压对应 Mac 架构的安装包，在解压目录执行 `sh install.sh`。不要使用 sudo。安装器打印客户端命令目录；默认位于当前用户的 `Library/Application Support/CloudMemoryHub/client-releases`，已有版本不会被覆盖。
2. 登录 Hub 网页，创建或选择项目，进入设备接入页，为这台 Mac 创建一个易区分的设备名称并下载配对文件。另一台 Mac 使用同一个项目、另一个设备。
3. 用安装器打印目录中的命令导入文件：

   ```sh
   "/path/to/installed/bin/cloud-memory-setup" import --pairing-file "/path/to/downloaded-pairing.json"
   ```

   上面是路径示例，不能原样复制执行。第一段带引号的路径要换成安装器实际显示的 `cloud-memory-setup` 完整路径，第二段换成刚下载的 JSON 文件路径；保留引号，路径中的空格才不会被拆开。安装器不会把命令加入系统 PATH，因此不要只输入 `cloud-memory-setup`。成功返回 `config_file`，请保留这个配置文件路径，后续所有命令使用它。导入会真实检查连接、项目授权和来源，创建独立私有配置与队列；无需再次运行 `agent init`。相同文件可重试，不会清空队列。不同来源或轮换后的凭证不会静默覆盖已有绑定。

配对文件包含持续有效的设备凭证，请私有保存，接入成功后可自行删除下载副本。不要发到聊天、提交 Git 或放入共享目录。页面关闭后不能再次显示旧凭证；重新签发会使该设备旧连接失效。发现创建结果未知时，刷新并选择已有设备／来源后继续，避免重复创建。

## 连接 Agent

安装组件和导入文件后，还要把连接添加到你使用的 AI 应用。MCP 是应用读写共享记忆的连接方式；Skill 是提醒应用何时调用记忆的说明。请保留应用已有的其他配置。

接受 `mcpServers` JSON 的 Agent 使用：

```sh
"/path/to/installed/bin/cloud-memory-setup" mcp-config --config-file "/path/to/private/agent.json"
```

Codex 桌面所用 TOML 配置使用同一命令加 `--format codex`。将输出新增到该 Agent 的 MCP 配置中，保留其他连接；不要覆盖整个已有配置文件。输出只有命令和私有配置路径，不包含设备凭证。重新连接 MCP 或开始新会话后，检查 `memory_recent`、`memory_remember` 和 `handoff_save` 等工具是否可用。

安装目录中的 `skill/cloud-memory-hub/SKILL.md` 是公共 Skill 模板，可按 Agent 的 Skill 安装方式添加。仅使用 Skill 的终端 Agent，还需按 [CLI 备用入口](agent-access.md#cli-备用入口)绑定已安装命令和 `config_file`；没有 MCP 或明确的本机绑定时，Skill 不会自动猜测凭证。MCP 提供通用读写工具，Skill 约定调用时机；每轮自动触发由各 Agent 的实际能力决定。

## 后台补传与状态

先安装该设备的后台服务，再启动：

```sh
"/path/to/installed/bin/cloud-memory-setup" service install --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" service start --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" service status --config-file "/path/to/private/agent.json"
"/path/to/installed/bin/cloud-memory-setup" status --config-file "/path/to/private/agent.json" --check-remote
```

后台服务在当前 Mac 用户登录后运行，负责已入队内容的补传。暂时断网自动退避重试；凭证撤销等永久错误会停止，修复配置后显式启动。它不会扫描历史对话，也不代替 Agent 保存记忆。用户退出登录或 Mac 休眠时不能保证运行。

| 状态 | 含义 |
| --- | --- |
| `queue.queued` | 已保存在本机、待发送的条数 |
| `queue.accepted` | NAS 已持久接纳的条数，不代表全部已完成模型提炼 |
| `queue.rejected` | 明确拒绝的原因和数量，原有队列保留 |
| 服务 `installed/loaded/running` | 本机服务配置、加载与进程状态，不代表在线 |
| `remote.authorized` | 本次真实检查时，设备及当前项目／来源授权可用 |
| `remote.unavailable` | 本次检查失败，结合固定错误码处理，不能解释为没有记忆 |
| `processing.not_checked` | 尚未查询事件处理进度；不加 `--check-remote` 时不会联网 |
| `processing.checked` | 已核对当前来源最近最多五条本地事件；空样本只代表没有待核对项 |
| `processing.partial/unavailable` | 部分／全部回执查询失败，已验证的其他项仍保留 |

带 `--check-remote` 时，`processing.events` 展示按本地入队顺序采样的最多五条事件。
每项区分 `local_status` 与 `remote_status`：本地待传事件也可能已有服务器回执（例如上次
响应丢失），状态检查不会修改或确认队列。明确没有回执显示 `no_receipt`；路由、权限、网络
和本地已接纳回执缺失分别报告错误，不当作尚未上传。

服务器 `processing_state` 保留 `pending`、`running`、`waiting_for_model`、
`waiting_for_permission`、`completed` 等实际任务状态。`completed` 只表示服务器任务完成，
不证明记忆提炼、检索或另一端读取已经成功。`server_enqueued_at` 为任务首次入队时间，
`processing_updated_at` 为任务最近更新时间；旧 Hub 未提供时间时为 `null`。
`latest_known_enqueued_at_in_sample` 和 `latest_known_completed_update_at_in_sample` 只汇总
这份样本中已知的时间，不是该设备全历史最后同步成功时间。`checked_at` 只是此次查询时间。

此命令只读回执元数据，不发送原文、触发上传、确认队列或建立状态缓存。
部分失败也返回非零退出码：存在可重试失败时为 `3`，其余检查失败为 `2`。

排障先运行带 `--check-remote` 的状态命令。`device_authentication_required` 检查网页设备是否被撤销或重新签发；`source_permission_required` 检查项目授权与来源；暂时网络错误检查 NAS 和 HTTPS 网络连接。不要通过删除队列或重建身份消除错误。

若服务显示 `needs_attention`、退出码为 `126`，同时远程授权检查正常，应检查本机运行目录。实际验收中，macOS 系统保护拒绝后台进程读取 Desktop 内的自定义安装目录。使用默认的 `Library/Application Support/CloudMemoryHub/client-releases` 重新安装，并按下述方式切换服务注册；原配对配置和待传队列保留。

停止服务使用 `service stop`，移除后台服务使用 `service uninstall`，参数同上；两者都不删除配对信息或待传队列。升级到新客户端版本前，用旧版本停止并卸载旧后台服务，再用新版本的命令重新安装、检查并启动；保留旧版本可供回退。项目已有旧版本钩子时，安装器会保留原配置并报告冲突，升级时需要核对钩子的运行时路径。不同版本的 MCP 进程也需重连后才会切换。

## 两台设备验证

在第一台 Mac 的已连接 AI 应用中发送：“请用 Cloud Memory Hub 记住：这是我的第一次共享测试。”确认应用实际调用了保存工具，结果为 `accepted`（NAS 已收到）。然后在管理网页选择相同项目，打开“历史原文”，应能找到这句话。

在第二台已连接同一项目的 Mac 上发送：“请从 Cloud Memory Hub 读取刚才的第一次共享测试内容。”确认应用调用 `memory_recent`，并读回同一句话。只显示“连接成功”或回复“我记住了”，不能代替实际读写结果。

如果“历史原文”已经收到，而“记忆库”暂时没有内容，请检查模型是否已配置并开启整理；原文接纳与提炼长期记忆是不同阶段。如果读取报错，按连接或权限错误处理，不把它当作没有数据。

交接使用 `handoff_save` 返回的完整 `handoff_id`，再由第二台 Mac 使用 `handoff_load` 读取。原文和交接不必等待模型提炼；语义搜索由 NAS 模型处理后可用。

已在本机排队的内容不等于已经共享。不要将实际 Agent 未调用工具的问题与网络问题混为一谈。读取失败时，如果该请求此前成功过，连接组件会用本机缓存副本回答，并在结果里带 `served_from_cache` 与 `cached_at`；权限或删除类错误不会被缓存掩盖。缓存位于 `~/.cloud-memory-hub/` 状态目录、明文、30 天过期，详见[数据会去到哪里](data-and-privacy.md)。对应设计与验收边界见 [ADR-0060](adr/0060-self-service-pairing.md) 与[处理状态合同](adr/0062-client-processing-status.md)。
