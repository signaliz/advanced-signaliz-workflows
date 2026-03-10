"""
Plugin 3: Deal Signal Alerts
==============================
Clay  ->  Slack  ->  Notion

Monitors accounts for buying signals (funding rounds, leadership changes,
job posting surges, tech stack changes, traffic spikes) and pushes
real-time alerts to Slack with full context logged in Notion.

Workflow:
  1. Query Clay for tracked accounts and their latest signals
  2. Score each signal against configurable weights
  3. Fire Slack alerts for accounts crossing the threshold
  4. Log every signal to a Notion database for pipeline tracking
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import (
    ALERT_THRESHOLD,
    NOTION_DB_SIGNALS,
    SIGNAL_WEIGHTS,
    SLACK_CHANNEL_SIGNALS,
)
from lib.utils import format_timestamp, log_action


@dataclass
class DealSignal:
    account_name: str
    signal_type: str
    signal_detail: str
    score: int
    timestamp: str = field(default_factory=format_timestamp)
    raw_data: dict = field(default_factory=dict)


@dataclass
class AccountSignalReport:
    account_name: str
    total_score: int
    signals: list[DealSignal]
    alerted: bool = False
    notion_page_id: str | None = None


# ── Step 1: Fetch signals from Clay ────────────────────────────


def fetch_account_signals() -> list[dict]:
    """
    Pull latest signals for all tracked accounts from Clay.

    MCP tools:
      - mcp__Clay__get-my-accounts (list tracked accounts)
      - mcp__Clay__ask-question-about-accounts (query for signals)
      - mcp__Clay__add-company-data-points (enrich with latest data)
    """
    log_action("deal_signals", "fetch_signals")
    return []


def parse_signals(raw_accounts: list[dict]) -> list[AccountSignalReport]:
    """Parse raw Clay data into structured signal reports."""
    reports = []

    for account in raw_accounts:
        name = account.get("name", "Unknown")
        signals = []

        # Check each signal type
        signal_checks = {
            "funding_round": account.get("recent_funding"),
            "leadership_change": account.get("leadership_changes"),
            "job_posting_surge": account.get("job_posting_count"),
            "tech_stack_match": account.get("tech_stack_overlap"),
            "website_traffic_spike": account.get("traffic_change_pct"),
            "social_engagement": account.get("social_mentions"),
        }

        total_score = 0
        for signal_type, value in signal_checks.items():
            if value:
                weight = SIGNAL_WEIGHTS.get(signal_type, 0)
                total_score += weight
                signals.append(DealSignal(
                    account_name=name,
                    signal_type=signal_type,
                    signal_detail=str(value),
                    score=weight,
                    raw_data={"value": value},
                ))

        reports.append(AccountSignalReport(
            account_name=name,
            total_score=total_score,
            signals=signals,
        ))

    return reports


# ── Step 2: Score & filter ─────────────────────────────────────


def get_hot_accounts(
    reports: list[AccountSignalReport],
    threshold: int = ALERT_THRESHOLD,
) -> list[AccountSignalReport]:
    """Return accounts whose signal score exceeds the alert threshold."""
    return sorted(
        [r for r in reports if r.total_score >= threshold],
        key=lambda r: r.total_score,
        reverse=True,
    )


# ── Step 3: Slack alerts ──────────────────────────────────────


def format_slack_alert(report: AccountSignalReport) -> str:
    """Build a rich Slack message for a hot account."""
    signal_lines = []
    for s in report.signals:
        emoji = {
            "funding_round": ":moneybag:",
            "leadership_change": ":bust_in_silhouette:",
            "job_posting_surge": ":briefcase:",
            "tech_stack_match": ":gear:",
            "website_traffic_spike": ":chart_with_upwards_trend:",
            "social_engagement": ":speech_balloon:",
        }.get(s.signal_type, ":bell:")
        signal_lines.append(f"  {emoji} *{s.signal_type}*: {s.signal_detail} (+{s.score})")

    return (
        f":fire: *Deal Signal Alert: {report.account_name}* "
        f"(Score: {report.total_score})\n\n"
        + "\n".join(signal_lines)
        + "\n\n_Logged to Notion for pipeline review._"
    )


def send_slack_alerts(hot_accounts: list[AccountSignalReport]) -> int:
    """
    Post alerts to the deal-signals Slack channel.

    MCP tool: mcp__Slack__slack_send_message
    Channel: configured in SLACK_CHANNEL_SIGNALS
    """
    sent = 0
    for report in hot_accounts:
        message = format_slack_alert(report)
        log_action("deal_signals", "slack_alert", {
            "account": report.account_name,
            "score": report.total_score,
            "channel": SLACK_CHANNEL_SIGNALS,
        })
        report.alerted = True
        sent += 1
    return sent


# ── Step 4: Log to Notion ─────────────────────────────────────


def log_signals_to_notion(reports: list[AccountSignalReport]) -> int:
    """
    Create/update Notion database entries for each signal.

    MCP tools:
      - mcp__Notion__notion-search (find existing entries)
      - mcp__Notion__notion-create-pages (new signal entries)
      - mcp__Notion__notion-update-page (update existing)

    Database: NOTION_DB_SIGNALS
    Properties: Account, Signal Type, Score, Detail, Date, Alerted
    """
    logged = 0
    for report in reports:
        for signal in report.signals:
            log_action("deal_signals", "notion_log", {
                "account": signal.account_name,
                "signal": signal.signal_type,
                "database": NOTION_DB_SIGNALS,
            })
            logged += 1
    return logged


# ── Orchestrator ────────────────────────────────────────────────


def run_deal_signals() -> dict[str, Any]:
    """
    Full deal signal monitoring workflow.

    Usage:
        result = run_deal_signals()
    """
    log_action("deal_signals", "start")

    # 1. Fetch from Clay
    raw = fetch_account_signals()

    # 2. Parse & score
    reports = parse_signals(raw)
    hot = get_hot_accounts(reports)

    # 3. Slack alerts
    alerts_sent = send_slack_alerts(hot)

    # 4. Log all to Notion
    signals_logged = log_signals_to_notion(reports)

    summary = {
        "accounts_scanned": len(reports),
        "hot_accounts": len(hot),
        "alerts_sent": alerts_sent,
        "signals_logged": signals_logged,
        "top_accounts": [
            {"name": r.account_name, "score": r.total_score}
            for r in hot[:5]
        ],
    }
    log_action("deal_signals", "complete", summary)
    return summary
