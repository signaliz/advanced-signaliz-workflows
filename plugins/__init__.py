"""Signaliz Workflow Plugins — 5 essential automation plugins."""

from .deal_signal_alerts import run_deal_signals
from .lead_intelligence_pipeline import run_pipeline as run_lead_intelligence
from .outbound_campaign_orchestrator import run_outbound_campaign
from .smart_meeting_prep import run_meeting_prep
from .weekly_revenue_digest import run_weekly_digest

__all__ = [
    "run_lead_intelligence",
    "run_meeting_prep",
    "run_deal_signals",
    "run_outbound_campaign",
    "run_weekly_digest",
]
