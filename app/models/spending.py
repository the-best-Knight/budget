"""Spending: purchases, categories, rules, trips and CSV import."""
from typing import Literal, Optional

from pydantic import BaseModel, Field, field_validator

from .common import MONEY, Cents, IsoDate, Name, YearMonth


class CategoryIn(BaseModel):
    name: Name
    monthly_limit: Cents
    counts: bool = True
    rollover: bool = False


class RuleIn(BaseModel):
    pattern: str = Field(min_length=1, max_length=60)
    category_id: int

    @field_validator("pattern")
    @classmethod
    def lower(cls, v):
        v = v.strip().lower()
        if not v:
            raise ValueError("pattern is empty")
        return v


class TransactionIn(BaseModel):
    date: IsoDate
    description: str = Field(min_length=1, max_length=120)
    amount: int = Field(ge=-MONEY, le=MONEY)
    account_id: int
    category_id: Optional[int] = None
    budget_month: Optional[YearMonth] = None   # count it in this month instead of its date's month


class TripIn(BaseModel):
    kind: Literal["tdy", "pcs", "other"] = "tdy"
    name: Name
    start: Optional[IsoDate] = None
    end: Optional[IsoDate] = None
    expected: Cents = 0

    @field_validator("end")
    @classmethod
    def after_start(cls, v, info):
        if v and info.data.get("start") and v < info.data["start"]:
            raise ValueError("The trip ends before it starts.")
        return v


class TripPayIn(BaseModel):
    trip_id: int
    date: IsoDate
    amount: int = Field(gt=0, le=MONEY)
    note: str = Field(default="", max_length=60)


class OnTripIn(BaseModel):
    trip_id: Optional[int] = None   # None takes the purchase off its trip


class ColumnsIn(BaseModel):
    """Which header column holds each thing. Names as they appear in the file's header row."""
    date: Optional[str] = Field(default=None, max_length=120)
    description: Optional[str] = Field(default=None, max_length=120)
    amount: Optional[str] = Field(default=None, max_length=120)
    debit: Optional[str] = Field(default=None, max_length=120)
    credit: Optional[str] = Field(default=None, max_length=120)


class ImportIn(BaseModel):
    account_id: int
    csv: str = Field(default="", max_length=5 * 1024 * 1024)
    sample: bool = False                         # the demo's made-up bank file, built from the visitor's own copy
    columns: Optional[ColumnsIn] = None          # None uses the account's saved columns, or a guess
    negative_is_spend: Optional[bool] = None     # None uses the account's setting
    file_name: Optional[str] = Field(default=None, max_length=120)   # shown in the list of recent imports
    add: Optional[list[int]] = Field(default=None, max_length=20000)   # which rows to add; None adds the missing ones
    fix: list[int] = Field(default=[], max_length=20000)    # close amounts to change to the bank's ("Use bank amount")
    keep: list[int] = Field(default=[], max_length=20000)   # close amounts that are the same purchase ("Keep mine")


class CategoryChange(BaseModel):
    id: int
    category_id: Optional[int] = None


class CategorizeIn(BaseModel):
    changes: list[CategoryChange] = Field(min_length=1, max_length=500)
