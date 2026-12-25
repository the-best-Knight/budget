"""Households and the people in them: their SQL. A new household starts with the default categories and a checking account."""
from ..domain.starter import DEFAULT_ACCOUNTS, DEFAULT_CATEGORIES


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
