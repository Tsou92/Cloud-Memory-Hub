"""Project-bound administrator Q&A composed from the existing SDK answerer."""

import asyncio
import json
import logging
import unicodedata
from types import SimpleNamespace
from uuid import uuid4

import httpx
from one_memory.api import _model_profile_store, _secret_store, _sse
from one_memory.hy_memory_bridge import HySdkMemoryRecord
from one_memory.memory_qa import MemoryAnswerError
from one_memory.model_request_audit import (
    _empty_usage,
    _non_negative_int,
    _request_kind,
    _request_model,
    _response_usage,
)
from one_memory.sdk_memory_qa import SdkAskMemory, SdkMemoryAnswerer
from pydantic import Field, field_validator
from starlette.concurrency import run_in_threadpool
from starlette.responses import StreamingResponse
from starlette.routing import Route

from cloud_memory_hub.privacy import PrivacyError
from cloud_memory_hub.read_contract import (
    READ_RESPONSE_BYTES,
    GetRequest,
    ScopeRequest,
    SearchRequest,
)
from cloud_memory_hub.remote_access import AccessError
from cloud_memory_hub.remote_api import read_body, require_admin, response

logger = logging.getLogger(__name__)
_MAX_SSE_LINE_BYTES = 65_536


class AskRequest(ScopeRequest):
    question: str = Field(strict=True, min_length=1, max_length=4096, repr=False)

    @field_validator("question")
    @classmethod
    def nonempty(cls, value):
        if not value.strip():
            raise ValueError("empty_question")
        return unicodedata.normalize("NFKC", value)


def _normalize_text(value):
    """Match the credential filter's Unicode form without mistaking it for redaction."""
    if isinstance(value, str):
        return unicodedata.normalize("NFKC", value)
    if isinstance(value, list):
        return [_normalize_text(item) for item in value]
    if isinstance(value, dict):
        return {key: _normalize_text(item) for key, item in value.items()}
    return value


def _request_is_stream(content: bytes) -> bool:
    try:
        body = json.loads(content)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return False
    return isinstance(body, dict) and body.get("stream") is True


