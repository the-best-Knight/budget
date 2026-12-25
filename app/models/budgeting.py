"""Budgeting: the month, the budget plan and budget settings."""
from typing import Literal, Optional

from pydantic import BaseModel, Field

from .common import MONEY, Cents


class SettingsIn(BaseModel):
    plan: Cents


CURRENCIES = ("USD", "CAD", "EUR", "GBP", "AUD", "NZD", "MXN", "JPY", "CHF", "SEK")


class BudgetPrefsIn(BaseModel):
    currency: Literal[CURRENCIES]
    warn_at: int = Field(ge=50, le=100)


class MonthIn(BaseModel):
    paycheck1: Optional[int] = Field(default=None, ge=0, le=MONEY)
    paycheck2: Optional[int] = Field(default=None, ge=0, le=MONEY)
    checking_start: Optional[int] = Field(default=None, ge=-MONEY, le=MONEY)
