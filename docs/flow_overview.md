# AI Control Plane – System Flow & Architecture

---

## 1. High-Level Overview

The AI Control Plane is an intelligent DevOps automation system that converts Jira tickets into production-ready deployment runbooks and automated Go/No-Go decisions.

Instead of relying purely on AI generation, the system uses a **hybrid approach**: deterministic code generates a structured base runbook and a Method of Procedure (MOP), which an LLM then refines into a human-readable, production-grade document. A decision engine evaluates the result and outputs a clear `GO`, `PAUSE`, or `ROLLBACK` verdict.

The system is designed to reduce manual effort in release planning, improve consistency across deployments, and give engineers a single source of truth before any production change.

---

## 2. Entry Points

The pipeline can be triggered from three different surfaces. All three converge on the same core execution flow.

### Streamlit UI
The primary interface for engineers. Users select a Jira ticket or group (release, sprint, label), review context, and trigger runbook generation interactively. Results are displayed in a structured 10-section runbook format with validation, risk level, and deployment decision.

### FastAPI Endpoint (`/run-control-plane`)
A REST API for programmatic access. Accepts a JSON payload with `mode` (ticket or group), `ticket_id`, or `group_type`/`group_value`. Returns the full pipeline result as a structured JSON response. Suitable for CI/CD integration or external tooling.

### n8n Webhook
Allows workflow automation tools to trigger the pipeline. An incoming webhook from n8n carries ticket data and invokes the same FastAPI endpoint, enabling event-driven runbook generation (e.g. triggered when a Jira ticket moves to a specific status).

---

## 3. Core Pipeline (Step-by-Step)

### Step 1 – Input Handling

The pipeline begins by identifying the execution mode:

- **Ticket Mode**: A single Jira ticket ID is provided. The system fetches that ticket's full context and runs the pipeline for it individually.
- **Group Mode**: A group identifier is provided (release version, sprint name, or label). The system fetches all related tickets, processes each individually, then combines the results into a single runbook and decision.

---

### Step 2 – LangGraph Orchestration

All execution in ticket mode flows through a **LangGraph `StateGraph`**, which enforces a strict sequential order:

```
fetch_context → generate_test_cases → build_runbook → get_recommendation
```

Each node receives shared pipeline state and passes its output forward. This ensures no step runs out of order and makes the flow easy to inspect, extend, or debug.

---

### Step 3 – MCP Layer (Tool Abstraction)

Before context can be built, the system needs to fetch data from external sources. The **MCP (Model Context Protocol) layer** provides a clean abstraction over these integrations.

- `TOOL_REGISTRY` maps tool names to their implementations (`get_jira_ticket`, `search_confluence`)
- `call_tool(name, params)` dispatches calls through the registry with structured logging
- The LangGraph `fetch_context` node uses an LLM to decide which tool to invoke based on the ticket context

This keeps external API calls isolated from business logic and makes the system easy to extend with new data sources.

---

### Step 4 – Context Building

Once the right tools are called, the system builds a **rich ticket context** using `build_full_ticket_context`. This aggregates all available information about the ticket:

- Summary, description, issue type, priority, status
- Fix versions, labels, components, sprint details
- Linked tickets, subtasks, comments, changelog
- Confluence documentation (if found)

In **group mode**, each ticket's context is fetched individually and then merged into a `combined_context` that represents the full deployment scope.

---

### Step 5 – Test Case Generation (LLM)

With the ticket context ready, the system generates structured test cases using an LLM. The output is a tiered test suite:

- **P1** – Critical must-pass cases
- **P2** – Important but non-blocking
- **P3** – Nice-to-have coverage

Test cases include preconditions, execution steps, expected results, and tags. In group mode, integration-level test cases are generated to cover cross-ticket interactions. The LLM call is optimised to avoid redundant generation.

---

### Step 6 – Base Runbook Generation (Code)

Before any LLM refinement, the system generates a **deterministic base runbook** using rule-based code — no AI involved at this stage.

`generate_base_runbook(context)` produces:
- Ordered deployment **steps** derived from ticket type, priority, and fix version
- A concrete **rollback** procedure
- **Validation** checks for health, error rate, and smoke tests

This ensures the runbook always has a solid, consistent structure regardless of LLM output quality.

---

### Step 7 – MOP Generation (Code)

In parallel with the base runbook, the system generates a **Method of Procedure (MOP)** — also rule-based, no LLM.

`generate_mop(context)` produces:
- **Pre-checks**: environment readiness, access, change approval
- **Deployment steps**: pipeline trigger, monitoring, health confirmation
- **Post-checks**: observability validation, smoke tests, change record update
- **Rollback**: pipeline revert, service restart, stakeholder notification

The MOP provides safety sequencing that the LLM uses when refining the final runbook.

---

### Step 8 – LLM Refinement (`analyze_ticket`)

The LLM receives three inputs together:
1. **Ticket context** (what is being deployed and why)
2. **Base runbook** (structured scaffold)
3. **MOP** (safety sequencing)

