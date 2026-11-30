from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field, computed_field, ConfigDict

class StrictModel(BaseModel):
    """Base for all schemas: unknown fields raise an error instead of being ignored."""
    model_config = ConfigDict(extra="forbid")


class Item(StrictModel):
    query: str
    quantity: int = Field(default=1, ge=1)
    attributes: dict[str,str] = Field(default_factory=dict)

class Budget(StrictModel):
    amount: Decimal = Field(gt=0)
    currency: str = "EUR"
    scope: Literal["per_item","total"] = "total"

class ShoppingIntent(StrictModel):
    items: list[Item] = Field(min_length=1)
    budget: Budget | None = None
    deadline: date | None = None
    deadline_phrase: str | None = None
    priority: Literal["cheapest", "fastest", "balanced"] = "cheapest"
    missing_info: list[str] = Field(default_factory=list)

class Offer(StrictModel):
    store: str
    product_id: str
    name: str
    unit_price: Decimal = Field(gt=0)
    quantity: int = Field(ge=1)
    shipping: Decimal = Field(ge=0)
    tax: Decimal = Field(ge=0)
    delivery_date: date
    in_stock: bool

    @computed_field
    @property
    def landed_cost(self) -> Decimal:
        return self.unit_price * self.quantity + self.shipping + self.tax