# ADR-0080 从干净系统开始安装

关联 FR-01、FR-02、FR-03、FR-07、FR-12、ENG-01。

## 决定

首装入口从空白电脑开始。Apple Silicon Mac 的安装包内含私有 Python 运行时。用户打开安装器后选择本机 Docker 或 NAS 部署。安装器在下载镜像和领取邀请之前检查所选路径。本机部署检查本机 Docker 引擎和 Compose。NAS 部署通过 SSH 在 NAS 上检查现有安装脚本的前置条件。已有实例沿用 [发行升级流程](../development-runtime.md#已有实例升级保持配置和身份)，后续设备在 [Hub 后台配对](../client-installation.md)。

本机 Docker 区分 CLI 缺失、引擎不可用、容器类型不匹配和 Compose 缺失。安装向导指向 Docker 官方入口，等待 Docker 就绪后复测。用户负责系统组件安装和宿主要求的登录或授权。向导保存所选部署位置，以便后续重开。首台设备的邀请通过私有管道传递，领取进度沿用连接器的私有状态。

首次部署可同时接入选定项目的一个 Agent。本机 Docker 继续使用 `127.0.0.1`，只有经现有安装状态校验的健康容器可以通过私有管道生成首台配对。容器内的首台辅助程序只在明确的本机模式下接受规范的回环 Origin。NAS 仍应使用既有 HTTPS。两条路径复用当前配对和幂等重试逻辑。配置成功、等待宿主信任及普通对话实测分别报告。

首期放出本地构建的 Apple Silicon Mac 安装包。已有 CLI 与发行容器继续作为其下层制品。安装后的钩子使用用户目录里的固定私有运行时，安装包解压目录可以移动。

正式发行在 arm64 Mac 构建同一向导，将最终 ZIP 及其 SHA-256 文件随 GitHub Release 发布。发布器核对 ZIP 中的启动器、版本说明和随带源码，并把 ZIP 摘要写入 `release.json`。原 `SHA256SUMS` 的六个条目继续供 v0.1.18 的首装器和后台更新器使用。正式下载入口应指向已有附件的发行版。

后台「设备与接入」沿用项目和设备授权。项目摘要可附带 `conversation_received`，仅表示该来源已有可见会话回执。没有证据时等待验证，旧版响应可以省略该字段。用户在另一个 Agent 的已有对话中验证接续后，可在当前页面确认结果。此确认留在本次检查，不写入设备、项目或用户记忆。

## 上游复用与验证

固定上游 `b7d9f0e0f417eae30b192882f848b432484c20a6` 的 `memhub/apps/core/src/one_memory/onboarding.py` 管理导入状态，`memhub/packages/host-bridge/src/installer-cli.ts` 管理宿主配置。电脑角色选择、NAS SSH 预检与发行容器绑定由 Hub 的 [ADR-0070](0070-first-install.md) 脚本承担。沿用现有连接器、发行校验、Docker 所有权检查和 Pipe 配对，保留原有客户端／服务器契约。

- 在隔离的空 PATH 和 HOME 中启动解压后的安装包，确认不依赖系统 Python、curl、tar 或 Git，Docker 缺失时得到具体提示。
- 用合成 Docker 和 SSH 验证检查先于安装和配对、Docker 缺失和引擎未启动分开，以及 NAS 检查在创建部署状态之前完成。
- 在 Linux amd64 上验证 NAS 安装器接受经典 Docker 的配置摘要，以及经官方镜像归档和配置摘要核对的 containerd 平台清单摘要。测试覆盖已有同名镜像的复用和不同摘要的拒绝。
- 用实际 Hub 的本机和 HTTPS 配对契约检查回环授权及重试。正式制品验收还需干净目标系统、Docker 官方安装流程和真实 Agent 普通对话接续。
