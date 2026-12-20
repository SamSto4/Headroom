def chunk(seq, size):
    """Split seq into lists of length size; the last one may be shorter."""
    if size < 1:
        raise ValueError("size must be at least 1")
    return [list(seq[i:i + size]) for i in range(0, len(seq), size)]
