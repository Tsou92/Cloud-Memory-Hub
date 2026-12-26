"""History view of the complete, filtered events retained at acceptance."""

import math
import re
import sqlite3
import threading
import unicodedata
from contextlib import closing
from datetime import datetime
from time import monotonic

from one_memory.database_access import main_database
from one_memory.hy_memory_bridge import HySdkRawRecord, _joined_thread
from pydantic import ValidationError

from cloud_memory_hub.agent_access import AgentAccessError, decode_handoff
from cloud_memory_hub.decision_state import (
    conflict_fingerprint,
    decision,
    is_disputed_group,
    review_decisions,
)
from cloud_memory_hub.events import canonical_uuid
from cloud_memory_hub.original_archive import validate_original
from cloud_memory_hub.privacy import CredentialFilter, PrivacyError
from cloud_memory_hub.project_state import is_status_query, project_status
from cloud_memory_hub.read_contract import SESSION_MARKDOWN_CHARS
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_ingest import Conversation, Operation

PREFIX = "cmhe:"
_RECENT_ROWS = 48
_BRIEF_EVENTS = 12
_EXCERPT_CHARS = 600
_SESSION_SCAN_ROWS = 128
_MARKDOWN_TITLE = "# 会话原文\n\n"
_CURSOR = re.compile(r"([1-9][0-9]{0,18}):(0|[1-9][0-9]{0,6})")
_ROLE_HEADING = {"user": "用户", "assistant": "助手", "tool": "工具", "operation": "操作"}
_CURRENT_REVISION = """NOT EXISTS (
    SELECT 1 FROM cmh_event_receipts AS newer
    WHERE newer.scope_id=receipt.scope_id AND newer.source_id=receipt.source_id
      AND newer.conversation_id=receipt.conversation_id AND newer.record_id=receipt.record_id
      AND newer.revision > receipt.revision
)"""


def _parse_cursor(cursor):
    if cursor is None:
        return 0, 0
    match = _CURSOR.fullmatch(cursor) if isinstance(cursor, str) else None
    if match is None:
        raise AccessError("invalid_request", 422)
    position, offset = map(int, match.groups())
    if position >= 2**63:
        raise AccessError("invalid_request", 422)
    return position, offset


def _session_key(row):
    return row["source_id"], row["conversation_id"]


_SEMANTIC_MIN_SCORE = 0.52
_SEMANTIC_HYBRID_FLOOR = 0.48
_LEXICAL_MIN_SCORE = 0.45
_LEXICAL_HYBRID_FLOOR = 0.25
_TOP1_STRONG_SCORE = 0.62
_TOP1_MAX_DROP = 0.12
_ASCII_TOKEN = re.compile(r"[a-z0-9][a-z0-9_.-]{1,63}")
_STRONG_IDENTIFIER = re.compile(r"(?:[_.-]|[0-9])")
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]{2,}")
_ASCII_STOPWORDS = frozenset(
    {
        "the",
        "and",
        "for",
        "with",
        "this",
        "that",
        "from",
        "have",
        "been",
        "will",
        "are",
        "was",
        "not",
        "you",
        "can",
        "all",
        "one",
        "our",
        "out",
        "but",
        "what",
        "how",
        "why",
        "when",
        "where",
        "which",
        "about",
        "please",
        "just",
        "into",
        "also",
    }
)
_CJK_STOP_BIGRAMS = frozenset(
    {
        "什么",
        "怎么",
        "这个",
        "那个",
        "可以",
        "没有",
        "已经",
        "一下",
        "我们",
        "你们",
        "他们",
        "就是",
        "还是",
        "或者",
        "因为",
        "所以",
        "如果",
        "然后",
        "但是",
        "不过",
        "进行",
        "需要",
        "问题",
        "一个",
        "不是",
        "好的",
        "谢谢",
        "你好",
        "请问",
        "帮忙",
        "帮我",
        "看看",
        "现在",
        "最近",
        "应该",
        "以及",
        "关于",
        "这里",
        "那里",
        "这样",
        "那样",
        "是否",
        "能否",
    }
)
_CONTINUATION_PREFIX = re.compile(r"^(?:(?:请|帮我)?(?:继续|接着|接续)\s*|(?:continue|resume)\s+)")
_CONTINUATION_PATTERNS = (
    re.compile(
        r"^(?:continue|resume|pick\s+up|next\s+step|what\s+changed|status|catch\s+up)"
        r"(?:\s+(?:this|the|my|our|last|previous|peer|other|device|work|task|session|chat|progress|update)){0,4}[?.!！。？]*$"
    ),
    re.compile(
        r"^(?:请|帮我)?(?:继续|接着|接续|恢复|看看)(?:刚才|上次|之前|前面|另一台设备|另一个设备|这个|当前)?"
        r"(?:的)?(?:工作|任务|进度|对话|会话|改动|修改|开发)?[?.!！。？]*$"
    ),
    re.compile(
        r"^(?:刚才|上次|另一台设备|另一个设备)(?:做了什么|改了什么|进展如何|到哪了|聊到哪了)[?.!！。？]*$"
    ),
)

