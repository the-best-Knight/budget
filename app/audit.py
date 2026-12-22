"""The security log: who changed what about accounts and the server, and when. Readable by the
server's admin in Settings. It records the action and the person, never what was typed, so
passwords, codes, tokens, keys and the mail password can't end up in it."""
import re
import time

from . import db, mail

KEEP_DAYS = 365

# (method, path, what happened). {target} is the person the path points at.
_EVENTS = [
    ("POST", r"/api/setup", "Set up the server"),
    ("POST", r"/api/password", "Changed their password"),
    ("POST", r"/api/password/reset", "Reset a password with an email link"),
    ("PUT", r"/api/me/email", "Changed their email address"),
    ("POST", r"/api/me/email/confirm", "Confirmed their email address"),
    ("POST", r"/api/me/two-step/confirm", "Turned on two-step sign-in"),
    ("POST", r"/api/me/two-step/off", "Turned off two-step sign-in"),
    ("POST", r"/api/me/two-step/codes", "Made new backup codes"),
    ("POST", r"/api/me/passkeys", "Added a passkey"),
    ("DELETE", r"/api/me/passkeys/\d+", "Removed a passkey"),
    ("POST", r"/api/me/delete", "Deleted their account"),
    ("PUT", r"/api/admin/email", "Changed the email settings"),
    ("DELETE", r"/api/admin/email", "Turned off email"),
    ("PUT", r"/api/admin/app-url", "Changed the app address"),
    ("DELETE", r"/api/admin/backups/plain", "Removed unencrypted backup copies"),
    ("POST", r"/api/admin/invites", "Made an invite link"),
    ("DELETE", r"/api/admin/invites/\d+", "Cancelled an invite link"),
    ("POST", r"/api/invite/accept", "Joined with an invite link"),
    ("POST", r"/api/admin/users", "Added a person"),
    ("PUT", r"/api/admin/users/(\d+)/role", "Changed {target}'s access"),
    ("PUT", r"/api/admin/users/(\d+)/password", "Reset {target}'s password"),
    ("POST", r"/api/admin/users/(\d+)/unlock", "Unlocked {target}"),
    ("POST", r"/api/admin/users/(\d+)/two-step-off", "Turned off two-step sign-in for {target}"),
    ("DELETE", r"/api/admin/users/(\d+)", "Removed {target}"),
]
_COMPILED = [(m, re.compile(p + r"/?"), text) for m, p, text in _EVENTS]
# Paths after which someone may have become an admin.
_ADMIN_PATHS = re.compile(r"/api/(admin/users(/\d+/role)?|invite/accept|setup)/?")


def match(method, path):
    """(what happened, the user id in the path or None), or None for anything not logged."""
    for m, rx, text in _COMPILED:
        hit = rx.fullmatch(path)
        if m == method and hit:
            return text, int(hit.group(1)) if hit.groups() else None
    return None


def may_make_admin(method, path):
    return method in ("POST", "PUT") and _ADMIN_PATHS.fullmatch(path) is not None


def username(conn, user_id):
    row = conn.execute("SELECT username FROM users WHERE id = ?", (user_id,)).fetchone()
    return row["username"] if row else None


def admin_ids(conn):
    return {r[0] for r in conn.execute("SELECT id FROM users WHERE is_admin = 1")}


def record(conn, actor, event, ip=""):
    now = int(time.time())
    conn.execute("INSERT INTO security_events (at, actor, event, ip) VALUES (?, ?, ?, ?)", (now, actor or "", event, ip or ""))
    conn.execute("DELETE FROM security_events WHERE at < ?", (now - KEEP_DAYS * 86400,))
    conn.commit()


def recent(conn, limit=200):
    return [dict(r) for r in conn.execute("SELECT at, actor, event, ip FROM security_events ORDER BY id DESC LIMIT ?", (limit,))]


NOTICE_DAYS, NOTICE_MAX = 90, 50


def notify(conn, user_id, title, body):
    """Put a security alert in someone's in-app notices. Email is optional, so this is how alerts
    always reach people: they see it the next time they open the app. Old ones are trimmed."""
    now = int(time.time())
    conn.execute("INSERT INTO notices (user_id, at, title, body) VALUES (?, ?, ?, ?)", (user_id, now, title, body))
    conn.execute("DELETE FROM notices WHERE user_id = ? AND (at < ? OR id NOT IN "
                 "(SELECT id FROM notices WHERE user_id = ? ORDER BY id DESC LIMIT ?))",
                 (user_id, now - NOTICE_DAYS * 86400, user_id, NOTICE_MAX))
    conn.commit()


def unseen(conn, user_id, limit=10):
    return [dict(r) for r in conn.execute("SELECT id, at, title, body FROM notices WHERE user_id = ? AND seen = 0 "
                                          "ORDER BY id DESC LIMIT ?", (user_id, limit))]


def tell_server_admins(conn, subject, body):
    """Tell whoever runs the server: in the app always, and by email too if it's on and they confirmed an address."""
    for r in conn.execute("SELECT id, email, email_ok FROM users WHERE server_admin = 1").fetchall():
        notify(conn, r["id"], subject, body)
        if r["email"] and r["email_ok"]:
            mail.send(r["email"], subject, body, after="The security log is in Settings, under Your data.", why="You got this because you run this budget app's server.")


def new_admins(conn, before, actor, ip):
    """Log and report everyone who's an admin now but wasn't before this request."""
    for uid in sorted(admin_ids(conn) - before):
        name = username(conn, uid)
        record(conn, actor, f"{name} became an admin", ip)
        tell_server_admins(conn, f"{name} is now an admin of your budget server",
                           f"{name} became an admin" + (f" (done by {actor})" if actor and actor != name else "") + ". "
                           "If you didn't expect this, check Settings > Manage users.")


def backup_failed(error):
    """Called by the daily backup loop. The error is the exception's type only: no paths or data."""
    conn = db.connect()
    try:
        record(conn, "", f"The daily backup failed ({type(error).__name__})")
        tell_server_admins(conn, "Your budget backup failed",
                           "Today's automatic backup didn't work. Check the backups folder has room and the app can write to it. "
                           "The container's log has the details.")
    finally:
        conn.close()
