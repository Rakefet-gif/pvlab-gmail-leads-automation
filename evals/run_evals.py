#!/usr/bin/env python3
"""Run the agent evals and record the result (lesson 9, part 4).

    python evals/run_evals.py --runs 3            # real Claude (needs ANTHROPIC_API_KEY)
    python evals/run_evals.py --runs 3 --judge    # + wording check by a second model (evals/rubric.md)
    python evals/run_evals.py --mock              # offline: only the cases marked mock: true

Prints the 3 numbers (pass rate vs baseline, tokens per run, cost), appends a row to
evals/history.csv (unless --no-history), and exits 1 when the gate fails:
  - pass rate below evals.min_pass_rate, or more than evals.max_drop below the baseline
  - tokens per run more than evals.max_token_jump above the baseline
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO / "order-agent" / "agent"))
sys.path.insert(0, str(REPO / "evals"))

from grader import grade, judge  # noqa: E402
from pvlab_agent.agent import load_config, run  # noqa: E402

HISTORY = REPO / "evals" / "history.csv"
FIELDS = ["date", "git_sha", "mode", "model", "effort", "cases", "runs_per_case", "runs", "passed", "pass_rate",
          "input_tokens", "output_tokens", "tokens_per_run", "usd", "note"]
GATE = {"min_pass_rate": 0.90, "max_drop": 0.10, "max_token_jump": 0.30}


def load_cases(only: list[str] | None, mock: bool) -> list[dict]:
    cases = yaml.safe_load((REPO / "evals" / "cases.yaml").read_text(encoding="utf-8"))["cases"]
    if only:
        cases = [c for c in cases if c["id"] in only]
    if mock:
        cases = [c for c in cases if c.get("mock")]
    return cases


def email_for(case: dict, run_no: int) -> dict:
    if "email_file" in case:
        e = json.loads((REPO / case["email_file"]).read_text(encoding="utf-8"))
    else:
        e = {"received_at": "2026-12-02T09:00:00+01:00", "attachments": [], **case["email"]}
    e["message_id"] = f"<eval-{case['id']}-{run_no}@evals.local>"
    return e


def baseline(mode: str) -> dict | None:
    if not HISTORY.exists():
        return None
    rows = [r for r in csv.DictReader(HISTORY.open(encoding="utf-8")) if r["mode"] == mode]
    return rows[-1] if rows else None


def git_sha() -> str:
    try:
        return subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=REPO, capture_output=True, text=True).stdout.strip()
    except OSError:
        return ""


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--runs", type=int, default=3, help="runs per case (the model is not deterministic)")
    ap.add_argument("--mock", action="store_true", help="offline mock model, only cases with mock: true")
    ap.add_argument("--judge", action="store_true", help="also check the draft wording with a second model")
    ap.add_argument("--judge-model", default="claude-haiku-5-5")
    ap.add_argument("--cases", nargs="*", help="only these case ids")
    ap.add_argument("--no-history", action="store_true", help="do not append to evals/history.csv (CI)")
    ap.add_argument("--note", default="")
    args = ap.parse_args()

    cfg = load_config()
    mode = "mock" if args.mock else "real"
    cases = load_cases(args.cases, args.mock)
    if not args.mock and not os.environ.get("ANTHROPIC_API_KEY"):
        print("ANTHROPIC_API_KEY is not set. Use --mock for the offline cases.")
        return 2
    client = None
    if not args.mock:
        import anthropic
        client = anthropic.Anthropic(max_retries=cfg["limits"]["sdk_max_retries"], timeout=120)
    rubric = (REPO / "evals" / "rubric.md").read_text(encoding="utf-8")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    root = REPO / "evals" / "runs" / stamp
    passed = total = tin = tout = 0
    usd = 0.0
    lines = []
    for case in cases:
        case_pass = 0
        for i in range(1, args.runs + 1):
            email = email_for(case, i)
            out = root / case["id"] / str(i)
            if args.mock:
                from pvlab_agent.mock import MockClient
                model = MockClient(email)
            else:
                model = client
            try:
                result = run(email, model, cfg, out, verbose=False)
            except Exception as e:  # a crash is a failed run, not a crashed eval
                result = {"status": "CRASH", "summary": repr(e), "doubts": [], "turns": 0,
                          "usage": {"input_tokens": 0, "output_tokens": 0, "usd": 0.0}}
            checks = grade(case, out, result, cfg["loop"]["max_turns"])
            if args.judge and not args.mock:
                from grader import facts
                ok, why = judge(client, args.judge_model, rubric, email, facts(out, result)["draft"])
                checks.append(("wording (judge)", ok, why))
            fails = [f"{n}: {d}" for n, ok, d in checks if not ok]
            (out / "grade.json").write_text(json.dumps({"result": result, "checks": checks}, ensure_ascii=False, indent=2),
                                            encoding="utf-8") if out.exists() else None
            u = result.get("usage", {})
            tin += u.get("input_tokens", 0)
            tout += u.get("output_tokens", 0)
            usd += u.get("usd", 0.0)
            total += 1
            if not fails:
                passed += 1
                case_pass += 1
            else:
                lines.append(f"  FAIL {case['id']} run {i}: " + "; ".join(fails))
        print(f"{case['id']:32s} {case_pass}/{args.runs}")

    rate = passed / total if total else 0.0
    per_run = (tin + tout) // total if total else 0
    base = baseline(mode)
    print("\n".join(lines))
    who = "offline mock model" if args.mock else f"{cfg['model']['id']}, effort {cfg['model']['effort']}"
    summary = [f"## Evals ({who})", "",
               "| | this run | baseline |", "|---|---|---|",
               f"| Eval pass rate | {rate:.0%} ({passed}/{total}) | {float(base['pass_rate']):.0%} |" if base else
               f"| Eval pass rate | {rate:.0%} ({passed}/{total}) | none |",
               f"| Tokens per eval run | {per_run:,} | {int(base['tokens_per_run']):,} |" if base else
               f"| Tokens per eval run | {per_run:,} | none |",
               f"| Cost of this eval | {usd:.4f} USD{' (estimate)' if args.mock else ''} | |"]
    print("\n" + "\n".join(summary))

    gate_fail = []
    if rate < GATE["min_pass_rate"]:
        gate_fail.append(f"pass rate {rate:.0%} < {GATE['min_pass_rate']:.0%}")
    if base:
        if rate < float(base["pass_rate"]) - GATE["max_drop"]:
            gate_fail.append(f"pass rate dropped from {float(base['pass_rate']):.0%} -> inspect evals/runs/{stamp} or revert")
        if int(base["tokens_per_run"]) and per_run > int(base["tokens_per_run"]) * (1 + GATE["max_token_jump"]):
            gate_fail.append(f"tokens per run jumped {int(base['tokens_per_run'])} -> {per_run}: check effort / prompt length")
    summary += ["", "**Gate:** " + ("PASS" if not gate_fail else "FAIL - " + "; ".join(gate_fail))]
    print(summary[-1])
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as fh:
            fh.write("\n".join(summary) + "\n")

    if not args.no_history:
        new = not HISTORY.exists()
        with HISTORY.open("a", newline="", encoding="utf-8") as fh:
            w = csv.DictWriter(fh, fieldnames=FIELDS)
            if new:
                w.writeheader()
            w.writerow({"date": datetime.now(timezone.utc).date().isoformat(), "git_sha": git_sha(), "mode": mode,
                        "model": cfg["model"]["id"] if not args.mock else "mock", "effort": cfg["model"]["effort"],
                        "cases": len(cases), "runs_per_case": args.runs, "runs": total, "passed": passed,
                        "pass_rate": f"{rate:.3f}", "input_tokens": tin, "output_tokens": tout,
                        "tokens_per_run": per_run, "usd": f"{usd:.4f}", "note": args.note})
    return 1 if gate_fail else 0


if __name__ == "__main__":
    sys.exit(main())
