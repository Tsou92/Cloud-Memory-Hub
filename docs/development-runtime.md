# NAS 安装、运行与升级指南

适用于公开发行版本的 NAS 安装与维护；下载、版本和校验文件以 [GitHub Releases](https://github.com/Tsou92/Cloud-Memory-Hub/releases) 为准。管理核心和网页复用 MemHub；普通业务的受控备份、空目标导入与同实例历史回滚已实现，并通过 NAS 的 11 项正常恢复及 7 项真实进程中断检查，操作与范围见[备份与恢复](backup-and-recovery.md)。下文保留旧实例迁移和诊断文件治理的独立边界，不以业务恢复通过代替全部旧日志治理；网络边界见 [ADR-0002](adr/0002-nas-runtime-boundary.md)，历史治理证据见[在途任务取消及恢复记录](reviews/2026-11-10-inflight-execution.md)。

## 发行版首次运行

不熟悉终端的用户先看[让 Agent 帮你安装](nas-installation.md)。手动操作时，准备 Linux amd64 NAS 上的 Docker / Compose，按[手动安装](nas-installation.md#手动安装)下载并校验镜像及源码包，导入镜像；
在解压目录的 `.env` 填好固定 `CMH_IMAGE` 和自己的 `CMH_PUBLIC_ORIGIN`。本段仅用于全新实例；已有数据直接看[升级说明](#已有实例升级保持配置和身份)。

```sh
docker compose run --rm setup &&
docker compose up -d --no-build hub &&
docker compose ps hub
```

初始化只做一次。包含首次设置功能的镜像启动后，可在电脑上运行 `scripts/install-hub --nas nas --open-admin` 打开初始化页面。手动部署时，也可在 NAS 自己的终端取一次性链接：

```sh
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub setup-link
```

只在自己的浏览器打开该链接，输入 `admin` 并设置新密码。旧镜像仍按原来的方式，在 NAS 本机终端查看私有管理员凭证：

```sh
docker compose exec hub cat /config/admin-token
```

只在登录页粘贴凭证，随后创建项目、配置模型，再进入「设备与接入」为每台电脑生成独立的一次性链接。
电脑端跟随页面的一条命令或 Agent 安装话术即可，无须额外安装图形 App。用一条测试记忆完成保存和跨端读回，再试任务交接。

默认端口只绑定 NAS 的 `127.0.0.1:8800`，不能在另一台电脑把 `localhost` 当作 NAS 地址。
需用已配置的 HTTPS 反向代理连接该回环端口，并保证 `.env` 的 Origin 与浏览器实际地址一致；现有验收使用 Tailscale HTTPS。
HTTPS 尚未准备好时先完成网络配置；不要关闭 TLS 校验或把管理员凭证放进公开链接。

## 从源码构建与首次运行

需要 Docker 与 Compose，以及可访问 GitHub、锁定依赖和 Hugging Face 模型文件的构建网络。目标为 Linux amd64；其他主机架构运行该镜像需要 Docker 的模拟支持。镜像包含第三方许可证和上游来源清单，以及构建时按固定摘要校验的内置检索模型；首次运行无需下载它。源码检出及依赖安装不会访问本机 Agent 历史。

在仓库根目录执行：

```sh
docker build --platform linux/amd64 --tag cloud-memory-hub:development .
docker compose run --rm setup
docker compose up -d --no-build hub
docker compose ps
```

Apple Silicon 开发主机可为 Compose 命令设置 `DOCKER_DEFAULT_PLATFORM=linux/amd64`。首次初始化创建管理员凭证、加密密钥、实例身份和独立治理记录；重复初始化会拒绝覆盖，不作为重启步骤。

Compose 支持用 `CMH_IMAGE` 指定本次已验证的镜像标签，默认仍为 `cloud-memory-hub:development`。NAS 验证使用独立的提交标签，并设置独立 Compose 项目名；不得复用已有服务的数据卷。构建时传入 `--build-arg CMH_REVISION=<提交编号>`，可在镜像标签中追踪来源。`CMH_IMAGE` 同时作用于初始化、服务和禁网模型检查，避免混用版本。

在自己的终端生成初始化链接，然后在本机浏览器打开它并设置新密码：

```sh
docker compose exec hub /opt/cmh/venv/bin/python -m cloud_memory_hub setup-link
```

不要把该输出粘贴到公开日志、Issue 或聊天。网页通过受限会话访问；容器重启后重新登录。模型配置界面来自上游，真实模型的测试／激活会访问相应提供商，当前验证使用未激活的合成配置。

## 迁移管理员登录方式（开发分支）

升级保留旧管理员 Bearer。先确认日常脚本已改用各自的设备凭证，管理操作可在网页完成。到「设置 → 账户与安全」改密，保存新密码并勾选停用旧版管理员 Bearer。未勾选时保持原有方式。核对所有旧浏览器已退出、新密码可以登录，以及原设备能继续连接。此后用网页配对，`--open-admin` 只打开登录页。遇到限速请等一分钟再试，同一代理后的用户可能共享等待窗口。兼容范围见 [ADR-0067](adr/0067-administrator-credential-change.md)。

普通改密与离线重置均保持仅会话模式。若必须恢复旧版管理工具或退回不识别新记录的镜像，先在当前版本按下节停服重置，在 `--writers-stopped` 后显式增加 `--restore-admin-bearer`，设置全新密码。先验证恢复的管理入口和原设备连接，再回退。恢复兼容会重新允许管理员凭证文件用于 API，请限制文件访问。

## 忘记管理员密码

忘记密码不等于丢失数据。密码只保护后台登录，与设备凭证、项目授权、记忆和加密密钥相互独立；重置不会让已连接的 Agent 断开。

先停服，再用**同一个数据、配置和治理卷**执行重置。以下命令在 NAS 的安装目录执行（默认 `~/cloud-memory-hub-install`，安装器完成时会打印实际路径）。在交互式 Bash 中执行下列命令。通过隐藏输入传入新密码，执行前关闭命令跟踪。若重置失败，保持停服并检查配置和权限。

```bash
(
  set +x
  set -e
  IFS= read -r -s -p '新管理员密码 ' cmh_new_password
  printf '\n'
  test -n "$cmh_new_password"
  docker compose stop hub
  printf '%s\n' "$cmh_new_password" | docker compose run --rm -T --no-deps hub reset-admin-password --writers-stopped
  unset cmh_new_password
  docker compose up -d --no-build hub
)
```

成功后用新密码登录。命令只替换 `hub_config` 卷中的管理员凭证记录，不迁移、不删除数据；旧后台会话全部失效。失败时返回非零并保持原文件不变，按提示检查配置卷权限（目录 0700、文件 0600、属主为运行用户）。这不是加密密钥轮换；配置卷仍应纳入私有备份。

## 数据与停止

新增严格诊断策略的开发镜像在创建服务前接管该进程的 Python 日志输出。debug 仍可使用，但日志只保存步骤、耗时、计数、规范请求标识和安全错误定位，不保存提示、响应或任意异常正文。SDK 独立使用仍有 legacy 默认。直接调用 create_hub 也会分离宿主的自定义日志处理器，保留对象且不关闭文件；应在专用进程运行 Hub。活跃旧日志资源会导致策略启用明确拒绝，应先结束旧资源后重试。见 [ADR-0041](adr/0041-strict-diagnostic-content-policy.md)。

已有诊断文件的只读范围检查见 [ADR-0042](adr/0042-diagnostic-file-governance.md)。开发者可运行 `make probe-diagnostic-inventory` 验证真实接纳请求、原生共根日志及前后数据不变；该命令仅创建独立合成实例，不检查或清理日常数据。当前未接通管理员文件删除入口、持久清理进度或旧日志恢复重放，不因解析器返回 remove 就认为文件已经删除。

此策略不清理升级前已存在的日志文件或 Docker 日志；回退旧镜像也会恢复旧诊断输出行为。普通业务升级按下文的备份和兼容性步骤执行；旧日志全域治理仍是单独的后续范围，不能只因新日志没有正文就认为旧副本已删除。

- `hub_data` 保存 Core 数据、接纳的处理任务及索引；`hub_config` 保存管理员凭证、加密密钥、加密的模型凭证数据库，以及设备身份／项目授权、来源、事件回执及完整已过滤原文库。配置卷现在也包含长期历史正文，必须纳入与数据卷一致的私有备份和治理范围。设备权限协议见 [ADR-0004](adr/0004-remote-device-access.md)，上传及回滚语义见 [ADR-0006](adr/0006-remote-ingest.md)。
- `hub_governance` 保存不含正文的治理意图、执行记录及独立 SDK 准入日志，独立挂载至 `/governance`；普通业务快照恢复不能覆盖或删除它。自定义 `CMH_GOVERNANCE_DIR` 时，目录不能位于 data/config 内，也不能包含它们。机制与限制见 [ADR-0011](adr/0011-governance-authority-and-offline-sync.md) 和 [ADR-0038](adr/0038-durable-sdk-admission.md)。
- 普通停止使用 `docker compose down`；不加 `--volumes`。保留卷后再次启动会复用配置和数据。
- 配置密钥丢失会导致加密凭证无法读取。候选 Compose 增加独立 `hub_backups` 卷与容器内调度，默认关闭；配置方法见[备份与恢复](backup-and-recovery.md)。新镜像默认 `supervise`，显式 `serve` 仍可用但不执行定时备份。已有自定义 Compose 需要增加 `/backups` 可写私有挂载。全量归档导入、保留当前安全授权与治理的同实例历史回滚、损坏归档拒绝和一次真实进程中断恢复已有 NAS 合成数据证据；0.1.2 最终发行包的 NAS 安装和升级已通过；断电、硬盘故障及全部中断位置仍未验，不能据此承诺任意灾难恢复。
- 初始化中断后不要直接删除既有凭证重试；先检查配置卷并保留副本，避免覆盖已经使用的密钥。

## 已有实例升级（保持配置和身份）

包含 [后台更新](#后台版本更新) 的受管理实例可以从系统设置发起更新。以下维护流程适用于首次启用执行器、自定义部署和有专用迁移步骤的版本。

以下顺序复用已实现的冷备份与容器入口。0.1.2 原发行镜像已完成隔离服务与日常 NAS 的冷备升级、原 MCP 读取／写入及读回，见[最终制品验收](reviews/2026-11-10-final-artifact-acceptance.md)；本轮没有重新执行失败回退，已有恢复演练保留其原版本边界。仅适用于当前存储格式相容的版本；需要治理或原文迁移的旧实例，先按下文对应迁移说明处理，不能用换镜像绕过版本检查。

先校验候选镜像的下载摘要、Linux amd64 平台和 `org.opencontainers.image.revision`，保留旧镜像。在私有目录保存原 Compose、`.env` 和实际三个卷名，记录旧版本；不要公开这些配置。沿用原 Compose 项目名、原 data/config/governance 卷、HTTPS Origin、端口和资源限制，不运行 `setup` 或 `init`。

将 `.env` 的 `CMH_IMAGE` 改为已核验的固定候选镜像。已有 Compose 仅在缺少 `/backups` 时按本仓库配置增加独立挂载；已经存在的备份挂载保持原样，不重复新增或改名。新增目标目录须为运行用户 `1000:1000` 拥有、权限 `0700`。使用默认 `supervise`，移除已有的 `command: ["serve"]` 覆盖或明确改成 `command: ["supervise"]`。不要把备份放入运行三卷内，也不要更名或新建三业务卷来代替升级。

停止原 Hub 和所有挂载同一三卷的写者后，用候选镜像创建并完整检查升级前版本。此命令也适用于尚无备份调度器的旧镜像；备份实现来自候选镜像，数据与身份来自原卷：

```sh
set -eu
docker compose stop hub
docker compose run --rm --no-deps --entrypoint /opt/cmh/venv/bin/python hub -c 'import json, os; from pathlib import Path; from cloud_memory_hub.config import HubConfig; from cloud_memory_hub.backup_store import create_backup, inspect_backup; root = Path("/backups"); result = create_backup(HubConfig.from_environment(), root, revision=os.environ["CMH_REVISION"]); checked = inspect_backup(root / result["backup_id"]); print(json.dumps({key: checked[key] for key in ("backup_id", "created_at", "file_count", "total_bytes")}))'
docker compose up -d --no-build hub
docker compose ps hub
```

备份或校验失败时停在该步骤，保留原卷和已有版本，不继续切换。保存成功返回的备份 ID；启动后核对健康、网页实际 revision、原实例身份和项目权限，再通过原有 MCP 配置读取已知记录或交接，不能只凭首页或容器处于 running 判成功。管理员和模型密钥无需重新填写，客户端不重新配对。备份计划默认关闭，升级验收后按[备份与恢复](backup-and-recovery.md)启用所需周期。

升级失败不自动恢复旧镜像或覆盖数据。先停止候选并保留失败现场；只有确认没有恢复未完成标记、没有不兼容迁移且旧版能读取当前格式时，才恢复原 Compose／`.env` 并显式启动旧镜像，继续使用当前三卷。需要回退业务内容时使用[同实例历史回滚](backup-and-recovery.md#同实例历史回滚)，保留较新的设备安全状态和治理记录。发现 `.cmh-restore-incomplete.json` 时保持停服，按该指南处理，不能切换到不认识标记的旧程序强行启动。

## 后台版本更新

打开管理后台会自动查询官方 GitHub 稳定发行版。发现新版时，可点击侧栏版本号旁的「更新」，也可从「系统设置 → 版本更新」进入。确认目标版本后启动更新。运行状态在更新服务的持久卷里。Hub 重启后使用原管理员凭证重新登录即可查看结果。

支持该功能的发行版由安装器启动独立 `updater`。从旧版升级时，先按上节更新镜像，使用新版配套的 `compose.yaml` 并合并原覆盖配置，然后启用同一 Compose 项目的 `updates` 配置。保留原项目名、服务端口、原卷和 `.env`。新版 Compose 定义了更新状态挂载及切换副本所需的卷名变量。

```sh
docker compose --profile updates up -d --no-build --pull never hub updater
```

`updater` 持有本地 Docker socket 和部署目录写权限。它只处理同一 Compose 项目中的标准命名卷。数据目录为宿主目录、自定义卷驱动或需手工迁移时，使用上一节的维护流程。

后台切换的目标是 Hub 服务。执行器独立保持运行，负责继续处理状态和回退。需要升级执行协议时，发行说明会标明维护步骤。

开发版执行器按正在运行的 Hub 镜像选择 `linux/amd64` 或 `linux/arm64`，仅接受本项目本地发行标签或官方 GHCR 的明确版本标签。目标版本缺少对应架构的回执会在停服前中止。已发布的 `v0.1.30` 及更早版本的执行器只支持 amd64，ARM64 用户应保留现有配置和卷，在维护窗口按发行说明更新执行器后再使用后台升级。详见[隔离验收记录](reviews/2026-12-27-arm64-updates.md)。

更新先在线准备镜像并检查空间，然后暂停请求、停止写者，以原 data、config、governance 和 backups 卷创建独立副本。新版通过健康检查后开放请求。失败自动恢复原镜像和原卷。原卷保留，磁盘需要容纳数据副本，切换时长取决于复制与启动速度。宿主 Docker 或磁盘暂时不可用时，执行器保留恢复记录并重试。 [设计与验收条件](adr/0081-managed-release-updates.md)

## 已有实验实例的治理迁移

当前开发版本要求设备权威库版本 3、主治理日志版本 2 及独立准入日志，旧实例不会在普通启动时自动迁移。先停止 Hub，确认旧容器已经退出，并完整备份现有 config/data/governance 三卷；保存原镜像标签、Compose 配置及校验值。然后使用本轮镜像与包含治理卷的新 Compose 文件执行：

```sh
docker compose stop hub
docker compose ps -a hub
# 确认停服并完成私有备份后
docker compose run --rm setup migrate-governance --writers-stopped
docker compose up -d --no-build hub
docker compose ps
```

`--writers-stopped` 只是已停服的显式声明；命令不会代替操作者停止其他挂载相同卷的容器。应使用同一个 Compose 项目名及既有 config/data 卷。迁移保留实例 ID、设备凭证和授权，不执行真实历史导入或启用模型。重复执行只核验既有绑定；不能修复缺失或不可信的治理记录。缺失身份库、密钥错误、记录损坏和水位倒退都应保持停服并恢复可信副本。

版本 3 身份库与版本 2 主治理日志不能交给旧镜像运行。治理操作已经存在时，不允许通过回滚身份库、丢弃治理卷或恢复旧镜像来重新开放。普通记忆治理已接入执行与启动恢复；恢复完成前不开放服务写入，无法证明安全的旧／已许可任务或未支持范围继续拒绝。上游不满足 Hub 删除语义的直接删除入口仍返回 409，暂停或拒绝不计作治理完成。

准入升级仍使用同一个显式迁移命令：先建立 `governance/admissions.sqlite3`，将其身份绑定在主治理日志中，再原子升级身份库与外部见证。历史治理目标、设备凭证和实例身份不变。新版普通启动不会自动创建缺失准入日志；已经绑定的文件丢失时须保留现场，不能新建空库替代。新接纳任务使用内部 `cmh2` 身份，旧回执保留 `cmh` 身份，HTTP 事件格式及回执接口不变。见 [ADR-0038](adr/0038-durable-sdk-admission.md)。

开发镜像 `c0467f5` 已在本地及 NAS 的独立临时卷中通过六套安装探针、完整 Compose 验证及实际双镜像验证：未迁移时新版拒绝启动；重复迁移保持日志、意图及身份绑定不变；新版重启可完整读取原事件。只恢复旧身份库、保留新 Core／治理日志时，旧 `cde427c` 镜像的实际启动命令以 `governance_version_unsupported` 拒绝，Core／治理文件摘要不变。

NAS 常驻空实验实例已停服备份 config/data/governance 三卷及 Compose／环境配置，显式迁移两次验证幂等，并升级到 `cloud-memory-hub:dev-c0467f5`。身份库版本 3、主治理日志版本 2 和准入双重绑定核验通过；实例身份、凭证、挂载、资源限制及回环端口保持不变，启动与再次重启后均运行健康。未启用外部模型、导入真实历史或调整 SSH；这不代表完整产品交付。证据与未完成项见[验证记录](reviews/2026-11-10-inflight-execution.md)。

## 已接纳原文迁移

接纳扩展 `cmh_ingest_schema=2` 与设备权威库版本 3 是两个独立版本。新的归档镜像拒绝普通启动旧接纳格式；先完成上面的治理迁移（若需要），保持停服，完整备份 data/config/governance 三卷、镜像标签及部署配置，再执行：

```sh
docker compose run --rm setup migrate-originals --writers-stopped
docker compose up -d --no-build hub
docker compose ps
```

该命令要求三个存储租约均可取得，逐条从旧队列冻结输入恢复 Event，与旧摘要、身份和重新生成的 WriteRequest 比对，所有记录通过后一次提交。旧队列已回收、表示有歧义或内容不符时返回 `original_migration_source_unproven` 并回滚整个迁移，不能填空正文后继续。重复运行只验证现有归档。详细兼容边界见 [ADR-0017](adr/0017-accepted-original-archive.md)。

没有下迁移；旧镜像会拒绝新格式。升级后出现问题应保持停服并诊断，不能直接切旧镜像，更不能修改版本号绕过检查。恢复升级前完整备份也必须保留并验证当前独立治理权威，不能用旧备份覆盖新的忘记／删除记录。现在可按[受控恢复指南](backup-and-recovery.md)执行同实例历史回滚或空目标导入；所选版本必须满足该指南的身份、密钥、治理链和未完成写入检查，不支持直接混搭或覆盖三个旧卷。

## 原文关联扩展

类型化关联新增独立 `cmh_lineage_schema=1` 及两个只含关系的表，随启动在原有配置库中创建，不改变接纳 schema 2。既有原文 v1 实例仍须先执行上面的显式迁移。未知版本或半套关系表拒绝启动；不删表重建。常规写入与 unknown 恢复在关联保存成功后才完成；旧 completed 任务以原回执和 SDK 成功结果分批补核对，不重发模型。完整备份须继续覆盖三个卷。该关联扩展本身允许旧归档代码忽略新增表，但当前身份库、治理日志与准入绑定的版本要求仍然适用；不能据此使用旧镜像回退。

SDK 和 Core 都从 manifest 固定源码及补丁构建，Hub 锁文件将两者指向隔离检出目录；本地使用 editable，Docker 使用自足 wheel，不依赖宿主源码。SDK 构建约束固定 setuptools／wheel，运行依赖版本保持原锁定集合。安装探针必须核对实际 site-packages 并验证 variant 持久化，不能以源码存在证明镜像已带补丁。

## NAS 目标与当前边界

部署前按目标 NAS 的架构、可用内存、磁盘空间和其他容器负载确认资源余量。当前容器限制为 3 GiB 内存、2 CPU，提炼任务并发为 1；这只是初始保护配置，不能替代真实模型、历史导入和索引负载测试。

运行卷与备份应尽量放在不同故障域，可通过 `CMH_BACKUP_PATH` 将备份放在不同磁盘的私有目录；实际宿主路径、权限和容量告警仍须逐次部署核对。限定恢复流程已在 NAS 独立卷完成[演练](backup-and-recovery.md#nas-恢复演练记录)，不代表宿主磁盘故障已测。RAID0 中任一盘故障会影响该阵列，RAID5 也不能代替版本备份。

当前 Compose 只发布本机回环端口。远程入口必须配置明确的 HTTPS Origin（`CMH_PUBLIC_ORIGIN`）并经过认证边界；还未提供或验证通用生产反向代理配置。Tailscale HTTPS 已通过[两台 Mac 的 MVP 验收](reviews/2026-11-10-two-host-mvp.md)，其他 NAS 转发和第三方网络方案仍待实际验证。容器地址不能作为 NAS 外部可达地址使用。

SSH 能连接不等于可以操作 Docker。部署前在同一账户执行 `docker info` 和 `docker compose version`；如果 Docker socket 返回权限错误，应先由 NAS 管理员配置账户权限。不能通过放宽 socket 的全局访问权限来绕过。当前核对结果见 [NAS 运行记录](reviews/2026-10-23-nas-preflight.md)。

当前 `serve` 在启动 Core 前独占 data/config/governance 根目录的 `.cmh-storage.lock`；`init` 和 `migrate-governance` 也参与同一协议。`storage_in_use` 表示另一个参与协议的进程仍持有至少一个目录，命令拒绝继续；应先正常停止原服务并观察进程退出，不能删除锁文件来解锁。进程退出后 OS 自动释放锁，空文件保留。根目录和锁文件须为当前运行用户所有、私有权限，拒绝软硬链接及其他不安全形态。详见 [进程互斥设计](adr/0013-runtime-storage-exclusion.md)。

不识别此协议的旧镜像及直接调用 SDK 的程序不受上述锁约束。第一次升级仍须显式停服核对；迁移继续要求 `--writers-stopped`。Compose 的 setup 服务也挂载同一 data/config/governance 三个卷；自定义维护容器必须使用相同挂载，不能锁住镜像内另一个空目录后宣称原业务存储已独占。进程锁不等于在线队列已经排空；当前治理执行另行暂停处理任务、核验准入证明并清理确认范围，旧／已许可任务的完整副作用覆盖仍待完成。

## 可复现验证

```sh
make check
make check-runtime
make probe-inflight-governance
make check-upstream
make check-web
make check-container
```

`check-upstream` 需要 Node 可用，复用上游隔离执行器运行 Core 的 PR 测试集，排除性能和真实外部服务测试。模型缺失会先按上游清单获取并校验，不以跳过模型测试冒充完整验证。

`check-web` 使用固定 Node 镜像构建网页并测试首启、SDK 记忆库／历史和原有记忆空间。它针对本次兼容补丁，不等于整个网页测试集或完整产品验收。

`probe-inflight-governance` 在四个独立进程中验证真实 HTTP 处理入口、生产启动恢复及 SQLite 队列：forget 保留完整原文，purge 清除目标正文，仅恢复旧 Core 后同一签名操作自动重放。模型就绪和 embedding 使用合成条件，不调用外部模型；安装包验证另以脚本的 `--installed` 参数检查模块来源。这不替代真实客户端或网络入口验收。

容器检查在当前 Docker 端点创建随机命名的独立 Compose 项目和临时卷，先在禁网、只读容器中验证模型摘要及真实向量生成，再验证初始化、身份／跨源拒绝、网页登录会话、模型配置密文存储、重启后的配置和密钥可读性。设备探针另验证零权限签发、项目授权、凭证轮换、重启持久性，以及撤销后再次重启仍然失效，随后仅清理该次测试资源。它不访问用户模型、真实 Agent 或生产卷。

来源采集探针补充合成 Claude 格式文件 → 已安装 capture/send CLI → 真实 HTTP/Core 队列及重启验证；Mac 上实际 Claude CLI 使用单独的 `make check-claude` 隔离探针。结果和边界见[采集验证记录](reviews/2026-10-24-claude-native.md)。

读取探针在停止临时 Hub 后，用真实 SDK 导入合成夹具，再启动服务，经已安装 CLI／实际 HTTP 验证项目检索、原始引用、重启持久性和撤销后拒绝。离线夹具导入不算远程事件提炼成功；详细证据见[授权读取记录](reviews/2026-10-24-scoped-retrieval.md)。

远程验证可在目标 NAS 已加载镜像后，设置 `DOCKER_HOST=ssh://nas` 和相应的 `CMH_IMAGE`，直接运行 `uv run --locked python -m scripts.smoke_container`，复用同一测试。先用相同环境执行 `docker info` 确认目标端点；必须具备 NAS Docker 权限，并将远程结果与本地结果分开记录。此处的 `nas` 是开发主机 SSH 配置中的连接别名。

上传探针使用已安装的连接库过滤合成事件，再通过容器内真实 HTTP 写入 Core 队列。第一次故意不确认本地回执，重启后重放同一事件，核对只有一个任务，再撤销来源并重启检查。此验证不依赖 SSH 端口转发，不激活模型，也不等于两个真实 Agent 的同步或一分钟可召回验收。

认证测试不代表浏览器全流程、六入口、跨设备同步或外部模型已经通过；以验证记录的证据范围为准。

稳定来源屏蔽更新见 [ADR-0033](adr/0033-durable-source-suppression.md)：新忘记／彻底删除操作在独立治理记录中保存来源摘要，原文清除后仍拒绝同来源修订。数据库格式不变。旧忘记可沿用保留原文的屏蔽依据；旧彻底删除若已丢失来源对应关系，所属项目的新上传返回 `governance_source_rules_unavailable`，该项目的 SDK 写入也拒绝。不要删除治理记录来解除保护，也不要回退到缺少此修复的镜像后继续上传；需要原来源资料才能补齐旧规则，自动修复工具尚未实现。升级仍须停服备份三个卷。

实际历史输入扩展保存在配置卷的 `cmh_context_schema=1`／`cmh_event_contexts`，与原输出关联原子提交，不改变 lineage v1。升级前继续停服备份三个卷；该扩展表本身可被旧版忽略，但不豁免当前身份库及治理日志的版本门禁。旧结果中的缺失字段不能自动补成空依赖；只从既有 SDK 结果核对，不重跑模型。`make probe-input-context` 验证真实 writer 配合合成决策的跨进程恢复、来源依赖和链未覆盖时的拒绝，详见[记录与限制](reviews/2026-10-29-input-context.md)。

## 治理恢复更新（2026-11-09）

普通记忆的已完成 forget 在启动时重新应用原签名范围的抑制，防止恢复旧业务数据后重新进入 SDK 提炼输入。目标项目存在未建模实体副本时拒绝恢复；含生产力记录的 forget 也明确拒绝，因为其完整内部输入抑制尚未实现。旧未提交计划仍可丢弃重验，不能把仅有计划签名当作日志意图已提交。请求身份、实际回归及尚未完成的范围见[本轮记录](reviews/2026-11-09-governance-retry-and-entities.md)。

[ADR-0037](adr/0037-chroma-purge-sequence.md) 约束 Chroma 日志清理：目标正文和向量日志需要清除，但无正文的真实 DELETE 墓碑留给原生消费/回收流程，不能手工清空队列或重置水位。`governance_chroma_sequence_invalid` 表示当前序号完整性无法证明；应保留现场和最新治理目录，停止继续写入，先诊断或恢复一致的业务副本。不能通过改水位、重复提交空写入、丢弃治理记录或切回旧镜像来解除保护。该检测不证明任意混搭备份整体一致，也不会自动补回旧版本可能遗漏的写入；是否已安装验证以对应提交的记录为准。

## 在途任务取消与恢复（2026-11-10）

完整准入证明仍为 `ENROLLED` 的新任务可在已确认范围内取消，`unknown` 或 `hy_invoked` 标记本身不是未调用证明。forget 保留 Hub 原文的显式读取，purge 仅清理本操作目标任务的终态正文。已有终态清理证书不能授权取消后来恢复出的非终态任务；旧任务不补签出生证明。

启动会先丢弃未提交到主日志的孤立计划，再完成待执行操作并重放已完成操作。仅恢复旧 Core 时仍使用原签名范围，不追加意图，也不清理后来无关任务。已完成 purge 的队列正文即使已变成严格清理标记，仍须重新压缩并核验，以覆盖旧页尚留正文的恢复点；历史操作较多时会重复全库压缩，当前没有恢复耗时上限承诺。

代码、恢复测试与安装证据见[本轮验证记录](reviews/2026-11-10-inflight-execution.md)。这些历史治理能力仍不覆盖完整生产力治理、任意混搭备份恢复、离线删除传播或全部 SDK 副作用。发行候选已另行提供限定的[受控备份恢复](backup-and-recovery.md)，两者按各自范围验收；当前发布进度见[发布计划](release-plan.md)。

## 高级诊断文件维护边界

诊断恢复的只读维护入口为 `diagnostic-preview --writers-stopped --operation-id UUID`：先停止该实例所有写者，使用原 data/config/governance 卷与原私有配置运行命令。它持有现有存储租约，在普通服务启动之前读取实际已提交的 purge 和精确文件候选；返回元数据，不输出日志正文、不签确认、不执行删除。失败保留现场。新增 execution schema2 目前仅供隔离组件验证，普通服务明确拒绝该格式，不能在常驻实例自行迁移；该诊断文件治理的完整确认/恢复入口尚未交付，见 [ADR-0043](adr/0043-diagnostic-physical-execution.md)。

已有完整绑定的隔离 schema2 实例可显式运行 `activate-file-coverage --writers-stopped`，将文件覆盖要求提高到 SDK 和 Core 的四个范围。命令沿用该实例的三个目录、私有配置及互斥锁，只增加覆盖要求，不完成迁移、删除或业务恢复。成功响应中的 `pending` 表示待处理操作数，`changed=false` 表示已经启用；它们都不是日志正文已清除的证明。旧 schema1、绑定缺口或无效 witness 保持原状并拒绝；若提高要求后的复核失败，保留现场并可重试同一命令。提高后不能直接使用不认识该能力的旧程序；不要手工删除能力行以回退。详见 [ADR-0047](adr/0047-core-file-coverage-and-physical-authority.md)。普通服务的 schema2 限制仍保持。
