"""SQLite storage. Money is stored as integer cents. Every data row has a household_id."""
import os
import sqlite3
from datetime import date
from pathlib import Path

DB_PATH = os.environ.get("BUDGET_DB", "data/budget.db")
SCHEMA_VERSION = 7

SCHEMA = """
CREATE TABLE IF NOT EXISTS households (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS users (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL UNIQUE COLLATE NOCASE,
  household_id INTEGER NOT NULL REFERENCES households(id),
  password_hash TEXT,
  is_admin INTEGER NOT NULL DEFAULT 0,
  can_edit INTEGER NOT NULL DEFAULT 1,     -- 0 = view only
  prefs TEXT NOT NULL DEFAULT '{}',
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('credit', 'checking', 'cash')),
  csv_negative_is_spend INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  monthly_limit INTEGER NOT NULL DEFAULT 0,
  counts INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS rules (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  category_id INTEGER NOT NULL REFERENCES categories(id) ON DELETE CASCADE,
  pattern TEXT NOT NULL,
  position INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS bills (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  amount INTEGER NOT NULL DEFAULT 0,
  due_day INTEGER NOT NULL CHECK (due_day BETWEEN 1 AND 31),
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
  position INTEGER NOT NULL DEFAULT 0
);
-- A bill marked paid or unpaid by hand for one month. With no row, the due date decides.
CREATE TABLE IF NOT EXISTS bill_marks (
  household_id INTEGER NOT NULL REFERENCES households(id),
  bill_id INTEGER NOT NULL REFERENCES bills(id) ON DELETE CASCADE,
  month TEXT NOT NULL,
  paid INTEGER NOT NULL,
  PRIMARY KEY (bill_id, month)
);
CREATE TABLE IF NOT EXISTS subscriptions (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  amount INTEGER NOT NULL,                 -- negative for a recurring credit
  every TEXT NOT NULL CHECK (every IN ('week', 'month', 'quarter', 'year')),
  start_date TEXT NOT NULL,                -- the first charge; later ones follow from it
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
  category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  active INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL DEFAULT 0
);
-- Each charge already turned into a purchase, so a deleted one isn't added again.
CREATE TABLE IF NOT EXISTS sub_charges (
  sub_id INTEGER NOT NULL REFERENCES subscriptions(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  PRIMARY KEY (sub_id, date)
);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
  date TEXT NOT NULL,
  description TEXT NOT NULL,
  amount INTEGER NOT NULL,
  category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  import_key TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE UNIQUE INDEX IF NOT EXISTS tx_import_key ON transactions(household_id, import_key);
CREATE INDEX IF NOT EXISTS tx_month ON transactions(household_id, date);
CREATE TABLE IF NOT EXISTS months (
  household_id INTEGER NOT NULL REFERENCES households(id),
  month TEXT NOT NULL,
  paycheck1 INTEGER,
  paycheck2 INTEGER,
  checking_start INTEGER,
  PRIMARY KEY (household_id, month)
);
CREATE TABLE IF NOT EXISTS settings (
  household_id INTEGER PRIMARY KEY REFERENCES households(id),
  emergency INTEGER NOT NULL DEFAULT 0,
  savings INTEGER NOT NULL DEFAULT 0,
  goal_emergency INTEGER NOT NULL DEFAULT 0,
  goal_savings INTEGER NOT NULL DEFAULT 0,
  plan INTEGER NOT NULL DEFAULT 0,
  onboarded INTEGER NOT NULL DEFAULT 0,
  currency TEXT NOT NULL DEFAULT 'USD',
  warn_at INTEGER NOT NULL DEFAULT 85      -- percent of a category limit that turns its bar amber
);
"""

# Starting point for a new household. Everything here is editable in Setup.
# Later rules win, so "Costco Gas" lands in Fuel.
DEFAULT_CATEGORIES = [
    ("Groceries & Food", 0, 1, ["kroger", "aldi", "lidl", "food lion", "publix", "trader joe", "costco",
                                "safeway", "harris teeter", "grocery"]),
    ("Shopping & Household", 0, 1, ["target", "walmart", "home depot", "lowe", "amazon", "tj maxx", "ikea",
                                    "dollar tree", "hardware"]),
    ("Fuel", 0, 1, ["shell", "exxon", "chevron", "sunoco", "wawa", "fuel", "gas"]),
    ("Dining Out", 0, 1, ["chick-fil-a", "chipotle", "starbucks", "mcdonald", "burger", "pizza", "cafe",
                          "taco", "diner", "dunkin"]),
    ("Pets", 0, 1, ["petsmart", "petco", "vet", "chewy"]),
    ("Other", 0, 1, []),
    # Card payments, transfers, paychecks and bills already tracked on the Bills tab.
    ("Not spending", 0, 0, ["payment thank you", "autopay payment", "online payment", "transfer",
                            "payroll", "direct dep"]),
]
DEFAULT_ACCOUNTS = [("Credit card", "credit"), ("Checking", "checking"), ("Cash", "cash")]


