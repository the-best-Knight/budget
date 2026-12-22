"""The email setup form in Settings explains itself."""


def test_email_setup_screen_explains_itself():
    """Plain numbered steps with links to the right page, and a How does this work? card.
    Links open in a new tab without handing this page to the mail provider."""
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app/static/js/10-settings-and-people.js").read_text()
    assert "How does this work?" in js
    for page in ("myaccount.google.com/apppasswords", "account.apple.com", "login.yahoo.com/account/security"):
        assert page in js
    assert "rel: 'noopener noreferrer'" in js
    assert "not your Gmail password" in js


def test_other_has_an_optional_username():
    from pathlib import Path
    js = (Path(__file__).resolve().parent.parent / "app/static/js/10-settings-and-people.js").read_text()
    other = js.split("if (MAIL_PROVIDER === 'other') {", 1)[1].split("}\n      var url", 1)[0]
    assert "'mail-user', 'Username (optional)'" in other and js.count("'mail-user', 'Username") == 1
    assert "Blank uses the email address." in other
