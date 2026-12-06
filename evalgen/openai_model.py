"""The OpenAI Responses API backend for hosted inference."""
import json
import os
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def complete(model, prompt, system, schema, effort):
    api_key = os.getenv("OPENAI_API_KEY")
    if not api_key:
        raise RuntimeError("Set OPENAI_API_KEY on the server to enable grading.")
    payload = {"model": model, "input": prompt, "store": False}
    if system:
        payload["instructions"] = system
    if effort:
        payload["reasoning"] = {"effort": effort}
    if schema:
        payload["text"] = {"format": {"type": "json_schema", "name": "evaluation",
                                      "strict": True, "schema": schema}}
    request = Request("https://api.openai.com/v1/responses", data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + api_key, "Content-Type": "application/json"})
    started = time.monotonic()
    try:
        with urlopen(request, timeout=65) as response:
            result = json.load(response)
    except HTTPError as exc:
        messages = {401: "Check the OpenAI API key configured on the server.",
                    403: "Check the OpenAI project's model permissions.",
                    404: f"Check access to the configured OpenAI model {model}.",
                    429: "OpenAI rate or billing limits were reached. Check the project limits and retry."}
        raise RuntimeError(messages.get(exc.code, f"OpenAI returned HTTP {exc.code}.")) from exc
    except (TimeoutError, URLError) as exc:
        raise RuntimeError("The OpenAI request could not complete. Try again.") from exc

    content = [part for item in result.get("output", []) if item.get("type") == "message"
               for part in item.get("content", [])]
    if any(part.get("type") == "refusal" for part in content):
        raise RuntimeError("The model declined to grade this input.")
    answer = "".join(part["text"] for part in content if part.get("type") == "output_text")
    if result.get("status") != "completed" or not answer:
        raise RuntimeError("OpenAI returned an incomplete evaluation.")
    try:
        structured = json.loads(answer) if schema else None
    except ValueError as exc:
        raise RuntimeError("OpenAI returned invalid evaluation JSON.") from exc
    return {"text": answer, "structured": structured, "model": "openai/" + model,
            "cost_usd": 0.0, "ms": int((time.monotonic() - started) * 1000), "cached": False}
