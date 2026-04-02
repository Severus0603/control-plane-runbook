# AI Control Plane – Project Context

> Last updated: 2026-04-01
> Use this file as context when continuing development in a new session.

---

## Overview

Automates the full DevOps deployment pipeline from a Jira ticket (or group of tickets) through to execution:

1. Fetch Jira context
2. Generate AI test cases
3. Generate runbook
4. AI Go/No-Go recommendation
5. (Optional) Rundeck execution if verdict is GO with confidence ≥ 0.7

---

## Entry Points

| Entry Point | File | Description |
|---|---|---|
| Streamlit UI | `streamlit_app.py` | Full visual pipeline — Stage 1–4 + Group mode |
| FastAPI | `api.py` | REST API — `/run-control-plane`, `/generate-runbook`, `/execute-runbook` |
| CLI | `main.py` | Single ticket → Rundeck (no AI gate — legacy) |
| LangGraph | `workflow/langgraph_pipeline.py` | Orchestration engine — `run()` and `run_group()` |

---

## Architecture

```
User Input (Streamlit UI / API / CLI)
         │
         ▼
  ┌─────────────────────────────────────────┐
  │         workflow/langgraph_pipeline.py   │
  │                                          │
  │  run(ticket_key)      run_group(type, v) │
  └──────────────┬──────────────────────────┘
                 │
    ┌────────────▼────────────┐
    │   LangGraph StateGraph   │
    │                          │
    │  1. fetch_context        │  ← tools/mcp_tools.call_tool (LLM-driven)
    │  2. generate_test_cases  │  ← services/test_case_generator
    │  3. build_runbook        │  ← decision_engine/runbook_builder
    │  4. get_recommendation   │  ← decision_engine/go_no_go
    └────────────┬─────────────┘
                 │
    ┌────────────▼────────────┐
    │  services/rundeck_executor│
    │  trigger_rundeck_if_go() │  ← only if GO + confidence ≥ 0.7
    └──────────────────────────┘
```

---

## LangGraph Workflow

### Shared State (`PipelineState`)

```python
{
  "ticket_key":     str,
  "context":        dict | None,
  "test_cases":     dict | None,
  "plan":           dict | None,
  "recommendation": dict | None,
}
```

### Nodes

| Node | Function | What it does |
|---|---|---|
| `fetch_context` | `fetch_context()` | LLM selects tool (get_jira_ticket / search_confluence) via prompt, calls `call_tool()`, then fetches full context via `build_full_ticket_context()` |
| `generate_test_cases` | `generate_test_cases_node()` | Calls `generate_test_cases(context)` — returns P1/P2 test suite with coverage summary |
| `build_runbook` | `build_runbook()` | Assembles flat ticket dict from context, calls `build_execution_brief()` + `analyze_ticket()` |
| `get_recommendation` | `get_recommendation()` | Calls `generate_go_no_go(plan, test_cases)` — returns GO / PAUSE / ROLLBACK + confidence |

### Edges

```
fetch_context → generate_test_cases → build_runbook → get_recommendation → END
```
Sequential only. No branching in the LangGraph flow.

---

## Group Pipeline (`run_group`)

Not a LangGraph graph — imperative Python function:

```
get_tickets_by_group(type, value)      ← mock data (DEV-101..303)
  │
  └── for each ticket:
        build_full_ticket_context(ticket)
        generate_test_cases(ctx)
  │
  └── combined_context (merged summary, safe field defaults)
        generate_test_cases(combined_context)  ← integration test cases
        analyze_ticket(combined_context, summary)
        generate_go_no_go(plan, integration_test_cases)
```

Returns:
```json
{
  "group_type": "...",
  "group_value": "...",
  "tickets": [...],
  "ticket_test_cases": { "DEV-101": {...}, ... },
  "integration_test_cases": {...},
  "plan": {...},
  "recommendation": {...}
}
```

---

## Module Responsibilities

### `decision_engine/`

| File | Function | Purpose |
|---|---|---|
| `llm_client.py` | `call_llm(prompt, temperature, timeout)` | Single shared Groq HTTP call — all LLM calls go through here |
| `ticket_grouper.py` | `detect_ticket_groups(tickets_context)` | Groups sprint tickets by work type (migration/bugfix/feature/deployment/testing) |
| `runbook_builder.py` | `analyze_ticket(ticket, user_prompt, confluence_context, ticket_groups)` | Generates runbook JSON with pre-checks, steps, validation, rollback |
| `go_no_go.py` | `generate_go_no_go(plan, test_cases, sprint_summaries, runtime_metrics)` | Returns GO/PAUSE/ROLLBACK verdict with confidence, reasons, conditions |

