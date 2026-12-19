"""Purchases chips on a phone: All, Last 7 days, Refunds and one Category chip that opens a picker sheet.
The row wraps instead of scrolling sideways, so nothing is cut off at 375px."""
import re
from pathlib import Path

from app import main

STATIC = Path(__file__).parent.parent / "app" / "static"
CSS = (STATIC / "app.css").read_text()
HTML = (STATIC / "index.html").read_text()
JS = main.APP_JS


def _fn(name):
    m = re.search(r"\n  function %s\(.*?\n  \}\n" % name, JS, re.S)
    assert m, name
    return m.group(0)


def test_row_has_three_chips_and_one_category_chip():
    draw = _fn("drawChips")
    assert "[['all', 'All']]" in draw and "['week', '7 days', null, 'Last 7 days']" in draw and "'Refunds'" in draw
    assert "S.categories.forEach" not in draw            # no chip per category in the row any more
    assert "'Category'" in draw and "openCatSheet" in draw and "aria-haspopup" in draw
    assert "catName(picked[2])" in draw                  # the chip shows the picked name, with its dot via chipBtn


def test_needs_a_category_moved_into_the_sheet():
    assert "'Needs a category ('" in _fn("catChoices")
    assert "'Needs a category ('" not in _fn("drawChips")


def test_category_sheet_reuses_the_sheet_pattern():
    sheet = HTML.split('id="catSheet"', 1)[1].split("</dialog>", 1)[0]
    assert 'class="panel quick"' in sheet and 'id="catClose"' in sheet and 'id="catRoot"' in sheet
    assert "'All categories'" in _fn("openCatSheet") and "showModal()" in _fn("openCatSheet")


def test_row_wraps_instead_of_scrolling():
    assert "#pChips,.cat-pick{flex-wrap:wrap;overflow:visible;scroll-snap-type:none}" in CSS
    assert "#pChips .chip,.cat-pick .chip{max-width:100%;white-space:normal;" in CSS


def test_phone_row_stays_on_one_line():
    phone = CSS.split("@media (max-width:480px){\n  #pChips{flex-wrap:nowrap;gap:6px}", 1)
    assert len(phone) == 2
    rule = phone[1].split("\n}", 1)[0]
    assert "#pChips .chip{padding:8px 12px;white-space:nowrap}" in rule
    assert "#pCatChip .chip-txt{min-width:0;overflow:hidden;text-overflow:ellipsis}" in rule


def test_short_label_keeps_the_full_name_for_screen_readers():
    btn = _fn("chipBtn")
    assert "if (c[3]) b.setAttribute('aria-label', c[3]);" in btn
