import json
import os
import requests
from dotenv import load_dotenv

load_dotenv()

_BASE_URL = os.getenv("ANTHROPIC_BASE_URL", "https://api.anthropic.com/v1/messages")
_API_KEY  = os.getenv("ANTHROPIC_API_KEY")
_MODEL    = os.getenv("ANTHROPIC_MODEL", "claude-3-haiku-20240307")


def call_llm(prompt: str, temperature: float = 0.1, timeout: int = 60) -> str:
    """
    Single HTTP call to the Anthropic Claude endpoint.
    Returns the raw content string from the model response (stripped).
    Raises requests.HTTPError on non-2xx responses.
    """
    print(f"[LLM] Provider: Anthropic | Model: {_MODEL} | API key prefix: {(_API_KEY or '')[:10]}...")
    print(f"[LLM] Calling model with prompt size: {len(prompt)}")
    r = requests.post(
        _BASE_URL,
        headers={
            "x-api-key":         _API_KEY,
            "anthropic-version": "2023-06-01",
            "content-type":      "application/json",
        },
        json={
            "model":       _MODEL,
            "max_tokens":  8192,
            "temperature": temperature,
            "messages":    [{"role": "user", "content": prompt}],
        },
        timeout=timeout,
    )
    if not r.ok:
        print("[LLM] Anthropic status:", r.status_code)
        print("[LLM] Anthropic body:", r.text[:2000])
    r.raise_for_status()
    print("[LLM] Response received")
    return r.json()["content"][0]["text"].strip()


def _repair_json(content: str) -> str:
    """Escape literal control characters inside JSON string values."""
    result = []
    in_string  = False
    escape_next = False
    for ch in content:
        if escape_next:
            result.append(ch)
            escape_next = False
        elif ch == "\\" and in_string:
            result.append(ch)
            escape_next = True
        elif ch == '"':
            in_string = not in_string
            result.append(ch)
        elif in_string and ch == "\n":
            result.append("\\n")
        elif in_string and ch == "\r":
            result.append("\\r")
        elif in_string and ch == "\t":
            result.append("\\t")
        else:
            result.append(ch)
    return "".join(result)


def _strip_fences(content: str) -> str:
    """Remove markdown code fences from LLM output."""
    content = content.strip()
    if content.startswith("```"):
        content = content[content.index("\n") + 1:]
        if "```" in content:
            content = content[:content.rindex("```")]
    return content.strip()


def _try_parse(content: str):
    """Try json.loads, then repair + json.loads. Returns parsed value or raises."""
    try:
        return json.loads(content)
    except json.JSONDecodeError:
        pass
    return json.loads(_repair_json(content))


def parse_llm_json(response: str, fallback: dict = None) -> dict:
    """
    Robustly parse a JSON object from an LLM response string.
    Handles markdown fences, leading/trailing text, and unescaped control characters.
    Never raises — returns fallback dict on total failure.
    """
    content = _strip_fences(response)

    # Prefer the outermost { ... } block
    obj_start = content.find("{")
    obj_end   = content.rfind("}")
    if obj_start != -1 and obj_end > obj_start:
        try:
            return _try_parse(content[obj_start:obj_end + 1])
        except json.JSONDecodeError:
            pass

    # Full content fallback attempt
    try:
        result = _try_parse(content)
        if isinstance(result, (dict, list)):
            return result if isinstance(result, dict) else {"items": result}
    except json.JSONDecodeError:
        pass

    print(f"[ERROR] JSON parsing failed entirely")
    print(f"[DEBUG] Raw response (first 500 chars): {response[:500]}")
    if fallback is None:
        fallback = {
            "status":  "fallback",
            "runbook": response,
            "note":    "Returned raw LLM output due to JSON parsing failure",
        }
    return fallback


def parse_llm_list(response: str, fallback: list = None) -> list:
    """
    Robustly parse a JSON array from an LLM response string.
    Handles markdown fences and unescaped control characters.
    Never raises — returns fallback list on total failure.
    """
    if fallback is None:
        fallback = []

    content = _strip_fences(response)

    # Prefer the outermost [ ... ] block
    arr_start = content.find("[")
    arr_end   = content.rfind("]")
    if arr_start != -1 and arr_end > arr_start:
        try:
            result = _try_parse(content[arr_start:arr_end + 1])
            if isinstance(result, list):
                return result
        except json.JSONDecodeError:
            pass

    # Full content fallback attempt
    try:
        result = _try_parse(content)
        if isinstance(result, list):
            return result
        if isinstance(result, dict):
            # LLM wrapped the array: {"groups": [...]} or {"items": [...]}
            for v in result.values():
                if isinstance(v, list):
                    return v
    except json.JSONDecodeError:
        pass

    print(f"[ERROR] JSON list parsing failed entirely")
    print(f"[DEBUG] Raw response (first 500 chars): {response[:500]}")
    return fallback
