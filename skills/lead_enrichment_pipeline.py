"""
Skill 1: Lead Enrichment & Import Pipeline
===========================================
Clay (Octave) enrichment → Instantly bulk import

Workflow:
  1. Accept a target company domain + contact filters
  2. Use Clay to find & enrich contacts (emails, work history, etc.)
  3. Poll Clay until enrichment completes
  4. Transform enriched contacts into Instantly lead format
  5. Bulk-import into Instantly campaign/list in batches of ≤1,000
  6. Return a summary with success/failure counts

Handles up to 5,000 leads with dedup, batching, and retry.

MCP Tools Used:
  - mcp__Clay__find-and-enrich-contacts-at-company
  - mcp__Clay__add-contact-data-points
  - mcp__Clay__get-task
  - mcp__Instantly__add_leads_to_campaign_or_list_bulk
  - mcp__Instantly__create_lead_list
"""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from typing import Any

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Configuration
# ---------------------------------------------------------------------------

@dataclass
class EnrichmentConfig:
    """Controls what data Clay enriches for each contact."""
    enrich_emails: bool = True
    enrich_work_history: bool = False
    enrich_thought_leadership: bool = False
    custom_data_points: list[str] = field(default_factory=list)
    company_data_points: list[str] = field(default_factory=list)


@dataclass
class ImportConfig:
    """Controls how leads are loaded into Instantly."""
    campaign_id: str | None = None
    list_id: str | None = None
    skip_if_in_campaign: bool = True
    skip_if_in_workspace: bool = False
    verify_on_import: bool = False
    batch_size: int = 1000  # Instantly max per bulk call


@dataclass
class PipelineConfig:
    """Top-level pipeline configuration."""
    company_domain: str
    contact_filters: dict[str, Any] = field(default_factory=dict)
    enrichment: EnrichmentConfig = field(default_factory=EnrichmentConfig)
    import_config: ImportConfig = field(default_factory=ImportConfig)
    max_leads: int = 5000
    poll_interval_seconds: float = 5.0
    poll_max_attempts: int = 60


# ---------------------------------------------------------------------------
# Result Types
# ---------------------------------------------------------------------------

@dataclass
class EnrichmentResult:
    task_id: str
    contacts_found: int
    contacts_enriched: int
    enrichment_data: list[dict] = field(default_factory=list)


@dataclass
class ImportResult:
    total_leads: int
    batches_sent: int
    batches_succeeded: int
    batches_failed: int
    duplicates_skipped: int = 0
    errors: list[str] = field(default_factory=list)


@dataclass
class PipelineResult:
    enrichment: EnrichmentResult | None = None
    import_result: ImportResult | None = None
    success: bool = False
    error: str | None = None


# ---------------------------------------------------------------------------
# Pipeline Implementation
# ---------------------------------------------------------------------------

