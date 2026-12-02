# 干净系统首装预览验证

关联 [ADR-0080](../adr/0080-clean-first-run.md)、FR-01、FR-02、FR-03、FR-07、FR-12、ENG-01。Apple Silicon Mac 预览包由 `make build-setup-package` 生成，使用 Python 3.12.13 和 Hub v0.1.17 发行制品。

## 初版实际验证

| 验证 | 结果 |
| --- | --- |
| `make check` | 193 项通过。23 项因本机 Windows／PowerShell 条件或专用 CI 门禁跳过。格式、仓库路径和凭证扫描通过。 |
| Hub 集成回归 | `test_install_first_device.py`、`test_pairing_api.py`、`test_onboarding_api.py`、`test_onboarding_client_live.py` 共 8 项通过。隔离的真实 HTTP 实例覆盖 HTTPS 与回环首台配对、领取和重试。 |
| 解包启动 | 在本机 arm64 Mac 校验 ZIP 的 SHA-256 后解包，用空 PATH 和隔离 HOME 执行 `.command`。帮助与预检均能执行，内置 Python 移动后能创建并启动独立虚拟环境。 |
| Docker 预检 | 本机真实 Docker 引擎停机时报告引擎尚不可用。CLI 缺失和引擎已就绪另用合成环境验证。就绪预检没有创建 Hub 状态。 |
| NAS 预检 | 合成 Linux amd64 NAS 命令夹具通过。检查返回计划使用的 HTTPS 入口，退出前没有创建部署目录。 |
| 设备接入试验 | 初版曾在向导内试验用一次性邀请连接隔离 Hub。已通过通用 MCP 验证与同一邀请重试。首装修订后，此类操作从 Hub 后台发起。 |
| 正式发行附件 | 用解包后的 Python 在空 PATH 中下载并校验 v0.1.17 的四项服务安装附件，镜像标注 Linux amd64。直接发行附件下载成功。GitHub 公共 API 在本机复测时返回 403，响应显示匿名限额已用完。 |

## 首装菜单修订复测

重新构建并校验 ZIP 后，在空 PATH 和隔离 HOME 中打开了解包后的 `.command`。菜单只提供本机 Docker 部署和 NAS 部署。两个入口均在合成 Docker／SSH 环境中完成预检，退出前未创建 Hub。`make check` 共 194 项通过、23 项按平台或专用 CI 条件跳过。

## 实测边界

空 PATH 和隔离 HOME 模拟缺少用户工具。全新 macOS 安装 Docker Desktop、真实 NAS 首装、Windows／Linux 独立安装包及真实 Agent 普通对话下一轮接续仍需单独实测。本次验证使用合成项目、邀请和设备。交付为本地预览包。

## 2026-12-02 发行制品和首次接续复测

- Apple Silicon Mac 端构建了约 24 MiB 的本地 ZIP。校验文件、随带源码、启动器权限及空 PATH 和隔离 HOME 下的启动均通过。解包后的安装器使用官方 v0.1.18 制品在独立 Docker Compose 项目完成本机安装和重复运行，两次 `/healthz` 均通过，测试容器和卷已移除。
- 发行清单回归覆盖 ZIP 摘要、同名校验文件、错误版本和缺失执行权限。v0.1.18 的安装和更新校验器用原六条 `SHA256SUMS` 成功读入扩展后的发行清单。发行工作流通过静态校验。
- Hub 定向 114 项通过，覆盖路径绑定、会话回执归属与不可见记录过滤。后台生产前端构建和 17 项测试通过。Chrome 登录实际隔离 Hub 后检查了回执显示和用户确认，390px 视口无横向溢出。
- 同一台 Mac 上使用真实 Claude Code CLI 与 Codex 交互式终端，完成隔离配置安装和钩子信任。Codex 通过 `/tmp` 路径打开项目，修复前钩子拒绝该路径别名。修复后，Codex 成功上传会话；Claude Code 的普通对话经 Hub 接纳后，已经打开的 Codex 会话下一轮收到了对端的新信息。两端模型响应均使用本地替身。另有两个真实 Claude Code 会话的三轮接续复测通过。
- 镜像构建、容器重启和本机 Compose 升级及失败回退均通过。目标 NAS 的 SSH 认证未通过，真实 NAS 和公开新发行附件间的升级校验待验收。
- `make check` 197 项通过、23 项因 PowerShell、真实 Windows 环境或专用制品下载工作流条件跳过。全新 macOS 安装 Docker Desktop 的系统授权过程仍需独立设备实测。
