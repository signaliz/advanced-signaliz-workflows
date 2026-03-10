"""
Skill 3: Lead Scoring & Segmentation Engine
============================================
Uses Clay enrichment signals + Signaliz intent data to score, rank,
and segment leads, then routes them to the right Instantly campaigns.

Workflow:
  1. Pull leads from Instantly list/campaign (paginated, up to 5,000)
  2. Enrich via Clay for scoring signals (title seniority, company size,
     tech stack, funding, headcount growth)
  3. Apply configurable scoring rules
  4. Segment leads into tiers (Hot / Warm / Nurture / Disqualified)
  5. Route each segment to its designated Instantly campaign
  6. Return scored + segmented summary

MCP Tools Used:
  - mcp__Instantly__list_leads
  - mcp__Clay__find-and-enrich-list-of-contacts
  - mcp__Clay__add-contact-data-points
  - mcp__Clay__add-company-data-points
  - mcp__Clay__get-task
  - mcp__Instantly__move_leads_to_campaign_or_list
  - mcp__Instantly__update_lead
"""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Scoring Models
# ---------------------------------------------------------------------------

class LeadTier(str, Enum):
    HOT = "hot"
    WARM = "warm"
    NURTURE = "nurture"
    DISQUALIFIED = "disqualified"


@dataclass
class ScoringRule:
    """A single scoring rule that adds/subtracts points."""
    name: str
    field: str                    # dot-path into lead/enrichment data
    condition: str                # "contains", "gte", "lte", "equals", "regex", "exists"
    value: Any = None             # comparison value
    points: int = 0              # positive or negative

    def evaluate(self, data: dict) -> int:
        """Evaluate this rule against a lead's data. Returns points or 0."""
        actual = _extract_nested(data, self.field)
        if actual is None and self.condition != "exists":
            return 0

        if self.condition == "contains" and isinstance(actual, str):
            if self.value and self.value.lower() in actual.lower():
                return self.points
        elif self.condition == "equals":
            if str(actual).lower() == str(self.value).lower():
                return self.points
        elif self.condition == "gte":
            try:
                if float(actual) >= float(self.value):
                    return self.points
            except (ValueError, TypeError):
                pass
        elif self.condition == "lte":
            try:
                if float(actual) <= float(self.value):
                    return self.points
            except (ValueError, TypeError):
                pass
        elif self.condition == "regex":
            if isinstance(actual, str) and re.search(str(self.value), actual, re.I):
                return self.points
        elif self.condition == "exists":
            if actual is not None and actual != "":
                return self.points

        return 0


@dataclass
class TierThreshold:
    """Maps score ranges to lead tiers."""
    hot_min: int = 80
    warm_min: int = 50
    nurture_min: int = 20
    # Below nurture_min → disqualified


@dataclass
class SegmentRouting:
    """Maps each tier to an Instantly campaign or list."""
    hot_campaign_id: str | None = None
    warm_campaign_id: str | None = None
    nurture_campaign_id: str | None = None
    disqualified_list_id: str | None = None


# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

DEFAULT_SCORING_RULES = [
    # Title seniority signals
    ScoringRule("C-Suite", "job_title", "regex", r"^(CEO|CTO|CFO|COO|CMO|CRO|CIO)", 25),
    ScoringRule("VP-level", "job_title", "regex", r"(VP|Vice President)", 20),
    ScoringRule("Director-level", "job_title", "contains", "Director", 15),
    ScoringRule("Manager-level", "job_title", "contains", "Manager", 10),
    ScoringRule("Intern penalty", "job_title", "contains", "Intern", -30),

    # Company signals
    ScoringRule("Has funding", "latest_funding", "exists", None, 15),
    ScoringRule("Growing headcount", "headcount_growth", "gte", 10, 10),
    ScoringRule("Shrinking headcount", "headcount_growth", "lte", -10, -15),
    ScoringRule("Has tech stack match", "tech_stack", "exists", None, 5),

    # Contact quality
    ScoringRule("Has email", "email", "exists", None, 10),
    ScoringRule("Has LinkedIn", "linkedin_url", "exists", None, 5),
    ScoringRule("Has phone", "phone", "exists", None, 5),
]


@dataclass
class ScoringConfig:
    """Full scoring engine configuration."""
    source_campaign_id: str | None = None
    source_list_id: str | None = None
    rules: list[ScoringRule] = field(default_factory=lambda: list(DEFAULT_SCORING_RULES))
    thresholds: TierThreshold = field(default_factory=TierThreshold)
    routing: SegmentRouting = field(default_factory=SegmentRouting)
    enrich_for_scoring: bool = True  # Enrich via Clay before scoring
    max_leads: int = 5000
    page_size: int = 100


