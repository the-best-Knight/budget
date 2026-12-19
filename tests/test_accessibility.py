"""Fixes from an axe-core WCAG 2.2 AA pass (every screen, light and dark, phone and desktop).
These guard the two that failed so they don't come back."""
import re
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "app" / "static"


def test_report_bars_are_named_by_what_they_show():
    js = (STATIC / "js" / "07-plan.js").read_text()
    assert "'aria-label': monthName(m.month, 'short') + ': '" in js   # WCAG 2.5.3: the name starts with the visible month
    assert "'class': 'rep-val money', 'aria-hidden': 'true'" in js
    assert "'class': 'rep-over money', 'aria-hidden': 'true'" in js


def test_profile_button_keeps_its_name_on_phones():
    css = (STATIC / "app.css").read_text()
    assert not re.search(r"\.profile-btn \.who\{display:none", css)   # display:none removes it for screen readers too
    assert "clip:rect(0 0 0 0)" in css
