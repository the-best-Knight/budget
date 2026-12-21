"""Reports says Card or account, the same words Purchases uses, since its split covers checking and cash too."""
from pathlib import Path

HTML = (Path(__file__).parent.parent / "app" / "static" / "index.html").read_text()


def test_reports_toggle_says_card_or_account():
    mode = HTML.split('id="repMode"', 1)[1].split("</div>", 1)[0]
    assert '>Total</button>' in mode and '>Card or account</button>' in mode
    assert "By card" not in HTML
