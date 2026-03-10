"""
Plugin 5: Weekly Revenue Digest
=================================
Instantly  ->  Gmail  ->  Slack  ->  Notion

Compiles a comprehensive weekly digest of all outbound and pipeline
activity, then distributes it via Slack and archives it in Notion.

Workflow:
  1. Pull campaign analytics from Instantly (all active campaigns)
  2. Summarize Gmail reply/thread activity for the week
  3. Compile and format the digest
  4. Post to Slack #revenue-digest channel
  5. Archive the full digest as a Notion page
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import (
    DIGEST_LOOKBACK_DAYS,
    NOTION_DB_LEADS,
    SLACK_CHANNEL_DIGEST,
)
from lib.utils import days_ago, format_timestamp, log_action


@dataclass
class CampaignDigest:
    campaign_name: str
    emails_sent: int = 0
    opens: int = 0
    open_rate: float = 0.0
    replies: int = 0
    reply_rate: float = 0.0
    bounces: int = 0
    positive_replies: int = 0


@dataclass
class WeeklyDigest:
    week_ending: str
    campaigns: list[CampaignDigest] = field(default_factory=list)
    total_emails_sent: int = 0
    total_opens: int = 0
    total_replies: int = 0
    total_positive: int = 0
    gmail_threads_active: int = 0
    top_performing_campaign: str = ""
    highlights: list[str] = field(default_factory=list)


# ── Step 1: Instantly campaign analytics ───────────────────────


def pull_campaign_analytics() -> list[CampaignDigest]:
    """
    Fetch analytics for all active Instantly campaigns over the past week.

    MCP tools:
      - mcp__Instantly__list_campaigns (active only)
      - mcp__Instantly__get_campaign_analytics (per campaign)
      - mcp__Instantly__get_daily_campaign_analytics (daily breakdown)
    """
    log_action("digest", "pull_instantly_analytics", {
        "since": days_ago(DIGEST_LOOKBACK_DAYS),
    })
    return []


# ── Step 2: Gmail activity ─────────────────────────────────────


def pull_gmail_activity() -> dict[str, int]:
    """
    Summarize inbound email activity for the week.

    MCP tools:
      - mcp__Gmail__gmail_search_messages (date-filtered queries)
      - mcp__Gmail__gmail_list_drafts (pending follow-ups)
      - mcp__Gmail__gmail_get_profile (send limits remaining)
    """
    log_action("digest", "pull_gmail_activity", {
        "since": days_ago(DIGEST_LOOKBACK_DAYS),
    })
    return {
        "threads_active": 0,
        "replies_received": 0,
        "drafts_pending": 0,
    }


# ── Step 3: Compile digest ─────────────────────────────────────


def compile_digest(
    campaigns: list[CampaignDigest],
    gmail_stats: dict[str, int],
) -> WeeklyDigest:
    """Aggregate all data into a single weekly digest."""
    digest = WeeklyDigest(week_ending=format_timestamp())

    for c in campaigns:
        digest.total_emails_sent += c.emails_sent
        digest.total_opens += c.opens
        digest.total_replies += c.replies
        digest.total_positive += c.positive_replies
        digest.campaigns.append(c)

    digest.gmail_threads_active = gmail_stats.get("threads_active", 0)

    # Find top performer
    if campaigns:
        best = max(campaigns, key=lambda c: c.reply_rate)
        digest.top_performing_campaign = best.campaign_name

    # Generate highlights
    if digest.total_emails_sent > 0:
        overall_open_rate = (digest.total_opens / digest.total_emails_sent) * 100
        overall_reply_rate = (digest.total_replies / digest.total_emails_sent) * 100
        digest.highlights.append(
            f"Sent {digest.total_emails_sent} emails with "
            f"{overall_open_rate:.1f}% open rate and "
            f"{overall_reply_rate:.1f}% reply rate"
        )

    if digest.total_positive > 0:
        digest.highlights.append(
            f"{digest.total_positive} positive replies — ready for follow-up"
        )

    if digest.top_performing_campaign:
        digest.highlights.append(
            f"Top campaign: *{digest.top_performing_campaign}*"
        )

    log_action("digest", "compiled", {
        "campaigns": len(campaigns),
        "total_sent": digest.total_emails_sent,
    })
    return digest


# ── Step 4: Post to Slack ──────────────────────────────────────


def format_slack_digest(digest: WeeklyDigest) -> str:
    """Format the digest as a rich Slack message."""
    header = f":bar_chart: *Weekly Revenue Digest — {digest.week_ending}*\n"

    highlights_block = "\n".join(f"  :star: {h}" for h in digest.highlights) if digest.highlights else "  _No activity this week._"

    campaign_lines = []
    for c in digest.campaigns:
        campaign_lines.append(
            f"  • *{c.campaign_name}*: {c.emails_sent} sent, "
            f"{c.opens} opens ({c.open_rate:.0f}%), "
            f"{c.replies} replies ({c.reply_rate:.0f}%)"
        )
    campaigns_block = "\n".join(campaign_lines) if campaign_lines else "  _No active campaigns._"

    return (
        f"{header}\n"
        f"*Highlights:*\n{highlights_block}\n\n"
        f"*Campaign Breakdown:*\n{campaigns_block}\n\n"
        f"*Gmail Activity:*\n"
        f"  :email: {digest.gmail_threads_active} active threads\n\n"
        f"_Full report archived in Notion._"
    )


def post_to_slack(digest: WeeklyDigest) -> bool:
    """
    Post the formatted digest to Slack.

    MCP tool: mcp__Slack__slack_send_message
    Channel: SLACK_CHANNEL_DIGEST
    """
    message = format_slack_digest(digest)
    log_action("digest", "post_slack", {
        "channel": SLACK_CHANNEL_DIGEST,
        "length": len(message),
    })
    return True


# ── Step 5: Archive to Notion ──────────────────────────────────


def archive_to_notion(digest: WeeklyDigest) -> str:
    """
    Create a Notion page with the full weekly digest.

    MCP tool: mcp__Notion__notion-create-pages

    Page structure:
      - Title: Weekly Digest — [date]
      - Properties: week_ending, total_sent, total_replies, top_campaign
      - Body: full formatted digest with campaign breakdowns and charts
    """
    page_title = f"Weekly Digest — {digest.week_ending}"

    campaign_rows = []
    for c in digest.campaigns:
        campaign_rows.append(
            f"| {c.campaign_name} | {c.emails_sent} | "
            f"{c.open_rate:.0f}% | {c.reply_rate:.0f}% | {c.positive_replies} |"
        )

    table = (
        "| Campaign | Sent | Open Rate | Reply Rate | Positive |\n"
        "|----------|------|-----------|------------|----------|\n"
        + "\n".join(campaign_rows)
    ) if campaign_rows else "_No campaigns active this week._"

    content = f"""# {page_title}

