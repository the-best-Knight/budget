"""Auto-categorizing by store name, same logic as the demo: substring match, later rules win."""


def categorize(description, category_id, rules):
    """rules: list of (pattern, category_id) in position order.
    A category picked by hand always wins. Returns a category id or None."""
    if category_id is not None:
        return category_id
    name = description.lower()
    found = None
    for pattern, cid in rules:
        if pattern and pattern.lower() in name:
            found = cid
    return found
