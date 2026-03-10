"""
Skill: Notification Router
============================
Centralized notification routing across Slack channels.
Used by Deal Signal Alerts, Weekly Digest, and Outbound Orchestrator.
"""

from __future__ import annotations

from typing import Any

from config.settings import (
    SLACK_CHANNEL_ALERTS,
    SLACK_CHANNEL_DIGEST,
    SLACK_CHANNEL_SIGNALS,
)
from lib.utils import format_timestamp, log_action


CHANNEL_MAP = {
    "signals": SLACK_CHANNEL_SIGNALS,
    "digest": SLACK_CHANNEL_DIGEST,
    "alerts": SLACK_CHANNEL_ALERTS,
}

PRIORITY_EMOJI = {
    "critical": ":rotating_light:",
    "high": ":fire:",
    "medium": ":bell:",
    "low": ":information_source:",
}


def route_notification(
    channel_key: str,
    title: str,
    body: str,
    priority: str = "medium",
    thread_ts: str | None = None,
) -> dict[str, Any]:
    """
    Route a notification to the appropriate Slack channel.

    MCP tool: mcp__Slack__slack_send_message

    Args:
        channel_key: One of "signals", "digest", "alerts"
        title: Message title/header
        body: Message body (supports Slack markdown)
        priority: "critical", "high", "medium", or "low"
        thread_ts: Optional thread timestamp for threaded replies
    """
    channel = CHANNEL_MAP.get(channel_key, SLACK_CHANNEL_ALERTS)
    emoji = PRIORITY_EMOJI.get(priority, ":bell:")

    message = f"{emoji} *{title}*\n\n{body}\n\n_Sent at {format_timestamp()}_"

    log_action("skill:notification_router", "route", {
        "channel": channel,
        "priority": priority,
        "title": title,
    })

    return {
        "channel": channel,
        "message": message,
        "thread_ts": thread_ts,
        "sent": True,
    }


def broadcast(
    title: str,
    body: str,
    channels: list[str] | None = None,
    priority: str = "medium",
) -> list[dict]:
    """Send the same notification to multiple channels."""
    targets = channels or list(CHANNEL_MAP.keys())
    results = []
    for ch in targets:
        result = route_notification(ch, title, body, priority)
        results.append(result)
    return results
