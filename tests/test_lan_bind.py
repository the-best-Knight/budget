"""LAN_BIND stays opt-in: the default compose file still listens on every address, and
.env.example explains the HTTPS-only choice and its trade-off."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_default_is_unchanged_for_other_self_hosters():
    assert '"${LAN_BIND:-0.0.0.0}:${LAN_PORT:-8000}:8000"' in (ROOT / "compose.yaml").read_text()


def test_the_https_only_choice_is_documented():
    env = (ROOT / ".env.example").read_text()
    assert "127.0.0.1" in env and "unencrypted" in env and "tailscale serve" in env
    assert "LAN_BIND=127.0.0.1" in (ROOT / "README.md").read_text()
