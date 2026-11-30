"""Starting budgets for the first-run guide. Everything they fill in stays editable in Setup.

Category limits here cover day-to-day spending. Bills live on the Bills tab, and monthly
savings is the "plan" setting, so both come off the top before categories get anything.
"""
STYLES = ("503020", "zero", "scratch")

# Share of each pot by category name. Categories with other names start at $0.
NEEDS = {"Groceries & Food": 70, "Fuel": 30}
WANTS = {"Shopping & Household": 35, "Dining Out": 35, "Pets": 10, "Other": 20}
EVERYTHING = {"Groceries & Food": 35, "Fuel": 15, "Shopping & Household": 15, "Dining Out": 15,
              "Pets": 5, "Other": 15}
ZERO_SAVINGS = 10  # percent of pay set aside in the every-dollar style


def _split(pot, weights, cats):
    """Split pot (cents) across cats by weight, in whole dollars. The last one gets the rest,
    so the limits always add up to exactly pot."""
    picked = [c for c in cats if c["name"] in weights]
    total = sum(weights[c["name"]] for c in picked)
    out = {}
    if not picked or pot <= 0:
        return out
    for c in picked[:-1]:
        out[c["id"]] = pot * weights[c["name"]] // total // 100 * 100
    out[picked[-1]["id"]] = pot - sum(out.values())
    return out


def suggest(style, pay, bills, categories):
    """Return (plan, {category_id: limit}) in cents for the counting categories."""
    cats = [c for c in categories if c["counts"]]
    limits = {c["id"]: 0 for c in cats}
    if style == "scratch" or pay <= 0:
        return 0, limits
    if style == "503020":
        plan = pay * 20 // 100
        needs = pay * 50 // 100 - bills
        wants = pay - plan - pay * 50 // 100
        if needs < 0:            # bills ate more than half: take the rest out of wants
            wants, needs = max(0, wants + needs), 0
        limits.update(_split(needs, NEEDS, cats))
        limits.update(_split(wants, WANTS, cats))
        return plan, limits
    plan = pay * ZERO_SAVINGS // 100
    if bills + plan > pay:
        plan = max(0, pay - bills)
    limits.update(_split(pay - bills - plan, EVERYTHING, cats))
    return plan, limits
