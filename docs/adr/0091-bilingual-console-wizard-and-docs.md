# ADR-0091：控制台、安装向导与核心安装排障文档中英文支持

- 状态：已采纳（2026-12-26）
- 关联需求：FR-12、ENG-01
- 关联 Issue：#85

## 背景

根 `README.md` 与产品官网已提供英文入口，但服务端渲染的初始化／登录／连接页、安装向导 CLI、管理后台 React 控制台及核心部署／排障文档仍以中文为主。为让中英文用户获得一致的安装、管理与故障排查体验，同时不引入第三方重型依赖、不改动固定上游源码（`b7d9f0e`），需要统一的轻量国际化方案。

## 设计决策

### 1. 四层覆盖范围

1. **服务端认证与连接页**（`apps/hub/src/cloud_memory_hub/web_i18n.py`、`boundary.py`、`admin_setup_page.py`、`onboarding_api.py`）：覆盖 `/hub/login`、`/hub/setup`（含待初始化、已完成与脚本提示）、`/hub/connect`。
2. **安装向导 CLI**（`scripts/setup_wizard.py`）：内置 `zh-CN` / `en` 文案目录，支持 `--lang zh-CN|en` 与 `CMH_LANG`，默认保持 `zh-CN` 以保证现有调用与测试确定性。
3. **管理后台控制台 SPA**（`apps/console/src/i18n/`）：后续阶段（Phase 2）接入同一 `cmh_lang` 语言偏好与 `localStorage` 持久化，覆盖侧栏、总览、记忆库、原文、问记忆、设备与接入、设置与核心错误提示。
4. **核心双语文档**：新增 `AGENT_INSTALL.en.md`、`docs/en/nas-installation.md`、`docs/en/client-installation.md`、`docs/en/proxy-and-network.md`、`docs/en/troubleshooting.md`，与中文原文档双向互链并同步更新英文 `README.md`。ADR 与历史详尽验证记录继续以中文维护。

### 2. 语言解析与回退链

- **支持语言**：`zh-CN`（默认）与 `en`。`normalize_locale` 将 `en*` 归一为 `en`、`zh*` 归一为 `zh-CN`，忽略大小写并将 `_` 转为 `-`。
- **服务端解析顺序**：显式查询参数 `?lang=` → `cmh_lang` Cookie → `Accept-Language`（按 `q` 权重降序，忽略 `q=0`）→ 默认 `zh-CN`。
- **翻译回退链**：目标语言目录 → `zh-CN` 默认目录 → 原始键名；格式化参数缺失时安全降级，绝不因缺译抛出异常。
- **持久化边界**：仅当请求显式携带合法 `?lang=` 时，服务端认证页才写入 `cmh_lang` Cookie（`SameSite=Lax`、`Path=/`、非 `HttpOnly`、`max_age=365d`，随 `config.secure_cookie` 设置 `Secure`）。无 `?lang=` 的 `GET /hub/setup` 与全部无状态 `PUBLIC_CONNECT_PATHS`（含 `/hub/connect`）**绝不设置 `Set-Cookie`**。

### 3. 安全与 CSP 约束

- `/hub/login` 保持纯 HTML/CSS，**零 `<script>` 标签**；语言切换使用纯 `<a href="?lang=...">` 链接。
- `/hub/setup` 动态生成对应语言的表单与脚本并计算精确 `sha256` CSP 哈希；切换语言链接时若 URL fragment 中存在合法 `#proof=`，仅在浏览器内存中拼接保留，不写入本地存储。
- `/hub/connect` 在页面内同时提供中英消息字典，切换按钮纯内存即时生效，不读写 `localStorage`／`sessionStorage`、不发起 `fetch()`，动态重算 `<script>` 与 `<style>` 的 `sha256` CSP 哈希。
- 登录表单保持 `<form method="post" action="/hub/login">`，不回显提交的凭证。

### 4. 命令、参数与版本一致性

双语文档中的安装命令（Mac/Linux POSIX 与 Windows PowerShell）、CLI 参数（`--nas`、`--local`、`--workspace`、`--managed-workspace`、`--lang`、`reset-admin-password`、`setup-link`、`drill`、`--encrypt`）与当前正式发行版本（`v0.1.30`）保持逐字一致，并由 `tests/test_bilingual_docs.py` 自动核验命令 parity 与本地 `#anchor` 可达性。

## 兼容与上游影响

- 不修改固定上游 `b7d9f0e` 源码，不新增运行时 Python 或 npm 依赖。
- 未携带 `?lang=`、`cmh_lang` 或 `Accept-Language` 时保持默认 `zh-CN`，与既有行为和回归测试 100% 兼容。
- `public_connection_response`、`choose_location`、`choose_agent` 等函数新增可选关键字参数并默认 `"zh-CN"`。