def _extract_sse_usage_update(line: str, state: dict) -> None:
    """Extract only usage counters and request id from one SSE data line.

    Content/text/delta fields are never inspected or stored.
    """
    if not line.startswith("data:"):
        return
    raw = line[5:].strip()
    if not raw or raw == "[DONE]":
        return
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return
    if not isinstance(payload, dict):
        return
    usage = state["usage"]
    event_type = payload.get("type")
    if event_type == "message_start":
        message = payload.get("message")
        if isinstance(message, dict):
            msg_id = message.get("id")
            if isinstance(msg_id, str) and msg_id:
                usage["provider_request_id"] = msg_id
            msg_usage = message.get("usage")
            if isinstance(msg_usage, dict):
                input_tokens = _non_negative_int(msg_usage.get("input_tokens"))
                cache_read = _non_negative_int(msg_usage.get("cache_read_input_tokens"))
                cache_created = _non_negative_int(msg_usage.get("cache_creation_input_tokens"))
                output_tokens = _non_negative_int(msg_usage.get("output_tokens"))
                if input_tokens is not None:
                    state["anthropic_input"] = input_tokens
                if cache_read is not None:
                    state["anthropic_cache_read"] = cache_read
                    usage["cached_prompt_tokens"] = cache_read
                if cache_created is not None:
                    state["anthropic_cache_created"] = cache_created
                if output_tokens is not None:
                    usage["completion_tokens"] = output_tokens
                _finalize_anthropic_totals(state)
        return
    if event_type == "message_delta":
        delta_usage = payload.get("usage")
        if isinstance(delta_usage, dict):
            output_tokens = _non_negative_int(delta_usage.get("output_tokens"))
            if output_tokens is not None:
                usage["completion_tokens"] = output_tokens
            input_tokens = _non_negative_int(delta_usage.get("input_tokens"))
            if input_tokens is not None:
                state["anthropic_input"] = input_tokens
            cache_read = _non_negative_int(delta_usage.get("cache_read_input_tokens"))
            if cache_read is not None:
                state["anthropic_cache_read"] = cache_read
                usage["cached_prompt_tokens"] = cache_read
            cache_created = _non_negative_int(delta_usage.get("cache_creation_input_tokens"))
            if cache_created is not None:
                state["anthropic_cache_created"] = cache_created
            _finalize_anthropic_totals(state)
        return
    # OpenAI-compatible SSE chunk with optional trailing usage object.
    chunk_id = payload.get("id")
    if isinstance(chunk_id, str) and chunk_id and usage["provider_request_id"] is None:
        usage["provider_request_id"] = chunk_id
    chunk_usage = payload.get("usage")
    if not isinstance(chunk_usage, dict):
        return
    prompt_details = chunk_usage.get("prompt_tokens_details")
    completion_details = chunk_usage.get("completion_tokens_details")
    cached = (
        prompt_details.get("cached_tokens")
        if isinstance(prompt_details, dict)
        else chunk_usage.get("prompt_cache_hit_tokens")
    )
    reasoning = (
        completion_details.get("reasoning_tokens") if isinstance(completion_details, dict) else None
    )
    prompt_tokens = _non_negative_int(chunk_usage.get("prompt_tokens"))
    completion_tokens = _non_negative_int(chunk_usage.get("completion_tokens"))
    total_tokens = _non_negative_int(chunk_usage.get("total_tokens"))
    if prompt_tokens is not None:
        usage["prompt_tokens"] = prompt_tokens
    if completion_tokens is not None:
        usage["completion_tokens"] = completion_tokens
    if total_tokens is not None:
        usage["total_tokens"] = total_tokens
    elif prompt_tokens is not None and completion_tokens is not None:
        usage["total_tokens"] = prompt_tokens + completion_tokens
    cached_int = _non_negative_int(cached)
    if cached_int is not None:
        usage["cached_prompt_tokens"] = cached_int
    reasoning_int = _non_negative_int(reasoning)
    if reasoning_int is not None:
        usage["reasoning_tokens"] = reasoning_int


def _finalize_anthropic_totals(state: dict) -> None:
    input_tokens = state.get("anthropic_input")
    if input_tokens is None:
        return
    cache_read = state.get("anthropic_cache_read") or 0
    cache_created = state.get("anthropic_cache_created") or 0
    prompt_tokens = input_tokens + cache_read + cache_created
    usage = state["usage"]
    usage["prompt_tokens"] = prompt_tokens
    completion_tokens = usage.get("completion_tokens")
    if completion_tokens is not None:
        usage["total_tokens"] = prompt_tokens + completion_tokens


