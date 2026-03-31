# AI Control Plane – Runbook Automation

## Overview

This project automates runbook generation and execution planning using Jira tickets.

It provides:

* Ticket discovery (via JQL / keyword search)
* Ticket grouping (direct + relationship-based)
* AI-generated test cases (P1/P2, categorized)
* Runbook generation (pre-checks, steps, validation, rollback)
* AI recommendation (GO / PAUSE)
* Export to Excel
* Optional execution via Rundeck

---

## Entry Points

* `streamlit_app.py` → Main UI for full workflow
* `main.py` → CLI-based execution + Rundeck integration

---

## High-Level Flow

User Input (keyword / ticket key)
→ Fetch Jira tickets (`services/jira_search.py`, `jira.py`)
→ Fetch related context (`jira_context.py`, `confluence_search.py`)
→ Generate test cases (`test_case_generator.py`)
→ Generate runbook (LLM via `llm.py`)
→ AI recommendation (decision logic)
→ Export (`runbook_export.py`)
→ (Optional) Execute via Rundeck (`rundeck_executor.py`)

---

## Key Modules

### Services Layer (`services/`)

* `jira_search.py` → JQL-based search
* `jira.py` → Jira API wrapper
* `jira_context.py` → Related ticket expansion
* `confluence_search.py` → Docs retrieval
* `llm.py` → LLM interaction
* `test_case_generator.py` → Test case generation
* `runbook_export.py` → Excel export
* `rundeck.py` / `rundeck_executor.py` → Rundeck integration
* `health_check.py` → runtime signals
* `notifier.py` → alerts
* `executor_*` → execution abstraction

---

## Current Architecture Issues

* Business logic is tightly coupled across services
* No clear separation between:

  * data fetching
  * AI reasoning
  * execution
* AI recommendation logic is not isolated
* Execution (Rundeck) is not gated by AI decision
* No orchestration layer (workflow engine missing)

---

## Current State

* System works end-to-end
* Uses direct Jira + Confluence APIs
* AI logic is partially hardcoded / prompt-based
* No MCP / RAG yet

---

## Target Architecture (Planned)

Jira / Confluence / Metrics
→ (future MCP tools + RAG)
→ AI Workflow (LangGraph)
→ Decision Engine (GO / PAUSE)
→ Execution (Rundeck)
→ External orchestration (n8n)

---

## Constraints

* Do NOT break existing functionality
* Changes must be incremental
* Avoid full rewrites
* Maintain current flow while improving structure

---

## Goal

Refactor into a modular system:

* `services/` → data access
* `decision_engine/` → AI recommendation
* `workflow/` → future LangGraph orchestration
* `execution/` → Rundeck control

---

## Immediate Task

* Understand current architecture
* Identify tightly coupled areas
* Suggest modular structure
* Provide step-by-step refactor plan
