"""Revocable conversation snapshots behind random links."""

from __future__ import annotations

from dataclasses import dataclass
import hashlib
import secrets
from threading import Lock
import time
from typing import Any, Callable, Protocol

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pii_vault import PIIVault


@dataclass(frozen=True)
class Snapshot:
    token_hash: str
    owner_id: str
    title: str
    messages: tuple[dict[str, str], ...]
    expires_at: float
    session_id: str | None = None


class SnapshotStore(Protocol):
    def add(self, snapshot: Snapshot) -> None: ...
    def get(self, token_hash: str) -> Snapshot | None: ...
    def delete(self, owner_id: str, token_hash: str) -> bool: ...


class MemorySnapshotStore:
    def __init__(self) -> None:
        self._lock = Lock()
        self._items: dict[str, Snapshot] = {}

    def add(self, snapshot: Snapshot) -> None:
        with self._lock:
            self._items[snapshot.token_hash] = snapshot

    def get(self, token_hash: str) -> Snapshot | None:
        with self._lock:
            return self._items.get(token_hash)

    def delete(self, owner_id: str, token_hash: str) -> bool:
        with self._lock:
            item = self._items.get(token_hash)
            if item is None or item.owner_id != owner_id:
                return False
            del self._items[token_hash]
            return True


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def preview(title: str, messages: list[dict[str, Any]], vault: PIIVault) -> tuple[str, tuple[dict[str, str], ...]]:
    """Return exactly what a recipient would see: masked text and no internal fields."""
    context = vault.context()
    visible = tuple(
        {
            "role": str(item["role"]),
            "content": context.mask(str(item["content"])),
            "created_at": str(item.get("created_at") or ""),
        }
        for item in messages
    )
    return context.mask(title), visible


SHARE_TTL_SECONDS = 7 * 86400


class ShareService:
    def __init__(self, store: SnapshotStore, clock: Callable[[], float] = time.time) -> None:
        self._store = store
        self._clock = clock

    def publish(
        self, owner_id: str, title: str, messages: tuple[dict[str, str], ...],
        ttl_seconds: int = SHARE_TTL_SECONDS, *, session_id: str | None = None,
    ) -> str:
        """Store an approved preview. Only the returned token opens it; the token is not stored."""
        token = secrets.token_urlsafe(32)
        self._store.add(Snapshot(
            _hash(token), owner_id, title, tuple(dict(item) for item in messages), self._clock() + ttl_seconds, session_id,
        ))
        return token

    def open(self, token: str) -> dict[str, Any] | None:
        snapshot = self._store.get(_hash(token))
        if snapshot is None or snapshot.expires_at <= self._clock():
            return None
        return {"title": snapshot.title, "messages": [dict(item) for item in snapshot.messages], "expires_at": snapshot.expires_at}

    def revoke(self, owner_id: str, token: str) -> bool:
        return self._store.delete(owner_id, _hash(token))
