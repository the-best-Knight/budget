"""Small design fixes: buttons, focus rings, phone screens, wording and shadows.

The page has no browser test runner, so these read the styles, page and script the browser gets,
the same way test_category_to_purchases does.
"""
import re
from pathlib import Path

from app import main

STATIC = Path(__file__).parent.parent / "app" / "static"
CSS = (STATIC / "app.css").read_text()
HTML = (STATIC / "index.html").read_text()
JS = main.APP_JS


def _fn(name):
    """The body of one function in the script, up to the next function at the same indent."""
    m = re.search(r"\n  function %s\(.*?\n  \}\n" % name, JS, re.S)
    assert m, name
    return m.group(0)


def _rule(selector):
    """The declarations of the first rule that starts with this exact selector."""
    m = re.search(r"(?:^|[}\s])%s\{([^}]*)\}" % re.escape(selector), CSS)
    assert m, selector
    return m.group(1)


def test_button_words_stay_on_one_line():
    assert "white-space:nowrap" in _rule(".btn")
    # rows of buttons wrap as whole buttons instead of squeezing the words
    for row in (".tx-actions", ".split-actions", ".pay-choice", ".form-actions"):
        assert re.search(re.escape(row) + r"\{[^}]*flex-wrap:wrap", CSS), row


def test_focus_rings_are_never_turned_off():
    assert "outline:0" not in _rule("input.pay-input:focus")
    assert "outline:none" not in CSS.split(".cat-top input[type=text]:focus{", 1)[1].split("}", 1)[0]
    # rows that scroll sideways leave room so the ring isn't cut off
    assert "scroll-padding-inline:4px" in _rule(".chips")
    assert "scroll-padding-inline:4px" in _rule(".ov-pills")


def test_long_words_wrap_on_phones():
    assert "overflow-wrap:break-word" in _rule("body")


def test_full_height_sheets_use_the_small_phone_height():
    # vh first for older browsers, then svh so Safari's address bar never hides the bottom
    assert "max-height:calc(100vh - 32px);max-height:calc(100svh - 32px)" in CSS
    assert "94svh" in CSS and "62svh" in CSS


def test_numbers_people_copy_show_a_slashed_zero():
    for sel in ("#inv-link", ".backup-codes", ".ts-key", ".cmd code"):
        assert "slashed-zero" in _rule(sel), sel


def test_a_month_so_far_fades_as_one_piece():
    assert ".rep-stack.partial{opacity:.55}" in CSS
    assert ".rep-bar.partial" not in CSS
    chart = _fn("drawChart12")
    assert "'rep-stack' + (m.partial ? ' partial' : '')" in chart
    after = chart.split("var stack", 1)[1].split("\n", 1)[1]
    assert "m.partial" not in after   # no single bar fades on its own


def test_the_chosen_overview_pill_does_not_shift():
    for name in ("Spending", "Coming up", "Cards", "Savings"):
        assert '<span class="ov-pill-txt" data-label="%s">%s</span>' % (name, name) in HTML
    after = _rule(".ov-pill-txt::after")
    assert "content:attr(data-label)" in after and "font-weight:600" in after and "visibility:hidden" in after


def test_urgent_things_are_said_in_words_not_only_in_color():
    assert "'Over budget in ' : 'Left to spend in '" in _fn("renderHero")
    assert "'Past due, not paid yet'" in _fn("renderBills")
    assert "' over'" in _fn("drawCategoryTrends")


def test_colored_shadows_take_the_color_they_sit_on():
    ring = CSS.split(".hero-ring .ring-fg{--ring-shade:", 1)[1].split("}", 1)[0]
    assert "var(--ring)" in ring and "drop-shadow" in ring and "rgb(0 0 0" not in ring
    assert "--ring:var(--bad)" in _rule(".hero-ring.over")


def test_small_text_is_not_thin():
    assert "font-weight:600" in _rule(".feed-dow")
    assert "font-weight:600" in _rule(".rep-tag-l")
    assert "Georgia" not in CSS   # the info mark uses the app's own font
