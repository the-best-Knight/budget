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


def test_balance_card_spans_the_top_row_at_every_width():
    assert "#view-overview .hero{grid-area:bal;margin:0}" in CSS
    for row in ('"bal bal" "spend coming"', '"bal bal bal bal" "spend spend', '"bal bal bal bal bal bal" "spend spend spend'):
        assert row in CSS
