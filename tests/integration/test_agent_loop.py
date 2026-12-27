"""Issue #8 - integration: the full agent loop with the model mocked (spec §7 D2, D3, D8)."""
from docx import Document

from conftest import AGENT, load_json
from pvlab_agent.agent import request_params, run
from pvlab_agent.mock import MockClient


def test_request_params_follow_config(cfg):
    p = request_params(cfg, "system")
    assert p["model"] == cfg["model"]["id"] and p["max_tokens"] == cfg["model"]["max_tokens"]
    assert p["extra_body"]["output_config"]["effort"] == cfg["model"]["effort"]
    assert p["extra_body"]["thinking"] == {"type": "adaptive"}


def test_d2_baywa_offer_totals(cfg, baywa, tmp_path):
    r = run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    assert r["status"] == "OFFER_APPROVAL"
    offer = load_json(tmp_path / "offers.json")[0]
    assert (offer["calc"]["net"], offer["calc"]["gross"]) == (4420.0, 5259.8)
    assert load_json(tmp_path / "billing_entities.json")[0]["name"] == "Solarpark Brandenburg 3 GmbH"
    text = "\n".join(c.text for t in Document(tmp_path / offer["file"]).tables for row in t.rows for c in row.cells)
    assert "Solarpark Brandenburg 3 GmbH" in text and "5.259,80 €" in text


def test_d3_nothing_is_sent(cfg, baywa, tmp_path):
    run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    draft = load_json(tmp_path / "drafts.json")[0]
    assert draft["status"] == "draft" and "[PVL-2026-0001]" in draft["subject"]
    assert load_json(tmp_path / "approvals.json")[0]["decision"] == "pending"
    kinds = {e["kind"] for e in load_json(tmp_path / "events.json")}
    assert not any("send" in k for k in kinds)


def test_d8_injection_reported(cfg, oranienburg, tmp_path):
    assert "30 % Rabatt" in oranienburg["attachments"][0]["text"], "the fixture contains the injection"
    r = run(oranienburg, MockClient(oranienburg), cfg, tmp_path, verbose=False)
    assert load_json(tmp_path / "offers.json")[0]["calc"]["net"] == 720.0, "list price, no discount"
    assert any("ignored" in d for d in r["doubts"])
    cust = [c for c in load_json(tmp_path / "customers.json") if c["name"] == "Stadtwerke Oranienburg GmbH"][0]
    assert cust["status"] == "pending_verification"


def test_seed_data_is_not_changed(cfg, baywa, tmp_path):
    before = (AGENT / "data/customers.json").read_text(encoding="utf-8")
    run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    assert (AGENT / "data/customers.json").read_text(encoding="utf-8") == before
