from decision_engine.llm_client import call_llm
from decision_engine.ticket_grouper import detect_ticket_groups
from decision_engine.runbook_builder import analyze_ticket
from decision_engine.go_no_go import generate_go_no_go

__all__ = ["call_llm", "detect_ticket_groups", "analyze_ticket", "build_execution_brief", "generate_go_no_go"]


def build_execution_brief(ticket: dict) -> str:
    return f"Deploy version {ticket.get('fixVersion','')} related to:\n{ticket.get('summary','')}\n\nDetails:\n{ticket.get('description','')}\n\nPriority: {ticket.get('priority','')}".strip()
