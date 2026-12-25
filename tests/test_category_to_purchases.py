"""Tapping a category box on the Overview opens Purchases with only that category's purchases.

The page has no browser test runner, so these read the script and styles the browser gets, the same
way test_look does, plus one API check that the Overview's categories and the purchases line up.
"""
import re
from pathlib import Path

from app import main

STATIC = Path(__file__).parent.parent / "app" / "static"
CSS = (STATIC / "app.css").read_text()
JS = main.APP_JS


def _fn(name):
    """The body of one function in the script, up to the next function at the same indent."""
    m = re.search(r"\n  function %s\(.*?\n  \}\n" % name, JS, re.S)
    assert m, name
    return m.group(0)


def test_each_category_box_gets_a_way_to_its_purchases():
    overview = _fn("renderOverview")
    assert "function () { showCatPurchases(c.id); }" in overview
    # the Total budget row stays a plain box: only categories open a list
    total = overview[overview.index("'Total budget'"):]
    assert "showCatPurchases" not in total.split("\n")[0]


def test_the_box_is_a_real_button_with_a_clear_name():
    row = _fn("meterRow")
    # a real <button type="button">, so it works with a keyboard and a screen reader says "button"
    assert "h('button', { 'class': 'cat-go', type: 'button', onclick: go }" in row
    # the name read out is "Groceries & Food purchases": the visible name first, then where it goes
    assert "h('span', { 'class': 'sr-only', text: ' purchases' })" in row
    # the arrow is only a picture, so screen readers skip it
    assert "'class': 'cat-chev', 'aria-hidden': 'true'" in row


def test_the_button_covers_the_whole_box():
    assert ".cat.go{position:relative" in CSS
    assert '.cat-go::after{content:"";position:absolute;inset:0}' in CSS
    # keyboards see the ring around the whole box, not a tiny one around the name
    assert ".cat.go:has(.cat-go:focus-visible){outline:2px solid var(--primary)" in CSS
    # with amounts hidden, the first tap on an amount still shows it instead of opening the list
    assert "body.privacy:not(.revealed) .cat.go .cat-amt{position:relative;z-index:1}" in CSS


def test_opening_sets_the_filter_and_redraws_purchases():
    go = _fn("showCatPurchases")
    assert "PF.cats = [id]; PF.show = 'all'; PF.acct = 'all'; pfSave();" in go   # every card, so it adds up to the box
    assert "DIRTY['view-purchases'] = true" in go   # Purchases is drawn again even if it was open before
    assert "selectTab(tabNamed('tab-purchases'), false)" in go
    # focus moves to the "Only ..." banner, so screen readers know what they're looking at
    assert "#purchBody .cat-banner" in go and ".focus(" in go


def test_a_category_with_no_purchases_still_shows_its_filter():
    sheet = _fn("drawFilterSheet")
    assert "if (!n && !on) return;" in sheet   # one already picked stays in the sheet, even with none
    purchases = _fn("renderPurchases")
    assert "'No ' + S.catMap[catF].name + ' purchases in ' + monthName(month)" in purchases


def test_back_and_forward_keep_the_filter():
    place = _fn("placeNow")
    assert "t.id === 'tab-purchases' && PF.cats.length) return { v: t.id, part: 'cats:' + PF.cats.join(',') }" in place
    go_to = _fn("goTo")
    # coming back to Purchases puts back the filter it had then (or none)
    assert "PF.cats = p.part ? p.part.slice(5).split(',').map(Number) : []; pfSave(); DIRTY['view-purchases'] = true;" in go_to


def test_a_filter_picked_on_purchases_is_what_back_returns_to():
    for name in ("pfSet", "pfClear"):
        line = next(x for x in JS.splitlines() if x.startswith(f"  function {name}("))
        assert "renderPurchases(); keepPlace();" in line
    keep = _fn("keepPlace")
    # it updates the step you're on instead of adding one, and never while Back is putting a screen back
    assert "history.replaceState({ place: p }, '')" in keep and "pushState" not in keep
    assert "!RESTORING" in keep and "was.v === p.v" in keep


def test_overview_categories_match_the_purchases_they_count(client):
    state = client.get("/api/state").json()
    cats = {c["name"]: c["id"] for c in state["categories"]}
    card = next(a["id"] for a in state["accounts"] if a["kind"] == "credit")
    today = state["today"]
    for name, amount, cat in [("Aldi", 4210, "Groceries & Food"), ("Kroger", 5747, "Groceries & Food"), ("Shell", 7216, "Fuel")]:
        r = client.post("/api/transactions", json={"date": today, "description": name, "amount": amount, "account_id": card, "category_id": cats[cat]})
        assert r.status_code == 201, r.text
    state = client.get("/api/state").json()
    spent = {bc["id"]: bc["spent"] for bc in state["overview"]["by_category"]}
    # the page filters on the same id the Overview box uses, and the box's total is those purchases
    for cid in (cats["Groceries & Food"], cats["Fuel"]):
        mine = [t for t in state["transactions"] if t["category_id"] == cid]
        assert spent[cid] == sum(t["amount"] for t in mine)
    assert spent[cats["Groceries & Food"]] == 4210 + 5747
