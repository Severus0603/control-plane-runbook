import os
import requests
from dotenv import load_dotenv

load_dotenv()

_BASE_URL = os.getenv("GROQ_BASE_URL")
_API_KEY  = os.getenv("GROQ_API_KEY")
_MODEL    = os.getenv("GROQ_MODEL")


def call_llm(prompt: str, temperature: float = 0.1, timeout: int = 60) -> str:
    """
    Single HTTP call to the Groq LLM endpoint.
    Returns the raw content string from the model response (stripped).
    Raises requests.HTTPError on non-2xx responses.
    """
    print(f"[LLM] Calling model with prompt size: {len(prompt)}")
    r = requests.post(
        _BASE_URL,
        headers={"Authorization": f"Bearer {_API_KEY}", "Content-Type": "application/json"},
        json={
            "model":       _MODEL,
            "messages":    [{"role": "user", "content": prompt}],
            "temperature": temperature,
        },
        timeout=timeout,
    )
    if not r.ok:
        print("Groq status:", r.status_code)
        print("Groq body:", r.text[:2000])
    r.raise_for_status()
    print("[LLM] Response received")
    return r.json()["choices"][0]["message"]["content"].strip()
