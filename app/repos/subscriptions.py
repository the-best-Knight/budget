"""Bills and subscriptions' SQL: which ones there are, the charges already turned into purchases, and the
suggestions someone said no to."""
from .accounts import savings_effect


def active(conn, hh) -> list:
    return conn.execute("SELECT * FROM subscriptions WHERE household_id = ? AND active = 1", (hh,)).fetchall()


def mark_charged(conn, sub_id, day) -> bool:
    """Remember this charge. False when it was already posted, even if its purchase was deleted since."""
    return conn.execute("INSERT OR IGNORE INTO sub_charges (sub_id, date) VALUES (?, ?)", (sub_id, day.isoformat())).rowcount > 0


def add_purchase(conn, hh, sub, day) -> None:
    """The charge as a purchase on the subscription's account, taking it off a savings balance if paid from one."""
    conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id) "
                 "VALUES (?,?,?,?,?,?)", (hh, sub["account_id"], day.isoformat(), sub["name"], sub["amount"], sub["category_id"]))
    savings_effect(conn, hh, sub["account_id"], sub["amount"])


def bills_and_subscriptions(conn, hh) -> tuple:
    """Every bill and every subscription, paused ones too."""
    return ([dict(r) for r in conn.execute("SELECT name, amount, due_day FROM bills WHERE household_id = ?", (hh,))],
            [dict(r) for r in conn.execute("SELECT name, amount, every FROM subscriptions WHERE household_id = ?", (hh,))])


def dismissed(conn, hh) -> set:
    return {r[0] for r in conn.execute("SELECT key FROM found_dismissed WHERE household_id = ?", (hh,))}


def dismiss(conn, hh, key) -> None:
    conn.execute("INSERT OR IGNORE INTO found_dismissed (household_id, key) VALUES (?, ?)", (hh, key))


def undismiss(conn, hh, key) -> None:
    conn.execute("DELETE FROM found_dismissed WHERE household_id = ? AND key = ?", (hh, key))


def add_bill(conn, hh, name, amount, due_day, account_id) -> int:
    return conn.execute("INSERT INTO bills (household_id, name, amount, due_day, account_id, position) VALUES (?,?,?,?,?, "
                        "(SELECT COALESCE(MAX(position), -1) + 1 FROM bills WHERE household_id = ?))",
                        (hh, name, amount, due_day, account_id, hh)).lastrowid


def add_subscription(conn, hh, name, amount, every, start_date, account_id, category_id) -> int:
    return conn.execute("INSERT INTO subscriptions (household_id, name, amount, every, start_date, account_id, category_id, position) "
                        "VALUES (?,?,?,?,?,?,?, (SELECT COALESCE(MAX(position), -1) + 1 FROM subscriptions WHERE household_id = ?))",
                        (hh, name, amount, every, start_date, account_id, category_id, hh)).lastrowid


def bills(conn, hh) -> list:
    return [dict(r) for r in conn.execute("SELECT id, name, amount, due_day FROM bills WHERE household_id = ? ORDER BY position, id", (hh,))]


def paid_marks(conn, hh, month) -> dict:
    return {r[0]: bool(r[1]) for r in conn.execute("SELECT bill_id, paid FROM bill_marks WHERE household_id = ? AND month = ?", (hh, month))}
