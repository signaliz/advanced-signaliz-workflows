"""
Pagination helpers for cursor-based MCP APIs.

Instantly and Clay use cursor-based pagination (100 items per page).
This module auto-paginates through all results up to a configurable cap.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import Any, Callable, Awaitable

logger = logging.getLogger(__name__)

# Instantly max per-page
PAGE_SIZE = 100

# Safety cap to avoid runaway pagination
DEFAULT_MAX_PAGES = 60  # 60 pages × 100 = 6,000 items max


@dataclass
class PaginatedResults:
    """Accumulated results from paginated API calls."""
    items: list[dict] = field(default_factory=list)
    total_pages_fetched: int = 0
    has_more: bool = False
    last_cursor: str | None = None

    @property
    def count(self) -> int:
        return len(self.items)


async def paginate_all(
    fetch_page: Callable[[str | None, int], Awaitable[dict]],
    page_size: int = PAGE_SIZE,
    max_pages: int = DEFAULT_MAX_PAGES,
    items_key: str = "items",
    cursor_path: str = "pagination.next_starting_after",
) -> PaginatedResults:
    """
    Auto-paginate a cursor-based API until exhausted or cap reached.

    Args:
        fetch_page: Async function(cursor, limit) -> response dict.
                    cursor is None for the first page.
        page_size: Items per page (max 100 for Instantly).
        max_pages: Safety cap on number of pages to fetch.
        items_key: Key in response dict containing the items list.
        cursor_path: Dot-separated path to the next cursor in response.

    Returns:
        PaginatedResults with all accumulated items.

    Example:
        async def fetch(cursor, limit):
            return await mcp_instantly_list_leads(
                starting_after=cursor, limit=limit
            )

        results = await paginate_all(fetch)
        print(f"Got {results.count} leads")
    """
    result = PaginatedResults()
    cursor: str | None = None

    for page_num in range(max_pages):
        logger.debug("Fetching page %d (cursor=%s)", page_num + 1, cursor)

        response = await fetch_page(cursor, page_size)

        # Extract items
        page_items = response.get(items_key, [])
        if isinstance(page_items, list):
            result.items.extend(page_items)
        result.total_pages_fetched += 1

        # Extract next cursor via dot path
        next_cursor = _extract_nested(response, cursor_path)

        if not next_cursor or not page_items:
            result.has_more = False
            result.last_cursor = None
            break

        cursor = next_cursor
        result.last_cursor = cursor
        result.has_more = True

    if result.has_more:
        logger.warning(
            "Pagination cap reached (%d pages, %d items). More data may exist.",
            max_pages,
            result.count,
        )

    logger.info(
        "Paginated %d pages, collected %d items",
        result.total_pages_fetched,
        result.count,
    )
    return result


def _extract_nested(data: dict, dot_path: str) -> Any | None:
    """Extract a value from a nested dict using a dot-separated path."""
    keys = dot_path.split(".")
    current = data
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key)
        else:
            return None
    return current
