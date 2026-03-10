"""
Skill 2: Campaign Builder & Bulk Lead Loader
=============================================
Creates Instantly campaigns with multi-step sequences, assigns sender
accounts, and bulk-loads up to 5,000 leads with personalization.

Workflow:
  1. Create campaign (Step 1: discover available senders)
  2. Assign sender accounts (Step 2: finalize campaign)
  3. Create or select target lead list
  4. Bulk-load leads in batches of ≤1,000 with dedup
  5. Optionally activate the campaign
  6. Return campaign ID + import summary

MCP Tools Used:
  - mcp__Instantly__create_campaign
  - mcp__Instantly__list_accounts
  - mcp__Instantly__create_lead_list
  - mcp__Instantly__add_leads_to_campaign_or_list_bulk
  - mcp__Instantly__activate_campaign
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

INSTANTLY_BULK_LIMIT = 1000


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class SequenceStep:
    """A single step in a multi-step email sequence."""
    subject: str
    body: str  # HTML
    delay_days: int = 3


@dataclass
class CampaignConfig:
    """Full campaign configuration."""
    name: str
    subject: str
    body: str  # HTML for first email
    sequence_steps: list[SequenceStep] = field(default_factory=list)
    daily_limit_per_account: int = 30
    email_gap_minutes: int = 10
    timezone: str = "America/Chicago"
    timing_from: str = "09:00"
    timing_to: str = "17:00"
    stop_on_reply: bool = True
    stop_on_auto_reply: bool = True
    track_opens: bool = False
    track_clicks: bool = False
    sender_filter_status: int = 1  # Active accounts only
    sender_filter_tags: str | None = None
    auto_activate: bool = False


@dataclass
class LeadLoadConfig:
    """Controls lead loading behavior."""
    leads: list[dict] = field(default_factory=list)
    skip_if_in_campaign: bool = True
    skip_if_in_workspace: bool = False
    verify_on_import: bool = False
    create_list_name: str | None = None  # If set, create a new list first
    batch_size: int = INSTANTLY_BULK_LIMIT
    batch_pause_seconds: float = 1.5


# ---------------------------------------------------------------------------
# Result Types
# ---------------------------------------------------------------------------

@dataclass
class CampaignResult:
    campaign_id: str | None = None
    campaign_name: str = ""
    senders_assigned: int = 0
    available_senders: list[str] = field(default_factory=list)


@dataclass
class LeadLoadResult:
    total_leads: int = 0
    unique_leads: int = 0
    duplicates_removed: int = 0
    batches_total: int = 0
    batches_succeeded: int = 0
    batches_failed: int = 0
    list_id: str | None = None
    errors: list[str] = field(default_factory=list)


@dataclass
class BuilderResult:
    campaign: CampaignResult | None = None
    lead_load: LeadLoadResult | None = None
    activated: bool = False
    success: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Campaign Builder Implementation
# ---------------------------------------------------------------------------

class CampaignBuilder:
    """
    Creates a campaign, assigns senders, loads leads, and optionally activates.

    Usage:
        builder = CampaignBuilder(mcp_instantly=instantly_client)
        result = await builder.build(
            campaign_config=CampaignConfig(
                name="Q1 Outreach — VPs",
                subject="Quick question, {{firstName}}",
                body="<p>Hi {{firstName}}, ...</p>",
                sequence_steps=[
                    SequenceStep(subject="Following up", body="<p>...</p>", delay_days=3),
                ],
            ),
            lead_config=LeadLoadConfig(leads=my_5000_leads),
        )
    """

    def __init__(self, mcp_instantly: Any):
        self.instantly = mcp_instantly

    # -- Step 1 & 2: Create campaign + assign senders --
    async def create_campaign(self, config: CampaignConfig) -> CampaignResult:
        """Two-step campaign creation: discover senders, then assign."""
        result = CampaignResult(campaign_name=config.name)

        # Step 1: Create campaign (discovers available senders)
        create_params: dict[str, Any] = {
            "name": config.name,
            "subject": config.subject,
            "body": config.body,
            "daily_limit": config.daily_limit_per_account,
            "email_gap": config.email_gap_minutes,
            "timezone": config.timezone,
            "timing_from": config.timing_from,
            "timing_to": config.timing_to,
            "stop_on_reply": config.stop_on_reply,
            "stop_on_auto_reply": config.stop_on_auto_reply,
            "track_opens": config.track_opens,
            "track_clicks": config.track_clicks,
        }

        # Multi-step sequences
        if config.sequence_steps:
            total_steps = 1 + len(config.sequence_steps)
            create_params["sequence_steps"] = min(total_steps, 10)
            create_params["step_delay_days"] = config.sequence_steps[0].delay_days
            create_params["sequence_subjects"] = [
                s.subject for s in config.sequence_steps
            ]
            create_params["sequence_bodies"] = [
                s.body for s in config.sequence_steps
            ]

        logger.info("Creating campaign '%s' (Step 1: discover senders)...", config.name)
        step1_response = await self.instantly.create_campaign(params=create_params)

        campaign_id = step1_response.get("id") or step1_response.get("campaign_id")
        result.campaign_id = campaign_id

        # Discover eligible senders
        eligible_senders = step1_response.get("eligible_senders", [])
        if not eligible_senders:
            # Fall back to listing active accounts
            logger.info("No eligible senders in response, listing active accounts...")
            accounts_response = await self.instantly.list_accounts(
                params={"status": config.sender_filter_status, "limit": 100}
            )
            accounts = accounts_response.get("items", [])
            eligible_senders = [
                a.get("email") for a in accounts if a.get("email")
            ]
            if config.sender_filter_tags:
                # Additional filtering would happen here
                pass

        result.available_senders = eligible_senders

        if eligible_senders and campaign_id:
            # Step 2: Assign senders
            logger.info(
                "Assigning %d senders to campaign %s...",
                len(eligible_senders),
                campaign_id,
            )
            assign_params = {
                "name": config.name,
                "subject": config.subject,
                "body": config.body,
                "email_list": eligible_senders,
            }
            await self.instantly.create_campaign(params=assign_params)
            result.senders_assigned = len(eligible_senders)
        else:
            logger.warning("No eligible senders found — campaign created without senders")

        logger.info(
            "Campaign '%s' created (ID: %s, senders: %d)",
            config.name,
            campaign_id,
            result.senders_assigned,
        )
        return result

    # -- Step 3: Deduplicate leads --
    @staticmethod
    def deduplicate_leads(leads: list[dict]) -> tuple[list[dict], int]:
        """Remove duplicate leads by email, case-insensitive."""
        seen: set[str] = set()
        unique: list[dict] = []
        for lead in leads:
            email = (lead.get("email") or "").strip().lower()
            if not email:
                continue
            if email not in seen:
                seen.add(email)
                unique.append(lead)
        removed = len(leads) - len(unique)
        return unique, removed

    # -- Step 4: Bulk load leads --
    async def load_leads(
        self,
        campaign_id: str,
        config: LeadLoadConfig,
    ) -> LeadLoadResult:
        """Bulk-load leads into the campaign in batches of ≤1,000."""
        result = LeadLoadResult(total_leads=len(config.leads))

        # Deduplicate
        leads, dupes_removed = self.deduplicate_leads(config.leads)
        result.unique_leads = len(leads)
        result.duplicates_removed = dupes_removed

        if not leads:
            result.errors.append("No valid leads to import (all empty or duplicate)")
            return result

        # Optional: create a holding list first
        if config.create_list_name:
            logger.info("Creating lead list '%s'...", config.create_list_name)
            list_response = await self.instantly.create_lead_list(
                params={"name": config.create_list_name}
            )
            result.list_id = list_response.get("id")

        # Batch and import
        batch_size = min(config.batch_size, INSTANTLY_BULK_LIMIT)
        batches = [leads[i : i + batch_size] for i in range(0, len(leads), batch_size)]
        result.batches_total = len(batches)

        logger.info(
            "Loading %d leads in %d batches (≤%d each) into campaign %s",
            len(leads),
            len(batches),
            batch_size,
            campaign_id,
        )

        for idx, batch in enumerate(batches):
            try:
                params: dict[str, Any] = {
                    "leads": batch,
                    "campaign_id": campaign_id,
                    "skip_if_in_campaign": config.skip_if_in_campaign,
                }
                if config.skip_if_in_workspace:
                    params["skip_if_in_workspace"] = True
                if config.verify_on_import:
                    params["verify_leads_on_import"] = True

                await self.instantly.add_leads_bulk(params=params)
                result.batches_succeeded += 1
                logger.info(
                    "Batch %d/%d loaded (%d leads)",
                    idx + 1,
                    len(batches),
                    len(batch),
                )
            except Exception as exc:
                result.batches_failed += 1
                result.errors.append(f"Batch {idx + 1}: {str(exc)}")
                logger.error("Batch %d failed: %s", idx + 1, exc)

            # Pause between batches to respect rate limits
            if idx < len(batches) - 1:
                await asyncio.sleep(config.batch_pause_seconds)

        return result

    # -- Step 5: Activate campaign --
    async def activate(self, campaign_id: str) -> bool:
        """Activate the campaign to start sending."""
        try:
            await self.instantly.activate_campaign(params={"campaign_id": campaign_id})
            logger.info("Campaign %s activated", campaign_id)
            return True
        except Exception as exc:
            logger.error("Failed to activate campaign %s: %s", campaign_id, exc)
            return False

    # -- Full build orchestration --
    async def build(
        self,
        campaign_config: CampaignConfig,
        lead_config: LeadLoadConfig,
    ) -> BuilderResult:
        """Run the full campaign build + lead load workflow."""
        result = BuilderResult()

        try:
            # Create campaign
            result.campaign = await self.create_campaign(campaign_config)
            campaign_id = result.campaign.campaign_id

            if not campaign_id:
                result.error = "Campaign creation returned no ID"
                return result

            # Load leads
            result.lead_load = await self.load_leads(campaign_id, lead_config)

            # Optionally activate
            if campaign_config.auto_activate and result.lead_load.batches_failed == 0:
                result.activated = await self.activate(campaign_id)

            result.success = result.lead_load.batches_failed == 0

        except Exception as exc:
            result.error = str(exc)
            logger.exception("Campaign build failed: %s", exc)

        return result
