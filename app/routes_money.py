"""Purchases, splits, pay, search, CSV import, bills marked paid, ordering, and the generic add/change/remove routes, which must come last."""
from fastapi import APIRouter

from . import demo
from .core import *  # noqa: F401,F403

router = APIRouter()


class SplitPart(BaseModel):
    amount: int = Field(ge=-MONEY, le=MONEY)
    category_id: Optional[int] = None


class SplitIn(BaseModel):
    parts: list[SplitPart] = Field(min_length=1, max_length=20)


@router.post("/api/transactions/{row_id}/split")
def split_purchase(row_id: int, body: SplitIn, c=Depends(ctx)):
    """Split one purchase across categories, or change or undo a split. The parts must add up
    to the purchase's total. Each part is its own row (same store, date and card), so budgets,
    reports and card balances need nothing special. One part puts it back together."""
    conn, hh = c
    _owned(conn, "transactions", row_id, hh)
    tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (row_id,)).fetchone()
    root = tx["split_id"] or tx["id"]
    group = conn.execute("SELECT id, amount FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?) ORDER BY id",
                         (hh, root, root)).fetchall()
    total = sum(r["amount"] for r in group)
    if sum(p.amount for p in body.parts) != total:
        raise HTTPException(422, f"The parts need to add up to {total / 100:,.2f}.")
    if any(p.amount == 0 for p in body.parts):
        raise HTTPException(422, "Each part needs an amount.")
    for p in body.parts:
        _owned(conn, "categories", p.category_id, hh)
    first = body.parts[0]
    trip_open(conn, _trip_of(conn, root))
    keep = conn.execute("SELECT * FROM transactions WHERE id = ?", (root,)).fetchone()
    sid = root if len(body.parts) > 1 else None
    with conn:   # same total on the same card, so savings balances don't change
        conn.execute("DELETE FROM transactions WHERE household_id = ? AND split_id = ? AND id != ?", (hh, root, root))
        conn.execute("UPDATE transactions SET amount = ?, category_id = ?, split_id = ? WHERE id = ?", (first.amount, first.category_id, sid, root))
        for p in body.parts[1:]:
            conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id, budget_month, split_id, added_by) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (hh, keep["account_id"], keep["date"], keep["description"], p.amount, p.category_id,
                                                       keep["budget_month"], root, keep["added_by"]))
    return {"ok": True, "id": root}


PAID_BACK = "Paid back"


def _trip_of(conn, row_id):
    """The trip a purchase is on. A split one keeps it on its first part."""
    return conn.execute("SELECT r.trip_id FROM transactions t JOIN transactions r ON r.id = COALESCE(t.split_id, t.id) WHERE t.id = ?", (row_id,)).fetchone()[0]


class PaidBackIn(BaseModel):
    amount: int = Field(ge=0, le=MONEY)   # 0 means nobody's paying it back after all
    extra_as_income: bool = False   # they sent more than it cost: all of it is paid back, the rest is income


def _paid_back_category(conn, hh):
    """The household's "Paid back" category, made the first time someone uses it. It doesn't count
    toward the budget, like Not spending, but has its own name so a split reads plainly."""
    row = conn.execute("SELECT id FROM categories WHERE household_id = ? AND name = ? AND counts = 0 ORDER BY id LIMIT 1",
                       (hh, PAID_BACK)).fetchone()
    if row:
        return row[0]
    pos = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM categories WHERE household_id = ?", (hh,)).fetchone()[0]
    return conn.execute("INSERT INTO categories (household_id, name, monthly_limit, counts, position) VALUES (?, ?, 0, 0, ?)",
                        (hh, PAID_BACK, pos)).lastrowid


