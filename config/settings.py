"""Central configuration for all Signaliz plugins."""

# ── Enrichment thresholds ───────────────────────────────────────
MIN_COMPANY_EMPLOYEES = 10
MAX_COMPANY_EMPLOYEES = 10_000
TARGET_TITLES = [
    "CEO", "CTO", "VP of Engineering", "VP of Sales",
    "Head of Growth", "Director of Marketing", "Founder",
    "Chief Revenue Officer", "Head of Partnerships",
]

# ── Outbound campaign defaults ──────────────────────────────────
DEFAULT_CAMPAIGN_SCHEDULE = {
    "timezone": "America/New_York",
    "days": ["monday", "tuesday", "wednesday", "thursday", "friday"],
    "start_hour": 8,
    "end_hour": 17,
}
MAX_EMAILS_PER_DAY = 50
FOLLOW_UP_DELAY_DAYS = 3

# ── Signal scoring weights ──────────────────────────────────────
SIGNAL_WEIGHTS = {
    "funding_round": 10,
    "leadership_change": 8,
    "job_posting_surge": 7,
    "tech_stack_match": 6,
    "website_traffic_spike": 5,
    "social_engagement": 3,
}
ALERT_THRESHOLD = 15  # minimum score to trigger a deal signal alert

# ── Meeting prep lookback ──────────────────────────────────────
MEETING_PREP_LOOKBACK_DAYS = 14
MEETING_PREP_HOURS_BEFORE = 2

# ── Digest schedule ────────────────────────────────────────────
DIGEST_DAY = "friday"
DIGEST_HOUR = 16  # 4 PM
DIGEST_LOOKBACK_DAYS = 7

# ── Slack channels ─────────────────────────────────────────────
SLACK_CHANNEL_SIGNALS = "#deal-signals"
SLACK_CHANNEL_DIGEST = "#revenue-digest"
SLACK_CHANNEL_ALERTS = "#outbound-alerts"

# ── Notion databases ───────────────────────────────────────────
NOTION_DB_LEADS = "leads-pipeline"
NOTION_DB_MEETINGS = "meeting-notes"
NOTION_DB_SIGNALS = "deal-signals"
