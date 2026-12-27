#!/usr/bin/env python3
"""Run the PV Lab Order Agent on one email.

    python run.py data/inbox/req-001-baywa.json            # real Claude (needs ANTHROPIC_API_KEY)
    python run.py data/inbox/req-001-baywa.json --mock     # offline replay, no API key
"""
import argparse
import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from pvlab_agent.agent import load_config, run  # noqa: E402


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("email", help="path to an email JSON file (see data/inbox)")
    ap.add_argument("--mock", action="store_true", help="use the offline mock model instead of Claude")
    ap.add_argument("--out", default=None, help="output folder (default: out/)")
    args = ap.parse_args()

    email = json.loads(Path(args.email).read_text(encoding="utf-8"))
    cfg = load_config()
    if args.mock:
        from pvlab_agent.mock import MockClient
        client = MockClient(email)
        print(f"Running with MOCK model (offline replay) on {args.email}")
    else:
        if not os.environ.get("ANTHROPIC_API_KEY"):
            sys.exit("ANTHROPIC_API_KEY is not set. Set it, or use --mock for an offline run.")
        import anthropic
        # layer 2 of the limits: the SDK retries 429 / 5xx with exponential backoff
        client = anthropic.Anthropic(max_retries=cfg["limits"]["sdk_max_retries"], timeout=120)
        print(f"Running with {cfg['model']['id']} (effort={cfg['model']['effort']}) on {args.email}")

    result = run(email, client, cfg, Path(args.out) if args.out else None)
    print("\nRESULT")
    print(json.dumps(result, ensure_ascii=False, indent=2))
    u = result["usage"]
    print(f"\nUSAGE  {u['model_calls']} model calls, {u['input_tokens']} in / {u['output_tokens']} out tokens, {u['usd']:.4f} USD")


if __name__ == "__main__":
    main()
