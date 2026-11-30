"""SQLite storage. Money is stored as integer cents. Every data row has a household_id."""
import os
import sqlite3
from datetime import date
from pathlib import Path

DB_PATH = os.environ.get("BUDGET_DB", "data/budget.db")

SCHEMA = """
CREATE TABLE IF NOT EXISTS households (
  id INTEGER PRIMARY KEY,
  name TEXT NOT NULL UNIQUE
);
CREATE TABLE IF NOT EXISTS users (
  email TEXT PRIMARY KEY COLLATE NOCASE,
  household_id INTEGER NOT NULL REFERENCES households(id)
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
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT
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
  plan INTEGER NOT NULL DEFAULT 0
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


def init(path=None):
    conn = connect(path)
    conn.execute("PRAGMA journal_mode = WAL")
    conn.executescript(SCHEMA)
    conn.commit()
    return conn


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


def add_user(conn, email, household_name):
    """Add (or move) a user. Creates the household with default categories if it is new."""
    row = conn.execute("SELECT id FROM households WHERE name = ?", (household_name,)).fetchone()
    hh = row["id"] if row else create_household(conn, household_name)
    conn.execute("INSERT INTO users (email, household_id) VALUES (?, ?) "
                 "ON CONFLICT(email) DO UPDATE SET household_id = excluded.household_id",
                 (email.strip().lower(), hh))
    conn.commit()
    return hh


def household_for(conn, email):
    row = conn.execute("SELECT household_id FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
    return row["household_id"] if row else None


def backup(conn, folder, keep=14):
    """Write a consistent copy with SQLite's online backup. Safe while the app is running."""
    folder = Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"budget-{date.today().isoformat()}.db"
    tmp = target.with_suffix(".tmp")
    dst = sqlite3.connect(tmp)
    with dst:
        conn.backup(dst)
    dst.close()
    os.replace(tmp, target)
    for old in sorted(folder.glob("budget-*.db"))[:-keep]:
        old.unlink()
    return target
