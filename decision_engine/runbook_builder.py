import json

from decision_engine.llm_client import call_llm


def analyze_ticket(ticket: dict, user_prompt: str,
                   confluence_context: str = "",
                   ticket_groups: list = None) -> dict:

    groups_instruction = ""
    if ticket_groups:
        groups_instruction = "\n\nTICKET GROUPS — each group MUST get its own section in the runbook:\n"
        for g in ticket_groups:
            groups_instruction += f"\nGroup: {g['name']} | Type: {g['type']} | Tickets: {', '.join(g['tickets'])}"
            groups_instruction += f"\n  → This group needs specific pre-checks, steps, validation and rollback for its work type"

    confluence_section = f"\n\nCONFLUENCE DOCUMENTATION (use for context):\n{confluence_context}" if confluence_context else ""

    groups_schema = ""
    if ticket_groups:
        groups_schema = """,
  "groups": [
    {
      "name": "Group name e.g. DB Migration",
      "type": "migration|bugfix|feature|deployment",
      "tickets": ["DEV-XXX"],
      "pre_checks": ["Specific pre-check for THIS group's work type"],
      "steps": [{"description": "Step title", "commands": ["command1", "command2"]}],
      "validation": ["Specific validation for THIS group"],
      "rollback": "Concrete rollback steps specific to this group's changes"
    }
  ]"""

    prompt = f"""You are a senior DevOps engineer writing a professional operational runbook.

This is ONE runbook covering multiple tickets in a sprint. It has:
- Global sections (apply to entire deployment)
- Group sections (specific to each ticket group's work type)

Return ONLY valid JSON. No markdown fences.

JSON SCHEMA:
{{
  "summary": "One paragraph describing ALL tickets and what this deployment achieves",
  "probable_cause": "Why all these changes are needed together in this sprint",
  "pre_checks": [
    "Global pre-check that applies before any group runs"
  ],
  "steps": [
    {{
      "description": "Global step title",
      "commands": ["command1", "command2", "command3"]
    }}
  ]{groups_schema},
  "validation": ["Global validation after all groups complete"],
  "escalation": "Specific person/team, contact method, and action to take if deployment fails",
  "rollback": "Global rollback procedure if the entire deployment needs to be reverted"
}}

IMPORTANT RULES:
- summary must mention all tickets and their purpose
- Global steps = high-level orchestration (4 steps minimum)
- Each group section = work-type-specific (migration needs DB backup check, bugfix needs reproduction check, etc.)
- Commands: /bin/sh compatible, allowed: echo, mkdir, touch, ls, date, whoami
- Use {{environment}} and {{version}} placeholders
- NO absolute paths, NO sudo, NO docker, NO systemctl
- Every step must echo its progress
- escalation must be concrete (not "contact team")
- rollback must be concrete steps (not "revert changes")
- Each group's rollback must be DIFFERENT and specific to that group's work type

DEPLOYMENT CONTEXT:
{user_prompt}{groups_instruction}{confluence_section}
"""

    content = call_llm(prompt, temperature=0.2, timeout=120)
    if content.startswith("```"):
        content = content.split("```")[1]
        if content.startswith("json"): content = content[4:]
    return json.loads(content.strip())
