# Advanced Signaliz Workflows

## Overview
Production-grade workflow skills and plugins that orchestrate **Instantly**, **Clay (Octave)**, and **Signaliz** MCP servers. Every skill is designed to handle up to **5,000 leads** per run without errors.

## Architecture

```
skills/                         # Core skill implementations
├── lead_enrichment_pipeline.py # Skill 1: Clay → Instantly import
├── campaign_builder.py         # Skill 2: Campaign creation + bulk load
├── lead_scoring_engine.py      # Skill 3: Scoring & segmentation
├── campaign_analytics_reengagement.py  # Skill 4: Analytics & re-engagement
└── prospecting_autopilot.py    # Skill 5: End-to-end orchestration

plugins/                        # Plugin registry & wrappers
└── registry.py                 # Plugin metadata + lookup

utils/                          # Shared infrastructure
├── batch_processor.py          # Batch chunking (≤1,000 per Instantly call)
├── pagination.py               # Cursor-based auto-pagination
├── retry.py                    # Exponential backoff (4 retries, 2s/4s/8s/16s)
└── rate_limiter.py             # Token-bucket rate limiter
```

## Skills Summary

| # | Skill | What it does | MCP Services |
|---|-------|-------------|--------------|
| 1 | Lead Enrichment Pipeline | Clay find + enrich → Instantly bulk import | Clay, Instantly |
| 2 | Campaign Builder | Create campaign + multi-step sequences + bulk load leads | Instantly |
| 3 | Lead Scoring Engine | Score leads via enrichment signals → segment → route | Clay, Instantly |
| 4 | Campaign Analytics | Pull metrics, find cold leads, re-engage | Instantly, Clay |
| 5 | Prospecting Autopilot | Full pipeline: prospect → enrich → score → campaign → activate | Clay, Instantly |

## 5,000-Lead Safety Mechanisms

- **Batching**: Instantly bulk API capped at 1,000/call — auto-chunked with retries
- **Deduplication**: Email-based dedup before every import
- **Pagination**: Cursor-based traversal for list_leads/list_campaigns (100/page)
- **Retry**: Exponential backoff (2s → 4s → 8s → 16s) on all MCP calls
- **Rate limiting**: Token-bucket limiter prevents API throttling
- **Concurrency control**: Semaphore-based limits on parallel operations
- **Progress tracking**: Per-batch result tracking with error aggregation

## Development

All work is done on the `claude/signaliz-workflow-skills-WbeWI` branch.