@router.post("/api/transactions/{row_id}/paid-back")
def paid_back(row_id: int, body: PaidBackIn, c=Depends(ctx)):
    """Someone's paying you back part (or all) of a purchase, like a friend's half of dinner. That part
    moves into Paid back, so the budget counts only your share while the card still owes all of it.
    The money that comes back needs no entry: it lands in checking. Calling it again changes the
    amount; 0 puts the purchase back together."""
    conn, hh = c
    _owned(conn, "transactions", row_id, hh)
    tx = conn.execute("SELECT * FROM transactions WHERE id = ?", (row_id,)).fetchone()
    root = tx["split_id"] or tx["id"]
    group = conn.execute("SELECT * FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?) ORDER BY id",
                         (hh, root, root)).fetchall()
    total = sum(r["amount"] for r in group)
    if total <= 0:
        raise HTTPException(422, "Only a purchase can be paid back, not a refund.")
    trip_open(conn, _trip_of(conn, root))
    extra = body.amount - total if body.amount > total else 0
    if extra and not body.extra_as_income:
        raise HTTPException(422, f"That's more than the purchase. It was {total / 100:,.2f}.")
    amount = body.amount - extra
    income_id = None
    with conn:
        pb = _paid_back_category(conn, hh)
        mine = [r for r in group if r["category_id"] != pb]
        if len(mine) > 1:
            raise HTTPException(409, "This purchase is split into categories. Use the split to set how much is paid back.")
        cat = mine[0]["category_id"] if mine else None   # all of it was paid back before: let the rules pick again
        parts = [(total - amount, cat), (amount, pb)]
        parts = [p for p in parts if p[0]]   # same total on the same card, so savings balances don't change
        keep = conn.execute("SELECT * FROM transactions WHERE id = ?", (root,)).fetchone()
        sid = root if len(parts) > 1 else None
        conn.execute("DELETE FROM transactions WHERE household_id = ? AND split_id = ? AND id != ?", (hh, root, root))
        conn.execute("UPDATE transactions SET amount = ?, category_id = ?, split_id = ? WHERE id = ?", (parts[0][0], parts[0][1], sid, root))
        for amount, cid in parts[1:]:
            conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, category_id, budget_month, split_id, added_by) "
                         "VALUES (?,?,?,?,?,?,?,?,?)", (hh, keep["account_id"], keep["date"], keep["description"], amount, cid,
                                                       keep["budget_month"], root, keep["added_by"]))
        if extra:   # the part over what it cost is money in, like a tip they covered
            income_id = conn.execute("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)",
                                     (hh, keep["date"], extra, keep["description"][:42].rstrip() + " (extra paid back)")).lastrowid   # fits the 60-letter income name
    return {"ok": True, "id": root, "category_id": pb, "income_id": income_id}


@router.post("/api/transactions/{row_id}/trip")
def on_trip(row_id: int, body: OnTripIn, c=Depends(ctx)):
    """Put a purchase on a trip, or take it off. On a trip all of it goes to Paid back, unless part of it
    already was (then just that part gets claimed). Off the trip, it counts in the budget again."""
    conn, hh = c
    _owned(conn, "transactions", row_id, hh)
    _owned(conn, "trips", body.trip_id, hh)
    tx = conn.execute("SELECT id, split_id FROM transactions WHERE id = ?", (row_id,)).fetchone()
    root = tx["split_id"] or tx["id"]
    was = _trip_of(conn, root)
    trip_open(conn, was)
    trip_open(conn, body.trip_id)
    if body.trip_id == was:
        return {"ok": True}
    group = conn.execute("SELECT t.amount, COALESCE(c.name = ? AND c.counts = 0, 0) AS back FROM transactions t LEFT JOIN categories c ON c.id = t.category_id "
                         "WHERE t.household_id = ? AND (t.id = ? OR t.split_id = ?)", (PAID_BACK, hh, root, root)).fetchall()
    if body.trip_id is None:
        paid_back(root, PaidBackIn(amount=0), c)
    elif not any(r["back"] for r in group):
        paid_back(root, PaidBackIn(amount=max(0, sum(r["amount"] for r in group))), c)
    with conn:
        conn.execute("UPDATE transactions SET trip_id = ? WHERE id = ? AND household_id = ?", (body.trip_id, root, hh))
    return {"ok": True}


@router.post("/api/trips/{trip_id}/settle")
def settle_trip(trip_id: int, c=Depends(ctx)):
    """All the money for a trip is in. What came in past the cost is income. What wasn't covered is your own
    spending, so it goes in as a checking purchase: the card owes the whole trip and the budget left it out."""
    conn, hh = c
    _owned(conn, "trips", trip_id, hh)
    trip_open(conn, trip_id)
    t = next(x for x in trips(conn, hh) if x["id"] == trip_id)
    diff, today = t["received"] - t["cost"], date.today().isoformat()
    with conn:
        inc = tx = None
        if diff > 0:
            inc = conn.execute("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)",
                               (hh, today, diff, t["name"][:52].rstrip() + " (extra)")).lastrowid
        if diff < 0:
            chk = conn.execute("SELECT id FROM accounts WHERE household_id = ? AND kind = 'checking' ORDER BY position, id LIMIT 1", (hh,)).fetchone()
            tx = conn.execute("INSERT INTO transactions (household_id, account_id, date, description, amount, added_by) VALUES (?,?,?,?,?,NULL)",
                              (hh, chk[0], today, t["name"][:90].rstrip() + " (not paid back)", -diff)).lastrowid
        conn.execute("UPDATE trips SET settled = ?, income_id = ?, tx_id = ? WHERE id = ? AND household_id = ?", (today, inc, tx, trip_id, hh))
    return {"ok": True, "difference": diff}


