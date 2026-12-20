def totals_by_category(rows):
    """Sum amounts per category.

    rows is a list of dicts with "category" and "amount". amount may be a
    number or a string such as "12.50". A missing or blank category counts as
    "uncategorised". Sums are rounded to 2 decimal places. Return a dict.
    """
    raise NotImplementedError
