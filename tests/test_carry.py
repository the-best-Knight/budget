from datetime import date

from app.routes_budget import _prev_month

THIS = date.today().strftime("%Y-%m")
LAST = _prev_month(THIS)


def _accounts(client):
    return {a["kind"]: a["id"] for a in client.get("/api/state").json()["accounts"]}


def test_new_month_offers_last_months_numbers(client):
    acct = _accounts(client)
    client.put(f"/api/months/{LAST}", json={"paycheck1": 200000, "paycheck2": 210000, "checking_start": 100000})
    client.post("/api/bills", json={"name": "Rent", "amount": 50000, "due_day": 1, "account_id": acct["checking"]})
    client.post("/api/transactions", json={"account_id": acct["credit"], "date": f"{LAST}-10",
                                           "description": "Kroger", "amount": 30000})
    carry = client.get(f"/api/state?month={THIS}").json()["carry"]
    # checking after last month = start + pay - bills from checking - what the card owes
    assert carry == {"from": LAST, "paycheck1": 200000, "paycheck2": 210000,
                     "checking_start": 100000 + 410000 - 50000 - 30000}


def test_no_checking_last_month_means_no_estimate(client):
    client.put(f"/api/months/{LAST}", json={"paycheck1": 200000, "paycheck2": None, "checking_start": None})
    carry = client.get(f"/api/state?month={THIS}").json()["carry"]
    assert carry["paycheck1"] == 200000 and carry["checking_start"] is None


def test_saving_or_dismissing_ends_the_offer(client):
    client.put(f"/api/months/{LAST}", json={"paycheck1": 1, "paycheck2": 1, "checking_start": 1})
    assert client.get(f"/api/state?month={THIS}").json()["carry"] is not None
    client.put(f"/api/months/{THIS}", json={"paycheck1": None, "paycheck2": None, "checking_start": None})  # Dismiss
    assert client.get(f"/api/state?month={THIS}").json()["carry"] is None


def test_nothing_to_offer(client):
    assert client.get(f"/api/state?month={THIS}").json()["carry"] is None          # no history yet
    client.put(f"/api/months/{THIS}", json={"paycheck1": 1, "paycheck2": 1, "checking_start": 1})
    nxt = "%d-%02d" % ((int(THIS[:4]) + 1, 1) if THIS[5:] == "12" else (int(THIS[:4]), int(THIS[5:]) + 1))
    assert client.get(f"/api/state?month={nxt}").json()["carry"] is None           # future month


def test_january_looks_at_december():
    assert _prev_month("2027-01") == "2026-12" and _prev_month("2026-11") == "2026-10"
