"""Bounded, owner-scoped conversation context for drafting."""

import json
from collections.abc import Callable


def masked_recent_user_context(
    repository,
    mask: Callable[[str], str],
    owner: str,
    session: str,
    *,
    max_chars: int = 6000,
    limit: int = 8,
) -> str:
    if not 1 <= limit <= 50 or max_chars < 2:
        raise ValueError("Invalid context budget")
    selected = []
    used = 2
    for text in repository.recent_user_messages(owner, session, limit):
        if not text.strip():
            continue
        if len(text) > max_chars:
            break
        item = json.dumps(mask(text), ensure_ascii=False)
        size = len(item) + bool(selected)
        if used + size > max_chars:
            break
        selected.append(item)
        used += size
    return "[" + ",".join(reversed(selected)) + "]"
