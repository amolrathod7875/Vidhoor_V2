"""One-time approvals bound to an exact action, recipient and content version.

Prepared for draft email delivery. Records are held in memory, which suits the single API
replica in the current deployment profile. A restart invalidates outstanding approvals.
"""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import hmac
import json
import secrets
from threading import Lock
import time
from typing import Callable


class ApprovalError(PermissionError):
    """The approval is missing, expired, already used or for something else."""


@dataclass(frozen=True)
class Approval:
    approval_id: str
    expires_at: float


def _fingerprint(subject: str, action: str, resource_id: str, recipient: str, content: str) -> bytes:
    fields = [subject, action, resource_id, recipient.strip().casefold(), content]
    return hashlib.sha256(json.dumps(fields).encode("utf-8")).digest()


class ApprovalRegistry:
    def __init__(self, ttl_seconds: int = 600, clock: Callable[[], float] = time.time) -> None:
        self._ttl = ttl_seconds
        self._clock = clock
        self._lock = Lock()
        self._pending: dict[str, tuple[bytes, float]] = {}

    def issue(self, *, subject: str, action: str, resource_id: str, recipient: str, content: str) -> Approval:
        now = self._clock()
        approval = Approval(secrets.token_urlsafe(32), now + self._ttl)
        with self._lock:
            self._pending = {key: item for key, item in self._pending.items() if item[1] > now}
            self._pending[approval.approval_id] = (
                _fingerprint(subject, action, resource_id, recipient, content), approval.expires_at,
            )
        return approval

    def consume(
        self, approval_id: str, *, subject: str, action: str, resource_id: str, recipient: str, content: str
    ) -> None:
        """Use an approval once. Any mismatch also invalidates it."""
        with self._lock:
            fingerprint, expires_at = self._pending.pop(approval_id, (b"", 0.0))
        expected = _fingerprint(subject, action, resource_id, recipient, content)
        if expires_at <= self._clock() or not hmac.compare_digest(fingerprint, expected):
            raise ApprovalError("This action needs a new approval")
