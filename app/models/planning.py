"""Planning: buckets, debts, assets and retirement."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import MONEY, Cents, Name, YearMonth


class GoalIn(BaseModel):
    name: Name
    target: Cents
    saved: Cents = 0
    due: Optional[YearMonth] = None
    account_id: Optional[int] = None   # where it's kept: checking or a savings account


class GoalMoveIn(BaseModel):
    amount: int = Field(ge=-MONEY, le=MONEY)   # into the bucket, or below zero to take it out


class DebtIn(BaseModel):
    name: Name
    balance: Cents
    apr: int = Field(default=0, ge=0, le=10000)
    minimum: Cents = 0


class AssetIn(BaseModel):
    name: Name
    value: Cents


class RetirementIn(BaseModel):
    name: Name
    balance: Cents = 0
    base_pay: Cents = 0
    pct: int = Field(default=0, ge=0, le=10000)
    monthly: Cents = 0
    match: Literal["none", "brs", "custom"] = "none"
    match_pct: int = Field(default=0, ge=0, le=10000)


class RetirePrefsIn(BaseModel):
    ret_age: Optional[int] = Field(default=None, ge=14, le=100)
    ret_at: int = Field(default=60, ge=20, le=100)
    ret_return: int = Field(default=600, ge=0, le=2000)


class PlanPrefsIn(BaseModel):
    checking_now: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)
    debt_extra: Cents = 0
