"""Request-scoped PII masking and validated restoration."""

from __future__ import annotations

import logging
import re

import pii_patterns
from pii_patterns import Span, merge_spans

logger = logging.getLogger(__name__)

ENTITY_TYPES = (
    "PERSON", "EMAIL_ADDRESS", "PHONE_NUMBER", "IN_AADHAAR", "IN_PAN", "UPI_ID", "GSTIN",
    "VEHICLE_NUMBER", "DRIVING_LICENCE", "IFSC", "VOTER_ID", "PASSPORT", "BANK_ACCOUNT",
    "REFERENCE_NUMBER", "ADDRESS",
)
_TYPE = "|".join(name.replace("_", r"[\s_\\-]*") for name in ENTITY_TYPES)
# Anything that is, or resembles, a placeholder. Case, spacing, bracket and escape
# changes are included so an altered token is noticed and never guessed.
_TOKEN_LIKE = re.compile(
    rf"<[A-Z][A-Z0-9_]*_\d+>"
    rf"|(?i:(?:<|&lt;|\[|\{{)\s*\\?/?\s*(?:{_TYPE})[\s_\\-]*\d+\s*\\?(?:>|&gt;|\]|\}}))"
    rf"|(?<![A-Za-z0-9_])(?:{'|'.join(ENTITY_TYPES)})\\?_\d+(?![A-Za-z0-9_])"
)


class UnresolvedPlaceholderError(ValueError):
    """Generated text refers to an identity this request cannot verify."""


class PIIContext:
    """One entity registry for every input and output of a single request."""

    def __init__(self, vault: PIIVault) -> None:
        self._vault = vault
        self._values: dict[str, str] = {}
        self._tokens: dict[tuple[str, str], str] = {}
        self._counts: dict[str, int] = {}
        self._unresolved = 0

    @property
    def mapping(self) -> dict[str, str]:
        return dict(self._values)

    def mask(self, text: str | None) -> str:
        """Mask untrusted input. Placeholders it already contains are never trusted."""
        if not text:
            return ""
        aliases: dict[str, str] = {}

        def rename(match: re.Match[str]) -> str:
            # Keep identities from an earlier request distinguishable but unrestorable.
            token = match.group()
            if token not in aliases:
                aliases[token] = f"[unresolved identity {_letters(self._unresolved)}]"
                self._unresolved += 1
            return aliases[token]

        return self._mask_plain(_TOKEN_LIKE.sub(rename, text))

    def mask_generated(self, text: str | None) -> str:
        """Mask identifiers that surfaced in model output, keeping this request's tokens."""
        if not text:
            return ""
        self.validate(text)
        pieces = re.split(r"(<[A-Z][A-Z0-9_]*_\d+>)", text)
        return "".join(piece if piece in self._values else self._mask_plain(piece) for piece in pieces)

    def validate(self, text: str) -> None:
        if any(match.group() not in self._values for match in _TOKEN_LIKE.finditer(text)):
            raise UnresolvedPlaceholderError("Generated text contains an unverified placeholder")

    def restore(self, text: str | None) -> str:
        """Restore this request's identities, or fail without guessing."""
        if not text:
            return ""
        self.validate(text)
        return _TOKEN_LIKE.sub(lambda match: self._values[match.group()], text)

    def _mask_plain(self, text: str) -> str:
        if not text.strip():
            return text
        known = [value for token, value in self._values.items() if token.startswith("<PERSON_")]
        spans = self._vault.detect(text, known)
        names = [text[item.start : item.end] for item in spans if item.entity_type == "PERSON"]
        spans = merge_spans([*spans, *pii_patterns.repeated_name_spans(text, names)])

        output: list[str] = []
        position = 0
        for span in spans:
            value = text[span.start : span.end]
            output += [text[position : span.start], self._token(span.entity_type, value)]
            position = span.end
        return "".join([*output, text[position:]])

    def _token(self, entity_type: str, value: str) -> str:
        key = (entity_type, " ".join(value.split()).casefold())
        if key not in self._tokens:
            self._counts[entity_type] = self._counts.get(entity_type, 0) + 1
            token = f"<{entity_type}_{self._counts[entity_type]}>"
            self._tokens[key] = token
            self._values[token] = value
        return self._tokens[key]


def _letters(index: int) -> str:
    label = ""
    index += 1
    while index:
        index, digit = divmod(index - 1, 26)
        label = chr(65 + digit) + label
    return label


class PIIVault:
    """Shared, stateless detectors. Identities live only in a request's PIIContext."""

    def __init__(self) -> None:
        self._analyzer = None
        self._init_presidio()

    @property
    def detection_ready(self) -> bool:
        """False when only the local rules are available."""
        return self._analyzer is not None

    def _init_presidio(self) -> None:
        try:
            from presidio_analyzer import AnalyzerEngine

            self._analyzer = AnalyzerEngine()
        except Exception as exc:
            logger.warning("Presidio is unavailable; only local rules are active (%s)", type(exc).__name__)

    def context(self) -> PIIContext:
        return PIIContext(self)

    def detect(self, text: str, known_names: list[str] = ()) -> list[Span]:
        return merge_spans([
            *pii_patterns.direct_spans(text),
            *pii_patterns.contextual_spans(text),
            *pii_patterns.name_spans(text),
            *pii_patterns.repeated_name_spans(text, list(known_names)),
            *self._presidio_spans(text),
        ])

    def _presidio_spans(self, text: str) -> list[Span]:
        if self._analyzer is None:
            return []
        # A failure here must reach the caller. Silently degrading would send names out.
        # Only names are requested: the email recognizer downloads a domain list when used.
        text = pii_patterns.recase_capitals(text)
        results = self._analyzer.analyze(text=text, language="en", entities=["PERSON"])
        spans = []
        for item in results:
            trimmed = pii_patterns.trim_name(text, item.start, item.end)
            if trimmed and pii_patterns.is_name_phrase(text[slice(*trimmed)]):
                spans.append(Span(*trimmed, "PERSON"))
        return spans