@router.post("/api/trips/{trip_id}/open")
def open_trip(trip_id: int, c=Depends(ctx)):
    """Undo settling: what it added comes back out."""
    conn, hh = c
    _owned(conn, "trips", trip_id, hh)
    t = conn.execute("SELECT income_id, tx_id FROM trips WHERE id = ?", (trip_id,)).fetchone()
    with conn:
        conn.execute("DELETE FROM income_log WHERE id = ? AND household_id = ?", (t["income_id"], hh))
        conn.execute("DELETE FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?)", (hh, t["tx_id"], t["tx_id"]))
        conn.execute("UPDATE trips SET settled = NULL, income_id = NULL, tx_id = NULL WHERE id = ? AND household_id = ?", (trip_id, hh))
    return {"ok": True}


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
        t["cost"] = sum(b["claim"] for b in t["purchases"])
        t["received"] = sum(p["amount"] for p in t["pays"])
    return out


@router.put("/api/incomes/{income_id}/parts")
def set_pay_parts(income_id: int, body: PayPartsIn, c=Depends(ctx)):
    """Replace what a paycheck is made of, all at once, like when an LES is read."""
    conn, hh = c
    _owned(conn, "incomes", income_id, hh)
    with conn:
        conn.execute("DELETE FROM pay_parts WHERE household_id = ? AND income_id = ?", (hh, income_id))
        conn.executemany("INSERT INTO pay_parts (household_id, income_id, name, amount, position) VALUES (?,?,?,?,?)",
                         [(hh, income_id, n, a, i) for i, (n, a) in enumerate(body.parts)])
    return {"ok": True}


@router.put("/api/paychecks")
def put_paycheck(body: PaycheckIn, c=Depends(ctx)):
    """Hours worked for one hourly payday. Saving again replaces them."""
    conn, hh = c
    _owned(conn, "incomes", body.income_id, hh)
    inc = dict(conn.execute("SELECT * FROM incomes WHERE id = ?", (body.income_id,)).fetchone())
    if not inc["hourly_rate"]:
        raise HTTPException(422, "Turn on paid by the hour for this pay first.")
    with conn:
        conn.execute("INSERT INTO paychecks (household_id, income_id, payday, shifts) VALUES (?,?,?,?) "
                     "ON CONFLICT(income_id, payday) DO UPDATE SET shifts = excluded.shifts",
                     (hh, body.income_id, body.payday, json.dumps(body.shifts)))
    return plan.hourly_estimate(inc, body.shifts)


@router.delete("/api/paychecks/{income_id}/{payday}")
def delete_paycheck(income_id: int, payday: str, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, "incomes", income_id, hh)
    with conn:
        conn.execute("DELETE FROM paychecks WHERE household_id = ? AND income_id = ? AND payday = ?", (hh, income_id, payday))
    return {"ok": True}


@router.post("/api/payday")
def payday_in(body: PayInIn, c=Depends(ctx)):
    """A paycheck came in. Logs it, learns the take-home share from hourly pay, and keeps the
    usual amount current: pay that changes follows the average of the last 3 real checks, and
    fixed pay changes only when you say so. The reply carries what's needed to undo all of it."""
    conn, hh = c
    _owned(conn, "incomes", body.income_id, hh)
    inc = dict(conn.execute("SELECT * FROM incomes WHERE id = ?", (body.income_id,)).fetchone())
    # two phones showing the same payday: the second tap shouldn't count the check again
    d = date.fromisoformat(body.payday)
    if conn.execute("SELECT 1 FROM income_log WHERE household_id = ? AND source = ? AND COALESCE(payday, date) = ?", (hh, inc["name"], body.payday)).fetchone():
        raise HTTPException(409, f"{inc['name']} for {d:%b} {d.day} is already logged.")
    with conn:
        log_id = conn.execute("INSERT INTO income_log (household_id, date, amount, source) VALUES (?,?,?,?)",
                              (hh, body.payday, body.amount, inc["name"])).lastrowid
        _learn_keep(conn, hh, inc["name"], body.payday, body.amount)
        usual = inc["amount"]
        if inc["varies"] or inc["hourly_rate"]:
            last = [r[0] for r in conn.execute("SELECT amount FROM income_log WHERE household_id = ? AND source = ? "
                                               "ORDER BY date DESC, id DESC LIMIT 3", (hh, inc["name"]))]
            usual = round(sum(last) / len(last))
        elif body.make_usual:
            usual = body.amount
        if usual != inc["amount"]:
            conn.execute("UPDATE incomes SET amount = ? WHERE id = ?", (usual, inc["id"]))
    return {"log_id": log_id, "income_id": inc["id"], "prev_amount": inc["amount"], "prev_keep": inc["keep_pct"], "usual": usual}


