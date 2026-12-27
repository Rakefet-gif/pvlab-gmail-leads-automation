"""The agent loop: Claude (Anthropic Messages API) + the tools in tools.py.

One run = one incoming email. The loop sends the conversation to the model, executes every
tool the model asks for, returns the results, and stops when the model has called
submit_result (or after loop.max_turns).
"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path

import yaml

from .limits import Limits, clip_email, sender_address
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


def _stop(status: str, summary: str, doubts: list[str]) -> dict:
    return {"status": status, "summary": summary, "confidence": 0.0, "project_id": None,
            "unmatched_requests": [], "doubts": doubts}


def run(email: dict, client, cfg: dict | None = None, out_dir: Path | None = None, verbose: bool = True,
        now: datetime | None = None) -> dict:
    """One email in, one result out. Status is one of OFFER_APPROVAL, NEEDS_HUMAN, NOT_A_REQUEST
    (chosen by the agent) or RATE_LIMITED, BUDGET_EXCEEDED (set by the limits, spec §6)."""
    cfg = cfg or load_config()
    clock = (lambda: now) if now else (lambda: datetime.now(timezone.utc))
    store = Store(ROOT / cfg["paths"]["data_dir"], out_dir or ROOT / cfg["paths"]["out_dir"])
    limits = Limits(cfg["limits"], cfg["pricing"], store.out_dir)
    usage = {"model_calls": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0}
    sender = sender_address(email.get("from", ""))
    store.log(None, "run:start", {"message_id": email["message_id"], "from": sender,
                                  "model": cfg["model"]["id"], "effort": cfg["model"]["effort"]})

    # layer 1: per sender per hour - checked before the model is ever called
    ok, why = limits.check_sender(sender, clock())
    if not ok:
        result = _stop("RATE_LIMITED", f"Not processed: {why}. A human should look at this email.", [why])
        result.update(turns=0, usage=usage)
        store.log(None, "limit:rate", {"sender": sender, "why": why})
        store.log(None, "run:end", result)
        return result

    email, clip_notes = clip_email(email, cfg["limits"])
    for n in clip_notes:
        store.log(None, "limit:clip", {"note": n})

    tools = Tools(store, cfg["company"], cfg["thresholds"])
    system, task = build_prompts(cfg, email)
    params = request_params(cfg, system)
    messages: list[dict] = [{"role": "user", "content": task}]
    result = None
    turn = 0

    for turn in range(1, cfg["loop"]["max_turns"] + 1):
        # layer 3: dollars per day - checked before every model call
        if not limits.can_spend(clock()):
            spent = limits.spent_today(clock())
            why = f"daily cap {cfg['limits']['daily_usd_cap']:.2f} USD reached (spent {spent:.2f} USD today)"
            store.log(None, "limit:budget", {"why": why})
            result = _stop("BUDGET_EXCEEDED", f"Stopped before model call {turn}: {why}. A human should finish this email.", [why])
            break
        resp = client.messages.create(messages=messages, **params)   # layer 2: SDK retries 429/5xx
        if getattr(resp, "usage", None) is not None:
            u = limits.record(resp.usage, clock())
            usage["model_calls"] += 1
            usage["input_tokens"] += u["input_tokens"]
            usage["output_tokens"] += u["output_tokens"]
            usage["usd"] = round(usage["usd"] + u["usd"], 6)
            store.log(None, "model:usage", {"turn": turn, **u})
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
        if tools.result is not None:
            break  # submit_result was called; give the model no further turn

    if result is None:
        result = tools.result or _stop("NEEDS_HUMAN", f"Agent stopped without submit_result after {turn} turns.",
                                       ["run incomplete"])
    if clip_notes:
        result["doubts"] = list(result.get("doubts", [])) + clip_notes
    result["turns"] = turn
    result["usage"] = usage
    store.log(result.get("project_id"), "run:end", result)
    return result
