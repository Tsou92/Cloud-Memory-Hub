export const errorsZh: Record<string, string> = {
  "errors.hub.administrator_required": "登录已失效，请重新登录管理网页。",
  "errors.hub.authentication_required": "登录已失效，请重新登录管理网页。",
  "errors.hub.console_scope_not_found": "这个项目已不存在，请刷新项目列表后重新选择。",
  "errors.hub.console_handoff_busy": "任务交接暂时无法读取，请稍后刷新。",
  "errors.hub.record_not_found": "这条内容已不可读取，请刷新当前项目。",
  "errors.hub.read_busy": "记忆服务正在处理其他请求，请稍后重试。",
  "errors.hub.read_unavailable": "记忆服务暂时不可用，请稍后重试。",
  "errors.hub.query_requires_refiltering": "问题中含有需要保护的内容，请移除凭证后重试。",
  "errors.hub.memory_answer_provider_unsupported": "当前模型尚不支持网页问答，请检查模型配置。",
  "errors.hub.memory_answer_model_unavailable": "无法连接问答模型，请检查模型设置后重试。",
  "errors.hub.memory_answer_model_failed": "问答模型未能完成请求，请检查模型设置或额度后重试。",
  "errors.hub.memory_answer_model_secret_unavailable":
    "无法读取当前模型的 API 密钥，请在「系统设置」重新保存模型配置后重试。",
  "errors.hub.memory_answer_invalid_model_output":
    "问答模型返回格式不符合要求，请检查模型配置或更换支持 JSON 输出的模型后重试。",
  "errors.hub.memory_answer_invalid_citation":
    "模型引用的记忆编号与当前项目不一致，未展示该回答，请重试。",
  "errors.hub.memory_answer_context_changed": "当前项目的记忆刚刚发生变化，请重新提问。",
  "errors.hub.memory_answer_generation_not_authorized":
    "模型配置或权限刚刚发生变化，请刷新后重试。",
  "errors.hub.memory_answer_failed":
    "问答未完成，请检查模型设置或稍后重试。已有记忆仍可在记忆库查看。",
  "errors.hub.memory_not_editable": "这条记录属于只读投影或原始记录，不支持直接编辑。",
  "errors.hub.invalid_request": "提交的内容不符合格式或长度要求，请检查后重试。",
  "errors.hub.read_failed": "读取未完成，请检查连接后重试。",
  "errors.hub.unauthorized": "当前请求未获授权，请重新登录后重试。",
  "errors.hub.invalid_response": "服务返回的数据与当前项目不一致，请刷新后重试。",
  "errors.hub.sources_limit": "当前项目来源数量超出控制台分页预算，请通过命令行检查。",
  "errors.hub.endpoint_unsupported": "当前服务尚不支持这个网页接口，请升级 Hub 后重试。",
  "errors.hub.request_failed": "读取未完成，请检查服务状态后重试。",
  "errors.ask.not_found": "网页问答尚未接通，请升级 Hub 后重试。",
  "errors.ask.request_failed": "问答请求未完成，请检查登录状态和模型设置后重试。",
  "errors.ask.too_large": "问答内容超过显示上限，请缩短问题后重试。",
  "errors.ask.invalid_response": "问答返回的数据无法确认，请重试。",
  "errors.ask.stream_ended": "问答连接提前结束，请重试。",
  "errors.credential.outcome_unknown":
    "无法确认是否修改成功。请先保存新凭证，再用新凭证重新登录；若不通过，再使用原凭证。",
  "errors.credential.current_credential_incorrect": "当前凭证不正确，请重新输入。",
  "errors.credential.authentication_required": "管理员登录已失效，请重新登录。",
  "errors.credential.invalid_new_credential": "请填写不同于当前凭证的新凭证。",
  "errors.credential.request_too_large": "输入内容过长，请缩短后重试。",
  "errors.credential.rate_limited": "尝试次数过多，请等待一分钟再试。",
  "errors.credential.service_unavailable": "暂时无法修改凭证，请稍后再试。",
  "errors.credential.fallback": "请求未通过，请重新登录后再试。",
  "errors.backup.unauthorized": "管理员登录已失效，请重新登录。",
  "errors.backup.backup_request_pending": "已有备份请求在等待处理，请刷新状态核对。",
  "errors.backup.invalid_request": "请核对周期和保留版本数量后重试。",
  "errors.backup.unsupported": "当前 Hub 尚不支持备份管理，请升级服务后重试。",
  "errors.backup.backup_storage_in_use": "备份目录正在使用，请稍后刷新版本列表。",
  "errors.backup.backup_catalog_limit": "备份清单超出网页读取上限，请通过 NAS 维护工具检查。",
  "errors.backup.backup_catalog_timeout":
    "读取备份清单超时，请稍后刷新；本次未更新版本列表。",
  "errors.backup.backup_catalog_invalid": "备份清单格式无法确认，列表未更新；请在 NAS 检查。",
  "errors.backup.invalid_version_id": "无效的备份版本编号",
  "errors.backup.fallback":
    "暂时无法确认服务状态。备份期间服务可能短暂停止，请稍后刷新；仍保留上次确认的信息。",
  "errors.backup_maint.backup_passphrase_required":
    "缺少加密口令文件或环境变量，请准备好 0600 口令文件后重试。",
  "errors.backup_maint.backup_passphrase_file_invalid":
    "口令文件权限、格式或长度不符合要求（须为 0600 私有普通文件）。",
  "errors.backup_maint.backup_archive_passphrase_invalid":
    "解密失败：口令不匹配或归档文件已损坏，请核对口令后重试。",
  "errors.backup_maint.backup_archive_encrypted_invalid":
    "归档文件格式或校验失败，请保留现场并重新从完整版本导出。",
  "errors.backup_maint.backup_archive_encryption_unsupported":
    "当前维护工具不支持该加密归档版本，请升级后再试。",
  "errors.backup_maint.backup_archive_too_large":
    "归档解压体积超过上限，请检查 --max-bytes 设置和剩余磁盘空间。",
  "errors.backup_maint.backup_restore_write_uncertain":
    "检测到未决写入状态，暂不允许恢复；请先排查队列与准入日志。",
  "errors.backup_maint.restore_incomplete":
    "检测到未完成的恢复现场，请保留恢复标记并按指南用保护版本恢复。",
  "errors.backup_maint.backup_drill_cleanup_failed":
    "演练临时副本清理失败，请手动检查并保护备份目录中的 .restore-drill-* 目录。",
  "errors.backup_maint.backup_drill_failed":
    "隔离恢复演练未通过，请勿继续正式回滚，先在维护终端核对报错。",
  "errors.backup_maint.backup_storage_in_use":
    "备份目录正在被其他备份或演练任务占用，请稍后重试。",
  "errors.backup_maint.backup_id_invalid":
    "所选备份版本编号格式无效，请刷新列表重新选择。",
  "errors.backup_maint.fallback":
    "操作未通过校验，请在 NAS 维护终端核对错误原因（勿将口令写入日志）。",
  "errors.conflict.administrator_required": "登录已失效，请重新登录管理网页。",
  "errors.conflict.authentication_required": "登录已失效，请重新登录管理网页。",
  "errors.conflict.conflict_state_changed":
    "冲突内容或裁决状态刚刚发生变化，已为您刷新最新依据，请核对后重试。",
  "errors.conflict.session_changed": "原始会话刚刚发生变化，请刷新后重试。",
  "errors.conflict.conflict_not_found": "该冲突已不在当前待审阅候选范围内，请刷新列表。",
  "errors.conflict.invalid_selected_candidate": "所选候选记录已不可用，请重新选择。",
  "errors.conflict.decision_resolution_requires_refiltering":
    "裁决结论或依据中包含疑似凭证内容，请移除敏感信息后重试。",
  "errors.conflict.invalid_request": "提交的裁决参数不符合格式要求，请检查后重试。",
  "errors.conflict.invalid_response": "服务返回的数据格式与预期不符，请刷新后重试。",
  "errors.conflict.endpoint_unsupported": "当前 Hub 版本尚不支持决定冲突裁决，请升级后重试。",
  "errors.conflict.unauthorized": "当前请求未获授权，请重新登录后重试。",
  "errors.conflict.request_failed": "操作未完成，请检查服务状态后重试。",
  "errors.conflict.data_mismatch": "服务返回的数据与当前项目不一致，请刷新后重试。",
  "errors.conflict.fallback": "无法读取或保存决定冲突，请检查连接后重试。",
  "errors.governance.governance_preview_changed":
    "影响范围已变化，本次尚未执行。请重新预览后再确认。",
  "errors.governance.governance_selection_not_found": "这条记忆已不可处理，请刷新当前项目。",
  "errors.governance.governance_scope_not_found": "当前项目已不存在，请重新选择项目。",
  "errors.governance.governance_reference_unresolved": "部分来源关系不完整，暂时无法确认影响范围。",
  "errors.governance.governance_forget_kind_unsupported":
    "影响范围包含暂不支持忘记的工作或编程记录。",
  "errors.governance.governance_derivation_unmodeled":
    "当前项目有尚未覆盖的派生记录，服务暂不能执行忘记。",
  "errors.governance.governance_preview_busy": "服务正在检查其他记录，请稍后重新预览。",
  "errors.governance.administrator_required": "管理员登录已失效，请重新登录后继续。",
  "errors.governance.authentication_required": "管理员登录已失效，请重新登录后继续。",
  "errors.governance.origin_required": "请从已配置的 Hub 管理地址打开页面后重试。",
  "errors.governance.fallback":
    "服务未确认操作结果。请保留此页面并核对原操作，不要重复创建请求。",
  "errors.invitation.administrator_required": "管理员登录已失效，请重新登录后查询原邀请。",
  "errors.invitation.authentication_required": "管理员登录已失效，请重新登录后查询原邀请。",
  "errors.invitation.invalid_request": "请检查项目和设备显示名后重试。",
  "errors.invitation.unknown_scope": "项目已不存在，请刷新并选择有效项目。",
  "errors.invitation.pairing_not_found":
    "服务器已找不到此邀请。可结束本次记录，再明确创建新邀请。",
  "errors.invitation.pairing_unavailable": "当前 Hub 尚未启用一次性接入，请升级服务后重试。",
  "errors.invitation.pairing_origin_invalid":
    "Hub 的公开访问地址配置有误，请修正服务地址后重试。",
  "errors.invitation.storage_unavailable":
    "浏览器无法保留邀请编号，请恢复站点会话存储后继续；不会自动新建邀请。",
  "errors.invitation.invalid_response":
    "邀请响应未能核对，请查询原邀请状态；不要重复生成链接。",
  "errors.invitation.request_failed": "请求结果尚未确认，请查询原邀请状态后再继续。",
  "errors.pairing.automatic_repository_already_assigned": "此仓库已归属另一个项目。",
  "errors.pairing.automatic_repository_limit": "已达到自动归属仓库数量上限。",
  "errors.pairing.automatic_project_required": "请使用有效的共享项目。",
  "errors.pairing.revision_conflict": "设备或来源已被其他操作修改，请刷新列表核对后再继续。",
  "errors.pairing.computer_assignment_changed": "这条授权的所属电脑已被修改，请刷新列表后重试。",
  "errors.pairing.computer_name_in_use":
    "这个电脑名称已存在，请从列表中选择，或为另一台电脑填写新名称。",
  "errors.pairing.computer_not_found": "找不到所选电脑，请刷新列表后重试。",
  "errors.pairing.device_revoked": "此设备已撤销，请选择其他设备或新增独立设备。",
  "errors.pairing.device_not_active": "此设备不可用，请刷新设备列表。",
  "errors.pairing.invalid_request": "填写的名称或配对信息不符合要求，请检查后重试。",
  "errors.pairing.administrator_required": "管理员登录已失效，请重新登录。",
  "errors.pairing.authentication_required": "管理员登录已失效，请重新登录。",
  "errors.pairing.invalid_device_credential": "设备凭据已失效或被轮换，需要明确重新签发。",
  "errors.pairing.source_not_allowed": "该设备目前没有此项目来源的访问权限，请核对授权。",
  "errors.pairing.secure_origin_required":
    "请使用 HTTPS 管理地址（或本机 localhost）生成可导入的配对文件。",
  "errors.pairing.unknown_scope": "当前项目已不存在，请刷新项目列表。",
  "errors.pairing.fallback":
    "请求结果尚未确认，请刷新列表核对当前阶段，不要重复创建对象。",
  "errors.pairing.connection_lost": "连接中断，结果尚未确认。请刷新列表核对当前阶段。",
  "errors.model.authentication_required": "登录已失效，请重新登录管理网页。",
  "errors.model.name_invalid": "请填写配置名称（1–128 个字符）。",
  "errors.model.model_invalid": "请填写模型名称（1–256 个字符）。",
  "errors.model.base_url_invalid": "请填写有效的服务接口地址（HTTPS 或本机地址）。",
  "errors.model.provider_kind_invalid": "不支持的模型接口协议类型。",
  "errors.model.active_model_profile":
    "当前已启用的模型不能直接删除，请先切换启用其他配置。",
  "errors.model.model_profile_not_found": "该模型配置已不存在，请刷新列表。",
  "errors.model.revision_conflict": "模型配置已被其他页面更新，请刷新后重试。",
  "errors.model.model_probe_in_flight": "正在执行连接测试，请等待当前测试完成。",
  "errors.model.model_probe_operation_pending":
    "上一次连接测试尚未收到结果，请再次点击「核对测试结果」查询原测试状态。",
  "errors.model.model_probe_other_profile_pending":
    "另一个模型配置有一项未决的连接测试，请先在该配置上核对测试结果。",
  "errors.model.model_probe_operation_stale":
    "模型配置已变更或上一次探测未能完成，状态已重置，请重新发起测试。",
  "errors.model.model_probe_capability_unavailable":
    "无法发起连接测试，请检查后台服务连接状态。",
  "errors.model.sedimentation_receipt_invalid":
    "自动整理状态未能确认，仍显示上次确认的状态；请重试。",
  "errors.model.fallback": "模型服务操作未完成，请检查连接或参数后重试。",
  "errors.usage.unauthorized": "管理员登录已失效，请重新登录。",
  "errors.usage.fallback": "当前无法读取用量统计，请检查服务连接后重试。",
};

