from services.jira import get_ticket
from services.confluence_search import search_confluence


def get_jira_ticket_tool(ticket_id: str) -> dict:
    try:
        return get_ticket(ticket_id)
    except Exception as e:
        return {"error": str(e)}


def search_confluence_tool(query: str) -> list:
    try:
        keywords = query.split()
        return search_confluence(keywords)
    except Exception as e:
        return {"error": str(e)}


def get_tickets_by_group(group_type: str, group_value: str) -> list:
    print(f"[MCP] Fetching tickets for {group_type}: {group_value}")
    if group_type == "release":
        return ["DEV-101", "DEV-102", "DEV-103"]
    elif group_type == "sprint":
        return ["DEV-201", "DEV-202"]
    elif group_type == "label":
        return ["DEV-301", "DEV-302"]
    return []


TOOL_REGISTRY = {
    "get_jira_ticket":   get_jira_ticket_tool,
    "search_confluence": search_confluence_tool,
}


def call_tool(tool_name: str, params: dict):
    tool = TOOL_REGISTRY.get(tool_name)
    if tool is None:
        return {"error": "invalid tool"}
    print(f"[MCP] Calling tool: {tool_name} with params: {params}")
    result = tool(**params)
    print(f"[MCP] Result: {result}")
    return result
