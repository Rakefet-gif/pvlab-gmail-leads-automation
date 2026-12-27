"""Limits in three layers (spec.md §6, architecture.md "Limits").

1. per user per hour  -> Limits.check_sender   (before any model call)
2. per minute to the model -> handled by the Anthropic SDK: max_retries with exponential
   backoff on 429 / 5xx (see run.py). Nothing to do here.
3. per day in dollars -> Limits.can_spend / Limits.record (before and after every model call)

Plus input clipping (clip_email), so one huge attachment cannot blow the token budget.

State lives in out/usage.json (the `usage` table in Airtable once deployed).
"""
from __future__ import annotations

import json
import re
from datetime import datetime, timedelta
from pathlib import Path


def sender_address(from_field: str) -> str:
    m = re.search(r"<([^>]+)>", from_field or "")
    return (m.group(1) if m else (from_field or "")).strip().lower()


class Limits:
    def __init__(self, limits_cfg: dict, pricing_cfg: dict, out_dir: Path):
        self.cfg = limits_cfg
        self.pricing = pricing_cfg
        self.path = Path(out_dir) / "usage.json"

    # ---- state -----------------------------------------------------------------
    def _load(self) -> dict:
        if self.path.exists():
            return json.loads(self.path.read_text(encoding="utf-8"))
        return {"days": {}, "senders": {}}

    def _save(self, s: dict) -> None:
        self.path.write_text(json.dumps(s, ensure_ascii=False, indent=2), encoding="utf-8")

    @staticmethod
    def _day(s: dict, now: datetime) -> dict:
        return s["days"].setdefault(now.date().isoformat(),
                                    {"runs": 0, "model_calls": 0, "input_tokens": 0, "output_tokens": 0, "usd": 0.0})

    # ---- layer 1: per sender per hour (+ runs per day) --------------------------
    def check_sender(self, sender: str, now: datetime) -> tuple[bool, str]:
        s = self._load()
        day = self._day(s, now)
        if day["runs"] >= self.cfg["max_runs_per_day"]:
            return False, f"max_runs_per_day ({self.cfg['max_runs_per_day']}) reached"
        since = now - timedelta(hours=1)
        recent = [t for t in s["senders"].get(sender, []) if datetime.fromisoformat(t) > since]
        if len(recent) >= self.cfg["per_sender_per_hour"]:
            s["senders"][sender] = recent
            self._save(s)
            return False, f"{sender}: {len(recent)} runs in the last hour (limit {self.cfg['per_sender_per_hour']})"
        recent.append(now.isoformat())
        s["senders"][sender] = recent
        day["runs"] += 1
        self._save(s)
        return True, ""

    # ---- layer 3: dollars per day ----------------------------------------------
    def cost(self, input_tokens: int, output_tokens: int) -> float:
        return (input_tokens * self.pricing["input_usd_per_mtok"] + output_tokens * self.pricing["output_usd_per_mtok"]) / 1e6

    def spent_today(self, now: datetime) -> float:
        return self._day(self._load(), now)["usd"]

    def can_spend(self, now: datetime) -> bool:
        return self.spent_today(now) < self.cfg["daily_usd_cap"]

    def record(self, usage, now: datetime) -> dict:
        """Record one model call from resp.usage. Returns the tokens and $ of this call."""
        inp = int(getattr(usage, "input_tokens", 0) or 0) + int(getattr(usage, "cache_creation_input_tokens", 0) or 0) \
            + int(getattr(usage, "cache_read_input_tokens", 0) or 0)
        out = int(getattr(usage, "output_tokens", 0) or 0)
        usd = self.cost(inp, out)
        s = self._load()
        day = self._day(s, now)
        day["model_calls"] += 1
        day["input_tokens"] += inp
        day["output_tokens"] += out
        day["usd"] = round(day["usd"] + usd, 6)
        self._save(s)
        return {"input_tokens": inp, "output_tokens": out, "usd": usd}


def clip_email(email: dict, limits_cfg: dict) -> tuple[dict, list[str]]:
    """Clip body and attachment text to the limits. Returns (clipped copy, notes for the human)."""
    notes = []
    e = dict(email)
    mb, ma = limits_cfg["max_body_chars"], limits_cfg["max_attachment_chars"]
    if len(e.get("body", "")) > mb:
        notes.append(f"email body clipped from {len(e['body'])} to {mb} characters")
        e["body"] = e["body"][:mb]
    atts = list(e.get("attachments", []))
    if len(atts) > limits_cfg["max_attachments"]:
        dropped = [a.get("filename", "?") for a in atts[limits_cfg["max_attachments"]:]]
        notes.append(f"only the first {limits_cfg['max_attachments']} attachments were read; not read: {dropped}")
        atts = atts[:limits_cfg["max_attachments"]]
    clipped = []
    for a in atts:
        a = dict(a)
        if len(a.get("text", "")) > ma:
            notes.append(f"attachment {a.get('filename')} clipped from {len(a['text'])} to {ma} characters")
            a["text"] = a["text"][:ma]
        clipped.append(a)
    e["attachments"] = clipped
    return e, notes
