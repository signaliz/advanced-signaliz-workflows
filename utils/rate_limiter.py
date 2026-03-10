"""
Token-bucket rate limiter for MCP API calls.

Prevents hitting Instantly / Clay rate limits when orchestrating
high-volume lead operations (5,000+ leads).
"""

from __future__ import annotations

import asyncio
import time
import logging

logger = logging.getLogger(__name__)


class RateLimiter:
    """
    Async token-bucket rate limiter.

    Usage:
        limiter = RateLimiter(calls_per_second=5)
        async with limiter:
            await make_api_call()
    """

    def __init__(self, calls_per_second: float = 10.0, burst: int | None = None):
        self.rate = calls_per_second
        self.burst = burst or max(1, int(calls_per_second))
        self.tokens = float(self.burst)
        self.last_refill = time.monotonic()
        self._lock = asyncio.Lock()

    def _refill(self) -> None:
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.tokens = min(self.burst, self.tokens + elapsed * self.rate)
        self.last_refill = now

    async def acquire(self) -> None:
        """Wait until a token is available, then consume it."""
        while True:
            async with self._lock:
                self._refill()
                if self.tokens >= 1.0:
                    self.tokens -= 1.0
                    return
                # Calculate wait time for next token
                wait = (1.0 - self.tokens) / self.rate

            await asyncio.sleep(wait)

    async def __aenter__(self) -> RateLimiter:
        await self.acquire()
        return self

    async def __aexit__(self, *args: object) -> None:
        pass