### `services/` — Data Access

| File | Key Functions | Purpose |
|---|---|---|
| `jira_context.py` | `build_full_ticket_context(key)`, `get_ticket_flat(key)` | Deep Jira fetch — ADF, comments, changelog, sprint, linked tickets |
| `jira.py` | `get_ticket(key)` | Thin delegate → `jira_context.get_ticket_flat()` |
| `jira_search.py` | `smart_search(project, keyword, sprint)` | Multi-keyword JQL + 6-way relationship expansion (links, epic, label, version, sprint, component) |
| `confluence_search.py` | `search_confluence(keywords)`, `format_confluence_context(docs)` | Keyword search across Confluence |
| `test_case_generator.py` | `generate_test_cases(jira_context)` | LLM → P1/P2/P3 test suite, hallucination validation, fallback |
| `health_check.py` | `generate_health_checks(test_suite, ticket)` | P1 test cases → Rundeck shell health check commands |
| `rundeck.py` | `build_job_yaml`, `import_job`, `run_job`, `get_execution_state` | Rundeck API wrapper |
| `rundeck_executor.py` | `RundeckExecutor`, `trigger_rundeck_if_go(result)` | Sequential group execution + Teams notify + AI gate |
| `executor_factory.py` | `get_executor(type)` | Returns `RundeckExecutor` or `AWXExecutor` |
| `safety.py` | `validate_plan(plan)` | Blocks dangerous commands (rm -rf, shutdown, etc.) — currently disconnected from execution path |
| `runbook_export.py` | `export_runbook_excel(...)` | Excel export of full runbook + test cases |
| `notifier.py` | `send_execution_email(...)` | Email notification |
| `llm.py` | `build_execution_brief(ticket)` | Re-exports `detect_ticket_groups`, `analyze_ticket`, `generate_go_no_go` from `decision_engine/` for backwards compat |

### `tools/`

| File | Function | Purpose |
|---|---|---|
| `mcp_tools.py` | `get_jira_ticket_tool(ticket_id)` | Wraps `get_ticket()` with error handling |
| | `search_confluence_tool(query)` | Wraps `search_confluence()` with error handling |
| | `get_tickets_by_group(group_type, group_value)` | Mock data — returns ticket lists by release/sprint/label |
| | `call_tool(tool_name, params)` | Dispatches via `TOOL_REGISTRY`, logs `[MCP]` |

### `workflow/`

| File | Functions | Purpose |
|---|---|---|
| `langgraph_pipeline.py` | `run(ticket_key)`, `run_group(group_type, group_value)` | Primary orchestration layer |

---

## API Endpoints (`api.py`)

| Method | Path | Input | Description |
|---|---|---|---|
| POST | `/run-control-plane` | `{mode, ticket_id?, group_type?, group_value?}` | Runs full LangGraph pipeline (ticket or group mode) |
| POST | `/generate-runbook` | `issue_key: str` | Legacy — fetch ticket + generate runbook only |
| POST | `/execute-runbook` | `ticket: dict, plan: dict` | Execute via Rundeck directly (no AI gate) |

### `/run-control-plane` Request Schema

```json
{
  "mode": "ticket | group",
  "ticket_id": "DEV-123",
  "group_type": "release | sprint | label",
  "group_value": "v2.0"
}
```

---

## Streamlit UI Stages (`streamlit_app.py`)

| Stage | Description |
|---|---|
| Stage 1 · Discovery | 3-mode radio: Direct Ticket / Keyword Search / Group Execution |
| Stage 2 · Test Cases | Generate P1/P2/P3 test suite per ticket or sprint batch |
| Stage 3 · Runbook | Generate runbook (with Confluence context + ticket groups) + Excel export |
| Stage 4 · AI Recommendation | GO/PAUSE/ROLLBACK verdict + confidence + trigger Rundeck if GO ≥ 0.7 |
| Group Mode (bottom) | Standalone selectbox for ticket/group → calls `/run-control-plane` API |

---

## Data Flow — Single Ticket

