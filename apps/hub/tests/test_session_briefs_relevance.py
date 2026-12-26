"""Relevance scoring and threshold-filtering evaluation for session_briefs."""

import asyncio
from uuid import uuid4

import pytest
from cloud_memory_hub.events import EventEnvelope
from cloud_memory_hub.privacy import CredentialFilter
from cloud_memory_hub.remote_access import DeviceAccessStore, GrantRequest, NamedResource
from cloud_memory_hub.remote_ingest import RemoteIngest, SourceRegistration
from cloud_memory_hub.source_history import PREFIX, SourceHistory, _default_embedder
from one_memory.memory_server.durable_queue import DurableWriteQueue


def _make_history(tmp_path, *, embedder="default"):
    access = DeviceAccessStore(tmp_path / "config" / "access.sqlite3")
    queue = DurableWriteQueue(tmp_path / "queue.sqlite3")
    ingest = RemoteIngest(access, lambda: queue)
    scope = access.create_project(NamedResource(display_name="Synthetic eval project"))[
        "project_id"
    ]
    issued = access.create_device(NamedResource(display_name="Synthetic device"))
    device_id = issued.device["device_id"]
    access.replace_grants(
        device_id,
        GrantRequest(
            expected_revision=1,
            grants=[{"scope_id": scope, "permissions": ["events:write"]}],
        ),
    )
    token = issued.credential.get_secret_value()
    source_id = ingest.create_source(
        SourceRegistration(
            display_name="Synthetic source",
            adapter_id="synthetic",
            device_id=device_id,
            scope_id=scope,
        )
    )["source_id"]

    privacy = CredentialFilter()

    def add_session(user_text, assistant_text):
        conv_id = str(uuid4())
        last_ref = None
        for role, text in (("user", user_text), ("assistant", assistant_text)):
            content = privacy.protect({"messages": [{"role": role, "text": text}]}).value
            event = EventEnvelope(
                event_id=str(uuid4()),
                instance_id=access.instance_id,
                device_id=device_id,
                source_id=source_id,
                scope_id=scope,
                conversation_id=conv_id,
                record_id=str(uuid4()),
                revision=1,
                kind="conversation_turn",
                content=content,
            )
            result = ingest.accept(token, event)
            last_ref = PREFIX + result["receipt_id"]
        return last_ref

    return SourceHistory(ingest, embedder=embedder), scope, add_session


async def _query(history, scope, query, *, limit=3):
    return await history.session_briefs(
        scope, limit=limit, query=query, exclude_conversation_id=None, privacy=CredentialFilter()
    )


def test_real_builtin_embedder_filters_unrelated_sessions_and_ranks_chinese_queries(tmp_path):
    if _default_embedder() is None:
        pytest.skip("built-in bge-small-zh-v1.5 assets not fetched in this environment")
    history, scope, add_session = _make_history(tmp_path)
    recall_ref = add_session(
        "评估内置 bge-small-zh-v1.5 召回打分能力",
        "完成 ONNX 模型基准测试，建议结合中文 2-gram 与阈值过滤避免无关会话误注入。",
    )
    privacy_ref = add_session(
        "排查后台采集退出码 2 的原因",
        "定位到 privacy.py 的 URL 边界把 Markdown 链接误判为非法 IPv6 URL。",
    )
    qa_ref = add_session(
        "网页问记忆报错问答未完成怎么排查",
        "核对 console_qa 与 sdk_memory_qa 在 OpenAI 兼容接口无 json_schema 时的 JSON 提示词。",
    )
    distractor_ref = add_session(
        "创建一个 HTML，用内联 SVG 绘制一只鹈鹕骑自行车的 2D 动画",
        "已生成独立动画页面，车轮按行驶距离转动，背景有远近两层山、树和公路。",
    )

    async def scenario():
        # Chinese continuous sentence without spaces matches semantic topic, drops distractor.
        hits = await _query(history, scope, "优化session_briefs的中文相关性打分和阈值过滤")
        refs = [item["session_ref"] for item in hits]
        assert refs[0] == recall_ref
        assert distractor_ref not in refs

        # Technical code identifier + Chinese matches privacy session, drops distractor.
        hits = await _query(history, scope, "修复 privacy.py 的 Markdown URL 解析缺陷")
        refs = [item["session_ref"] for item in hits]
        assert refs[0] == privacy_ref
        assert distractor_ref not in refs

        # Paraphrased Chinese question with minimal word overlap still matches semantically.
        hits = await _query(history, scope, "我的API已经配置好了但是网页无法问答")
        refs = [item["session_ref"] for item in hits]
        assert qa_ref in refs
        assert distractor_ref not in refs

        # Greeting or completely unrelated technical topic returns empty (prefer empty over noise).
        assert await _query(history, scope, "你好") == []
        assert await _query(history, scope, "帮我分析一下量子退火与超导磁通比特的耦合噪声") == []

        # Explicit continuation prompt falls back to only the single latest session.
        cont = await _query(history, scope, "继续刚才的工作")
        assert [item["session_ref"] for item in cont] == [distractor_ref]

        # Empty query preserves recency browsing up to limit.
        recent = await _query(history, scope, None)
        assert [item["session_ref"] for item in recent] == [distractor_ref, qa_ref, privacy_ref]

    asyncio.run(scenario())


