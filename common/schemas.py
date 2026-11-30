from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field


class Item(BaseModel):
    query: str
    quantity: int = Field(default=1, ge=1)
    attributes: dict[str,str] = Field(default_factory=dict)

class Budget(BaseModel):
    amount: Decimal = Field(gt=0)
    currency: str = "EUR"
    scope: Literal["per_item","total"] = "total"