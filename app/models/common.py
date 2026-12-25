"""Shapes every context's input uses: names, whole cents, dates and months."""
import re
from datetime import date
from typing import Annotated

from pydantic import AfterValidator, Field


MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


MONEY = 1_000_000_000  # $10M in cents, a sanity cap on every amount


Name = Annotated[str, Field(min_length=1, max_length=60)]


Cents = Annotated[int, Field(ge=0, le=MONEY)]


def _iso(v):
    date.fromisoformat(v)
    return v


def _ym(v):
    if not MONTH_RE.match(v):
        raise ValueError("must look like 2026-12")
    return v


IsoDate = Annotated[str, AfterValidator(_iso)]   # a real date, kept as text


YearMonth = Annotated[str, AfterValidator(_ym)]
