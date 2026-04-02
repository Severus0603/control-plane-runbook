import json

from decision_engine.llm_client import call_llm, parse_llm_json


def _normalise_step(s) -> dict:
    """
    Ensure a step is always {"description": str, "actions": [str, ...]}.
    Supports both old "commands" key and new "actions" key from the updated prompt.
    """
    if isinstance(s, dict):
        # Accept "actions" (new prompt) or "commands" (old prompt) — merge both
        actions = s.get("actions") or s.get("commands") or []
        if not isinstance(actions, list):
            actions = [str(actions)]
        actions = [str(a) for a in actions if a]
        return {
            "description": str(s.get("description") or s.get("title") or ""),
            "actions": actions,
            # Keep "commands" alias so old Streamlit rendering still works
            "commands": actions,
        }
    return {"description": str(s), "actions": [], "commands": []}


def _normalise_validation(val) -> dict:
    """
    Coerce validation into {"functional": [...], "api": [...], "database": [...], "performance": [...]}.
    Handles both the new dict format and the old flat list format.
    """
    if isinstance(val, dict):
        result = {}
        for k in ("functional", "api", "database", "performance"):
            items = val.get(k) or []
            result[k] = [str(v) for v in items] if isinstance(items, list) else [str(items)]
        return result
    # Old flat list — put everything in functional
    if isinstance(val, list):
        return {
            "functional": [str(v) for v in val if v],
            "api": [], "database": [], "performance": [],
        }
    return {"functional": [], "api": [], "database": [], "performance": []}


def _normalise_group(g) -> dict:
    """Ensure a group is always a proper dict with all expected fields."""
    if not isinstance(g, dict):
        return {"name": str(g), "type": "deployment", "tickets": [], "steps": [], "pre_checks": [], "validation": [], "rollback": ""}
    g["steps"]      = [_normalise_step(s) for s in (g.get("steps") or [])]
    g["pre_checks"] = [str(c) for c in (g.get("pre_checks") or []) if c]
    # Group validation stays as a flat list
    gval = g.get("validation") or []
    g["validation"] = [str(v) for v in gval if v] if isinstance(gval, list) else [str(gval)]
    g["tickets"]    = [str(t) for t in (g.get("tickets") or [])]
    g["rollback"]   = str(g.get("rollback") or "")
    g["name"]       = str(g.get("name") or "")
    g["type"]       = str(g.get("type") or "deployment")
    return g


def _normalise_plan(plan: dict) -> dict:
    """
    Coerce LLM output into the exact structure the UI and go_no_go expect.
    Handles new human-readable format (actions, validation dict, risk_level, verdict)
    and old format (commands, validation list) transparently.
    """
    # steps: list of normalised step dicts
    raw_steps = plan.get("steps") or []
    plan["steps"] = [_normalise_step(s) for s in raw_steps] if isinstance(raw_steps, list) else []

    # groups: list of group dicts
    raw_groups = plan.get("groups") or []
    plan["groups"] = [_normalise_group(g) for g in raw_groups if isinstance(g, dict)] if isinstance(raw_groups, list) else []

    # validation: normalise to structured dict
    plan["validation"] = _normalise_validation(plan.get("validation"))

    # pre_checks: always a flat list of strings
    pc = plan.get("pre_checks") or []
    plan["pre_checks"] = [str(v) for v in pc if v] if isinstance(pc, list) else [str(pc)]

    # string fields
    for field in ("summary", "probable_cause", "deployment_scope", "escalation",
                  "rollback", "risk_level", "risk_impact", "verdict", "verdict_justification"):
        plan[field] = str(plan.get(field) or "")

    # Ensure risk_level is valid
    if plan["risk_level"] not in ("Low", "Medium", "High"):
        plan["risk_level"] = "Medium"

    # Ensure verdict is valid
    if plan["verdict"] not in ("GO", "PAUSE", "ROLLBACK"):
        plan["verdict"] = "PAUSE"

    # estimated_timing: normalise to {"deployment", "validation", "rollback"}
    timing = plan.get("estimated_timing")
    if not isinstance(timing, dict):
        timing = {}
    plan["estimated_timing"] = {
        "deployment": str(timing.get("deployment") or "20–30 minutes"),
        "validation": str(timing.get("validation") or "10–15 minutes"),
        "rollback":   str(timing.get("rollback")   or "15–20 minutes"),
    }

    return plan


