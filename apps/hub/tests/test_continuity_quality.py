"""FR-01/03/05/09/10: 20 synthetic topics × 12 observable retrieval outcomes.

Use real admitted events, the same scoped archive and the installed embedder.
These cases measure inputs to the model, never the quality of a generated answer.
"""

import asyncio
from uuid import uuid4

import pytest
from cloud_memory_hub.privacy import CredentialFilter
from test_session_history import briefs, markdown
from test_session_history import session_archive as session_archive

# Topic, short query, concrete decision, unrelated query. No shared topic IDs in prompts.
SCENARIOS = (
    ("定时备份", "备份", "每天凌晨三点", "烘焙面包"),
    ("首页按钮配色", "按钮", "使用蓝绿色", "地铁换乘"),
    ("订单退款", "退款", "原路退回", "书法临摹"),
    ("日志清理", "清理日志", "保留七天", "古典吉他"),
    ("搜索排序", "搜索", "优先匹配标题", "户外露营"),
    ("键盘快捷键", "快捷键", "双击空格", "植物浇水"),
    ("视频导出", "导出视频", "保持原始帧率", "冰球规则"),
    ("手机登录", "登录", "采用短信验证", "海洋潮汐"),
    ("离线地图", "离线地图", "仅下载城区", "葫芦丝指法"),
    ("邮件通知", "邮件", "每周合并一次", "月球引力"),
    ("库存盘点", "盘点", "按门店分组", "沙漠气候"),
    ("发票抬头", "发票", "仅允许企业名称", "羽毛球拍"),
    ("字体排版", "字体", "采用等宽字形", "海豚习性"),
    ("图片裁剪", "裁剪", "保留原比例", "土壤酸度"),
    ("音频降噪", "降噪", "保留环境声", "火山岩石"),
    ("合同审批", "审批", "主管双签", "滑雪技巧"),
    ("报表分页", "分页", "每页五十行", "玫瑰花期"),
    ("仓库权限", "权限", "默认只读", "马拉松训练"),
    ("CodeReviewBot", "CodeReviewBot", "仅评论新增代码", "纸飞机折法"),
    ("ArchiveWorker", "ArchiveWorker", "采用增量归档", "松鼠冬眠"),
)
pytestmark = pytest.mark.parametrize("sample", SCENARIOS, ids=[s[0] for s in SCENARIOS])


def recall(history, scope, query, *, exclude=None):
    return asyncio.run(briefs(history, scope, query=query, exclude=exclude))


def test_continue_selects_latest_peer(archive, sample):
    history, (scope, _), current, source = archive
    append = source(scope)
    append(("user", "继续之前的工作"), conversation_id=str(uuid4()))
    latest = append(("user", sample[0]), conversation_id=str(uuid4()))
    append(("user", "继续"))
    assert [r["session_ref"] for r in recall(history, scope, "继续", exclude=current)] == [latest]


def test_topic_beats_newer_distractor(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    target = append(("user", sample[0]), ("assistant", sample[2]))
    append(("user", "继续做天气预报"), conversation_id=str(uuid4()))
    results = recall(history, scope, "继续" + sample[1])
    assert results and results[0]["session_ref"] == target


def test_decision_and_original(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    decision = CredentialFilter().protect(f"决定：{sample[0]}={sample[2]}").value
    append(("user", decision))
    anchor = append(("assistant", "已记录"))
    results = recall(history, scope, sample[1])
    assert results and results[0]["session_ref"] == anchor
    assert sample[2] in results[0]["summary"]
    assert sample[2] in asyncio.run(markdown(history, scope, anchor))["markdown"]


def test_revision_correction_wins(archive, sample):
    history, (scope, _), _, source = archive
    append, key = source(scope), str(uuid4())
    append(("user", sample[0] + "沿用旧方案"), record_id=key)
    latest = append(("user", sample[0] + sample[2]), record_id=key, revision=2)
    results = recall(history, scope, sample[1])
    assert [r["session_ref"] for r in results] == [latest]
    assert sample[2] in results[0]["summary"] and "旧方案" not in str(results)


def test_unrelated_query_is_empty(archive, sample):
    history, (scope, _), _, source = archive
    source(scope)(("user", sample[0]), ("assistant", sample[2]))
    assert not recall(history, scope, sample[3])


def test_pending_request_has_no_borrowed_progress(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    append(("user", "旧问题"), ("assistant", "旧任务已完成"))
    target = append(("user", sample[0]))
    result = recall(history, scope, "继续")
    assert result[0]["session_ref"] == target
    assert sample[0] in result[0]["summary"] and "旧任务" not in str(result)


def test_foreign_scope_is_empty(archive, sample):
    history, (scope, foreign), _, source = archive
    source(foreign)(("user", sample[0]), ("assistant", sample[2]))
    assert not recall(history, scope, sample[0])


@pytest.mark.parametrize("reason", ["raw", "purged"])
def test_suppression_blocks_automatic_recall(archive, sample, reason):
    history, (scope, _), _, source = archive
    anchor = source(scope)(("user", sample[0]), ("assistant", sample[2]))
    assert recall(history, scope, "继续")
    history.ingest.suppressed = lambda _: {anchor: reason}
    assert not recall(history, scope, "继续")


def test_repeated_prompt_refreshes_same_session(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    first = append(("user", sample[0]))
    assert recall(history, scope, "继续")[0]["session_ref"] == first
    next_ref = append(("assistant", sample[2]))
    assert recall(history, scope, "继续")[0]["session_ref"] == next_ref


def test_explicit_correction_beats_an_outdated_peer(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    corrected = append(("user", f"更正: {sample[0]}={sample[2]}"))
    obsolete = append(("user", f"决定: {sample[0]}=沿用旧方案"), conversation_id=str(uuid4()))
    results = recall(history, scope, sample[1])
    assert [item["session_ref"] for item in results] == [corrected]
    assert sample[2] in results[0]["summary"] and "用户明确更正" in results[0]["summary"]
    assert "沿用旧方案" in asyncio.run(markdown(history, scope, obsolete))["markdown"]


def test_conflicting_choices_stay_unresolved(archive, sample):
    history, (scope, _), _, source = archive
    append = source(scope)
    append(("user", f"决定: {sample[0]}={sample[2]}"))
    append(("user", f"决定: {sample[0]}=改用备选方案"), conversation_id=str(uuid4()))
    results = recall(history, scope, "项目状态")
    assert len(results) == 2
    assert all("待确认" in r["summary"] for r in results)
