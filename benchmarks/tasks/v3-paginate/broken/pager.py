def paginate(items, page, per_page):
    start = (page - 1) * per_page
    return list(items[start:start + per_page])
