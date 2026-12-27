"""The accounts column, the ring by category and hidden amounts: what has to stay true when the layout changes."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"
CSS = (STATIC / "app.css").read_text()
HTML = (STATIC / "index.html").read_text()
JS = "\n".join(p.read_text() for p in sorted((STATIC / "js").glob("*.js")))
SIDE = (STATIC / "js" / "03b-side-and-overview.js").read_text()


def test_every_id_is_used_once():
    ids = re.findall(r'\sid="([^"]+)"', HTML)
    assert sorted(i for i in set(ids) if ids.count(i) > 1) == []


def test_the_overview_lists_move_to_the_column_and_back():
    # the same lists move, so paying a card or moving money works the same in both places
    for pane, box in [("ov-savings", "haveBox"), ("ov-cards", "oweBox"), ("ov-coming", "nextBox")]:
        assert f"['{pane}', '{box}']" in SIDE
        assert HTML.count(f'id="{pane}"') == 1 and HTML.count(f'id="{box}"') == 1
    assert "min-width:1180px" in SIDE and "@media (min-width:1180px)" in CSS   # one width, both places


def test_the_long_list_goes_last_so_the_columns_end_close_together():
    assert "x[0] === 'ov-coming' ? end.nextSibling : end" in SIDE


def test_the_new_parts_never_write_html():
    assert "innerHTML" not in SIDE


def test_every_place_an_amount_shows_can_be_hidden():
    rule = next(line for line in CSS.splitlines() if line.startswith("body.privacy:not(.revealed) :is(.safe-number"))
    for part in [".feed-amt", ".side-sum", ".ring-mid .num", ".ring-key .num", "#ovPaceCap", ".cat-foot", ".util-txt"]:
        assert part in rule
    assert "'ch-txt money' }, 'Budget ' + money(t.budget)" in JS


def test_motion_is_only_added_for_people_who_want_it():
    assert "@media (prefers-reduced-motion:no-preference){main>[role=tabpanel]:not([hidden]){animation:view-in" in CSS


def test_only_the_onest_font_ships():
    fonts = {p.name for p in (STATIC / "fonts").glob("*.woff2")}
    assert "onest.woff2" in fonts
    for name in fonts:
        assert name in CSS   # nothing left behind that no page uses


def test_the_menu_marker_does_not_depend_on_motion():
    # Reduce motion clears every scale, so a marker hidden only by its scale showed on every tab
    rule = re.search(r"\.tabbar \.tab::before\{[^}]*\}", CSS).group(0)
    assert "opacity:0" in rule
