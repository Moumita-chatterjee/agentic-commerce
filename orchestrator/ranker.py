"""Order valid offers from best to worst for the user's priority: plain Python, no LLM (M4)."""

from decimal import Decimal

from common.schemas import Offer


def scale(value: Decimal, low: Decimal, high: Decimal) -> Decimal:
    """Map value onto 0..1 between low and high; 0 if all values are the same."""
    if high == low:
        return Decimal("0")
    return (value - low) / (high - low)


def balanced_score(offer: Offer, offers: list[Offer]) -> Decimal:
    """0 = cheapest and fastest of the group, 2 = most expensive and slowest; price and speed count equally."""
    costs = [o.landed_cost for o in offers]
    days = [Decimal(o.delivery_date.toordinal()) for o in offers]
    cost_part = scale(offer.landed_cost, min(costs), max(costs))
    speed_part = scale(Decimal(offer.delivery_date.toordinal()), min(days), max(days))
    return cost_part + speed_part


def rank_offers(offers: list[Offer], priority: str) -> list[Offer]:
    """Return the offers best first: by landed cost, by delivery date, or by both equally."""
    if priority == "fastest":
        return sorted(offers, key=lambda o: (o.delivery_date, o.landed_cost))
    if priority == "balanced":
        return sorted(offers, key=lambda o: (balanced_score(o, offers), o.landed_cost))
    return sorted(offers, key=lambda o: (o.landed_cost, o.delivery_date))
