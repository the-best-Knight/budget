"""Spending's SQL: purchases (transactions), their splits, and the trip a purchase is on."""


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
