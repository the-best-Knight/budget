"""Accounts: checking, savings and cards, and payments or moves between them."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .common import MONEY, Cents, IsoDate, Name


CARD_COLORS = ("blue", "green", "teal", "purple", "orange", "pink", "gold", "gray", "indigo", "olive", "brown", "sky", "mint", "rose", "plum")   # named card colors, light and dark in app.css


class AccountIn(BaseModel):
    name: Name
    kind: Literal["credit", "checking", "cash", "emergency", "hysa"]
    csv_negative_is_spend: bool = True
    color: Optional[Literal[CARD_COLORS]] = None   # None follows the theme
    balance: int = Field(default=0, ge=-MONEY, le=MONEY)   # savings accounts only; below zero when overdrawn
    goal: Cents = 0
    credit_limit: Cents = 0                         # credit cards only
    kind_label: Optional[str] = Field(default=None, max_length=40)   # savings: a type of your own, like "Vacation fund"

    @field_validator("kind_label")
    @classmethod
    def _label(cls, v, info):
        return ((v or "").strip() or None) if info.data.get("kind") in ("emergency", "hysa") else None


class PaymentIn(BaseModel):
    account_id: int
    date: IsoDate
    amount: int = Field(ge=-MONEY, le=MONEY)   # negative sets up a starting balance
    note: str = Field(default="", max_length=60)
    from_id: Optional[int] = None   # a savings account it came out of; None is checking
