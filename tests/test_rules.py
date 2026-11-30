from app.rules import categorize

GROCERIES, FUEL, DINING = 1, 2, 3
RULES = [("costco", GROCERIES), ("kroger", GROCERIES), ("gas", FUEL), ("shell", FUEL), ("starbucks", DINING)]


def test_substring_match_ignores_case():
    assert categorize("KROGER #551", None, RULES) == GROCERIES


def test_later_rule_wins():
    assert categorize("COSTCO GAS #0311", None, RULES) == FUEL
    assert categorize("COSTCO WHSE #0311", None, RULES) == GROCERIES


def test_hand_picked_category_wins():
    assert categorize("SHELL OIL", DINING, RULES) == DINING


def test_no_match_is_none():
    assert categorize("CITY PARKING GARAGE", None, RULES) is None


def test_default_household_rules(conn):
    from app import db
    hh = db.create_household(conn, "Test")
    cats = {r["name"]: r["id"] for r in conn.execute("SELECT id, name FROM categories WHERE household_id = ?", (hh,))}
    rules = [(r["pattern"], r["category_id"]) for r in
             conn.execute("SELECT pattern, category_id FROM rules WHERE household_id = ? ORDER BY position", (hh,))]
    assert categorize("Costco Gas", None, rules) == cats["Fuel"]
    assert categorize("PAYMENT THANK YOU", None, rules) == cats["Not spending"]
    assert categorize("PetSmart", None, rules) == cats["Pets"]
