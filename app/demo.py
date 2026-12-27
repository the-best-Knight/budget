"""Demo mode (DEMO_MODE=1): a public try-it copy of the app with made-up data.

Every visitor gets their own household, seeded with about three months of sample data, and is
signed in to it. With DEMO_PASSWORD set, visitors first sign in with one shared demo login
(DEMO_USER, "user" by default) that can be published, so readers get in and bots and scanners
don't. Wrong tries count per device. Without it, visitors are signed in with no password. Each new
copy opens with a thank-you note and a short tour of the main parts (the page side, demo only). Nobody sees what anyone else typed. Copies are deleted after
24 hours, and there is a cap on how many exist at once. Email, sign-up, sign-in, passwords,
admin, backups, exports and imports are turned off. The demo refuses to start on a database
that has real accounts, so it can never be pointed at a real budget by mistake.
"""
import hmac
import json
import os
import random
import secrets
import time
from datetime import date, timedelta

from .repos import households as households_repo

ON = os.environ.get("DEMO_MODE", "").strip() == "1"
KEEP_SECONDS = 24 * 3600
MAX_COPIES = int(os.environ.get("DEMO_MAX_COPIES", "300"))
PER_IP_HOUR = int(os.environ.get("DEMO_PER_IP_HOUR", "20"))
PREFIX = "demo-"
# So one visitor can't spoil the demo for everyone: each copy's tables stop growing at MAX_ROWS rows,
# one address makes at most WRITES_PER_MIN changes a minute, and requests are small.
MAX_ROWS = int(os.environ.get("DEMO_MAX_ROWS", "1500"))
WRITES_PER_MIN = int(os.environ.get("DEMO_WRITES_PER_MIN", "120"))
MAX_BODY = 64 * 1024
FULL = "This demo copy is full. Delete a few things, or sign in again for a fresh copy."
USER = os.environ.get("DEMO_USER", "user").strip().lower()
PASSWORD = os.environ.get("DEMO_PASSWORD", "")

# Turned off in the demo, by path prefix. Everything else works on the visitor's own copy.
BLOCKED = ("/api/admin/", "/api/setup", "/api/login", "/api/password", "/api/invite", "/api/passkey",
           "/api/me/email", "/api/me/two-step", "/api/me/passkeys", "/api/me/delete", "/api/me/signins",
           "/api/me/sign-out-others", "/api/export",
           "/api/oidc/", "/api/me/oidc", "/api/me/alerts")


def blocked(path):
    if path == "/api/login":   # the shared demo login; it answers "turned off" when no DEMO_PASSWORD is set
        return False
    return any(path == p.rstrip("/") or path.startswith(p.rstrip("/") + "/") for p in BLOCKED)


def check_database(conn):
    """Refuse to run on a database with real accounts in it."""
    conn.execute("CREATE TABLE IF NOT EXISTS demo_visitors (household_id INTEGER PRIMARY KEY, created_at INTEGER NOT NULL, ip TEXT NOT NULL DEFAULT '')")
    conn.commit()
    cap_rows(conn)
    real = conn.execute("SELECT COUNT(*) FROM users WHERE username NOT LIKE ?", (PREFIX + "%",)).fetchone()[0]
    if real:
        raise RuntimeError("DEMO_MODE is on, but this database has real accounts in it. "
                           "Give the demo its own empty database (BUDGET_DB) and no key file.")


def cap_rows(conn):
    """A trigger on every household table: past MAX_ROWS rows for one copy, inserts fail with FULL.
    The database itself enforces it, so no route can get around it."""
    tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
    for t in tables:
        if t == "demo_visitors" or "household_id" not in [c[1] for c in conn.execute(f'PRAGMA table_info("{t}")')]:
            continue
        conn.execute(f'DROP TRIGGER IF EXISTS "demo_cap_{t}"')
        conn.execute(f'CREATE TRIGGER "demo_cap_{t}" BEFORE INSERT ON "{t}" '
                     f'WHEN (SELECT COUNT(*) FROM "{t}" WHERE household_id = NEW.household_id) >= {int(MAX_ROWS)} '
                     f"BEGIN SELECT RAISE(ABORT, 'demo copy is full'); END")
    conn.commit()