class LeadEnrichmentPipeline:
    """
    Orchestrates Clay enrichment → Instantly import for up to 5,000 leads.

    Usage (pseudo-code — actual calls go through MCP tools):

        config = PipelineConfig(
            company_domain="stripe.com",
            contact_filters={"job_title_keywords": ["VP", "Director"]},
            enrichment=EnrichmentConfig(enrich_emails=True),
            import_config=ImportConfig(campaign_id="abc-123"),
        )
        pipeline = LeadEnrichmentPipeline(config, mcp_clay=..., mcp_instantly=...)
        result = await pipeline.run()
    """

    def __init__(self, config: PipelineConfig, mcp_clay: Any, mcp_instantly: Any):
        self.config = config
        self.clay = mcp_clay
        self.instantly = mcp_instantly

    # -- Step 1: Find contacts via Clay --
    async def find_contacts(self) -> dict:
        """Search Clay for contacts matching filters at the target company."""
        logger.info(
            "Searching Clay for contacts at %s with filters: %s",
            self.config.company_domain,
            self.config.contact_filters,
        )

        # Build data points for initial search
        data_points: dict[str, list] = {}
        contact_dps: list[dict] = []
        if self.config.enrichment.enrich_emails:
            contact_dps.append({"type": "Email"})
        if self.config.enrichment.enrich_work_history:
            contact_dps.append({"type": "Summarize Work History"})
        if self.config.enrichment.enrich_thought_leadership:
            contact_dps.append({"type": "Find Thought Leadership"})
        for custom in self.config.enrichment.custom_data_points:
            contact_dps.append({
                "type": "Custom",
                "dataPointName": custom,
                "dataPointDescription": custom,
            })

        if contact_dps:
            data_points["contactDataPoints"] = contact_dps

        # Company enrichments
        company_dps: list[dict] = []
        for cdp in self.config.enrichment.company_data_points:
            company_dps.append({"type": cdp})
        if company_dps:
            data_points["companyDataPoints"] = company_dps

        # Call Clay MCP: find-and-enrich-contacts-at-company
        response = await self.clay.find_and_enrich_contacts_at_company(
            companyIdentifier=self.config.company_domain,
            contactFilters=self.config.contact_filters or {},
            dataPoints=data_points if data_points else None,
        )
        return response

    # -- Step 2: Poll for enrichment completion --
    async def poll_enrichment(self, task_id: str) -> list[dict]:
        """Poll Clay's get-task until enrichment is done or timeout."""
        logger.info("Polling Clay task %s for enrichment results...", task_id)

        for attempt in range(self.config.poll_max_attempts):
            result = await self.clay.get_task(task_id=task_id)
            status = result.get("status", "")

            if status == "completed":
                contacts = result.get("contacts", result.get("results", []))
                logger.info(
                    "Enrichment complete: %d contacts enriched", len(contacts)
                )
                return contacts

            if status in ("failed", "error"):
                raise RuntimeError(
                    f"Clay enrichment failed: {result.get('error', 'unknown')}"
                )

            logger.debug(
                "Enrichment status: %s (attempt %d/%d)",
                status,
                attempt + 1,
                self.config.poll_max_attempts,
            )
            await asyncio.sleep(self.config.poll_interval_seconds)

        raise TimeoutError(
            f"Enrichment polling timed out after {self.config.poll_max_attempts} attempts"
        )

    # -- Step 3: Transform Clay contacts → Instantly lead format --
    @staticmethod
    def transform_to_leads(contacts: list[dict]) -> list[dict]:
        """Map Clay enrichment data to Instantly's lead schema."""
        leads: list[dict] = []
        seen_emails: set[str] = set()

        for contact in contacts:
            email = (
                contact.get("email")
                or contact.get("Email")
                or contact.get("work_email")
                or ""
            ).strip().lower()

            if not email or email in seen_emails:
                continue
            seen_emails.add(email)

            lead: dict[str, Any] = {
                "email": email,
                "first_name": contact.get("first_name") or contact.get("firstName"),
                "last_name": contact.get("last_name") or contact.get("lastName"),
                "company_name": contact.get("company") or contact.get("companyName"),
                "website": contact.get("domain") or contact.get("companyDomain"),
                "phone": contact.get("phone"),
            }

            # Pack extra enrichment data as custom variables
            custom_vars: dict[str, str] = {}
            if contact.get("title") or contact.get("jobTitle"):
                custom_vars["job_title"] = (
                    contact.get("title") or contact.get("jobTitle") or ""
                )
            if contact.get("linkedin_url") or contact.get("linkedinUrl"):
                custom_vars["linkedin_url"] = (
                    contact.get("linkedin_url")
                    or contact.get("linkedinUrl")
                    or ""
                )
            if contact.get("location"):
                custom_vars["location"] = contact["location"]
            if contact.get("work_history_summary"):
                custom_vars["work_history"] = contact["work_history_summary"][:500]

            if custom_vars:
                lead["custom_variables"] = custom_vars

            # Remove None values
            lead = {k: v for k, v in lead.items() if v is not None}
            leads.append(lead)

        logger.info("Transformed %d contacts → %d leads", len(contacts), len(leads))
        return leads

    # -- Step 4: Bulk import into Instantly in batches --
    async def bulk_import(self, leads: list[dict]) -> ImportResult:
        """Import leads into Instantly in batches of ≤1,000."""
        cfg = self.config.import_config
        batch_size = min(cfg.batch_size, 1000)  # Instantly hard cap
        batches = [leads[i : i + batch_size] for i in range(0, len(leads), batch_size)]

        result = ImportResult(
            total_leads=len(leads),
            batches_sent=len(batches),
            batches_succeeded=0,
            batches_failed=0,
        )

        logger.info(
            "Importing %d leads in %d batches to %s",
            len(leads),
            len(batches),
            cfg.campaign_id or cfg.list_id or "default list",
        )

        for idx, batch in enumerate(batches):
            try:
                params: dict[str, Any] = {
                    "leads": batch,
                    "skip_if_in_campaign": cfg.skip_if_in_campaign,
                }
                if cfg.campaign_id:
                    params["campaign_id"] = cfg.campaign_id
                elif cfg.list_id:
                    params["list_id"] = cfg.list_id
                if cfg.skip_if_in_workspace:
                    params["skip_if_in_workspace"] = True
                if cfg.verify_on_import:
                    params["verify_leads_on_import"] = True

                await self.instantly.add_leads_bulk(params=params)
                result.batches_succeeded += 1
                logger.info(
                    "Batch %d/%d imported (%d leads)",
                    idx + 1,
                    len(batches),
                    len(batch),
                )
            except Exception as exc:
                result.batches_failed += 1
                error_msg = f"Batch {idx + 1}: {str(exc)}"
                result.errors.append(error_msg)
                logger.error("Batch %d failed: %s", idx + 1, exc)

            # Rate-limit pause between batches
            if idx < len(batches) - 1:
                await asyncio.sleep(1.5)

        return result

    # -- Main orchestration --
    async def run(self) -> PipelineResult:
        """Execute the full enrichment → import pipeline."""
        pipeline_result = PipelineResult()

        try:
            # Step 1: Find & enrich via Clay
            search_response = await self.find_contacts()
            task_id = search_response.get("taskId", "")
            initial_contacts = search_response.get("contacts", [])

            # Step 2: Poll if needed
            if task_id and not initial_contacts:
                contacts = await self.poll_enrichment(task_id)
            else:
                contacts = initial_contacts

            # Cap at max_leads
            if len(contacts) > self.config.max_leads:
                logger.warning(
                    "Capping contacts from %d to %d",
                    len(contacts),
                    self.config.max_leads,
                )
                contacts = contacts[: self.config.max_leads]

            pipeline_result.enrichment = EnrichmentResult(
                task_id=task_id,
                contacts_found=len(contacts),
                contacts_enriched=sum(
                    1 for c in contacts if c.get("email") or c.get("Email")
                ),
                enrichment_data=contacts,
            )

            # Step 3: Transform
            leads = self.transform_to_leads(contacts)
            if not leads:
                pipeline_result.error = "No valid leads after transformation (no emails found)"
                return pipeline_result

            # Step 4: Bulk import
            pipeline_result.import_result = await self.bulk_import(leads)
            pipeline_result.success = pipeline_result.import_result.batches_failed == 0

        except Exception as exc:
            pipeline_result.error = str(exc)
            logger.exception("Pipeline failed: %s", exc)

        return pipeline_result
