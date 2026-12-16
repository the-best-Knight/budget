"""The balance card (ring and Left to spend) lives in the Overview grid, so it shows only on Overview."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"
HTML = (STATIC / "index.html").read_text()
CSS = (STATIC / "app.css").read_text()


def test_balance_card_is_inside_overview():
    overview = HTML.split('id="view-overview"', 1)[1].split('id="view-purchases"', 1)[0]
    assert 'id="hero"' in overview
    assert HTML.count('id="hero"') == 1


def test_page_heading_stays_outside_overview():
    before_tabs = HTML.split('id="appView"', 1)[1].split('class="tabbar"', 1)[0]
    assert '<h1 class="sr-only">Budget</h1>' in before_tabs


def test_balance_card_spans_the_top_of_the_columns():
    assert "#view-overview .hero{column-span:all;margin:0 0 16px}" in CSS


def test_overview_cards_balance_into_columns_without_holes():
    assert "#view-overview{max-width:none;columns:2;column-gap:16px}" in CSS
    assert "#view-overview .ov-pane{margin:0 0 16px;min-width:0;break-inside:avoid}" in CSS
    assert "columns:3" not in CSS                       # a third column sat empty beside a long Spending list
    assert "grid-template-areas:\"bal" not in CSS        # no fixed places that leave a gap beside a tall card


def test_owe_comes_before_coming_up_so_either_can_be_the_tall_one():
    order = [m for m in ("ov-spending", "ov-savings", "ov-cards", "ov-coming")]
    spots = [HTML.index('id="%s" role="tabpanel"' % i) for i in order]
    assert spots == sorted(spots)