_writes = {}


def too_fast(ip, now=None):
    """True past WRITES_PER_MIN changes in the last minute from this address. Kept in memory:
    the app runs one worker, and a restart starts the demo fresh anyway."""
    now = time.monotonic() if now is None else now
    hits = [t for t in _writes.get(ip, ()) if t > now - 60]
    if len(hits) >= WRITES_PER_MIN:
        _writes[ip] = hits
        return True
    _writes[ip] = hits + [now]
    if len(_writes) > 5000:   # forget addresses that went quiet
        for k in [k for k, v in _writes.items() if not v or v[-1] < now - 60]:
            del _writes[k]
    return False


def cleanup(conn, remove):
    """Delete copies older than 24 hours, and the oldest ones past the cap."""
    now = int(time.time())
    old = [r[0] for r in conn.execute("SELECT household_id FROM demo_visitors WHERE created_at < ?", (now - KEEP_SECONDS,))]
    extra = conn.execute("SELECT COUNT(*) FROM demo_visitors").fetchone()[0] - len(old) - (MAX_COPIES - 1)
    if extra > 0:
        old += [r[0] for r in conn.execute("SELECT household_id FROM demo_visitors WHERE created_at >= ? ORDER BY created_at LIMIT ?",
                                           (now - KEEP_SECONDS, extra))]
    for hh in old:
        remove(conn, hh)
        conn.execute("DELETE FROM demo_visitors WHERE household_id = ?", (hh,))
    conn.commit()
    return len(old)


def login_ok(username, password):
    """The shared demo login. Compared in constant time."""
    return bool(PASSWORD) and hmac.compare_digest((username or "").strip().lower().encode(), USER.encode()) \
        and hmac.compare_digest((password or "").encode(), PASSWORD.encode())


def too_many(conn, ip):
    n = conn.execute("SELECT COUNT(*) FROM demo_visitors WHERE ip = ? AND created_at > ?", (ip, int(time.time()) - 3600)).fetchone()[0]
    return n >= PER_IP_HOUR


def new_visitor(conn, db, prefs, ip=""):
    """A fresh household with sample data and a user signed in to it. Returns the user id."""
    tag = secrets.token_hex(5)
    hh = households_repo.create_household(conn, f"Demo {tag}")
    uid = households_repo.add_user_to(conn, PREFIX + tag, hh, None, is_admin=False, can_edit=True)   # admin pages are off in the demo
    conn.execute("UPDATE users SET prefs = ? WHERE id = ?", (json.dumps({**prefs, "name": "Sam", "welcomed": False}), uid))
    seed(conn, hh, date.today(), random.Random(tag))   # nosec B311: picks sample amounts, nothing secret
    conn.execute("INSERT INTO demo_visitors (household_id, created_at, ip) VALUES (?,?,?)", (hh, int(time.time()), ip))
    conn.commit()
    return uid


# ---------- the sample budget: made-up names and amounts only ----------
CATEGORIES = [("Groceries & Food", 60000, ["kroger", "aldi", "trader joe", "grocery"]),
              ("Shopping & Household", 30000, ["target", "home depot", "amazon", "ikea"]),
              ("Fuel", 18000, ["shell", "wawa", "exxon"]),
              ("Dining Out", 20000, ["chipotle", "starbucks", "dunkin", "pizza", "taco"]),
              ("Pets", 8000, ["petsmart", "chewy"]),
              ("Entertainment", 6000, ["movie", "steam", "concert"]),
              ("Other", 15000, [])]
STORES = [("Kroger", 3500, 12000, 7), ("Aldi", 2500, 9000, 5), ("Trader Joe's", 2000, 7000, 3),
          ("Target", 1500, 7000, 3), ("Amazon", 1200, 5000, 3), ("Home Depot", 2000, 8000, 1),
          ("Shell", 3000, 5500, 4), ("Wawa", 2500, 5000, 3),
          ("Chipotle", 1100, 2800, 3), ("Starbucks", 500, 1000, 3), ("Dunkin", 400, 1100, 4), ("Pizza Palace", 1800, 3500, 2),
          ("PetSmart", 1500, 6000, 1), ("Movie theater", 1200, 3200, 1), ("Steam", 500, 3000, 1)]
