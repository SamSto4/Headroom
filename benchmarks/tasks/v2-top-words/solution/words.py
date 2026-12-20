import re
from collections import Counter


def top_words(text, n):
    """Return the n most common words in text as a list of (word, count).

    Words are lowercase runs of letters and apostrophes. Sort by count
    descending, then by word alphabetically. Return at most n items.
    """
    counts = Counter(re.findall(r"[a-z']+", text.lower()))
    return sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))[:n]
