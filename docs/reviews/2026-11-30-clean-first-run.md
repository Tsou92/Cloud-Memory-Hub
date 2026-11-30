# 干净系统首装预览验证

关联 [ADR-0080](../adr/0080-clean-first-run.md)、FR-01、FR-02、FR-03、FR-07、FR-12、ENG-01。Apple Silicon Mac 预览包由 `make build-setup-package` 生成，使用 Python 3.12.13 和 Hub v0.1.17 发行制品。

## 实际验证

| 验证 | 结果 |
| --- | --- |
| `make check` | 193 项通过。23 项因本机 Windows／PowerShell 条件或专用 CI 门禁跳过。格式、仓库路径和凭证扫描通过。 |
| Hub 集成回归 | `test_install_first_device.py`、`test_pairing_api.py`、`test_onboarding_api.py`、`test_onboarding_client_live.py` 共 8 项通过。隔离的真实 HTTP 实例覆盖 HTTPS 与回环首台配对、领取和重试。 |
| 解包启动 | 在本机 arm64 Mac 校验 ZIP 的 SHA-256 后解包，用空 PATH 和隔离 HOME 执行 `.command`。帮助与预检均能执行，内置 Python 移动后能创建并启动独立虚拟环境。 |
| Docker 预检 | 本机真实 Docker 引擎停机时报告引擎尚不可用。CLI 缺失和引擎已就绪另用合成环境验证。就绪预检没有创建 Hub 状态。 |
| NAS 预检 | 合成 Linux amd64 NAS 命令夹具通过。检查返回计划使用的 HTTPS 入口，退出前没有创建部署目录。 |
| 连接已有 Hub | 在空 PATH 和隔离 HOME，通过解包后的交互向导连接隔离的真实 Hub，完成通用 MCP 验证。移动解包目录后重跑同一邀请，仍只有一个设备。私有运行时可继续启动，链接和凭证没有回显。 |
| 正式发行附件 | 用解包后的 Python 在空 PATH 中下载并校验 v0.1.17 的四项服务安装附件，镜像标注 Linux amd64。直接发行附件下载成功。GitHub 公共 API 在本机复测时返回 403，响应显示匿名限额已用完。 |

## 实测边界

空 PATH 和隔离 HOME 模拟缺少用户工具。全新 macOS 安装 Docker Desktop、真实 NAS 首装、Windows／Linux 独立安装包及真实 Agent 普通对话下一轮接续仍需单独实测。本次验证使用合成项目、邀请和设备。交付为本地预览包。
