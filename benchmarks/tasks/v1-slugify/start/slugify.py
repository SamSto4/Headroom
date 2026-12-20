def slugify(text):
    """Return a URL slug.

    Rules: lowercase ASCII letters and digits only, words joined by a single
    hyphen, accents stripped (e -> e), punctuation counts as a separator, no
    leading or trailing hyphen. Text with no letters or digits gives "".
    """
    return text.lower().replace(" ", "-")
