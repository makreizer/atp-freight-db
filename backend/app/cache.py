import hashlib
import json
from typing import Any, Optional

import redis
from redis.exceptions import RedisError

from app.config import settings

DEFAULT_CACHE_TTL = 300

redis_client = redis.Redis(
    host=settings.redis_host,
    port=settings.redis_port,
    db=0,
    decode_responses=True,
    socket_connect_timeout=2,
    socket_timeout=2,
)


def build_cache_key(prefix: str, params: dict[str, Any]) -> str:
    serialized = json.dumps(params, sort_keys=True, default=str, ensure_ascii=False)
    digest = hashlib.sha256(serialized.encode("utf-8")).hexdigest()[:16]
    return f"atp:{prefix}:{digest}"


def cache_get(key: str) -> Optional[Any]:
    try:
        raw = redis_client.get(key)
        return json.loads(raw) if raw is not None else None
    except (RedisError, json.JSONDecodeError):
        return None


def cache_set(key: str, value: Any, ttl: int = DEFAULT_CACHE_TTL) -> None:
    try:
        payload = json.dumps(value, default=str, ensure_ascii=False)
        redis_client.setex(key, ttl, payload)
    except RedisError:
        pass


def cache_invalidate_prefix(prefix: str) -> int:
    try:
        keys = list(redis_client.scan_iter(match=f"atp:{prefix}:*"))
        if not keys:
            return 0
        return int(redis_client.delete(*keys))
    except RedisError:
        return 0


def check_redis_health() -> str:
    try:
        return "connected" if redis_client.ping() else "unavailable"
    except RedisError:
        return "unavailable"
