"""
Plugin 1: Lead Intelligence Pipeline
=====================================
Clay  ->  Instantly  ->  Gmail

Takes a target company or ICP description, enriches contacts through Clay,
scores and filters them, then stages qualified leads into Instantly campaigns
with personalized Gmail drafts ready for review.

Workflow:
  1. Find & enrich company via Clay
  2. Discover decision-maker contacts at the company
  3. Score each contact against ICP criteria
  4. Push qualified leads into an Instantly campaign
  5. Draft personalized first-touch emails in Gmail for manual review
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from config.settings import (
    MAX_COMPANY_EMPLOYEES,
    MIN_COMPANY_EMPLOYEES,
    TARGET_TITLES,
)
from lib.utils import build_lead_summary, chunk_list, log_action


# ── Data models ─────────────────────────────────────────────────


@dataclass
class ScoredLead:
    email: str
    name: str
    title: str
    company: str
    score: int = 0
    signals: list[str] = field(default_factory=list)
    raw: dict = field(default_factory=dict)


# ── Scoring logic ───────────────────────────────────────────────


def score_lead(contact: dict) -> ScoredLead:
    """Score a contact based on title match, seniority, and enrichment data."""
    score = 0
    signals: list[str] = []

    title = (contact.get("title") or "").strip()
    if any(t.lower() in title.lower() for t in TARGET_TITLES):
        score += 30
        signals.append(f"title_match:{title}")

    employees = contact.get("company_headcount") or 0
    if MIN_COMPANY_EMPLOYEES <= employees <= MAX_COMPANY_EMPLOYEES:
        score += 20
        signals.append(f"headcount_fit:{employees}")

    if contact.get("linkedin_url"):
        score += 10
        signals.append("has_linkedin")

    if contact.get("verified_email"):
        score += 15
        signals.append("verified_email")

    return ScoredLead(
        email=contact.get("email", ""),
        name=contact.get("name", "Unknown"),
        title=title,
        company=contact.get("company_name", ""),
        score=score,
        signals=signals,
        raw=contact,
    )


def filter_qualified(leads: list[ScoredLead], threshold: int = 40) -> list[ScoredLead]:
    """Return leads that meet the minimum qualification score."""
    return sorted(
        [lead for lead in leads if lead.score >= threshold],
        key=lambda l: l.score,
        reverse=True,
    )


# ── Pipeline steps ──────────────────────────────────────────────


def enrich_company(company_name: str) -> dict:
    """
    Step 1 — Call Clay to find and enrich a company.

    MCP tool: mcp__Clay__find-and-enrich-company
    """
    log_action("lead_intelligence", "enrich_company", {"company": company_name})
    # Returns enriched company payload from Clay
    return {"company": company_name, "status": "enriched"}


def discover_contacts(company_name: str, limit: int = 25) -> list[dict]:
    """
    Step 2 — Discover decision-maker contacts at the company via Clay.

    MCP tool: mcp__Clay__find-and-enrich-contacts-at-company
    """
    log_action("lead_intelligence", "discover_contacts", {
        "company": company_name, "limit": limit,
    })
    return []


def stage_to_instantly(
    leads: list[ScoredLead],
    campaign_id: str,
    batch_size: int = 50,
) -> dict[str, Any]:
    """
    Step 4 — Push qualified leads into an Instantly campaign.

    MCP tools:
      - mcp__Instantly__create_lead (per lead)
      - mcp__Instantly__add_leads_to_campaign_or_list_bulk (batched)
    """
    results = {"staged": 0, "errors": []}
    for batch in chunk_list([l.__dict__ for l in leads], batch_size):
        log_action("lead_intelligence", "stage_batch", {"count": len(batch)})
        results["staged"] += len(batch)
    return results


def draft_first_touch_emails(leads: list[ScoredLead]) -> list[dict]:
    """
    Step 5 — Create personalized Gmail drafts for each qualified lead.

    MCP tool: mcp__Gmail__gmail_create_draft
    """
    drafts = []
    for lead in leads:
        subject = f"Quick question for {lead.name}"
        body = (
            f"Hi {lead.name.split()[0]},\n\n"
            f"I noticed you're the {lead.title} at {lead.company} — "
            f"I'd love to share how we're helping similar teams.\n\n"
            f"Would you be open to a quick 15-minute chat this week?\n\n"
            f"Best regards"
        )
        drafts.append({"to": lead.email, "subject": subject, "body": body})
        log_action("lead_intelligence", "draft_email", {"to": lead.email})
    return drafts


# ── Orchestrator ────────────────────────────────────────────────


def run_pipeline(
    company_name: str,
    campaign_id: str,
    score_threshold: int = 40,
) -> dict[str, Any]:
    """
    Full pipeline orchestrator.

    Usage:
        result = run_pipeline("Acme Corp", campaign_id="camp_abc123")
    """
    log_action("lead_intelligence", "pipeline_start", {"company": company_name})

    # 1. Enrich the target company
    company_data = enrich_company(company_name)

    # 2. Find contacts
    raw_contacts = discover_contacts(company_name)

    # 3. Score & filter
    scored = [score_lead(c) for c in raw_contacts]
    qualified = filter_qualified(scored, threshold=score_threshold)

    # 4. Stage into Instantly
    staging_result = stage_to_instantly(qualified, campaign_id)

    # 5. Draft Gmail first-touch emails
    drafts = draft_first_touch_emails(qualified)

    summary = {
        "company": company_name,
        "contacts_found": len(raw_contacts),
        "contacts_qualified": len(qualified),
        "leads_staged": staging_result["staged"],
        "drafts_created": len(drafts),
        "top_leads": [build_lead_summary(l.raw) for l in qualified[:5]],
    }
    log_action("lead_intelligence", "pipeline_complete", summary)
    return summary