## Key Metrics

- **Total Emails Sent:** {digest.total_emails_sent}
- **Total Opens:** {digest.total_opens}
- **Total Replies:** {digest.total_replies}
- **Positive Replies:** {digest.total_positive}
- **Active Gmail Threads:** {digest.gmail_threads_active}

## Campaign Performance

{table}

## Highlights

{"".join(f"- {h}" + chr(10) for h in digest.highlights)}

## Next Week Priorities

- [ ] Follow up on {digest.total_positive} positive replies
- [ ] Review and optimize underperforming campaigns
- [ ] Source new leads for top-performing segments
"""

    log_action("digest", "archive_notion", {
        "title": page_title,
        "database": NOTION_DB_LEADS,
    })
    return page_title


# ── Orchestrator ────────────────────────────────────────────────


def run_weekly_digest() -> dict[str, Any]:
    """
    Full weekly digest workflow.

    Usage:
        result = run_weekly_digest()
    """
    log_action("digest", "start")

    # 1. Pull Instantly analytics
    campaigns = pull_campaign_analytics()

    # 2. Pull Gmail activity
    gmail_stats = pull_gmail_activity()

    # 3. Compile digest
    digest = compile_digest(campaigns, gmail_stats)

    # 4. Post to Slack
    posted = post_to_slack(digest)

    # 5. Archive to Notion
    notion_page = archive_to_notion(digest)

    summary = {
        "week_ending": digest.week_ending,
        "campaigns_analyzed": len(campaigns),
        "total_sent": digest.total_emails_sent,
        "total_replies": digest.total_replies,
        "positive_replies": digest.total_positive,
        "slack_posted": posted,
        "notion_archived": notion_page,
        "highlights": digest.highlights,
    }
    log_action("digest", "complete", summary)
    return summary
