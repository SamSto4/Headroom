from decimal import Decimal


def totals_by_category(rows):
    """Sum amounts per category.

    rows is a list of dicts with "category" and "amount". amount may be a
    number or a string such as "12.50". A missing or blank category counts as
    "uncategorised". Sums are rounded to 2 decimal places. Return a dict.
    """
    totals = {}
    for row in rows:
        cat = (row.get("category") or "").strip() or "uncategorised"
        totals[cat] = totals.get(cat, Decimal(0)) + Decimal(str(row["amount"]))
    return {cat: float(round(total, 2)) for cat, total in totals.items()}
