"""Conservative interpretation of direct, single-statement user decisions."""

import hashlib
import json
import re
from collections import defaultdict
from dataclasses import dataclass

# Only an entire short message can declare a choice. Never parse an assistant
# reply, quoted examples, questions, compound statements, or cut-off excerpts.
_DECLARATION = re.compile(
    r"(?P<label>决定|已确认|确认|纠正|更正|decision|correction)\s*:\s*"
    r"(?P<body>[^\n\r。;!?？！…`<>「」“”\"']{1,180}?)\s*[。.]?",
    re.IGNORECASE,
)
_CHOICE = re.compile(r"([\w ./+-]{1,64}?)\s*(?:=|改为|设为|采用|使用)\s*([^=]{1,100})")
_SUPPORT = re.compile(r"(支持|不再支持|不支持)\s*([\w .+-]{1,64})")


@dataclass(frozen=True)
class Decision:
    topic: str
    value: str
    correction: bool


def decision(text: str) -> Decision | None:
    match = _DECLARATION.fullmatch(text)
    if not match:
        return None
    body = match["body"]
    # The privacy filter normalizes an ellipsis to three ASCII dots. A
    # sentence boundary is ambiguous too, but dots inside versions are fine.
    if ".." in text or re.search(r"\.\s", body):
        return None
    support = _SUPPORT.fullmatch(body)
    if support:
        topic = "支持 " + support[2].strip()
        value = "是" if support[1] == "支持" else "否"
    elif choice := _CHOICE.fullmatch(body):
        topic, value = (v.strip() for v in choice.groups())
    else:
        return None
    if not topic.strip() or not value or any(c in value for c in ",，:"):
        return None
    return Decision(
        topic.casefold(), value, match["label"].casefold() in {"纠正", "更正", "correction"}
    )


def conflict_fingerprint(entries: list[tuple[str, int, str, bool]]) -> str:
    """Deterministic digest over visible (record_id, revision, value, correction) tuples."""
    canonical = json.dumps(sorted(entries), ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def is_disputed_group(choices: list[Decision]) -> bool:
    """True when ADR-0083 marks this topic's choices as unresolved competition."""
    corrections = {choice.value for choice in choices if choice.correction}
    return len(corrections or {choice.value for choice in choices}) > 1


@dataclass(frozen=True)
class Resolution:
    topic: str
    revision: int
    action: str  # "adopt" | "correct" | "ignore"
    selected_record_id: str | None
    resolved_value: str | None
    evidence_fingerprint: str


@dataclass(frozen=True)
class Review:
    notice: str
    replaced: bool = False


def review_decisions(
    requests: dict[int, str],
    *,
    record_ids: dict[int, str] | None = None,
    resolutions: dict[str, Resolution] | None = None,
) -> dict[int, Review]:
    """Resolve only within this request's verified, current project candidates."""
    topics = defaultdict(list)
    for position, text in requests.items():
        if choice := decision(text):
            topics[choice.topic].append((position, choice))
    reviews = {}
    for topic, group in topics.items():
        resolved = resolutions.get(topic) if resolutions else None
        if resolved is not None:
            if resolved.action == "ignore":
                continue
            if resolved.action == "adopt" and resolved.selected_record_id:
                for position, _ in group:
                    rec_id = record_ids.get(position) if record_ids else None
                    if rec_id == resolved.selected_record_id:
                        reviews[position] = Review(
                            f"管理员已确认决定（已采纳）:{topic}={resolved.resolved_value}"
                        )
                    else:
                        reviews[position] = Review(
                            "此决定已有管理员裁决，旧值不再作为当前依据。", replaced=True
                        )
                continue
            if resolved.action == "correct" and resolved.resolved_value:
                newest_pos = max(position for position, _ in group)
                for position, _ in group:
                    if position == newest_pos:
                        reviews[position] = Review(
                            f"管理员已更正确认:{topic}={resolved.resolved_value}"
                        )
                    else:
                        reviews[position] = Review(
                            "此决定已有管理员裁决，旧值不再作为当前依据。", replaced=True
                        )
                continue
        corrections = {choice.value for _, choice in group if choice.correction}
        disputed = len(corrections or {choice.value for _, choice in group}) > 1
        for position, choice in group:
            if disputed:
                reviews[position] = Review("决定冲突（待确认）:同一事项存在不同取值。")
            elif choice.correction:
                reviews[position] = Review("用户明确更正（当前候选范围）")
            elif corrections and choice.value not in corrections:
                reviews[position] = Review(
                    "此决定已有明确更正，旧值不再作为当前依据。", replaced=True
                )
    return reviews
