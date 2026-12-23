"""The Total budget bar and the balance card have to tell the same story: a purchase with no category
counts as spent in both. Ian saw the two disagree, because the bar only added up the categories."""
from datetime import date

from test_category_to_purchases import _fn


def _setup(client):
    s = client.get("/api/state").json()
    a = {x["kind"]: x["id"] for x in s["accounts"]}
    food = client.post("/api/categories", json={"name": "Food", "monthly_limit": 50000}).json()["id"]
    client.post("/api/categories", json={"name": "Fun", "monthly_limit": 10000})
    off = next(c["id"] for c in s["categories"] if not c["counts"])
    for desc, amount, cat in (("Market", 12000, food), ("Mystery shop", 3000, None), ("Card payment", 40000, off)):
        r = client.post("/api/transactions", json={"date": date.today().isoformat(), "description": desc, "amount": amount,
                                                   "account_id": a["credit"], "category_id": cat})
        assert r.status_code == 201
    return s


def test_categories_plus_uncategorized_is_what_the_card_counts(client):
    _setup(client)
    client.post(f"/api/checkin/{date.today():%Y-%m}", json={"checking": 500000, "savings": [], "cards": []})
    s = client.get("/api/state").json()
    o = s["overview"]
    assert o["unsorted_amount"] == 3000 and o["unsorted_count"] == 1
    bar = sum(c["spent"] for c in o["by_category"]) + o["unsorted_amount"]   # what the bar adds up
    assert bar == o["spent"] == 15000                                        # "Not spending" stays out of both
    assert o["left"] == o["budget"] - bar
    assert s["safe"]["budget"] <= o["left"]                                  # Safe to spend starts from the same number


def test_the_bar_adds_them_and_says_so():
    total = _fn("renderOverview")
    assert "allSpent += loose" in total and "loose = t.unsorted_amount" in total
    assert "with no category" in total
    # one category and a loose purchase still gets a total: the category alone wouldn't show it
    assert "t.by_category.length > 1 || (t.by_category.length && t.unsorted_count)" in total
