"""Issue #8 - unit tests for the tools and the price calculation (spec §7 D4-D7)."""
import pytest

from conftest import AGENT
from pvlab_agent.docs import compute_lines
from pvlab_agent.store import Store
from pvlab_agent.tools import TOOL_SCHEMAS, Tools


@pytest.fixture
def tools(cfg, tmp_path):
    return Tools(Store(AGENT / "data", tmp_path), cfg["company"], cfg["thresholds"])


@pytest.fixture
def project(tools):
    return tools.call("create_project", {"customer_id": "CUST-0001", "source_message_id": "<x>", "title": "t"})["project_id"]


def test_compute_lines_totals_and_vat(tools):
    index = {p["code"]: p for p in tools.store.price_list()}
    calc = compute_lines([{"code": "EL-IMG", "quantity": 200}, {"code": "STC-FL", "quantity": 200},
                          {"code": "PAL-RET", "quantity": 1}], index, 0.19)
    assert (calc["net"], calc["vat"], calc["gross"]) == (4420.0, 839.8, 5259.8)


def test_d4_offer_only_from_price_list(tools, project):
    bad = tools.call("generate_offer_document", {"project_id": project, "language": "en",
                                                 "items": [{"code": "DRONE-99", "quantity": 1}]})
    assert "error" in bad and "price list" in bad["error"]
    zero = tools.call("generate_offer_document", {"project_id": project, "language": "en",
                                                  "items": [{"code": "EL-IMG", "quantity": 0}]})
    assert "error" in zero


def test_d5_unknown_service_no_forced_match(tools):
    assert tools.call("search_price_list", {"query": "drone inspection"})["candidates"] == []


@pytest.mark.parametrize("query,code", [("EL imaging", "EL-IMG"), ("STC power measurement", "STC-FL"),
                                        ("PID test 96 h", "PID-96"), ("Infrarot-Thermografie", "IR-THERM"),
                                        ("please send the pallet back", "PAL-RET")])
def test_price_list_search_finds_the_right_item(tools, query, code):
    assert tools.call("search_price_list", {"query": query})["candidates"][0]["code"] == code


def test_short_keywords_match_whole_words_only(tools):
    codes = [c["code"] for c in tools.call("search_price_list", {"query": "delivery by truck"})["candidates"]]
    assert "IR-THERM" not in codes, "'ir' must not match inside another word"


def test_d6_customers(tools):
    dup = tools.call("create_customer", {"name": "BayWa r.e. Solar Projects GmbH", "email_domain": "baywa-re.com",
                                         "language": "en"})
    assert "error" in dup
    new = tools.call("create_customer", {"name": "Neue Solar GmbH", "email_domain": "neue-solar.de", "language": "de"})
    assert new["status"] == "pending_verification"


def test_d7_idempotent_project(tools, project):
    again = tools.call("create_project", {"customer_id": "CUST-0001", "source_message_id": "<x>", "title": "t"})
    assert again.get("created") is False and again["project_id"] == project


def test_no_send_tool_and_every_tool_is_logged(tools):
    names = {t["name"] for t in TOOL_SCHEMAS}
    assert not any("send" in n for n in names)
    tools.call("search_price_list", {"query": "EL"})
    assert tools.store.all("events")[-1]["kind"] == "tool:search_price_list"
