"""
Skill 5: Full Prospecting Autopilot
====================================
End-to-end orchestration: Clay prospecting → enrichment → scoring →
campaign creation → lead loading → activation → monitoring.

This is the master skill that composes Skills 1–4 into a single
autonomous pipeline for up to 5,000 leads.

Workflow:
  1. Accept a list of target companies + ICP filters
  2. Prospect contacts via Clay across all target companies
  3. Enrich contacts with emails, work history, company signals
  4. Score and segment leads (Hot / Warm / Nurture / Disqualified)
  5. Create tiered Instantly campaigns with personalized sequences
  6. Bulk-load leads into the correct campaign tiers
  7. Activate campaigns
  8. Return a full execution report

MCP Tools Used (all of Skills 1-4):
  - mcp__Clay__find-and-enrich-contacts-at-company
  - mcp__Clay__add-contact-data-points
  - mcp__Clay__add-company-data-points
  - mcp__Clay__get-task
  - mcp__Instantly__create_campaign
  - mcp__Instantly__list_accounts
  - mcp__Instantly__create_lead_list
  - mcp__Instantly__add_leads_to_campaign_or_list_bulk
  - mcp__Instantly__activate_campaign
  - mcp__Instantly__move_leads_to_campaign_or_list
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from skills.lead_enrichment_pipeline import (
    LeadEnrichmentPipeline,
    PipelineConfig,
    EnrichmentConfig,
    ImportConfig,
)
from skills.campaign_builder import (
    CampaignBuilder,
    CampaignConfig,
    SequenceStep,
    LeadLoadConfig,
)
from skills.lead_scoring_engine import (
    LeadScoringEngine,
    ScoringConfig,
    ScoringRule,
    TierThreshold,
    SegmentRouting,
    LeadTier,
    ScoredLead,
    DEFAULT_SCORING_RULES,
)

logger = logging.getLogger(__name__)

MAX_LEADS_PER_RUN = 5000
COMPANIES_PER_BATCH = 10  # Clay searches per concurrent batch


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class TargetCompany:
    """A single target company to prospect."""
    domain: str
    contact_filters: dict[str, Any] = field(default_factory=dict)


@dataclass
class CampaignTemplate:
    """Email template for a specific lead tier."""
    tier: LeadTier
    name_prefix: str
    subject: str
    body: str  # HTML
    followups: list[SequenceStep] = field(default_factory=list)
    daily_limit: int = 30
    email_gap: int = 10


@dataclass
class AutopilotConfig:
    """Master configuration for the full autopilot."""
    # Prospecting targets
    target_companies: list[TargetCompany] = field(default_factory=list)
    default_contact_filters: dict[str, Any] = field(default_factory=dict)

    # Enrichment
    enrich_emails: bool = True
    enrich_work_history: bool = True
    enrich_company_signals: bool = True

    # Scoring
    scoring_rules: list[ScoringRule] = field(
        default_factory=lambda: list(DEFAULT_SCORING_RULES)
    )
    tier_thresholds: TierThreshold = field(default_factory=TierThreshold)

    # Campaign templates (one per tier that should get a campaign)
    campaign_templates: list[CampaignTemplate] = field(default_factory=list)

    # Disqualified leads go here
    disqualified_list_name: str = "Autopilot — Disqualified"

    # Execution
    max_leads: int = MAX_LEADS_PER_RUN
    auto_activate: bool = False
    run_name: str = ""  # Optional label for this run

    # Concurrency
    max_concurrent_company_searches: int = 5
    batch_pause_seconds: float = 1.5


# ---------------------------------------------------------------------------
# Default campaign templates
# ---------------------------------------------------------------------------

DEFAULT_TEMPLATES = [
    CampaignTemplate(
        tier=LeadTier.HOT,
        name_prefix="Autopilot Hot",
        subject="{{firstName}}, quick question about {{companyName}}",
        body=(
            "<p>Hi {{firstName}},</p>"
            "<p>I noticed {{companyName}} is growing fast — congrats on the momentum. "
            "We've been helping similar companies with [value prop].</p>"
            "<p>Would a 15-min call this week make sense?</p>"
            "<p>Best,<br>{{senderName}}</p>"
        ),
        followups=[
            SequenceStep(
                subject="Re: {{firstName}}, quick question about {{companyName}}",
                body="<p>Hi {{firstName}}, just bumping this up. Any interest?</p>",
                delay_days=3,
            ),
            SequenceStep(
                subject="Last try, {{firstName}}",
                body=(
                    "<p>Hi {{firstName}},</p>"
                    "<p>I'll keep this short — would it make sense to connect for "
                    "15 minutes this week? If not, no worries at all.</p>"
                ),
                delay_days=5,
            ),
        ],
        daily_limit=40,
        email_gap=8,
    ),
    CampaignTemplate(
        tier=LeadTier.WARM,
        name_prefix="Autopilot Warm",
        subject="{{firstName}} — thought this might be relevant",
        body=(
            "<p>Hi {{firstName}},</p>"
            "<p>I came across {{companyName}} and thought there might be "
            "a fit for what we're building at [Company].</p>"
            "<p>Would you be open to a brief intro call?</p>"
            "<p>Cheers,<br>{{senderName}}</p>"
        ),
        followups=[
            SequenceStep(
                subject="Following up — {{companyName}}",
                body="<p>Hi {{firstName}}, circling back on this. Any thoughts?</p>",
                delay_days=4,
            ),
        ],
        daily_limit=30,
        email_gap=10,
    ),
    CampaignTemplate(
        tier=LeadTier.NURTURE,
        name_prefix="Autopilot Nurture",
        subject="Resource for {{companyName}} — no strings attached",
        body=(
            "<p>Hi {{firstName}},</p>"
            "<p>I thought this resource might be useful for your team at "
            "{{companyName}}: [link to content].</p>"
            "<p>Happy to chat if you find it interesting.</p>"
            "<p>Best,<br>{{senderName}}</p>"
        ),
        followups=[],
        daily_limit=25,
        email_gap=12,
    ),
]


# ---------------------------------------------------------------------------
# Result Types
# ---------------------------------------------------------------------------

@dataclass
class ProspectingPhaseResult:
    """Results from the prospecting + enrichment phase."""
    companies_searched: int = 0
    total_contacts_found: int = 0
    contacts_with_email: int = 0
    clay_task_ids: list[str] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)


@dataclass
class ScoringPhaseResult:
    """Results from the scoring + segmentation phase."""
    total_scored: int = 0
    hot: int = 0
    warm: int = 0
    nurture: int = 0
    disqualified: int = 0


@dataclass
class CampaignPhaseResult:
    """Results from the campaign creation + lead loading phase."""
    campaigns_created: list[dict] = field(default_factory=list)
    total_leads_loaded: int = 0
    leads_per_tier: dict[str, int] = field(default_factory=dict)
    campaigns_activated: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class AutopilotReport:
    """Full execution report."""
    run_name: str = ""
    started_at: str = ""
    completed_at: str = ""
    duration_seconds: float = 0
    prospecting: ProspectingPhaseResult = field(default_factory=ProspectingPhaseResult)
    scoring: ScoringPhaseResult = field(default_factory=ScoringPhaseResult)
    campaigns: CampaignPhaseResult = field(default_factory=CampaignPhaseResult)
    success: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Autopilot Implementation
# ---------------------------------------------------------------------------

class ProspectingAutopilot:
    """
    Master orchestrator: prospect → enrich → score → campaign → activate.

    Usage:
        autopilot = ProspectingAutopilot(
            config=AutopilotConfig(
                target_companies=[
                    TargetCompany("stripe.com", {"job_title_keywords": ["VP", "Director"]}),
                    TargetCompany("figma.com", {"job_title_keywords": ["VP", "Director"]}),
                ],
                auto_activate=True,
            ),
            mcp_clay=clay_client,
            mcp_instantly=instantly_client,
        )
        report = await autopilot.run()
    """

    def __init__(
        self,
        config: AutopilotConfig,
        mcp_clay: Any,
        mcp_instantly: Any,
    ):
        self.config = config
        self.clay = mcp_clay
        self.instantly = mcp_instantly

        # Use default templates if none provided
        if not config.campaign_templates:
            config.campaign_templates = list(DEFAULT_TEMPLATES)

    # -----------------------------------------------------------------------
    # Phase 1: Prospect & Enrich
    # -----------------------------------------------------------------------
    async def _search_single_company(self, company: TargetCompany) -> dict:
        """Search + enrich contacts at a single company via Clay."""
        filters = {**self.config.default_contact_filters, **company.contact_filters}

        data_points: dict[str, list] = {}
        contact_dps: list[dict] = []
        if self.config.enrich_emails:
            contact_dps.append({"type": "Email"})
        if self.config.enrich_work_history:
            contact_dps.append({"type": "Summarize Work History"})
        if contact_dps:
            data_points["contactDataPoints"] = contact_dps

        company_dps: list[dict] = []
        if self.config.enrich_company_signals:
            company_dps.extend([
                {"type": "Latest Funding"},
                {"type": "Headcount Growth"},
                {"type": "Tech Stack"},
            ])
        if company_dps:
            data_points["companyDataPoints"] = company_dps

        response = await self.clay.find_and_enrich_contacts_at_company(
            companyIdentifier=company.domain,
            contactFilters=filters or {},
            dataPoints=data_points if data_points else None,
        )
        return response

    async def prospect_and_enrich(self) -> tuple[list[dict], ProspectingPhaseResult]:
        """Search all target companies and collect enriched contacts."""
        result = ProspectingPhaseResult()
        all_contacts: list[dict] = []
        seen_emails: set[str] = set()

        semaphore = asyncio.Semaphore(self.config.max_concurrent_company_searches)

        async def search_company(company: TargetCompany) -> list[dict]:
            async with semaphore:
                try:
                    response = await self._search_single_company(company)
                    task_id = response.get("taskId", "")
                    if task_id:
                        result.clay_task_ids.append(task_id)

                    contacts = response.get("contacts", [])

                    # If contacts aren't inline, poll the task
                    if not contacts and task_id:
                        for _ in range(40):
                            task_result = await self.clay.get_task(task_id=task_id)
                            status = task_result.get("status", "")
                            if status == "completed":
                                contacts = task_result.get(
                                    "contacts", task_result.get("results", [])
                                )
                                break
                            if status in ("failed", "error"):
                                raise RuntimeError(
                                    f"Clay task failed for {company.domain}"
                                )
                            await asyncio.sleep(4)

                    result.companies_searched += 1
                    logger.info(
                        "Found %d contacts at %s", len(contacts), company.domain
                    )
                    return contacts

                except Exception as exc:
                    result.errors.append(f"{company.domain}: {str(exc)}")
                    logger.error("Failed to search %s: %s", company.domain, exc)
                    return []

        # Search all companies with controlled concurrency
        tasks = [search_company(c) for c in self.config.target_companies]
        batch_results = await asyncio.gather(*tasks)

        for contacts in batch_results:
            for contact in contacts:
                email = (
                    contact.get("email") or contact.get("Email") or ""
                ).strip().lower()
                if email and email not in seen_emails:
                    seen_emails.add(email)
                    all_contacts.append(contact)

                # Cap at max_leads
                if len(all_contacts) >= self.config.max_leads:
                    break
            if len(all_contacts) >= self.config.max_leads:
                break

        result.total_contacts_found = len(all_contacts)
        result.contacts_with_email = sum(
            1 for c in all_contacts
            if c.get("email") or c.get("Email")
        )

        logger.info(
            "Prospecting complete: %d contacts from %d companies",
            result.total_contacts_found,
            result.companies_searched,
        )
        return all_contacts, result

    # -----------------------------------------------------------------------
    # Phase 2: Score & Segment
    # -----------------------------------------------------------------------
    def score_and_segment(
        self, contacts: list[dict]
    ) -> tuple[dict[LeadTier, list[ScoredLead]], ScoringPhaseResult]:
        """Score all contacts and group them by tier."""
        result = ScoringPhaseResult()

        # Build a temporary scoring engine for the scoring logic
        engine = LeadScoringEngine(
            config=ScoringConfig(rules=self.config.scoring_rules, thresholds=self.config.tier_thresholds),
            mcp_instantly=self.instantly,
            mcp_clay=self.clay,
        )

        scored = engine.score_all(contacts)
        result.total_scored = len(scored)

        # Group by tier
        tier_groups: dict[LeadTier, list[ScoredLead]] = {
            LeadTier.HOT: [],
            LeadTier.WARM: [],
            LeadTier.NURTURE: [],
            LeadTier.DISQUALIFIED: [],
        }

        for sl in scored:
            tier_groups[sl.tier].append(sl)

        result.hot = len(tier_groups[LeadTier.HOT])
        result.warm = len(tier_groups[LeadTier.WARM])
        result.nurture = len(tier_groups[LeadTier.NURTURE])
        result.disqualified = len(tier_groups[LeadTier.DISQUALIFIED])

        logger.info(
            "Scoring complete: %d hot, %d warm, %d nurture, %d disqualified",
            result.hot, result.warm, result.nurture, result.disqualified,
        )
        return tier_groups, result

    # -----------------------------------------------------------------------
    # Phase 3: Create Campaigns & Load Leads
    # -----------------------------------------------------------------------
    async def create_campaigns_and_load(
        self,
        tier_groups: dict[LeadTier, list[ScoredLead]],
    ) -> CampaignPhaseResult:
        """Create a campaign per tier template, then bulk-load leads."""
        result = CampaignPhaseResult()
        builder = CampaignBuilder(mcp_instantly=self.instantly)
        run_label = self.config.run_name or datetime.utcnow().strftime("%Y%m%d_%H%M")

        # Create disqualified list first
        disqualified_list_id: str | None = None
        disqualified_leads = tier_groups.get(LeadTier.DISQUALIFIED, [])
        if disqualified_leads:
            try:
                list_response = await self.instantly.create_lead_list(
                    params={"name": f"{self.config.disqualified_list_name} — {run_label}"}
                )
                disqualified_list_id = list_response.get("id")
            except Exception as exc:
                result.errors.append(f"Failed to create disqualified list: {exc}")

        # Process each tier template
        for template in self.config.campaign_templates:
            tier_leads = tier_groups.get(template.tier, [])
            if not tier_leads:
                continue

            campaign_name = f"{template.name_prefix} — {run_label}"

            try:
                # Create campaign
                campaign_config = CampaignConfig(
                    name=campaign_name,
                    subject=template.subject,
                    body=template.body,
                    sequence_steps=template.followups,
                    daily_limit_per_account=template.daily_limit,
                    email_gap_minutes=template.email_gap,
                    auto_activate=False,  # We'll activate after loading
                )

                build_result = await builder.create_campaign(campaign_config)
                campaign_id = build_result.campaign_id

                if not campaign_id:
                    result.errors.append(f"No campaign ID returned for {campaign_name}")
                    continue

                result.campaigns_created.append({
                    "tier": template.tier.value,
                    "campaign_id": campaign_id,
                    "campaign_name": campaign_name,
                    "senders": build_result.senders_assigned,
                })

                # Transform scored leads to Instantly format
                instantly_leads = LeadEnrichmentPipeline.transform_to_leads(
                    [sl.lead_data for sl in tier_leads]
                )

                # Bulk load leads
                lead_config = LeadLoadConfig(
                    leads=instantly_leads,
                    skip_if_in_campaign=True,
                    batch_size=1000,
                    batch_pause_seconds=self.config.batch_pause_seconds,
                )
                load_result = await builder.load_leads(campaign_id, lead_config)

                result.total_leads_loaded += load_result.unique_leads
                result.leads_per_tier[template.tier.value] = load_result.unique_leads

                if load_result.errors:
                    result.errors.extend(load_result.errors)

                # Activate if configured
                if self.config.auto_activate and load_result.batches_failed == 0:
                    activated = await builder.activate(campaign_id)
                    if activated:
                        result.campaigns_activated += 1

                logger.info(
                    "Campaign '%s' loaded with %d leads",
                    campaign_name,
                    load_result.unique_leads,
                )

            except Exception as exc:
                result.errors.append(f"{campaign_name}: {str(exc)}")
                logger.error("Failed to build campaign %s: %s", campaign_name, exc)

        # Load disqualified leads into their list
        if disqualified_list_id and disqualified_leads:
            dq_leads = LeadEnrichmentPipeline.transform_to_leads(
                [sl.lead_data for sl in disqualified_leads]
            )
            if dq_leads:
                batches = [dq_leads[i:i+1000] for i in range(0, len(dq_leads), 1000)]
                for batch in batches:
                    try:
                        await self.instantly.add_leads_bulk(params={
                            "leads": batch,
                            "list_id": disqualified_list_id,
                            "skip_if_in_campaign": True,
                        })
                    except Exception as exc:
                        result.errors.append(f"Disqualified batch: {str(exc)}")
                    await asyncio.sleep(1.5)

                result.leads_per_tier["disqualified"] = len(dq_leads)

        return result

    # -----------------------------------------------------------------------
    # Main Orchestration
    # -----------------------------------------------------------------------
    async def run(self) -> AutopilotReport:
        """Execute the full prospecting autopilot pipeline."""
        report = AutopilotReport(
            run_name=self.config.run_name or "autopilot",
            started_at=datetime.utcnow().isoformat(),
        )
        start = asyncio.get_event_loop().time()

        try:
            # Phase 1: Prospect & Enrich
            contacts, report.prospecting = await self.prospect_and_enrich()
            if not contacts:
                report.error = "No contacts found across target companies"
                return report

            # Phase 2: Score & Segment
            tier_groups, report.scoring = self.score_and_segment(contacts)

            # Phase 3: Campaign Creation & Lead Loading
            report.campaigns = await self.create_campaigns_and_load(tier_groups)

            report.success = len(report.campaigns.errors) == 0

        except Exception as exc:
            report.error = str(exc)
            logger.exception("Autopilot failed: %s", exc)

        report.completed_at = datetime.utcnow().isoformat()
        report.duration_seconds = asyncio.get_event_loop().time() - start

        logger.info(
            "Autopilot complete: %d contacts → %d leads loaded across %d campaigns [%.1fs]",
            report.prospecting.total_contacts_found,
            report.campaigns.total_leads_loaded,
            len(report.campaigns.campaigns_created),
            report.duration_seconds,
        )
        return report
