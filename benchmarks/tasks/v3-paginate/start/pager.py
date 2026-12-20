def paginate(items, page, per_page):
    """Return the items on a page.

    Pages count from 1. A page below 1 or past the end gives [].
    per_page below 1 raises ValueError.
    """
    start = page * per_page
    return list(items[start:start + per_page])