class _AuditedSseStream(httpx.AsyncByteStream):
    """Pass through SSE bytes while recording content-free usage once."""

    def __init__(self, inner, *, status_code, is_success, finish_sync, finish_async):
        self._inner = inner
        self._status_code = status_code
        self._is_success = is_success
        self._finish_sync = finish_sync
        self._finish_async = finish_async
        self._buffer = bytearray()
        self._overflow = False
        self._state = {"usage": _empty_usage()}

    def _consume_line(self, raw_line: bytes) -> None:
        try:
            text = raw_line.decode("utf-8", errors="ignore").rstrip("\r")
        except Exception:
            return
        _extract_sse_usage_update(text, self._state)

    def _feed(self, chunk: bytes) -> None:
        for part in chunk.splitlines(keepends=True):
            ends_line = part.endswith(b"\n")
            if self._overflow:
                if ends_line:
                    self._overflow = False
                continue
            if len(self._buffer) + len(part) > _MAX_SSE_LINE_BYTES:
                self._buffer.clear()
                if not ends_line:
                    self._overflow = True
                continue
            self._buffer.extend(part)
            if ends_line:
                self._consume_line(bytes(self._buffer))
                self._buffer.clear()

    def _flush(self) -> None:
        if self._buffer and not self._overflow:
            self._consume_line(bytes(self._buffer))
        self._buffer.clear()
        self._overflow = False

    async def __aiter__(self):
        try:
            async for chunk in self._inner:
                if chunk:
                    self._feed(chunk)
                yield chunk
        except asyncio.CancelledError:
            self._flush()
            self._finish_sync(
                outcome="failed",
                http_status=self._status_code,
                error_type="cancelled",
                usage=self._state["usage"],
            )
            raise
        except BaseException as error:
            self._flush()
            self._finish_sync(
                outcome="failed",
                http_status=self._status_code,
                error_type=type(error).__name__,
                usage=self._state["usage"],
            )
            raise
        self._flush()
        await self._finish_async(
            outcome="succeeded" if self._is_success else "failed",
            http_status=self._status_code,
            error_type=None if self._is_success else f"http_{self._status_code}",
            usage=self._state["usage"],
        )

    async def aclose(self) -> None:
        try:
            await self._inner.aclose()
        finally:
            self._flush()
            self._finish_sync(
                outcome="failed",
                http_status=self._status_code,
                error_type="cancelled",
                usage=self._state["usage"],
            )


