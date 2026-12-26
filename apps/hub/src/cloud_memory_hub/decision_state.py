"""Conservative interpretation of direct, single-statement user decisions."""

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


@dataclass(frozen=True)
class Review:
    notice: str
    replaced: bool = False


def review_decisions(requests: dict[int, str]) -> dict[int, Review]:
    """Resolve only within this request's verified, current project candidates."""
    topics = defaultdict(list)
    for position, text in requests.items():
        if choice := decision(text):
            topics[choice.topic].append((position, choice))
    reviews = {}
    for group in topics.values():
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
