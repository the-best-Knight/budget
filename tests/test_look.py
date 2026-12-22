import re
import sqlite3
from pathlib import Path

import pytest

from app import db, main

STATIC = Path(__file__).parent.parent / "app" / "static"
CSS = (STATIC / "app.css").read_text()
JS = main.APP_JS   # the script as the browser gets it: static/js joined in order


# ---------- saving settings ----------
def test_defaults_then_save(client):
    # a brand new account hasn't seen the welcome receipt yet
    assert client.get("/api/session").json()["user"]["prefs"] == {**main.DEFAULT_PREFS, "welcomed": False}
    new = {"theme": "dark", "accent": "green", "text": "large", "name": "  Ian   K ", "icon": "purple"}
    r = client.put("/api/me/prefs", json=new)
    assert r.status_code == 200
    assert client.get("/api/session").json()["user"]["prefs"] == {**main.DEFAULT_PREFS, **new, "name": "Ian K"}


@pytest.mark.parametrize("bad", [
    {"accent": "#ffffff"}, {"accent": "neon"}, {"theme": "invisible"}, {"text": "tiny"},
    {"icon": "#ff0000"}, {"name": "x" * 41}, {"surface": "lava"}, {"density": "tiny"}, {"start": "setup"}, {"card": -1},
])
def test_only_fixed_choices_are_accepted(client, bad):
    assert client.put("/api/me/prefs", json={**main.DEFAULT_PREFS, **bad}).status_code == 422


def test_unreadable_saved_prefs_fall_back_to_default(client):
    conn = db.connect()
    conn.execute("UPDATE users SET prefs = ?", ('{"accent": "#000000", "theme": "dark"',))  # broken JSON
    conn.commit()
    conn.close()
    assert client.get("/api/session").json()["user"]["prefs"] == main.DEFAULT_PREFS


def test_prefs_are_per_user(client):
    client.post("/api/admin/users", json={"username": "partner", "password": "correct horse battery", "household": "Home"})
    client.put("/api/me/prefs", json={"theme": "dark", "accent": "pink", "text": "normal"})
    client.post("/api/logout", json={})
    client.post("/api/login", json={"username": "partner", "password": "correct horse battery"})
    assert client.get("/api/session").json()["user"]["prefs"]["accent"] == "green"


# ---------- schema migration ----------
def test_version_1_database_gets_prefs_column(tmp_path):
    path = str(tmp_path / "old.db")
    old = sqlite3.connect(path)
    old.executescript("""
        CREATE TABLE households (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE);
        CREATE TABLE users (id INTEGER PRIMARY KEY, username TEXT NOT NULL UNIQUE COLLATE NOCASE,
          household_id INTEGER NOT NULL, password_hash TEXT, is_admin INTEGER NOT NULL DEFAULT 0,
          created_at TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO households (name) VALUES ('Home');
        INSERT INTO users (username, household_id) VALUES ('old', 1);
        PRAGMA user_version = 1;
    """)
    old.close()
    conn = db.init(path)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == db.SCHEMA_VERSION
    assert conn.execute("SELECT prefs FROM users WHERE username = 'old'").fetchone()[0] == "{}"
    db.init(path)  # running it again is harmless


