"""The chart slider: its slides share one row, so one chart left at its placeholder size makes a gap under the rest."""
import re
from pathlib import Path

STATIC = Path(__file__).parent.parent / "app" / "static"
JS = (STATIC / "js" / "02-hero-charts.js").read_text()
SLIDER = re.search(r'id="heroSlides".*?class="slide-nav"', (STATIC / "index.html").read_text(), re.S).group(0)


def test_every_chart_in_the_slider_is_sized_before_any_is_drawn():
    assert SLIDER.count("<svg") == 4
    assert "$('heroSlides').querySelectorAll('svg'), chartSize)" in JS   # all of them, not a list to keep up to date
    draws = [m.start() for m in re.finditer(r"drawChart\((?:t|S\.overview)\);", JS)]
    assert len(draws) == 2   # new numbers, and a new width
    assert all(JS[:at].endswith("sizeCharts(); ") for at in draws)


def test_no_chart_sets_its_own_size():
    assert JS.count("setAttribute('viewBox'") == 1
