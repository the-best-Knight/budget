"""Purchases filters: one search, one Filter & sort sheet, and what's on shown as chips you can remove.

The page has no browser test runner, so these read the script, markup and styles the browser gets,
the same way test_category_to_purchases does.
"""
import re
from pathlib import Path

from app import main

STATIC = Path(__file__).parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text()
CSS = (STATIC / "app.css").read_text()
JS = main.APP_JS


def _fn(name):
    m = re.search(r"\n  function %s\(.*?\n  \}\n" % name, JS, re.S)
    assert m, name
    return m.group(0)


def test_old_controls_are_gone():
    for gone in ('id="sortBy"', 'id="cardFilter"', 'id="filterBox"', 'id="filterBtn"', 'id="catSheet"'):
        assert gone not in HTML, gone
    assert "PFILTER" not in JS and "openCatSheet" not in JS and "fillAcctFilter" not in JS


def test_header_is_select_and_a_menu_with_import_and_export():
    head = HTML.split('id="h-list"', 1)[1].split('class="tools"', 1)[0]
    assert 'id="pickBtn"' in head and 'id="pMenuBtn"' in head and 'aria-haspopup="true"' in head
    menu = head.split('id="pMenu"', 1)[1]
    assert 'id="importBtn"' in menu and 'id="exportBtn"' in menu
    m = _fn("setMenu")
    assert "$('pMenuBtn').setAttribute('aria-expanded', open ? 'true' : 'false');" in m


def test_search_sits_next_to_one_filter_and_sort_button_with_a_count():
    tools = HTML.split('class="tools"', 1)[1].split('id="pChips"', 1)[0]
    assert 'id="q"' in tools and 'id="fsBtn"' in tools and 'id="fsCount"' in tools
    chips = _fn("drawChips")
    assert "badge.textContent = n ? String(n) : '';" in chips
    assert "'Filter and sort' + (n ? ', ' + n + ' on' : '')" in chips   # screen readers hear the count


def test_sheet_sections_come_in_one_order():
    sheet = _fn("drawFilterSheet")
    order = [sheet.index("fsSection('%s'" % t) for t in ("Sort", "Show", "Category (pick any)", "Card or account")]
    assert order == sorted(order)
    foot = HTML.split('id="fsSheet"', 1)[1].split("</dialog>", 1)[0]
    assert 'id="fsClear"' in foot and 'id="fsShow"' in foot and 'id="fsClose"' in foot


def test_categories_can_be_picked_together():
    sheet = _fn("drawFilterSheet")
    assert "PF.cats.concat([c.id])" in sheet and "PF.cats.filter(function (x) { return x !== c.id; })" in sheet
    r = _fn("renderPurchases")
    assert "if (cats.length && !cats.some(function (id) { return inCat(tx, id); })) return false;" in r
    # the total counts only the picked categories' share of a split purchase
    assert "spend = cats.length ? catsSpend(tx, cats) : spendOf(tx);" in r


def test_each_filter_on_is_a_chip_with_an_x_and_there_is_clear_all():
    chips = _fn("drawChips")
    assert "offChip('Sort: '" in chips
    assert "PF.cats.forEach(function (id) { box.appendChild(offChip(catName(id), id," in chips
    assert "offChip(acctFilterName(PF.acct), null" in chips
    assert "if (n) box.appendChild(h('button', { 'class': 'linkbtn small chips-clear', type: 'button', text: 'Clear all', onclick: pfClear }));" in chips
    assert "'aria-label': 'Remove ' + text" in _fn("offChip")


def test_seven_days_and_refunds_stay_one_tap_when_nothing_is_on():
    chips = _fn("drawChips")
    assert "if (PF.show === 'all' && !PF.cats.length && PF.acct === 'all') {" in chips
    assert "['week', '7 days', null, 'Last 7 days']" in chips and "['refunds', 'Refunds']" in chips


def test_view_is_remembered_per_person_on_this_device():
    assert "'budget.purchView.' + ((SESSION && SESSION.user && SESSION.user.id) || '')" in _fn("pfKey")
    assert "remember(pfKey(), JSON.stringify(PF));" in _fn("pfSave")
    load = _fn("pfLoad")
    assert "PF_SORTS.some(function (s) { return s[0] === v.sort; })" in load   # anything odd falls back
    assert "SESSION = sess; PF_READ = false;" in JS   # a different person signing in gets their own
    tidy = _fn("pfTidy")
    assert "PF.cats = PF.cats.filter(function (id) { return S.catMap[id]; });" in tidy


def test_card_or_account_filter_and_sort():
    m = _fn("acctMatch")
    assert "if (f === 'all') return true;" in m and "isCard(a) === (f === 'cards')" in m
    assert "if (!acctMatch(tx, PF.acct)) return false;" in _fn("renderPurchases")
    assert "var cardF = PF.acct, byMonth = {};" in _fn("drawOtherMonths")
    assert "case 'card': return (acct(a) - acct(b)) || -cmpDate(a, b);" in _fn("sorted")
    r = _fn("renderPurchases")
    assert "if (byAcct && tx.account_id !== group)" in r and "if ((byDate || byAcct) && spend)" in r


def test_select_bar_sticks_to_the_bottom_above_the_tab_bar():
    assert HTML.index('id="pickBar"') > HTML.index('id="purchBody"')   # after the list, so it can stick to the bottom
    assert ".pick-bar{position:sticky;bottom:8px;" in CSS
    assert "@media (max-width:680px){.pick-bar{bottom:calc(96px + env(safe-area-inset-bottom))}}" in CSS


def test_phone_button_keeps_room_for_the_search():
    assert "@media (max-width:480px){.fs-label{position:absolute;" in CSS
    assert "#pChips{flex-wrap:wrap;" in CSS
