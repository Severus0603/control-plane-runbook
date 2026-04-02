import json

from decision_engine.llm_client import call_llm, parse_llm_list


def detect_ticket_groups(tickets_context: list) -> list:
    if not tickets_context or len(tickets_context) < 2:
        return []

    summaries = []
    for t in tickets_context:
        summaries.append({
            "key":         t.get("key", ""),
            "summary":     t.get("summary", ""),
            "issue_type":  t.get("issue_type", ""),
            "description": (t.get("description", "") or "")[:200],
            "labels":      t.get("labels", []),
            "components":  t.get("components", []),
            "priority":    t.get("priority", ""),
            "fix_version": t.get("fixVersion", ""),
            "linked_to":   [l.get("key","") for l in (t.get("linked_tickets") or [])[:3]],
            "sprint":      t.get("sprint", {}).get("name", "") if isinstance(t.get("sprint"), dict) else "",
        })

    prompt = f"""You are a DevOps engineer planning a sprint deployment runbook.
Group these Jira tickets by their nature of work.

Grouping criteria (use ALL available signals):
1. Issue type (Bug=bugfix, Story/Epic=feature, Task=migration/deployment/testing)
2. Summary keywords (migrate/schema/db → migration, fix/bug/error → bugfix, deploy/release/qa → deployment, implement/add/new → feature)
3. Labels and components (shared labels/components = likely same group)
4. Linked tickets (linked tickets often belong together)
5. Description content (what the ticket actually does)
6. Fix version (same version = may be related)

Group types: migration | bugfix | feature | deployment | testing

Return ONLY a valid JSON array. No markdown.

SCHEMA:
[
  {{
    "name": "Descriptive group name based on actual work",
    "type": "migration|bugfix|feature|deployment|testing",
    "tickets": ["DEV-XXX", "DEV-YYY"],
    "reason": "Specific reason why these tickets are grouped — what they have in common"
  }}
]

Rules:
- Every ticket must appear in exactly one group
- Max 4 groups, min 1 group
- Tickets with similar purpose/domain/labels should be in same group
- Single-ticket groups are fine if the work type is clearly different from all others
- Group name should reflect the actual work, not just the type

TICKETS WITH FULL CONTEXT:
{json.dumps(summaries, indent=2)}
"""

    content = call_llm(prompt, temperature=0.1, timeout=60)
    groups = parse_llm_list(content, fallback=[])
    # Ensure every item is a dict — guard against string items
    return [g for g in groups if isinstance(g, dict)]