_EMBEDDER_LOCK = threading.Lock()
_EMBEDDER_INSTANCE = None
_EMBEDDER_UNAVAILABLE = False


def _default_embedder():
    """Reuse the built-in bge-small-zh-v1.5 ONNX embedder when assets are present."""
    global _EMBEDDER_INSTANCE, _EMBEDDER_UNAVAILABLE
    if _EMBEDDER_UNAVAILABLE:
        return None
    if _EMBEDDER_INSTANCE is not None:
        return _EMBEDDER_INSTANCE
    with _EMBEDDER_LOCK:
        if _EMBEDDER_UNAVAILABLE:
            return None
        if _EMBEDDER_INSTANCE is not None:
            return _EMBEDDER_INSTANCE
        try:
            from one_memory.embedding_assets import assets_present, resolve_asset_dir
            from one_memory.local_embedding import LocalEmbedder

            if not assets_present(resolve_asset_dir()):
                _EMBEDDER_UNAVAILABLE = True
                return None
            _EMBEDDER_INSTANCE = LocalEmbedder()
            return _EMBEDDER_INSTANCE
        except Exception:
            _EMBEDDER_UNAVAILABLE = True
            return None


def _normalize(text):
    return unicodedata.normalize("NFKC", text).casefold()


def _extract_terms(query):
    """Extract ASCII/code identifiers and non-stopword Chinese bigrams."""
    identifiers = []
    words = []
    for token in _ASCII_TOKEN.findall(query):
        cleaned = token.strip(".-_")
        if len(cleaned) < 2 or cleaned in _ASCII_STOPWORDS:
            continue
        if _STRONG_IDENTIFIER.search(cleaned) or len(cleaned) >= 5:
            identifiers.append(cleaned)
        else:
            words.append(cleaned)
    bigrams = []
    for run in _CJK_RUN.findall(query):
        for index in range(len(run) - 1):
            pair = run[index : index + 2]
            if pair not in _CJK_STOP_BIGRAMS:
                bigrams.append(pair)
    return (
        tuple(dict.fromkeys(identifiers))[:16],
        tuple(dict.fromkeys(words))[:16],
        tuple(dict.fromkeys(bigrams))[:24],
    )


def _is_continuation_query(query):
    compact = " ".join(query.split())
    if not compact or len(compact) > 64:
        return False
    return any(pattern.fullmatch(compact) for pattern in _CONTINUATION_PATTERNS)


def _lexical_relevance(summary, query, identifiers, words, bigrams):
    normalized = _normalize(summary)
    compact_query = " ".join(query.split())
    exact = bool(len(compact_query) >= 2 and compact_query in normalized)
    if exact:
        return True, 1.0
    id_hits = sum(token in normalized for token in identifiers)
    word_hits = sum(token in normalized for token in words)
    bigram_hits = sum(pair in normalized for pair in bigrams)
    if id_hits:
        # Exact match on a code identifier or synthetic marker is a strong signal.
        ratio = id_hits / min(len(identifiers), 3)
        return False, min(1.0, 0.65 + 0.35 * min(1.0, ratio))
    general_total = len(words) + len(bigrams)
    general_hits = word_hits + bigram_hits
    if general_total == 0 or general_hits == 0:
        return False, 0.0
    if general_hits == 1 and general_total > 1:
        # A single incidental bigram or short word in a longer prompt is weak on its own.
        return False, 0.25
    return False, min(1.0, general_hits / min(general_total, 5))


