"""Bills and subscriptions."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import MONEY, Cents, IsoDate, Name


class SubIn(BaseModel):
    name: Name
    amount: int = Field(ge=-MONEY, le=MONEY)
    every: Literal["week", "month", "quarter", "year"] = "month"
    start_date: IsoDate
    account_id: int
    category_id: Optional[int] = None
    active: bool = True


class BillIn(BaseModel):
    name: Name
    amount: Cents
    due_day: int = Field(ge=1, le=31)
    account_id: int
