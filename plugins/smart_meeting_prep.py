"""
Plugin 2: Smart Meeting Prep
=============================
Google Calendar  ->  Gmail  ->  Clay  ->  Notion

Automatically prepares briefing docs before every external meeting:
  1. Scans upcoming calendar events for external attendees
  2. Pulls recent email threads with those attendees from Gmail
  3. Enriches attendee companies/contacts through Clay
  4. Creates a structured meeting prep page in Notion

Run this on a schedule (e.g., every hour) or trigger it N hours before
each meeting via MEETING_PREP_HOURS_BEFORE.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

from config.settings import (
    MEETING_PREP_HOURS_BEFORE,
    MEETING_PREP_LOOKBACK_DAYS,
    NOTION_DB_MEETINGS,
)
from lib.utils import days_ago, format_timestamp, log_action, safe_get


@dataclass
class MeetingBrief:
    event_id: str
    title: str
    start_time: str
    attendees: list[str]
    email_threads: list[dict] = field(default_factory=list)
    enrichment: dict = field(default_factory=dict)
    notion_page_id: str | None = None


# ── Step 1: Scan calendar ──────────────────────────────────────


def get_upcoming_external_meetings(
    hours_ahead: int = MEETING_PREP_HOURS_BEFORE,
) -> list[dict]:
    """
    Fetch calendar events in the next N hours that have external attendees.

    MCP tool: mcp__Google_Calendar__gcal_list_events
    Filter: events with at least one attendee whose email domain differs
    from the authenticated user's domain.
    """
    log_action("meeting_prep", "scan_calendar", {"hours_ahead": hours_ahead})
    return []


def extract_external_attendees(event: dict, my_domain: str) -> list[str]:
    """Filter attendees to only external email addresses."""
    attendees = event.get("attendees", [])
    return [
        a["email"]
        for a in attendees
        if not a.get("email", "").endswith(f"@{my_domain}")
        and a.get("email")
    ]


# ── Step 2: Pull email context ─────────────────────────────────


def fetch_email_history(attendee_email: str, lookback_days: int = MEETING_PREP_LOOKBACK_DAYS) -> list[dict]:
    """
    Search Gmail for recent threads with this attendee.

    MCP tools:
      - mcp__Gmail__gmail_search_messages (query: from/to attendee)
      - mcp__Gmail__gmail_read_thread (for top threads)
    """
    log_action("meeting_prep", "fetch_emails", {
        "attendee": attendee_email,
        "since": days_ago(lookback_days),
    })
    return []


def summarize_threads(threads: list[dict]) -> str:
    """Produce a concise summary of recent email exchanges."""
    if not threads:
        return "No recent email history found."

    summaries = []
    for t in threads[:5]:
        subject = safe_get(t, "subject", default="(no subject)")
        snippet = safe_get(t, "snippet", default="")
        summaries.append(f"- **{subject}**: {snippet[:120]}...")
    return "\n".join(summaries)


# ── Step 3: Enrich attendees via Clay ──────────────────────────


def enrich_attendees(emails: list[str]) -> dict:
    """
    Enrich each attendee through Clay for company info, title, LinkedIn, etc.

    MCP tools:
      - mcp__Clay__find-and-enrich-list-of-contacts
      - mcp__Clay__find-and-enrich-company (per unique company)
    """
    log_action("meeting_prep", "enrich_attendees", {"count": len(emails)})
    enriched = {}
    for email in emails:
        enriched[email] = {
            "email": email,
            "name": "",
            "title": "",
            "company": "",
            "linkedin": "",
            "recent_news": [],
        }
    return enriched


# ── Step 4: Create Notion briefing page ────────────────────────


def create_notion_brief(brief: MeetingBrief) -> str:
    """
    Create a structured meeting prep page in Notion.

    MCP tool: mcp__Notion__notion-create-pages

    Page structure:
      - Title: Meeting with [attendees] — [event title]
      - Properties: date, attendees, status
      - Body sections:
        1. Attendee Profiles (from Clay enrichment)
        2. Recent Email Context (from Gmail)
        3. Talking Points (template)
        4. Notes (empty, to be filled in meeting)
    """
    attendee_profiles = []
    for email, data in brief.enrichment.items():
        name = data.get("name") or email
        title = data.get("title", "")
        company = data.get("company", "")
        linkedin = data.get("linkedin", "")
        profile = f"### {name}\n- **Title:** {title}\n- **Company:** {company}"
        if linkedin:
            profile += f"\n- **LinkedIn:** {linkedin}"
        attendee_profiles.append(profile)

    email_summary = summarize_threads(brief.email_threads)

    page_content = f"""# Meeting Prep: {brief.title}

**When:** {brief.start_time}
**Attendees:** {', '.join(brief.attendees)}

---

## Attendee Profiles

{chr(10).join(attendee_profiles) if attendee_profiles else '_No enrichment data available._'}

## Recent Email Context

{email_summary}

## Talking Points

- [ ] Key objective for this meeting
- [ ] Questions to ask
- [ ] Follow-up items from previous conversations

## Meeting Notes

_To be filled during the meeting._
"""

    log_action("meeting_prep", "create_notion_page", {
        "event_id": brief.event_id,
        "attendees": brief.attendees,
    })
    return page_content


# ── Orchestrator ────────────────────────────────────────────────


def run_meeting_prep(my_domain: str = "example.com") -> list[dict]:
    """
    Full meeting prep workflow.

    Usage:
        results = run_meeting_prep(my_domain="yourcompany.com")
    """
    log_action("meeting_prep", "start")

    events = get_upcoming_external_meetings()
    results = []

    for event in events:
        external = extract_external_attendees(event, my_domain)
        if not external:
            continue

        # Gather email context for each attendee
        all_threads = []
        for email in external:
            threads = fetch_email_history(email)
            all_threads.extend(threads)

        # Enrich via Clay
        enrichment = enrich_attendees(external)

        # Build brief
        brief = MeetingBrief(
            event_id=event.get("id", ""),
            title=event.get("summary", "Untitled Meeting"),
            start_time=event.get("start", ""),
            attendees=external,
            email_threads=all_threads,
            enrichment=enrichment,
        )

        # Create Notion page
        page_content = create_notion_brief(brief)
        brief.notion_page_id = "created"

        results.append({
            "event": brief.title,
            "attendees": external,
            "threads_found": len(all_threads),
            "notion_page": brief.notion_page_id,
        })

    log_action("meeting_prep", "complete", {"meetings_prepped": len(results)})
    return results
