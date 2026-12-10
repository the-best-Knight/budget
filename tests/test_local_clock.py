"""The app's "today" is the server's local date (TZ), not UTC.
Each test runs at UTC+14 and UTC-12: whatever the hour, at least one of them is on a different date from UTC."""
import time
from datetime import date, timedelta

import pytest

from test_api import credit_account

ZONES = ["TEST-14", "TEST+12"]   # POSIX TZ strings (the sign is flipped): UTC+14 and UTC-12, no zone files needed


@pytest.fixture(params=ZONES)
def local_tz(request, monkeypatch):
    monkeypatch.setenv("TZ", request.param)
    time.tzset()
    yield request.param
    monkeypatch.undo()
    time.tzset()


def test_today_is_the_local_date(client, local_tz):
    assert client.get("/api/state").json()["today"] == date.today().isoformat() == time.strftime("%Y-%m-%d")


def test_store_suggestions_use_the_local_date(client, local_tz):
    acct = credit_account(client)
    today = date.today()
    for days, name, amount in ((120, "Kept", 100), (121, "Too old", 200)):   # 120 days back is in, 121 is out
        when = (today - timedelta(days=days)).isoformat()
        assert client.post("/api/transactions", json={"date": when, "description": name, "amount": amount, "account_id": acct["id"]}).status_code == 201
    assert client.get("/api/state").json()["stores"] == ["Kept"]
