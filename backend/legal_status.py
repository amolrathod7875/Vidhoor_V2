"""Shared outcomes for citation-grounded legal processing."""

from typing import Literal

LegalStatus = Literal["grounded", "insufficient_evidence", "retrieval_unavailable", "verification_unavailable"]

INSUFFICIENT_EVIDENCE = (
    "I could not verify an answer from the available legal sources. "
    "Please provide the Act and section or article, if known."
)
RETRIEVAL_UNAVAILABLE = (
    "The legal source index is temporarily unavailable. "
    "Please try again before relying on a legal answer."
)
VERIFICATION_UNAVAILABLE = (
    "Legal answer verification could not be completed. Please try again."
)


class RetrievalUnavailable(RuntimeError):
    """The legal index could not complete a retrieval request."""
