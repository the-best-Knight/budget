"""SQLite storage. Money is stored as integer cents. Every data row has a household_id.

Encrypted at rest: when a key file is set (BUDGET_KEY_FILE, which the container image sets),
the database and every backup are encrypted with SQLCipher (AES-256). The key lives in its own
file, apart from the data folder, so a copy of the data or the backups alone can't be read.
Without a key file (development and tests) it is plain SQLite."""
import os
import re
import secrets
import shutil
import sqlite3
from datetime import date, datetime
from pathlib import Path

try:
    from sqlcipher3 import dbapi2 as _cipher
except ImportError:   # plain SQLite still works for development without the library
    _cipher = None

DB_PATH = os.environ.get("BUDGET_DB", "data/budget.db")
KEY_FILE = os.environ.get("BUDGET_KEY_FILE", "").strip()
_KEY = None   # 64 hex characters when encryption is on
IntegrityError = (sqlite3.IntegrityError,) + ((_cipher.IntegrityError,) if _cipher else ())
DatabaseError = (sqlite3.DatabaseError,) + ((_cipher.DatabaseError,) if _cipher else ())
SCHEMA_VERSION = 32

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
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  email TEXT,                              -- optional, for password reset and security alerts
  email_ok INTEGER NOT NULL DEFAULT 0,     -- 1: they opened the link sent to it. Nothing but that link goes to it before
  totp_secret TEXT,                        -- two-step sign-in: the authenticator app's secret
  totp_on INTEGER NOT NULL DEFAULT 0,
  backup_codes TEXT,                       -- two-step sign-in: hashes of unused backup codes (JSON)
  totp_step INTEGER NOT NULL DEFAULT -1,   -- two-step sign-in: the last code's time step, so a code works once
  server_admin INTEGER NOT NULL DEFAULT 0, -- runs the whole server (email, backups, new households), not just a household
  pw_upgrade INTEGER NOT NULL DEFAULT 0    -- 1: their password is shorter or more common than the rules allow, ask once; 2: asked
);
-- The security log (app/audit.py): actions on accounts and the server. Never what was typed.
CREATE TABLE IF NOT EXISTS security_events (
  id INTEGER PRIMARY KEY,
  at INTEGER NOT NULL,
  actor TEXT NOT NULL DEFAULT '',          -- username, or empty for the app itself or someone not signed in
  event TEXT NOT NULL,
  ip TEXT NOT NULL DEFAULT ''
);
-- Every sign-in try: for lockouts that survive a restart, and the Recent sign-ins list.
CREATE TABLE IF NOT EXISTS login_events (
  id INTEGER PRIMARY KEY,
  username TEXT NOT NULL COLLATE NOCASE,
  user_id INTEGER REFERENCES users(id) ON DELETE CASCADE,
  ip TEXT NOT NULL DEFAULT '',
  agent TEXT NOT NULL DEFAULT '',
  result INTEGER NOT NULL,                 -- 0 wrong password or code, 1 signed in, 2 unlocked by an admin
  at INTEGER NOT NULL
);
CREATE INDEX IF NOT EXISTS login_events_name ON login_events(username, id);
CREATE INDEX IF NOT EXISTS login_events_ip ON login_events(ip, at);
-- One-time links to join: your household, or a new one of their own. Only a hash is kept.
CREATE TABLE IF NOT EXISTS invites (
  id INTEGER PRIMARY KEY,
  token_hash TEXT NOT NULL UNIQUE,
  household_id INTEGER REFERENCES households(id) ON DELETE CASCADE,   -- NULL: they start their own
  role TEXT NOT NULL,
  created_by INTEGER REFERENCES users(id) ON DELETE SET NULL,
  expires_at INTEGER NOT NULL,
  used_by INTEGER REFERENCES users(id) ON DELETE SET NULL
);
-- Settings for the whole server, set by an admin in the app (like email). In the encrypted database.
CREATE TABLE IF NOT EXISTS server_settings (
  key TEXT PRIMARY KEY,
  value TEXT NOT NULL
);
-- One-time password reset links (only a hash of the token is kept).
CREATE TABLE IF NOT EXISTS notices (   -- security alerts shown in the app, so they reach people without email
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  at INTEGER NOT NULL,
  title TEXT NOT NULL,
  body TEXT NOT NULL,
  seen INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX IF NOT EXISTS notices_user ON notices(user_id, seen);
CREATE TABLE IF NOT EXISTS password_resets (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL,
  used INTEGER NOT NULL DEFAULT 0
);
CREATE TABLE IF NOT EXISTS email_confirms (   -- links that prove an address belongs to the person who typed it
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  email TEXT NOT NULL,               -- the link only counts while this is still their address
  sent_at INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions (
  token_hash TEXT PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  expires_at INTEGER NOT NULL,              -- the hard limit, counted from sign-in
  last_seen INTEGER NOT NULL DEFAULT 0,     -- for the idle limit
  auth_at INTEGER NOT NULL DEFAULT 0        -- when they last typed their password (or used a passkey) on this device
);
CREATE TABLE IF NOT EXISTS oidc_links (   -- sign in through your own identity provider (OIDC_ISSUER)
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  issuer TEXT NOT NULL,
  subject TEXT NOT NULL,             -- the provider's own id for the person; never matched by email
  label TEXT NOT NULL DEFAULT '',    -- the email or name the provider showed, so you know which account it is
  created_at INTEGER NOT NULL,
  used_at INTEGER,
  UNIQUE (issuer, subject)
);
CREATE TABLE IF NOT EXISTS passkeys (
  id INTEGER PRIMARY KEY,
  user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
  cred_id TEXT NOT NULL UNIQUE,      -- base64url, as the browser sends it
  public_key BLOB NOT NULL,          -- SPKI DER
  alg INTEGER NOT NULL,
  sign_count INTEGER NOT NULL DEFAULT 0,
  name TEXT NOT NULL,
  created_at INTEGER NOT NULL,
  used_at INTEGER
);
CREATE TABLE IF NOT EXISTS accounts (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('credit', 'checking', 'cash', 'emergency', 'hysa')),
  csv_negative_is_spend INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL DEFAULT 0,
  color TEXT,                              -- a named card color, or empty to follow the theme
  balance INTEGER NOT NULL DEFAULT 0,      -- savings accounts: what's in it now
  goal INTEGER NOT NULL DEFAULT 0,         -- savings accounts: the target, 0 for none
  credit_limit INTEGER NOT NULL DEFAULT 0, -- credit cards: the limit, 0 if not given
  kind_label TEXT,                         -- savings: a type someone named themselves
  balance_from TEXT,                       -- cards: the day the balance was typed in; earlier purchases don't change it
  csv_columns TEXT                         -- the columns picked for this account's bank file (JSON), so the next import needs no picking
);
CREATE TABLE IF NOT EXISTS categories (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  monthly_limit INTEGER NOT NULL DEFAULT 0,
  counts INTEGER NOT NULL DEFAULT 1,
  rollover INTEGER NOT NULL DEFAULT 0,     -- unspent money (or overspending) carries into next month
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
-- One bank file imported into one account, so the whole file can be undone.
CREATE TABLE IF NOT EXISTS imports (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  account_id INTEGER REFERENCES accounts(id) ON DELETE CASCADE,
  file_name TEXT,
  added INTEGER NOT NULL DEFAULT 0,
  created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS transactions (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
  date TEXT NOT NULL,
  description TEXT NOT NULL,
  amount INTEGER NOT NULL,
  category_id INTEGER REFERENCES categories(id) ON DELETE SET NULL,
  budget_month TEXT,                       -- counts in this month instead of its date's month (YYYY-MM)
  import_key TEXT,
  created_at TEXT NOT NULL DEFAULT (datetime('now')),
  split_id INTEGER,                        -- parts of one split purchase share the first part's id
  added_by INTEGER REFERENCES users(id) ON DELETE SET NULL,  -- who typed it in; empty for imports, subscriptions and older purchases
  import_id INTEGER REFERENCES imports(id) ON DELETE SET NULL, -- the bank file it came from, for undoing an import
  trip_id INTEGER REFERENCES trips(id) ON DELETE SET NULL     -- the trip it was for; on a split purchase, only the first part has it
);
CREATE UNIQUE INDEX IF NOT EXISTS tx_import_key ON transactions(household_id, import_key);
CREATE INDEX IF NOT EXISTS tx_month ON transactions(household_id, date);
-- What was actually paid on a card. The card's balance carries from month to month.
CREATE TABLE IF NOT EXISTS payments (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE RESTRICT,
  date TEXT NOT NULL,
  amount INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT '',
  from_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL   -- where the money came from; NULL is checking
);
CREATE TABLE IF NOT EXISTS months (
  household_id INTEGER NOT NULL REFERENCES households(id),
  month TEXT NOT NULL,
  paycheck1 INTEGER,
  paycheck2 INTEGER,
  checking_start INTEGER,
  checking_from TEXT,                      -- started mid-month: the day checking was typed in; earlier purchases don't change it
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
  guide_step TEXT,                         -- where the first-run guide was left, to pick up there
  currency TEXT NOT NULL DEFAULT 'USD',
  warn_at INTEGER NOT NULL DEFAULT 85,     -- percent of a category limit that turns its bar amber
  checking_now INTEGER,                    -- checking balance as typed, for the forecast
  checking_asof TEXT,                      -- the day it was typed
  checking_tx INTEGER,                     -- the newest purchase and payment when it was typed: those were in it
  checking_pay INTEGER,
  debt_extra INTEGER NOT NULL DEFAULT 0,   -- extra paid toward debt each month, for the planner
  ret_age INTEGER,                         -- your age now, for the retirement projection
  ret_at INTEGER NOT NULL DEFAULT 60,      -- the age to project to
  ret_return INTEGER NOT NULL DEFAULT 600  -- assumed yearly return, hundredths of a percent
);
-- Retirement accounts like a TSP, 401(k) or IRA. Balances are typed in, never fetched.
CREATE TABLE IF NOT EXISTS retirement (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  balance INTEGER NOT NULL DEFAULT 0,
  base_pay INTEGER NOT NULL DEFAULT 0,     -- monthly base pay, when you put in a percent of it
  pct INTEGER NOT NULL DEFAULT 0,          -- your percent, hundredths: 500 = 5%
  monthly INTEGER NOT NULL DEFAULT 0,      -- or a fixed amount a month
  match TEXT NOT NULL DEFAULT 'none' CHECK (match IN ('none', 'brs', 'custom')),
  match_pct INTEGER NOT NULL DEFAULT 0,    -- custom: employer matches up to this percent of pay
  position INTEGER NOT NULL DEFAULT 0
);
-- Where pay comes from and when. Paydays follow from the schedule.
CREATE TABLE IF NOT EXISTS incomes (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  amount INTEGER NOT NULL,
  schedule TEXT NOT NULL CHECK (schedule IN ('monthly', 'semimonthly', 'biweekly', 'weekly', 'irregular')),
  day1 INTEGER NOT NULL DEFAULT 1,
  day2 INTEGER,
  anchor TEXT,                             -- a known payday, for every-week and every-other-week pay
  position INTEGER NOT NULL DEFAULT 0,
  varies INTEGER NOT NULL DEFAULT 0,       -- the amount changes check to check; it's an estimate
  hourly_rate INTEGER NOT NULL DEFAULT 0,  -- paid by the hour: cents an hour (0 = not hourly)
  shift_hours INTEGER NOT NULL DEFAULT 0,  -- usual hours a shift, in hundredths (750 = 7.5)
  keep_pct INTEGER NOT NULL DEFAULT 0      -- share of gross kept after taxes, in hundredths of a
                                           -- percent, learned from real checks (0 = not known yet)
);
-- Hours worked for one hourly payday, typed in to estimate that paycheck.
CREATE TABLE IF NOT EXISTS paychecks (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  income_id INTEGER NOT NULL REFERENCES incomes(id) ON DELETE CASCADE,
  payday TEXT NOT NULL,
  shifts TEXT NOT NULL,                    -- hours of each day worked, in hundredths, as a JSON list
  UNIQUE (income_id, payday)
);
-- What a paycheck is made of, by the month and before taxes: base pay, BAH, BAS. For looking at;
-- budgets go by the take-home amount.
CREATE TABLE IF NOT EXISTS pay_parts (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  income_id INTEGER NOT NULL REFERENCES incomes(id) ON DELETE CASCADE,
  name TEXT NOT NULL,
  amount INTEGER NOT NULL DEFAULT 0,
  position INTEGER NOT NULL DEFAULT 0
);
-- A work trip or move that gets paid back (TDY, PCS). Its purchases sit in Paid back, so they stay
-- out of the budget. Settling it puts the difference in: extra as income, a shortfall as a purchase.
CREATE TABLE IF NOT EXISTS trips (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  kind TEXT NOT NULL CHECK (kind IN ('tdy', 'pcs', 'other')),
  name TEXT NOT NULL,
  start TEXT,
  end TEXT,
  expected INTEGER NOT NULL DEFAULT 0,     -- what you think you'll be paid, optional
  settled TEXT,                            -- the day it was settled; empty while money is still coming
  income_id INTEGER REFERENCES income_log(id) ON DELETE SET NULL,   -- what settling it added
  tx_id INTEGER REFERENCES transactions(id) ON DELETE SET NULL,
  position INTEGER NOT NULL DEFAULT 0
);
-- Money paid to you for a trip: an advance, per diem, the voucher.
CREATE TABLE IF NOT EXISTS trip_pay (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  trip_id INTEGER NOT NULL REFERENCES trips(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  amount INTEGER NOT NULL,
  note TEXT NOT NULL DEFAULT ''
);
-- Money that came in: a job payment, a bonus, side work. Counts toward the month's take-home.
CREATE TABLE IF NOT EXISTS income_log (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  date TEXT NOT NULL,
  amount INTEGER NOT NULL,
  source TEXT NOT NULL DEFAULT '',
  payday TEXT                              -- the scheduled payday this check was for, when it came in on
                                           -- another day (paid early); empty means the same as date
);
-- Saving up for something: tires, Christmas, a trip.
CREATE TABLE IF NOT EXISTS goals (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  target INTEGER NOT NULL,
  saved INTEGER NOT NULL DEFAULT 0,
  due TEXT,                                -- YYYY-MM, optional
  position INTEGER NOT NULL DEFAULT 0,
  account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL   -- where the money sits: checking or a savings account; empty is not said
);
-- Money put into a bucket (or taken out, below zero), so what was set aside this month isn't also
-- held back as planned savings. Typing over the saved amount is a correction and isn't logged.
CREATE TABLE IF NOT EXISTS goal_log (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  goal_id INTEGER NOT NULL REFERENCES goals(id) ON DELETE CASCADE,
  date TEXT NOT NULL,
  amount INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS debts (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  balance INTEGER NOT NULL,
  apr INTEGER NOT NULL DEFAULT 0,          -- hundredths of a percent: 2499 = 24.99%
  minimum INTEGER NOT NULL DEFAULT 0,
  position INTEGER NOT NULL DEFAULT 0
);
-- Things you own outside the app's accounts: a car, a retirement account, a house.
CREATE TABLE IF NOT EXISTS assets (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  value INTEGER NOT NULL,
  position INTEGER NOT NULL DEFAULT 0
);
-- Net worth, saved once per month as it was when last looked at.
CREATE TABLE IF NOT EXISTS networth (
  household_id INTEGER NOT NULL REFERENCES households(id),
  month TEXT NOT NULL,
  assets INTEGER NOT NULL,
  debts INTEGER NOT NULL,
  PRIMARY KEY (household_id, month)
);
"""

# Starting point for a new household. Everything here is editable in Setup.
# Later rules win, so "Costco Gas" lands in Fuel.
DEFAULT_CATEGORIES = [
    ("Groceries & Food", 0, 1, ["kroger", "aldi", "lidl", "food lion", "publix", "trader joe", "costco",
                                "safeway", "harris teeter", "grocery", "walmart"]),   # most Walmart trips are mostly food
    ("Shopping & Household", 0, 1, ["target", "home depot", "lowe", "amazon", "tj maxx", "ikea",
                                    "dollar tree", "dollar general", "hardware"]),
    ("Fuel", 0, 1, ["shell", "exxon", "chevron", "sunoco", "wawa", "circle k", "speedway", "quiktrip",
                    "racetrac", "valero", "marathon", "fuel", "gas"]),
    ("Dining Out", 0, 1, ["chick-fil-a", "chipotle", "starbucks", "mcdonald", "burger", "pizza", "cafe",
                          "taco", "diner", "dunkin", "waffle house", "wendy", "subway"]),
    ("Pets", 0, 1, ["petsmart", "petco", "vet", "chewy"]),
    ("Other", 0, 1, []),
    # Card payments, transfers, paychecks and bills already tracked on the Bills tab.
    ("Not spending", 0, 0, ["payment thank you", "autopay payment", "online payment", "transfer",
                            "payroll", "direct dep"]),
]
# A new household starts with only these. People add their own cards, savings and categories
# in the setup guide or in Setup.
DEFAULT_ACCOUNTS = [("Checking", "checking")]
# The checklist offered in the setup guide, with store rules for the common ones.
STARTER_CATEGORIES = [c for c in DEFAULT_CATEGORIES if c[2]] + [
    ("Health", 0, 1, ["pharmacy", "cvs", "walgreens", "doctor", "dental", "clinic"]),
    ("Kids", 0, 1, []),
    ("Entertainment", 0, 1, ["movie", "theater", "cinema", "steam", "concert"]),
    ("Personal care", 0, 1, ["salon", "barber", "nail"]),
    ("Car", 0, 1, ["oil change", "auto parts", "car wash", "autozone"]),
    ("Gifts", 0, 1, []),
]
# Paying with one of these takes the money out of that savings balance, not this month's budget.
SAVINGS_KINDS = {"emergency": "emergency", "hysa": "savings"}   # account kind -> settings column


# ---------- encryption key ----------
def load_key(path=None):
    """Read the key file, creating it (random, owner-only) the first time. Returns the key or None."""
    global _KEY
    path = path if path is not None else KEY_FILE
    if not path:
        _KEY = None
        return None
    if _cipher is None:
        raise SystemExit("Encryption needs the sqlcipher3 library, which isn't installed.")
    p = Path(path)
    if not p.exists():
        db = Path(DB_PATH)
        if db.exists() and db.stat().st_size > 0 and not is_plaintext(db):
            # A new key can't open data made with the old one. Better to stop than start a fresh
            # key and leave the budget locked behind the lost one.
            raise SystemExit(f"The database at {db} is encrypted, but its key file isn't at {p}. Put the key file back "
                             "(or mount the folder that holds it) and start again. A new key can't open the existing data.")
        try:
            p.parent.mkdir(parents=True, exist_ok=True)
            fd = os.open(p, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        except OSError as e:
            raise SystemExit(f"Can't create the encryption key at {p} ({e.strerror}). Mount a writable folder there.")
        with os.fdopen(fd, "w") as f:
            f.write(secrets.token_hex(32) + "\n")
        print(f"\n  Created a new encryption key at {p}.\n  Save a copy of that file somewhere safe, like your password manager."
              "\n  Without it the budget data can't be opened.\n", flush=True)
    key = p.read_text().strip()
    if not re.fullmatch(r"[0-9a-fA-F]{64}", key):
        raise SystemExit(f"The encryption key file {p} isn't a valid key (it should be 64 hex characters).")
    _KEY = key.lower()
    return _KEY


def encrypted():
    return _KEY is not None


def is_plaintext(path):
    try:
        with open(path, "rb") as f:
            return f.read(16) == b"SQLite format 3\x00"
    except OSError:
        return False


def _open(path, key=True):
    if _KEY and key:
        conn = _cipher.connect(str(path), check_same_thread=False)
        conn.execute(f"PRAGMA key = \"x'{_KEY}'\"")
        conn.row_factory = _cipher.Row
    elif _cipher is not None and _KEY:
        conn = _cipher.connect(str(path), check_same_thread=False)   # a plain file, read with the same library
        conn.row_factory = _cipher.Row
    else:
        conn = sqlite3.connect(str(path), check_same_thread=False)
        conn.row_factory = sqlite3.Row
    return conn


def _quote(s):
    return "'" + str(s).replace("'", "''") + "'"


def _export(conn, dest):
    """Copy a whole database into a new encrypted file with SQLCipher's export (keeps the
    schema version too)."""
    v = conn.execute("PRAGMA user_version").fetchone()[0]
    conn.execute(f"ATTACH DATABASE {_quote(dest)} AS enc KEY \"x'{_KEY}'\"")
    try:
        conn.execute("SELECT sqlcipher_export('enc')")
        conn.execute(f"PRAGMA enc.user_version = {int(v)}")
    finally:
        conn.execute("DETACH DATABASE enc")


def _row_counts(conn):
    names = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
    return {n: conn.execute(f'SELECT COUNT(*) FROM "{n}"').fetchone()[0] for n in names}


def encrypt_existing(path=None, backup_dir=None):
    """A database from before encryption: convert it once. The encrypted copy must open with the
    key and hold the same rows in every table before the plain file is deleted; if it doesn't,
    the plain database is left exactly as it was and the app stops with a message.
    (backup_dir is accepted for older callers; no plain copy is kept there any more.)"""
    path = Path(path or DB_PATH)
    if not _KEY or not path.exists() or not is_plaintext(path):
        return None
    tmp = path.with_suffix(".encrypting")
    plain = _open(path, key=False)
    try:
        plain.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        if tmp.exists():
            tmp.unlink()
        _export(plain, tmp)
        before = _row_counts(plain)
    finally:
        plain.close()
    enc = _open(tmp)
    try:
        ok = enc.execute("PRAGMA quick_check").fetchone()[0] == "ok" and _row_counts(enc) == before
    except Exception:
        ok = False
    finally:
        enc.close()
    if not ok:
        tmp.unlink(missing_ok=True)
        raise RuntimeError("Encrypting the database didn't check out, so nothing was changed. "
                           "The plain database is still in place. Check the disk has room, then restart.")
    for side in (str(path) + "-wal", str(path) + "-shm"):
        if os.path.exists(side):
            os.unlink(side)
    os.replace(tmp, path)   # the encrypted copy takes the plain file's place; the plain file is gone
    print("\n  Encrypted the budget database and checked every table. No unencrypted copy was kept.\n", flush=True)
    return None


PLAIN_GLOB = "*.db"   # before-encryption-DATE.db, and upgrade copies made before encryption was on


def plain_copies(*folders):
    """Unencrypted database files in a folder: copies left from before encryption was turned on."""
    found = []
    for f in folders:
        if f and Path(f).is_dir():
            found += [x for x in sorted(Path(f).glob(PLAIN_GLOB)) if is_plaintext(x)]
    return found


def remove_plain_copies(*folders):
    """Delete them, but only once the live database is encrypted and passes a check."""
    if not _KEY:
        raise RuntimeError("Encryption isn't on, so there's no encrypted database to keep instead.")
    conn = connect()
    try:
        if is_plaintext(DB_PATH) or conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
            raise RuntimeError("The live database didn't pass its check, so the plain copies were kept.")
    finally:
        conn.close()
    gone = []
    for x in plain_copies(*folders):
        x.unlink()
        gone.append(x.name)
    return gone


def verify_backup(path):
    """The monthly restore test, without touching the live database: open a backup with the key,
    run SQLite's integrity check and count rows. Raises RuntimeError with a plain reason."""
    path = Path(path)
    if not path.is_file():
        raise RuntimeError(f"No backup at {path}.")
    if _KEY and is_plaintext(path):
        raise RuntimeError(f"{path.name} isn't encrypted. Remove it with: python -m app remove-plain-copies")
    conn = _open(path)
    try:
        check = conn.execute("PRAGMA integrity_check").fetchone()[0]
        if check != "ok":
            raise RuntimeError(f"{path.name} is damaged: {check}")
        tables = [r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'")]
        rows = {t: conn.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0] for t in tables}
        return {"file": path.name, "version": conn.execute("PRAGMA user_version").fetchone()[0], "rows": rows}
    except RuntimeError:
        raise
    except Exception:
        raise RuntimeError(f"{path.name} wouldn't open with this server's key. Is it from another server?")
    finally:
        conn.close()


def connect(path=None):
    path = path or DB_PATH
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    conn = _open(path)
    conn.execute("PRAGMA foreign_keys = ON")
    conn.execute("PRAGMA busy_timeout = 5000")
    conn.execute("PRAGMA secure_delete = ON")   # deleted rows are overwritten, not left in the file
    return conn


def version(path=None):
    """Schema version of an existing database file, or None if there isn't one yet."""
    path = path or DB_PATH
    if not Path(path).exists():
        return None
    conn = _open(path, key=not is_plaintext(path))
    try:
        return conn.execute("PRAGMA user_version").fetchone()[0]
    finally:
        conn.close()


def init(path=None, backup_dir=None):
    """Open the database, creating or upgrading it. Before upgrading an existing database,
    save a copy to backup_dir so a bad update can be rolled back."""
    encrypt_existing(path, backup_dir)
    old = version(path)
    check_not_newer(old)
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


def check_not_newer(found):
    """Stop before an older image opens a database a newer one has already changed: its code
    doesn't know the newer tables and columns, and could write data the newer version misreads."""
    if found is not None and found > SCHEMA_VERSION:
        raise SystemExit(f"This database was last opened by a newer version of the app (database v{found}; this image "
                         f"knows up to v{SCHEMA_VERSION}). Nothing was changed. Go back to the newer image (BUDGET_TAG in .env), "
                         "or restore a backup made before the update (see Backups in the README).")


def check_writable(folder, what):
    """A clear message when the app's user can't write where it keeps things, instead of a bare
    "unable to open database file". The app never changes owners itself."""
    folder = Path(folder)
    try:
        folder.mkdir(parents=True, exist_ok=True)
        probe = folder / f".write-check-{os.getpid()}"
        probe.write_bytes(b"")
        probe.unlink()
    except OSError:
        try:
            owner = f"user {folder.stat().st_uid}, group {folder.stat().st_gid}"
        except OSError:
            owner = "someone else"
        uid = os.getuid() if hasattr(os, "getuid") else "?"
        gid = os.getgid() if hasattr(os, "getgid") else "?"
        raise SystemExit(f"Can't write to {folder} ({what}). It belongs to {owner}, and the app runs as user {uid}, group {gid}. "
                         "Set PUID and PGID in .env to the folder's owner, or give the folder to the app's user once "
                         "(see Upgrading to 1.2 in the README).")


def restore(name, backup_dir):
    """Put a backup in place of the live database. Run it with the app stopped. The current
    database is kept in the backups folder first, so a restore can itself be undone."""
    folder = Path(backup_dir)
    copies = sorted(folder.glob("*.db"), key=lambda p: p.stat().st_mtime)
    if name == "latest":
        daily = [p for p in copies if p.name.startswith("budget-")]
        if not daily:
            raise SystemExit(f"No daily backups in {folder} yet.")
        src = daily[-1]
    else:
        src = folder / Path(name).name   # a name from the backups folder only
        if not src.is_file():
            raise SystemExit(f"No backup called {Path(name).name} in {folder}. Run restore without a name to list them.")
    conn = _open(src, key=not is_plaintext(src))
    try:
        found = conn.execute("PRAGMA user_version").fetchone()[0]
        ok = conn.execute("PRAGMA quick_check").fetchone()[0]
    except Exception:
        raise SystemExit(f"Can't open {src.name}. It may have been made with another encryption key.")
    finally:
        conn.close()
    if ok != "ok":
        raise SystemExit(f"{src.name} is damaged ({ok}). Pick another one.")
    check_not_newer(found)
    live = Path(DB_PATH)
    tmp = live.with_suffix(".restoring")
    shutil.copy2(src, tmp)   # copied first, so keeping the current database can never touch the source
    kept = None
    if live.exists():
        stamp, n = datetime.now().strftime("%Y-%m-%d-%H%M%S"), 1
        kept = folder / f"before-restore-{stamp}.db"
        while kept.exists():
            n += 1
            kept = folder / f"before-restore-{stamp}-{n}.db"
        try:
            cur = connect(live)
            try:
                backup(cur, folder, name=kept.name)
            finally:
                cur.close()
        except Exception:   # the live file itself may be the problem; keep it byte for byte
            shutil.copy2(live, kept)
    for side in (str(live) + "-wal", str(live) + "-shm"):
        if os.path.exists(side):
            os.unlink(side)
    os.replace(tmp, live)
    return src, kept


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
    if version < 8:
        _allow_savings_accounts(conn)
    if version < 11 and "ret_age" not in _columns(conn, "settings"):
        conn.execute("ALTER TABLE settings ADD COLUMN ret_age INTEGER")
        conn.execute("ALTER TABLE settings ADD COLUMN ret_at INTEGER NOT NULL DEFAULT 60")
        conn.execute("ALTER TABLE settings ADD COLUMN ret_return INTEGER NOT NULL DEFAULT 600")
    if version < 10 and "checking_now" not in _columns(conn, "settings"):
        conn.execute("ALTER TABLE settings ADD COLUMN checking_now INTEGER")
        conn.execute("ALTER TABLE settings ADD COLUMN checking_asof TEXT")
        conn.execute("ALTER TABLE settings ADD COLUMN debt_extra INTEGER NOT NULL DEFAULT 0")
    if version < 9:
        if "rollover" not in _columns(conn, "categories"):
            conn.execute("ALTER TABLE categories ADD COLUMN rollover INTEGER NOT NULL DEFAULT 0")
        if "budget_month" not in _columns(conn, "transactions"):
            conn.execute("ALTER TABLE transactions ADD COLUMN budget_month TEXT")
    if version < 13:
        _allow_irregular_pay(conn)
    # v14 after the v13 rebuild of incomes, for the same reason
    if version < 14 and "varies" not in _columns(conn, "incomes"):
        conn.execute("ALTER TABLE incomes ADD COLUMN varies INTEGER NOT NULL DEFAULT 0")
    # v12 runs after the v8 rebuild of accounts, so the new column isn't lost on old databases
    if version < 12 and "color" not in _columns(conn, "accounts"):
        conn.execute("ALTER TABLE accounts ADD COLUMN color TEXT")
    # v15: each savings account keeps its own balance and goal (they used to be two fixed settings)
    if version < 15 and "balance" not in _columns(conn, "accounts"):
        conn.execute("ALTER TABLE accounts ADD COLUMN balance INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE accounts ADD COLUMN goal INTEGER NOT NULL DEFAULT 0")
        for st in conn.execute("SELECT household_id, emergency, goal_emergency, savings, goal_savings FROM settings").fetchall():
            for kind, bal, goal in (("emergency", st[1], st[2]), ("hysa", st[3], st[4])):
                conn.execute("UPDATE accounts SET balance = ?, goal = ? WHERE id = (SELECT id FROM accounts WHERE household_id = ? "
                             "AND kind = ? ORDER BY position, id LIMIT 1)", (bal, goal, st[0], kind))
    # v16: a card payment can come out of a savings account (split payments are one row per source)
    if version < 16 and "from_id" not in _columns(conn, "payments"):
        conn.execute("ALTER TABLE payments ADD COLUMN from_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL")
    # v17: one purchase split across categories is saved as rows that share split_id
    if version < 17 and "split_id" not in _columns(conn, "transactions"):
        conn.execute("ALTER TABLE transactions ADD COLUMN split_id INTEGER")
    # v18: credit cards can have a limit, for a rough utilization percent
    if version < 18 and "credit_limit" not in _columns(conn, "accounts"):
        conn.execute("ALTER TABLE accounts ADD COLUMN credit_limit INTEGER NOT NULL DEFAULT 0")
    # v19: hourly pay (the paychecks table comes from SCHEMA, which runs before this)
    if version < 19 and "hourly_rate" not in _columns(conn, "incomes"):
        conn.execute("ALTER TABLE incomes ADD COLUMN hourly_rate INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE incomes ADD COLUMN shift_hours INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE incomes ADD COLUMN keep_pct INTEGER NOT NULL DEFAULT 0")
    # v20: sign-in protection (email, two-step sign-in); the new tables come from SCHEMA
    if version < 20 and "guide_step" not in _columns(conn, "settings"):
        conn.execute("ALTER TABLE settings ADD COLUMN guide_step TEXT")
    if version < 20 and "email" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN email TEXT")
        conn.execute("ALTER TABLE users ADD COLUMN totp_secret TEXT")
        conn.execute("ALTER TABLE users ADD COLUMN totp_on INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE users ADD COLUMN backup_codes TEXT")
    if version < 21 and "totp_step" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN totp_step INTEGER NOT NULL DEFAULT -1")
    if version < 22 and "server_admin" not in _columns(conn, "users"):
        # Admin used to mean the whole server. Only the first admin, the one who ran setup, keeps that;
        # anyone else made admin (like someone invited to start their own budget) runs just their household.
        conn.execute("ALTER TABLE users ADD COLUMN server_admin INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE users SET server_admin = 1 WHERE id = (SELECT MIN(id) FROM users WHERE is_admin = 1)")
    if version < 23 and "kind_label" not in _columns(conn, "accounts"):
        conn.execute("ALTER TABLE accounts ADD COLUMN kind_label TEXT")
    if version < 23 and "balance_from" not in _columns(conn, "accounts"):
        conn.execute("ALTER TABLE accounts ADD COLUMN balance_from TEXT")
    if version < 23 and "checking_from" not in _columns(conn, "months"):
        conn.execute("ALTER TABLE months ADD COLUMN checking_from TEXT")
    if version < 24 and "added_by" not in _columns(conn, "transactions"):
        conn.execute("ALTER TABLE transactions ADD COLUMN added_by INTEGER REFERENCES users(id) ON DELETE SET NULL")
    for col in ("checking_tx", "checking_pay"):
        if version < 25 and col not in _columns(conn, "settings"):
            conn.execute(f"ALTER TABLE settings ADD COLUMN {col} INTEGER")
    # Checked by column, not version, so it can land in any order with other upgrades.
    if "payday" not in _columns(conn, "income_log"):   # empty for every existing row: nothing else changes
        conn.execute("ALTER TABLE income_log ADD COLUMN payday TEXT")
    if "pw_upgrade" not in _columns(conn, "users"):
        conn.execute("ALTER TABLE users ADD COLUMN pw_upgrade INTEGER NOT NULL DEFAULT 0")
    if "last_seen" not in _columns(conn, "sessions"):
        conn.execute("ALTER TABLE sessions ADD COLUMN last_seen INTEGER NOT NULL DEFAULT 0")
        conn.execute("ALTER TABLE sessions ADD COLUMN auth_at INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE sessions SET last_seen = CAST(strftime('%s', 'now') AS INTEGER)")   # nobody is signed out by the upgrade
    if "csv_columns" not in _columns(conn, "accounts"):   # the columns picked for a bank's CSV
        conn.execute("ALTER TABLE accounts ADD COLUMN csv_columns TEXT")
    if version < 27 and "import_id" not in _columns(conn, "transactions"):   # the imports table comes from SCHEMA
        conn.execute("ALTER TABLE transactions ADD COLUMN import_id INTEGER REFERENCES imports(id) ON DELETE SET NULL")
    conn.execute("CREATE INDEX IF NOT EXISTS tx_import ON transactions(import_id)")
    # v28: oidc_links comes from SCHEMA
    if version < 29:
        _add_not_spending(conn)
    if "email_ok" not in _columns(conn, "users"):   # v30: addresses already in use keep working
        conn.execute("ALTER TABLE users ADD COLUMN email_ok INTEGER NOT NULL DEFAULT 0")
        conn.execute("UPDATE users SET email_ok = 1 WHERE email IS NOT NULL AND email <> ''")
    if "account_id" not in _columns(conn, "goals"):   # v31: empty for goals already there, so no number changes until someone picks
        conn.execute("ALTER TABLE goals ADD COLUMN account_id INTEGER REFERENCES accounts(id) ON DELETE SET NULL")
    if "trip_id" not in _columns(conn, "transactions"):   # v32
        conn.execute("ALTER TABLE transactions ADD COLUMN trip_id INTEGER REFERENCES trips(id) ON DELETE SET NULL")
    if version < SCHEMA_VERSION:
        conn.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")


def _add_not_spending(conn):
    """v29: every household gets a category that doesn't count, for a purchase that should change a
    card's balance but not the budget. Some households had none, or only Paid back. Added once and
    without store rules, so no purchase is filed into it on its own. Someone can still delete it."""
    for (hh,) in conn.execute("SELECT id FROM households WHERE NOT EXISTS (SELECT 1 FROM categories c "
                              "WHERE c.household_id = households.id AND c.counts = 0 AND c.name != 'Paid back')").fetchall():
        pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM categories WHERE household_id = ?", (hh,)).fetchone()[0]
        conn.execute("INSERT INTO categories (household_id, name, monthly_limit, counts, position) VALUES (?, 'Not spending', 0, 0, ?)",
                     (hh, pos))


def _allow_savings_accounts(conn):
    """v8: accounts can be an emergency fund or high-yield savings. SQLite can't change a CHECK
    rule in place, so the accounts table is copied into a new one with the wider rule, ids kept.
    Then every household gets one account of each savings kind."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'accounts'").fetchone()[0]
    if "'emergency'" not in sql:
        conn.commit()
        conn.execute("PRAGMA foreign_keys = OFF")
        conn.executescript("BEGIN;\n" + """CREATE TABLE accounts_new (
  id INTEGER PRIMARY KEY,
  household_id INTEGER NOT NULL REFERENCES households(id),
  name TEXT NOT NULL,
  kind TEXT NOT NULL CHECK (kind IN ('credit', 'checking', 'cash', 'emergency', 'hysa')),
  csv_negative_is_spend INTEGER NOT NULL DEFAULT 1,
  position INTEGER NOT NULL DEFAULT 0
);""" + """
            INSERT INTO accounts_new (id, household_id, name, kind, csv_negative_is_spend, position)
              SELECT id, household_id, name, kind, csv_negative_is_spend, position FROM accounts;
            DROP TABLE accounts;
            ALTER TABLE accounts_new RENAME TO accounts;
            COMMIT;""")
        conn.execute("PRAGMA foreign_keys = ON")
        bad = conn.execute("PRAGMA foreign_key_check").fetchall()
        if bad:
            raise RuntimeError(f"accounts upgrade broke {len(bad)} references")
    for (hh,) in conn.execute("SELECT id FROM households").fetchall():
        for name, kind in (("Emergency fund", "emergency"), ("High-yield savings", "hysa")):
            if not conn.execute("SELECT 1 FROM accounts WHERE household_id = ? AND kind = ?", (hh, kind)).fetchone():
                pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM accounts WHERE household_id = ?", (hh,)).fetchone()[0]
                conn.execute("INSERT INTO accounts (household_id, name, kind, position) VALUES (?,?,?,?)", (hh, name, kind, pos))


def _allow_irregular_pay(conn):
    """v13: income can be paid by the job. Same copy-into-a-new-table step as v8, for incomes."""
    sql = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'incomes'").fetchone()[0]
    if "'irregular'" in sql:
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    conn.executescript("""BEGIN;
        CREATE TABLE incomes_new (
          id INTEGER PRIMARY KEY,
          household_id INTEGER NOT NULL REFERENCES households(id),
          name TEXT NOT NULL,
          amount INTEGER NOT NULL,
          schedule TEXT NOT NULL CHECK (schedule IN ('monthly', 'semimonthly', 'biweekly', 'weekly', 'irregular')),
          day1 INTEGER NOT NULL DEFAULT 1,
          day2 INTEGER,
          anchor TEXT,
          position INTEGER NOT NULL DEFAULT 0
        );
        INSERT INTO incomes_new (id, household_id, name, amount, schedule, day1, day2, anchor, position)
          SELECT id, household_id, name, amount, schedule, day1, day2, anchor, position FROM incomes;
        DROP TABLE incomes;
        ALTER TABLE incomes_new RENAME TO incomes;
        COMMIT;""")
    conn.execute("PRAGMA foreign_keys = ON")


def savings_effect(conn, hh, account_id, amount, sign=1):
    """A purchase paid from a savings account takes `amount` off that account's balance (sign=1),
    or puts it back when the purchase is removed or changed (sign=-1). It can go below zero: an
    overdrawn account shows how far under it is, and an undo puts back exactly what was taken."""
    conn.execute("UPDATE accounts SET balance = balance - ? WHERE id = ? AND household_id = ? AND kind IN ('emergency', 'hysa')",
                 (sign * amount, account_id, hh))


def create_household(conn, name):
    cur = conn.execute("INSERT INTO households (name) VALUES (?)", (name,))
    hh = cur.lastrowid
    conn.execute("INSERT INTO settings (household_id) VALUES (?)", (hh,))
    pos = 0
    for i, (cname, limit, counts, patterns) in enumerate(c for c in DEFAULT_CATEGORIES if not c[2]):   # only "Not spending"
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


def add_user(conn, username, household_name, password_hash=None, is_admin=False, can_edit=True, server_admin=False):
    hh = household_id(conn, household_name)
    cur = conn.execute("INSERT INTO users (username, household_id, password_hash, is_admin, can_edit, server_admin, prefs) VALUES (?,?,?,?,?,?,'{\"welcomed\": false}')",
                       (username.strip().lower(), hh, password_hash, int(is_admin or server_admin), int(can_edit or is_admin or server_admin),
                        int(server_admin)))
    conn.commit()
    return cur.lastrowid


def add_user_to(conn, username, household, password_hash=None, is_admin=False, can_edit=True):
    """Add a user to a household by id (no lookup by name, so names can't be mixed up)."""
    cur = conn.execute("INSERT INTO users (username, household_id, password_hash, is_admin, can_edit, prefs) VALUES (?,?,?,?,?,'{\"welcomed\": false}')",
                       (username.strip().lower(), household, password_hash, int(is_admin), int(can_edit or is_admin)))
    conn.commit()
    return cur.lastrowid


def unused_household_name(conn, name):
    """The name, or the name with a number after it when another household already has it."""
    base, n, out = name.strip()[:56] or "My budget", 2, name.strip()[:60] or "My budget"
    while conn.execute("SELECT 1 FROM households WHERE name = ? COLLATE NOCASE", (out,)).fetchone():
        out, n = f"{base} {n}", n + 1
    return out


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
    if tmp.exists():
        tmp.unlink()
    if _KEY:   # encrypted like the database itself
        _export(conn, tmp)
    else:
        dst = sqlite3.connect(tmp)
        with dst:
            conn.backup(dst)
        dst.close()
    os.replace(tmp, target)
    for old in sorted(folder.glob("budget-*.db"))[:-keep]:
        old.unlink()
    return target
