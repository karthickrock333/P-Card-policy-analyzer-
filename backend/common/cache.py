"""
Redis cache — identical behaviour to original, surfaced as a shared singleton.
"""
import json
import logging
import redis

from backend.common.config import REDIS_HOST, REDIS_PORT, REDIS_PASSWORD

logger = logging.getLogger("CacheModule")


class RedisCache:
    def __init__(self) -> None:
        try:
            self.client = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD,
                decode_responses=True,
            )
            self.client.ping()
            logger.info(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
        except Exception as exc:
            logger.warning(f"Redis unavailable ({exc}). Running without cache.")
            self.client = None

    # ── Generic key/value ────────────────────────────────────────────────────
    def get(self, key: str):
        if not self.client:
            return None
        try:
            raw = self.client.get(key)
            return json.loads(raw) if raw else None
        except Exception as exc:
            logger.error(f"Redis GET error for '{key}': {exc}")
            return None

    def set(self, key: str, value, ttl: int = 3600) -> None:
        if not self.client:
            return
        try:
            self.client.set(key, json.dumps(value), ex=ttl)
        except Exception as exc:
            logger.error(f"Redis SET error for '{key}': {exc}")

    def delete(self, key: str) -> None:
        if not self.client:
            return
        try:
            self.client.delete(key)
        except Exception as exc:
            logger.error(f"Redis DELETE error for '{key}': {exc}")

    # ── List (conversation history) ─────────────────────────────────────────
    def lpush(self, key: str, value) -> None:
        if not self.client:
            return
        try:
            self.client.lpush(key, json.dumps(value))
            self.client.ltrim(key, 0, 9)          # Keep last 10 turns
        except Exception as exc:
            logger.error(f"Redis LPUSH error for '{key}': {exc}")

    def lrange(self, key: str) -> list:
        if not self.client:
            return []
        try:
            data = self.client.lrange(key, 0, -1)
            return [json.loads(d) for d in data][::-1]  # chronological order
        except Exception as exc:
            logger.error(f"Redis LRANGE error for '{key}': {exc}")
            return []


# Module-level singleton
cache = RedisCache()
