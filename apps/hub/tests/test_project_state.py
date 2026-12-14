"""FR-01/03/05/09/10: live project summaries with original, scoped evidence."""

import asyncio
from uuid import uuid4

import pytest
from cloud_memory_hub.privacy import CredentialFilter
from test_session_history import briefs, markdown
from test_session_history import session_archive as session_archive


def turn(append, user, answer=None, *, conversation=None):
    privacy = CredentialFilter()
    messages = [("user", privacy.protect(user).value)]
    if answer:
        messages.append(("assistant", privacy.protect(answer).value))
    return append(*messages, conversation_id=conversation or str(uuid4()))


@pytest.mark.parametrize(
    "query", ["项目进展", "当前项目的状态？", "下一步这个项目应该怎么开发", "Project status"]
)
def test_status_is_refreshed_and_anchored_to_each_visible_turn(archive, query):
    history, (scope, foreign), current, source = archive
    append = source(scope)
    first = turn(append, "目标：导出原图", "已完成：裁剪。卡点：色彩。下一步：核对色域")
    hidden = turn(append, "不再共享的目标")
    second = turn(append, "检查格式")
    turn(append, "当前提问", conversation=current)
    turn(source(foreign), "另一个项目")
    history.ingest.suppressed = lambda _: {hidden: "raw"}

    async def scenario():
        results = await briefs(history, scope, query=query, exclude=current)
        assert [r["session_ref"] for r in results] == [second, first]
        pending, completed = [r["summary"] for r in results]
        assert "未见本轮回复" in pending and "裁剪" not in pending
        for text in ("目标:导出原图", "已完成:裁剪", "阻塞:色彩", "下一步:核对色域"):
            assert text in completed
        assert "核对色域" in (await markdown(history, scope, first))["markdown"]
        assert "项目近况" not in (await briefs(history, scope))[0]["summary"]
        history.ingest.suppressed = lambda _: {hidden: "raw", first: "purged"}
        assert await briefs(history, scope, query=query, exclude=current) == results[:1]

    asyncio.run(scenario())


def test_specific_project_question_still_ranks_by_topic(archive):
    history, (scope, _), _, source = archive
    append = source(scope)
    target = turn(append, "项目进展报告排版")
    turn(append, "修复其他问题")
    result = asyncio.run(briefs(history, scope, query="项目进展报告排版"))
    assert result[0]["session_ref"] == target and "项目近况" not in result[0]["summary"]