The prompt instructs the LLM to **refine and improve** these inputs — not recreate them from scratch. The output is a production-ready runbook with 10 structured sections: summary, scope, pre-checks, deployment steps, validation (grouped into functional/API/database/performance), rollback plan, risk level, deployment decision, escalation plan, and estimated timing.

All output is plain English — no shell commands or scripts.

---

### Step 9 – Decision Engine (`generate_go_no_go`)

The decision engine evaluates the runbook and test cases together to produce a final recommendation:

- **GO** – All conditions are met, deployment can proceed
- **PAUSE** – Issues identified that need resolution before proceeding
- **ROLLBACK** – Critical blockers or missing safeguards detected

The output includes a confidence score, specific reasons, identified risks, conditions to resolve, and a recommended deployment sequence for ticket groups. If confidence is `≥ 0.7` and verdict is `GO`, the system can optionally trigger automated execution.

---

### Step 10 – Execution Layer (Optional)

If the Go/No-Go decision returns `GO` with sufficient confidence, `trigger_rundeck_if_go` can automatically initiate the deployment via **Rundeck**:

- Creates and imports a job YAML
- Triggers the Rundeck job
- Polls for execution status
- Returns `TRIGGERED` or `SKIPPED`

This step is optional and gated behind both the verdict and confidence threshold to prevent unintended automated deployments.

---

## 4. Group Mode Flow

Group mode handles sprint releases, version deployments, or label-based rollouts that span multiple tickets.

1. **Fetch ticket list** – `get_tickets_by_group` retrieves all ticket IDs for the given group type and value (release / sprint / label)
2. **Per-ticket pipeline** – Each ticket runs through `run(ticket_id)` individually to produce its own context, test cases, and runbook
3. **Context aggregation** – All ticket summaries are merged into a `combined_context` with safe defaults for all required fields
4. **Integration test generation** – A single LLM call generates cross-ticket integration test cases for the combined deployment
5. **Base runbook + MOP** – Generated from the combined context
6. **Single LLM refinement** – One unified runbook is produced covering the full group
7. **Single decision** – One Go/No-Go verdict is returned for the entire group deployment

---

## 5. Key Design Principles

### Hybrid Approach (Code + LLM)
Deterministic code handles structure and safety. LLM handles language and refinement. This prevents hallucinated steps while still producing human-readable output.

### MCP for Tool Abstraction
All external data fetching goes through a registry-based tool layer. This decouples the pipeline from specific APIs and makes it easy to add new data sources (e.g. PagerDuty, Datadog) without changing core logic.

### LangGraph for Orchestration
Sequential node execution with shared typed state ensures each step has exactly the inputs it needs and produces well-defined outputs. The graph is easy to inspect and extend.

### Reduced LLM Calls
The system minimises LLM usage to exactly two calls per ticket: test case generation and runbook refinement. Everything else — base runbook, MOP, tool selection fallback — is handled by code.

---

## 6. Advantages of Current Design

- **Scalable** – Group mode processes any number of tickets with a single unified output
- **Modular** – Each step is an independent function; any component can be replaced or upgraded without affecting others
- **Production-aligned** – Runbook output matches the format real engineering teams use during release
- **Hallucination-resistant** – LLM refines a rule-generated scaffold rather than generating from nothing, keeping output grounded in actual ticket data
- **Multiple entry points** – The same pipeline is accessible via UI, API, and webhook without code duplication
- **Fail-safe** – JSON parsing failures, missing fields, and malformed LLM output all have fallbacks that keep the pipeline running

---

## 7. System Flow Diagram

```
┌─────────────────────────────────────────────┐
│              Entry Points                   │
│  Streamlit UI  │  FastAPI  │  n8n Webhook   │
└───────────────────────┬─────────────────────┘
                        │
                        ▼
              ┌─────────────────┐
              │   LangGraph     │  ← Sequential orchestration
              │  StateGraph     │
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │   MCP Layer     │  ← Tool registry abstraction
              │  call_tool()    │
              └────────┬────────┘
                       │
              ┌────────┴────────┐
              ▼                 ▼
           Jira API      Confluence API
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │ Context Building │  ← Full ticket context
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │  Test Cases     │  ← LLM call #1
              │  (P1 / P2 / P3) │
              └────────┬────────┘
                       │
              ┌────────┴────────┐
              ▼                 ▼
       Base Runbook           MOP
       (code only)        (code only)
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │ LLM Refinement  │  ← LLM call #2
              │ analyze_ticket  │    context + base + MOP
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │ Decision Engine │  ← GO / PAUSE / ROLLBACK
              │ generate_go_no_go│
              └────────┬────────┘
                       │
                       ▼
              ┌─────────────────┐
              │ Execution Layer │  ← Optional (confidence ≥ 0.7)
              │    Rundeck      │
              └─────────────────┘
```

---

*This document reflects the system architecture as of the current codebase state. For module-level detail, refer to `PROJECT_CONTEXT.md`.*
