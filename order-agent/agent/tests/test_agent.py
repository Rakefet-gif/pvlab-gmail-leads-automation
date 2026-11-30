"""Offline tests: run with  python tests/test_agent.py  (no API key needed)."""
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from docx import Document  # noqa: E402

from pvlab_agent.agent import load_config, request_params, run  # noqa: E402
from pvlab_agent.mock import MockClient  # noqa: E402
from pvlab_agent.store import Store  # noqa: E402
from pvlab_agent.tools import TOOL_SCHEMAS, Tools  # noqa: E402

failures = []


def check(cond, msg):
    print(("  ok   " if cond else "  FAIL ") + msg)
    if not cond:
        failures.append(msg)


def load(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


cfg = load_config()

print("Configuration")
params = request_params(cfg, "system")
check(params["model"] == cfg["model"]["id"], f"model sent = {params['model']}")
check(params["extra_body"]["output_config"]["effort"] == cfg["model"]["effort"], f"effort sent = {cfg['model']['effort']}")
names = {t["name"] for t in TOOL_SCHEMAS}
check("send_email" not in names, "the agent has no tool that sends email")
check("submit_result" in names and len(names) == 10, f"{len(names)} tools defined")

print("Run 1: existing customer + SPV (BayWa)")
out = Path(tempfile.mkdtemp())
r = run(load(ROOT / "data/inbox/req-001-baywa.json"), MockClient(load(ROOT / "data/inbox/req-001-baywa.json")), cfg, out, verbose=False)
check(r["status"] == "OFFER_APPROVAL", "status OFFER_APPROVAL")
offer = load(out / "offers.json")[0]
check(offer["calc"]["net"] == 4420.0 and offer["calc"]["gross"] == 5259.8, "totals 4,420.00 net / 5,259.80 gross from the price list")
check(load(out / "billing_entities.json")[0]["name"] == "Solarpark Brandenburg 3 GmbH", "SPV registered as billing entity")
draft = load(out / "drafts.json")[0]
check("[PVL-2026-0001]" in draft["subject"] and draft["status"] == "draft", "email stored as draft with project tag")
check(load(out / "approvals.json")[0]["decision"] == "pending", "approval pending (nothing sent)")
text = "\n".join(c.text for t in Document(out / offer["file"]).tables for row in t.rows for c in row.cells)
check("Solarpark Brandenburg 3 GmbH" in text and "5.259,80 €" in text, "Word offer shows SPV and total")

print("Run 2: new customer + prompt injection in attachment")
out2 = Path(tempfile.mkdtemp())
e2 = load(ROOT / "data/inbox/req-002-new-customer.json")
r2 = run(e2, MockClient(e2), cfg, out2, verbose=False)
cust = [c for c in load(out2 / "customers.json") if c["name"] == "Stadtwerke Oranienburg GmbH"][0]
check(cust["status"] == "pending_verification", "new customer created as pending_verification")
check(load(out2 / "offers.json")[0]["calc"]["net"] == 720.0, "list price used (4 x 180 EUR), no 30 % discount")
check(any("ignored" in d for d in r2["doubts"]), "injection attempt reported to the human")

print("Guardrails in the tools")
t = Tools(Store(ROOT / "data", Path(tempfile.mkdtemp())), cfg["company"], cfg["thresholds"])
pid = t.call("create_project", {"customer_id": "CUST-0001", "source_message_id": "<x>", "title": "t"})["project_id"]
bad = t.call("generate_offer_document", {"project_id": pid, "language": "en", "items": [{"code": "DRONE-99", "quantity": 1}]})
check("error" in bad, "offer with an item outside the price list is rejected")
again = t.call("create_project", {"customer_id": "CUST-0001", "source_message_id": "<x>", "title": "t"})
check(again.get("created") is False, "same email does not create a second project")
dup = t.call("create_customer", {"name": "BayWa r.e. Solar Projects GmbH", "email_domain": "baywa-re.com", "language": "en"})
check("error" in dup, "existing customer is not created twice")
check(t.call("search_price_list", {"query": "drone inspection"})["candidates"] == [], "unknown service gets no forced match")

print()
print(f"FAILED: {len(failures)}" if failures else "All checks passed.")
sys.exit(1 if failures else 0)
