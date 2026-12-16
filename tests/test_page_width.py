"""Wide screens: one page width for every tab, so the header stays put when you switch tabs."""
import re
from pathlib import Path

CSS = (Path(__file__).parent.parent / "app" / "static" / "app.css").read_text()


def test_wrap_widens_on_wide_screens():
    assert ".wrap{max-width:1120px;" in CSS
    assert re.search(r"@media \(min-width:1440px\)\{\.wrap\{max-width:1640px\}\}", CSS)


def test_overview_has_no_cap_of_its_own_on_wide_screens():
    assert "#view-overview{max-width:1600px" not in CSS
    assert "#view-overview{max-width:none;columns:2" in CSS