```
ticket_key (input)
  → build_full_ticket_context()          → rich context dict (ADF, comments, sprint, links)
  → generate_test_cases(context)         → { test_suite, coverage_summary, risk_level }
  → analyze_ticket(ticket, prompt)       → { summary, pre_checks, steps, groups, rollback }
  → generate_go_no_go(plan, test_cases)  → { verdict, confidence, reasons, conditions }
  → trigger_rundeck_if_go()              → "TRIGGERED" | "SKIPPED"
```

## Data Flow — Group

```
group_type + group_value (input)
  → get_tickets_by_group()               → ["DEV-101", "DEV-102", ...]
  → for each: build_full_ticket_context()
  → for each: generate_test_cases()
  → combined_context (merged summaries)
  → generate_test_cases(combined)        → integration test cases
  → analyze_ticket(combined, summary)    → group runbook
  → generate_go_no_go(plan, int_tests)   → recommendation
```

---

## Logging Prefixes

| Prefix | Location | Meaning |
|---|---|---|
| `[UI]` | `streamlit_app.py` | User triggered pipeline |
| `[API]` | `api.py` | API request received |
| `[FLOW]` | `langgraph_pipeline.py` | Pipeline node execution |
| `[LLM]` | `decision_engine/llm_client.py` | LLM call + response |
| `[MCP]` | `tools/mcp_tools.py` | Tool dispatch + result |
| `[DECISION]` | `decision_engine/go_no_go.py` | GO/PAUSE/ROLLBACK verdict |
| `[RUNDECK]` | `services/rundeck_executor.py` | Execution trigger/skip |
| `[ERROR]` | `langgraph_pipeline.py` | Pipeline failure |

---

## Key Design Decisions

1. **`services/llm.py` is a shim** — all AI logic lives in `decision_engine/`. `llm.py` re-exports for backwards compat with `streamlit_app.py` imports.
2. **`jira.py` delegates to `jira_context.py`** — `get_ticket()` calls `get_ticket_flat()`. `jira.py` kept for import compatibility.
3. **LLM-driven tool selection** in `fetch_context` — the LLM decides which MCP tool to call based on a prompt, making it extensible without hardcoding.
4. **`trigger_rundeck_if_go` requires verdict == "GO" AND confidence ≥ 0.7** — prevents low-confidence deployments.
5. **`run_group` is not a LangGraph graph** — it is imperative Python. Suitable for LangGraph migration in future.
6. **`combined_context` has safe field defaults** — ensures `generate_test_cases` and `analyze_ticket` don't fail on missing keys when operating on group context.
7. **`safety.py` exists but is disconnected** — `validate_plan()` is not called in the execution path yet (Step 6 of refactor plan).

---

## Current Limitations

1. **`get_tickets_by_group` returns mock data** — not wired to real Jira API yet. Must be replaced with `smart_search()` calls filtered by fixVersion / sprint / label.
2. **Runtime metrics are hardcoded** in `streamlit_app.py` (`pods_ready_percent=100`, `error_rate_percent=1.8`, `latency_p95_ms=420`). No live observability integration.
3. **Stage 5 (Rundeck execution UI) is commented out** in `streamlit_app.py`. Execution only happens via `trigger_rundeck_if_go()` inside Stage 4.
4. **`safety.py` is not wired** into the execution path — AI-generated commands bypass the blocklist.
5. **`main.py` bypasses the AI gate** — CLI goes straight to Rundeck without calling `generate_go_no_go`.
6. **`run_group` calls `analyze_ticket` with a synthetic context** — the combined context dict approximates a ticket but may not satisfy all prompt constraints.
7. **No test coverage** — no unit or integration tests exist.
8. **`executor_interface.py` has a dead stub** — `BaseExecutor` is defined but never used; only `ExecutorInterface(ABC)` is inherited.

---

## Target Architecture (Next Steps)

1. Wire `get_tickets_by_group` to real Jira API (`smart_search` by fixVersion/sprint/label)
2. Replace hardcoded runtime metrics with a pluggable `MetricsProvider`
3. Wire `safety.py` into `RundeckExecutor` before job import
4. Gate `main.py` CLI behind `generate_go_no_go`
5. Migrate `run_group` into a LangGraph `StateGraph` with parallel per-ticket nodes
6. Add MCP / RAG layer when ready (see `workflow/` placeholder)
