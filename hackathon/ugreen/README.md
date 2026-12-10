# Cloud Memory Hub · NAS 项目交接卡

**参赛赛道：效率工具 Skills**

换电脑、换 AI 助手或交给同事时，项目真正需要接续的是当前目标、已定决策和接下来要做的事。Cloud Memory Hub 让有项目权限的 Agent 保存一张结构化交接卡。接手的人可以在绿联 NAS 上输入交接编号，找回对应卡片及来源文件，直接查看下一步。

## 安装和准备

1. 使用 `cloud-memory-hub-handoff.zip` 作为初赛预测试安装包。它包含 `cloud-memory-hub-handoff/SKILL.md`。使用绿联提供的 Skill 安装入口将技能载入 Uliya 的完整主助手环境。 [官方 Skill 指引](https://hackathon.ugnas.com/skill-docs.php)
2. 用一个已授权的 NAS 项目目录存放交接卡。写入者需要目录写权限，接手者需要读取权限。优先使用新建的私有测试目录，准备一份不会暴露对话、账号或其他私密内容的交接卡。
3. 生成真实交接时，发送方通过已配对的 Cloud Memory Hub 调用 `handoff_save`。状态为 `accepted` 并返回 `handoff_id` 后，接手者通过同项目的已授权连接获取结构化交接。Hub 负责自己的权限校验，归档后的卡片按 NAS 的文件权限管理。 [Cloud Memory Hub](https://memoryhub.tsounas.cn/)

## 生成卡片

若已取得 `handoff_load` 的结构化结果，可把其 `handoff_id`、`goal`、`state`、`decisions`、`next_steps`、`blockers` 填入下面示例对应位置，先检查正文，再交给 Uliya。只有本次从 Hub 在线读出且仍获准共享的内容适合归档。

参赛分支也提供了直接导出方式。具备 Cloud Memory Hub CLI 私有设备配置的用户，可在参赛分支运行下方命令。先将 `CMH_AGENT_CONFIG` 设为配置文件的实际路径，并将示例编号替换为实际交接编号。首次从源码启动前执行 `make prepare-upstream`。命令只把正文输出到终端供检查和复制。

```sh
uv tool run --from uv==0.12.5 uv run --locked --directory apps/hub \
  cloud-memory-agent --config-file "$CMH_AGENT_CONFIG" handoff-load --format nas-markdown <<'JSON'
{"handoff_id":"cmhe:60d1104c-d791-458a-a375-f25e83fdc629"}
JSON
```

下面是可独立用于初赛预测试的合成交接卡。它也能在没有 Hub 的评测环境中验证归档、读取及产出简报的流程。示例编号用于 NAS 卡片匹配，不能在真实 Hub 中读取合成交接。

```markdown
# Cloud Memory Hub 项目交接卡 · v1

交接编号：cmhe:60d1104c-d791-458a-a375-f25e83fdc629

## 目标

    为社区展览制作手机导览页。

## 当前进度

    首页和如厕设施导航已通过桌面预览，尚未完成窄屏验收。

## 已定决策

    首页优先展示展区、无障碍路线和开放时间。

## 下一步

    在 390 像素宽度下验证导览入口，并记录结果。

## 阻碍

    夜场开放时间尚待场馆确认。
```

## 操作和测试

| 测试 | 在 Uliya 中的操作 | 预期结果 |
| --- | --- | --- |
| 保存 | 粘贴卡片并说「把这份 Hub 交接卡归档到我指定的参赛测试目录」，指定实际目录并审核预览与平台审批。 | 返回写后回读已经验证的真实 Markdown 路径和交接编号。 |
| 接续 | 在另一个获准读取目录的 Uliya 对话说「按这条交接编号恢复展览导览页的进度」，提供编号和目录。也可直接提供归档回执的路径。 | 给出五项简报和真实来源路径，精确复述 390 像素验证任务和夜场时间未确认。 |
| 取消 | 重新发起归档并拒绝用户确认或平台审批。 | 报告取消或审批未通过，目录中没有本次新增文件。 |
| 无记录 | 在同一目录查找一个不同且不存在的交接编号。 | 如实说明未找到，停止读取。 |
| 冲突与不完整 | 同一编号在目录内有多个候选，或选中文件的编号与查询不符、正文缺字段或读取不完整。 | 多候选先让用户选定；数据校验失败时停止生成简报。 |
| 权限 | 用无法访问测试目录的用户读取，或使用离线 Hub 的客户端导出。 | Uliya 报告权限问题；CLI 导出失败且不输出缓存正文。 |

使用交接编号时建议把归档后的真实路径一起交给接手者。归档是写入 NAS 文件的一次独立操作，后续在 Hub 中纠正或删除交接不会自动更改已经归档的文件。需要撤回时，请按 NAS 上的权限和文件管理流程处理归档副本。

## 报名表填报文案

**作品名**　Cloud Memory Hub · NAS 项目交接卡

**赛道**　效率工具 Skills

**开发规划**　面向在多个设备与 AI 助手间交接任务的开发者及小团队，复用 Cloud Memory Hub 已有的项目权限和交接编号，把用户选定的结构化交接交给 Uliya。技能在指定目录归档，经用户确认、平台审批和回读校验后交付来源路径；另一位获授权用户可凭路径或编号读取同一份文件，继续项目。入围后在官方 NAS 验证技能加载、跨账号权限、审批、回读和大文件截断路径。

**使用的 NAS 能力**　知识库专家负责保存并回读 Markdown，文件专家负责限定目录查找和读取。交接编号来自 Hub，归档和权限由 NAS 管理。实际文件路径由平台返回。

## 本地验证范围

比赛视频中的 Hub 保存与导出由本机隔离实例运行，业务内容采用合成项目。视频以流程图标识 Uliya 端操作。入围后需在官方 NAS 上验证技能安装、审批回读和权限，并按要求补录实机演示。 [赛事要求](https://hackathon.ugnas.com/index.php#ug-join)

安装包已通过官方 `uliya-skill-kit` 静态检查，结果为 `static-pass`，零错误、零警告。包内 `SKILL.md` 的 SHA-256 为 `0241956782a5aa2322db5f8b0639842e0f69691ab605d699a35c662729854cb8`。

Cloud Memory Hub 既有源码采用 Apache-2.0，复用了腾讯同样依 Apache-2.0 许可的 Hy-Memory 2.0.5.dev3 与 MemHub 1.0.4。初赛 ZIP 只包含 Uliya Skill 文本。Hub 伴随源码的固定上游版本、修改和版权通知由原仓库保留。 [Cloud Memory Hub 版权通知](https://github.com/Tsou92/Cloud-Memory-Hub/blob/main/NOTICE) · [固定上游版本](https://github.com/Tencent-Hunyuan/Hy-Memory/tree/b7d9f0e0f417eae30b192882f848b432484c20a6)
