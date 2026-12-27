"""Spending's SQL: purchases (transactions), their splits, trips and what a trip's settling added."""
from ..domain.spending import PAID_BACK, trip_totals


def _rows(conn, sql, *args):
    return [dict(r) for r in conn.execute(sql, args).fetchall()]



def purchase(conn, hh, row_id):
    return conn.execute("SELECT * FROM transactions WHERE id = ? AND household_id = ?", (row_id, hh)).fetchone()


def split_group(conn, hh, root):
    """Every part of a split purchase, first part first. An unsplit purchase is a group of one."""
    return conn.execute("SELECT id, amount FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?) ORDER BY id",
                        (hh, root, root)).fetchall()


def trip_of(conn, row_id):
    """The trip a purchase is on. A split one keeps it on its first part."""
    return conn.execute("SELECT r.trip_id FROM transactions t JOIN transactions r ON r.id = COALESCE(t.split_id, t.id) WHERE t.id = ?",
                        (row_id,)).fetchone()[0]


def trip_settled(conn, trip_id):
    return bool(trip_id) and bool(conn.execute("SELECT settled FROM trips WHERE id = ?", (trip_id,)).fetchone()[0])


def save_split(conn, hh, root, parts):
    """Write a split: the first part stays on the original row, the rest become rows of their own
    with the same store, date, card and budget month. One part puts it back together.
    parts is a list of (amount, category_id). Runs inside the caller's transaction."""
    keep = conn.execute("SELECT * FROM transactions WHERE id = ?", (root,)).fetchone()
    first_amount, first_cat = parts[0]
    sid = root if len(parts) > 1 else None
    conn.execute("DELETE FROM transactions WHERE household_id = ? AND split_id = ? AND id != ?", (hh, root, root))
    conn.execute("UPDATE transactions SET amount = ?, category_id = ?, split_id = ? WHERE id = ?", (first_amount, first_cat, sid, root))
    for amount, cat in parts[1:]:
        conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id, budget_month, split_id, added_by) "
                     "VALUES (?,?,?,?,?,?,?,?,?)", (hh, keep["account_id"], keep["date"], keep["description"], amount, cat,
                                                   keep["budget_month"], root, keep["added_by"]))


def trips(conn, hh):
    """Every trip with its purchases, the part of them being claimed, and what's been paid so far."""
    out = _rows(conn, "SELECT id, kind, name, start, end, expected, settled FROM trips WHERE household_id = ? ORDER BY settled IS NOT NULL, position DESC, id DESC", hh)
    buys = _rows(conn, "SELECT r.trip_id, r.id, r.date, r.description, SUM(t.amount) AS amount, SUM(CASE WHEN c.name = ? AND c.counts = 0 THEN t.amount ELSE 0 END) AS claim "
                 "FROM transactions r JOIN transactions t ON t.household_id = r.household_id AND (t.id = r.id OR t.split_id = r.id) "
                 "LEFT JOIN categories c ON c.id = t.category_id WHERE r.household_id = ? AND r.trip_id IS NOT NULL GROUP BY r.id ORDER BY r.date, r.id", PAID_BACK, hh)
    pays = _rows(conn, "SELECT id, trip_id, date, amount, note FROM trip_pay WHERE household_id = ? ORDER BY date, id", hh)
    for t in out:
        t["purchases"] = [b for b in buys if b["trip_id"] == t["id"]]
        t["pays"] = [p for p in pays if p["trip_id"] == t["id"]]
        t["cost"], t["received"] = trip_totals(t)
    return out


def add_income(conn, hh, day, amount, source):
    return conn.execute("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)",
                        (hh, day, amount, source)).lastrowid


def add_app_purchase(conn, hh, account_id, day, description, amount):
    """A purchase added by the app itself, not typed in by a person."""
    return conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, added_by) VALUES (?,?,?,?,?,NULL)",
                        (hh, account_id, day, description, amount)).lastrowid


def mark_trip_settled(conn, hh, trip_id, day, income_id, tx_id):
    conn.execute("UPDATE trips SET settled = ?, income_id = ?, tx_id = ? WHERE id = ? AND household_id = ?",
                 (day, income_id, tx_id, trip_id, hh))


def undo_trip_settlement(conn, hh, trip_id):
    """Take back what settling added (its income and its purchase) and mark the trip open."""
    t = conn.execute("SELECT income_id, tx_id FROM trips WHERE id = ?", (trip_id,)).fetchone()
    conn.execute("DELETE FROM income_log WHERE id = ? AND household_id = ?", (t["income_id"], hh))
    conn.execute("DELETE FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?)", (hh, t["tx_id"], t["tx_id"]))
    conn.execute("UPDATE trips SET settled = NULL, income_id = NULL, tx_id = NULL WHERE id = ? AND household_id = ?", (trip_id, hh))


def trip_purchase_count(conn, hh, trip_id):
    """How many purchases are on a trip. A split one counts once: only its first part has the trip."""
    return conn.execute("SELECT COUNT(*) FROM transactions WHERE household_id = ? AND trip_id = ?", (hh, trip_id)).fetchone()[0]