def connect(path=None):
    path = path or DB_PATH
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    return conn


def version(path=None):
    """Schema version of an existing database file, or None if there isn't one yet."""
    path = path or DB_PATH
    if not Path(path).exists():
        return None
    conn = sqlite3.connect(path)
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def init(path=None, backup_dir=None):
    """Open the database, creating or upgrading it. Before upgrading an existing database,
    save a copy to backup_dir so a bad update can be rolled back."""
    old = version(path)
    if backup_dir and old is not None and 0 < old < SCHEMA_VERSION:
        src = connect(path)
        try:
            print(f"Upgrading the database from v{old} to v{SCHEMA_VERSION}. Saved a copy to "
                  f"{backup(src, backup_dir, name=f'before-v{SCHEMA_VERSION}-{date.today().isoformat()}.db')}", flush=True)
        finally:
            src.close()
    conn = connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    migrate(conn)
    conn.commit()
    return conn


def _columns(conn, table):
    return {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}


def migrate(conn):
    """Bring an older database up to SCHEMA_VERSION. Each step must be safe on a brand new
    database too, since CREATE TABLE above already makes the latest shape."""
    version = conn.execute("PRAGMA user_version").fetchone()[0]
    if version < 2 and "prefs" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN prefs TEXT NOT NULL DEFAULT '{}'")
    if version < 3 and "onboarded" not in _columns(conn, "settings"):
        # Households from before the setup guide existed are already set up. Don't show it to them.
        conn.execute("ALTER TABLE settings ADD COLUMN onboarded INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE settings SET onboarded = 1")
    if version < 6 and "currency" not in _columns(conn, "settings"):
        conn.execute("ALTER TABLE settings ADD COLUMN currency TEXT NOT NULL DEFAULT 'USD'")
        conn.execute("ALTER TABLE settings ADD COLUMN warn_at INTEGER NOT NULL DEFAULT 85")
    if version < 5 and "can_edit" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN can_edit INTEGER NOT NULL DEFAULT 1")
    if version < 4 and "position" not in _columns(conn, "bills"):
        # Bills can be dragged into any order now. Start from the order they had: by due day.
        conn.execute("ALTER TABLE bills ADD COLUMN position INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE bills SET position = (SELECT COUNT(*) FROM bills b WHERE b.household_id = bills.household_id "
                     "AND (b.due_day < bills.due_day OR (b.due_day = bills.due_day AND b.id < bills.id)))")
    if version < SCHEMA_VERSION:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def create_household(conn, name):
    cur = conn.execute("INSERT INTO households (name) VALUES (?)", (name,))
    hh = cur.lastrowid
    conn.execute("INSERT INTO settings (household_id) VALUES (?)", (hh,))
    pos = 0
    for i, (cname, limit, counts, patterns) in enumerate(DEFAULT_CATEGORIES):
        cid = conn.execute(
            "INSERT INTO categories (household_id, name, monthly_limit, counts, position) VALUES (?,?,?,?,?)",
            (hh, cname, limit, counts, i)).lastrowid
        for p in patterns:
            conn.execute("INSERT INTO rules (household_id, category_id, pattern, position) VALUES (?,?,?,?)",
                         (hh, cid, p, pos))
            pos += 1
    for i, (aname, kind) in enumerate(DEFAULT_ACCOUNTS):
        conn.execute("INSERT INTO accounts (household_id, name, kind, position) VALUES (?,?,?,?)",
                     (hh, aname, kind, i))
    conn.commit()
    return hh


def household_id(conn, name):
    """Find a household by name, creating it (with default categories) if it's new."""
    row = conn.execute("SELECT id FROM households WHERE name = ?", (name,)).fetchone()
    return row["id"] if row else create_household(conn, name)


def add_user(conn, username, household_name, password_hash=None, is_admin=False, can_edit=True):
    hh = household_id(conn, household_name)
    cur = conn.execute("INSERT INTO users (username, household_id, password_hash, is_admin, can_edit) VALUES (?,?,?,?,?)",
                       (username.strip().lower(), hh, password_hash, int(is_admin), int(can_edit or is_admin)))
    conn.commit()
    return cur.lastrowid


def user_count(conn):
    return conn.execute("SELECT COUNT(*) FROM users").fetchone()[0]


def backup(conn, folder, keep=14, name=None):
    """Write a consistent copy with SQLite's online backup. Safe while the app is running.
    Daily copies are budget-DATE.db and only the newest `keep` are kept. A copy with its own
    name (like the one before a schema upgrade) is never pruned."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / (name or f"budget-{date.today().isoformat()}.db")
    tmp = target.with_suffix(".tmp")
    dst = sqlite3.connect(tmp)
    with dst:
        conn.backup(dst)
    dst.close()
    os.replace(tmp, target)
    for old in sorted(folder.glob("budget-*.db"))[:-keep]:
        old.unlink()
    return target
