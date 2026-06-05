# Advanced Signaliz Workflows

Advanced GTM workflows and automation patterns for Signaliz users, operators, and agents.

This repository is the public catalog for higher-order Signaliz workflows that combine API, MCP, CLI, SDK, Campaign Builder, Ops, connected apps, and downloadable skills.

Last checked: June 5, 2026.

## Start Here

| Resource | Link or command |
| --- | --- |
| Public Signaliz hub | https://github.com/signaliz/signaliz |
| Signaliz MCP package | `npx -y @signaliz/mcp-server` |
| Signaliz CLI package | `npm install -g @signaliz/cli` |
| Signaliz SDK package | `npm install @signaliz/sdk` |
| API docs | https://signaliz.com/api-docs |
| OpenAPI spec | https://signaliz.com/openapi.json |
| Hosted MCP endpoint | `https://api.signaliz.com/functions/v1/signaliz-mcp` |
| MCP registry repo | https://github.com/signaliz/signaliz-mcp |
| Downloadable skills | https://github.com/signaliz/signaliz-skills |
| Claude Code plugin | https://github.com/signaliz/claude-code-plugin |

Current public package versions:

- `@signaliz/mcp-server`: `2.0.11`
- `@signaliz/cli`: `1.0.17`
- `@signaliz/sdk`: `1.0.17`

## Workflow Catalog

| Workflow | Best surface | What it does |
| --- | --- | --- |
| Approval-gated campaign build | Campaign Builder, MCP, CLI, SDK | Turns a GTM brief into sourced, verified, reviewed campaign rows and artifacts behind spend and delivery approvals. |
| Existing campaign audit | MCP, CLI, SDK | Reads historical campaign context, imported feedback, and learning status before choosing the next test. |
| Ops execution loop | Ops, MCP, CLI, SDK | Plans, executes, waits on, approves, and retrieves governed GTM work. |
| Signal-based account research | MCP, API, skills | Enriches companies with hiring, funding, product, leadership, expansion, and market signals. |
| Verified lead generation | MCP, CLI, SDK, skills | Finds people and companies, verifies email addresses, and returns outreach-ready rows. |
| CRM hygiene and sync audit | Ops, MCP, skills | Deduplicates, verifies, suppresses, enriches, and prepares clean CRM updates. |
| Connected-app delivery | Ops, Nango routes, MCP | Prepares and executes customer-owned API or app actions with approval and audit traces. |
| Multi-agent research | MCP, skills | Runs structured research across company, market, account, and ICP perspectives. |

## Campaign Builder Pattern

Use this pattern when the user needs a campaign list or reviewed outbound artifact:

```text
brief
  -> dry-run plan
  -> spend approval
  -> build_campaign
  -> get_campaign_build_status
  -> get_campaign_build_rows
  -> artifact or delivery approval
```

Common tools:

- `build_campaign`
- `get_campaign_build_status`
- `get_campaign_build_rows`
- `gtm_existing_campaign_audit`
- `gtm_campaign_execution_status`
- `gtm_campaign_learning_status`
- `generate_leads`
- `find_people_signaliz`
- `find_companies_signaliz`
- `find_and_verify_emails`
- `verify_emails`
- `enrich_company_signals`

## Ops Pattern

Use this pattern when the work should be repeatable, monitorable, approval-aware, or connected to downstream destinations:

```text
goal
  -> ops_plan
  -> approval if needed
  -> ops_execute
  -> ops_status or ops_wait
  -> ops_results
  -> optional connected-app write or routine
```

Common tools:

- `ops_plan`
- `ops_execute`
- `ops_status`
- `ops_wait`
- `ops_results`
- `ops_approve`
- `nango_integration_flow_prepare`
- `nango_connect_session_create`
- `nango_mcp_tools_list`
- `nango_mcp_tool_call_and_wait`
- `nango_mcp_action_result_get`

## Recommended Skills

Use the [signaliz-skills](https://github.com/signaliz/signaliz-skills) repo for downloadable workflow files:

- Account Intelligence Report
- Company Signals
- CRM Sync Audit
- Find Companies With Octave
- Find People With Octave
- Find Verified Emails
- Lead Generation Pipeline
- Verify Emails

## Safety And Governance

- Run dry-runs and read-only planning before spendful enrichment or external delivery.
- Confirm spend before lead generation, live verification, AI enrichment, campaign builds, or app writes.
- Keep suppressed, invalid, unknown, blocked, or rejected records out of outbound destinations.
- Poll async jobs to terminal state before treating outputs as final.
- Keep audit output for rejected rows, delivery decisions, approval tokens, and connected-app writes.

## Maintenance Checklist

When adding or refreshing workflows:

1. Verify package versions with `npm view @signaliz/mcp-server version`, `npm view @signaliz/cli version`, and `npm view @signaliz/sdk version`.
2. Verify API docs with `curl -I https://signaliz.com/openapi.json`.
3. Verify hosted MCP readiness with `curl https://api.signaliz.com/functions/v1/signaliz-mcp`.
4. Keep tool names aligned with the public Signaliz hub.
5. Keep workflow docs explicit about prerequisites, confirmation gates, batch limits, output format, and audit behavior.
