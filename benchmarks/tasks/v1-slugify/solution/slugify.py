import re
import unicodedata


def slugify(text):
    """Return a URL slug.

    Rules: lowercase ASCII letters and digits only, words joined by a single
    hyphen, accents stripped (e -> e), punctuation counts as a separator, no
    leading or trailing hyphen. Text with no letters or digits gives "".
    """
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode("ascii")
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")
