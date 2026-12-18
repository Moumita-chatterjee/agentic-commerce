from datetime import date
from types import SimpleNamespace

from common.schemas import Item, Offer
from orchestrator import explainer
from orchestrator.explainer import SYSTEM_PROMPT, build_explain_messages, explain_top_offers, offer_facts


def make_offer(product_id, unit_price, color, arrives=date(2026, 12, 22)):
    return Offer(store=product_id[0].lower(), product_id=product_id, name="Mouse",
                 attributes={"color": color}, unit_price=unit_price, quantity=2,
                 shipping="5.50", tax="0", delivery_date=arrives, in_stock=True)


def test_offer_facts_keeps_order_and_exact_money():
    offers = [make_offer("A-1", "6.00", "black"), make_offer("B-1", "13.50", "white")]

    facts = offer_facts(offers)

    assert [fact["rank"] for fact in facts] == [1, 2]
    assert facts[0] == {"rank": 1, "name": "Mouse", "attributes": {"color": "black"},
                        "store": "A", "total_eur": "17.50", "shipping_eur": "5.50",
                        "arrives": "2026-12-22", "cheapest": True, "fastest": True}
    assert facts[1]["total_eur"] == "32.50"


def test_offer_facts_flags_cheapest_and_fastest_even_when_not_first():
    """Like the keyboard case: the balanced #1 is neither the cheapest nor the fastest."""
    offers = [make_offer("C-1", "33.00", "black", arrives=date(2026, 12, 21)),   # total 71.50
              make_offer("A-1", "30.00", "black", arrives=date(2026, 12, 24)),   # total 65.50, cheapest
              make_offer("B-1", "40.00", "black", arrives=date(2026, 12, 19))]   # total 85.50, fastest

    facts = offer_facts(offers)

    assert [fact["cheapest"] for fact in facts] == [False, True, False]
    assert [fact["fastest"] for fact in facts] == [False, False, True]


def test_offer_facts_ties_are_all_flagged():
    offers = [make_offer("A-1", "6.00", "black"), make_offer("B-1", "6.00", "white")]

    facts = offer_facts(offers)

    assert [fact["cheapest"] for fact in facts] == [True, True]
    assert [fact["fastest"] for fact in facts] == [True, True]


def test_build_explain_messages_has_rules_then_facts():
    item = Item(query="mouse", quantity=2)
    offers = [make_offer("A-1", "6.00", "black")]

    messages = build_explain_messages(item, offers, "cheapest")

    assert [message["role"] for message in messages] == ["system", "user"]
    assert messages[0]["content"] == SYSTEM_PROMPT
    assert '"17.50"' in messages[1]["content"]
    assert '"cheapest"' in messages[1]["content"]


def fake_groq(content=None, error=None):
    """A stand-in for Groq: returns `content` as the reply, or raises `error`."""
    def create(**kwargs):
        if error:
            raise error
        message = SimpleNamespace(content=content)
        return SimpleNamespace(choices=[SimpleNamespace(message=message)])
    completions = SimpleNamespace(create=create)
    return lambda **kwargs: SimpleNamespace(chat=SimpleNamespace(completions=completions))


ITEM = Item(query="mouse", quantity=2)
OFFERS = [make_offer("A-1", "6.00", "black")]


def test_explain_returns_stripped_text(monkeypatch):
    monkeypatch.setattr(explainer, "Groq", fake_groq(content="  Cheapest at 17.50 EUR.\n"))

    assert explain_top_offers(ITEM, OFFERS, "cheapest") == "Cheapest at 17.50 EUR."


def test_explain_empty_reply_gives_none(monkeypatch):
    monkeypatch.setattr(explainer, "Groq", fake_groq(content=""))

    assert explain_top_offers(ITEM, OFFERS, "cheapest") is None


def test_explain_llm_error_gives_none(monkeypatch):
    monkeypatch.setattr(explainer, "Groq", fake_groq(error=RuntimeError("network down")))

    assert explain_top_offers(ITEM, OFFERS, "cheapest") is None
