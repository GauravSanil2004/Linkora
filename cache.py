"""Cache + rate-limit counters with Redis and in-memory fallback."""
import json
import logging
import math
import threading
import time

log = logging.getLogger(__name__)

class MemoryCache:
    def __init__(self, max_items=10_000):
        self._data = {}
        self._lock = threading.Lock()
        self.max_items = max_items

    def _evict(self):
        now = time.time()
        self._data = {k: v for k, v in self._data.items() if v[0] > now}
        if len(self._data) >= self.max_items:
            keys = list(self._data.keys())[: self.max_items // 10 + 1]
            for k in keys:
                self._data.pop(k, None)

    def get(self, key):
        with self._lock:
            if (item := self._data.get(key)) and item[0] > time.time():
                return item[1]
            self._data.pop(key, None)
            return None

    def set(self, key, value, ttl):
        if ttl <= 0:
            return
        with self._lock:
            if len(self._data) >= self.max_items:
                self._evict()
            self._data[key] = (time.time() + ttl, value)

    def delete(self, key):
        with self._lock:
            self._data.pop(key, None)

    def hit(self, key, limit, window):
        now = time.time()
        with self._lock:
            item = self._data.get(key)
            if not item or item[0] <= now:
                self._data[key] = (now + window, 1)
                return True, 0
            expires, count = item
            count += 1
            self._data[key] = (expires, count)
            if count > limit:
                return False, max(1, math.ceil(expires - now))
            return True, 0

class RedisCache:
    def __init__(self, client):
        self.r = client

    def get(self, key):
        try:
            return json.loads(raw) if (raw := self.r.get(key)) else None
        except Exception as exc:
            log.warning("Redis get failed: %s", exc)
            return None

    def set(self, key, value, ttl):
        if ttl > 0:
            try:
                self.r.setex(key, int(ttl), json.dumps(value))
            except Exception as exc:
                log.warning("Redis set failed: %s", exc)

    def delete(self, key):
        try:
            self.r.delete(key)
        except Exception as exc:
            log.warning("Redis delete failed: %s", exc)

    def hit(self, key, limit, window):
        try:
            pipe = self.r.pipeline()
            pipe.incr(key)
            pipe.ttl(key)
            count, ttl = pipe.execute()
            if ttl < 0:
                self.r.expire(key, window)
                ttl = window
            return (count <= limit), (max(1, ttl) if count > limit else 0)
        except Exception as exc:
            log.warning("Redis rate-limit failed, allowing: %s", exc)
            return True, 0

def make_cache(redis_url=None):
    if redis_url:
        try:
            import redis
            client = redis.from_url(redis_url, socket_timeout=1, socket_connect_timeout=1)
            client.ping()
            log.info("Using Redis cache")
            return RedisCache(client)
        except Exception as exc:
            log.warning("Redis unavailable (%s); using memory cache", exc)
    return MemoryCache()