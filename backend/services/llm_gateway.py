"""Shared free-tier LLM admission and usage accounting."""

from collections.abc import Mapping
from dataclasses import dataclass
import os
import re
from uuid import uuid4

from services.redis_roles import RedisRoles, redis_client


class QuotaUnavailable(RuntimeError):
    pass


class QuotaExceeded(RuntimeError):
    pass


# Count both the previous and current bucket. The overlap is conservative for any
# rolling minute/day and uses the same Redis clock across all callers.
_RESERVE = """
local time = tonumber(redis.call('TIME')[1])
local windows = {60,86400}
local buckets = {}
local cost = tonumber(ARGV[1])
if redis.call('EXISTS', KEYS[2]) == 1 then return 0 end
for i, interval in ipairs(windows) do
    local stamp = math.floor(time / interval)
    local base = KEYS[1] .. ':' .. interval .. ':'
    local current = base .. stamp
    local previous = base .. (stamp - 1)
    local requests = (tonumber(redis.call('HGET', current, 'requests')) or 0)
        + (tonumber(redis.call('HGET', previous, 'requests')) or 0)
    local tokens = (tonumber(redis.call('HGET', current, 'tokens')) or 0)
        + (tonumber(redis.call('HGET', previous, 'tokens')) or 0)
    if requests + 1 > tonumber(ARGV[i * 2]) or tokens + cost > tonumber(ARGV[i * 2 + 1])
        then return 0 end
    buckets[i] = current
end
for i, interval in ipairs(windows) do
    redis.call('HINCRBY', buckets[i], 'requests', 1)
    redis.call('HINCRBY', buckets[i], 'tokens', cost)
    redis.call('EXPIRE', buckets[i], interval * 2)
end
redis.call('SET', KEYS[2], cjson.encode({cost, buckets[1], buckets[2]}), 'EX', 172800)
return 1
"""

_SETTLE = """
local record = redis.call('GET', KEYS[1])
if not record then return 0 end
local reservation = cjson.decode(record)
local delta = tonumber(ARGV[1]) - reservation[1]
for i = 2,3 do
    if redis.call('EXISTS', reservation[i]) == 1 then
        redis.call('HINCRBY', reservation[i], 'tokens', delta)
    end
end
redis.call('DEL', KEYS[1])
return 1
"""


@dataclass(frozen=True)
class QuotaLimits:
    requests_per_minute: int
    tokens_per_minute: int
    requests_per_day: int
    tokens_per_day: int


class RedisAdmission:
    def __init__(self, client, scope: str, limits: QuotaLimits):
        if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", scope) or min(vars(limits).values()) <= 0:
            raise ValueError("Invalid LLM quota scope or limits")
        self._client = client
        self._key = f"vidhoor:llm:{scope}"
        self._limits = limits

    def reserve(self, tokens: int) -> str:
        if tokens <= 0:
            raise ValueError("A positive token estimate is required")
        reservation = f"{self._key}:reservation:{uuid4().hex}"
        limits = self._limits
        try:
            accepted = self._client.eval(
                _RESERVE, 2, self._key, reservation, tokens,
                limits.requests_per_minute, limits.tokens_per_minute,
                limits.requests_per_day, limits.tokens_per_day,
            )
        except Exception:
            raise QuotaUnavailable("Shared LLM quota service is unavailable") from None
        if accepted != 1:
            raise QuotaExceeded("Authorized LLM quota is exhausted")
        return reservation

    def settle(self, reservation: str, tokens: int) -> None:
        if not reservation.startswith(f"{self._key}:reservation:") or tokens <= 0:
            raise ValueError("Invalid LLM usage reconciliation")
        self._client.eval(_SETTLE, 1, reservation, tokens)


def completion_limit() -> int:
    try:
        limit = int(os.getenv("GROQ_COMPLETION_TOKEN_BUDGET") or "0")
    except ValueError:
        limit = 0
    if limit <= 0:
        raise QuotaUnavailable("Authorized completion budget is unavailable")
    return limit


def groq_admission() -> RedisAdmission:
    if os.getenv("GROQ_FREE_PLAN_APPROVED", "").lower() != "true":
        raise QuotaUnavailable("Groq free-tier authorization is unavailable")
    try:
        role = RedisRoles.from_environment().coordination
        if not role:
            raise ValueError("No coordination endpoint")
        limits = QuotaLimits(*(int(os.environ[f"GROQ_QUOTA_{key}"]) for key in ("RPM", "TPM", "RPD", "TPD")))
        return RedisAdmission(redis_client(role), os.environ["GROQ_QUOTA_SCOPE"], limits)
    except (ImportError, KeyError, ValueError):
        raise QuotaUnavailable("Authorized shared LLM quota is unavailable") from None


def invoke_groq(model, messages, config=None, *, budget: int | None = None):
    admission = groq_admission()
    authorized = completion_limit()
    if budget is not None and budget != authorized:
        raise QuotaUnavailable("Completion budget changed; restart the model adapter")
    budget = authorized
    # UTF-8 bytes conservatively estimate typed message tokens. Include framing.
    reservation = admission.reserve(budget + 32 + sum(32 + len(message.content.encode()) for message in messages))
    response = model.invoke(messages, config=config)
    usage = getattr(response, "usage_metadata", None) or {}
    actual = usage.get("total_tokens") if isinstance(usage, Mapping) else None
    if actual is None:
        metadata = getattr(response, "response_metadata", None)
        tokens = metadata.get("token_usage") if isinstance(metadata, Mapping) else None
        actual = tokens.get("total_tokens") if isinstance(tokens, Mapping) else None
    if type(actual) is int and actual > 0:
        try:
            admission.settle(reservation, actual)
        except Exception:
            # A failed reconciliation leaves the conservative reservation charged.
            pass
    return response
