import os
import json
from http.client import HTTPConnection

from agents.config import LLM_MODEL, LLM_TIMEOUT_S


def local_response(schema, prompt, model):
    """Optional local Ollama JSON mode. Never forwards credentials or falls back to cloud."""
    client = HTTPConnection("127.0.0.1", 11434, timeout=LLM_TIMEOUT_S)
    try:
        body = json.dumps({"model": model, "prompt": prompt, "stream": False,
                           "format": schema.model_json_schema(), "options": {"temperature": 0}})
        client.request("POST", "/api/generate", body=body, headers={"Content-Type": "application/json"})
        response = client.getresponse()
        if response.status != 200:
            raise ValueError("Local model unavailable")
        return schema.model_validate_json(json.loads(response.read(1000000))["response"])
    finally:
        client.close()


def call_structured(schema, prompt):
    """Ask the LLM for output that fits a Pydantic schema.

    NEVER raises. Returns (parsed_or_None, info). `info` always records the model,
    whether it worked, the raw response text / tool calls, and any error, so a
    failure becomes a logged fallback instead of a crashed run."""
    info = {"model": LLM_MODEL, "ok": False, "raw_text": None, "tool_calls": None, "error": None}

    if os.environ.get("HEDGE_FUND_NO_LLM") == "1":
        info["error"] = "Groq disabled"
        return None, info
    local = os.environ.get("HEDGE_FUND_LOCAL_MODEL")
    if local:
        info["model"] = f"local/{local}"
        try:
            parsed = local_response(schema, prompt, local)
            info.update(ok=True, raw_text=parsed.model_dump_json())
            return parsed, info
        except Exception as exc:
            info["error"] = f"Local inference failed ({type(exc).__name__})"
            return None, info
    api_key = os.environ.get("GROQ_API_KEY")
    if not api_key:
        info["error"] = "GROQ_API_KEY not set"
        return None, info

    try:
        from langchain_groq import ChatGroq

        llm = ChatGroq(model=LLM_MODEL, temperature=0, api_key=api_key,
                       timeout=LLM_TIMEOUT_S, max_retries=0)
        out = llm.with_structured_output(schema, include_raw=True).invoke(prompt)
    except Exception as e:
        info["error"] = f"{type(e).__name__} (status {getattr(e, 'status_code', 'unknown')})"
        return None, info

    if isinstance(out, dict) and "parsed" in out:
        raw = out.get("raw")
        info["raw_text"] = str(getattr(raw, "content", "") or "")
        info["tool_calls"] = getattr(raw, "tool_calls", None)
        parsed = out.get("parsed")
        if parsed is None:
            info["error"] = f"unparseable output: {out.get('parsing_error')}"
            return None, info
    else:
        parsed = out

    if not isinstance(parsed, schema):
        info["error"] = "Unexpected response schema"
        return None, info
    info["ok"] = True
    return parsed, info
