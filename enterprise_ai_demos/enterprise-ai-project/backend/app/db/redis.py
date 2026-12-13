"""
企业级 Redis 会话滑动窗口上下文与单用户频率限制器（带零配置内存自动降级）
========================================================================
- 若本地启动了 Redis (`127.0.0.1:6379`)，自动使用 `redis.asyncio` 连接真实 Redis；
- 若本地暂未启动 Redis，自动平滑切换为进程内 TTL 字典缓存，确保开发联调零阻碍！
"""
from __future__ import annotations

import json
import time
from typing import Dict, List, Tuple

from app.core.config import settings


class RedisCoordinator:
    def __init__(self) -> None:
        self._client = None
        self.backend_mode: str = "memory-fallback"
        self._mem_history: Dict[str, List[Dict[str, str]]] = {}
        self._mem_rate: Dict[str, Tuple[int, float]] = {}

    async def init(self) -> None:
        try:
            import redis.asyncio as aioredis  # type: ignore

            client = aioredis.from_url(settings.redis_url, decode_responses=True, socket_connect_timeout=1.2)
            await client.ping()
            self._client = client
            self.backend_mode = "redis-live"
        except Exception:
            self._client = None
            self.backend_mode = "memory-fallback"

    async def close(self) -> None:
        if self._client is not None:
            await self._client.aclose()

    async def check_rate_limit(self, user_id: str) -> Tuple[bool, int]:
        """按分钟固定窗口限流：返回 `(是否放行, 当前分钟已请求次数)`"""
        limit = settings.rate_limit_per_minute
        minute_bucket = int(time.time() // 60)
        key = f"ent_ai:rl:{user_id}:{minute_bucket}"

        if self._client is not None:
            count = await self._client.incr(key)
            if count == 1:
                await self._client.expire(key, 65)
            return count <= limit, int(count)

        now = time.time()
        cnt, exp = self._mem_rate.get(key, (0, now + 65))
        if now > exp:
            cnt, exp = 0, now + 65
        cnt += 1
        self._mem_rate[key] = (cnt, exp)
        return cnt <= limit, cnt

    async def get_recent_turns(self, session_uid: str, max_turns: int = 4) -> List[Dict[str, str]]:
        """获取会话最近 N 轮滑动窗口上下文，控制单次 Prompt Token 预算"""
        key = f"ent_ai:ctx:{session_uid}"
        if self._client is not None:
            raw_items = await self._client.lrange(key, -max_turns, -1)
            return [json.loads(item) for item in raw_items]
        return list(self._mem_history.get(key, [])[-max_turns:])

    async def append_turn(self, session_uid: str, question: str, answer_summary: str) -> None:
        key = f"ent_ai:ctx:{session_uid}"
        payload = {"q": question[:300], "a": answer_summary[:360]}
        if self._client is not None:
            await self._client.rpush(key, json.dumps(payload, ensure_ascii=False))
            await self._client.ltrim(key, -8, -1)
            await self._client.expire(key, 86400 * 3)
            return
        arr = self._mem_history.setdefault(key, [])
        arr.append(payload)
        if len(arr) > 8:
            del arr[:-8]


redis_coord = RedisCoordinator()
