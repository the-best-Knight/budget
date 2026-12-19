"""Every Overview category card is the same height: the amount stays on one line on the right and a
long name ends in an ellipsis instead of wrapping."""
from pathlib import Path

CSS = (Path(__file__).parent.parent / "app" / "static" / "app.css").read_text()
JS = (Path(__file__).parent.parent / "app" / "static" / "js" / "03-overview.js").read_text()


def test_amount_never_wraps_and_keeps_its_width():
    assert ".cat-amt{color:var(--muted);font-size:var(--fs-md);flex:none;white-space:nowrap}" in CSS


def test_long_name_shortens_on_one_line():
    assert ".cat-name{font-weight:600;flex:1 1 auto;min-width:0;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}" in CSS
    assert ".cat-name .cat-go{max-width:100%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}" in CSS
    assert "h('span', { 'class': 'cat-name', title: name }" in JS     # the full name on hover
