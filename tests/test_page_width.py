"""Wide screens: one page width for every tab, so the header stays put when you switch tabs."""
import re
from pathlib import Path

CSS = (Path(__file__).parent.parent / "app" / "static" / "app.css").read_text()


def test_wrap_widens_on_wide_screens():
    assert ".wrap{max-width:1120px;" in CSS
    assert re.search(r"@media \(min-width:1440px\)\{\.wrap\{max-width:1640px\}\}", CSS)


def test_overview_has_no_cap_of_its_own_on_wide_screens():
    wide = CSS.split("@media (min-width:1440px){\n  #view-overview{", 1)[1].split("}", 1)[0]
    assert "max-width" not in wide
