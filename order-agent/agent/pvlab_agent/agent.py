"""The agent loop: Claude (Anthropic Messages API) + the tools in tools.py.

One run = one incoming email. The loop sends the conversation to the model, executes every
tool the model asks for, returns the results, and stops when the model has called
submit_result (or after loop.max_turns).
"""
from __future__ import annotations

import json
from pathlib import Path

import yaml

from .store import Store
from .tools import TOOL_SCHEMAS, Tools

ROOT = Path(__file__).resolve().parent.parent


def load_config(path: Path = ROOT / "config.yaml") -> dict:
    return yaml.safe_load(path.read_text(encoding="utf-8"))


def build_prompts(cfg: dict, email: dict) -> tuple[str, str]:
    system = (ROOT / cfg["paths"]["system_prompt"]).read_text(encoding="utf-8").format(**cfg["thresholds"])
    att = "\n".join(f"<attachment name=\"{a['filename']}\">\n{a['text']}\n</attachment>" for a in email.get("attachments", [])) or "(none)"
    task = (ROOT / cfg["paths"]["task_prompt"]).read_text(encoding="utf-8")
    task = (task.replace("{message_id}", email["message_id"]).replace("{received_at}", email["received_at"])
                .replace("{from}", email["from"]).replace("{subject}", email["subject"])
                .replace("{body}", email["body"]).replace("{attachments}", att))
    return system, task


def request_params(cfg: dict, system: str) -> dict:
    """The exact model parameters sent on every call (documented in AGENT_CONFIG.md, section 3)."""
    params = {
        "model": cfg["model"]["id"],
        "max_tokens": cfg["model"]["max_tokens"],
        "system": system,
        "tools": TOOL_SCHEMAS,
    }
    extra = {"output_config": {"effort": cfg["model"]["effort"]}}
    if cfg["model"].get("thinking") == "adaptive":
        extra["thinking"] = {"type": "adaptive"}
    params["extra_body"] = extra  # sent as-is, so it works on SDK versions without typed fields
    return params


def run(email: dict, client, cfg: dict | None = None, out_dir: Path | None = None, verbose: bool = True) -> dict:
    cfg = cfg or load_config()
    store = Store(ROOT / cfg["paths"]["data_dir"], out_dir or ROOT / cfg["paths"]["out_dir"])
    tools = Tools(store, cfg["company"], cfg["thresholds"])
    system, task = build_prompts(cfg, email)
    params = request_params(cfg, system)
    messages: list[dict] = [{"role": "user", "content": task}]
    store.log(None, "run:start", {"message_id": email["message_id"], "model": cfg["model"]["id"], "effort": cfg["model"]["effort"]})

    for turn in range(1, cfg["loop"]["max_turns"] + 1):
        resp = client.messages.create(messages=messages, **params)
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if getattr(b, "type", None) == "tool_use"]
        for b in resp.content:
            if getattr(b, "type", None) == "text" and b.text.strip() and verbose:
                print(f"  [model] {b.text.strip()[:200]}")
        if not calls:
            break
        results = []
        for c in calls:
            out = tools.call(c.name, dict(c.input))
            if verbose:
                print(f"  [turn {turn}] {c.name}({json.dumps(c.input, ensure_ascii=False)[:110]}) -> {json.dumps(out, ensure_ascii=False)[:140]}")
            results.append({"type": "tool_result", "tool_use_id": c.id, "content": json.dumps(out, ensure_ascii=False),
                            **({"is_error": True} if "error" in out else {})})
        messages.append({"role": "user", "content": results})
        if tools.result is not None and resp.stop_reason != "tool_use":
            break
        if tools.result is not None:
            # submit_result was called; give the model no further turn
            break

    result = tools.result or {"status": "NEEDS_HUMAN", "summary": "Agent stopped without submit_result.",
                              "confidence": 0.0, "project_id": None, "unmatched_requests": [], "doubts": ["run incomplete"]}
    result["turns"] = turn
    store.log(result.get("project_id"), "run:end", result)
    return result
