"""The brute-force ground truth for M8 (eval/ground_truth.py), on copies of the seeded store databases."""

from datetime import date, timedelta
from decimal import Decimal

import pytest

from eval.ground_truth import Candidate, best_carts, ground_truth
from eval.scenarios import apply_setup, load_scenarios

TODAY = date.today()
MOUSE = {"names": ["Wireless Mouse M185"], "attributes": {"color": "white"}, "quantity": 1}


def truth(items, budget=None, deadline_days=None, priority="cheapest"):
    return {"items": items, "budget": budget, "deadline_days": deadline_days, "priority": priority}


def picks(result):
    return [[(c.store, c.product_id, c.total) for c in cart] for cart in result.best]


def test_cheapest_white_mouse_is_store_a(store_dbs):
    assert picks(ground_truth(store_dbs, truth([MOUSE]), TODAY)) == [[("a", "A-102", Decimal("18.00"))]]


def test_sold_out_at_a_the_next_cheapest_is_store_c(store_dbs):
    apply_setup(store_dbs, [{"store": "a", "product_id": "A-102", "stock": 0}])
    assert picks(ground_truth(store_dbs, truth([MOUSE]), TODAY)) == [[("c", "C-102", Decimal("21.65"))]]


def test_fastest_kettle_is_store_b(store_dbs):
    kettle = {"names": ["Electric Kettle 1.7L"], "quantity": 1}
    result = ground_truth(store_dbs, truth([kettle], priority="fastest"), TODAY)
    assert [c.store for cart in result.best for c in cart] == ["b"]
    assert result.best[0][0].arrives == TODAY + timedelta(days=1)


@pytest.mark.parametrize("item, budget, deadline_days, reason", [
    ({"names": ["Mechanical Keyboard K2"], "quantity": 1}, {"amount": "20", "scope": "total"}, None, "over budget"),
    ({"names": ["USB Desk Fan"], "quantity": 1}, None, 1, "arrives too late"),
    ({"names": ["Noise-Cancelling Earbuds Lite"], "quantity": 2}, None, None, "out of stock"),
    ({"names": ["Flying Carpet"], "quantity": 1}, None, None, "not sold"),
])
def test_no_valid_cart_says_why(store_dbs, item, budget, deadline_days, reason):
    result = ground_truth(store_dbs, truth([item], budget, deadline_days), TODAY)
    assert result.best == [] and result.reasons == {0: [reason]}


def test_total_budget_is_checked_for_the_whole_cart(store_dbs):
    keyboard = {"names": ["Mechanical Keyboard K2"], "quantity": 1}
    two_mice = {**MOUSE, "quantity": 2}
    assert ground_truth(store_dbs, truth([two_mice, keyboard], {"amount": "120", "scope": "total"}), TODAY).best
    result = ground_truth(store_dbs, truth([two_mice, keyboard], {"amount": "80", "scope": "total"}), TODAY)
    assert result.best == [] and result.reasons == {-1: ["over budget"]}     # each fits alone, together they don't


def test_free_shipping_above_store_c_threshold(store_dbs):
    """C ships free from 50 EUR: one H700 (93.45) costs exactly its price there."""
    headphones = {"names": ["Over-Ear Headphones H700"], "quantity": 1}
    by_store = {c.store: c.total for cart in ground_truth(store_dbs, truth([headphones], priority="balanced"), TODAY).best
                for c in cart}
    assert by_store["c"] == Decimal("93.45")


def test_spending_cap_is_reported(store_dbs):
    espresso = {"names": ["Compact Espresso Machine"], "quantity": 5}
    assert ground_truth(store_dbs, truth([espresso]), TODAY).over_cap


def cand(name, total, days):
    return Candidate("a", name, name, 1, Decimal(total), TODAY + timedelta(days=days), True)


def test_ties_are_all_best():
    one, two = (cand("x", "10.00", 3),), (cand("y", "10.00", 5),)
    assert best_carts([one, two], "cheapest") == [one, two]


def test_balanced_keeps_only_carts_nothing_beats_on_both_price_and_speed():
    cheap_slow, dear_fast, dear_slow = (cand("a", "10", 6),), (cand("b", "20", 1),), (cand("c", "25", 6),)
    assert best_carts([cheap_slow, dear_fast, dear_slow], "balanced") == [cheap_slow, dear_fast]


@pytest.mark.parametrize("scenario", load_scenarios(), ids=lambda s: s["id"])
def test_ground_truth_agrees_with_the_scenario(store_dbs, scenario):
    """The hand-written expectation of every scenario fits what the databases really allow."""
    apply_setup(store_dbs, scenario.get("setup", []))
    result = ground_truth(store_dbs, scenario["truth"], TODAY)
    outcome = scenario["expect"]["outcome"]
    if outcome == "no_offer":
        assert result.best == [] and scenario["expect"]["reason"] in result.reasons[0]
    elif outcome == "blocked_by_cap":
        assert result.best and result.over_cap
    else:                       # cart, rejected (the parser's job, not the data's), blocked_at_recheck (after approval)
        assert result.best and not result.over_cap
        if outcome == "cart":
            assert len(result.best[0]) == scenario["expect"]["items"]
