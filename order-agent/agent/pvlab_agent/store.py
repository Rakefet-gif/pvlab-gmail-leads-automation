"""Tiny JSON/CSV data store.

Stand-in for Airtable (see Architecture.md): every method maps 1:1 to an Airtable
table operation, so swapping this class for an Airtable client changes nothing in
the tools or the agent.
"""
from __future__ import annotations

import csv
import json
import shutil
from datetime import datetime, timezone
from pathlib import Path


class Store:
    def __init__(self, data_dir: Path, out_dir: Path):
        self.data_dir = Path(data_dir)
        self.out_dir = Path(out_dir)
        self.out_dir.mkdir(parents=True, exist_ok=True)

    # ---- generic json tables -------------------------------------------------
    def _path(self, table: str) -> Path:
        # runtime tables live in out/ so the seed data in data/ is never modified
        runtime = self.out_dir / f"{table}.json"
        if not runtime.exists():
            seed = self.data_dir / f"{table}.json"
            if seed.exists():
                shutil.copy(seed, runtime)
            else:
                runtime.write_text("[]", encoding="utf-8")
        return runtime

    def all(self, table: str) -> list[dict]:
        return json.loads(self._path(table).read_text(encoding="utf-8"))

    def save(self, table: str, rows: list[dict]) -> None:
        self._path(table).write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")

    def insert(self, table: str, row: dict) -> dict:
        rows = self.all(table)
        rows.append(row)
        self.save(table, rows)
        return row

    def update(self, table: str, row_id: str, fields: dict) -> dict:
        rows = self.all(table)
        for r in rows:
            if r["id"] == row_id:
                r.update(fields)
                self.save(table, rows)
                return r
        raise KeyError(f"{table}: {row_id} not found")

    def get(self, table: str, row_id: str) -> dict | None:
        return next((r for r in self.all(table) if r["id"] == row_id), None)

    def next_id(self, table: str, prefix: str, width: int = 4) -> str:
        n = len(self.all(table)) + 1
        return f"{prefix}{n:0{width}d}"

    # ---- price list (csv, read only for the agent) -----------------------------
    def price_list(self) -> list[dict]:
        with open(self.data_dir / "price_list.csv", encoding="utf-8") as f:
            rows = list(csv.DictReader(f))
        for r in rows:
            r["unit_price_eur"] = float(r["unit_price_eur"])
            r["required_params"] = [p for p in r["required_params"].split(";") if p]
            r["keywords"] = [k for k in r["keywords"].split(";") if k]
        return rows

    # ---- event log -------------------------------------------------------------
    def log(self, project_id: str | None, kind: str, detail: dict) -> None:
        self.insert("events", {
            "id": self.next_id("events", "EV-", 5),
            "at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "project_id": project_id,
            "kind": kind,
            "detail": detail,
        })
