from datetime import date

from common.schemas import Item, Offer
from orchestrator.explainer import SYSTEM_PROMPT, build_explain_messages, offer_facts


def make_offer(product_id, unit_price, color):
    return Offer(store=product_id[0].lower(), product_id=product_id, name="Mouse",
                 attributes={"color": color}, unit_price=unit_price, quantity=2,
                 shipping="5.50", tax="0", delivery_date=date(2026, 12, 22), in_stock=True)


def test_offer_facts_keeps_order_and_exact_money():
    offers = [make_offer("A-1", "6.00", "black"), make_offer("B-1", "13.50", "white")]

    facts = offer_facts(offers)

    assert [fact["rank"] for fact in facts] == [1, 2]
    assert facts[0] == {"rank": 1, "name": "Mouse", "attributes": {"color": "black"},
                        "store": "A", "total_eur": "17.50", "shipping_eur": "5.50",
                        "arrives": "2026-12-22"}
    assert facts[1]["total_eur"] == "32.50"


def test_build_explain_messages_has_rules_then_facts():
    item = Item(query="mouse", quantity=2)
    offers = [make_offer("A-1", "6.00", "black")]

    messages = build_explain_messages(item, offers, "cheapest")

    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    assert '"17.50"' in messages[1]["content"]
    assert '"cheapest"' in messages[1]["content"]