export const errorsEn: Record<string, string> = {
  "errors.hub.administrator_required": "Your session expired. Please sign in again.",
  "errors.hub.authentication_required": "Your session expired. Please sign in again.",
  "errors.hub.console_scope_not_found":
    "This project no longer exists. Refresh the project list and select again.",
  "errors.hub.console_handoff_busy": "Task handoff is temporarily unavailable. Refresh shortly.",
  "errors.hub.record_not_found": "This record is no longer readable. Refresh the project.",
  "errors.hub.read_busy": "Memory service is handling other requests. Try again shortly.",
  "errors.hub.read_unavailable": "Memory service is temporarily unavailable. Try again shortly.",
  "errors.hub.query_requires_refiltering":
    "Your query contains sensitive content. Remove credentials and try again.",
  "errors.hub.memory_answer_provider_unsupported":
    "The active model does not support web Q&A. Check model settings.",
  "errors.hub.memory_answer_model_unavailable":
    "Unable to reach the Q&A model. Check model settings and retry.",
  "errors.hub.memory_answer_model_failed":
    "The Q&A model failed to complete the request. Check settings or quota and retry.",
  "errors.hub.memory_answer_model_secret_unavailable":
    "Unable to read the active model API key. Re-save the model profile in System Settings.",
  "errors.hub.memory_answer_invalid_model_output":
    "The Q&A model returned an unexpected format. Switch to a model that supports JSON output.",
  "errors.hub.memory_answer_invalid_citation":
    "Model citations did not match the current project, so the answer was withheld. Retry.",
  "errors.hub.memory_answer_context_changed":
    "Project memories changed while answering. Please ask again.",
  "errors.hub.memory_answer_generation_not_authorized":
    "Model configuration or permissions changed. Refresh and try again.",
  "errors.hub.memory_answer_failed":
    "Q&A could not finish. Check model settings or try again later. Existing memories remain readable.",
  "errors.hub.memory_not_editable":
    "This record is read-only or raw history and cannot be edited directly.",
  "errors.hub.invalid_request": "Input format or length is invalid. Check and try again.",
  "errors.hub.read_failed": "Read did not complete. Check your connection and retry.",
  "errors.hub.unauthorized": "This request is unauthorized. Sign in again and retry.",
  "errors.hub.invalid_response":
    "The server returned data inconsistent with this project. Refresh and retry.",
  "errors.hub.sources_limit":
    "Project sources exceed the console pagination budget. Inspect via CLI.",
  "errors.hub.endpoint_unsupported":
    "This Hub version does not support this web endpoint yet. Upgrade and retry.",
  "errors.hub.request_failed": "Read did not complete. Check service status and retry.",
  "errors.ask.not_found": "Web Q&A is not enabled on this Hub. Upgrade and retry.",
  "errors.ask.request_failed":
    "Q&A request failed. Check sign-in status and model settings, then retry.",
  "errors.ask.too_large": "Q&A stream exceeded display limit. Shorten the question and retry.",
  "errors.ask.invalid_response": "Unable to verify Q&A response data. Please retry.",
  "errors.ask.stream_ended": "Q&A connection closed early. Please retry.",
  "errors.credential.outcome_unknown":
    "Could not confirm whether the password changed. Save the new password, try signing in with it, and fall back to the old one if rejected.",
  "errors.credential.current_credential_incorrect": "Current password is incorrect.",
  "errors.credential.authentication_required": "Administrator session expired. Sign in again.",
  "errors.credential.invalid_new_credential":
    "Enter a new password different from the current password.",
  "errors.credential.request_too_large": "Input is too long. Shorten it and retry.",
  "errors.credential.rate_limited": "Too many attempts. Wait one minute and retry.",
  "errors.credential.service_unavailable": "Cannot change password right now. Try again later.",
  "errors.credential.fallback": "Request was rejected. Sign in again and retry.",
  "errors.backup.unauthorized": "Administrator session expired. Sign in again.",
  "errors.backup.backup_request_pending":
    "A backup request is already queued. Refresh status to check.",
  "errors.backup.invalid_request": "Check the interval and retention count and retry.",
  "errors.backup.unsupported": "Backup management is unavailable on this Hub. Upgrade first.",
  "errors.backup.backup_storage_in_use":
    "Backup storage is busy. Refresh the version list shortly.",
  "errors.backup.backup_catalog_limit":
    "Backup catalog exceeds the console limit. Inspect via NAS CLI tools.",
  "errors.backup.backup_catalog_timeout":
    "Reading the backup catalog timed out. Previous list preserved; refresh shortly.",
  "errors.backup.backup_catalog_invalid":
    "Backup catalog format could not be verified. Check the NAS directly.",
  "errors.backup.invalid_version_id": "Invalid backup version ID",
  "errors.backup.fallback":
    "Unable to confirm service status. Hub may pause briefly during backups; refresh shortly.",
  "errors.backup_maint.backup_passphrase_required":
    "Encryption passphrase file or environment variable is missing. Prepare a 0600 file and retry.",
  "errors.backup_maint.backup_passphrase_file_invalid":
    "Passphrase file permissions, format, or length are invalid (must be a private 0600 regular file).",
  "errors.backup_maint.backup_archive_passphrase_invalid":
    "Decryption failed: wrong passphrase or corrupted archive. Verify the passphrase and retry.",
  "errors.backup_maint.backup_archive_encrypted_invalid":
    "Archive format or checksum verification failed. Preserve the files and re-export from a complete backup.",
  "errors.backup_maint.backup_archive_encryption_unsupported":
    "This maintenance tool does not support the archive encryption version. Upgrade first.",
  "errors.backup_maint.backup_archive_too_large":
    "Extracted archive size exceeds limit. Check --max-bytes and free disk space.",
  "errors.backup_maint.backup_restore_write_uncertain":
    "Uncertain write state detected. Restore is blocked until queues and admission logs are checked.",
  "errors.backup_maint.restore_incomplete":
    "Incomplete restore marker detected. Keep the marker and recover using the protective backup.",
  "errors.backup_maint.backup_drill_cleanup_failed":
    "Drill staging cleanup failed. Inspect and protect .restore-drill-* directories manually.",
  "errors.backup_maint.backup_drill_failed":
    "Isolated restore drill failed. Do not roll back yet; inspect the maintenance terminal output.",
  "errors.backup_maint.backup_storage_in_use":
    "Backup storage is in use by another backup or drill task. Try again shortly.",
  "errors.backup_maint.backup_id_invalid":
    "Selected backup ID format is invalid. Refresh the list and select again.",
  "errors.backup_maint.fallback":
    "Operation failed validation. Check the error on the NAS terminal (never log passphrases).",
  "errors.conflict.administrator_required": "Your session expired. Please sign in again.",
  "errors.conflict.authentication_required": "Your session expired. Please sign in again.",
  "errors.conflict.conflict_state_changed":
    "Conflict evidence or resolution state changed. Latest evidence refreshed; review and retry.",
  "errors.conflict.session_changed": "The underlying session changed. Refresh and retry.",
  "errors.conflict.conflict_not_found":
    "This conflict is no longer in the active review window. Refresh the list.",
  "errors.conflict.invalid_selected_candidate":
    "The selected candidate is no longer available. Choose again.",
  "errors.conflict.decision_resolution_requires_refiltering":
    "Resolution text appears to contain credentials. Remove sensitive data and retry.",
  "errors.conflict.invalid_request": "Invalid resolution parameters. Check and retry.",
  "errors.conflict.invalid_response": "Unexpected response format. Refresh and retry.",
  "errors.conflict.endpoint_unsupported":
    "This Hub version does not support decision conflict resolution yet. Upgrade and retry.",
  "errors.conflict.unauthorized": "This request is unauthorized. Sign in again and retry.",
  "errors.conflict.request_failed": "Operation did not complete. Check service status and retry.",
  "errors.conflict.data_mismatch":
    "The server returned data inconsistent with this project. Refresh and retry.",
  "errors.conflict.fallback": "Unable to load or save decision conflicts. Check connection and retry.",
  "errors.governance.governance_preview_changed":
    "Impact scope changed before execution. Re-preview before confirming.",
  "errors.governance.governance_selection_not_found":
    "This memory can no longer be processed. Refresh the project.",
  "errors.governance.governance_scope_not_found":
    "This project no longer exists. Select another project.",
  "errors.governance.governance_reference_unresolved":
    "Some provenance links are incomplete, so the impact scope cannot be confirmed.",
  "errors.governance.governance_forget_kind_unsupported":
    "Impact scope includes work or coding records not yet supported for forgetting.",
  "errors.governance.governance_derivation_unmodeled":
    "This project has unmodeled derived records; forgetting is currently blocked.",
  "errors.governance.governance_preview_busy":
    "Another governance check is running. Re-preview shortly.",
  "errors.governance.administrator_required": "Administrator session expired. Sign in again.",
  "errors.governance.authentication_required": "Administrator session expired. Sign in again.",
  "errors.governance.origin_required": "Open this console from the configured Hub origin and retry.",
  "errors.governance.fallback":
    "Operation outcome was not confirmed. Keep this page open and check status before retrying.",
  "errors.invitation.administrator_required":
    "Administrator session expired. Sign in again to check this invitation.",
  "errors.invitation.authentication_required":
    "Administrator session expired. Sign in again to check this invitation.",
  "errors.invitation.invalid_request": "Check project and device display name and retry.",
  "errors.invitation.unknown_scope": "Project no longer exists. Refresh and choose a valid project.",
  "errors.invitation.pairing_not_found":
    "Invitation not found on the server. Clear this record and create a new invitation explicitly.",
  "errors.invitation.pairing_unavailable":
    "One-link pairing is not enabled on this Hub. Upgrade the server and retry.",
  "errors.invitation.pairing_origin_invalid":
    "Hub public origin configuration is invalid. Fix the address and retry.",
  "errors.invitation.storage_unavailable":
    "Browser cannot store the invitation ID. Restore session storage before continuing.",
  "errors.invitation.invalid_response":
    "Could not verify the invitation response. Check status instead of creating duplicates.",
  "errors.invitation.request_failed":
    "Request outcome unconfirmed. Check the existing invitation status first.",
  "errors.pairing.automatic_repository_already_assigned":
    "This repository is already assigned to another project.",
  "errors.pairing.automatic_repository_limit": "Automatic repository binding limit reached.",
  "errors.pairing.automatic_project_required": "Select a valid shared project.",
  "errors.pairing.revision_conflict":
    "Device or source was modified elsewhere. Refresh the list and retry.",
  "errors.pairing.computer_assignment_changed":
    "Computer assignment changed for this grant. Refresh and retry.",
  "errors.pairing.computer_name_in_use":
    "That computer name already exists. Select it from the list or choose another name.",
  "errors.pairing.computer_not_found": "Selected computer not found. Refresh and retry.",
  "errors.pairing.device_revoked": "This device is revoked. Pick or create another device.",
  "errors.pairing.device_not_active": "This device is inactive. Refresh the device list.",
  "errors.pairing.invalid_request": "Invalid display name or pairing details. Check and retry.",
  "errors.pairing.administrator_required": "Administrator session expired. Sign in again.",
  "errors.pairing.authentication_required": "Administrator session expired. Sign in again.",
  "errors.pairing.invalid_device_credential":
    "Device credential is expired or rotated. Re-issue explicitly.",
  "errors.pairing.source_not_allowed":
    "This device lacks access to this project source. Verify its grants.",
  "errors.pairing.secure_origin_required":
    "Use an HTTPS origin (or localhost) to generate importable pairing files.",
  "errors.pairing.unknown_scope": "Project no longer exists. Refresh the project list.",
  "errors.pairing.fallback":
    "Outcome unconfirmed. Refresh to inspect the current stage before creating duplicates.",
  "errors.pairing.connection_lost":
    "Connection lost; outcome unconfirmed. Refresh to inspect the current stage.",
  "errors.model.authentication_required": "Your session expired. Please sign in again.",
  "errors.model.name_invalid": "Enter a profile name (1–128 characters).",
  "errors.model.model_invalid": "Enter a model ID (1–256 characters).",
  "errors.model.base_url_invalid": "Enter a valid endpoint URL (HTTPS or loopback).",
  "errors.model.provider_kind_invalid": "Unsupported model protocol.",
  "errors.model.active_model_profile":
    "Cannot delete the active profile. Activate another profile first.",
  "errors.model.model_profile_not_found": "Model profile no longer exists. Refresh the list.",
  "errors.model.revision_conflict": "Model profile changed elsewhere. Refresh and retry.",
  "errors.model.model_probe_in_flight": "A connection test is already running. Please wait.",
  "errors.model.model_probe_operation_pending":
    "The previous test result is pending. Click “Check test result” again.",
  "errors.model.model_probe_other_profile_pending":
    "Another profile has a pending test. Resolve it on that profile first.",
  "errors.model.model_probe_operation_stale":
    "Profile changed or the previous probe ended. State reset; run the test again.",
  "errors.model.model_probe_capability_unavailable":
    "Unable to start connection test. Check backend connectivity.",
  "errors.model.sedimentation_receipt_invalid":
    "Could not verify auto-extraction status; showing the last confirmed state.",
  "errors.model.fallback": "Model operation failed. Check connection or fields and retry.",
  "errors.usage.unauthorized": "Administrator session expired. Sign in again.",
  "errors.usage.fallback": "Unable to load usage statistics. Check connectivity and retry.",
};
