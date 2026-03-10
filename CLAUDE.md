# Signaliz Workflows — Agent Guide

This repo contains 5 revenue automation plugins and 3 shared skills that orchestrate workflows across Clay, Instantly, Gmail, Google Calendar, Slack, and Notion via MCP tools.

## Architecture

- **plugins/** — Each plugin has a `run_*` orchestrator function as its entry point
- **skills/** — Reusable capabilities shared across plugins (enrichment, email composition, notifications)
- **config/settings.py** — All configurable thresholds, schedules, and channel mappings
- **lib/utils.py** — Shared utilities (logging, data helpers)

## MCP Tool Mapping

| Service | Tools Used |
|---------|-----------|
| Clay | find-and-enrich-company, find-and-enrich-contacts-at-company, find-and-enrich-list-of-contacts, get-my-accounts, ask-question-about-accounts |
| Instantly | create_campaign, list_campaigns, add_leads_to_campaign_or_list_bulk, verify_email, get_campaign_analytics, list_emails, count_unread_emails |
| Gmail | gmail_search_messages, gmail_read_thread, gmail_create_draft, gmail_list_drafts, gmail_get_profile |
| Google Calendar | gcal_list_events |
| Slack | slack_send_message |
| Notion | notion-create-pages, notion-search, notion-update-page |

## When modifying plugins

- Each plugin function documents which MCP tools it calls in its docstring
- Scoring thresholds and weights live in `config/settings.py`, not in plugin code
- Use `lib.utils.log_action()` for all structured logging