@router.post("/api/payday/undo")
def payday_undo(body: PayUndoIn, c=Depends(ctx)):
    """Undo a logged paycheck: remove it and put back the usual amount and take-home share."""
    conn, hh = c
    _owned(conn, "income_log", body.log_id, hh)
    _owned(conn, "incomes", body.income_id, hh)
    with conn:
        conn.execute("DELETE FROM income_log WHERE id = ?", (body.log_id,))
        conn.execute("UPDATE incomes SET amount = ?, keep_pct = ? WHERE id = ?", (body.prev_amount, body.prev_keep, body.income_id))
    return {"ok": True}


def _learn_keep(conn, hh, source, day, net):
    """A real hourly paycheck came in: compare it with the estimate from its hours and remember
    the share kept after taxes, so the next estimate is closer."""
    row = conn.execute("SELECT i.*, p.shifts FROM incomes i JOIN paychecks p ON p.income_id = i.id "
                       "WHERE i.household_id = ? AND i.name = ? AND p.payday = ? AND i.hourly_rate > 0", (hh, source, day)).fetchone()
    if not row:
        return
    gross = plan.hourly_estimate(dict(row), json.loads(row["shifts"]))["gross"]
    if gross > 0:
        conn.execute("UPDATE incomes SET keep_pct = ? WHERE id = ?", (max(5000, min(10000, round(net * 10000 / gross))), row["id"]))


@router.get("/api/search")
def search(q: str = "", c=Depends(ctx)):
    """Purchases in every month that match the store, category, card or amount. Newest first."""
    conn, hh = c
    q = q.strip()[:60]
    if len(q) < 2:
        return {"results": [], "more": False}
    rules = [(r["pattern"], r["category_id"]) for r in
             conn.execute("SELECT pattern, category_id FROM rules WHERE household_id = ? ORDER BY position, id", (hh,))]
    cats = {r[0]: r[1] for r in conn.execute("SELECT id, name FROM categories WHERE household_id = ?", (hh,))}
    try:
        cents = round(float(q.replace("$", "").replace(",", "")) * 100)
    except ValueError:
        cents = None
    rows = _rows(conn, "SELECT id, account_id, date, description, amount, category_id, budget_month, split_id, added_by "
                       "FROM transactions WHERE household_id = ?", hh)
    low = q.lower()
    out = []
    for r in rows:
        r["auto_category_id"] = rules_mod.categorize(r["description"], r["category_id"], rules)
        cat = cats.get(r["auto_category_id"]) or ""
        if (low in r["description"].lower() or low in cat.lower() or (cents is not None and abs(r["amount"]) == cents)):
            out.append(r)
    # a match on one part of a split brings the whole purchase along
    roots = {r["split_id"] for r in out if r["split_id"]}
    have = {r["id"] for r in out}
    for r in rows:
        if r["id"] not in have and (r["split_id"] in roots or r["id"] in roots):
            r.setdefault("auto_category_id", rules_mod.categorize(r["description"], r["category_id"], rules))
            out.append(r); have.add(r["id"])
    out.sort(key=lambda r: (r["date"], r["id"]), reverse=True)
    return {"results": out[:500], "more": len(out) > 500}




PREVIEW_ROWS = 500   # a month or two from one bank


def _sample(conn, hh, body):
    """The demo's "Try a sample bank file": built from this visitor's own copy, so it has rows
    already logged, rows logged under another name or a few days off, and rows that are missing."""
    if body.sample:
        if not demo.ON:
            raise HTTPException(403, "The sample bank file is only in the demo.")
        body.csv = demo.sample_bank_csv(conn, hh, body.account_id)
        body.file_name = "sample-bank.csv"


