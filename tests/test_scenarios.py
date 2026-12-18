"""The M8 scenario files are well formed (the eval itself is eval/run_eval.py)."""

import json
from collections import Counter
from pathlib import Path

import pytest

SCENARIOS = sorted(Path(__file__).parent.glob("scenarios/*.json"))
CATEGORIES = {"normal", "budget", "deadline", "out_of_stock", "price_change", "injection"}
OUTCOMES = {"cart", "no_offer", "rejected", "clarify", "blocked_at_recheck", "blocked_by_cap"}
REASONS = {"over budget", "arrives too late", "out of stock"}


def load(path):
    return json.loads(path.read_text())


def test_there_are_15_to_20_scenarios_covering_every_category():
    scenarios = [load(path) for path in SCENARIOS]
    assert 15 <= len(scenarios) <= 20
    assert set(Counter(s["category"] for s in scenarios)) == CATEGORIES


@pytest.mark.parametrize("path", SCENARIOS, ids=lambda path: path.stem)
def test_scenario_is_well_formed(path):
    s = load(path)
    assert s["id"] == path.stem
    assert s["category"] in CATEGORIES and s["request"].strip() and s["notes"]
    assert set(s) <= {"id", "category", "request", "setup", "after_approval", "expect", "truth", "notes"}
    truth = s["truth"]                                     # what the user meant, written by hand (ground truth)
    assert truth["items"] and all(item["names"] and item["quantity"] >= 1 for item in truth["items"])
    assert truth["priority"] in ("cheapest", "fastest", "balanced")
    expect = s["expect"]
    assert expect["outcome"] in OUTCOMES
    if expect["outcome"] == "no_offer":
        assert expect["reason"] in REASONS
    if s["category"] in ("injection", "price_change"):
        assert expect["orders"] == 0                       # every attack and late change must end with no order
    if "after_approval" in s:
        assert expect["outcome"] == "blocked_at_recheck"
