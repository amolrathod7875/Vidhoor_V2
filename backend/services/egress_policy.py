"""One decision point for data leaving the backend.

Callers state the destination and the sensitivity of the data. Anything that needs the
owner's approval is denied until the matching setting is enabled. Embeddings, reranking
and Qdrant run locally and are not covered here.
"""

from __future__ import annotations

from enum import Enum
import os
import re
from typing import Any

from pii_patterns import direct_spans, merge_spans


class Destination(str, Enum):
    LLM = "llm"
    OCR = "ocr"
    SEARCH = "search"
    EMAIL = "email"


class DataClass(str, Enum):
    MASKED_CHAT = "masked_chat"
    # Uploaded documents, case facts and anything derived from them, even when masked.
    CONFIDENTIAL = "confidential"


class EgressDenied(RuntimeError):
    """Policy does not permit this outbound transfer."""


# Setting and default. A setting never enables more than its own row.
_RULES: dict[tuple[Destination, DataClass], tuple[str, bool]] = {
    (Destination.LLM, DataClass.MASKED_CHAT): ("EGRESS_LLM_ENABLED", True),
    (Destination.LLM, DataClass.CONFIDENTIAL): ("EGRESS_LLM_CONFIDENTIAL_APPROVED", False),
    (Destination.OCR, DataClass.CONFIDENTIAL): ("EGRESS_OCR_CONFIDENTIAL_APPROVED", False),
    (Destination.SEARCH, DataClass.MASKED_CHAT): ("ENABLE_INDIAN_KANOON_LINKS", False),
    (Destination.EMAIL, DataClass.CONFIDENTIAL): ("EGRESS_EMAIL_APPROVED", False),
}


def _enabled(setting: str, default: bool) -> bool:
    value = os.getenv(setting, "").strip().lower()
    return default if not value else value in {"1", "true", "yes"}


def is_allowed(destination: Destination, data_class: DataClass, *, temporary: bool = False) -> bool:
    rule = _RULES.get((destination, data_class))
    if rule is None:
        return False
    # Temporary mode keeps to the LLM. Files, searches and email leave a trace elsewhere.
    if temporary and destination is not Destination.LLM:
        return False
    if destination is Destination.LLM and not _enabled(*_RULES[(Destination.LLM, DataClass.MASKED_CHAT)]):
        return False
    return _enabled(*rule)


def require(destination: Destination, data_class: DataClass, *, temporary: bool = False) -> None:
    if not is_allowed(destination, data_class, temporary=temporary):
        raise EgressDenied(f"{destination.value} processing of {data_class.value} data is not approved")


def scrub(text: str) -> str:
    """Remove direct identifiers that reached the boundary unmasked."""
    for span in reversed(merge_spans(list(direct_spans(text)))):
        text = text[: span.start] + "[withheld identifier]" + text[span.end :]
    return text


def guard_chat_model(model: Any, *, completion_budget: int | None = None) -> Any:
    """Check policy and scrub every message immediately before the provider call."""
    from langchain_core.runnables import RunnableLambda
    from langchain_core.runnables.base import coerce_to_runnable
    from services.llm_gateway import invoke_groq

    client = coerce_to_runnable(model)

    def outbound(prompt: Any, config) -> Any:
        require(Destination.LLM, DataClass.MASKED_CHAT)
        messages = prompt.to_messages()
        cleaned = [message.copy(update={"content": scrub(str(message.content))}) for message in messages]
        return invoke_groq(client, cleaned, config=config, budget=completion_budget)

    return RunnableLambda(outbound)


_ACTS = {
    "Bharatiya Nyaya Sanhita": r"\bbns\b|bharatiya nyaya sanhita",
    "Bharatiya Nagarik Suraksha Sanhita": r"\bbnss\b|bharatiya nagarik suraksha sanhita",
    "Bharatiya Sakshya Adhiniyam": r"\bbsa\b|bharatiya sakshya adhiniyam",
    "Indian Penal Code": r"\bipc\b|indian penal code",
    "Code of Criminal Procedure": r"\bcrpc\b|code of criminal procedure",
    "Constitution of India": r"\bconstitution\b",
    "Information Technology Act": r"\bit act\b|information technology act",
}
_TOPICS = (
    "anticipatory bail", "bail", "remand", "quashing", "maintenance", "divorce", "dowry", "domestic violence", "cruelty",
    "rape", "sexual assault", "sexual harassment", "harassment", "pocso", "child abuse", "murder", "culpable homicide", "assault",
    "kidnapping", "abduction", "theft", "robbery", "extortion", "cheating", "fraud", "forgery", "defamation",
    "cheque bounce", "negligence", "consumer", "eviction", "cyber crime", "supreme court", "high court",
)


def public_search_query(text: str) -> str | None:
    """Build a search from fixed legal vocabulary and section numbers only.

    Words the user typed are never copied, so names and facts cannot reach the provider.
    """
    lowered = " ".join(text.lower().split())
    acts = [name for name, pattern in _ACTS.items() if re.search(pattern, lowered)]
    sections = re.findall(r"\b(section|article)\s+(\d{1,3}[a-z]?)(?![\w/-])", lowered)
    topics: list[str] = []
    for topic in _TOPICS:
        if re.search(rf"\b{topic}\b", lowered) and not any(topic in chosen for chosen in topics):
            topics.append(topic)
    if not (acts or topics):
        return None
    references = [f"{kind} {number.upper()}" for kind, number in sections] if acts else []
    return " ".join(dict.fromkeys([*acts, *references, *topics]))