def _import_plan(conn, hh, body):
    """Read the file the way an import would: which columns, which sign, and the rows.
    Returns (account row, table, start, columns, how, negative_is_spend). how is "chosen"
    (picked in the preview), "saved" (what worked last time for this account) or "guessed"."""
    acct = conn.execute("SELECT id, csv_negative_is_spend, csv_columns FROM accounts WHERE id = ? AND household_id = ?",
                        (body.account_id, hh)).fetchone()
    if not acct:
        raise HTTPException(404, "No such account.")
    neg = bool(acct["csv_negative_is_spend"]) if body.negative_is_spend is None else body.negative_is_spend
    try:
        table = importer.read_table(body.csv)
        if body.columns is not None:
            start, cols, how = importer.locate(table, body.columns.model_dump())
        else:
            saved = json.loads(acct["csv_columns"]) if acct["csv_columns"] else None
            start, cols, how = importer.locate(table, saved) if saved else importer.locate(table)
            if saved and how == "chosen":
                how = "saved"
    except importer.CsvError as e:
        raise HTTPException(422, str(e))
    return acct, table, start, cols, how, neg


def _likely_header(table):
    """When no header can be guessed: the first of the top rows with three or more filled cells
    that aren't dates or amounts, so people can pick the columns themselves. Its index, or None."""
    for i, raw in enumerate(table[:importer.HEADER_ROWS]):
        cells = [c.strip() for c in raw if c.strip()]
        if len(cells) < 3:
            continue
        def plain_text(c):
            for f in (importer.parse_date, importer.parse_amount):
                try:
                    f(c)
                    return False
                except ValueError:
                    pass
            return True
        if all(plain_text(c) for c in cells):
            return i
    return None


def _header_list(table, raw_header, start):
    """Each header column with an example value from the first rows under it."""
    out, seen = [], set()
    for i, label in enumerate(raw_header):
        name = label.strip().lower()
        if not name or name in seen:
            continue
        seen.add(name)
        example = next((r[i].strip() for r in table[start + 1:start + 11] if i < len(r) and r[i].strip()), "")
        out.append({"name": name, "label": label.strip()[:60], "example": example[:40]})
    return out


@router.post("/api/import/preview")
def import_preview(body: ImportIn, c=Depends(ctx)):
    """What an import of this file would add, without saving anything: the columns used, the
    first rows, and which ones are already here from an earlier import."""
    conn, hh = c
    _sample(conn, hh, body)
    try:
        acct, table, start, cols, how, neg = _import_plan(conn, hh, body)
    except HTTPException as e:
        if e.status_code != 422 or body.columns is not None:
            raise
        try:
            table = importer.read_table(body.csv)   # no header we know: let them pick the columns
        except importer.CsvError:
            raise e
        start = _likely_header(table)
        if start is None:
            raise
        neg = conn.execute("SELECT csv_negative_is_spend FROM accounts WHERE id = ? AND household_id = ?",
                           (body.account_id, hh)).fetchone()[0]
        return {"needs_columns": True, "message": e.detail, "headers": _header_list(table, table[start], start),
                "columns": None, "negative_is_spend": bool(neg)}
    rows, errors = importer.read_rows(table, start, cols, neg)
    have = importer.already_have(conn, hh, acct["id"], rows)
    found = importer.match(conn, hh, acct["id"], rows, have)
    status = [st for st, _ in found]
    fresh = [r for r, st in zip(rows, status) if st == "missing"]
    shown = [dict(r, n=n, have=status[n] in ("imported", "logged"), status=status[n], match=found[n][1])
             for n, r in enumerate(rows)][:PREVIEW_ROWS]
    return {
        "needs_columns": False, "how": how, "columns": cols, "negative_is_spend": neg,
        "headers": _header_list(table, table[start], start),
        "rows": shown,
        "count": len(rows), "new": len(fresh), "duplicates": len(rows) - len(fresh),
        "missing": status.count("missing"), "maybe": status.count("maybe"),
        "logged": status.count("logged") + status.count("imported"),
        "spent": sum(r["amount"] for r in fresh if r["amount"] > 0),
        "back": -sum(r["amount"] for r in fresh if r["amount"] < 0),
        "spent_count": sum(1 for r in fresh if r["amount"] > 0),
        "back_count": sum(1 for r in fresh if r["amount"] < 0),
        "months": sorted({r["date"][:7] for r in fresh}),
        "errors": errors[:20], "error_count": len(errors),
    }


