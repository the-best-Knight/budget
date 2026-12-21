"""The add form and a purchase's details say how to keep a purchase out of the budget: the household's
"doesn't count" category, and for a card, paying that part of the card from savings. And the category
does what the hint says: the card still owes it, it isn't spending, and savings pays it down."""
from pathlib import Path

from test_split_search import _add, _cats

STATIC = Path(__file__).parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text()
JS = "".join(p.read_text() for p in sorted((STATIC / "js").glob("*.js")))


def test_hint_sits_under_the_pickers_on_the_add_form():
    form = HTML.split('id="addForm"', 1)[1].split("</form>", 1)[0]
    assert form.index('id="f-cat"') < form.index('id="f-card"') < form.index('id="f-cat-hint"') < form.index('id="f-back"')
    assert 'id="f-cat-hint" hidden' in form   # filled in by script, hidden until there's something to say


def test_hint_wording_and_where_it_shows():
    assert "function notSpendingHint(" in JS
    body = JS.split("function notSpendingHint(", 1)[1].split("\n  }", 1)[0]
    assert "!x.counts && x.name !== 'Paid back'" in body   # the household's own name for it, not Paid back
    assert "the card still owes it" in body and "You can pay that part from savings." in body
    assert "'emergency'" in body and "'hysa'" in body   # paid from savings already doesn't count: no hint
    assert "catHint();" in JS.split("function openAdd()", 1)[1].split("\n  }", 1)[0]
    assert "notSpendingHint(tx.account_id)" in JS   # a purchase's details too


def test_not_spending_does_what_the_hint_says(client):
    cats = _cats(client)
    _add(client, "Work trip hotel", 20000, cat=cats["Not spending"])
    ov = client.get("/api/state?month=2026-11").json()["overview"]
    assert ov["spent"] == 0
    assert [c["owed"] for c in ov["cards"]] == [20000]


def test_upgrade_gives_every_household_a_not_spending_category(tmp_path):
    """A household with no category that doesn't count (or only Paid back) gets Not spending, once,
    with no store rules. A household that has one is left alone, and a later start adds nothing."""
    from app import db
    path = str(tmp_path / "v28.db")
    conn = db.connect(path)
    conn.executescript(db.SCHEMA)
    homes = {}
    for house, cats in (("Mine", [("Fuel", 1), ("Paid back", 0)]), ("Theirs", [("Fuel", 1), ("Transfers", 0)]), ("Bare", [])):
        hh = homes[house] = conn.execute("INSERT INTO households (name) VALUES (?)", (house,)).lastrowid
        conn.execute("INSERT INTO settings (household_id) VALUES (?)", (hh,))
        for i, (name, counts) in enumerate(cats):
            conn.execute("INSERT INTO categories (household_id, name, counts, position) VALUES (?,?,?,?)", (hh, name, counts, i))
    conn.execute("PRAGMA user_version = 28")
    conn.commit(); conn.close()

    def not_counting(c, hh):
        return [r[0] for r in c.execute("SELECT name FROM categories WHERE household_id = ? AND counts = 0 ORDER BY position", (hh,))]
    conn = db.init(path)
    assert not_counting(conn, homes["Mine"]) == ["Paid back", "Not spending"]
    assert not_counting(conn, homes["Theirs"]) == ["Transfers"]
    assert not_counting(conn, homes["Bare"]) == ["Not spending"]
    assert conn.execute("SELECT COUNT(*) FROM rules").fetchone()[0] == 0   # nothing gets filed into it on its own
    conn.execute("DELETE FROM categories WHERE name = 'Not spending' AND household_id = ?", (homes["Bare"],))
    conn.commit(); conn.close()
    conn = db.init(path)   # already upgraded: a deleted one stays deleted
    assert not_counting(conn, homes["Bare"]) == []
    conn.close()


def test_a_card_purchase_savings_covers(client):
    """A car rental on the card that savings will pay for: Not spending keeps it out of the budget,
    the card owes it, and paying the card in two parts takes that part out of savings."""
    from test_savings_pay import _accts, _set_balances, _settings
    a, cats = _accts(client), _cats(client)
    _set_balances(client, 200000, 0)
    for desc, amount, cat in (("Car rental", 44369, cats["Not spending"]), ("Olive Garden", 8000, cats["Dining Out"])):
        r = client.post("/api/transactions", json={"date": "2026-11-10", "description": desc, "amount": amount,
                                                   "account_id": a["credit"], "category_id": cat})
        assert r.status_code == 201, r.text
    ov = _settings(client)["overview"]
    assert ov["spent"] == 8000   # only dinner counts
    assert next(c for c in ov["cards"] if c["account_id"] == a["credit"])["owed"] == 52369
    for amount, src in ((44369, a["emergency"]), (8000, None)):   # Split it: the rental from savings, the rest from checking
        assert client.post("/api/payments", json={"account_id": a["credit"], "date": "2026-11-20", "amount": amount, "from_id": src}).status_code == 201
    st = _settings(client)
    assert st["settings"]["emergency"] == 200000 - 44369
    assert next(c for c in st["overview"]["cards"] if c["account_id"] == a["credit"])["owed"] == 0
    assert st["overview"]["spent"] == 8000
