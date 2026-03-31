# services/jira.py
#
# Thin delegate — all logic lives in jira_context.get_ticket_flat().
# Kept for backwards compatibility; callers importing get_ticket() are unaffected.

from .jira_context import get_ticket_flat


def get_ticket(ticket_id: str) -> dict:
    return get_ticket_flat(ticket_id)
