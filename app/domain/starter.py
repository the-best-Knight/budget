"""What a new household starts with: its categories with their store rules, and its accounts.
Each category is (name, monthly limit in cents, counts as spending, store-name patterns)."""

# Starting point for a new household. Everything here is editable in Setup.
# Later rules win, so "Costco Gas" lands in Fuel.
DEFAULT_CATEGORIES = [
    ("Groceries & Food", 0, 1, ["kroger", "aldi", "lidl", "food lion", "publix", "trader joe", "costco",
                                "safeway", "harris teeter", "grocery", "walmart"]),   # most Walmart trips are mostly food
    ("Shopping & Household", 0, 1, ["target", "home depot", "lowe", "amazon", "tj maxx", "ikea",
                                    "dollar tree", "dollar general", "hardware"]),
    ("Fuel", 0, 1, ["shell", "exxon", "chevron", "sunoco", "wawa", "circle k", "speedway", "quiktrip",
                    "racetrac", "valero", "marathon", "fuel", "gas"]),
    ("Dining Out", 0, 1, ["chick-fil-a", "chipotle", "starbucks", "mcdonald", "burger", "pizza", "cafe",
                          "taco", "diner", "dunkin", "waffle house", "wendy", "subway"]),
    ("Pets", 0, 1, ["petsmart", "petco", "vet", "chewy"]),
    ("Other", 0, 1, []),
    # Card payments, transfers, paychecks and bills already tracked on the Bills tab.
    ("Not spending", 0, 0, ["payment thank you", "autopay payment", "online payment", "transfer",
                            "payroll", "direct dep"]),
]
# A new household starts with only these. People add their own cards, savings and categories
# in the setup guide or in Setup.
DEFAULT_ACCOUNTS = [("Checking", "checking")]
# The checklist offered in the setup guide, with store rules for the common ones.
STARTER_CATEGORIES = [c for c in DEFAULT_CATEGORIES if c[2]] + [
    ("Health", 0, 1, ["pharmacy", "cvs", "walgreens", "doctor", "dental", "clinic"]),
    ("Kids", 0, 1, []),
    ("Entertainment", 0, 1, ["movie", "theater", "cinema", "steam", "concert"]),
    ("Personal care", 0, 1, ["salon", "barber", "nail"]),
    ("Car", 0, 1, ["oil change", "auto parts", "car wash", "autozone"]),
    ("Gifts", 0, 1, []),
]