BILLS = [("Rent", 145000, 1, "Checking"), ("Electric", 11200, 12, "Checking"), ("Phone", 8500, 19, "Everyday Visa"),
         ("Car insurance", 13400, 22, "Checking"), ("Internet", 6500, 26, "Everyday Visa")]
SUBS = [("Streaming", 1599, 9), ("Music", 1099, 3), ("Cloud storage", 299, 19), ("Gym", 3500, 5)]
FOUND = ("SparkleWash Club", 2400)   # charges every month but isn't set up, so Bills has something to find
PAY = 215000


def _month_start(d, back):
    n = d.year * 12 + d.month - 1 - back   # months since year 0; back can be negative (ahead)
    return date(n // 12, n % 12 + 1, 1)


def seed(conn, hh, today, rnd):
    x = conn.execute
    checking = x("SELECT id FROM accounts WHERE household_id = ? AND kind = 'checking'", (hh,)).fetchone()[0]
    acct = {"Checking": checking}
    for i, (name, kind, bal, goal, limit) in enumerate([("Everyday Visa", "credit", 0, 0, 500000), ("Rewards Card", "credit", 0, 0, 300000),
                                                       ("Emergency fund", "emergency", 350000, 600000, 0),
                                                       ("High-yield savings", "hysa", 820000, 1500000, 0)], start=1):
        acct[name] = x("INSERT INTO accounts (household_id, name, kind, position, balance, goal, credit_limit) VALUES (?,?,?,?,?,?,?)",
                       (hh, name, kind, i, bal, goal, limit)).lastrowid
    pos, cats = 0, {}
    base = x("SELECT COALESCE(MAX(position), 0) + 1 FROM categories WHERE household_id = ?", (hh,)).fetchone()[0]
    rpos = x("SELECT COALESCE(MAX(position), 0) + 1 FROM rules WHERE household_id = ?", (hh,)).fetchone()[0]
    for i, (name, limit, patterns) in enumerate(CATEGORIES):
        cats[name] = x("INSERT INTO categories (household_id, name, monthly_limit, counts, position) VALUES (?,?,?,1,?)",
                       (hh, name, limit, base + i)).lastrowid
        for p in patterns:
            x("INSERT INTO rules (household_id, category_id, pattern, position) VALUES (?,?,?,?)", (hh, cats[name], p, rpos + pos))
            pos += 1
    start = _month_start(today, 2)
    x("INSERT INTO incomes (household_id, name, amount, schedule, day1, day2) VALUES (?,?,?,?,?,?)", (hh, "Paycheck", PAY, "semimonthly", 1, 15))
    bills = []
    for i, (name, amt, due, a) in enumerate(BILLS):
        bills.append((x("INSERT INTO bills (household_id, name, amount, due_day, account_id, position) VALUES (?,?,?,?,?,?)",
                        (hh, name, amt, due, acct[a], i)).lastrowid, due))
    for i, (name, amt, day) in enumerate(SUBS):
        x("INSERT INTO subscriptions (household_id, name, amount, every, start_date, account_id, position) VALUES (?,?,?,?,?,?,?)",
          (hh, name, amt, "month", start.replace(day=day).isoformat(), acct["Rewards Card"], i))
    for i, (name, target, saved, ahead, where) in enumerate([("Summer trip", 250000, 90000, 6, acct["High-yield savings"]),
                                                            ("Car repairs", 60000, 25000, 4, checking)]):
        x("INSERT INTO goals (household_id, name, target, saved, due, position, account_id) VALUES (?,?,?,?,?,?,?)",
          (hh, name, target, saved, _month_start(today, -ahead).strftime("%Y-%m"), i, where))
    cards = [acct["Everyday Visa"], acct["Rewards Card"], checking]
    for back in (2, 1, 0):
        first = _month_start(today, back)
        last = (_month_start(today, back - 1) - timedelta(days=1)) if back else today
        month = first.strftime("%Y-%m")
        for day in (1, 15):
            d = first.replace(day=day)
            if d <= today:
                x("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)", (hh, d.isoformat(), PAY, "Paycheck"))
        for bill_id, due in bills:
            if back or due < today.day:
                x("INSERT INTO bill_marks (household_id, bill_id, month, paid) VALUES (?,?,?,1)", (hh, bill_id, month))
        days = (last - first).days + 1
        for store, lo, hi, n in STORES:
            for _ in range(max(1, round(n * days / 30))):
                d = first + timedelta(days=rnd.randrange(days))
                x("INSERT INTO transactions (household_id, account_id, date, description, amount) VALUES (?,?,?,?,?)",
                  (hh, rnd.choice(cards), d.isoformat(), store, rnd.randrange(lo, hi)))
        x("INSERT INTO transactions (household_id, account_id, date, description, amount) VALUES (?,?,?,?,?)",
          (hh, acct["Everyday Visa"], first.replace(day=max(1, today.day - 3)).isoformat(), *FOUND))
    newest = x("SELECT COALESCE(MAX(id), 0) FROM transactions WHERE household_id = ?", (hh,)).fetchone()[0]
    x("UPDATE settings SET onboarded = 1, emergency = 350000, savings = 820000, goal_emergency = 600000, goal_savings = 1500000, "
      "checking_now = ?, checking_asof = ?, checking_tx = ? WHERE household_id = ?", (284050, today.isoformat(), newest, hh))


def sample_bank_csv(conn, hh, account_id):
    """A made-up bank download for one account in this visitor's copy, to try Import on: most of
    its recent purchases the way a bank writes them ("STARBUCKS #4821"), one a few days late, one
    under another store's name, one a little more than what was logged (a tip), and a few the
    visitor never logged. It's built from what they logged by hand, matched to an import or not, so
    trying it a second time gives the same file, and the rows already here say so."""
    rng = random.Random(f"{hh}-{account_id}")  # nosec B311 - made-up sample rows, nothing secret
    rows = conn.execute("SELECT date, description, SUM(amount) AS amount, COUNT(*) AS parts FROM transactions WHERE household_id = ? "
                        "AND account_id = ? AND import_id IS NULL AND amount > 0 GROUP BY COALESCE(split_id, id) "
                        "ORDER BY date DESC LIMIT 12", (hh, account_id)).fetchall()
    out = ["Transaction Date,Description,Amount,Reference Number"]
    def line(day, desc, cents):
        out.append(f"{date.fromisoformat(day).strftime('%m/%d/%Y')},{desc},-{cents // 100}.{cents % 100:02d},{rng.randrange(10**9, 10**10)}")
    tipped = next((n for n, r in enumerate(rows) if n >= 3 and r["parts"] == 1 and r["amount"] >= 200), None)
    for n, r in enumerate(rows):
        day = date.fromisoformat(r["date"])
        if n == tipped:   # same store and day, a tip on top: a maybe with both amounts shown
            line(r["date"], f"{r['description'].upper()[:20]} #{rng.randrange(1000, 9999)}",
                 r["amount"] + max(1, min(300, r["amount"] // 20)))
        elif n == 1:     # posted late: a maybe
            line((day + timedelta(days=5)).isoformat(), r["description"].upper(), r["amount"])
        elif n == 2:   # same amount, another name: a maybe
            line((day + timedelta(days=1)).isoformat(), "SQ *CORNER MARKET", r["amount"])
        else:          # the bank's way of writing it, a day or two later: already logged
            line((day + timedelta(days=rng.choice((0, 1, 2)))).isoformat(),
                 f"{r['description'].upper()[:20]} #{rng.randrange(1000, 9999)}", r["amount"])
    today = date.today()
    # Never logged: stores the sample budget doesn't use, and amounts nothing in the account has, so
    # none of the three can be taken for a purchase that's already there.
    used = {r[0] for r in conn.execute("SELECT SUM(amount) FROM transactions WHERE household_id = ? AND account_id = ? "
                                       "AND import_id IS NULL GROUP BY COALESCE(split_id, id)", (hh, account_id))}
    for desc, cents in (("EXXONMOBIL 57442", 4187), ("TACO STAND 1123", 1395), ("PARKING METER", 300)):
        while cents in used:
            cents += 1
        line((today - timedelta(days=rng.randrange(1, 20))).isoformat(), desc, cents)
    return "\n".join(out) + "\n"
