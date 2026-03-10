"""
BatchProcessor: Splits large lead sets into safe chunks and processes them
with configurable concurrency, retry, and progress tracking.

Designed for Instantly's 1,000-lead bulk API limit — automatically chunks
up to 5,000 leads into batches of ≤1,000 with deduplication.
"""

from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)

# Instantly's hard cap per bulk call
MAX_INSTANTLY_BATCH = 1000

# Safe default for most MCP operations
DEFAULT_BATCH_SIZE = 500


@dataclass
class BatchResult:
    """Outcome of a single batch operation."""
    batch_index: int
    size: int
    success: bool
    data: Any = None
    error: str | None = None
    retries_used: int = 0
    duration_ms: float = 0


@dataclass
class BatchSummary:
    """Aggregate result across all batches."""
    total_items: int = 0
    total_batches: int = 0
    successful_batches: int = 0
    failed_batches: int = 0
    total_duration_ms: float = 0
    results: list[BatchResult] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def success_rate(self) -> float:
        if self.total_batches == 0:
            return 0.0
        return self.successful_batches / self.total_batches

    @property
    def all_succeeded(self) -> bool:
        return self.failed_batches == 0


class BatchProcessor:
    """
    Processes large lead lists in safe, retryable batches.

    Usage:
        processor = BatchProcessor(batch_size=1000, max_retries=3)
        summary = await processor.process(
            items=leads_list,          # up to 5,000 items
            operation=my_bulk_fn,      # async fn(batch) -> result
            dedup_key="email",         # optional dedup field
        )
    """

    def __init__(
        self,
        batch_size: int = DEFAULT_BATCH_SIZE,
        max_retries: int = 3,
        retry_base_delay: float = 2.0,
        max_concurrent_batches: int = 3,
        pause_between_batches: float = 1.0,
    ):
        if batch_size > MAX_INSTANTLY_BATCH:
            logger.warning(
                "batch_size %d exceeds Instantly limit (%d), clamping",
                batch_size,
                MAX_INSTANTLY_BATCH,
            )
            batch_size = MAX_INSTANTLY_BATCH

        self.batch_size = batch_size
        self.max_retries = max_retries
        self.retry_base_delay = retry_base_delay
        self.max_concurrent_batches = max_concurrent_batches
        self.pause_between_batches = pause_between_batches

    def _deduplicate(self, items: list[dict], key: str) -> list[dict]:
        """Remove duplicates by a given key, keeping the first occurrence."""
        seen: set[str] = set()
        unique: list[dict] = []
        for item in items:
            val = item.get(key, "")
            if val and val.lower() not in seen:
                seen.add(val.lower())
                unique.append(item)
            elif not val:
                unique.append(item)  # keep items without the key
        removed = len(items) - len(unique)
        if removed > 0:
            logger.info("Deduplicated %d items by '%s'", removed, key)
        return unique

    def _chunk(self, items: list, size: int) -> list[list]:
        """Split a list into chunks of at most `size`."""
        return [items[i : i + size] for i in range(0, len(items), size)]

    async def _execute_with_retry(
        self,
        batch_index: int,
        batch: list,
        operation: Callable[[list], Awaitable[Any]],
    ) -> BatchResult:
        """Execute a single batch with exponential-backoff retry."""
        start = time.monotonic()
        last_error = None

        for attempt in range(self.max_retries + 1):
            try:
                result = await operation(batch)
                duration = (time.monotonic() - start) * 1000
                logger.info(
                    "Batch %d (%d items) succeeded on attempt %d [%.0fms]",
                    batch_index,
                    len(batch),
                    attempt + 1,
                    duration,
                )
                return BatchResult(
                    batch_index=batch_index,
                    size=len(batch),
                    success=True,
                    data=result,
                    retries_used=attempt,
                    duration_ms=duration,
                )
            except Exception as exc:
                last_error = str(exc)
                if attempt < self.max_retries:
                    delay = self.retry_base_delay * (2 ** attempt)
                    logger.warning(
                        "Batch %d attempt %d failed: %s — retrying in %.1fs",
                        batch_index,
                        attempt + 1,
                        last_error,
                        delay,
                    )
                    await asyncio.sleep(delay)

        duration = (time.monotonic() - start) * 1000
        logger.error(
            "Batch %d failed after %d attempts: %s",
            batch_index,
            self.max_retries + 1,
            last_error,
        )
        return BatchResult(
            batch_index=batch_index,
            size=len(batch),
            success=False,
            error=last_error,
            retries_used=self.max_retries,
            duration_ms=duration,
        )

    async def process(
        self,
        items: list[dict],
        operation: Callable[[list[dict]], Awaitable[Any]],
        dedup_key: str | None = None,
        on_batch_complete: Callable[[BatchResult], None] | None = None,
    ) -> BatchSummary:
        """
        Process up to 5,000 items in safe batches.

        Args:
            items: List of lead dicts to process.
            operation: Async function that takes a batch (list of dicts) and
                       returns a result. Will be retried on failure.
            dedup_key: Optional dict key to deduplicate on (e.g. "email").
            on_batch_complete: Optional callback fired after each batch.

        Returns:
            BatchSummary with per-batch results and aggregate stats.
        """
        start = time.monotonic()

        # Deduplicate
        if dedup_key:
            items = self._deduplicate(items, dedup_key)

        # Validate size
        if len(items) > 5000:
            logger.warning(
                "Input has %d items (max recommended: 5000). Processing anyway.",
                len(items),
            )

        # Chunk
        batches = self._chunk(items, self.batch_size)
        logger.info(
            "Processing %d items in %d batches of ≤%d",
            len(items),
            len(batches),
            self.batch_size,
        )

        summary = BatchSummary(
            total_items=len(items),
            total_batches=len(batches),
        )

        # Process with controlled concurrency
        semaphore = asyncio.Semaphore(self.max_concurrent_batches)

        async def _run_batch(idx: int, batch: list) -> BatchResult:
            async with semaphore:
                result = await self._execute_with_retry(idx, batch, operation)
                if self.pause_between_batches > 0:
                    await asyncio.sleep(self.pause_between_batches)
                return result

        tasks = [_run_batch(i, b) for i, b in enumerate(batches)]
        batch_results = await asyncio.gather(*tasks)

        for br in batch_results:
            summary.results.append(br)
            if br.success:
                summary.successful_batches += 1
            else:
                summary.failed_batches += 1
                if br.error:
                    summary.errors.append(
                        f"Batch {br.batch_index}: {br.error}"
                    )
            if on_batch_complete:
                on_batch_complete(br)

        summary.total_duration_ms = (time.monotonic() - start) * 1000
        logger.info(
            "Batch processing complete: %d/%d succeeded [%.0fms]",
            summary.successful_batches,
            summary.total_batches,
            summary.total_duration_ms,
        )
        return summary
