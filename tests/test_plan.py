from datetime import date

from app.domain import debts_goals, plan


def test_paydays():
    assert plan.paydays({"schedule": "monthly", "day1": 31}, "2026-02") == [date(2026, 2, 28)]
    assert plan.paydays({"schedule": "semimonthly", "day1": 1, "day2": 15}, "2026-11") == [date(2026, 11, 1), date(2026, 11, 15)]
    bi = {"schedule": "biweekly", "anchor": "2026-10-30"}
    assert plan.paydays(bi, "2026-11") == [date(2026, 11, 13), date(2026, 11, 27)]
    assert plan.paydays({"schedule": "weekly", "anchor": "2026-11-06"}, "2026-11")[0] == date(2026, 11, 6)


def test_forecast_low_point_and_before_payday():
    incomes = [{"name": "Pay", "amount": 200000, "schedule": "semimonthly", "day1": 1, "day2": 15}]
    bills = [{"name": "Rent", "amount": 150000, "due_day": 3, "account_id": 1},
             {"name": "Card bill", "amount": 5000, "due_day": 10, "account_id": 2}]   # paid by card: not from checking
    fc = plan.forecast(50000, date(2026, 11, 1), incomes, bills, [], {1: "checking", 2: "credit"}, days=20)
    assert [e["name"] for e in fc["events"]] == ["Rent", "Pay"]
    assert fc["lowest"] == {"balance": -100000, "date": "2026-11-03"}
    assert fc["before_payday"] == {"date": "2026-11-15", "balance": -100000}
    assert fc["end_balance"] == 100000


def _st(client):
    return client.get("/api/state").json()


def test_plan_lists_and_net_worth(client):
    for kind, body in [("incomes", {"name": "Pay", "amount": 200000, "schedule": "semimonthly", "day1": 1, "day2": 15}),
                       ("goals", {"name": "Tires", "target": 80000, "saved": 20000, "due": "2027-03"}),
                       ("debts", {"name": "Car loan", "balance": 900000, "apr": 649, "minimum": 40000}),
                       ("assets", {"name": "Car", "value": 1500000})]:
        assert client.post(f"/api/{kind}", json=body).status_code == 201, kind
    client.put("/api/plan-prefs", json={"checking_now": 120000, "debt_extra": 10000})
    for a in client.get("/api/state").json()["accounts"]:   # savings balances live on the savings accounts
        if a["kind"] in ("emergency", "hysa"):
            client.put(f"/api/accounts/{a['id']}", json={"name": a["name"], "kind": a["kind"], "balance": 100000 if a["kind"] == "emergency" else 300000})
    st = _st(client)
    assert [len(st[k]) for k in ("incomes", "goals", "debts", "assets")] == [1, 1, 1, 1]
    assert st["settings"]["debt_extra"] == 10000 and st["forecast"]["as_of"]
    nw = st["networth"]
    assert nw["assets"] == 100000 + 300000 + 120000 + 1500000 and nw["debts"] == 900000
    assert nw["history"][-1]["assets"] == nw["assets"]           # this month is saved for the history
    assert len(st["paydays"]) == 2
    # the planner's goal and payoff numbers come worked out, with the extra toward debt
    goal = st["goals"][0]
    assert st["goal_needs"][str(goal["id"])] == debts_goals.goal_need(goal, date.today()) and st["goals_need"] == st["goal_needs"][str(goal["id"])]
    assert st["payoff"]["avalanche"] == debts_goals.payoff(st["debts"], 10000, "avalanche") and st["payoff"]["avalanche"]["order"][0]["name"] == "Car loan"


def test_bad_plan_input(client):
    assert client.post("/api/incomes", json={"name": "Pay", "amount": 1, "schedule": "daily"}).status_code == 422
    assert client.post("/api/goals", json={"name": "X", "target": 1, "due": "soon"}).status_code == 422
    assert client.post("/api/debts", json={"name": "X", "balance": 1, "apr": 20000}).status_code == 422


def test_varying_pay_is_an_estimate(client):
    r = client.post("/api/incomes", json={"name": "Job", "amount": 30000, "schedule": "biweekly", "anchor": "2026-12-04", "varies": True})
    assert r.status_code == 201
    assert client.get("/api/state").json()["incomes"][0]["varies"] == 1
    fc = plan.forecast(10000, date(2026, 12, 1), [{"name": "Job", "amount": 30000, "schedule": "biweekly", "anchor": "2026-12-04", "varies": 1}],
                       [], [], {}, days=14)
    assert [(e["date"], e["kind"]) for e in fc["events"]] == [("2026-12-04", "pay-est")]
    assert fc["before_payday"]["date"] == "2026-12-04"
