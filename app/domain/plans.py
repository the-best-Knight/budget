"""Starting budgets for the first-run guide. Everything they fill in stays editable in Setup.

Category limits here cover day-to-day spending. Bills live on the Bills tab, and monthly
savings is the "plan" setting, so both come off the top before categories get anything.
"""
STYLES = ("503020", "zero", "scratch")

# Share of each pot by category name. A category someone named themselves gets the CUSTOM weight.
NEEDS = {"Groceries & Food": 55, "Fuel": 20, "Health": 10, "Car": 10, "Kids": 15}
WANTS = {"Shopping & Household": 30, "Dining Out": 25, "Entertainment": 15, "Personal care": 8,
         "Pets": 8, "Gifts": 7, "Other": 15}
EVERYTHING = {"Groceries & Food": 30, "Fuel": 12, "Shopping & Household": 12, "Dining Out": 12,
              "Health": 6, "Kids": 8, "Car": 6, "Entertainment": 6, "Personal care": 3, "Pets": 4,
              "Gifts": 3, "Other": 10}
CUSTOM = 8   # weight for a category someone named themselves (it counts as a want)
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
    known = set(NEEDS) | set(WANTS) | set(EVERYTHING)
    custom = {c["name"]: CUSTOM for c in cats if c["name"] not in known}
    wants, everything = {**WANTS, **custom}, {**EVERYTHING, **custom}
    if style == "scratch" or pay <= 0:
        return 0, limits
    if style == "503020":
        plan = pay * 20 // 100
        needs = pay * 50 // 100 - bills
        wants_pot = pay - plan - pay * 50 // 100
        if needs < 0:
            # bills take more than half the pay: 50/30/20 can't fit, so spread what's left after
            # bills and savings across everything (groceries never land at $0 while wants get money)
            limits.update(_split(max(0, pay - bills - plan), everything, cats))
            return plan, limits
        limits.update(_split(needs, NEEDS, cats))
        limits.update(_split(wants_pot, wants, cats))
        return plan, limits
    plan = pay * ZERO_SAVINGS // 100
    if bills + plan > pay:
        plan = max(0, pay - bills)
    limits.update(_split(pay - bills - plan, everything, cats))
    return plan, limits
