"""Structured inference through a local Ollama instance."""
import json
import os
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def chat(model, prompt, system, schema):
    messages = []
    if system:
        messages.append({"role": "system", "content": system})
    messages.append({"role": "user", "content": prompt})
    # Reserve room for the JSON response. A UTF-8 byte is a conservative
    # upper bound on input token count for the Qwen tokenizer.
    budget = len((prompt + (system or "")).encode()) + 2304
    context = next((n for n in (8192, 16384, 32768) if budget <= n), None)
    if context is None:
        raise ValueError("Input exceeds the configured local model context. Use a shorter paper or excerpt.")
    body = {"model": model, "messages": messages, "stream": False,
            "options": {"temperature": 0, "seed": 0, "num_ctx": context, "num_predict": 2048}}
    if schema:
        body["format"] = schema
    host = os.getenv("EVALGEN_OLLAMA_URL", "http://127.0.0.1:11434").rstrip("/")
    req = Request(host + "/api/chat", data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
    try:
        with urlopen(req, timeout=600) as res:
            reply = json.load(res)
    except HTTPError as exc:
        raise RuntimeError(f"Ollama returned {exc.code}: {exc.read(500).decode(errors='replace')}") from exc
    except (URLError, TimeoutError) as exc:
        raise RuntimeError("Ollama is unavailable. Start ollama serve and pull the configured model.") from exc
    if reply.get("done_reason") == "length":
        raise RuntimeError("The model reached its output limit. Try a shorter input.")
    answer = reply["message"]["content"]
    return {"text": answer, "structured": json.loads(answer) if schema else None,
            "model": "ollama/" + model, "cost_usd": 0.0, "ms": reply.get("total_duration", 0) // 1000000, "cached": False}
