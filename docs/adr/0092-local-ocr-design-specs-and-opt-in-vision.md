# ADR-0092 本地 OCR、设计稿解析、附件隐私过滤与逐文件授权视觉提炼

状态：已接受（开发分支）。日期：2026-12-26。关联 [#86](https://github.com/Tsou92/Cloud-Memory-Hub/issues/86)、FR-07、FR-10、FR-11、FR-15；扩展 [ADR-0075](0075-multimodal-attachments.md) 与 [ADR-0086](0086-isolate-unsupported-media.md)。

## 背景与复用结论

固定上游 `b7d9f0e` 与既有 Hub 实现仅包含 Phase 1 本地文档文本抽取（PDF 文本层与 `text/plain`／`text/markdown`，见 `media_text.py`），未提供图片／扫描件 OCR、设计稿文本解析、附件级 PII（邮箱、电话、身份证、银行卡、SSN）脱敏，也未提供逐文件外部视觉模型授权账本。本阶段继续**零上游补丁、零新增第三方 Python 依赖**（不修改 `apps/hub/pyproject.toml` 与 `apps/hub/uv.lock`），全部在 Hub 客户端层复用既有 `CredentialFilter`、`TrackedSQLiteConnection`、私有文件检查与 `LocalOutbox` 边界完成。

## 架构边界

- **原件不出端**：所有原始图片、扫描件 PDF、设计稿文件字节均保留在来源设备，不进入 `LocalOutbox`、Hub `cmh_event_receipts`、Hub 备份或离线缓存。Hub 仅接收脱敏后的派生文本与固定归属头：
  `[附件 <basename> | <mime> | <pages> 页 | <bytes> bytes | sha256:<16> | <extractor>]`
- **默认关闭**：`media_text_extraction`、`media_ocr_extraction`、`media_design_extraction` 均为独立严格布尔开关，默认 `False`，且不计入 `SourceConfiguration.binding_digest()`。外部视觉提炼无全局开关，必须逐文件在本地账本显式授权。
- **治理语义不变**：「忘记」只停止派生文本与记忆的自动调用，不删除本地原件；「彻底删除」仅清除 Hub 归档中的派生文本与关联记忆，不改动原件；重新导入或恢复旧备份均不能让已忘记或已彻底删除的附件派生内容复活。

## 四项能力决定

### 1. 附件 PII 与凭证过滤（强制执行）

新增 `media_privacy.py`（策略版本 `cmh-attachment-privacy-v1`），对附件文本、OCR 输出、设计稿文本及外部视觉响应强制执行本地确定性过滤：

1. 拒绝非法控制字符（允许 `\n\r\t`）与内联 `data:...;base64,`。
2. 先脱敏多行 PEM 私钥块为 `<redacted-secret>`，再调用现有 `CredentialFilter.protect_text_fragment(...)` 处理 API 密钥、密码、令牌与已知凭证。
3. 再执行确定性 PII 脱敏：邮箱 `<redacted-pii:email>`、通过 ISO 7064 Mod 11-2 校验位的 18 位中国居民身份证号 `<redacted-pii:id-card>`、通过 Luhn 校验的 13–19 位银行卡号 `<redacted-pii:bank-card>`、SSN `<redacted-pii:ssn>`、中国大陆手机号与国际号码 `<redacted-pii:phone>`。
4. 采用校验位与边界约束降低误伤时间戳、订单号、版本号、sha256 前缀与回环 IP 的概率；文件名同步经 `scrub_filename(...)` 清洗路径与敏感片段。

### 2. 本地设计稿解析（`media_design_extraction: bool = False`）

新增 `media_ocr.py` 中的 `extract_design_spec(...)`：

- **SVG**（`.svg` / `image/svg+xml`）：先拒绝含 `<!DOCTYPE` 或 `<!ENTITY` 的输入防 XXE（`media_source_invalid`），使用 `xml.etree.ElementTree` 限量遍历提取 `<title>`、`<desc>`、`<text>`、`<tspan>` 与 `aria-label`，跳过 `<path>` 坐标与内联 `data:` base64。
- **设计稿 JSON**（`.excalidraw`、`.fig.json`、`.design.json`、`.tokens.json` 或对应 MIME）：体积上限 10 MiB，使用严格去重 `parse_json` 限量提取画板／帧名、文本节点、评论及 W3C Design Tokens 的 `$value`／`$description`，剥离 `data:` 内联媒体。
- **Sketch 归档**（`.sketch` ZIP）：限制条目数 ≤200、总解压大小 ≤20 MiB，拒绝加密条目（`flag_bits & 0x1`）、绝对路径、`..` 与符号链接，仅解析 `meta.json` 与 `pages/*.json` 的名称和文本层。
- **明确排除**：专有二进制 `.fig`、`.psd`、`.ai`、`.xd` 直接返回 `media_type_unsupported`；空提取返回 `media_design_no_text`；输出超 `MAX_EXTRACTED_CHARS`（64 KiB）返回 `media_text_too_large`。

### 3. 本地图片与扫描件 OCR（`media_ocr_extraction: bool = False`）

新增 `media_ocr.py` 中的图像校验与离线 OCR 引擎抽象：

- 支持经魔数校验的 `image/png`、`image/jpeg`、`image/webp`、`image/tiff`（体积 ≤20 MiB，纯标准库解析尺寸并限制 ≤40 MP 防解压炸弹）与无文本层的扫描件 PDF（先拒绝加密 PDF，页数 ≤10）。
- 离线引擎按序探测：macOS 原生 `/usr/bin/swift` + `Vision`（`VNRecognizeTextRequest`，`accurate`，`zh-Hans`/`en-US`）→ 本地 `tesseract` CLI → 可注入 `LocalOcrBackend`（供跨平台确定性测试及后续离线 ONNX 引擎接入）。
- PDF 光栅化在 macOS 优先使用 `/usr/bin/swift` + `PDFKit`/`ImageIO`（离线无额外依赖），其他平台或回退使用 `pdftoppm -png -r 150`。
- 缺乏离线引擎或光栅化工具时 fail-closed 返回 `media_ocr_unavailable` 或 `media_pdf_ocr_unavailable`，**绝不静默跳过或偷偷外发云端**。所有临时文件位于 `0700` 目录、`0600` 权限，`finally` 块彻底删除。

### 4. 逐文件明确授权的可选外部视觉提炼（默认关闭）

新增 `media_vision.py` 与 `connector.py` 的 `vision-grant` / `vision-revoke` / `vision-list` 显式本地命令：

- 在客户端 `state_dir` 维护独立 `0600` 私有 SQLite 账本 `vision-grants.sqlite3`（复用 `TrackedSQLiteConnection`、`O_NOFOLLOW`、`nlink==1`、属主与 Windows ACL 检查，`schema_version=1`）。
- 每条授权严格绑定 `(grant_id, scope_id, source_id, file_sha256, media_type, byte_size, provider_origin, model, status, single_use, granted_at, expires_at, revoked_at, last_used_at)`；**绝不保存原始文件字节、文件路径或提取正文**。
- 支持 OpenAI 兼容与 Anthropic Messages 视觉请求，强制 HTTPS（仅 `localhost` 与回环地址允许 HTTP），禁止 URL 内嵌凭证与重定向（`follow_redirects=False`），响应限制 ≤128 KiB。
- 文件校验失败、无授权、已撤销、已消费、已过期或任意绑定字段不匹配时，必须在**发起任何网络请求前** fail-closed（精确返回固定错误码）。模型返回正文必须再次经 `AttachmentPrivacyFilter` 与字符上限检查后才允许拼装 `vision/{provider}:{model}` 归属头。

## 跳错策略与兼容性

- `UNSUPPORTED_MEDIA` 仅新增永久性或未授权拒绝码（`media_ocr_no_text`、`media_design_no_text`、`media_vision_consent_required`、`media_vision_revoked`、`media_vision_expired`、`media_vision_grant_mismatch`、`media_vision_grant_consumed`），沿用 [ADR-0086](0086-isolate-unsupported-media.md) 按记录跳过不阻塞后续文本。
- 运行故障码（`media_ocr_unavailable`、`media_pdf_ocr_unavailable`、`media_ocr_failed`、`media_vision_request_failed`、`media_vision_timeout`、`media_vision_response_invalid`、`media_vision_empty`、`media_source_invalid`）继续停在失败游标，避免静默漏采。
- 旧 `source.json` 与 `outbox.sqlite3`（v2）无需迁移；未显式开启新开关或未写入 `vision-grants.sqlite3` 时与既有 Phase 1 行为一致（仅强化附件文本级 PII 过滤）。

## 验证与已知限制

- 合成附件端到端生命周期（导入、提炼、检索、追溯、忘记、彻底删除、防重放与旧备份恢复防复活）、PII／凭证脱敏、设计稿解析、可注入 OCR、macOS 真实离线 Apple Vision OCR（PNG 与纯图像扫描 PDF）以及双协议外部视觉授权／拒绝／撤销／失败路径均由本地自动化测试验证，见 [验证计划](../verification.md)。
- 已知未覆盖项：未调用真实付费云端视觉 API、未在 Linux／Windows 实体机验证 `tesseract` OCR CLI、未验证桌面 GUI 真实拖拽附件流程。