def test_lexical_fallback_handles_chinese_bigrams_identifiers_and_threshold_without_embedder(
    tmp_path,
):
    history, scope, add_session = _make_history(tmp_path, embedder=None)
    code_ref = add_session(
        "本次本机实测代号是 CMH-VERIFY-91827",
        "已记录合成验证代号 CMH-VERIFY-91827 并确认同步回执。",
    )
    zh_ref = add_session(
        "帮我升级定时备份和离线缓存恢复流程",
        "已检查定时备份计划与离线缓存过期策略。",
    )
    noise_ref = add_session(
        "绘制一只鹈鹕骑自行车的二维矢量动画",
        "已完成矢量动画与车轮转动脚本。",
    )

    async def scenario():
        # Exact code marker hits even without embedder; noise is excluded.
        hits = await _query(history, scope, "刚才的代号 CMH-VERIFY-91827 是什么")
        assert [item["session_ref"] for item in hits] == [code_ref]

        # Chinese continuous query without spaces uses 2-gram overlap; noise is excluded.
        hits = await _query(history, scope, "定时备份和离线缓存策略怎么恢复")
        assert [item["session_ref"] for item in hits] == [zh_ref]

        # Unrelated query returns empty rather than padding with unrelated noise.
        assert await _query(history, scope, "Rust 异步运行时调度器怎么调优") == []

        # Continuation intent returns only the most recent session when no topic matches.
        cont = await _query(history, scope, "Continue this work")
        assert [item["session_ref"] for item in cont] == [noise_ref]

    asyncio.run(scenario())


def test_top1_margin_prunes_weak_tail_candidates(tmp_path):
    class StubEmbedder:
        def encode(self, texts):
            # Query vector = [1, 0]; strong doc = 0.80, weak doc = 0.53 (above 0.52 floor
            # but >0.12 below top-1 with no lexical overlap), distractor = 0.30.
            vectors = [[1.0, 0.0]]
            for doc in texts[1:]:
                if "STRONG_TOPIC" in doc:
                    vectors.append([0.80, 0.60])
                elif "WEAK_TAIL" in doc:
                    vectors.append([0.53, 0.848])
                else:
                    vectors.append([0.30, 0.954])
            return vectors

    history, scope, add_session = _make_history(tmp_path, embedder=StubEmbedder())
    strong_ref = add_session("STRONG_TOPIC 讨论", "STRONG_TOPIC 结论")
    _weak_ref = add_session("WEAK_TAIL 讨论", "WEAK_TAIL 结论")
    _noise_ref = add_session("NOISE_TOPIC 讨论", "NOISE_TOPIC 结论")

    async def scenario():
        hits = await _query(history, scope, "完全不同的中文语义问法")
        assert [item["session_ref"] for item in hits] == [strong_ref]

    asyncio.run(scenario())


def test_bare_continuation_prefers_recency_over_literal_matches(tmp_path):
    history, scope, add = _make_history(tmp_path, embedder=None)
    old = add("继续刚才的工作", "调整首页按钮颜色。Continue this work: design.")
    latest = add("修复备份失败问题", "定位为归档目录磁盘不足。")

    async def scenario():
        for prompt in ("继续", "  继续刚才的工作！ ", "Continue this work"):
            hits = await _query(history, scope, prompt)
            assert [item["session_ref"] for item in hits] == [latest]
        # A subject still uses relevance, not the continuation verb itself.
        for prompt in ("继续调整首页按钮颜色", "Continue design"):
            hits = await _query(history, scope, prompt)
            assert [item["session_ref"] for item in hits] == [old]
        hits = await _query(history, scope, "继续备份")
        assert [item["session_ref"] for item in hits] == [latest]

    asyncio.run(scenario())
