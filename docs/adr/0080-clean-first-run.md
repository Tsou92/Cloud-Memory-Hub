# ADR-0080 从干净系统开始安装

关联 FR-01、FR-02、FR-03、FR-07、FR-12、ENG-01。

## 决定

首装入口从空白电脑开始。Apple Silicon Mac 的安装包内含私有 Python 运行时。用户打开安装器后，先选连接已有 Hub、在本机新建 Hub 或在 NAS 新建 Hub。安装器在下载镜像和领取邀请之前检查所选路径。连接已有 Hub 只检查 Hub 连通性和本机宿主。本机部署检查本机 Docker 引擎和 Compose。NAS 部署通过 SSH 在 NAS 上检查现有安装脚本的前置条件。

本机 Docker 区分 CLI 缺失、引擎不可用、容器类型不匹配和 Compose 缺失。安装向导指向 Docker 官方入口，等待 Docker 就绪后复测。用户负责系统组件安装和宿主要求的登录或授权。向导保存所选部署位置，以便后续重开。一次性配对链接由用户在本机输入，领取进度沿用连接器的私有状态。

首次部署可同时接入选定项目的一个 Agent。本机 Docker 继续使用 `127.0.0.1`，只有经现有安装状态校验的健康容器可以通过私有管道生成首台配对。容器内的首台辅助程序只在明确的本机模式下接受规范的回环 Origin。NAS 仍应使用既有 HTTPS。两条路径复用当前配对和幂等重试逻辑。配置成功、等待宿主信任及普通对话实测分别报告。

首期放出本地构建的 Apple Silicon Mac 安装包。已有 CLI 与发行容器继续作为其下层制品。安装后的钩子使用用户目录里的固定私有运行时，安装包解压目录可以移动。

## 上游复用与验证

固定上游 `b7d9f0e0f417eae30b192882f848b432484c20a6` 的 `memhub/apps/core/src/one_memory/onboarding.py` 管理导入状态，`memhub/packages/host-bridge/src/installer-cli.ts` 管理宿主配置。电脑角色选择、NAS SSH 预检与发行容器绑定由 Hub 的 [ADR-0070](0070-first-install.md) 脚本承担。沿用现有连接器、发行校验、Docker 所有权检查和 Pipe 配对，保留原有客户端／服务器契约。

- 在隔离的空 PATH 和 HOME 中启动解压后的安装包，确认不依赖系统 Python、curl、tar 或 Git，Docker 缺失时得到具体提示。
- 用合成 Docker 和 SSH 验证检查先于安装和配对、Docker 缺失和引擎未启动分开、NAS 检查不创建部署状态，以及已有 Hub 路径不探测本机 Docker。
- 用实际 Hub 的本机和 HTTPS 配对契约检查回环授权及重试。正式制品验收还需干净目标系统、Docker 官方安装流程和真实 Agent 普通对话接续。
