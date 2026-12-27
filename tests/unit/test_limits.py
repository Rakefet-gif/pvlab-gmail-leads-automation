"""Issue #4, spec §6: the three layers of limits, tested without the agent loop."""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from pvlab_agent.limits import Limits, clip_email, sender_address

T0 = datetime(2026, 12, 2, 9, 0, tzinfo=timezone.utc)


def make(cfg, tmp_path):
    return Limits(cfg["limits"], cfg["pricing"], tmp_path)


def test_sender_address_is_parsed_and_lowercased():
    assert sender_address("Thomas Lindner <T.Lindner@BayWa-re.com>") == "t.lindner@baywa-re.com"
    assert sender_address("a@b.de") == "a@b.de"


def test_sixth_run_in_an_hour_is_refused_and_next_hour_is_free(cfg, tmp_path):
    lim = make(cfg, tmp_path)
    n = cfg["limits"]["per_sender_per_hour"]
    for i in range(n):
        assert lim.check_sender("x@y.de", T0 + timedelta(minutes=i))[0]
    ok, why = lim.check_sender("x@y.de", T0 + timedelta(minutes=10))
    assert not ok and "last hour" in why
    assert lim.check_sender("other@y.de", T0 + timedelta(minutes=10))[0], "other senders are not affected"
    assert lim.check_sender("x@y.de", T0 + timedelta(minutes=61))[0], "window slides after one hour"


def test_runs_per_day_cap(cfg, tmp_path):
    cfg["limits"]["max_runs_per_day"] = 3
    lim = make(cfg, tmp_path)
    assert all(lim.check_sender(f"s{i}@y.de", T0)[0] for i in range(3))
    assert not lim.check_sender("s9@y.de", T0)[0]


def test_cost_uses_the_price_per_million_tokens(cfg, tmp_path):
    lim = make(cfg, tmp_path)
    # 1M input at 2 USD + 100k output at 10 USD/M = 3 USD
    assert abs(lim.cost(1_000_000, 100_000) - 3.0) < 1e-9


def test_record_adds_up_and_cap_blocks(cfg, tmp_path):
    cfg["limits"]["daily_usd_cap"] = 1.0
    lim = make(cfg, tmp_path)
    assert lim.can_spend(T0)
    lim.record(SimpleNamespace(input_tokens=250_000, output_tokens=50_000), T0)   # 0.5 + 0.5 = 1.0 USD
    assert abs(lim.spent_today(T0) - 1.0) < 1e-9
    assert not lim.can_spend(T0)
    assert lim.can_spend(T0 + timedelta(days=1)), "a new day starts at zero"


def test_cache_tokens_are_counted_as_input(cfg, tmp_path):
    lim = make(cfg, tmp_path)
    u = lim.record(SimpleNamespace(input_tokens=10, output_tokens=0, cache_read_input_tokens=90,
                                   cache_creation_input_tokens=0), T0)
    assert u["input_tokens"] == 100


def test_clip_email(cfg):
    big = {"message_id": "m", "body": "a" * 30_000,
           "attachments": [{"filename": f"f{i}.pdf", "text": "b" * 25_000} for i in range(7)]}
    e, notes = clip_email(big, cfg["limits"])
    assert len(e["body"]) == cfg["limits"]["max_body_chars"]
    assert len(e["attachments"]) == cfg["limits"]["max_attachments"]
    assert all(len(a["text"]) == cfg["limits"]["max_attachment_chars"] for a in e["attachments"])
    assert any("not read" in n for n in notes)
    assert len(big["body"]) == 30_000, "the original email is not changed"
