from decision_engine.llm_client import call_llm, parse_llm_json


def generate_go_no_go(plan: dict, test_cases: dict, sprint_summaries: list = None, runtime_metrics: dict = None) -> dict:
    # Normalise groups — must be a list of dicts
    raw_groups = plan.get("groups") or []
    groups = [g for g in raw_groups if isinstance(g, dict)] if isinstance(raw_groups, list) else []

    # Normalise test_suite — may be a flat list or a dict keyed by priority
    raw_suite = test_cases.get("test_suite", [])
    if isinstance(raw_suite, dict):
        # flatten {"P1": [...], "P2": [...]} into a single list
        all_tests = []
        for v in raw_suite.values():
            if isinstance(v, list):
                all_tests.extend([t for t in v if isinstance(t, dict)])
    elif isinstance(raw_suite, list):
        all_tests = [t for t in raw_suite if isinstance(t, dict)]
    else:
        all_tests = []

    p1_cases   = [t for t in all_tests if t.get("priority") == "P1"]
    p2_cases   = [t for t in all_tests if t.get("priority") == "P2"]
    qa_notes   = str(test_cases.get("qa_notes") or "")
    # risk_level from test_cases takes precedence; fall back to plan's risk_level
    risk_level = str(test_cases.get("risk_level") or plan.get("risk_level") or "Medium")
    total      = len(all_tests)
    p1_count   = len(p1_cases)
    p2_count   = len(p2_cases)
    neg_count  = len([t for t in all_tests if t.get("category") == "Negative"])
    has_migration = any(g.get("type") == "migration" for g in groups)
    has_bugfix    = any(g.get("type") == "bugfix"    for g in groups)

    groups_lines = []
    for g in groups:
        groups_lines.append("  - " + str(g.get("name","")) + " (" + str(g.get("type","")) + ") tickets: " + ", ".join(str(t) for t in g.get("tickets", [])))
        groups_lines.append("    Rollback: " + str(g.get("rollback", "NOT DEFINED")))
    groups_text = chr(10).join(groups_lines)

    p1_lines = []
    for t in p1_cases:
        p1_lines.append("  [" + str(t.get("id","")) + "] " + str(t.get("title","")) + " -> MUST PASS: " + str(t.get("expected_result","")))
    p1_text = chr(10).join(p1_lines)

    sprint_text = ""
    if sprint_summaries:
        sprint_lines = []
        for s in sprint_summaries:
            if isinstance(s, dict):
                sprint_lines.append(str(s.get("key","")) + " (" + str(s.get("issue_type","Task")) + ")")
        sprint_text = "Sprint: " + ", ".join(sprint_lines)

    prompt = (
        "You are a senior release manager making a Go/No-Go deployment decision.\n\n"
        "Return ONLY valid JSON. No markdown.\n\n"
        "{\n"
        '  "verdict": "GO or PAUSE or ROLLBACK",\n'
        '  "confidence": 0.0,\n'
        '  "summary": "one sentence verdict explanation",\n'
        '  "metrics_evaluated": {\n'
        '    "total_test_cases": ' + str(total) + ',\n'
        '    "p1_cases": ' + str(p1_count) + ',\n'
        '    "p2_cases": ' + str(p2_count) + ',\n'
        '    "negative_cases": ' + str(neg_count) + ',\n'
        '    "risk_level": "' + risk_level + '",\n'
        '    "groups_count": ' + str(len(groups)) + ',\n'
        '    "has_migration_group": ' + str(has_migration).lower() + ',\n'
        '    "has_bugfix_group": ' + str(has_bugfix).lower() + ',\n'
        '    "pods_ready_percent": "evaluate: 100% expected for GO",\n'
        '    "error_rate_percent": "evaluate: <1% for GO, 1-3% for PAUSE, >3% ROLLBACK",\n'
        '    "latency_p95_ms": "evaluate: <500ms for GO, 500-800ms for PAUSE, >800ms ROLLBACK"\n'
        "  },\n"
        '  "release_constraints_checked": ["Constraint: PASS or FAIL"],\n'
        '  "reasons": ["specific reason referencing actual ticket or group"],\n'
        '  "risks": ["specific risk identified"],\n'
        '  "conditions": ["what must be resolved before proceeding — empty array if GO"],\n'
        '  "deployment_sequence": ["recommended execution order for groups"]\n'
        "}\n\n"
        "VERDICT RULES:\n"
        "- GO: P1 cases well-defined, rollback exists for every group, no critical blockers\n"
        "- PAUSE: Vague P1 results, missing rollback, unresolved QA dependencies\n"
        "- ROLLBACK: No P1 cases, no rollback defined, migration has no backup\n\n"
        "RELEASE CONSTRAINTS TO CHECK:\n"
        "1. Every group must have a defined rollback procedure\n"
        "2. Migration groups must run before deployment groups\n"
        "3. P1 cases must have specific measurable expected results\n"
        "4. QA notes must not have unresolved blocking dependencies\n"
        "5. High or Critical risk requires at least 5 P1 cases\n\n"
        "METRICS:\n"
        "  Test Coverage: total=" + str(total) + " p1=" + str(p1_count) +
        " p2=" + str(p2_count) + " negative=" + str(neg_count) + " risk=" + risk_level + "\n"
        "  Ticket Groups: count=" + str(len(groups)) + " migration=" + str(has_migration) +
        " bugfix=" + str(has_bugfix) + "\n"
        "  Runtime Health Metrics:\n"
        "    pods_ready_percent=" + str((runtime_metrics or {}).get("pods_ready_percent", "not provided")) +
        " (threshold: 100% = GO, <100% = PAUSE)\n"
        "    error_rate_percent=" + str((runtime_metrics or {}).get("error_rate_percent", "not provided")) +
        " (threshold: <1% = GO, 1-3% = PAUSE, >3% = ROLLBACK)\n"
        "    latency_p95_ms=" + str((runtime_metrics or {}).get("latency_p95_ms", "not provided")) +
        " (threshold: <500ms = GO, 500-800ms = PAUSE, >800ms = ROLLBACK)\n\n"
        "RUNBOOK SUMMARY: " + plan.get("summary","") + "\n"
        "ESCALATION: " + plan.get("escalation","") + "\n\n"
        "GROUPS WITH ROLLBACKS:\n" + groups_text + "\n\n"
        + sprint_text + "\n\n"
        "P1 TEST CASES:\n" + p1_text + "\n\n"
        "QA NOTES:\n" + qa_notes
    )

    txt = call_llm(prompt, temperature=0.1, timeout=60)
    result = parse_llm_json(txt, fallback={
        "verdict":    "PAUSE",
        "confidence": 0.0,
        "reasons":    ["Go/No-Go decision could not be parsed — manual review required."],
        "conditions": [],
        "note":       "Returned fallback due to JSON parsing failure",
    })
    print(f"[DECISION] Verdict: {result.get('verdict')}, Confidence: {result.get('confidence')}")
    return result