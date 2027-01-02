"""Isolated, lazy Redis roles. Callers inject clients for offline verification."""

from dataclasses import dataclass
from functools import lru_cache
from importlib import import_module
import os
from urllib.parse import urlsplit


@dataclass(frozen=True)
class RedisRoles:
    cache: str | None = None
    coordination: str | None = None
    broker: str | None = None

    @classmethod
    def from_environment(cls) -> "RedisRoles":
        roles = cls(*(os.getenv(f"VIDHOOR_REDIS_{role}_URL") or None for role in ("CACHE", "COORDINATION", "BROKER")))
        addresses = set()
        for url in (roles.cache, roles.coordination, roles.broker):
            if url is None:
                continue
            try:
                parsed = urlsplit(url)
                address = (parsed.hostname, parsed.port or 6379)
            except ValueError:
                raise ValueError("Invalid Redis role address") from None
            if (
                parsed.scheme not in {"redis", "rediss"} or not parsed.hostname or not parsed.password
                or parsed.query or parsed.fragment or parsed.path not in {"", "/", "/0"}
            ):
                raise ValueError("Redis roles require authenticated endpoints on database zero")
            if address in addresses:
                raise ValueError("Redis roles must use separate server endpoints")
            addresses.add(address)
        return roles


@lru_cache(maxsize=3)
def redis_client(url: str):
    """Create a bounded redis-py client, without opening a socket until used."""
    redis = import_module("redis")
    return redis.Redis.from_url(
        url,
        socket_timeout=2,
        socket_connect_timeout=2,
        max_connections=8,
        decode_responses=True,
    )
