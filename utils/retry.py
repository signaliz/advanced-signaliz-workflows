"""
Retry logic with exponential backoff for MCP tool calls.

Matches the git push retry spec: up to 4 retries with 2s/4s/8s/16s backoff.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass
from typing import Any, Callable, Awaitable, TypeVar

logger = logging.getLogger(__name__)

T = TypeVar("T")


@dataclass
class RetryConfig:
    """Configuration for retry behavior."""
    max_retries: int = 4
    base_delay: float = 2.0       # seconds
    max_delay: float = 30.0       # cap on backoff
    backoff_factor: float = 2.0   # exponential multiplier
    retryable_errors: tuple[type[Exception], ...] = (Exception,)

    @classmethod
    def aggressive(cls) -> RetryConfig:
        """More retries, shorter delays — for idempotent bulk ops."""
        return cls(max_retries=5, base_delay=1.0, max_delay=16.0)

    @classmethod
    def conservative(cls) -> RetryConfig:
        """Fewer retries, longer delays — for rate-limited endpoints."""
        return cls(max_retries=3, base_delay=3.0, max_delay=60.0)


async def with_retry(
    operation: Callable[[], Awaitable[T]],
    config: RetryConfig | None = None,
    operation_name: str = "operation",
) -> T:
    """
    Execute an async operation with exponential-backoff retry.

    Args:
        operation: Zero-arg async callable to execute.
        config: Retry configuration. Defaults to 4 retries with 2s base.
        operation_name: Human-readable name for logging.

    Returns:
        The operation's return value on success.

    Raises:
        The last exception if all retries are exhausted.
    """
    if config is None:
        config = RetryConfig()

    last_exception: Exception | None = None

    for attempt in range(config.max_retries + 1):
        try:
            start = time.monotonic()
            result = await operation()
            elapsed = (time.monotonic() - start) * 1000
            if attempt > 0:
                logger.info(
                    "%s succeeded on attempt %d [%.0fms]",
                    operation_name,
                    attempt + 1,
                    elapsed,
                )
            return result
        except config.retryable_errors as exc:
            last_exception = exc
            if attempt < config.max_retries:
                delay = min(
                    config.base_delay * (config.backoff_factor ** attempt),
                    config.max_delay,
                )
                logger.warning(
                    "%s attempt %d failed: %s — retrying in %.1fs",
                    operation_name,
                    attempt + 1,
                    str(exc),
                    delay,
                )
                await asyncio.sleep(delay)
            else:
                logger.error(
                    "%s failed after %d attempts: %s",
                    operation_name,
                    config.max_retries + 1,
                    str(exc),
                )

    raise last_exception  # type: ignore[misc]
