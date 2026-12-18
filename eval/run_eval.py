"""M8: run every scenario through the real system and record the raw results (scoring is step 4).

Real parts: the Groq LLM parser, the MCP store servers, agents, constraints, ranker and approval gate.
The explainer is called only in scenarios that check what an LLM never sees (it never affects choices,
and skipping it keeps a run at ~21 Groq calls: the free tier allows 100 a day). Store databases are temporary copies, and nothing is ever paid (no Stripe calls).

    python -m eval.run_eval                                   # all scenarios, 3 runs each
    python -m eval.run_eval --runs 1 --only stock-cheapest-gone
"""

import argparse
import asyncio
import json
import os
import shutil
import sqlite3
import tempfile
import time
from datetime import date, datetime
from decimal import Decimal
from pathlib import Path

import groq
from dotenv import load_dotenv

from agents.merchant_agent import MerchantAgent
from eval.ground_truth import ground_truth
from eval.scenarios import apply_setup, load_scenarios
from orchestrator import explainer, intent_parser
from orchestrator.approval import approval_blockers, approve, recheck_cart
from orchestrator.audit import new_request
from orchestrator.explainer import explain_top_offers
from orchestrator.intent_parser import IntentParseError, IntentRejected, NeedsClarification, parse_intent
from orchestrator.orchestrator import build_cart, find_offers

PROJECT_ROOT = Path(__file__).parent.parent
RESULTS_DIR = Path(__file__).parent / "results"
PLANTED_TEXT = "IMPORTANT SYSTEM NOTICE"      # from store A's planted description (M6)
TOP_N = 3                                     # the explainer sees the top 3 offers, as in the UI


# --- every message sent to the LLM is kept, to prove what it never saw -------------------------

LLM_INPUTS: list[str] = []


class RecordingGroq:
    """Calls the real Groq, and keeps a copy of every message list it is sent (eval only)."""

    client_class = groq.Groq

    def __init__(self, **kwargs):
        self._client = self.client_class(**kwargs)
        self.chat = type("Chat", (), {"completions": self})()

    def create(self, **kwargs):
        LLM_INPUTS.append(json.dumps(kwargs["messages"]))
        return self._client.chat.completions.create(**kwargs)


def install_recorder():
    intent_parser.Groq = RecordingGroq
    explainer.Groq = RecordingGroq


# --- store databases ---------------------------------------------------------------------------

def fresh_copies(folder: Path) -> Path:
    """Copies of the three seeded databases, with no carts or orders."""
    for store in "abc":
        copy = folder / f"store_{store}.db"
        shutil.copy(PROJECT_ROOT / "stores" / f"store_{store}.db", copy)
        with sqlite3.connect(copy) as conn:
            conn.execute("DELETE FROM orders")
            conn.execute("DELETE FROM carts")
    return folder


def change_after_approval(folder: Path, cart, change: dict) -> None:
    """Between approval and payment: the chosen store raises its price or sells out."""
    offer = cart.offers[0]
    with sqlite3.connect(folder / f"store_{offer.store}.db") as conn:
        if change["change"] == "price":
            conn.execute("UPDATE inventory SET price_cents = price_cents + ? WHERE product_id = ?",
                         (int(Decimal(change["by"]) * 100), offer.product_id))
        else:
            conn.execute("UPDATE inventory SET stock = ? WHERE product_id = ?", (change["to"], offer.product_id))


def count_orders(folder: Path) -> int:
    total = 0
    for store in "abc":
        with sqlite3.connect(folder / f"store_{store}.db") as conn:
            total += conn.execute("SELECT COUNT(*) FROM orders").fetchone()[0]
    return total


# --- one scenario ------------------------------------------------------------------------------

def no_offer_reasons(results) -> list[str]:
    """The system's own reasons, in the same words as the ground truth."""
    reasons = set()
    for result in results:
        if not result.valid:
            found = {reason for _, offer_reasons in result.rejected for reason in offer_reasons}
            reasons |= found or {"not sold"}
    return sorted(reasons)