def _cosine_similarity(left, right):
    dot = sum(float(a) * float(b) for a, b in zip(left, right, strict=True))
    if not math.isfinite(dot):
        return None
    return max(-1.0, min(1.0, dot))


def _semantic_scores(embedder, query, summaries):
    if embedder is None or not summaries:
        return None
    try:
        vectors = embedder.encode([query, *summaries])
    except Exception:
        return None
    if len(vectors) != len(summaries) + 1:
        return None
    query_vec = vectors[0]
    scores = []
    for summary_vec in vectors[1:]:
        sim = _cosine_similarity(query_vec, summary_vec)
        if sim is None:
            return None
        scores.append(sim)
    return scores


class SourceHistory:
    def __init__(self, ingest, *, embedder="default", resolutions=None):
        self.ingest = ingest
        self._embedder = embedder
        self.resolutions = resolutions

    def _accepted_times(self, rows):
        """Hub acceptance time per receipt, the same source the dashboard trend uses."""
        if not rows:
            return {}
        try:
            placeholders = ",".join("?" for _ in rows)
            with main_database(self.ingest._queue().database_path).read(
                row_factory=sqlite3.Row
            ) as db:
                found = db.execute(
                    "SELECT job_id,idempotency_key,created_at FROM memory_write_jobs "
                    f"WHERE idempotency_key IN ({placeholders})",
                    [row["request_id"] for row in rows],
                ).fetchall()
        except (sqlite3.Error, OSError, AttributeError, AccessError):
            return {}  # Optional display data; the record itself stays readable.
        receipts = {row["request_id"]: row["receipt_id"] for row in rows}
        times = {}
        for job in found:
            if receipts.get(job["idempotency_key"]) != job["job_id"]:
                continue
            try:
                created = datetime.fromisoformat(job["created_at"])
            except (TypeError, ValueError):
                continue
            if created.tzinfo is not None:
                times[job["job_id"]] = int(created.timestamp())
        return times

    def _record(self, row, accepted_at=None):
        event = validate_original(row, self.ingest.access.instance_id)
        canonical_uuid(row["receipt_id"])
        return HySdkRawRecord(
            raw_id=PREFIX + row["receipt_id"],
            content=event.canonical_payload(),
            user_id=f"cmh:{event.instance_id}:{event.scope_id}",
            agent_id="cmh:" + event.source_id,
            session_id=event.conversation_id,
            source=row["adapter_id"],
            memory_at=int(event.occurred_at.timestamp())
            if event.occurred_at
            else (accepted_at or {}).get(row["receipt_id"]),
        )

    def _page(self, namespace, limit, offset):
        prefix = f"cmh:{self.ingest.access.instance_id}:"
        if not namespace.startswith(prefix):
            raise AccessError("original_scope_invalid", 503)
        scope = namespace[len(prefix) :]
        with self.ingest._database() as db:
            total = db.execute(
                "SELECT count(*) FROM cmh_event_receipts WHERE scope_id=?", (scope,)
            ).fetchone()[0]
            rows = db.execute(
                "SELECT receipt.*,source.adapter_id FROM cmh_event_receipts receipt "
                "JOIN cmh_sources source USING(source_id) WHERE receipt.scope_id=? "
                "ORDER BY receipt.rowid DESC LIMIT ? OFFSET ?",
                (scope, limit, offset),
            ).fetchall()
        times = self._accepted_times(rows)
        return [self._record(row, times) for row in rows], total

    def _get(self, identity):
        try:
            if not identity.startswith(PREFIX):
                return None
            receipt = canonical_uuid(identity[len(PREFIX) :])
        except ValueError:
            return None
        with self.ingest._database() as db:
            row = db.execute(
                "SELECT receipt.*,source.adapter_id FROM cmh_event_receipts receipt "
                "JOIN cmh_sources source USING(source_id) WHERE receipt.receipt_id=?",
                (receipt,),
            ).fetchone()
        return self._record(row, self._accepted_times([row])) if row is not None else None

    async def page(self, namespace, limit, offset):
        return await _joined_thread(self._page, namespace, limit, offset)

    async def get(self, identity):
        return await _joined_thread(self._get, identity)

    def _latest_handoff(self, scope_id, privacy):
        hidden = self.ingest.suppressed(scope_id)
        instance = self.ingest.access.instance_id
        deadline = monotonic() + 3
        with self.ingest._database() as db:
            db.set_progress_handler(lambda: monotonic() >= deadline, 1000)
            with closing(
                db.execute(
                    """
                    SELECT rowid FROM cmh_event_receipts
                    WHERE scope_id=? AND CASE WHEN json_valid(payload_json) THEN
                        json_extract(payload_json, '$.kind')='operation'
                        AND json_extract(
                            payload_json, '$.content.metadata.agent_access_kind'
                        )='handoff'
                    END
                    ORDER BY rowid DESC
                    """,
                    (scope_id,),
                )
            ) as candidates:
                for (position,) in candidates:
                    if monotonic() >= deadline:
                        raise AccessError("console_handoff_busy", 503)
                    row = self._current(db, scope_id, position, hidden)
                    if row is None:
                        continue
                    event = validate_original(row, instance)
                    try:
                        document = decode_handoff(event)
                    except (AgentAccessError, PrivacyError):
                        continue
                    break
                else:
                    return None

        record_id = canonical_uuid(row["receipt_id"])
        times = self._accepted_times([row])
        details = privacy.protect(document.model_dump(mode="json")).value
        self._confirm_session_rows(scope_id, {position: row})
        return {
            "record_id": PREFIX + record_id,
            "accepted_at": times.get(record_id),
            "document": details,
        }

    async def latest_handoff(self, scope_id, privacy):
        return await _joined_thread(self._latest_handoff, scope_id, privacy)

    def _search(self, namespace, query, limit, offset):
        """Keyword search over the accepted originals of one scope.

        The pinned SDK stores every verbatim chunk as ``shadow``, which its
        search excludes, so its raw layer can never return these rows. The Hub
        archive is the authoritative copy and already carries the suppression
        table, so it is searched directly.
        """
        prefix = f"cmh:{self.ingest.access.instance_id}:"
        if not namespace.startswith(prefix):
            raise AccessError("original_scope_invalid", 503)
        scope = namespace[len(prefix) :]
        needle = _normalize(query)
        hidden = self.ingest.suppressed(scope)
        privacy = CredentialFilter()
        # ponytail: linear scan of one scope per query. Move to SQLite FTS5 if a
        # scope grows past a few thousand receipts and searches feel slow.
        with self.ingest._database() as db:
            rows = db.execute(
                "SELECT receipt.*,source.adapter_id FROM cmh_event_receipts AS receipt "
                "JOIN cmh_sources source USING(source_id) "
                f"WHERE receipt.scope_id=? AND {_CURRENT_REVISION} "
                "ORDER BY receipt.rowid DESC",
                (scope,),
            ).fetchall()
        matched = []
        for row in rows:
            if PREFIX + row["receipt_id"] in hidden:
                continue
            text = "\n".join(text for _, text in self._messages(row, privacy))
            if needle in _normalize(text):
                matched.append(row)
                if len(matched) > offset + limit:
                    break
        page = matched[offset : offset + limit]
        records = [self._record(row, self._accepted_times(page)) for row in page]
        return records, len(matched) > offset + limit

    async def search(self, namespace, query, *, limit, offset):
        return await _joined_thread(self._search, namespace, query, limit, offset)

    def _current(self, db, scope_id, position, hidden):
        row = db.execute(
            f"SELECT receipt.rowid AS position, receipt.* FROM cmh_event_receipts AS receipt "
            f"WHERE receipt.scope_id=? AND receipt.rowid=? AND {_CURRENT_REVISION}",
            (scope_id, position),
        ).fetchone()
        if row is None or PREFIX + row["receipt_id"] in hidden:
            return None
        # A purge can physically remove the highest revision. The signed source
        # rule still covers its stable identity, even if an older row remains.
        if "purged" in hidden.values():
            event = validate_original(row, self.ingest.access.instance_id)
            try:
                self.ingest.require_source_allowed(event)
            except AccessError as error:
                if error.code in {"governance_source_suppressed", "governance_content_suppressed"}:
                    return None
                raise
        return row

    def _messages(self, row, privacy):
        return self._message_batch(row, privacy)[0]

    def _message_batch(self, row, privacy):
        event = validate_original(row, self.ingest.access.instance_id)
        canonical_uuid(row["receipt_id"])
        try:
            content = privacy.protect(event.content).value
            if event.kind == "conversation_turn":
                turn = Conversation.model_validate(content)
                messages = [(message.role, message.text) for message in turn.messages]
                parent = None
                if turn.metadata.get("capture_kind") == "visible_hook":
                    parent = turn.metadata.get("reply_to_record_id")
                return messages, parent
            return [("operation", Operation.model_validate(content).text)], None
        except (PrivacyError, ValidationError):
            raise AccessError("read_unavailable", 503) from None

    def _confirm_session_rows(self, scope_id, rows, *, resolution_revisions=None):
        # A new revision, forget, or decision adjudication can land after the first read.
        hidden = self.ingest.suppressed(scope_id)
        with self.ingest._database() as db:
            for position, expected in rows.items():
                if self._current(db, scope_id, position, hidden) != expected:
                    raise AccessError("session_changed", 409)
        if resolution_revisions is not None and self.resolutions is not None:
            if self.resolutions.resolution_revisions(scope_id) != resolution_revisions:
                raise AccessError("session_changed", 409)

    def _session_candidates(self, scope_id, exclude_conversation_id, privacy):
        hidden = self.ingest.suppressed(scope_id)
        sessions = {}
        requests = {}
        # Exclude this conversation in SQL: a long running session would
        # otherwise fill the recent-row window and hide every other session.
        clause, args = "scope_id=?", [scope_id]
        if exclude_conversation_id is not None:
            clause += " AND conversation_id<>?"
            args.append(exclude_conversation_id)
        with self.ingest._database() as db:
            candidates = db.execute(
                "SELECT rowid AS position, receipt_id, source_id, conversation_id "
                "FROM cmh_event_receipts INDEXED BY cmh_original_scope "
                f"WHERE {clause} ORDER BY rowid DESC LIMIT ?",
                (*args, _RECENT_ROWS),
            ).fetchall()
            loaded = 0
            closed = set()
            for candidate in candidates:
                key = _session_key(candidate)
                if key in closed:
                    continue
                if PREFIX + candidate["receipt_id"] in hidden:
                    # Never bridge a hidden prompt to a different visible turn.
                    if key in sessions:
                        closed.add(key)
                    continue
                row = self._current(db, scope_id, candidate["position"], hidden)
                if row is None:
                    continue
                messages, reply_to = self._message_batch(row, privacy)
                loaded += 1
                _, excerpts, replies = sessions.setdefault(key, (row, {}, []))
                # Scan backwards only as far as the newest visible request, including
                # when the source batches several turns into one receipt.
                for role, content in reversed(messages):
                    if role not in {"user", "assistant"}:
                        continue
                    compact = " ".join(content.split())
                    if not compact:
                        continue
                    text = compact[:_EXCERPT_CHARS]
                    excerpt = (text + ("…" if text != compact else ""), row)
                    if role == "user":
                        # Decide on the whole message before compacting lines for display.
                        if len(content) <= _EXCERPT_CHARS:
                            requests[row["position"]] = content.strip()
                        excerpts[role] = excerpt
                        closed.add(key)
                        break
                    replies.append((reply_to, excerpt))
                if loaded >= _BRIEF_EVENTS:
                    break
        prepared = []
        declarations = {}
        for anchor, excerpts, replies in sessions.values():
            # Match within this session only. Older clients lack a link and use
            # message order. A late Stop must not replace the actual turn's reply.
            request = excerpts.get("user")
            for parent, reply in replies:
                if not request or parent is None or parent == request[1]["record_id"]:
                    excerpts["assistant"] = reply
                    break
            if not excerpts:
                continue
            # A discarded late reply must not promote the session or advance its
            # Markdown snapshot past the turn that actually supplied the summary.
            if request and replies and replies[0][1] is not excerpts.get("assistant"):
                anchor = excerpts.get("assistant", request)[1]
            summary = "\n".join(
                f"{label}：{excerpts[role][0]}"
                for role, label in (("user", "最近请求"), ("assistant", "最近进展"))
                if role in excerpts
            )
            summary = privacy.protect(summary).value
            prepared.append((summary, anchor, excerpts))
            if request and request[1]["position"] in requests:
                declarations[anchor["position"]] = requests[request[1]["position"]]
        return prepared, declarations

    def _rank_by_topic(self, prepared, query, limit):
        # Keep the subject of a specific request, e.g. "继续备份" or "continue design".
        query = _CONTINUATION_PREFIX.sub("", query)
        identifiers, words, bigrams = _extract_terms(query)
        embedder = _default_embedder() if self._embedder == "default" else self._embedder
        semantics = _semantic_scores(embedder, query, [item[0] for item in prepared])
        scored = []
        for index, (summary, anchor, excerpts) in enumerate(prepared):
            exact, lexical = _lexical_relevance(summary, query, identifiers, words, bigrams)
            semantic = None if semantics is None else semantics[index]
            if semantic is not None:
                combined = max(semantic, 0.72 * semantic + 0.28 * lexical)
                if exact or lexical >= _LEXICAL_MIN_SCORE:
                    combined = max(combined, 0.75 * lexical)
                passes = (
                    exact
                    or lexical >= _LEXICAL_MIN_SCORE
                    or semantic >= _SEMANTIC_MIN_SCORE
                    or (semantic >= _SEMANTIC_HYBRID_FLOOR and lexical >= _LEXICAL_HYBRID_FLOOR)
                )
            else:
                combined = lexical
                passes = exact or lexical >= _LEXICAL_MIN_SCORE
            if passes:
                scored.append((combined, exact, lexical, summary, anchor, excerpts))
        scored.sort(key=lambda item: (item[0], item[1], item[2], item[4]["position"]), reverse=True)
        if scored:
            top_score = scored[0][0]
            filtered = [scored[0]]
            for item in scored[1:]:
                combined, exact, lexical = item[0], item[1], item[2]
                if (
                    top_score >= _TOP1_STRONG_SCORE
                    and not exact
                    and lexical < _LEXICAL_MIN_SCORE
                    and top_score - combined > _TOP1_MAX_DROP
                ):
                    continue
                filtered.append(item)
            return [(item[3], item[4], item[5]) for item in filtered[:limit]]
        return []

    def _active_resolutions(
        self, scope_id, prepared, declarations, exclude_conversation_id, privacy
    ):
        if self.resolutions is None:
            return {}, {}, None
        stored = self.resolutions.stored_resolutions(scope_id)
        revision_snapshot = {topic: res.revision for topic, res in stored.items()}
        if not stored:
            return {}, {}, revision_snapshot
        if exclude_conversation_id is None:
            full_prepared, full_declarations = prepared, declarations
        else:
            full_prepared, full_declarations = self._session_candidates(scope_id, None, privacy)
        by_anchor = {
            anchor["position"]: (anchor, excerpts) for _, anchor, excerpts in full_prepared
        }
        grouped = {}
        extra_evidence = {}
        for anchor_pos, text in full_declarations.items():
            choice = decision(text)
            if choice is None or anchor_pos not in by_anchor:
                continue
            anchor, excerpts = by_anchor[anchor_pos]
            user_row = excerpts["user"][1]
            rec_id = PREFIX + canonical_uuid(user_row["receipt_id"])
            grouped.setdefault(choice.topic, []).append(
                (rec_id, int(user_row["revision"]), choice, anchor, excerpts)
            )
        active = {}
        for topic, resolution in stored.items():
            group = grouped.get(topic)
            if not group or not is_disputed_group([item[2] for item in group]):
                continue
            fp = conflict_fingerprint(
                [(item[0], item[1], item[2].value, item[2].correction) for item in group]
            )
            if fp != resolution.evidence_fingerprint:
                continue
            if resolution.action == "adopt" and resolution.selected_record_id not in {
                item[0] for item in group
            }:
                continue
            active[topic] = resolution
            for _, _, _, anchor, excerpts in group:
                extra_evidence[anchor["position"]] = anchor
                extra_evidence.update((row["position"], row) for _, row in excerpts.values())
        return active, extra_evidence, revision_snapshot

    def _session_briefs(self, scope_id, *, limit, query, exclude_conversation_id, privacy):
        if type(limit) is not int or not 1 <= limit <= 3:
            raise AccessError("invalid_request", 422)
        query = unicodedata.normalize("NFKC", query or "").strip()
        try:
            if privacy.protect(query).value != query:
                raise AccessError("query_requires_refiltering", 422)
        except PrivacyError:
            raise AccessError("query_requires_refiltering", 422) from None
        query = query.casefold()
        prepared, requests = self._session_candidates(scope_id, exclude_conversation_id, privacy)
        resume = _is_continuation_query(query)
        show_status = resume or is_status_query(query)
        active_resolutions = {}
        extra_evidence = {}
        resolution_revisions = None
        if query:
            active_resolutions, extra_evidence, resolution_revisions = self._active_resolutions(
                scope_id, prepared, requests, exclude_conversation_id, privacy
            )
            record_ids = {
                anchor["position"]: PREFIX + canonical_uuid(excerpts["user"][1]["receipt_id"])
                for _, anchor, excerpts in prepared
                if "user" in excerpts
            }
            reviews = review_decisions(
                requests, record_ids=record_ids, resolutions=active_resolutions
            )
        else:
            reviews = {}

        # A bare continuation keeps its own anchor, including a supersession notice.
        replaced = {position for position, review in reviews.items() if review.replaced}
        eligible = [item for item in prepared if resume or item[1]["position"] not in replaced]
        if show_status or not query:
            eligible.sort(key=lambda item: item[1]["position"], reverse=True)
            selected = eligible[:1] if resume else eligible[:limit]
        else:
            # Let topic search also match administrator-confirmed decision values.
            searchable = [
                (
                    reviews[anchor["position"]].notice + "\n" + summary
                    if anchor["position"] in reviews
                    and not reviews[anchor["position"]].replaced
                    and active_resolutions
                    else summary,
                    anchor,
                    excerpts,
                )
                for summary, anchor, excerpts in eligible
            ]
            selected = self._rank_by_topic(searchable, query, limit)

        # A decision outside the returned page can change the meaning of a
        # selected record. Recheck its authority and current revision too.
        required = reviews.keys() | {anchor["position"] for _, anchor, _ in selected}
        evidence = dict(extra_evidence)
        for _, anchor, excerpts in prepared:
            if anchor["position"] in required:
                evidence[anchor["position"]] = anchor
                evidence.update((row["position"], row) for _, row in excerpts.values())
        self._confirm_session_rows(scope_id, evidence, resolution_revisions=resolution_revisions)
        results = []
        for summary, anchor, excerpts in selected:
            if show_status:
                state = project_status(
                    excerpts["user"][0] if "user" in excerpts else None,
                    excerpts["assistant"][0] if "assistant" in excerpts else None,
                )
                summary = privacy.protect(state).value
            if review := reviews.get(anchor["position"]):
                if review.replaced:
                    summary = review.notice
                elif not summary.startswith(review.notice + "\n"):
                    summary = review.notice + "\n" + summary
                summary = privacy.protect(summary).value
            results.append({"session_ref": PREFIX + anchor["receipt_id"], "summary": summary})
        return results

    def _session_markdown(self, scope_id, *, session_ref, cursor, privacy):
        try:
            if not isinstance(session_ref, str) or not session_ref.startswith(PREFIX):
                raise ValueError
            receipt_id = canonical_uuid(session_ref[len(PREFIX) :])
        except ValueError:
            raise AccessError("invalid_request", 422) from None
        position, offset = _parse_cursor(cursor)
        title = _MARKDOWN_TITLE if cursor is None else ""
        # The character limit also bounds UTF-8 bytes, including the title, so
        # JSON escaping stays within the existing remote response budget.
        budget = SESSION_MARKDOWN_CHARS - len(title.encode())
        hidden = self.ingest.suppressed(scope_id)
        with self.ingest._database() as db:
            identity = db.execute(
                "SELECT rowid FROM cmh_event_receipts WHERE scope_id=? AND receipt_id=?",
                (scope_id, receipt_id),
            ).fetchone()
            anchor = None if identity is None else self._current(db, scope_id, identity[0], hidden)
            if anchor is None:
                raise AccessError("record_not_found", 404)
            validate_original(anchor, self.ingest.access.instance_id)
            if position > anchor["position"]:
                raise AccessError("invalid_request", 422)
            evidence = {anchor["position"]: anchor}
            row, scanned = self._markdown_row(db, scope_id, anchor, position, offset, hidden)
            if row is None:
                markdown = ""
                next_cursor = f"{scanned}:0" if scanned < anchor["position"] else None
            else:
                markdown = "".join(
                    f"## {_ROLE_HEADING[role]}\n\n{text}\n\n"
                    for role, text in self._messages(row, privacy)
                )
                if offset >= len(markdown):
                    raise AccessError("session_changed", 409)
                markdown = markdown[offset:]
                encoded = markdown.encode()
                if len(encoded) > budget:
                    markdown = encoded[:budget].decode(errors="ignore")
                    next_cursor = f"{row['position']}:{offset + len(markdown)}"
                else:
                    next_cursor = (
                        f"{row['position']}:0" if row["position"] < anchor["position"] else None
                    )
                evidence[row["position"]] = row
        self._confirm_session_rows(scope_id, evidence)
        return {
            "session_ref": session_ref,
            "markdown": title + markdown,
            "next_cursor": next_cursor,
        }

    def _markdown_row(self, db, scope_id, anchor, position, offset, hidden):
        if offset:
            row = self._current(db, scope_id, position, hidden)
            if row is None or _session_key(row) != _session_key(anchor):
                raise AccessError("session_changed", 409)
            return row, position
        with closing(
            db.execute(
                "SELECT rowid AS position, receipt_id, source_id, conversation_id "
                "FROM cmh_event_receipts INDEXED BY cmh_original_scope "
                "WHERE scope_id=? AND rowid>? AND rowid<=? ORDER BY rowid LIMIT ?",
                (scope_id, position, anchor["position"], _SESSION_SCAN_ROWS),
            )
        ) as candidates:
            for candidate in candidates:
                position = candidate["position"]
                if (
                    _session_key(candidate) != _session_key(anchor)
                    or PREFIX + candidate["receipt_id"] in hidden
                ):
                    continue
                row = self._current(db, scope_id, position, hidden)
                if row is not None:
                    return row, position
        return None, position

    async def session_briefs(self, scope_id, *, limit, query, exclude_conversation_id, privacy):
        return await _joined_thread(
            self._session_briefs,
            scope_id,
            limit=limit,
            query=query,
            exclude_conversation_id=exclude_conversation_id,
            privacy=privacy,
        )

    async def session_markdown(self, scope_id, *, session_ref, cursor, privacy):
        return await _joined_thread(
            self._session_markdown,
            scope_id,
            session_ref=session_ref,
            cursor=cursor,
            privacy=privacy,
        )