class AuditedAskTransport(httpx.AsyncBaseTransport):
    """Record one content-free audit row per physical Ask Memory HTTP attempt."""

    def __init__(
        self,
        store,
        *,
        request_id: str,
        profile_provider,
        inner: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.store = store
        self.request_id = request_id
        self.profile_provider = profile_provider
        self._owns_inner = inner is None
        self.inner = inner or httpx.AsyncHTTPTransport(retries=0, trust_env=False)

    async def handle_async_request(self, request: httpx.Request) -> httpx.Response:
        content = await request.aread()
        profile = self.profile_provider()
        provider_kind = getattr(getattr(profile, "provider_kind", None), "value", None) or str(
            getattr(profile, "provider_kind", None) or "unknown"
        )
        fallback_model = str(getattr(profile, "model", None) or "unknown")
        audit_id = await asyncio.to_thread(
            self.store.start,
            request_id=self.request_id,
            profile_id=str(getattr(profile, "profile_id", None) or "unknown"),
            profile_revision=int(getattr(profile, "revision", None) or 0),
            provider_kind=provider_kind,
            model=_request_model(content, fallback_model),
            request_kind=_request_kind(request),
            prompt_stage="ask_memory",
        )
        finished = False

        def finish_sync(*, outcome, http_status, error_type=None, usage=None):
            nonlocal finished
            if finished:
                return
            finished = True
            fields = usage if usage is not None else _empty_usage()
            try:
                self.store.finish(
                    audit_id,
                    outcome=outcome,
                    http_status=http_status,
                    error_type=error_type,
                    **fields,
                )
            except Exception:
                logger.exception("ask_memory_audit_finish_failed audit_id=%s", audit_id)

        async def finish_async(*, outcome, http_status, error_type=None, usage=None):
            nonlocal finished
            if finished:
                return
            finished = True
            fields = usage if usage is not None else _empty_usage()
            try:
                await asyncio.to_thread(
                    self.store.finish,
                    audit_id,
                    outcome=outcome,
                    http_status=http_status,
                    error_type=error_type,
                    **fields,
                )
            except asyncio.CancelledError:
                try:
                    self.store.finish(
                        audit_id,
                        outcome="failed",
                        http_status=http_status,
                        error_type="cancelled",
                        **fields,
                    )
                except Exception:
                    logger.exception("ask_memory_audit_finish_failed audit_id=%s", audit_id)
                raise
            except Exception:
                logger.exception("ask_memory_audit_finish_failed audit_id=%s", audit_id)

        try:
            response = await self.inner.handle_async_request(request)
        except asyncio.CancelledError:
            finish_sync(outcome="failed", http_status=None, error_type="cancelled")
            raise
        except BaseException as error:
            finish_sync(outcome="failed", http_status=None, error_type=type(error).__name__)
            raise

        content_type = (response.headers.get("content-type") or "").lower()
        is_sse = "text/event-stream" in content_type or (
            _request_is_stream(content) and response.is_success
        )
        if is_sse:
            wrapped = _AuditedSseStream(
                response.stream,
                status_code=response.status_code,
                is_success=response.is_success,
                finish_sync=finish_sync,
                finish_async=finish_async,
            )
            return httpx.Response(
                status_code=response.status_code,
                headers=response.headers,
                stream=wrapped,
                extensions=response.extensions,
            )

        try:
            body = await response.aread()
        except asyncio.CancelledError:
            finish_sync(
                outcome="failed",
                http_status=response.status_code,
                error_type="cancelled",
            )
            raise
        except BaseException as error:
            finish_sync(
                outcome="failed",
                http_status=response.status_code,
                error_type=type(error).__name__,
            )
            raise

        usage = _response_usage(body)
        await finish_async(
            outcome="succeeded" if response.is_success else "failed",
            http_status=response.status_code,
            error_type=None if response.is_success else f"http_{response.status_code}",
            usage=usage,
        )
        return response

    async def aclose(self) -> None:
        if self._owns_inner:
            await self.inner.aclose()


class ScopedAnswerBridge:
    """Expose only bounded, privacy-filtered Hub memory projections to the SDK QA."""

    def __init__(self, console, scope_id, cookie):
        self.console, self.scope_id, self.cookie = console, scope_id, cookie
        self.namespace = f"cmh:{console.access.instance_id}:{scope_id}"

    async def search_memories(self, question, *, user_id, agent_id, limit):
        if user_id != self.namespace or agent_id != "*":
            raise MemoryAnswerError("memory_answer_generation_not_authorized")
        result = await self.console.read(
            "memory-search",
            SearchRequest(scope_id=self.scope_id, query=question, limit=min(limit, 6)),
            session_credential=self.cookie,
        )
        return tuple(SimpleNamespace(memory_id=item["record_id"]) for item in result["items"])

    async def get_sdk_memory(self, memory_id):
        try:
            result = await self.console.read(
                "memory-get",
                GetRequest(scope_id=self.scope_id, record_id=memory_id),
                session_credential=self.cookie,
            )
        except AccessError as error:
            if error.code == "record_not_found":
                return None
            raise
        item = result["items"][0]
        return HySdkMemoryRecord(
            memory_id=item["record_id"],
            content=item["content"],
            layer=item["layer"] or "unknown",
            status="active",
            is_latest=True,
            user_id=self.namespace,
            agent_id=item["agent_id"],
            session_id=item["session_id"],
            source=item["source"],
            source_raw_ids=tuple(item["source_raw_ids"]),
            memory_at=item["memory_at"],
        )


class ConsoleQuestions:
    def __init__(self, core, console):
        self.core, self.console = core, console
        self.slots = asyncio.Semaphore(2)
        self.transport = None  # Explicit injection for isolated HTTP contract tests.

    async def answer(self, request, cookie):
        await self.console.require_scope(request.scope_id)
        privacy = self.console.request_privacy(cookie)
        try:
            if (
                privacy.protect({"question": request.question}).value["question"]
                != request.question
            ):
                raise AccessError("query_requires_refiltering", 422)
        except PrivacyError:
            raise AccessError("query_requires_refiltering", 422) from None
        try:
            await asyncio.wait_for(self.slots.acquire(), timeout=0.1)
        except TimeoutError:
            raise AccessError("read_busy", 503) from None
        try:
            async with self.core.state.cmh_sdk_admission.operation():
                await run_in_threadpool(self.core.state.cmh_governance.require_ready)
                return await self._answer(request, cookie, privacy)
        except AccessError:
            raise
        except MemoryAnswerError as error:
            known = {
                "memory_answer_model_unavailable",
                "memory_answer_model_failed",
                "memory_answer_model_secret_unavailable",
                "memory_answer_invalid_model_output",
                "memory_answer_invalid_citation",
                "memory_answer_context_changed",
                "memory_answer_generation_not_authorized",
            }
            code = str(error) if str(error) in known else "memory_answer_failed"
            raise AccessError(code, 503) from None
        except Exception:
            raise AccessError("memory_answer_failed", 503) from None
        finally:
            self.slots.release()

    async def _answer(self, request, cookie, privacy):
        bridge = ScopedAnswerBridge(self.console, request.scope_id, cookie)
        profiles = _model_profile_store(self.core)
        active_profile = {"profile": None}

        async def authorize(profile, question, grounding):
            active_profile["profile"] = profile

            async def recheck():
                await self.console.require_scope(request.scope_id)
                await run_in_threadpool(self.core.state.cmh_governance.require_ready)
                identity = await run_in_threadpool(profiles.active_identity)
                if identity != (profile.profile_id, profile.revision):
                    raise MemoryAnswerError("memory_answer_generation_not_authorized")
                for memory in grounding:
                    current = await bridge.get_sdk_memory(memory.memory_id)
                    if (
                        current is None
                        or SdkAskMemory(
                            memory_id=current.memory_id,
                            content=current.content,
                            layer=current.layer,
                            status=current.status,
                            source=current.source,
                            gmt_created=current.gmt_created,
                        )
                        != memory
                    ):
                        raise MemoryAnswerError("memory_answer_context_changed")

            await recheck()
            return recheck

        audit_store = getattr(self.core.state, "model_request_audit_store", None)
        transport = (
            AuditedAskTransport(
                audit_store,
                request_id=f"cmh:ask:{uuid4()}",
                profile_provider=lambda: active_profile["profile"],
                inner=self.transport,
            )
            if audit_store is not None
            else self.transport
        )
        answerer = SdkMemoryAnswerer(
            bridge=bridge,
            profiles=profiles,
            secrets=_secret_store(self.core),
            authorize_generation=authorize,
            transport=transport,
        )
        result = await answerer.answer(request.question, user_id=bridge.namespace)
        value = result.model_dump(mode="json")
        if len(json.dumps(value, ensure_ascii=False).encode()) > READ_RESPONSE_BYTES:
            raise AccessError("read_response_too_large", 503)
        normalized = _normalize_text(value)
        if privacy.protect(normalized).value != normalized:
            raise MemoryAnswerError("memory_answer_invalid_model_output")
        return value


def console_question_routes(questions):
    async def prepare(request):
        require_admin(request)
        body = await read_body(request, AskRequest)
        try:
            await questions.console.require_scope(body.scope_id)
        except AccessError:
            raise
        except Exception:
            raise AccessError("console_unavailable", 503) from None
        return body, request.cookies.get("cmh_session", "")

    async def ask(request):
        body, cookie = await prepare(request)
        return response(await questions.answer(body, cookie))

    async def ask_stream(request):
        body, cookie = await prepare(request)

        async def events():
            try:
                result = await questions.answer(body, cookie)
                # Only expose a validated final answer and citations, including
                # for providers whose token stream cannot validate citations yet.
                yield "".join(
                    (
                        _sse({"type": "recall", "memories": result["memories"]}),
                        _sse({"type": "delta", "text": result["answer"]}),
                        _sse({"type": "final", **result}),
                    )
                )
            except AccessError as error:
                yield _sse({"type": "error", "code": error.code})

        return StreamingResponse(
            events(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"},
        )

    return [
        Route("/hub/v1/console/ask", ask, methods=["POST"]),
        Route("/hub/v1/console/ask-stream", ask_stream, methods=["POST"]),
    ]
