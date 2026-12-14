"""Bounded views of already authorized excerpts. No storage or model calls."""

import re

_STATUS_QUERY = re.compile(
    r"(?:(?:请|帮我)?(?:总结一下|总结|看看|查看|梳理一下|梳理)?(?:当前|这个|本|现在)?项目(?:的|现在|目前)?"
    r"(?:进展|进度|状态|近况|到哪了|到哪一步了|下一步)(?:如何|怎么样|是什么|怎么做|怎么开发)?"
    r"|下一步(?:这个|本)?项目(?:应该|该)?怎么(?:做|开发|推进)"
    r"|(?:show (?:me )?)?(?:the )?project (?:status|progress|update))[?!.。]*"
)
_PROGRESS_FIELD = re.compile(
    r"(?:^|(?<=[。;！？!?])\s*|\s+)(?:\*\*)?"
    r"(已完成|进展|当前进展|阻塞|阻塞项|卡点|下一步|待办)\s*:(?:\*\*)?\s*"
)
_LABELS = {"阻塞项": "阻塞", "卡点": "阻塞", "当前进展": "进展", "待办": "下一步"}


def is_status_query(query: str) -> bool:
    """The caller already applies NFKC and case folding."""
    return bool(_STATUS_QUERY.fullmatch(" ".join(query.split())))


def _progress(text: str) -> list[str]:
    """Keep unlabelled text intact and never turn a prediction into a completion."""
    fields = _PROGRESS_FIELD.split(text)
    lines = ["最近进展:" + fields[0].strip()] if fields[0].strip() else []
    for label, value in zip(fields[1::2], fields[2::2], strict=True):
        if value.strip():
            lines.append(f"{_LABELS.get(label, label)}:{value.strip()}")
    return lines or ["最近进展:" + text]


def project_status(request: str | None, answer: str | None) -> str:
    lines = ["项目近况（会话摘录）"]
    if request:
        goal = re.fullmatch(r"(?:当前)?目标\s*:\s*(.+)", request)
        lines.append("目标:" + goal[1] if goal else "最近请求:" + request)
    if answer:
        lines.extend(_progress(answer))
    else:
        lines.append("状态:未见本轮回复")
    return "\n".join(lines)