# ---------------------------------------------------------------------------
# Result Types
# ---------------------------------------------------------------------------

@dataclass
class ScoredLead:
    """A lead with its computed score and tier."""
    lead_data: dict
    score: int
    tier: LeadTier
    rule_hits: list[str] = field(default_factory=list)


@dataclass
class SegmentSummary:
    hot: int = 0
    warm: int = 0
    nurture: int = 0
    disqualified: int = 0

    @property
    def total(self) -> int:
        return self.hot + self.warm + self.nurture + self.disqualified


@dataclass
class ScoringResult:
    total_leads_processed: int = 0
    segments: SegmentSummary = field(default_factory=SegmentSummary)
    scored_leads: list[ScoredLead] = field(default_factory=list)
    routing_results: dict[str, int] = field(default_factory=dict)  # tier → count moved
    success: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Engine Implementation
# ---------------------------------------------------------------------------

class LeadScoringEngine:
    """
    Scores and segments up to 5,000 leads using enrichment signals.

    Usage:
        engine = LeadScoringEngine(
            config=ScoringConfig(
                source_campaign_id="abc-123",
                routing=SegmentRouting(
                    hot_campaign_id="hot-campaign-id",
                    warm_campaign_id="warm-campaign-id",
                ),
            ),
            mcp_instantly=instantly_client,
            mcp_clay=clay_client,
        )
        result = await engine.run()
    """

    def __init__(
        self,
        config: ScoringConfig,
        mcp_instantly: Any,
        mcp_clay: Any,
    ):
        self.config = config
        self.instantly = mcp_instantly
        self.clay = mcp_clay

    # -- Step 1: Pull leads from Instantly --
    async def fetch_leads(self) -> list[dict]:
        """Paginate through Instantly to collect all leads."""
        all_leads: list[dict] = []
        cursor: str | None = None

        while len(all_leads) < self.config.max_leads:
            params: dict[str, Any] = {"limit": self.config.page_size}
            if self.config.source_campaign_id:
                params["campaign"] = self.config.source_campaign_id
            if self.config.source_list_id:
                params["list_id"] = self.config.source_list_id
            if cursor:
                params["starting_after"] = cursor

            response = await self.instantly.list_leads(params=params)
            items = response.get("items", [])
            all_leads.extend(items)

            # Check for next page
            pagination = response.get("pagination", {})
            next_cursor = pagination.get("next_starting_after")
            if not next_cursor or not items:
                break
            cursor = next_cursor

        # Cap
        if len(all_leads) > self.config.max_leads:
            all_leads = all_leads[: self.config.max_leads]

        logger.info("Fetched %d leads from Instantly", len(all_leads))
        return all_leads

    # -- Step 2: Enrich leads via Clay --
    async def enrich_leads(self, leads: list[dict]) -> list[dict]:
        """Batch-enrich leads through Clay for scoring signals."""
        if not self.config.enrich_for_scoring:
            return leads

        # Build contact identifiers for Clay
        contacts = []
        for lead in leads:
            name = f"{lead.get('first_name', '')} {lead.get('last_name', '')}".strip()
            company = (
                lead.get("website")
                or lead.get("company_name", "").lower().replace(" ", "") + ".com"
            )
            if name and company:
                contacts.append({
                    "contactName": name,
                    "companyIdentifier": company,
                })

        if not contacts:
            logger.warning("No contacts eligible for Clay enrichment")
            return leads

        # Enrich in chunks (Clay can handle batches)
        chunk_size = 50  # Clay's practical limit per call
        enriched_data: list[dict] = []

        for i in range(0, len(contacts), chunk_size):
            chunk = contacts[i : i + chunk_size]
            try:
                response = await self.clay.find_and_enrich_list_of_contacts(
                    contactIdentifiers=chunk,
                    dataPoints={
                        "contactDataPoints": [{"type": "Email"}],
                        "companyDataPoints": [
                            {"type": "Latest Funding"},
                            {"type": "Headcount Growth"},
                            {"type": "Tech Stack"},
                        ],
                    },
                )
                task_id = response.get("taskId")
                if task_id:
                    # Poll for results
                    for _ in range(30):
                        task_result = await self.clay.get_task(task_id=task_id)
                        if task_result.get("status") == "completed":
                            enriched_data.extend(
                                task_result.get("contacts", task_result.get("results", []))
                            )
                            break
                        await asyncio.sleep(3)
            except Exception as exc:
                logger.warning("Clay enrichment chunk failed: %s", exc)

            await asyncio.sleep(1)

        # Merge enrichment data back into leads
        enrichment_by_email: dict[str, dict] = {}
        for ed in enriched_data:
            email = (ed.get("email") or ed.get("Email") or "").lower()
            if email:
                enrichment_by_email[email] = ed

        for lead in leads:
            email = (lead.get("email") or "").lower()
            if email in enrichment_by_email:
                lead.update(enrichment_by_email[email])

        logger.info("Enriched %d/%d leads via Clay", len(enrichment_by_email), len(leads))
        return leads

    # -- Step 3: Score leads --
    def score_lead(self, lead: dict) -> ScoredLead:
        """Apply all scoring rules to a single lead."""
        total_score = 0
        hits: list[str] = []

        for rule in self.config.rules:
            points = rule.evaluate(lead)
            if points != 0:
                total_score += points
                hits.append(f"{rule.name} ({points:+d})")

        # Clamp score 0–100
        total_score = max(0, min(100, total_score))

        # Assign tier
        t = self.config.thresholds
        if total_score >= t.hot_min:
            tier = LeadTier.HOT
        elif total_score >= t.warm_min:
            tier = LeadTier.WARM
        elif total_score >= t.nurture_min:
            tier = LeadTier.NURTURE
        else:
            tier = LeadTier.DISQUALIFIED

        return ScoredLead(
            lead_data=lead,
            score=total_score,
            tier=tier,
            rule_hits=hits,
        )

    def score_all(self, leads: list[dict]) -> list[ScoredLead]:
        """Score and segment all leads."""
        scored = [self.score_lead(lead) for lead in leads]
        scored.sort(key=lambda s: s.score, reverse=True)
        return scored

    # -- Step 4: Route segments to campaigns --
    async def route_segments(self, scored_leads: list[ScoredLead]) -> dict[str, int]:
        """Move scored leads to their designated campaigns/lists."""
        routing = self.config.routing
        tier_map: dict[LeadTier, str | None] = {
            LeadTier.HOT: routing.hot_campaign_id,
            LeadTier.WARM: routing.warm_campaign_id,
            LeadTier.NURTURE: routing.nurture_campaign_id,
            LeadTier.DISQUALIFIED: routing.disqualified_list_id,
        }

        results: dict[str, int] = {}

        for tier, destination_id in tier_map.items():
            if not destination_id:
                continue

            tier_leads = [sl for sl in scored_leads if sl.tier == tier]
            if not tier_leads:
                continue

            lead_ids = [
                sl.lead_data.get("id") or sl.lead_data.get("lead_id")
                for sl in tier_leads
                if sl.lead_data.get("id") or sl.lead_data.get("lead_id")
            ]

            if not lead_ids:
                continue

            # Batch move (Instantly handles large moves as background jobs)
            try:
                params: dict[str, Any] = {"ids": lead_ids, "copy_leads": True}
                if tier == LeadTier.DISQUALIFIED:
                    params["to_list_id"] = destination_id
                else:
                    params["to_campaign_id"] = destination_id

                await self.instantly.move_leads(params=params)
                results[tier.value] = len(lead_ids)
                logger.info(
                    "Routed %d %s leads to %s", len(lead_ids), tier.value, destination_id
                )
            except Exception as exc:
                logger.error("Failed to route %s leads: %s", tier.value, exc)
                results[tier.value] = 0

        return results

    # -- Full orchestration --
    async def run(self) -> ScoringResult:
        """Execute the full scoring & segmentation pipeline."""
        result = ScoringResult()

        try:
            # Fetch
            leads = await self.fetch_leads()
            if not leads:
                result.error = "No leads found in source"
                return result

            # Enrich
            leads = await self.enrich_leads(leads)

            # Score
            scored = self.score_all(leads)
            result.scored_leads = scored
            result.total_leads_processed = len(scored)

            # Tally segments
            for sl in scored:
                if sl.tier == LeadTier.HOT:
                    result.segments.hot += 1
                elif sl.tier == LeadTier.WARM:
                    result.segments.warm += 1
                elif sl.tier == LeadTier.NURTURE:
                    result.segments.nurture += 1
                else:
                    result.segments.disqualified += 1

            logger.info(
                "Scoring complete: %d hot, %d warm, %d nurture, %d disqualified",
                result.segments.hot,
                result.segments.warm,
                result.segments.nurture,
                result.segments.disqualified,
            )

            # Route
            result.routing_results = await self.route_segments(scored)
            result.success = True

        except Exception as exc:
            result.error = str(exc)
            logger.exception("Scoring engine failed: %s", exc)

        return result


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _extract_nested(data: dict, dot_path: str) -> Any | None:
    """Extract a value from a nested dict using a dot-separated path."""
    keys = dot_path.split(".")
    current: Any = data
    for key in keys:
        if isinstance(current, dict):
            current = current.get(key)
        else:
            return None
    return current
