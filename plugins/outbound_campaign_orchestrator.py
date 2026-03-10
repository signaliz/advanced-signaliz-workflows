"""
Plugin 4: Outbound Campaign Orchestrator
==========================================
Instantly  ->  Clay  ->  Gmail

End-to-end outbound campaign management: create targeted campaigns,
enrich leads, manage sending schedules, and handle replies intelligently.

Workflow:
  1. Create or select an Instantly campaign with optimal settings
  2. Source leads from Clay based on ICP filters
  3. Verify emails and add leads to the campaign
  4. Monitor campaign analytics and reply handling
  5. Route hot replies to Gmail drafts for personal follow-up
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import (
    DEFAULT_CAMPAIGN_SCHEDULE,
    FOLLOW_UP_DELAY_DAYS,
    MAX_EMAILS_PER_DAY,
    SLACK_CHANNEL_ALERTS,
    TARGET_TITLES,
)
from lib.utils import chunk_list, format_timestamp, log_action


@dataclass
class CampaignConfig:
    name: str
    subject_lines: list[str]
    email_body: str
    follow_up_body: str | None = None
    schedule: dict = field(default_factory=lambda: DEFAULT_CAMPAIGN_SCHEDULE.copy())
    max_per_day: int = MAX_EMAILS_PER_DAY
    follow_up_delay: int = FOLLOW_UP_DELAY_DAYS


@dataclass
class CampaignStatus:
    campaign_id: str
    name: str
    leads_added: int = 0
    emails_sent: int = 0
    opens: int = 0
    replies: int = 0
    bounces: int = 0
    hot_replies: list[dict] = field(default_factory=list)


# ── Step 1: Campaign setup ─────────────────────────────────────


def create_campaign(config: CampaignConfig) -> str:
    """
    Create a new Instantly campaign with the given configuration.

    MCP tools:
      - mcp__Instantly__create_campaign
      - mcp__Instantly__update_campaign (set schedule & limits)
    """
    log_action("outbound", "create_campaign", {"name": config.name})
    return "camp_placeholder_id"


def get_or_create_campaign(
    campaign_name: str,
    config: CampaignConfig | None = None,
) -> str:
    """
    Find an existing campaign by name or create a new one.

    MCP tools:
      - mcp__Instantly__list_campaigns
      - mcp__Instantly__get_campaign
      - mcp__Instantly__create_campaign
    """
    log_action("outbound", "get_or_create_campaign", {"name": campaign_name})
    if config:
        return create_campaign(config)
    return "camp_existing_id"


# ── Step 2: Lead sourcing from Clay ───────────────────────────


def source_leads_from_clay(
    industry: str | None = None,
    company_size: str | None = None,
    titles: list[str] | None = None,
    limit: int = 100,
) -> list[dict]:
    """
    Find and enrich contacts matching ICP criteria via Clay.

    MCP tools:
      - mcp__Clay__find-and-enrich-list-of-contacts
      - mcp__Clay__add-contact-data-points (additional enrichment)
    """
    target_titles = titles or TARGET_TITLES
    log_action("outbound", "source_leads", {
        "industry": industry,
        "company_size": company_size,
        "titles": target_titles[:3],
        "limit": limit,
    })
    return []


# ── Step 3: Verify & add leads ─────────────────────────────────


def verify_and_add_leads(
    leads: list[dict],
    campaign_id: str,
) -> dict[str, int]:
    """
    Verify email addresses and add valid leads to the campaign.

    MCP tools:
      - mcp__Instantly__verify_email (per lead)
      - mcp__Instantly__create_lead (per lead)
      - mcp__Instantly__add_leads_to_campaign_or_list_bulk (batched)
    """
    stats = {"verified": 0, "invalid": 0, "added": 0}

    for batch in chunk_list(leads, 50):
        for lead in batch:
            email = lead.get("email", "")
            if email and "@" in email:
                stats["verified"] += 1
            else:
                stats["invalid"] += 1

        stats["added"] += stats["verified"]
        log_action("outbound", "add_leads_batch", {
            "campaign": campaign_id,
            "batch_size": len(batch),
        })

    return stats


# ── Step 4: Monitor analytics ──────────────────────────────────


def get_campaign_analytics(campaign_id: str) -> CampaignStatus:
    """
    Pull real-time analytics for a campaign.

    MCP tools:
      - mcp__Instantly__get_campaign_analytics
      - mcp__Instantly__get_daily_campaign_analytics
      - mcp__Instantly__get_warmup_analytics
    """
    log_action("outbound", "get_analytics", {"campaign": campaign_id})
    return CampaignStatus(
        campaign_id=campaign_id,
        name="",
    )


# ── Step 5: Reply handling ─────────────────────────────────────


def detect_hot_replies(campaign_id: str) -> list[dict]:
    """
    Find replies that indicate buying interest and need personal follow-up.

    MCP tools:
      - mcp__Instantly__list_emails (filter: replies)
      - mcp__Instantly__get_email (full thread)
      - mcp__Instantly__count_unread_emails

    Hot reply indicators:
      - Asks for pricing / demo / meeting
      - Mentions a pain point or use case
      - Forwards to a colleague
      - Positive sentiment keywords
    """
    hot_keywords = [
        "interested", "demo", "pricing", "schedule", "call",
        "meet", "budget", "timeline", "forwarded", "cc'd my",
    ]
    log_action("outbound", "detect_hot_replies", {"campaign": campaign_id})
    return []


def route_hot_replies_to_gmail(replies: list[dict]) -> list[dict]:
    """
    Create Gmail drafts for personal follow-up on hot replies.

    MCP tool: mcp__Gmail__gmail_create_draft

    Each draft includes:
      - Original reply context
      - Suggested personalized response
      - Lead enrichment data if available
    """
    drafts = []
    for reply in replies:
        sender = reply.get("from", "")
        subject = f"Re: {reply.get('subject', '')}"
        body = (
            f"Thanks for your reply! I'd love to set up a quick call "
            f"to discuss how we can help.\n\n"
            f"Would any of these times work for you this week?\n\n"
            f"---\n_Original reply from {sender}_"
        )
        drafts.append({"to": sender, "subject": subject, "body": body})
        log_action("outbound", "draft_reply", {"to": sender})
    return drafts


# ── Orchestrator ────────────────────────────────────────────────


def run_outbound_campaign(
    campaign_name: str,
    subject_lines: list[str],
    email_body: str,
    industry: str | None = None,
    company_size: str | None = None,
) -> dict[str, Any]:
    """
    Full outbound campaign workflow.

    Usage:
        result = run_outbound_campaign(
            campaign_name="Q1 SaaS Outreach",
            subject_lines=["Quick question about {{company}}"],
            email_body="Hi {{first_name}}, ...",
            industry="SaaS",
            company_size="50-500",
        )
    """
    log_action("outbound", "start", {"campaign": campaign_name})

    # 1. Set up campaign
    config = CampaignConfig(
        name=campaign_name,
        subject_lines=subject_lines,
        email_body=email_body,
    )
    campaign_id = get_or_create_campaign(campaign_name, config)

    # 2. Source leads
    leads = source_leads_from_clay(industry=industry, company_size=company_size)

    # 3. Verify & add
    lead_stats = verify_and_add_leads(leads, campaign_id)

    # 4. Get initial analytics
    analytics = get_campaign_analytics(campaign_id)

    # 5. Check for hot replies (for existing campaigns)
    hot_replies = detect_hot_replies(campaign_id)
    drafts = route_hot_replies_to_gmail(hot_replies)

    summary = {
        "campaign_id": campaign_id,
        "campaign_name": campaign_name,
        "leads_sourced": len(leads),
        "leads_verified": lead_stats["verified"],
        "leads_added": lead_stats["added"],
        "hot_replies": len(hot_replies),
        "gmail_drafts": len(drafts),
    }
    log_action("outbound", "complete", summary)
    return summary
