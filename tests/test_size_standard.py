"""Sizes come from one standard (docs/size-standard.md), so pages don't drift apart again."""
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
CSS = (ROOT / "app" / "static" / "app.css").read_text()

# The few sizes left alone on purpose: fluid hero numbers, relative code text, the large-text setting
ALLOWED_FONT = {".68rem", ".85em", "112.5%", "inherit"}
ALLOWED_HEIGHT = {"0", "1.4em", "1.6em", "28px", "32px", "34px", "54px", "56px", "58px", "60px", "68px", "76px", "98px", "480px"}


def test_the_standard_is_defined_once():
    for v in ("--fs-xs:.75rem", "--fs-sm:.875rem", "--fs-md:1rem", "--fs-lg:1.125rem", "--fs-xl:1.25rem",
              "--fs-2xl:1.5rem", "--fs-3xl:2.125rem", "--ctl:var(--tap)", "--ctl-sm:40px", "--ctl-lg:52px",
              "--r-sm:10px", "--r-md:16px", "--r-lg:24px", "--r-pill:999px"):
        assert CSS.count(v) == 1, v


def test_font_sizes_use_the_standard():
    odd = {v for v in re.findall(r"font-size:([^;}]+)", CSS) if not v.startswith(("var(--", "clamp("))} - ALLOWED_FONT
    assert not odd, odd


def test_control_heights_use_the_standard():
    odd = {v for v in re.findall(r"min-height:([^;}]+)", CSS) if not v.startswith("var(--")} - ALLOWED_HEIGHT
    assert not odd, odd


def test_corners_use_the_standard():
    odd = {v for v in re.findall(r"border-radius:([^;}]+)", CSS)
           if not v.startswith("var(--") and v not in ("50%", "0", "inherit", "2px", "4px", "6px") and " " not in v}
    assert not odd, odd


def test_nothing_readable_is_under_14px():
    # 12px is only for labels; the rest of the old 11 to 13px text moved up to 14px
    for sel in (".tx-sub", ".cat-banner-txt small", ".ch-name"):
        rule = re.search(re.escape(sel) + r"\{[^}]*\}", CSS).group(0)
        assert "font-size:var(--fs-sm)" in rule, sel


def test_documented():
    doc = (ROOT / "docs" / "size-standard.md").read_text()
    assert "--fs-md" in doc and "--ctl-sm" in doc and "--r-md" in doc
    assert "docs/size-standard.md" in (ROOT / "CLAUDE.md").read_text()
