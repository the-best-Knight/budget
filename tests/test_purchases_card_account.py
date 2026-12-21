"""Purchases can be sorted and filtered by card or by account.

The page has no browser test runner, so these read the script and markup the browser gets,
the same way test_category_to_purchases does.
"""
import re
from pathlib import Path

from app import main

STATIC = Path(__file__).parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text()
JS = main.APP_JS


def _fn(name):
    m = re.search(r"\n  function %s\(.*?\n  \}\n" % name, JS, re.S)
    assert m, name
    return m.group(0)


def test_sort_and_filter_say_card_or_account():
    assert '<option value="card">Card or account</option>' in HTML
    assert '<label for="cardFilter">Card or account</label>' in HTML
    assert "'All cards'" not in _fn("renderForms")   # the old cards-only list is gone
    assert "fillAcctFilter();" in _fn("renderForms")


def test_filter_lists_cards_and_accounts_in_groups():
    f = _fn("fillAcctFilter")
    assert "opt('all', 'All cards and accounts')" in f
    assert "opt('cards', 'All cards')" in f and "opt('accounts', 'All accounts')" in f
    assert "h('optgroup', { label: g[0] })" in f
    assert "[['Cards', cards], ['Accounts', others]]" in f
    # a choice that no longer exists falls back to all
    assert "if (sel.selectedIndex < 0) sel.value = 'all';" in f


def test_filter_matches_one_account_or_every_card_or_every_account():
    m = _fn("acctMatch")
    assert "if (f === 'all') return true;" in m
    assert "isCard(a) === (f === 'cards')" in m
    assert "String(tx.account_id) === f" in m
    assert "return a.kind === 'credit';" in _fn("isCard")
    # this month's list and the other-months search both use it
    assert "if (!acctMatch(tx, cardF)) return false;" in _fn("renderPurchases")
    assert "!acctMatch(tx, cardF)" in _fn("drawOtherMonths")


def test_sort_puts_cards_first_with_a_heading_and_total_for_each():
    s = _fn("sorted")
    assert "case 'card': return (acct(a) - acct(b)) || -cmpDate(a, b);" in s
    assert "(isCard(a) ? 0 : 1e5) + S.accounts.indexOf(a)" in _fn("acctRank")
    r = _fn("renderPurchases")
    assert "byAcct = mode === 'card'" in r
    assert "if (byAcct && tx.account_id !== group)" in r
    assert "if ((byDate || byAcct) && spend)" in r


def test_picked_card_or_account_shows_as_a_chip_that_clears_it():
    c = _fn("drawChips")
    assert "ab.id = 'pAcctChip';" in c
    assert "$('cardFilter').value = 'all'; renderPurchases();" in c
    assert "'Showing only ' + acctFilterName(af)" in c   # a full name for screen readers


def test_on_a_phone_the_picked_card_goes_on_its_own_line():
    css = (STATIC / "app.css").read_text()
    phone = css[css.index("@media (max-width:480px){\n  #pChips{flex-wrap:nowrap"):]
    phone = phone[:phone.index("\n}")]
    assert "#pChips:has(#pAcctChip){flex-wrap:wrap}" in phone