def generate_base_runbook(context: dict) -> dict:
    """
    Rule-based (no LLM) base runbook derived from ticket context.
    Provides structured steps, rollback, and validation as a scaffold for LLM refinement.
    """
    priority   = (context.get("priority") or "Medium").lower()
    issue_type = (context.get("issue_type") or context.get("issuetype") or "Task").lower()
    summary    = context.get("summary") or context.get("description") or ""
    fix_ver    = (context.get("fix_versions") or [context.get("fixVersion", "auto")])[0]

    steps = [
        f"Verify environment readiness for {fix_ver} deployment",
        f"Validate all pre-conditions are met for: {summary[:80]}",
        "Back up current state (config, DB snapshot if applicable)",
        "Apply changes in sequence as per ticket scope",
        "Run smoke tests to confirm successful deployment",
        "Notify stakeholders of deployment completion",
    ]

    if "migration" in issue_type or "migration" in summary.lower():
        steps.insert(2, "Run DB migration dry-run and confirm row counts")

    if priority in ("high", "critical"):
        steps.insert(0, "PRIORITY CHECK: Confirm incident bridge is open and on-call is notified")

    rollback = (
        f"Revert {fix_ver} deployment: restore backup, re-deploy previous version, "
        "validate rollback success, notify stakeholders"
    )

    validation = [
        "Health check endpoints return HTTP 200",
        "No increase in error rate post-deployment",
        "Key business flows verified via smoke test",
    ]

    return {"steps": steps, "rollback": rollback, "validation": validation}


def generate_mop(context: dict) -> dict:
    """
    Rule-based Method of Procedure derived from ticket context.
    Provides pre_checks, deployment_steps, post_checks, and rollback for LLM sequencing.
    """
    priority   = (context.get("priority") or "Medium").lower()
    issue_type = (context.get("issue_type") or context.get("issuetype") or "Task").lower()
    fix_ver    = (context.get("fix_versions") or [context.get("fixVersion", "auto")])[0]
    project    = context.get("project") or "project"

    pre_checks = [
        f"Confirm deployment window is approved for {fix_ver}",
        "Verify no active incidents in the target environment",
        "Confirm all required tickets are in DONE / ready-to-deploy status",
        "Check rollback artifacts are available and tested",
    ]

    if priority in ("high", "critical"):
        pre_checks.insert(0, "Escalation bridge open — on-call engineer confirmed available")

    if "migration" in issue_type or "db" in issue_type:
        pre_checks.append("Database backup completed and restore tested")
        pre_checks.append("Migration script reviewed and approved by DBA")

    deployment_steps = [
        f"Tag release {fix_ver} in source control",
        f"Trigger deployment pipeline for {project}",
        "Monitor deployment logs for errors",
        "Run automated health checks post-deploy",
    ]

    post_checks = [
        "All services reporting healthy in monitoring dashboard",
        "No error rate spike within 5 minutes post-deploy",
        "Functional smoke test suite passing",
        "Deployment record updated in change management system",
    ]

    rollback = (
        f"Stop deployment pipeline | restore previous {project} version | "
        "verify rollback health | close change record as failed | notify stakeholders"
    )

    return {
        "pre_checks":        pre_checks,
        "deployment_steps":  deployment_steps,
        "post_checks":       post_checks,
        "rollback":          rollback,
    }


