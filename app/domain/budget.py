"""The monthly math from the demo, moved server-side so it can be tested. All amounts are cents."""
import calendar

from .rules import categorize


def day_of_month(month, today):
    """How far into `month` we are: the full month if it's past, 0 if it's in the future."""
    y, m = map(int, month.split("-"))
    dim = calendar.monthrange(y, m)[1]
    key = (today.year, today.month)
    if key > (y, m):
        return dim, dim
    if key < (y, m):
        return 0, dim
    return today.day, dim


def compute(month, today, categories, rules, accounts, transactions, bills, month_row, settings, marks=None, extra_income=0, earlier_income=0, coming_income=0, moved=0):
    """marks: {bill_id: True/False} for bills marked paid or unpaid by hand this month.
    earlier_income: pay from before checking was first typed in. It counts as the month's pay
    but is already in that checking balance. coming_income: paydays this month not logged yet.
    moved: what went from checking into savings this month (less what came back)."""
    marks = marks or {}
    day, dim = day_of_month(month, today)
    kind = {a["id"]: a["kind"] for a in accounts}
    names = {a["id"]: a["name"] for a in accounts}
    counting = [c for c in categories if c["counts"]]
    counting_ids = {c["id"] for c in counting}
    rule_list = [(r["pattern"], r["category_id"]) for r in rules]

    t = {
        "month": month, "day": day, "days_in_month": dim,
        "spent": 0, "unsorted_count": 0, "unsorted_amount": 0,
        "budget": sum(c["monthly_limit"] for c in counting),
        "daily": [0] * (dim + 1),
        "by_category": {c["id"]: 0 for c in counting},
        "tx_category": {},
    }
    owed = {a["id"]: 0 for a in accounts if a["kind"] == "credit"}
    # The day a balance was typed in, per account: a card's own date, and for checking the day
    # this month's checking was typed in if someone started mid-month.
    start_of = {a["id"]: a.get("balance_from") or "" for a in accounts if a["kind"] == "credit"}
    for a in accounts:
        if a["kind"] == "checking" and month_row.get("checking_from"):
            start_of[a["id"]] = month_row["checking_from"]
    from_checking = 0
    # Paid from savings: shown on its own, never counted against the month's budget.
    t["from_savings"] = 0
    t["from_savings_by"] = {"emergency": 0, "hysa": 0}

    for tx in transactions:
        cid = categorize(tx["description"], tx["category_id"], rule_list)
        t["tx_category"][tx["id"]] = cid
        if cid is not None and cid not in counting_ids:
            continue  # "Not spending": card payments, transfers, paychecks
        if kind.get(tx["account_id"]) in t["from_savings_by"]:
            t["from_savings"] += tx["amount"]
            t["from_savings_by"][kind[tx["account_id"]]] += tx["amount"]
            continue
        amt = tx["amount"]
        t["spent"] += amt
        if cid is None:
            t["unsorted_count"] += 1
            t["unsorted_amount"] += amt
        else:
            t["by_category"][cid] += amt
        # a purchase moved here from another month sits on the 1st in the daily chart
        d = int(tx["date"][8:10]) if tx["date"][:7] == month else 1
        if 1 <= d <= dim:
            t["daily"][d] += amt
        k = kind.get(tx["account_id"])
        if tx["date"] < start_of.get(tx["account_id"], ""):
            pass   # dated before that balance was typed in: spending, but already in the balance
        elif k == "checking":
            from_checking += amt
        elif k == "credit":
            owed[tx["account_id"]] += amt

    # A bill marked by hand is paid or not as marked. Otherwise it counts as paid once its due
    # date passes (autopay). Due on the 31st means the last day of a shorter month.
    t["bills_total"] = t["bills_paid"] = t["bills_paid_count"] = 0
    t["bills"] = []
    for b in bills:
        due = min(b["due_day"], dim)
        paid = marks[b["id"]] if b["id"] in marks else due < day or today.strftime("%Y-%m") > month   # due today: still coming
        t["bills_total"] += b["amount"]
        if paid:
            t["bills_paid"] += b["amount"]
            t["bills_paid_count"] += 1
            k = kind.get(b["account_id"])
            since = start_of.get(b["account_id"], "")
            if since[:7] == month and due <= int(since[8:]):
                pass   # came out before (or the day) that balance was typed in
            elif k == "checking":
                from_checking += b["amount"]
            elif k == "credit":
                owed[b["account_id"]] += b["amount"]
        t["bills"].append({"id": b["id"], "due": due, "paid": paid, "marked": b["id"] in marks})

    t["left"] = t["budget"] - t["spent"]
    t["expected"] = round(t["budget"] * day / dim)
    t["owed"] = [{"account_id": a, "name": names[a], "amount": v} for a, v in owed.items()]
    t["cards_owed"] = sum(owed.values())
    t["from_checking"] = from_checking

    p1, p2 = month_row.get("paycheck1"), month_row.get("paycheck2")
    t["take_home"] = (p1 or 0) + (p2 or 0) + extra_income + earlier_income   # paychecks plus income logged as it came in
    t["income_logged"], t["income_earlier"] = extra_income, earlier_income
    t["income_coming"] = coming_income
    both = (bool(p1) and bool(p2)) or bool(extra_income or earlier_income or coming_income)
    plan = settings["plan"]
    t["left_over"] = t["take_home"] + coming_income - t["bills_total"] - t["budget"] - plan if both else None
    start = month_row.get("checking_start")
    t["checking_after"] = (start + t["take_home"] - earlier_income - from_checking - t["cards_owed"] - moved) if start is not None else None

    # If the month ended today: unspent budget plus the plan, filling high-yield first, less what was moved already.
    t["savings_now"] = max(0, plan + t["left"] - moved)
    # Split it across savings accounts in their order: each fills to its goal, and anything left
    # over goes to the first account.
    pots = [a for a in accounts if a["kind"] in ("emergency", "hysa")]
    split, rest = {a["id"]: 0 for a in pots}, t["savings_now"]
    for a in pots:
        room = max(0, a.get("goal", 0) - a.get("balance", 0)) if a.get("goal") else 0
        take = min(room, rest)
        split[a["id"]] += take
        rest -= take
    if pots and rest:
        split[pots[0]["id"]] += rest
    t["savings_split"] = [{"account_id": k, "amount": v} for k, v in split.items() if v]

    t["by_category"] = [{"id": c["id"], "spent": t["by_category"][c["id"]]} for c in counting]
    return t

