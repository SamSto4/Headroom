def totals_by_category(rows):
    totals = {}
    for row in rows:
        cat = (row.get("category") or "").strip() or "uncategorised"
        totals[cat] = totals.get(cat, 0) + float(row["amount"])
    return totals