# ---------- every accent stays readable ----------
def _lum(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def contrast(a, b):
    hi, lo = sorted([_lum(a), _lum(b)], reverse=True)
    return (hi + 0.05) / (lo + 0.05)


def _tokens(block):
    return dict(re.findall(r"--([a-z0-9-]+):\s*(#[0-9A-Fa-f]{6})", block))


def accent_sets():
    """(name, mode, tokens) for the default blue and every preset, light and dark."""
    light_base = _tokens(CSS[:CSS.index("@media (prefers-color-scheme: dark)")])
    dark_base = {**light_base, **_tokens(re.search(r':root\[data-theme="dark"\]\{(.*?)\n\}', CSS, re.S).group(1))}
    out = [("blue", "light", light_base), ("blue", "dark", dark_base)]
    for name in main.ACCENTS[1:]:
        light = re.search(r':root\[data-accent="%s"\]\{(.*?)\}' % name, CSS).group(1)
        dark = re.search(r':root\[data-theme="dark"\]\[data-accent="%s"\]\{(.*?)\}' % name, CSS).group(1)
        out.append((name, "light", {**light_base, **_tokens(light)}))
        out.append((name, "dark", {**dark_base, **_tokens(dark)}))
    return out


@pytest.mark.parametrize("name,mode,t", accent_sets(), ids=lambda x: x if isinstance(x, str) else "")
def test_accent_contrast(name, mode, t):
    assert contrast(t["primary"], t["on-primary"]) >= 4.5      # button text
    assert contrast(t["primary"], t["bg"]) >= 4.5              # links, selected tab, logo on the page
    assert contrast(t["primary"], t["panel"]) >= 3.0           # bars and outlines on cards
    assert contrast(t["hero-accent"], t["pine"]) >= 4.5          # chart on the hero card
    assert contrast(t["ink"], t["bg"]) >= 7 and contrast(t["muted"], t["panel"]) >= 4.5


def test_every_accent_is_offered_in_the_page():
    for name in main.ACCENTS:
        assert f"'{name}'" in JS
    assert set(re.findall(r"data-accent=\"(\w+)\"", CSS)) == set(main.ACCENTS[1:])


def test_green_by_default_with_every_theme_offered():
    html = (STATIC / "index.html").read_text()
    assert '<html lang="en" data-accent="green">' in html        # no flash of blue before the script runs
    for theme in main.THEMES:
        assert f'<option value="{theme}">' in html
    assert "var LOOK_DEFAULT = { theme: 'system', accent: 'green'" in JS


def test_icons_are_served_where_phones_look(client):
    for path, kind in [("/apple-touch-icon.png", "image/png"), ("/apple-touch-icon-precomposed.png", "image/png"),
                       ("/favicon.ico", "image/x-icon"), ("/static/favicon-32.png", "image/png")]:
        r = client.get(path)
        assert r.status_code == 200 and r.headers["content-type"].startswith(kind), path


def test_page_and_scripts_are_rechecked_after_updates(client):
    for path in ("/", "/static/app.js", "/static/app.css", "/static/app.js?v=old123", "/static/og.jpg"):
        assert client.get(path).headers["cache-control"] == "no-cache", path
    assert client.get("/api/session").headers["cache-control"] == "no-store"


def test_this_builds_script_and_styles_are_kept(client):
    from app.main import BUILD
    page = client.get("/").text
    for path in ("/static/app.js", "/static/app.css", "/static/look.js"):
        assert f"{path}?v={BUILD}" in page, path   # the page links the cached address
        cc = client.get(f"{path}?v={BUILD}").headers["cache-control"]
        assert cc == "private, max-age=31536000, immutable", path   # private: never a shared cache
    assert client.get("/static/fonts/ibm-plex-sans-400.woff2").headers["cache-control"] == "private, max-age=2592000"
    assert client.get(f"/static/nope.js?v={BUILD}").headers["cache-control"] == "no-cache"   # errors aren't kept


def test_script_and_styles_are_compressed(client):
    r = client.get("/static/app.js", headers={"Accept-Encoding": "gzip"})
    assert r.headers.get("content-encoding") == "gzip"


# ---------- every stone background works with every accent, in light and dark ----------
def surface_sets():
    light_base = _tokens(CSS[:CSS.index("@media (prefers-color-scheme: dark)")])
    dark_base = {**light_base, **_tokens(re.search(r':root\[data-theme="dark"\]\{(.*?)\n\}', CSS, re.S).group(1))}
    out = []
    for surf in main.SURFACES:
        if surf == "classic":   # the original colors, at the top of the stylesheet
            sl, sd = {}, {}
        elif surf == "graphite":   # the default, now the Soft look
            sl = _tokens(re.search(r':root:not\(\[data-surface\]\)\{(.*?)\}', CSS, re.S).group(1))
            sd = _tokens(re.search(r':root\[data-theme="dark"\]:not\(\[data-surface\]\)\{(.*?)\}', CSS, re.S).group(1))
        else:
            sl = _tokens(re.search(r':root\[data-surface="%s"\]\{(.*?)\}' % surf, CSS).group(1))
            sd = _tokens(re.search(r':root\[data-theme="dark"\]\[data-surface="%s"\]\{(.*?)\}' % surf, CSS).group(1))
        for name in main.ACCENTS:
            if name == "blue":
                al, ad = {}, {}
            else:
                al = _tokens(re.search(r':root\[data-accent="%s"\]\{(.*?)\}' % name, CSS).group(1))
                ad = _tokens(re.search(r':root\[data-theme="dark"\]\[data-accent="%s"\]\{(.*?)\}' % name, CSS).group(1))
            out.append((surf, name, "light", {**light_base, **sl, **al}))
            out.append((surf, name, "dark", {**dark_base, **sd, **ad}))
    return out


@pytest.mark.parametrize("surf,name,mode,t", surface_sets(), ids=lambda x: x if isinstance(x, str) else "")
def test_surface_contrast(surf, name, mode, t):
    assert contrast(t["primary"], t["bg"]) >= 4.5          # links, selected tab, accent text on the page
    assert contrast(t["primary"], t["panel"]) >= 4.5       # the chart and accent text on cards
    assert contrast(t["ink"], t["bg"]) >= 7 and contrast(t["ink-2"], t["panel"]) >= 4.5 and contrast(t["muted"], t["panel"]) >= 4.5


def test_every_surface_has_both_modes():
    for surf in main.SURFACES[2:]:   # past the default and Classic, which have no attribute block of their own
        assert f':root[data-surface="{surf}"]' in CSS and f':root[data-theme="dark"][data-surface="{surf}"]' in CSS
        assert f"'{surf}'" in JS
    assert "'classic'" in JS and ':root[data-surface]:not([data-surface="classic"])' in CSS


def test_extra_tools_start_unset_and_save_a_list(client):
    p = client.get("/api/session").json()["user"]["prefs"]
    assert p["tools"] is None   # the app shows tools that already hold something
    p["tools"] = ["goals", "retire"]
    r = client.put("/api/me/prefs", json=p)
    assert r.status_code == 200 and r.json()["tools"] == ["goals", "retire"]
    assert client.get("/api/session").json()["user"]["prefs"]["tools"] == ["goals", "retire"]
    p["tools"] = ["stocks"]
    assert client.put("/api/me/prefs", json=p).status_code == 422


def test_classic_look_can_be_picked(client):
    """The old flat look stays available after the soft look became the default."""
    p = client.get("/api/session").json()["user"]["prefs"]
    assert p["surface"] == "graphite"   # the default's saved name, now drawn as the soft look
    p["surface"] = "classic"
    assert client.put("/api/me/prefs", json=p).status_code == 200
    assert client.get("/api/session").json()["user"]["prefs"]["surface"] == "classic"


def test_no_function_is_declared_twice():
    # The files are joined into one script, so a second `function x()` silently replaces the first.
    # That once hid the helper that saves the look on the device, and the sign-in page lost the theme.
    names = re.findall(r"^  function ([A-Za-z0-9_$]+)\(", JS, re.M)
    twice = sorted({n for n in names if names.count(n) > 1})
    assert twice == []


def test_the_look_is_saved_on_the_device_for_the_next_sign_in():
    # applyLook keeps a copy in localStorage, and look.js reads it before the page draws.
    body = re.search(r"function remember\(k, v\) \{(.*?)\n", JS).group(1)
    assert "localStorage.setItem(k, v)" in body
    assert "remember(LOOK_KEY, JSON.stringify(p))" in JS
    assert "localStorage.getItem('budget.look.v2')" in (Path(main.__file__).parent / "static" / "look.js").read_text()


def test_amber_shapes_are_not_brown():
    """Ian: "in light mode the 'yellow' is like a brown". Rings, bars and dots get a brighter amber than text."""
    css = (Path(__file__).parent.parent / "app/static/app.css").read_text()
    fills = re.findall(r"--warn-fill:#([0-9a-f]{6})", css)
    assert len(fills) == 3   # light, dark by the device, dark by choice
    for f in fills:
        r, g, b = (int(f[i:i + 2], 16) for i in (0, 2, 4))
        assert r > 200 and g > 130 and b < 100, f
    edge = re.search(r"--warn-edge:(#[0-9a-f]{6})", css).group(1)
    assert contrast(edge, "#d9d6d1") >= 3 and contrast(edge, "#" + fills[0]) >= 2.5   # the outline carries it on pale cards
    for shape in (".hero-ring.near .ring-fg{stroke:", ".cat.near .meter>span{background:", ".attn-dot.warn{background:"):
        assert shape + "var(--warn-fill)" in css


@pytest.mark.parametrize("surf,name,mode,t", [x for x in surface_sets() if x[1] == "green"], ids=lambda x: x if isinstance(x, str) else "")
def test_status_colors_read_on_every_background(surf, name, mode, t):
    """Good, warning and over-budget words, and the label on a red button, in light and dark."""
    for role in ("ok", "warn", "bad"):
        for on in ("panel", "cell", "bg"):
            assert contrast(t[role], t[on]) >= 4.5, (role, on, round(contrast(t[role], t[on]), 2))
    assert contrast(t["on-primary"], t["bad"]) >= 4.5


def test_each_status_color_keeps_one_meaning():
    """Amber is only for things to look at, and a budget on track is green whatever the accent."""
    assert ".feed-sub.f-bill{color:var(--warn)}" not in CSS
    assert "#catList .cat.ok .meter>span" in CSS and CSS.index("#catList .cat.ok .meter>span") > CSS.index(".meter>span{background:var(--primary)")


def test_emails_use_the_apps_cream_and_dark_cards():
    from app import mail
    page = mail._html("Hi", "Body", ("Open", "https://example.org"), "", "Why")
    light = _tokens(re.search(r':root:not\(\[data-surface\]\)\{(.*?)\}', CSS, re.S).group(1))
    dark = _tokens(re.search(r':root\[data-theme="dark"\]:not\(\[data-surface\]\)\{(.*?)\}', CSS, re.S).group(1))
    for t in (light, dark):
        assert t["bg"] in page and t["panel"] in page and t["ink"] in page and t["muted"] in page
