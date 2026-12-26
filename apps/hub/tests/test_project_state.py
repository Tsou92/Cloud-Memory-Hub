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
        resumed = await briefs(history, scope, query="继续", exclude=current)
        assert resumed == [results[0]]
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


def test_explicit_user_correction_beats_later_plain_choice_without_rewriting_history(archive):
    history, (scope, _), _, source = archive
    append = source(scope)
    original = turn(append, "决定：支持 Cherry Studio")
    fixed = turn(append, "纠正：不再支持 Cherry Studio")
    stale = turn(append, "决定：支持 Cherry Studio")

    async def scenario():
        for query in ("项目进展", "Cherry Studio", "继续 Cherry Studio"):
            results = await briefs(history, scope, query=query)
            assert [r["session_ref"] for r in results] == [fixed]
            assert "用户明确更正" in results[0]["summary"]
        latest = await briefs(history, scope, query="继续")
        assert latest[0]["session_ref"] == stale and "已有明确更正" in latest[0]["summary"]
        assert "支持 Cherry Studio" not in latest[0]["summary"]
        assert "决定:支持 Cherry Studio" in (await markdown(history, scope, original))["markdown"]
        assert len(await briefs(history, scope)) == 3

    asyncio.run(scenario())


@pytest.mark.parametrize("label", ["决定", "更正"])
def test_disagreement_stays_visible_even_when_only_one_item_fits(archive, label):
    history, (scope, _), _, source = archive
    append = source(scope)
    turn(append, f"{label}:存储引擎=SQLite")
    latest = turn(append, f"{label}:存储引擎=Postgres")
    results = asyncio.run(briefs(history, scope, query="继续"))
    assert [r["session_ref"] for r in results] == [latest]
    assert "决定冲突" in results[0]["summary"] and "待确认" in results[0]["summary"]


def test_untrusted_quotes_ignored_and_foreign_or_hidden_decisions_have_no_effect(archive):
    history, (scope, foreign), current, source = archive
    append = source(scope)
    actual = turn(append, "决定：主题=蓝色", "纠正：主题=红色")
    turn(append, "示例：纠正：主题=金色")
    hidden = turn(append, "纠正：主题=绿色")
    turn(append, "纠正：主题=紫色", conversation=current)
    turn(source(foreign), "纠正：主题=白色")
    history.ingest.suppressed = lambda _: {hidden: "raw"}
    results = asyncio.run(briefs(history, scope, query="项目进展", exclude=current))
    assert actual in [r["session_ref"] for r in results]
    assert "用户明确更正" not in str(results) and "待确认" not in str(results)


def test_read_rechecks_the_decision_outside_the_selected_page(archive):
    from cloud_memory_hub.remote_access import AccessError

    history, (scope, _), _, source = archive
    append = source(scope)
    earlier = turn(append, "决定：语言=Swift")
    turn(append, "决定：语言=Go")
    states = iter(({}, {earlier: "raw"}))
    history.ingest.suppressed = lambda _: next(states)
    with pytest.raises(AccessError, match="session_changed"):
        asyncio.run(briefs(history, scope, query="继续"))


@pytest.mark.parametrize(
    "text",
    [
        "更正:主题=红色?",
        "更正:主题=红色…",
        "更正:主题=红色。后续再确认",
        "引用:更正:主题=红色",
        "Correction: editor=vim or emacs?",
    ],
)
def test_ambiguous_messages_are_not_confirmations(text):
    from cloud_memory_hub.decision_state import decision

    assert decision(text) is None


@pytest.mark.parametrize("suffix", ["\n这是反面示例", "…", "...", ". 这是反面示例"])
def test_incomplete_or_compound_correction_cannot_replace_a_choice(archive, suffix):
    history, (scope, _), _, source = archive
    append = source(scope)
    decision_ref = turn(append, "决定：主题=蓝色")
    turn(append, f"更正：主题=红色{suffix}")
    result = asyncio.run(briefs(history, scope, query="项目状态"))
    assert decision_ref in [item["session_ref"] for item in result]
    assert "用户明确更正" not in str(result)


def test_version_numbers_in_complete_corrections_are_preserved():
    from cloud_memory_hub.decision_state import Decision, decision

    assert decision("Correction: release=v1.2.3.") == Decision("release", "v1.2.3", True)
