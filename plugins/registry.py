"""
Plugin Registry: Maps skill names to their implementations and provides
a unified interface for the Signaliz workflow engine to invoke them.

Each plugin is a thin wrapper that:
  1. Validates configuration
  2. Instantiates the underlying skill
  3. Executes the skill and returns structured results
  4. Handles top-level error recovery
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from enum import Enum
from typing import Any

logger = logging.getLogger(__name__)


class PluginName(str, Enum):
    LEAD_ENRICHMENT_PIPELINE = "lead_enrichment_pipeline"
    CAMPAIGN_BUILDER = "campaign_builder"
    LEAD_SCORING_ENGINE = "lead_scoring_engine"
    CAMPAIGN_ANALYTICS = "campaign_analytics"
    PROSPECTING_AUTOPILOT = "prospecting_autopilot"


@dataclass
class PluginDefinition:
    """Metadata about a registered plugin."""
    name: PluginName
    description: str
    max_leads: int
    mcp_tools_used: list[str] = field(default_factory=list)
    config_schema: str = ""  # Reference to the config dataclass


# ---------------------------------------------------------------------------
# Registry
# ---------------------------------------------------------------------------

PLUGIN_REGISTRY: dict[PluginName, PluginDefinition] = {
    PluginName.LEAD_ENRICHMENT_PIPELINE: PluginDefinition(
        name=PluginName.LEAD_ENRICHMENT_PIPELINE,
        description=(
            "Clay enrichment → Instantly import. Finds contacts at a company, "
            "enriches with emails/work history, and bulk-imports into a campaign."
        ),
        max_leads=5000,
        mcp_tools_used=[
            "mcp__Clay__find-and-enrich-contacts-at-company",
            "mcp__Clay__add-contact-data-points",
            "mcp__Clay__get-task",
            "mcp__Instantly__add_leads_to_campaign_or_list_bulk",
            "mcp__Instantly__create_lead_list",
        ],
        config_schema="skills.lead_enrichment_pipeline.PipelineConfig",
    ),
    PluginName.CAMPAIGN_BUILDER: PluginDefinition(
        name=PluginName.CAMPAIGN_BUILDER,
        description=(
            "Creates multi-step Instantly campaigns with sender assignment, "
            "then bulk-loads up to 5,000 leads with dedup and personalization."
        ),
        max_leads=5000,
        mcp_tools_used=[
            "mcp__Instantly__create_campaign",
            "mcp__Instantly__list_accounts",
            "mcp__Instantly__create_lead_list",
            "mcp__Instantly__add_leads_to_campaign_or_list_bulk",
            "mcp__Instantly__activate_campaign",
        ],
        config_schema="skills.campaign_builder.CampaignConfig + LeadLoadConfig",
    ),
    PluginName.LEAD_SCORING_ENGINE: PluginDefinition(
        name=PluginName.LEAD_SCORING_ENGINE,
        description=(
            "Scores leads using Clay enrichment signals + configurable rules, "
            "segments into Hot/Warm/Nurture/Disqualified, and routes to campaigns."
        ),
        max_leads=5000,
        mcp_tools_used=[
            "mcp__Instantly__list_leads",
            "mcp__Clay__find-and-enrich-list-of-contacts",
            "mcp__Clay__add-contact-data-points",
            "mcp__Clay__add-company-data-points",
            "mcp__Clay__get-task",
            "mcp__Instantly__move_leads_to_campaign_or_list",
        ],
        config_schema="skills.lead_scoring_engine.ScoringConfig",
    ),
    PluginName.CAMPAIGN_ANALYTICS: PluginDefinition(
        name=PluginName.CAMPAIGN_ANALYTICS,
        description=(
            "Pulls campaign analytics, identifies cold leads, re-enriches via "
            "Clay, and routes them to re-engagement campaigns."
        ),
        max_leads=5000,
        mcp_tools_used=[
            "mcp__Instantly__get_campaign_analytics",
            "mcp__Instantly__get_daily_campaign_analytics",
            "mcp__Instantly__list_leads",
            "mcp__Instantly__list_campaigns",
            "mcp__Instantly__move_leads_to_campaign_or_list",
            "mcp__Clay__find-and-enrich-list-of-contacts",
        ],
        config_schema="skills.campaign_analytics_reengagement.AnalyticsConfig + ReengagementConfig",
    ),
    PluginName.PROSPECTING_AUTOPILOT: PluginDefinition(
        name=PluginName.PROSPECTING_AUTOPILOT,
        description=(
            "End-to-end autopilot: Clay prospecting → enrichment → scoring → "
            "tiered campaign creation → lead loading → activation. "
            "Orchestrates all other skills into a single pipeline."
        ),
        max_leads=5000,
        mcp_tools_used=[
            "mcp__Clay__find-and-enrich-contacts-at-company",
            "mcp__Clay__add-contact-data-points",
            "mcp__Clay__add-company-data-points",
            "mcp__Clay__get-task",
            "mcp__Instantly__create_campaign",
            "mcp__Instantly__list_accounts",
            "mcp__Instantly__create_lead_list",
            "mcp__Instantly__add_leads_to_campaign_or_list_bulk",
            "mcp__Instantly__activate_campaign",
            "mcp__Instantly__move_leads_to_campaign_or_list",
        ],
        config_schema="skills.prospecting_autopilot.AutopilotConfig",
    ),
}


def list_plugins() -> list[dict]:
    """Return all registered plugins with their metadata."""
    return [
        {
            "name": defn.name.value,
            "description": defn.description,
            "max_leads": defn.max_leads,
            "mcp_tools": defn.mcp_tools_used,
            "config": defn.config_schema,
        }
        for defn in PLUGIN_REGISTRY.values()
    ]


def get_plugin(name: str) -> PluginDefinition | None:
    """Look up a plugin by name string."""
    try:
        return PLUGIN_REGISTRY[PluginName(name)]
    except (ValueError, KeyError):
        return None
