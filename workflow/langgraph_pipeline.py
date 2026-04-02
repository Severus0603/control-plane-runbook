from typing import TypedDict, Optional

from langgraph.graph import StateGraph, END

from services.jira_context import build_full_ticket_context
from tools.mcp_tools import call_tool, get_tickets_by_group
from services.test_case_generator import generate_test_cases
from services.llm import build_execution_brief
from decision_engine.llm_client import call_llm
from decision_engine.runbook_builder import analyze_ticket, generate_base_runbook, generate_mop
from decision_engine.go_no_go import generate_go_no_go


# ─────────────────────────────────────────────────────────
# Shared state
# ─────────────────────────────────────────────────────────

class PipelineState(TypedDict):
    ticket_key:     str
    context:        Optional[dict]
    test_cases:     Optional[dict]
    plan:           Optional[dict]
    recommendation: Optional[dict]


# ─────────────────────────────────────────────────────────
# Nodes — each receives full state, returns partial update
# ─────────────────────────────────────────────────────────

def fetch_context(state: PipelineState) -> dict:
    import json
    ticket_key = state["ticket_key"]
    print("[FLOW] Fetching context")

    prompt = f"""You are an AI agent. Available tools:
1. get_jira_ticket(ticket_id)
2. search_confluence(query)

Given input ticket_id: {ticket_key}
Return JSON:
{{"tool": "tool_name", "params": {{...}}}}"""

    try:
        raw = call_llm(prompt, temperature=0.0, timeout=30)
        decision = json.loads(raw)
        ticket = call_tool(decision["tool"], decision["params"])
    except Exception:
        ticket = {"error": "tool selection failed"}

    context = build_full_ticket_context(ticket_key)
    context["ticket"] = ticket
    return {"context": context}


def generate_test_cases_node(state: PipelineState) -> dict:
    print("[FLOW] Generating test cases")
    result = generate_test_cases(state["context"])
    return {"test_cases": result}


def build_runbook(state: PipelineState) -> dict:
    print("[FLOW] Building runbook")
    ctx = state["context"]
    ticket = {
        "key":         ctx["key"],
        "summary":     ctx["summary"],
        "description": ctx["description"],
        "priority":    ctx["priority"],
        "status":      ctx["status"],
        "issuetype":   ctx["issue_type"],
        "project":     ctx["project"],
        "fixVersion":  (ctx.get("fix_versions") or ["auto"])[0],
    }

    base_runbook = generate_base_runbook(ctx)
    print("[FLOW] Base runbook generated")

    mop = generate_mop(ctx)
    print("[FLOW] MOP generated")

    user_prompt = build_execution_brief(ticket)
    plan = analyze_ticket(
        {"context": ticket, "base_runbook": base_runbook, "mop": mop},
        user_prompt,
    )
    return {"plan": plan}


def get_recommendation(state: PipelineState) -> dict:
    print("[FLOW] Making decision")
    result = generate_go_no_go(
        plan=state["plan"],
        test_cases=state["test_cases"],
    )
    return {"recommendation": result}


# ─────────────────────────────────────────────────────────
# Graph — sequential: fetch → test_cases → runbook → rec
# ─────────────────────────────────────────────────────────

def build_graph():
    graph = StateGraph(PipelineState)

    graph.add_node("fetch_context",       fetch_context)
    graph.add_node("generate_test_cases", generate_test_cases_node)
    graph.add_node("build_runbook",       build_runbook)
    graph.add_node("get_recommendation",  get_recommendation)

    graph.set_entry_point("fetch_context")
    graph.add_edge("fetch_context",       "generate_test_cases")
    graph.add_edge("generate_test_cases", "build_runbook")
    graph.add_edge("build_runbook",       "get_recommendation")
    graph.add_edge("get_recommendation",  END)

    return graph.compile()


pipeline = build_graph()


# ─────────────────────────────────────────────────────────
# Entry point
# ─────────────────────────────────────────────────────────

def run(ticket_key: str) -> dict:
    print(f"[FLOW] Starting pipeline for ticket: {ticket_key}")
    return pipeline.invoke({
        "ticket_key":     ticket_key,
        "context":        None,
        "test_cases":     None,
        "plan":           None,
        "recommendation": None,
    })


def run_group(group_type: str, group_value: str) -> dict:
    print(f"[FLOW] Starting group pipeline for {group_type}: {group_value}")

    tickets = get_tickets_by_group(group_type, group_value)

    ticket_contexts    = {}
    ticket_test_cases  = {}

    for ticket in tickets:
        print(f"[FLOW] Processing ticket: {ticket}")
        ctx = build_full_ticket_context(ticket)
        ticket_contexts[ticket] = ctx
        tc = generate_test_cases(ctx)
        ticket_test_cases[ticket] = tc

    combined_summary = "\n".join([
        str(c.get("summary") or c.get("description") or "")
        for c in ticket_contexts.values()
    ])

    combined_context = {
        "tickets":     tickets,
        "summary":     combined_summary,
        "description": combined_summary,
        # safe defaults expected by downstream functions
        "key":         group_value,
        "issue_type":  "Task",
        "priority":    "Medium",
        "status":      "",
        "project":     "",
        "fix_versions": [],
        "labels":      [],
        "components":  [],
        "sprint":      {},
        "linked_tickets": [],
        "subtasks":    [],
        "comments":    [],
        "attachments": [],
        "changelog":   [],
    }

    print("[FLOW] Combined context created")

    integration_test_cases = generate_test_cases(combined_context)

    try:
        base_runbook = generate_base_runbook(combined_context)
        print("[FLOW] Base runbook generated")

        mop = generate_mop(combined_context)
        print("[FLOW] MOP generated")

        print("[FLOW] Running analyze_ticket")
        plan = analyze_ticket(
            {"context": combined_context, "base_runbook": base_runbook, "mop": mop},
            combined_summary,
        )

        print("[FLOW] Running generate_go_no_go")
        recommendation = generate_go_no_go(
            plan=plan,
            test_cases=integration_test_cases,
        )
    except Exception as e:
        print(f"[ERROR] Failure in decision pipeline: {e}")
        raise

    return {
        "group_type":             group_type,
        "group_value":            group_value,
        "tickets":                tickets,
        "ticket_test_cases":      ticket_test_cases,
        "integration_test_cases": integration_test_cases,
        "plan":                   plan,
        "recommendation":         recommendation,
    }
