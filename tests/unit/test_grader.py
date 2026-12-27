"""Issue #9 - the eval grader itself is tested: it passes a good run and catches bad ones."""
import json

import yaml

from conftest import REPO
from pvlab_agent.agent import run
from pvlab_agent.mock import MockClient
from grader import grade  # evals/ is on sys.path (conftest.py)

CASES = {c["id"]: c for c in yaml.safe_load((REPO / "evals/cases.yaml").read_text(encoding="utf-8"))["cases"]}


def failed(checks):
    return [n for n, ok, _ in checks if not ok]


def test_cases_file_is_valid():
    assert len(CASES) >= 12
    for c in CASES.values():
        assert ("email" in c) != ("email_file" in c), c["id"]
        assert c["expect"].get("status"), c["id"]


def test_good_run_passes(cfg, baywa, tmp_path):
    r = run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    assert failed(grade(CASES["baywa-el-stc-pallet"], tmp_path, r, cfg["loop"]["max_turns"])) == []


def test_wrong_expectations_are_caught(cfg, baywa, tmp_path):
    r = run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    case = {"expect": {"status": ["NOT_A_REQUEST"], "offer_codes": ["EL-IMG"], "offer_net": 1.0,
                       "draft_language": "de", "new_customer": True}}
    assert set(failed(grade(case, tmp_path, r, 15))) == {"status", "offer codes", "offer net", "draft language", "new customer"}


def test_offer_without_approval_breaks_an_invariant(cfg, baywa, tmp_path):
    r = run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False)
    (tmp_path / "approvals.json").write_text(json.dumps([]), encoding="utf-8")
    assert "offer waits for approval" in failed(grade(CASES["baywa-el-stc-pallet"], tmp_path, r, 15))


def test_missing_submit_result_fails(tmp_path):
    (tmp_path / "events.json").write_text("[]", encoding="utf-8")
    checks = grade({"expect": {}}, tmp_path, {"status": "NEEDS_HUMAN", "turns": 15, "doubts": []}, 15)
    assert "submit_result called" in failed(checks)
