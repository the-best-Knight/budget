"""The add form and a purchase's details say how to keep a purchase out of the budget: the household's
"doesn't count" category, with a pointer to "Someone's paying me back" for money coming back. And the
category does what the hint says: the card still owes it, and it isn't counted as spending."""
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
    assert "the card still owes it" in body and "Being paid back? See below." in body
    assert "'emergency'" in body and "'hysa'" in body   # paid from savings already doesn't count: no hint
    assert "catHint();" in JS.split("function openAdd()", 1)[1].split("\n  }", 1)[0]
    assert "notSpendingHint(tx.account_id)" in JS   # a purchase's details too


def test_not_spending_does_what_the_hint_says(client):
    cats = _cats(client)
    _add(client, "Work trip hotel", 20000, cat=cats["Not spending"])
    ov = client.get("/api/state?month=2026-11").json()["overview"]
    assert ov["spent"] == 0
    assert [c["owed"] for c in ov["cards"]] == [20000]