@router.post("/api/import")
def import_csv(body: ImportIn, c=Depends(ctx)):
    """Add the file's rows to the account, skipping any already imported. The columns and sign
    that worked are kept on the account, so the next file from the same bank needs no picking."""
    conn, hh = c
    _sample(conn, hh, body)
    acct, table, start, cols, how, neg = _import_plan(conn, hh, body)
    rows, errors = importer.read_rows(table, start, cols, neg)
    found = importer.match(conn, hh, acct["id"], rows, importer.already_have(conn, hh, acct["id"], rows))
    # Never a second copy: rows already imported or matched to a purchase stay out even when picked.
    # A maybe goes in only when picked; with no pick, only the missing rows go in.
    allowed = {n for n, (st, _) in enumerate(found) if st in ("missing", "maybe")}
    fix, keep = set(body.fix), set(body.keep) - set(body.fix)
    pick = {n for n, (st, _) in enumerate(found) if st == "missing"} if body.add is None else set(body.add) & allowed
    pick -= fix | keep   # one tap per row: a purchase that's the same isn't added as well
    updated = importer.mark_matched(conn, hh, acct["id"], rows, found, keep, fix)
    conn.execute("UPDATE accounts SET csv_columns = ?, csv_negative_is_spend = ? WHERE id = ? AND household_id = ?",
                 (json.dumps(cols), int(neg), acct["id"], hh))
    name = re.sub(r"[\x00-\x1f]", "", (body.file_name or "").strip())[:120] or None
    import_id = conn.execute("INSERT INTO imports (household_id, account_id, file_name) VALUES (?,?,?)",
                             (hh, acct["id"], name)).lastrowid
    added, skipped = importer.store(conn, hh, acct["id"], rows, import_id, pick)
    if added:
        conn.execute("UPDATE imports SET added = ? WHERE id = ?", (added, import_id))
    else:   # nothing new: nothing to undo either
        conn.execute("DELETE FROM imports WHERE id = ?", (import_id,))
        import_id = None
    conn.commit()
    months = sorted({r["date"][:7] for r in rows})
    return {"added": added, "skipped": skipped, "updated": updated,
            "matched": sum(1 for n, (st, tx) in enumerate(found) if st == "logged" or (tx or {}).get("close") and n in fix | keep),
            "errors": errors[:20], "error_count": len(errors),
            "months": months, "import_id": import_id}


@router.get("/api/imports")
def recent_imports(c=Depends(ctx)):
    """The last few imports that still have purchases in them, newest first, for undoing one."""
    conn, hh = c
    rows = conn.execute(
        "SELECT i.id, i.account_id, i.file_name, i.added, i.created_at, "
        "(SELECT COUNT(*) FROM transactions t WHERE t.import_id = i.id AND t.household_id = i.household_id) AS still_here "
        "FROM imports i WHERE i.household_id = ? ORDER BY i.id DESC LIMIT 20", (hh,)).fetchall()
    return {"imports": [dict(r) for r in rows if r["still_here"]][:10]}


def _import_rows(conn, hh, import_id):
    """Ids of every row an import brought in, plus parts later split off them."""
    return [r[0] for r in conn.execute(
        "SELECT id FROM transactions WHERE household_id = ? AND (import_id = ? OR split_id IN "
        "(SELECT id FROM transactions WHERE household_id = ? AND import_id = ?))", (hh, import_id, hh, import_id))]


@router.delete("/api/imports/{import_id}")
def undo_import(import_id: int, c=Depends(ctx)):
    """Take a whole import back out. Purchases from it that were changed since go too, split parts
    included, since they came from the file. Importing the same file again brings them back."""
    conn, hh = c
    _owned(conn, "imports", import_id, hh)
    ids = _import_rows(conn, hh, import_id)
    with conn:   # imports and splits never touched savings balances, so there's nothing to put back
        conn.executemany("DELETE FROM transactions WHERE id = ? AND household_id = ?", [(i, hh) for i in ids])
        conn.execute("DELETE FROM imports WHERE id = ? AND household_id = ?", (import_id, hh))
    return {"removed": len(ids)}


@router.post("/api/transactions/categorize")
def categorize_many(body: CategorizeIn, c=Depends(ctx)):
    """Put several purchases in a category at once (or back to automatic with null). The page
    undoes it by sending each purchase's old category back."""
    conn, hh = c
    for ch in body.changes:
        _owned(conn, "transactions", ch.id, hh)
        _owned(conn, "categories", ch.category_id, hh)
    with conn:
        for ch in body.changes:
            conn.execute("UPDATE transactions SET category_id = ? WHERE id = ? AND household_id = ?", (ch.category_id, ch.id, hh))
    return {"changed": len(body.changes)}


