from fastapi import FastAPI, HTTPException
from workflow.langgraph_pipeline import run, run_group
from pydantic import BaseModel
from services.jira import get_ticket
from services.llm import analyze_ticket
from services.rundeck_executor import RundeckExecutor
from typing import Optional

app = FastAPI()

executor = RundeckExecutor()


@app.post("/generate-runbook")
def generate_runbook(issue_key: str):

    ticket = get_ticket(issue_key)

    user_prompt = f"""
Create an execution runbook for this Jira ticket.

Summary: {ticket['summary']}
Description: {ticket['description']}
Priority: {ticket['priority']}
"""

    plan = analyze_ticket(ticket, user_prompt)

    return {
        "ticket": ticket,
        "plan": plan
    }


class ControlPlaneRequest(BaseModel):
    mode: str = "ticket"
    ticket_id: Optional[str] = None
    group_type: Optional[str] = None
    group_value: Optional[str] = None


@app.post("/run-control-plane")
def run_control_plane(body: ControlPlaneRequest):
    try:
        if body.mode == "group":
            if not body.group_type or not body.group_value:
                raise HTTPException(status_code=400, detail="group_type and group_value are required for group mode")
            print(f"[API] Received group request: {body.group_type}={body.group_value}")
            result = run_group(body.group_type, body.group_value)
        else:
            if not body.ticket_id:
                raise HTTPException(status_code=400, detail="ticket_id is required for ticket mode")
            print(f"[API] Received request for ticket: {body.ticket_id}")
            result = run(body.ticket_id)
        return {"status": "success", "mode": body.mode, "data": result}
    except HTTPException:
        raise
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/execute-runbook")
def execute_runbook(ticket: dict, plan: dict):

    execution = executor.run(
        ticket,
        plan,
        options={
            "environment": "QA",
            "version": ticket["fixVersion"],
            "dry_run": "false"
        },
        context={}
    )

    execution_id = execution["id"]
    execution_url = executor.get_execution_url(execution_id)

    return {
        "execution_id": execution_id,
        "execution_url": execution_url
    }