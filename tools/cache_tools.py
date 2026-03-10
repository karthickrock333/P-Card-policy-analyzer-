"""
cache_tools.py - Redis caching utilities used across all agents.
"""
import redis
import json
from agentic_code.config import REDIS_HOST, REDIS_PORT, REDIS_PASSWORD


class RedisCache:
    """Thread-safe Redis cache wrapper with JSON serialization."""

    def __init__(self):
        try:
            self.client = redis.Redis(
                host=REDIS_HOST,
                port=REDIS_PORT,
                password=REDIS_PASSWORD,
                decode_responses=True,
            )
            self.client.ping()
            print(f"Connected to Redis at {REDIS_HOST}:{REDIS_PORT}")
        except Exception as e:
            print(f"Failed to connect to Redis: {e}")
            self.client = None

    def get(self, key: str):
        if not self.client:
            return None
        try:
            data = self.client.get(key)
            return json.loads(data) if data else None
        except Exception as e:
            print(f"Redis get error: {e}")
            return None

    def set(self, key: str, value, ttl: int = 3600):
        if not self.client:
            return
        try:
            self.client.set(key, json.dumps(value), ex=ttl)
        except Exception as e:
            print(f"Redis set error: {e}")

    def lpush(self, key: str, value):
        if not self.client:
            return
        try:
            self.client.lpush(key, json.dumps(value))
            self.client.ltrim(key, 0, 9)
        except Exception as e:
            print(f"Redis lpush error: {e}")

    def lrange(self, key: str):
        if not self.client:
            return []
        try:
            data = self.client.lrange(key, 0, -1)
            return [json.loads(d) for d in data][::-1]
        except Exception as e:
            print(f"Redis lrange error: {e}")
            return []

    def delete(self, key: str):
        if not self.client:
            return
        try:
            self.client.delete(key)
        except Exception as e:
            print(f"Redis delete error: {e}")


# Global singleton
cache = RedisCache()
