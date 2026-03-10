"""Shared utilities for Signaliz workflow plugins."""

import json
import logging
from datetime import datetime, timedelta
from typing import Any

logger = logging.getLogger("signaliz")


def format_timestamp(dt: datetime | None = None) -> str:
    """Return ISO-8601 timestamp string."""
    return (dt or datetime.utcnow()).strftime("%Y-%m-%dT%H:%M:%SZ")


def days_ago(n: int) -> str:
    """Return ISO date string for N days ago."""
    return (datetime.utcnow() - timedelta(days=n)).strftime("%Y-%m-%d")


def safe_get(data: dict, *keys: str, default: Any = None) -> Any:
    """Safely traverse nested dicts."""
    current = data
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key, default)
        else:
            return default
    return current


def chunk_list(items: list, size: int = 50) -> list[list]:
    """Split a list into chunks of the given size."""
    return [items[i : i + size] for i in range(0, len(items), size)]


def build_lead_summary(lead: dict) -> str:
    """Build a human-readable one-liner for a lead."""
    name = lead.get("name") or lead.get("email", "Unknown")
    company = lead.get("company_name", "")
    title = lead.get("title", "")
    parts = [name]
    if title:
        parts.append(title)
    if company:
        parts.append(f"@ {company}")
    return " — ".join(parts)


def log_action(plugin: str, action: str, details: dict | None = None):
    """Structured log entry for plugin actions."""
    entry = {
        "plugin": plugin,
        "action": action,
        "timestamp": format_timestamp(),
        **(details or {}),
    }
    logger.info(json.dumps(entry))
