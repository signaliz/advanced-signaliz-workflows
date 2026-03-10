"""
Skill 4: Campaign Analytics & Re-engagement Workflow
=====================================================
Pulls Instantly campaign analytics, identifies underperforming segments
and cold leads, then re-engages them via new sequences or list rotation.

Workflow:
  1. Pull campaign-level and daily analytics from Instantly
  2. Identify cold leads (not opened, not replied) across campaigns
  3. Paginate and collect up to 5,000 cold leads
  4. Optionally re-enrich via Clay for updated contact data
  5. Route cold leads to a re-engagement campaign or new list
  6. Generate an analytics report with actionable insights

MCP Tools Used:
  - mcp__Instantly__get_campaign_analytics
  - mcp__Instantly__get_daily_campaign_analytics
  - mcp__Instantly__list_leads (with filters)
  - mcp__Instantly__list_campaigns
  - mcp__Instantly__move_leads_to_campaign_or_list
  - mcp__Instantly__add_leads_to_campaign_or_list_bulk
  - mcp__Clay__find-and-enrich-list-of-contacts
  - mcp__Clay__add-contact-data-points
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class AnalyticsConfig:
    """Controls which campaigns and metrics to analyze."""
    campaign_ids: list[str] = field(default_factory=list)
    analyze_all_active: bool = False  # If True, analyze all active campaigns
    date_range_start: str | None = None  # YYYY-MM-DD
    date_range_end: str | None = None
    cold_lead_filter: str = "FILTER_VAL_NOT_CONTACTED"


@dataclass
class ReengagementConfig:
    """Controls how cold leads are re-engaged."""
    target_campaign_id: str | None = None  # Move cold leads here
    target_list_id: str | None = None      # Or move to a list
    re_enrich_via_clay: bool = False        # Re-enrich before re-engaging
    max_leads_to_reengage: int = 5000
    copy_instead_of_move: bool = True       # Keep originals
    verify_emails_first: bool = False
    batch_size: int = 1000


# ---------------------------------------------------------------------------
# Result Types
# ---------------------------------------------------------------------------

@dataclass
class CampaignMetrics:
    """Analytics snapshot for a single campaign."""
    campaign_id: str
    campaign_name: str = ""
    total_leads: int = 0
    leads_contacted: int = 0
    emails_sent: int = 0
    emails_opened: int = 0
    emails_replied: int = 0
    emails_bounced: int = 0
    open_rate: float = 0.0
    reply_rate: float = 0.0
    bounce_rate: float = 0.0
    cold_leads_count: int = 0


@dataclass
class ReengagementResult:
    leads_collected: int = 0
    leads_re_enriched: int = 0
    leads_routed: int = 0
    target_destination: str = ""
    batches_total: int = 0
    batches_succeeded: int = 0
    batches_failed: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class AnalyticsReport:
    """Full analytics + re-engagement report."""
    generated_at: str = ""
    campaigns_analyzed: int = 0
    campaign_metrics: list[CampaignMetrics] = field(default_factory=list)
    aggregate_open_rate: float = 0.0
    aggregate_reply_rate: float = 0.0
    total_cold_leads: int = 0
    reengagement: ReengagementResult | None = None
    insights: list[str] = field(default_factory=list)
    success: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Engine Implementation
# ---------------------------------------------------------------------------

class CampaignAnalyticsEngine:
    """
    Analyzes campaigns, identifies cold leads, and re-engages them.

    Usage:
        engine = CampaignAnalyticsEngine(
            analytics_config=AnalyticsConfig(campaign_ids=["abc", "def"]),
            reengagement_config=ReengagementConfig(
                target_campaign_id="re-engage-campaign-id",
            ),
            mcp_instantly=instantly_client,
            mcp_clay=clay_client,
        )
        report = await engine.run()
    """

    def __init__(
        self,
        analytics_config: AnalyticsConfig,
        reengagement_config: ReengagementConfig,
        mcp_instantly: Any,
        mcp_clay: Any | None = None,
    ):
        self.analytics = analytics_config
        self.reengagement = reengagement_config
        self.instantly = mcp_instantly
        self.clay = mcp_clay

    # -- Step 1: Discover campaigns --
    async def discover_campaigns(self) -> list[str]:
        """Get campaign IDs to analyze."""
        if self.analytics.campaign_ids:
            return self.analytics.campaign_ids

        if self.analytics.analyze_all_active:
            campaign_ids: list[str] = []
            cursor: str | None = None

            while True:
                params: dict[str, Any] = {"limit": 100}
                if cursor:
                    params["starting_after"] = cursor

                response = await self.instantly.list_campaigns(params=params)
                items = response.get("items", [])

                for c in items:
                    # Only include active campaigns
                    status = c.get("status", "")
                    if status in ("active", "1", 1):
                        cid = c.get("id") or c.get("campaign_id")
                        if cid:
                            campaign_ids.append(cid)

                next_cursor = (
                    response.get("pagination", {}).get("next_starting_after")
                )
                if not next_cursor or not items:
                    break
                cursor = next_cursor

            logger.info("Discovered %d active campaigns", len(campaign_ids))
            return campaign_ids

        return []

    # -- Step 2: Pull analytics per campaign --
    async def get_campaign_metrics(self, campaign_id: str) -> CampaignMetrics:
        """Fetch analytics for a single campaign."""
        metrics = CampaignMetrics(campaign_id=campaign_id)

        try:
            response = await self.instantly.get_campaign_analytics(
                params={"campaign_id": campaign_id}
            )

            metrics.campaign_name = response.get("name", campaign_id)
            metrics.total_leads = response.get("total_leads", 0)
            metrics.leads_contacted = response.get("leads_contacted", 0)
            metrics.emails_sent = response.get("emails_sent", 0)
            metrics.emails_opened = response.get("emails_opened", 0)
            metrics.emails_replied = response.get("emails_replied", 0)
            metrics.emails_bounced = response.get("bounced", 0)

            if metrics.emails_sent > 0:
                metrics.open_rate = metrics.emails_opened / metrics.emails_sent
                metrics.reply_rate = metrics.emails_replied / metrics.emails_sent
                metrics.bounce_rate = metrics.emails_bounced / metrics.emails_sent

        except Exception as exc:
            logger.warning("Failed to get analytics for %s: %s", campaign_id, exc)

        return metrics

    # -- Step 3: Collect cold leads --
    async def collect_cold_leads(self, campaign_ids: list[str]) -> list[dict]:
        """Paginate through campaigns to collect cold (uncontacted) leads."""
        all_cold: list[dict] = []
        seen_emails: set[str] = set()

        for cid in campaign_ids:
            cursor: str | None = None

            while len(all_cold) < self.reengagement.max_leads_to_reengage:
                params: dict[str, Any] = {
                    "campaign": cid,
                    "filter": self.analytics.cold_lead_filter,
                    "limit": 100,
                }
                if cursor:
                    params["starting_after"] = cursor

                response = await self.instantly.list_leads(params=params)
                items = response.get("items", [])

                for lead in items:
                    email = (lead.get("email") or "").lower()
                    if email and email not in seen_emails:
                        seen_emails.add(email)
                        lead["_source_campaign"] = cid
                        all_cold.append(lead)

                next_cursor = (
                    response.get("pagination", {}).get("next_starting_after")
                )
                if not next_cursor or not items:
                    break
                cursor = next_cursor

            if len(all_cold) >= self.reengagement.max_leads_to_reengage:
                break

        logger.info("Collected %d cold leads across %d campaigns", len(all_cold), len(campaign_ids))
        return all_cold[: self.reengagement.max_leads_to_reengage]

    # -- Step 4: Re-enrich cold leads via Clay --
    async def re_enrich(self, leads: list[dict]) -> list[dict]:
        """Optionally re-enrich leads for updated emails/data."""
        if not self.reengagement.re_enrich_via_clay or not self.clay:
            return leads

        contacts = []
        for lead in leads[:200]:  # Clay practical batch limit
            name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip()
            domain = lead.get("website") or lead.get("company_name", "")
            if name and domain:
                contacts.append({"contactName": name, "companyIdentifier": domain})

        if contacts:
            try:
                response = await self.clay.find_and_enrich_list_of_contacts(
                    contactIdentifiers=contacts,
                    dataPoints={"contactDataPoints": [{"type": "Email"}]},
                )
                task_id = response.get("taskId")
                if task_id:
                    for _ in range(30):
                        result = await self.clay.get_task(task_id=task_id)
                        if result.get("status") == "completed":
                            enriched = result.get("contacts", [])
                            # Merge updated emails back
                            email_map = {}
                            for e in enriched:
                                old_email = (e.get("original_email") or "").lower()
                                new_email = (e.get("email") or e.get("Email") or "").lower()
                                if old_email and new_email:
                                    email_map[old_email] = new_email

                            for lead in leads:
                                le = (lead.get("email") or "").lower()
                                if le in email_map:
                                    lead["email"] = email_map[le]
                            break
                        await asyncio.sleep(3)
            except Exception as exc:
                logger.warning("Re-enrichment failed: %s", exc)

        return leads

    # -- Step 5: Route cold leads to re-engagement destination --
    async def route_cold_leads(self, leads: list[dict]) -> ReengagementResult:
        """Move/copy cold leads to re-engagement campaign or list."""
        result = ReengagementResult(leads_collected=len(leads))

        destination_id = (
            self.reengagement.target_campaign_id
            or self.reengagement.target_list_id
        )
        if not destination_id:
            result.errors.append("No re-engagement destination configured")
            return result

        result.target_destination = destination_id

        # Use move_leads for leads with IDs
        lead_ids = [
            l.get("id") or l.get("lead_id")
            for l in leads
            if l.get("id") or l.get("lead_id")
        ]

        if lead_ids:
            # Batch the move operation
            batch_size = self.reengagement.batch_size
            batches = [lead_ids[i : i + batch_size] for i in range(0, len(lead_ids), batch_size)]
            result.batches_total = len(batches)

            for idx, batch in enumerate(batches):
                try:
                    params: dict[str, Any] = {
                        "ids": batch,
                        "copy_leads": self.reengagement.copy_instead_of_move,
                    }
                    if self.reengagement.target_campaign_id:
                        params["to_campaign_id"] = self.reengagement.target_campaign_id
                    else:
                        params["to_list_id"] = self.reengagement.target_list_id

                    await self.instantly.move_leads(params=params)
                    result.batches_succeeded += 1
                    result.leads_routed += len(batch)
                    logger.info("Re-engagement batch %d/%d done", idx + 1, len(batches))
                except Exception as exc:
                    result.batches_failed += 1
                    result.errors.append(f"Batch {idx + 1}: {str(exc)}")

                if idx < len(batches) - 1:
                    await asyncio.sleep(1.5)

        return result

    # -- Step 6: Generate insights --
    @staticmethod
    def generate_insights(metrics: list[CampaignMetrics]) -> list[str]:
        """Generate actionable insights from campaign metrics."""
        insights: list[str] = []

        for m in metrics:
            if m.bounce_rate > 0.10:
                insights.append(
                    f"[{m.campaign_name}] High bounce rate ({m.bounce_rate:.0%}) "
                    f"— consider email verification before sending."
                )
            if m.open_rate < 0.15 and m.emails_sent > 50:
                insights.append(
                    f"[{m.campaign_name}] Low open rate ({m.open_rate:.0%}) "
                    f"— test subject line variations."
                )
            if m.reply_rate < 0.02 and m.emails_sent > 100:
                insights.append(
                    f"[{m.campaign_name}] Very low reply rate ({m.reply_rate:.1%}) "
                    f"— review email body copy and personalization."
                )
            if m.open_rate > 0.50 and m.reply_rate < 0.05:
                insights.append(
                    f"[{m.campaign_name}] Opens are strong ({m.open_rate:.0%}) but "
                    f"replies are weak ({m.reply_rate:.1%}) — CTA may need work."
                )

        if not insights:
            insights.append("All campaigns performing within normal ranges.")

        return insights

    # -- Full orchestration --
    async def run(self) -> AnalyticsReport:
        """Execute the full analytics + re-engagement workflow."""
        report = AnalyticsReport(generated_at=datetime.utcnow().isoformat())

        try:
            # Discover campaigns
            campaign_ids = await self.discover_campaigns()
            if not campaign_ids:
                report.error = "No campaigns to analyze"
                return report

            report.campaigns_analyzed = len(campaign_ids)

            # Pull metrics (parallel)
            metrics_tasks = [self.get_campaign_metrics(cid) for cid in campaign_ids]
            report.campaign_metrics = await asyncio.gather(*metrics_tasks)

            # Aggregate rates
            total_sent = sum(m.emails_sent for m in report.campaign_metrics)
            total_opened = sum(m.emails_opened for m in report.campaign_metrics)
            total_replied = sum(m.emails_replied for m in report.campaign_metrics)
            if total_sent > 0:
                report.aggregate_open_rate = total_opened / total_sent
                report.aggregate_reply_rate = total_replied / total_sent

            # Collect cold leads
            cold_leads = await self.collect_cold_leads(campaign_ids)
            report.total_cold_leads = len(cold_leads)

            # Re-enrich if configured
            if self.reengagement.re_enrich_via_clay:
                cold_leads = await self.re_enrich(cold_leads)

            # Route to re-engagement
            if cold_leads and (
                self.reengagement.target_campaign_id
                or self.reengagement.target_list_id
            ):
                report.reengagement = await self.route_cold_leads(cold_leads)

            # Generate insights
            report.insights = self.generate_insights(report.campaign_metrics)
            report.success = True

        except Exception as exc:
            report.error = str(exc)
            logger.exception("Analytics engine failed: %s", exc)

        return report
