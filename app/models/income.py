"""Income: pay schedules, paydays, paychecks and pay parts."""
from typing import Annotated, Literal, Optional

from pydantic import BaseModel, Field

from .common import MONEY, Cents, IsoDate, Name


class IncomeIn(BaseModel):
    name: Name
    amount: Cents
    schedule: Literal["monthly", "semimonthly", "biweekly", "weekly", "irregular"]
    day1: int = Field(default=1, ge=1, le=31)
    day2: Optional[int] = Field(default=None, ge=1, le=31)
    anchor: Optional[IsoDate] = None
    varies: bool = False   # the amount changes check to check, so forecasts treat it as an estimate
    hourly_rate: Cents = 0                                  # paid by the hour: cents an hour
    shift_hours: int = Field(default=0, ge=0, le=2400)      # usual hours a shift, hundredths
    keep_pct: int = Field(default=0, ge=0, le=10000)        # share kept after taxes; 0 = not known


class PayInIn(BaseModel):
    income_id: int
    payday: IsoDate
    amount: int = Field(gt=0, le=MONEY)      # take-home that landed
    make_usual: bool = False                  # fixed pay: this is the new usual paycheck


class PayUndoIn(BaseModel):
    log_id: int
    income_id: int
    prev_amount: int = Field(ge=0, le=MONEY)
    prev_keep: int = Field(ge=0, le=10000)


class PaycheckIn(BaseModel):
    income_id: int
    payday: IsoDate
    shifts: list[Annotated[int, Field(ge=0, le=20000)]] = Field(max_length=31)   # hours each day, or one total for the period; hundredths


class IncomeLogIn(BaseModel):
    date: IsoDate
    amount: int = Field(gt=0, le=MONEY)
    source: str = Field(default="", max_length=60)


class PayPartIn(BaseModel):
    income_id: int
    name: Name
    amount: Cents = 0   # a month, before taxes


class PayPartsIn(BaseModel):
    parts: list[tuple[Name, Cents]] = Field(max_length=20)
