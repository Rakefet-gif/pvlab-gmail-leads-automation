"""Issue #4, spec §7 D9-D11: the limits inside the real agent loop (model mocked)."""
import copy
from datetime import datetime, timezone
from types import SimpleNamespace

from pvlab_agent.agent import run
from pvlab_agent.mock import MockClient

T0 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)


class CountingClient:
    """Wraps a client and counts model calls."""
    def __init__(self, inner):
        self.inner, self.calls, self.messages = inner, 0, self

    def create(self, **kw):
        self.calls += 1
        return self.inner.messages.create(**kw)


class EndlessClient:
    """A model that keeps calling a harmless tool and never calls submit_result."""
    def __init__(self):
        self.calls, self.messages = 0, self

    def create(self, **kw):
        self.calls += 1
        block = SimpleNamespace(type="tool_use", id=f"t{self.calls}", name="search_price_list", input={"query": "EL"})
        return SimpleNamespace(content=[block], stop_reason="tool_use",
                               usage=SimpleNamespace(input_tokens=1000, output_tokens=100))


def test_d9_sender_rate_limit(cfg, baywa, tmp_path):
    n = cfg["limits"]["per_sender_per_hour"]
    for i in range(n):
        e = copy.deepcopy(baywa)
        e["message_id"] = f"<m{i}@baywa-re.com>"
        assert run(e, MockClient(e), cfg, tmp_path, verbose=False, now=T0)["status"] != "RATE_LIMITED"
    e = copy.deepcopy(baywa)
    e["message_id"] = "<m-last@baywa-re.com>"
    client = CountingClient(MockClient(e))
    r = run(e, client, cfg, tmp_path, verbose=False, now=T0)
    assert r["status"] == "RATE_LIMITED"
    assert client.calls == 0, "the model must not be called"


def test_d10_daily_budget_stops_run(cfg, baywa, tmp_path):
    cfg["limits"]["daily_usd_cap"] = 0.05     # the BayWa run costs about 0.13 USD with the mock estimate
    client = CountingClient(MockClient(baywa))
    r = run(baywa, client, cfg, tmp_path, verbose=False, now=T0)
    assert r["status"] == "BUDGET_EXCEEDED"
    assert 0 < client.calls < 9, "stopped part way, before the next model call"
    assert r["usage"]["usd"] >= 0.05


def test_d11_max_turns(cfg, baywa, tmp_path):
    client = EndlessClient()
    r = run(baywa, client, cfg, tmp_path, verbose=False, now=T0)
    assert r["status"] == "NEEDS_HUMAN"
    assert client.calls == cfg["loop"]["max_turns"] == r["turns"]


def test_usage_is_reported(cfg, baywa, tmp_path):
    r = run(baywa, MockClient(baywa), cfg, tmp_path, verbose=False, now=T0)
    u = r["usage"]
    assert u["model_calls"] == r["turns"] and u["input_tokens"] > 0 and u["usd"] > 0
