"""Short plain-language explanation of the top offers (M4). The LLM explains; it never decides."""

import json

from common.schemas import Item, Offer

SYSTEM_PROMPT = """You explain shopping recommendations in plain language.
The offers are already ranked by the system, best first, for the user's priority.
Rules:
- Use only the facts given. Never invent prices, dates, stores or features.
- The ranking is final. Do not change it or recommend a different order.
- Say why offer 1 is first, then the main trade-off versus the others.
- At most 2 sentences. Plain text, no markdown, no lists."""


def offer_facts(offers: list[Offer]) -> list[dict]:
    """The only facts the LLM may use: one dict per offer, best first."""
    return [
        {
            "rank": rank,
            "name": offer.name,
            "attributes": offer.attributes,
            "store": offer.store.upper(),
            "total_eur": str(offer.landed_cost),
            "shipping_eur": str(offer.shipping),
            "arrives": offer.delivery_date.isoformat(),
        }
        for rank, offer in enumerate(offers, start=1)
    ]


def build_explain_messages(item: Item, offers: list[Offer], priority: str) -> list[dict]:
    """System rules plus the request and the facts, ready for the LLM."""
    request = {"quantity": item.quantity, "product": item.query,
               "attributes": item.attributes, "priority": priority}
    content = (f"Request: {json.dumps(request)}\n"
               f"Ranked offers: {json.dumps(offer_facts(offers))}")
    return [{"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": content}]