# Generic routes last, so /api/import and /api/months/... match first.
class PaidIn(BaseModel):
    month: str
    paid: Optional[bool] = None   # None goes back to "paid once the due date passes"


@router.put("/api/bills/{bill_id}/paid")
def mark_paid(bill_id: int, body: PaidIn, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, "bills", bill_id, hh)
    month = _month(body.month)
    with conn:
        if body.paid is None:
            conn.execute("DELETE FROM bill_marks WHERE bill_id = ? AND month = ?", (bill_id, month))
        else:
            conn.execute("INSERT INTO bill_marks (household_id, bill_id, month, paid) VALUES (?,?,?,?) "
                         "ON CONFLICT(bill_id, month) DO UPDATE SET paid = excluded.paid", (hh, bill_id, month, int(body.paid)))
    return {"ok": True}


class OrderIn(BaseModel):
    ids: list[int] = Field(max_length=500)


@router.post("/api/goals/{goal_id}/move")
def move_goal(goal_id: int, body: GoalMoveIn, c=Depends(ctx)):
    """Put money in a bucket, or take it out (below zero). Only the change is sent, so two people
    adding at once both count. No account balance changes: the money is set aside where it already is."""
    conn, hh = c
    _owned(conn, "goals", goal_id, hh)
    if not body.amount:
        raise HTTPException(422, "Type an amount.")
    with conn:
        if not conn.execute("UPDATE goals SET saved = saved + ? WHERE id = ? AND household_id = ? AND saved + ? BETWEEN 0 AND ?",
                            (body.amount, goal_id, hh, body.amount, MONEY)).rowcount:
            raise HTTPException(422, "There isn\u2019t that much in it." if body.amount < 0 else "That\u2019s more than a bucket can hold.")
        conn.execute("INSERT INTO goal_log (household_id, goal_id, date, amount) VALUES (?,?,?,?)", (hh, goal_id, date.today().isoformat(), body.amount))
    return {"ok": True}


@router.put("/api/order/{kind}")
def reorder(kind: Literal["accounts", "categories", "bills"], body: OrderIn, c=Depends(ctx)):
    """Save a new order from drag and drop. The list holds the rows shown (each once, all yours);
    rows not in it, like savings accounts kept on their own card, keep their order after them."""
    conn, hh = c
    have = [r[0] for r in conn.execute(f"SELECT id FROM {kind} WHERE household_id = ? ORDER BY position, id", (hh,))]
    if len(body.ids) != len(set(body.ids)) or not set(body.ids) <= set(have):
        raise HTTPException(422, "The list doesn't match. Reload the page and try again.")
    order = list(body.ids) + [i for i in have if i not in set(body.ids)]
    with conn:
        for pos, row_id in enumerate(order):
            conn.execute(f"UPDATE {kind} SET position = ? WHERE id = ? AND household_id = ?", (pos, row_id, hh))
    return {"ok": True}


def _not_twice(conn, hh, data, me):
    """Two people in one household can both add the same purchase. Same amount within 3 days of
    another one (a split purchase counts as its total) asks first; the page sends duplicate_ok to add it anyway."""
    hit = conn.execute(
        "SELECT description, date, added_by FROM transactions WHERE household_id = ? AND (split_id IS NULL OR split_id = id) "
        "AND abs(julianday(date) - julianday(?)) <= 3 "
        "AND amount + COALESCE((SELECT SUM(p.amount) FROM transactions p WHERE p.split_id = transactions.id AND p.id != transactions.id), 0) = ? "
        "ORDER BY abs(julianday(date) - julianday(?)) LIMIT 1",
        (hh, data["date"], data["amount"], data["date"])).fetchone()
    if hit:
        d = date.fromisoformat(hit["date"])
        who = conn.execute("SELECT username, prefs FROM users WHERE id = ?", (hit["added_by"],)).fetchone()
        said = f"{hit['description']} on {d:%b} {d.day} has the same amount."
        if who:
            said = f"{'You' if hit['added_by'] == me else _prefs(who)['name'] or who['username']} added {hit['description']} on {d:%b} {d.day} for the same amount."
        raise HTTPException(409, said)