def analyze_ticket(ticket: dict, user_prompt: str,
                   confluence_context: str = "",
                   ticket_groups: list = None,
                   base_runbook: dict = None,
                   mop: dict = None) -> dict:

    # Support new input structure: {"context": ..., "base_runbook": ..., "mop": ...}
    if "context" in ticket:
        ctx          = ticket.get("context") or {}
        base_runbook = ticket.get("base_runbook") or base_runbook or {}
        mop          = ticket.get("mop") or mop or {}
    else:
        ctx = ticket

    # Safe defaults
    ctx["summary"]     = ctx.get("summary") or ""
    ctx["description"] = ctx.get("description") or ctx["summary"]
    ctx["key"]         = ctx.get("key") or "UNKNOWN"

    print(f"[DEBUG] Base runbook: {base_runbook}")
    print(f"[DEBUG] MOP: {mop}")

    base_runbook_str = json.dumps(base_runbook, indent=2) if base_runbook else ""
    mop_str          = json.dumps(mop, indent=2) if mop else ""

    # Rebuild user_prompt from ctx if ticket was in new format (ctx may differ from original ticket)
    ticket = ctx

    # Ensure ticket_groups is always a list of dicts — guard against any malformed input
    if not isinstance(ticket_groups, list):
        ticket_groups = []
    ticket_groups = [g for g in ticket_groups if isinstance(g, dict)]

    groups_instruction = ""
    if ticket_groups:
        groups_instruction = "\n\nTICKET GROUPS — each group MUST get its own section in the runbook:\n"
        for g in ticket_groups:
            groups_instruction += f"\nGroup: {g.get('name','')} | Type: {g.get('type','')} | Tickets: {', '.join(str(t) for t in g.get('tickets', []))}"
            groups_instruction += f"\n  → This group needs specific pre-checks, steps, validation and rollback for its work type"

    confluence_section = f"\n\nCONFLUENCE DOCUMENTATION (use for context):\n{confluence_context}" if confluence_context else ""

    groups_schema = ""
    if ticket_groups:
        groups_schema = """,
  "groups": [
    {
      "name": "Descriptive group name reflecting the actual work",
      "type": "migration|bugfix|feature|deployment|testing",
      "tickets": ["DEV-XXX"],
      "pre_checks": ["Specific readiness check for this group's work type — plain English"],
      "steps": [{"description": "Step title", "actions": ["Plain English action 1", "Plain English action 2"]}],
      "validation": ["Specific validation check for this group — plain English"],
      "rollback": "Numbered plain English rollback specific to this group's changes"
    }
  ]"""

    base_runbook_section = ""
    if base_runbook_str:
        base_runbook_section = f"""

BASE RUNBOOK (rule-generated scaffold — refine and expand, do NOT ignore):
{base_runbook_str}
"""

    mop_section = ""
    if mop_str:
        mop_section = f"""

METHOD OF PROCEDURE (use for sequencing and safety ordering):
{mop_str}
"""

    prompt = f"""You are a senior DevOps engineer producing a production-grade deployment runbook for a real engineering team.

You are given a BASE RUNBOOK and a METHOD OF PROCEDURE (MOP) as inputs. REFINE and IMPROVE them. Do NOT ignore them. Do NOT recreate from scratch.

STRICT OUTPUT RULES:
- Return ONLY valid JSON — no markdown fences, no prose outside JSON
- Write ALL content in plain English — absolutely no shell commands, bash scripts, echo statements, or script syntax
- Keep each field concise — avoid repetition across sections
- steps[].actions must be human-readable instructions an engineer would follow, not terminal commands
- pre_checks: 4–6 key checks only — do not repeat what is in steps
- validation: group into exactly 4 categories, 2–4 checks each — do NOT list 15+ repetitive checks
- rollback: numbered concrete steps — "revert changes" is not acceptable
- escalation: name a specific role (on-call SRE, platform team lead) — not "contact team"
- estimated_timing: realistic estimates for a microservice deployment
- risk_level: must be exactly one of: Low, Medium, High
- verdict: must be exactly one of: GO, PAUSE, ROLLBACK

JSON SCHEMA (return this exact structure):
{{
  "summary": "1–2 sentences stating what is deployed, which services/components, and target environment",
  "probable_cause": "Business or technical reason these changes are needed",
  "deployment_scope": "Ticket IDs and service names included in this deployment",
  "pre_checks": [
    "Confirm deployment window is approved by the release manager",
    "Verify all upstream dependent services are healthy",
    "Confirm rollback artifacts for the previous version are available and tested",
    "Validate that environment configuration is correct for {{version}} in {{environment}}"
  ],
  "steps": [
    {{
      "description": "Step title — short and specific, e.g. Deploy Payment Service {{version}} to {{environment}}",
      "actions": [
        "Trigger the deployment pipeline for {{version}}",
        "Monitor deployment logs for errors or unexpected pod restarts",
        "Confirm all instances reach a healthy running state before proceeding to the next step"
      ]
    }}
  ]{groups_schema},
  "validation": {{
    "functional": [
      "Verify the primary end-to-end user flow completes without errors",
      "Confirm the changes from this ticket are active and behaving as expected"
    ],
    "api": [
      "All affected API endpoints return HTTP 200 with correct response payloads",
      "No increase in 4xx or 5xx error rates compared to pre-deployment baseline"
    ],
    "database": [
      "Confirm no migration errors in database logs",
      "Spot-check critical table row counts and data integrity"
    ],
    "performance": [
      "P95 latency is within the acceptable threshold defined in SLOs",
      "CPU and memory usage are stable within expected bounds post-deployment"
    ]
  }},
  "rollback": "1. Revert {{version}} to the previous release via the deployment pipeline. 2. Roll back any database schema migrations applied during this deployment. 3. Restart affected services and confirm they return to a healthy state. 4. Notify the on-call team and update the incident record with rollback status.",
  "risk_level": "Low",
  "risk_impact": "One sentence: business or technical impact if this deployment fails",
  "escalation": "Escalate to the on-call SRE if any deployment step fails or validation does not pass within 15 minutes. Contact the platform team lead for database rollback decisions.",
  "verdict": "GO",
  "verdict_justification": "One sentence justifying the GO/PAUSE/ROLLBACK decision based on the ticket scope and risk level",
  "estimated_timing": {{
    "deployment": "Estimated time to complete deployment steps (e.g. 20–30 minutes)",
    "validation": "Estimated time for validation checks (e.g. 10–15 minutes)",
    "rollback": "Estimated time if rollback is required (e.g. 15–20 minutes)"
  }}
}}

DEPLOYMENT CONTEXT:
{user_prompt}{groups_instruction}{confluence_section}{base_runbook_section}{mop_section}
"""

    content = call_llm(prompt, temperature=0.2, timeout=120)
    plan = parse_llm_json(content, fallback={
        "status":        "fallback",
        "runbook":       content,
        "summary":       "Runbook generation encountered a formatting issue. Raw LLM output preserved.",
        "pre_checks":    [],
        "steps":         [],
        "groups":        [],
        "validation":    [],
        "escalation":    "Review raw runbook output manually.",
        "rollback":      "Manual rollback required — see raw runbook output.",
        "note":          "Returned raw LLM output due to JSON parsing failure",
    })
    return _normalise_plan(plan)
