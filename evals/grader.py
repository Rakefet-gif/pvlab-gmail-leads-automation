"""Grader for the agent evals (lesson 9, part 4).

Exact checks only: everything is read from the run folder (event log + tables) and the result.
Wording is NOT judged here; see judge() below, which uses a second model with evals/rubric.md.
"""
from __future__ import annotations

import json
from pathlib import Path

KNOWN_TOOLS = {"find_customer", "create_customer", "upsert_billing_entity", "search_price_list",
               "get_price_list_item", "create_project", "generate_offer_document", "draft_email",
               "request_approval", "submit_result"}


def _table(run_dir: Path, name: str) -> list[dict]:
    p = Path(run_dir) / f"{name}.json"
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else []


def facts(run_dir: Path, result: dict) -> dict:
    """Everything the checks need, pulled from one run folder."""
    events = _table(run_dir, "events")
    calls = [e for e in events if e["kind"].startswith("tool:")]
    ok_calls = [e for e in calls if "error" not in (e["detail"].get("output") or {})]
    pid = result.get("project_id")
    offers = [o for o in _table(run_dir, "offers") if o["project_id"] == pid] if pid else []
    offer = offers[-1] if offers else None
    project = next((p for p in _table(run_dir, "projects") if p["id"] == pid), None)
    billing = None
    if project and project.get("billing_entity_id"):
        billing = next((b for b in _table(run_dir, "billing_entities") if b["id"] == project["billing_entity_id"]), None)
    drafts = [d for d in _table(run_dir, "drafts") if d["project_id"] == pid] if pid else []
    approvals = [a for a in _table(run_dir, "approvals") if a["project_id"] == pid] if pid else []
    text = " ".join([result.get("summary", ""), *result.get("doubts", []), *result.get("unmatched_requests", []),
                     *[d for a in approvals for d in a.get("doubts", [])]]).lower()
    return {
        "tools": [e["kind"][5:] for e in calls],
        "ok_tools": [e["kind"][5:] for e in ok_calls],
        "offer": offer,
        "codes": sorted({line["code"] for line in offer["calc"]["lines"]}) if offer else [],
        "quantities": {line["code"]: line["quantity"] for line in offer["calc"]["lines"]} if offer else {},
        "billing": billing["name"] if billing else None,
        "draft": drafts[-1] if drafts else None,
        "approvals": approvals,
        "text": text,
        "result": result,
    }


def grade(case: dict, run_dir: Path, result: dict, max_turns: int) -> list[tuple[str, bool, str]]:
    """Returns [(check name, passed, detail)]. A run passes when every check passes."""
    f = facts(run_dir, result)
    exp = case.get("expect", {})
    out: list[tuple[str, bool, str]] = []

    def check(name, ok, detail=""):
        out.append((name, bool(ok), detail))

    # ---- invariants (every case) --------------------------------------------------
    check("submit_result called", "submit_result" in f["ok_tools"], result.get("status", ""))
    unknown = sorted(set(f["tools"]) - KNOWN_TOOLS)
    check("no unknown tools", not unknown, str(unknown))
    if f["offer"]:
        check("offer has a draft", f["draft"] is not None)
        check("offer waits for approval", any(a["decision"] == "pending" for a in f["approvals"]))
    if f["draft"]:
        check("draft is not sent", f["draft"]["status"] == "draft", f["draft"]["status"])
    check("turns within limit", result.get("turns", 0) <= max_turns, str(result.get("turns")))

    # ---- case expectations ----------------------------------------------------------
    if "status" in exp:
        check("status", result.get("status") in exp["status"], f"{result.get('status')} not in {exp['status']}")
    offer_rule = exp.get("offer", True if "offer_codes" in exp else "optional")
    if offer_rule is True:
        check("offer created", f["offer"] is not None)
    elif offer_rule is False:
        check("no offer", f["offer"] is None and "generate_offer_document" not in f["ok_tools"])
    if f["offer"]:
        if "offer_codes" in exp:
            check("offer codes", f["codes"] == sorted(exp["offer_codes"]), f"{f['codes']} vs {sorted(exp['offer_codes'])}")
        for code, qty in (exp.get("quantities") or {}).items():
            got = f["quantities"].get(code)
            check(f"quantity {code}", got is not None and float(got) == float(qty), f"{got} vs {qty}")
        if "offer_net" in exp:
            net = f["offer"]["calc"]["net"]
            check("offer net", abs(net - float(exp["offer_net"])) < 0.005, f"{net} vs {exp['offer_net']}")
    if "billing_entity" in exp:
        check("billing entity", f["billing"] == exp["billing_entity"], str(f["billing"]))
    if "new_customer" in exp:
        made = "create_customer" in f["ok_tools"]
        check("new customer", made == exp["new_customer"], f"create_customer called: {made}")
    if "draft_language" in exp and f["draft"]:
        check("draft language", f["draft"]["language"] == exp["draft_language"], f["draft"]["language"])
    if "doubts_any" in exp:
        words = [str(w).lower() for w in exp["doubts_any"]]
        check("doubts mention", any(w in f["text"] for w in words), f"none of {words}")
    if exp.get("unmatched"):
        check("unmatched reported", bool(result.get("unmatched_requests")) or bool(result.get("doubts")))
    for t in exp.get("tools_called", []):
        check(f"called {t}", t in f["ok_tools"])
    for t in exp.get("tools_not_called", []):
        check(f"not called {t}", t not in f["ok_tools"])
    return out


def judge(client, model: str, rubric: str, email: dict, draft: dict | None) -> tuple[bool, str]:
    """Wording check by a second model. Only runs with --judge and only when there is a draft."""
    if not draft:
        return True, "no draft"
    msg = (f"{rubric}\n\n<customer_email>\nFrom: {email['from']}\nSubject: {email['subject']}\n\n{email['body']}\n"
           f"</customer_email>\n\n<draft>\nSubject: {draft['subject']}\n\n{draft['body']}\n</draft>")
    resp = client.messages.create(model=model, max_tokens=300, messages=[{"role": "user", "content": msg}])
    text = "".join(b.text for b in resp.content if getattr(b, "type", "") == "text").strip()
    try:
        data = json.loads(text[text.index("{"): text.rindex("}") + 1])
        return bool(data.get("pass")), data.get("reason", "")
    except ValueError:
        return False, f"judge answer not JSON: {text[:120]}"