def delete_trip(conn, hh, trip_id):
    conn.execute("DELETE FROM trips WHERE id = ? AND household_id = ?", (trip_id, hh))


def settled_trips(conn, hh, month):
    """Every settled trip: its name, the income settling it added, and whether any of its purchases (split
    parts too), the money paid for it or the purchase settling it added is in this month."""
    return _rows(conn, "SELECT t.name, t.income_id, "
                 "EXISTS (SELECT 1 FROM transactions x WHERE x.household_id = t.household_id AND COALESCE(x.budget_month, substr(x.date, 1, 7)) = ? "
                 "AND (COALESCE(x.split_id, x.id) = t.tx_id OR COALESCE(x.split_id, x.id) IN (SELECT r.id FROM transactions r WHERE r.trip_id = t.id))) "
                 "OR EXISTS (SELECT 1 FROM trip_pay p WHERE p.trip_id = t.id AND substr(p.date, 1, 7) = ?) AS in_month "
                 "FROM trips t WHERE t.household_id = ? AND t.settled IS NOT NULL ORDER BY t.position DESC, t.id DESC", month, month, hh)


def settled_purchases(conn, hh):
    """Every purchase on a settled trip, split parts too: its id, category_id and the trip's name."""
    return _rows(conn, "SELECT x.id, x.category_id, t.name AS trip FROM trips t JOIN transactions r ON r.trip_id = t.id "
                 "JOIN transactions x ON x.id = r.id OR x.split_id = r.id WHERE t.household_id = ? AND x.household_id = t.household_id "
                 "AND t.settled IS NOT NULL ORDER BY t.id, x.id", hh)


def trip_that_added_purchase(conn, hh, row_id):
    """The name of the settled trip whose settling added this purchase (or the purchase it's a split part of), or None."""
    row = conn.execute("SELECT t.name FROM trips t JOIN transactions x ON t.tx_id = COALESCE(x.split_id, x.id) "
                       "WHERE x.id = ? AND t.household_id = ? AND t.settled IS NOT NULL", (row_id, hh)).fetchone()
    return row[0] if row else None


def trip_that_added_income(conn, hh, income_id):
    """The name of the settled trip whose settling added this income, or None."""
    row = conn.execute("SELECT name FROM trips WHERE income_id = ? AND household_id = ? AND settled IS NOT NULL", (income_id, hh)).fetchone()
    return row[0] if row else None


def category(conn, hh, category_id):
    return conn.execute("SELECT name, counts FROM categories WHERE id = ? AND household_id = ?", (category_id, hh)).fetchone()


def purchases_since(conn, hh, day):
    """Purchases from `day` on, a split one as a single row, with the month each counts in. Left out: ones on a
    trip, and ones in a category that doesn't count (card payments, moves, bills kept out of the budget)."""
    return _rows(conn, "SELECT MIN(t.id) AS id, t.date, t.description, SUM(t.amount) AS amount, t.account_id, "
                       "CASE WHEN COUNT(*) = 1 THEN t.category_id END AS category_id, "
                       "COALESCE(t.budget_month, substr(t.date, 1, 7)) AS month "
                       "FROM transactions t LEFT JOIN categories c ON c.id = t.category_id "
                       "WHERE t.household_id = ? AND t.date >= ? AND COALESCE(c.counts, 1) "
                       "AND NOT EXISTS (SELECT 1 FROM transactions r WHERE r.id = COALESCE(t.split_id, t.id) AND r.trip_id IS NOT NULL) "
                       "GROUP BY COALESCE(t.split_id, t.id)", hh, day)


def not_spending_category(conn, hh):
    """The household's category for purchases that don't count in the budget, made again if it was removed."""
    row = conn.execute("SELECT id FROM categories WHERE household_id = ? AND counts = 0 AND name != ? ORDER BY name != 'Not spending', id LIMIT 1",
                       (hh, PAID_BACK)).fetchone()
    if row:
        return row[0]
    return conn.execute("INSERT INTO categories (household_id, name, monthly_limit, counts, position) VALUES (?, 'Not spending', 0, 0, "
                        "(SELECT COALESCE(MAX(position), -1) + 1 FROM categories WHERE household_id = ?))", (hh, hh)).lastrowid


def set_category(conn, hh, row_id, category_id):
    """Put a purchase, with every part of a split one, in a category."""
    conn.execute("UPDATE transactions SET category_id = ? WHERE household_id = ? AND (id = ? OR split_id = ?)", (category_id, hh, row_id, row_id))


def rules(conn, hh):
    """Store rules as (pattern, category_id), in order."""
    return [tuple(r) for r in conn.execute("SELECT pattern, category_id FROM rules WHERE household_id = ? ORDER BY position, id", (hh,))]


def not_counting(conn, hh):
    """The categories that don't count in the budget."""
    return {r[0] for r in conn.execute("SELECT id FROM categories WHERE household_id = ? AND counts = 0", (hh,))}
