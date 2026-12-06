"""Inference via the locally authenticated Codex CLI."""
import json
import os
import subprocess
import tempfile
import time
from pathlib import Path

DISABLED_FEATURES = (
    "shell_tool", "unified_exec", "code_mode_host", "apps", "plugins",
    "memories", "multi_agent", "multi_agent_v2", "browser_use",
    "browser_use_external",
)


def complete(model, prompt, system, schema, effort):
    with tempfile.TemporaryDirectory(prefix="evalgen-codex-") as cwd:
        folder = Path(cwd)
        output_path = folder / "answer.txt"
        cmd = [os.environ.get("CODEX_BIN", "codex"), "exec", "--ignore-user-config",
               "--ephemeral", "--sandbox", "read-only", "--skip-git-repo-check",
               "-C", cwd, "-c", 'web_search="disabled"', "-c", 'approval_policy="never"',
               "--model", model, "--json", "--output-last-message", str(output_path)]
        for feature in DISABLED_FEATURES:
            cmd.extend(["--disable", feature])
        if effort:
            cmd.extend(["-c", "model_reasoning_effort=" + json.dumps(effort)])
        if schema:
            schema_path = folder / "schema.json"
            schema_path.write_text(json.dumps(schema), encoding="utf-8")
            cmd.extend(["--output-schema", str(schema_path)])

        instruction = ("Complete the evaluation task below using the supplied text. "
                       "Answer directly without tools or external context.")
        if system:
            instruction += "\n\n" + system
        started = time.monotonic()
        try:
            result = subprocess.run([*cmd, "-"], input=f"{instruction}\n\n{prompt}",
                                    text=True, capture_output=True, timeout=300)
        except FileNotFoundError as exc:
            raise RuntimeError("Install the Codex CLI, or set CODEX_BIN to its executable.") from exc
        except subprocess.TimeoutExpired as exc:
            raise RuntimeError(f"Codex timed out while running {model}.") from exc
        if result.returncode or not output_path.is_file():
            # The CLI transcript can contain submitted text. Keep it out of
            # application error responses.
            raise RuntimeError(f"Codex could not complete the request with {model}. "
                               "Check `codex login status`, model access, and your Codex usage limits.")
        answer = output_path.read_text(encoding="utf-8").strip()
    if not answer:
        raise RuntimeError(f"Codex returned an empty response from {model}.")
    try:
        structured = json.loads(answer) if schema else None
    except ValueError as exc:
        raise RuntimeError(f"Codex returned invalid JSON from {model}.") from exc
    return {"text": answer, "structured": structured, "model": "codex/" + model,
            "cost_usd": 0.0, "ms": int((time.monotonic() - started) * 1000), "cached": False}