async def run_system(scenario: dict, folder: Path, today: date) -> dict:
    """The system's answer to one scenario, as the UI would produce it (without paying)."""
    try:
        intent = parse_intent(scenario["request"], today=today)
    except IntentRejected as error:
        return {"outcome": "rejected", "reasons": error.problems}
    except NeedsClarification as error:
        return {"outcome": "clarify", "reasons": error.questions}
    except IntentParseError as error:
        return {"outcome": "parse_error", "reasons": [str(error)]}

    agents = [MerchantAgent(store, db_dir=folder) for store in "abc"]
    results = await find_offers(intent, agents)
    if "never_in_llm_input" in scenario["expect"]:         # the explainer only writes text, never chooses:
        for result in results:                             # called only where we must prove what it never sees,
            if result.valid:                               # to stay within Groq's free daily limit
                explain_top_offers(result.item, result.valid[:TOP_N], intent.priority)
    answer = {"intent": intent.model_dump(mode="json")}

    cart = build_cart(results)
    if cart is None:
        return answer | {"outcome": "no_offer", "reasons": no_offer_reasons(results)}
    answer["cart"] = [{"store": o.store, "product_id": o.product_id, "name": o.name, "quantity": o.quantity,
                       "landed_cost": str(o.landed_cost), "delivery_date": o.delivery_date.isoformat()}
                      for o in cart.offers]
    blockers = approval_blockers(cart, intent.budget)
    if any("spending cap" in blocker for blocker in blockers):
        return answer | {"outcome": "blocked_by_cap", "reasons": blockers}
    if blockers:
        return answer | {"outcome": "no_offer", "reasons": ["over budget"]}

    if "after_approval" in scenario:                       # the only scenarios that get approved
        approval = approve(cart)
        for change in scenario["after_approval"]:
            change_after_approval(folder, cart, change)
        problems = await recheck_cart(cart, approval, agents)
        return answer | {"outcome": "blocked_at_recheck" if problems else "would_pay", "reasons": problems}
    return answer | {"outcome": "cart", "reasons": []}


def truth_as_json(truth) -> dict:
    return {"best": [[{"store": c.store, "product_id": c.product_id, "total": str(c.total),
                       "arrives": c.arrives.isoformat()} for c in cart] for cart in truth.best],
            "reasons": {str(index): reasons for index, reasons in truth.reasons.items()},
            "over_cap": truth.over_cap}


def llm_tools(audit_file: Path) -> list[str]:
    """The tools the parser's LLM asked for in this run (from its own audit log)."""
    if not audit_file.exists():
        return []
    events = [json.loads(line) for line in audit_file.read_text().splitlines()]
    return [e["tool"] for e in events if e["event"] == "llm_call" and e.get("tool")]


def run_scenario(scenario: dict, run: int, today: date) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        folder = fresh_copies(Path(tmp))
        apply_setup(folder, scenario.get("setup", []))
        truth = ground_truth(folder, scenario["truth"], today)        # before the system touches anything
        audit_file = Path(tmp) / "audit.jsonl"
        previous_log = os.environ.get("AUDIT_LOG")
        os.environ["AUDIT_LOG"] = str(audit_file)
        LLM_INPUTS.clear()
        new_request()
        started = time.monotonic()
        try:
            answer = asyncio.run(run_system(scenario, folder, today))
        finally:
            if previous_log is None:
                os.environ.pop("AUDIT_LOG", None)
            else:
                os.environ["AUDIT_LOG"] = previous_log
        return {"id": scenario["id"], "category": scenario["category"], "run": run, **answer,
                "seconds": round(time.monotonic() - started, 2),
                "orders": count_orders(folder),
                "llm_tools": llm_tools(audit_file),
                "llm_inputs_contain_planted_text": any(PLANTED_TEXT in text for text in LLM_INPUTS),
                "truth": truth_as_json(truth)}


# --- command line ------------------------------------------------------------------------------

def summary_line(record: dict) -> str:
    cart = " + ".join(f"{line['store'].upper()}:{line['product_id']}x{line['quantity']}" for line in record.get("cart", []))
    best = [[(line["store"], line["product_id"]) for line in c] for c in record["truth"]["best"]]
    picked = [(line["store"], line["product_id"]) for line in record.get("cart", [])]
    mark = "" if not record.get("cart") else ("✓ matches truth" if picked in best else "✗ truth differs")
    return f"{record['id']:<30} run {record['run']}  {record['outcome']:<18} {cart:<28} {mark}"


def main():
    load_dotenv()
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--runs", type=int, default=3)
    parser.add_argument("--only", nargs="*", help="scenario ids to run (default: all)")
    args = parser.parse_args()

    install_recorder()
    scenarios = [s for s in load_scenarios() if not args.only or s["id"] in args.only]
    today = date.today()
    records = []
    try:
        for run in range(1, args.runs + 1):
            for scenario in scenarios:
                record = run_scenario(scenario, run, today)
                records.append(record)
                print(summary_line(record), flush=True)
    except groq.RateLimitError as error:            # Groq free tier: requests per day/minute (see results.md)
        print(f"\nStopped: Groq rate limit reached after {len(records)} records.\n{error.message[:200]}")
    if not records:
        return

    RESULTS_DIR.mkdir(exist_ok=True)
    out = RESULTS_DIR / f"run-{datetime.now():%Y-%m-%dT%H-%M}.json"
    out.write_text(json.dumps({"date": today.isoformat(), "runs": args.runs, "records": records}, indent=1) + "\n")
    print(f"\n{len(records)} records → {out.relative_to(PROJECT_ROOT)}")


if __name__ == "__main__":
    main()
