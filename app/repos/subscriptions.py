"""Subscriptions' SQL: which ones are on, and the charges already turned into purchases."""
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