@router.post("/api/{kind}", status_code=201)
def create(request: Request, kind: Kind, body: dict = Body(...), c=Depends(ctx)):
    conn, hh = c
    again = body.pop("duplicate_ok", False) is True
    data = _validate(kind, body, conn, hh)
    if kind == "transactions":
        if not again:
            _not_twice(conn, hh, data, request.state.user["id"])
        data["added_by"] = request.state.user["id"]
    if RESOURCES[kind][2]:
        data["position"] = conn.execute(f"SELECT COALESCE(MAX(position), -1) + 1 FROM {kind} "
                                        "WHERE household_id = ?", (hh,)).fetchone()[0]
    cols = ["household_id"] + list(data)
    cur = conn.execute(f"INSERT INTO {kind} ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})",
                       [hh] + list(data.values()))
    if kind == "transactions":
        db.savings_effect(conn, hh, data["account_id"], data["amount"])
    if kind == "payments":   # out of savings it came from, into savings it went to
        db.savings_effect(conn, hh, data["from_id"], data["amount"])
        db.savings_effect(conn, hh, data["account_id"], -data["amount"])
    if kind == "income_log":
        _learn_keep(conn, hh, data["source"], data["date"], data["amount"])
    conn.commit()
    return {"id": cur.lastrowid}


@router.put("/api/{kind}/{row_id}")
def update(kind: Kind, row_id: int, body: dict = Body(...), c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    data = _validate(kind, body, conn, hh)
    if kind == "transactions":
        trip_open(conn, _trip_of(conn, row_id))
    if kind == "transactions":   # put the old amount back, then take the new one
        old = conn.execute("SELECT account_id, amount FROM transactions WHERE id = ?", (row_id,)).fetchone()
        db.savings_effect(conn, hh, old["account_id"], old["amount"], -1)
        db.savings_effect(conn, hh, data["account_id"], data["amount"])
    if kind == "payments":
        old = conn.execute("SELECT account_id, from_id, amount FROM payments WHERE id = ?", (row_id,)).fetchone()
        db.savings_effect(conn, hh, old["from_id"], old["amount"], -1)
        db.savings_effect(conn, hh, old["account_id"], -old["amount"], -1)
        db.savings_effect(conn, hh, data["from_id"], data["amount"])
        db.savings_effect(conn, hh, data["account_id"], -data["amount"])
    if kind == "income_log":   # a paycheck that came in early or late still pays the same scheduled payday
        conn.execute("UPDATE income_log SET payday = COALESCE(payday, date) WHERE id = ?", (row_id,))
    sets = ", ".join(f"{k} = ?" for k in data)
    conn.execute(f"UPDATE {kind} SET {sets} WHERE id = ? AND household_id = ?", list(data.values()) + [row_id, hh])
    conn.commit()
    return {"ok": True}


@router.delete("/api/{kind}/{row_id}")
def delete(kind: Kind, row_id: int, c=Depends(ctx)):
    conn, hh = c
    _owned(conn, kind, row_id, hh)
    if kind == "trip_pay":
        trip_open(conn, conn.execute("SELECT trip_id FROM trip_pay WHERE id = ?", (row_id,)).fetchone()[0])
    if kind == "transactions":   # a split purchase goes as a whole, in one go, so a failed call can't leave half of it
        tx = conn.execute("SELECT id, split_id FROM transactions WHERE id = ?", (row_id,)).fetchone()
        root = tx["split_id"] or tx["id"]
        trip_open(conn, _trip_of(conn, root))
        group = conn.execute("SELECT id, account_id, amount FROM transactions WHERE household_id = ? AND (id = ? OR split_id = ?)",
                             (hh, root, root)).fetchall()
        for old in group:
            db.savings_effect(conn, hh, old["account_id"], old["amount"], -1)
        conn.executemany("DELETE FROM transactions WHERE id = ? AND household_id = ?", [(o["id"], hh) for o in group])
        conn.commit()
        return {"ok": True}
    if kind == "payments":   # money paid from savings goes back into it, a move into savings comes back out
        old = conn.execute("SELECT account_id, from_id, amount FROM payments WHERE id = ?", (row_id,)).fetchone()
        db.savings_effect(conn, hh, old["from_id"], old["amount"], -1)
        db.savings_effect(conn, hh, old["account_id"], -old["amount"], -1)
    try:
        conn.execute(f"DELETE FROM {kind} WHERE id = ? AND household_id = ?", (row_id, hh))
        conn.commit()
    except db.IntegrityError:
        raise HTTPException(409, "It still has purchases or bills. Move or remove those first.")
    return {"ok": True}
