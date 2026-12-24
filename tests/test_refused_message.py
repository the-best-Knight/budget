"""When the server turns a change down, the message has to stay up. Reloading the page's data clears
the banner, so a handler that shows the error and calls load() itself loses the message."""
import re
from pathlib import Path

JS = Path(__file__).parent.parent / "app" / "static" / "js"


def test_the_message_goes_back_up_after_the_reload():
    base = (JS / "01-base.js").read_text()
    assert "$('banner').hidden = true; render();" in base   # loading clears it, which is why refused() exists
    assert "return load().then(function () { if ($('banner').hidden) showError(e); });" in base


def test_every_refused_change_uses_it():
    by_hand = re.compile(r"\.catch\(function \((\w+)\) \{ (?:showError\(\1\); load\(\)|load\(\); showError\(\1\))")
    bad = [f"{p.name}:{n}" for p in sorted(JS.glob("*.js"))
           for n, line in enumerate(p.read_text().splitlines(), 1) if by_hand.search(line)]
    assert not bad, f"Use .catch(refused) here, or the message vanishes: {bad}"
