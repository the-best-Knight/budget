from app.domain import plan


def A(**kw):
    a = {"id": 1, "balance": 0, "base_pay": 0, "pct": 0, "monthly": 0, "match": "none", "match_pct": 0}
    a.update(kw)
    return a


def test_brs_match():
    base = 300000   # $3,000 a month base pay
    assert plan.contributions(A(base_pay=base, pct=0, match="brs")) == (0, 3000)        # only the 1% automatic
    assert plan.contributions(A(base_pay=base, pct=300, match="brs")) == (9000, 12000)  # 1% + 3%
    assert plan.contributions(A(base_pay=base, pct=500, match="brs")) == (15000, 15000) # 1% + 4%: the full match
    assert plan.contributions(A(base_pay=base, pct=1000, match="brs")) == (30000, 15000)  # no more past 5%


def test_missed_match_and_fixed_amounts():
    r = plan.retirement([A(base_pay=300000, pct=300, match="brs")], {})
    assert r["accounts"][0]["full_match_at"] == 500 and r["accounts"][0]["missed"] == 3000   # $30 a month left on the table
    assert plan.contributions(A(monthly=50000)) == (50000, 0)                                # an IRA with a set amount
    assert plan.contributions(A(base_pay=300000, pct=800, match="custom", match_pct=400)) == (24000, 12000)


def test_projection():
    assert plan.grow(100000, 10000, 12, 0) == 220000
    assert plan.grow(0, 10000, 12, 600) > 120000
    r = plan.retirement([A(balance=1000000, base_pay=300000, pct=500, match="brs")], {"ret_age": 30, "ret_at": 60, "ret_return": 600})
    p = r["projection"]
    assert p["years"] == 30 and p["plus_one"] > p["total"] > 1000000 and len(p["by_year"]) == 31
    assert plan.retirement([A()], {"ret_age": None})["projection"] is None


def test_retirement_api_and_net_worth(client):
    assert client.post("/api/retirement", json={"name": "TSP", "balance": 500000, "base_pay": 300000, "pct": 500, "match": "brs"}).status_code == 201
    client.put("/api/retire-prefs", json={"ret_age": 30, "ret_at": 60, "ret_return": 600})
    st = client.get("/api/state").json()
    assert st["retire"]["monthly_employer"] == 15000 and st["retire"]["projection"]["at"] == 60
    assert st["networth"]["assets"] >= 500000
    assert client.post("/api/retirement", json={"name": "X", "match": "lots"}).status_code == 422
