"""Shared fixtures. The model is always mocked here: pytest never needs an API key (spec §7 D1)."""
import json
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parent.parent
AGENT = REPO / "order-agent" / "agent"
sys.path.insert(0, str(AGENT))
sys.path.insert(0, str(REPO))
sys.path.insert(0, str(REPO / "evals"))


def load_json(p):
    return json.loads(Path(p).read_text(encoding="utf-8"))


@pytest.fixture
def cfg():
    from pvlab_agent.agent import load_config
    return load_config()


@pytest.fixture
def baywa():
    return load_json(AGENT / "data/inbox/req-001-baywa.json")


@pytest.fixture
def oranienburg():
    return load_json(AGENT / "data/inbox/req-002-new-customer.json")
