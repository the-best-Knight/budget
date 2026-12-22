"""The balance card (ring and Safe to spend) lives in the Overview grid, so it shows only on Overview."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text()
CSS = (STATIC / "app.css").read_text()


def test_balance_card_is_inside_overview():
    overview = HTML.split('id="view-overview"', 1)[1].split('id="view-purchases"', 1)[0]
    assert 'id="hero"' in overview
    assert HTML.count('id="hero"') == 1


# Ian, on Left to spend above Safe to spend: "Isn't this just the same thing, I like the smaller one tho,
# it should be the smaller one with the circle".
def test_there_is_one_balance_card_with_the_ring_in_it():
    card = HTML.split('id="hero"', 1)[1].split("</section>", 1)[0]
    for i in ("heroRing", "heroLabel", "heroLeft", "heroSub", "heroPace", "heroMonth", "safeBtn", "safeLines"):
        assert 'id="%s"' % i in card and HTML.count('id="%s"' % i) == 1
    assert 'id="safe"' not in HTML                       # the second card is gone
    assert ".hero{" not in CSS and ".hero-number" not in CSS


def test_the_month_number_shows_when_it_differs_from_safe_to_spend():
    js = (STATIC / "js" / "02-hero-charts.js").read_text()
    assert "!v || v.amount === t.left ? ''" in js        # payday mid-month: "$600.00 left for December"
    assert "money(t.left) + ' left for ' + name" in js


def test_hidden_amounts_show_on_a_tap():
    js = (STATIC / "js" / "13-login-and-start.js").read_text()
    assert "closest('.safe-number," in js and ",.safe-sub," in js


def test_page_heading_stays_outside_overview():
    before_tabs = HTML.split('id="appView"', 1)[1].split('class="tabbar"', 1)[0]
    assert '<h1 class="sr-only">Budget</h1>' in before_tabs


def test_balance_card_spans_the_top_of_the_columns():
    assert "#view-overview .safe{column-span:all;margin:0 0 16px}" in CSS


def test_overview_cards_balance_into_columns_without_holes():
    assert "#view-overview{max-width:none;columns:2;column-gap:16px}" in CSS
    assert "#view-overview .ov-pane{margin:0 0 16px;min-width:0;break-inside:avoid}" in CSS
    assert "columns:3" not in CSS                       # a third column sat empty beside a long Spending list
    assert "grid-template-areas:\"bal" not in CSS        # no fixed places that leave a gap beside a tall card


def test_owe_comes_before_coming_up_so_either_can_be_the_tall_one():
    order = [m for m in ("ov-spending", "ov-savings", "ov-cards", "ov-coming")]
    spots = [HTML.index('id="%s" role="tabpanel"' % i) for i in order]
    assert spots == sorted(spots)
