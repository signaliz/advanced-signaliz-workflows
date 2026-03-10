# Advanced Signaliz Workflows

Revenue automation plugins and skills powered by Clay, Instantly, Gmail, Google Calendar, Slack, and Notion.

## 5 Essential Plugins

### 1. Lead Intelligence Pipeline
**Clay → Instantly → Gmail**

Enriches target companies through Clay, scores contacts against your ICP, stages qualified leads into Instantly campaigns, and drafts personalized first-touch emails in Gmail.

```python
from plugins import run_lead_intelligence
result = run_lead_intelligence("Acme Corp", campaign_id="camp_123")
```

### 2. Smart Meeting Prep
**Google Calendar → Gmail → Clay → Notion**

Scans upcoming meetings for external attendees, pulls recent email threads, enriches contacts via Clay, and creates structured briefing pages in Notion before every call.

```python
from plugins import run_meeting_prep
results = run_meeting_prep(my_domain="yourcompany.com")
```

### 3. Deal Signal Alerts
**Clay → Slack → Notion**

Monitors accounts for buying signals (funding, leadership changes, job surges, tech stack matches) and fires real-time Slack alerts when accounts cross your scoring threshold.

```python
from plugins import run_deal_signals
result = run_deal_signals()
```

### 4. Outbound Campaign Orchestrator
**Instantly → Clay → Gmail**

End-to-end campaign management: creates campaigns, sources leads from Clay, verifies emails, monitors analytics, detects hot replies, and routes them to Gmail for personal follow-up.

```python
from plugins import run_outbound_campaign
result = run_outbound_campaign(
    campaign_name="Q1 SaaS Outreach",
    subject_lines=["Quick question about {{company}}"],
    email_body="Hi {{first_name}}, ...",
    industry="SaaS",
)
```

### 5. Weekly Revenue Digest
**Instantly → Gmail → Slack → Notion**

Compiles campaign analytics, Gmail activity, and pipeline metrics into a weekly digest. Posts to Slack and archives in Notion.

```python
from plugins import run_weekly_digest
result = run_weekly_digest()
```

## Shared Skills

| Skill | Description |
|-------|-------------|
| **Lead Enrichment** | Enrich single leads, batches, or company contacts via Clay + Instantly verification |
| **Email Composer** | Template-based email composition with variable substitution and Gmail draft creation |
| **Notification Router** | Centralized Slack notification routing with priority levels and channel mapping |

## Project Structure

```
├── plugins/                        # 5 core workflow plugins
│   ├── lead_intelligence_pipeline.py
│   ├── smart_meeting_prep.py
│   ├── deal_signal_alerts.py
│   ├── outbound_campaign_orchestrator.py
│   └── weekly_revenue_digest.py
├── skills/                         # Reusable shared skills
│   ├── lead_enrichment.py
│   ├── email_composer.py
│   └── notification_router.py
├── config/
│   └── settings.py                 # Central configuration
├── lib/
│   └── utils.py                    # Shared utilities
└── CLAUDE.md                       # Agent instructions
```

## Configuration

All thresholds, schedules, channel mappings, and ICP criteria are centralized in `config/settings.py`. Key settings:

- **Signal scoring weights** — customize which buying signals matter most
- **Campaign schedules** — timezone, sending windows, daily limits
- **Slack channels** — route alerts, digests, and notifications
- **Notion databases** — where meeting prep and signals are logged
